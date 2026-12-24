"""Save or restore only the Moto II preferences of a running Waze integration."""
import argparse
import base64
from datetime import datetime
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET
from zipfile import BadZipFile, ZipFile, is_zipfile

BACKUPS = Path(__file__).resolve().parents[1] / "backups"
FORMAT = "moto2.backup.v1"


def require(condition, message="Invalid Moto II backup"):
    if not condition:
        raise ValueError(message)


def encode(data):
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def decode(text):
    raw = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    require(encode(raw) == text)
    return raw.decode("utf8")


def checksum(token):
    return "H_" + encode(sha256(token.encode("ascii")).digest())


def summary(token):
    require(isinstance(token, str) and token.startswith("M2_") and len(token) <= 16000)
    header, *sensors = decode(token[3:]).split("\n")
    version, auto, speed, bits, *display = header.split("\t")
    if version == "1":
        require(not display)
        display = ["1"] * 3
    else:
        require(version == "2" and len(display) == 3 and "0" in display)
    require(all(value in ("0", "1") for value in (auto, speed, *display)))
    clock, street, pressure = display
    require(bits.isascii() and bits.isdecimal() and int(bits) < 2**63 and str(int(bits)) == bits)
    meters, = struct.unpack(">d", struct.pack(">Q", int(bits)))
    require(math.isfinite(meters))
    last = ""
    for row in sensors:
        code, name, bar, fahrenheit, limits, *battery = row.split("\t")
        require(not battery or (len(battery) == 1 and re.fullmatch("[1-9][0-9]{0,2}", battery[0])))
        require(re.fullmatch("[A-F0-9]{6}", code) and code > last)
        last = code
        require(bar in ("0", "1") and fahrenheit in ("0", "1"))
        require(all(ord(ch) >= 32 for ch in decode(name)))
        if limits:
            low, good, high = map(float, limits.split(","))
            require(0 <= low < good < high and math.isfinite(high))
    return f"{len(sensors)} sensors, {meters/1000:.2f} km, auto_connect={auto}, speed_limit={speed}, clock={clock}, street={street}, pressure={pressure}"


def legacy(archive):
    """Read only the three checked Android preference files from the temporary export."""
    with ZipFile(archive) as z:
        require(len(z.namelist()) == len(set(z.namelist())), "Duplicate ZIP entry")

        def read(name):
            require(z.getinfo(name).file_size <= 65536)
            return z.read(name)

        manifest = read("SHA256SUMS.txt").decode("utf-8-sig").splitlines()

        def prefs(name):
            raw = read(name)
            require(f"{sha256(raw).hexdigest()}  {name}" in manifest, f"Checksum mismatch for {name}")
            xml = raw.decode("utf-8-sig")
            require("<!" not in xml)
            root = ET.fromstring(xml)
            require(root.tag == "map")
            result = {}
            for item in root:
                key = item.attrib["name"]
                require(key not in result)
                if name == "moto2_settings.xml":
                    require(key in ("auto_connect", "show_speed_limit") and item.tag == "boolean")
                elif name == "moto2_mileage.xml":
                    require(key == "total_distance_meters_bits" and item.tag == "long")
                elif key == "codes":
                    require(item.tag == "set")
                else:
                    require(re.fullmatch(r"[A-F0-9]{6}\.(name|bar|fahrenheit|limits)", key))
                    require(item.tag == ("string" if key.endswith((".name", ".limits")) else "boolean"))
                require(item.tag == "set" or not len(item))
                if item.tag == "set" and key == "codes":
                    require(all(s.tag == "string" and s.text for s in item))
                    result[key] = sorted(s.text for s in item)
                elif item.tag == "string" and not len(item):
                    result[key] = item.text or ""
                elif item.tag == "boolean" and item.attrib["value"] in ("true", "false"):
                    result[key] = int(item.attrib["value"] == "true")
                elif item.tag == "long" and key == "total_distance_meters_bits":
                    result[key] = int(item.attrib["value"])
                else:
                    raise ValueError("Unsupported preference")
            return result

        settings = prefs("moto2_settings.xml")
        mileage = prefs("moto2_mileage.xml")
        tpms = prefs("moto2_tpms.xml")
    bits = mileage.pop("total_distance_meters_bits", 0)
    rows = [f"1\t{settings.pop('auto_connect', 0)}\t{settings.pop('show_speed_limit', 0)}\t{bits}"]
    for code in tpms.pop("codes", []):
        name = encode(tpms.pop(code + ".name", "").encode("utf8"))
        rows.append(f"{code}\t{name}\t{tpms.pop(code+'.bar', 0)}\t{tpms.pop(code+'.fahrenheit', 0)}"
                    f"\t{tpms.pop(code+'.limits', '')}")
    require(not settings and not mileage and not tpms, "Unknown preference keys")
    return "M2_" + encode("\n".join(rows).encode("utf8"))


def load(path):
    require(path.stat().st_size <= 1024*1024)
    if is_zipfile(path):
        token = legacy(path)
    else:
        def unique(pairs):
            values = dict(pairs)
            require(len(values) == len(pairs), "Duplicate backup field")
            return values

        data = json.loads(path.read_bytes(), object_pairs_hook=unique)
        require(isinstance(data, dict) and data.get("format") == FORMAT)
        token = data["snapshot"]
        require(isinstance(token, str) and data["checksum"] == checksum(token), "Checksum mismatch")
    summary(token)
    return token


def save(token, prefix):
    summary(token)
    BACKUPS.mkdir(parents=True, exist_ok=True)
    path = BACKUPS / f"{prefix}-{datetime.now():%Y%m%d-%H%M%S-%f}.json"
    with path.open("x", encoding="utf8") as stream:
        json.dump(dict(format=FORMAT, snapshot=token, checksum=checksum(token)), stream, indent=2)
    require(load(path) == token, "Backup verification failed")
    print(path, flush=True)
    return path


def broadcast(serial, action, **values):
    command = ["adb", *(["-s", serial] if serial else []), "shell", "am", "broadcast",
               "--user", "current", "--receiver-foreground", "-p", "com.waze",
               "-a", "com.waze.moto2." + action]
    for key, value in values.items():
        require(re.fullmatch("[A-Za-z0-9_-]+", value))
        command.extend(["--es", key, value])
    try:
        result = subprocess.run(command, capture_output=True, timeout=30)
    except subprocess.TimeoutExpired:
        raise ValueError("ADB timed out. Check the current state before retrying.") from None
    require(result.returncode == 0, "ADB failed. Check device authorization and serial.")
    match = re.search(rb'Broadcast completed: result=(-?\d+), data="([^"]*)"', result.stdout)
    require(match, "Open Waze with permanent Moto II backup support on the selected device.")
    if match[1] != b"-1":
        raise ValueError("Device rejected the request. Check navigation, TPMS alerts, storage and current preferences.")
    return match[2].decode("ascii")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serial", help="ADB device serial")
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("save")
    commands.add_parser("inspect").add_argument("file", type=Path)
    restore = commands.add_parser("restore")
    restore.add_argument("file", type=Path)
    restore.add_argument("--apply", action="store_true", help="Replace integration preferences after saving current values")
    args = parser.parse_args(argv)
    if args.action != "save":
        token = load(args.file)
        print("Backup:", summary(token))
        if args.action == "inspect":
            return
    current = broadcast(args.serial, "BACKUP")
    print("Device:", summary(current))
    if args.action == "save":
        save(current, "Moto2")
    elif not args.apply:
        print("Preview only. Use --apply to replace the device values.")
    elif current == token:
        print("Already matches. No changes.")
    else:
        save(current, "Before-restore")
        reply = broadcast(args.serial, "RESTORE", snapshot=token, checksum=checksum(token), expected=checksum(current))
        require(reply == "restored" and broadcast(args.serial, "BACKUP") == token,
                "Restore could not be verified. Keep the before-restore copy.")
        print("Restored and verified. Reopen settings to refresh the displayed values.")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError, AttributeError, BadZipFile, ET.ParseError) as error:
        print(f"Backup operation failed: {error}", file=sys.stderr)
        sys.exit(1)

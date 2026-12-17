"""Read-only compatibility checks for the original Waze APK and its decoded smali."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import struct
import shutil
import sys
import tempfile
from functools import lru_cache
from zipfile import ZipFile, BadZipFile

ROOT = Path(__file__).resolve().parents[1]
VERSION = "5.29.5.0"
APKS = ROOT.parent / "waze-apks" / VERSION
HASHES = {name: digest for digest, name in
          (line.split() for line in (ROOT / "apks.sha256").read_text().splitlines())}
DEX = (4, 5, 6, 7)
PATCHES = ROOT / "smali-patches"
PATCH = runpy.run_path(str(ROOT / "patch-waze.py"))
MANIFEST = runpy.run_path(str(ROOT / "tools/patch-manifest.py"))["add_connection_service"]

# Keys are file stems. Keep the inventory IDs independent of obfuscated names.
IMPACT = {
    "bp": "GPS-01 GPS-02 VIA-01 VIA-02 MAP-01 MAP-04",
    "LocationSensorNativeManagerBase": "NAV-07",
    "MainActivity": "CON-01 CON-04 CON-05 CON-06 ALT-02 TPM-05 DBG-01 DBG-03 DBG-04",
    "ch": "NAV-02 NAV-03 ALT-01",
    "NavigationSessionEtaNativeManager": "NAV-03 NAV-04 NAV-05 NAV-06 GPS-02 MAP-02 MAP-03 ALT-02 DST-07",
    "ActiveNavigationRouteNativeManager": "NAV-03 NAV-04 NAV-05 NAV-06 GPS-02 MAP-02 MAP-03 ALT-02 DST-07",
    "NavigationSessionEtaNativeManagerBase": "NAV-01 NAV-08 VIA-01 VIA-02 DST-07",
    "RtAlertsPopupNativeManager": "ALT-02 ALT-03",
    "ct": "UI-01 TPM-01 TPM-03",
    "gf": "UI-01 UI-03 CON-01 CON-03 TPM-01",
    "NativeManagerBase": "CON-06 GPS-01",
    "WazeAppService": "CON-06 GPS-01",
    "Moto2RoadProbeBridge": "MAP-05 MAP-06",
    "Moto2RemoveWaypoint": "DST-06 DST-07",
    "Moto2RouteMarkers": "NAV-02 NAV-03 NAV-05 MAP-03 ALT-01 ALT-02 ALT-03",
    "Moto2StopNavigation": "NAV-08",
    "Moto2RadarQuery": "ALT-02 ALT-03 ALT-04 ALT-05",
    "BeelineDevicePage": "UI-01 CON-03",
    "BeelineDeviceRow": "UI-01 CON-03",
    "BeelineDevices": "UI-01 CON-03",
    "BeelinePage": "UI-01 UI-03 CON-01 CON-03",
    "BeelinePairedDevice": "UI-01 CON-03",
    "BeelineSetting": "UI-01 UI-03 CON-01 TPM-01",
    "TpmsContent": "UI-01 TPM-01 TPM-03 TPM-04",
    "TpmsPage": "UI-01 TPM-01 TPM-03"
}

# Java reflection has no invoke-* instruction to extract. '+' denotes static.
REFLECTION = {
    "Moto2Branches / vias laterais": ("MAP-05 MAP-06", """
com/waze/map/MapLineResolverNativeManager findNearestLineNTV(II)[B
com/waze/jni/protos/map/MapLine getLineId()I getTileId()I getPositionsList()Ljava/util/List;
com/waze/jni/protos/Position$IntPosition getLatitude()I getLongitude()I
"""),
    "Moto2Language": ("UI-02", """
com/waze/settings/SettingsNativeManager getLanguagesLocaleNTV()Ljava/lang/String;
"""),
    "Moto2StopSearch / serviços": ("UI-02 DST-01 DST-02 DST-04 DST-05 DST-06 DBG-04", """
d/c/a/d +e(Ljava/lang/Class;)Ljava/lang/Object;
"""),
    "Moto2StopSearch / callbacks": ("DST-01 DST-02 DST-04 DST-05 DST-06 DBG-04", """
g/d/e getContext()Lg/d/k; resumeWith(Ljava/lang/Object;)V
g/d/a/a +a:Lg/d/a/a;
g/d/l +a:Lg/d/l;
g/h/a/l invoke(Ljava/lang/Object;)Ljava/lang/Object;
g/ab +a:Lg/ab;
"""),
    "Moto2StopSearch / busca": ("DST-04 DST-05", """
com/waze/search/bd h(Lcom/waze/ba/d/x;Ljava/util/Set;Lcom/waze/co/d;Lg/d/e;)Ljava/lang/Object;
com/waze/ba/d/x
com/waze/ba/c/e <init>(Ljava/lang/String;)V
com/waze/co/d +MOBILE:Lcom/waze/co/d;
d/b/c +b(Ljava/lang/Object;)V
com/waze/search/bc n()Lcom/waze/ba/c/l;
com/waze/ba/c/l d()Ljava/util/List;
com/waze/ba/d/n D()Ljava/lang/String; i()Lcom/waze/shared_infra/h/b;
com/waze/shared_infra/h/b a()D b()D
com/waze/ba/d/x +p(Lcom/waze/ba/d/n;)Lcom/waze/place/data/q;
"""),
    "Moto2StopSearch / favoritos": ("DST-01 DST-02 DST-04 DBG-04", """
com/waze/favorites/k a(Lg/h/a/l;)V
com/waze/jni/protos/favorites/Favorites getFavoritesList()Ljava/util/List;
com/waze/jni/protos/favorites/Favorite
com/waze/favorites/d <init>(Lcom/waze/jni/protos/favorites/Favorite;)V d()Lcom/waze/place/data/AddressItem; e()Ljava/lang/String;
"""),
    "Moto2StopSearch / parada": ("DST-05 DST-06", """
com/waze/navigate/dw P()Lkotlinx/coroutines/b/cd;
kotlinx/coroutines/b/cd d()Ljava/lang/Object;
com/waze/navigate/dw y()Z
"""),
    "Moto2StopSearch / navegação": ("DST-02 DST-05 DST-06 DBG-04", """
com/waze/place/data/AddressItem
com/waze/place/data/q
com/waze/modules/navigation/ae <init>(Lcom/waze/place/data/AddressItem;)V <init>(Lcom/waze/place/data/q;)V
com/waze/modules/navigation/ak <init>(Lcom/waze/modules/navigation/ad;Lcom/waze/modules/navigation/ag;Lcom/waze/modules/a/a/b;ZLcom/waze/modules/navigation/ap;Lcom/waze/modules/navigation/ao;ZLcom/waze/modules/navigation/an;Ljava/util/UUID;I)V
com/waze/modules/navigation/ad +z:Lcom/waze/modules/navigation/ad;
com/waze/modules/navigation/ag
com/waze/modules/navigation/an
com/waze/modules/navigation/ap +a:Lcom/waze/modules/navigation/ap; +b:Lcom/waze/modules/navigation/ap;
com/waze/modules/navigation/ao +b:Lcom/waze/modules/navigation/ao;
com/waze/modules/navigation/ah +a:Lcom/waze/modules/navigation/ah;
com/waze/modules/navigation/bn e(Lcom/waze/modules/navigation/ak;)Lcom/waze/shared_infra/coordinators/c;
com/waze/shared_infra/coordinators/c d()Lkotlinx/coroutines/an;
kotlinx/coroutines/an c(Lg/d/e;)Ljava/lang/Object;
"""),
}

CLASS = re.compile(r"^\.class .*?L([^;]+);", re.M)
PARENT = re.compile(r"^\.(?:super|implements) L([^;]+);", re.M)
MEMBER = re.compile(r"^\.(?:field|method) (.+)$", re.M)
REFERENCE = re.compile(r"L([\w$/]+);->([^\s,]+)")
EXTERNAL = ("java/", "android/", "javax/", "Moto2")


CERT = "b81f5e5839ecbff5b8bddaf799041e6439b6c84bf5f7c3cc0c8a29dafa9d2b25"


def check_signers(output):
    digests = re.findall(r"^Signer #\d+ certificate SHA-256 digest: (\S+)", output, re.M)
    if digests != [CERT]:
        raise ValueError("Certificado incompatível ou ausente")


def sha(stream):
    h = hashlib.sha256()
    for block in iter(lambda: stream.read(1024 * 1024), b""):
        h.update(block)
    return h.hexdigest()


def expected(source, key):
    return re.search(key + r"\s*=\s*'?([0-9a-f]{64})", source.read_text(encoding="utf8"))[1]


def compare_hash(actual, wanted):
    if actual != wanted:
        raise ValueError(f"SHA-256 esperado {wanted}, encontrado {actual}")


def check_packages(folder, report):
    base = folder / "waze.apk"
    if not base.exists():
        base = folder / "base.apk"
    arm = folder / "split_config.arm64_v8a.apk"

    def check_base():
        with base.open("rb") as stream:
            compare_hash(sha(stream), HASHES["base.apk"])

    def check_manifest():
        with ZipFile(base) as apk:
            MANIFEST(apk.read("AndroidManifest.xml"))

    def check_dex():
        with ZipFile(base) as apk:
            for index in DEX:
                apk.getinfo(f"classes{index}.dex")
            if "classes11.dex" in apk.namelist():
                raise ValueError("classes11.dex já ocupado pelo Waze")

    def check_arm():
        with ZipFile(arm) as apk, apk.open("lib/arm64-v8a/libwaze.so") as lib:
            compare_hash(sha(lib), expected(ROOT / "tools/patch-waypoint-native.js", "expectedHash"))

    for label, ids, check in [
        (base.name, "APK-01", check_base),
        ("AndroidManifest.xml / patch-manifest.py", "APK-01 CON-05 CON-06 GPS-01", check_manifest),
        ("DEX / build.py", "APK-01", check_dex),
        ("libwaze.so / patch-waypoint-native.js", "APK-01 CON-06 DST-06 DST-07", check_arm),
    ]:
        try:
            check()
        except (OSError, BadZipFile, KeyError, ValueError, RuntimeError, struct.error) as error:
            report(label, ids, [str(error)])
        else:
            report(label, ids, [])
    return base


class Smali:
    def __init__(self, decoded):
        self.roots = sorted(p for p in decoded.glob("smali*") if p.is_dir())
        self.local = {}

    @lru_cache(maxsize=None)
    def original(self, name):
        for root in self.roots:
            path = root / (name + ".smali")
            if path.is_file():
                text = path.read_text(encoding="utf8")
                match = CLASS.search(text)
                if match and match[1] == name:
                    return text
        return None

    @lru_cache(maxsize=None)
    def definition(self, name):
        text = self.local.get(name) or self.original(name) or ""
        members = {}
        for declaration in MEMBER.findall(text):
            *flags, signature = declaration.split(" = ", 1)[0].split()
            members[signature] = flags
        return members, PARENT.findall(text)

    def validate(self, name, signature="", static=False, public=False):
        if not self.local.get(name) and self.original(name) is None:
            return f"classe ausente L{name};"
        if not signature:
            return
        pending, seen = [name], set()
        while pending:
            current = pending.pop()
            if current in seen or current.startswith(EXTERNAL):
                continue
            seen.add(current)
            members, parents = self.definition(current)
            if signature in members:
                flags = members[signature]
                if ("static" in flags) == static and (not public or "public" in flags):
                    return
                break
            if not signature.startswith("<init>"):
                pending.extend(parents)
        mode = "static" if static else "instância"
        visibility = ", público" if public else ""
        return f"membro ausente ou incompatível ({mode}{visibility}) L{name};->{signature}"

    def references(self, source):
        errors = set()
        for line in source.splitlines():
            line = line.strip()
            if line.startswith((".super ", ".implements ", "const-class ", "check-cast ",
                                "new-instance ", "instance-of ")):
                name = line.split()[-1].lstrip("[")
                if name.startswith("L") and not name[1:].startswith(EXTERNAL):
                    name = name[1:-1]
                    errors.add(self.validate(name))
            for name, member in REFERENCE.findall(line):
                if name.startswith(EXTERNAL):
                    continue
                static = line.startswith(("invoke-static", "sget", "sput"))
                errors.add(self.validate(name, member, static))
        return sorted(errors - {None})


def check_smali(decoded, report, *, patched=False):
    index = Smali(decoded)
    edits = json.loads((PATCHES / "edits.json").read_text(encoding="utf8"))
    additions = {}
    for path in sorted((PATCHES / "added").rglob("*.smali")):
        source = path.read_text(encoding="utf8")
        name = CLASS.search(source)[1]
        index.local[name] = source
        additions[path] = name

    for relative, patch in edits.items():
        path = decoded / relative
        errors = []
        try:
            source = path.read_text(encoding="utf8")
            digest = PATCH["digest"](source)
            if patched:
                result = source
            else:
                if digest == patch["outputSha256"]:
                    raise ValueError("patch já aplicado, use uma descompilação original")
                compare_hash(digest, patch["inputSha256"])
                result = PATCH["patched_text"](source, patch)
            compare_hash(PATCH["digest"](result), patch["outputSha256"])
            index.local[CLASS.search(result)[1]] = result
        except (OSError, ValueError, IndexError) as error:
            errors.append(str(error))
        inserted = "".join(line for edit in patch["edits"] for line in edit["replacement"]
                           if isinstance(line, str))
        errors.extend(index.references(inserted))
        report(relative, IMPACT[path.stem], errors)

    for path, name in additions.items():
        errors = index.references(index.local[name])
        if patched:
            target = decoded / path.relative_to(PATCHES / "added")
            try:
                compare_hash(PATCH["digest"](target.read_text(encoding="utf8")),
                             PATCH["digest"](index.local[name]))
            except (OSError, ValueError) as error:
                errors.append(str(error))
        elif index.original(name) is not None:
            errors.append(f"classe já existente L{name};")
        report(str(path.relative_to(PATCHES)), IMPACT[path.stem], errors)

    for title, (ids, contracts) in REFLECTION.items():
        errors = set()
        for line in contracts.strip().splitlines():
            name, *members = line.split()
            for member in members or [""]:
                errors.add(index.validate(name, member.lstrip("+"), member.startswith("+"), True))
        report(title, ids, sorted(errors - {None}))


def assemble_subset(decoded, stage, apktool):
    """Patch a private subset and check every edited DEX before packaging."""
    work = stage / "subset"
    edits = json.loads((PATCHES / "edits.json").read_text(encoding="utf8"))
    for relative in edits:
        destination = work / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(decoded / relative, destination)
    subprocess.run([sys.executable, ROOT / "patch-waze.py", work], check=True)
    for relative, patch in edits.items():
        compare_hash(PATCH["digest"]((work / relative).read_text(encoding="utf8")),
                     patch["outputSha256"])
    for source in (PATCHES / "added").rglob("*.smali"):
        copy = work / source.relative_to(PATCHES / "added")
        if copy.read_bytes() != source.read_bytes():
            raise ValueError(f"Unexpected added class: {copy}")
    java = Path(os.environ["JAVA_HOME"]) / "bin/java" if os.getenv("JAVA_HOME") else "java"
    for dex in sorted(work.glob("smali_classes*")):
        subprocess.run([java, "-cp", apktool, ROOT / "tools/AssembleSmali.java", dex,
                        stage / (dex.name + ".dex")], check=True)


def decode(base, apktool, tmp):
    java = str(Path(os.environ["JAVA_HOME"]) / "bin/java") if os.getenv("JAVA_HOME") else "java"
    decoded = Path(tmp) / "decoded"
    subprocess.run([java, "-jar", str(apktool), "d", "-r", "--no-assets",
                    "-p", str(Path(tmp) / "framework"), "-o", str(decoded), str(base)],
                   check=True, stdout=sys.stderr)
    return decoded


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apks", type=Path, default=APKS)
    parser.add_argument("--decoded", type=Path, help="Original, unpatched Apktool output for this APK")
    parser.add_argument("--apktool", default=os.getenv("APKTOOL_JAR", ROOT / "build/local-tools/apktool_3.0.3.jar"))
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    rows = []

    def report(label, ids, errors):
        rows.append(dict(check=label, ids=ids.split(), errors=errors))

    base = check_packages(args.apks, report)
    if args.decoded:
        check_smali(args.decoded, report)
    else:
        with tempfile.TemporaryDirectory(prefix="moto2-check-") as tmp:
            try:
                decoded = decode(base, args.apktool, tmp)
            except (OSError, subprocess.CalledProcessError) as error:
                report("Apktool / smali não verificado", "APK-01", [str(error)])
            else:
                check_smali(decoded, report)

    failures = sum(bool(row["errors"]) for row in rows)
    if args.json:
        print(json.dumps(rows, indent=2))
    else:
        for row in rows:
            status = "FALHA" if row["errors"] else "OK"
            print(f"[{status}] {row['check']}  {' '.join(row['ids'])}")
            for error in row["errors"]:
                print(f"  {error}")
        print(f"{len(rows)} verificações estáticas, {failures} falhas")
    return int(bool(failures))


if __name__ == "__main__":
    sys.exit(main())

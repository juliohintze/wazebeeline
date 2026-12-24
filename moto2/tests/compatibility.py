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


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate dependency catalog key: {key}")
        result[key] = value
    return result


CATALOG = json.loads((ROOT / "dependencies.json").read_text(encoding="utf8"),
                     object_pairs_hook=unique_keys)
VERSION = CATALOG["version"]
CERT = CATALOG["certificate"]
NATIVE = CATALOG["native"]
CACHE_QUERY = CATALOG["cache"]["query"].encode("ascii")
INTEGRATION_DEX = f"classes{CATALOG['integrationDex']}.dex"
PACKAGES = CATALOG["packages"]
BY_STEM = {row["stem"]: key for key, row in CATALOG["smali"].items()}
IMPACT = {row["stem"]: row["ids"] for row in CATALOG["smali"].values()}
REFLECTION = {key: (row["ids"], "\n".join(row["contracts"]))
              for key, row in CATALOG["reflection"].items()}
APKS = ROOT.parent / "waze-apks" / VERSION
HASHES = {name: digest for digest, name in
          (line.split() for line in (ROOT / CATALOG["apkHashes"]).read_text().splitlines())}
DEX = tuple(CATALOG["dex"])
PATCHES = ROOT / CATALOG["patches"]
PATCH = runpy.run_path(str(ROOT / "patch-waze.py"))
MANIFEST = runpy.run_path(str(ROOT / "tools/patch-manifest.py"))["add_connection_service"]

CLASS = re.compile(r"^\.class .*?L([^;]+);", re.M)
PARENT = re.compile(r"^\.(?:super|implements) L([^;]+);", re.M)
MEMBER = re.compile(r"^\.(?:field|method) (.+)$", re.M)
REFERENCE = re.compile(r"L([\w$/]+);->([^\s,]+)")
EXTERNAL = ("java/", "android/", "javax/", "Moto2")


def external(owner):
    # Waze ships this obfuscated FragmentManager in its own DEX.
    return owner.startswith(EXTERNAL) and owner != "android/support/v4/app/bv"


def check_signers(output):
    digests = re.findall(r"^Signer #\d+ certificate SHA-256 digest: (\S+)", output, re.M)
    if digests != [CERT]:
        raise ValueError("Certificado incompatível ou ausente")


def sha(stream):
    h = hashlib.sha256()
    for block in iter(lambda: stream.read(1024 * 1024), b""):
        h.update(block)
    return h.hexdigest()


def compare_hash(actual, wanted):
    if actual != wanted:
        raise ValueError(f"SHA-256 esperado {wanted}, encontrado {actual}")


def validate_library(source):
    compare_hash(hashlib.sha256(source).hexdigest(), NATIVE["inputSha256"])
    if CACHE_QUERY not in source:
        raise ValueError("Unexpected tile cache query")


def check_popup_resources(dump):
    resources = dict(re.findall(r"^\s*resource (0x[0-9a-f]+) (\S+)", dump, re.M))
    for key, name in PACKAGES["map.popup_resources"]["resources"].items():
        if resources.get(key) != name:
            raise ValueError(f"Expected {key} {name}, found {resources.get(key)}")


def check_pause_panel(dump, read_layout):
    panel = PACKAGES["navigation.pause_panel"]
    ids = {name: value for value, name in re.findall(r"^\s*resource (0x[0-9a-f]+) (\S+)", dump, re.M)}
    for name in [panel["layout"], *panel["views"]]:
        if name not in ids:
            raise ValueError(f"Missing pause panel resource {name}")
    block = dump.split("resource " + ids[panel["layout"]] + " ")[1].split("resource ")[0]
    files = re.findall(r"\(file\) (\S+\.xml)", block)
    if not files:
        raise ValueError("Missing ETA layout XML")
    for path in files:
        stack, views, children, types = [], {}, {}, {}
        for line in read_layout(path).splitlines():
            element = re.match(r"^(\s*)E: (\S+)", line)
            if element:
                depth = len(element[1])
                while stack and stack[-1][0] >= depth:
                    stack.pop()
                parent = stack[-1][1] if stack else None
                node = len(children)
                children[node] = []
                types[node] = element[2]
                if parent is not None:
                    children[parent].append(node)
                stack.append((depth, node, element[2], parent))
            elif stack and ":id(" in line:
                views[line.split("=@")[-1].strip()] = stack[-1]
        for name, expected in panel["views"].items():
            if ids[name] not in views or views[ids[name]][2] != expected:
                raise ValueError(f"{path}: missing or changed {name}")
        _, stop, _, row = views[ids["id/btnStopNav"]]
        _, go, _, other = views[ids["id/btnGo"]]
        if (types.get(row) != "LinearLayout" or row != other
                or children[row].index(go) != children[row].index(stop) + 1
                or views[ids["id/lblStopNav"]][3] != stop):
            raise ValueError(f"{path}: changed ETA button hierarchy")


def check_packages(folder, report, popup_ids=None):
    base = folder / "waze.apk"
    if not base.exists():
        base = folder / "base.apk"
    arm = folder / NATIVE["split"]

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
            if INTEGRATION_DEX in apk.namelist():
                raise ValueError(f"{INTEGRATION_DEX} já ocupado pelo Waze")

    def check_popup():
        tool = Path(os.environ["ANDROID_HOME"]) / "build-tools/36.0.0/aapt2"
        result = subprocess.run([tool, "dump", "resources", base], capture_output=True,
                                encoding="utf8", errors="replace")
        if result.returncode:
            raise ValueError(result.stderr)
        if popup_ids is not None:
            for value, name in re.findall(r"^\s*resource (0x[0-9a-f]+) (\S+)", result.stdout, re.M):
                if name in PACKAGES["map.popup_resources"]["resources"].values():
                    popup_ids.setdefault(name, []).append(value)
        check_popup_resources(result.stdout)

    def check_pause():
        tool = Path(os.environ["ANDROID_HOME"]) / "build-tools/36.0.0/aapt2"

        def dump(*args):
            result = subprocess.run([tool, "dump", *args, base], capture_output=True,
                                    encoding="utf8", errors="replace")
            if result.returncode:
                raise ValueError(result.stderr)
            return result.stdout

        check_pause_panel(dump("resources"), lambda path: dump("xmltree", "--file", path))

    def check_arm():
        with ZipFile(arm) as apk, apk.open(NATIVE["library"]) as lib:
            validate_library(lib.read())

    for label, ids, check in [
        (base.name, PACKAGES["package.base"]["ids"], check_base),
        ("AndroidManifest.xml / patch-manifest.py", PACKAGES["manifest.service"]["ids"], check_manifest),
        ("DEX / build.py", PACKAGES["package.dex"]["ids"], check_dex),
        ("libwaze.so / patch-waypoint-native.js", PACKAGES["native.arm64"]["ids"], check_arm),
        ("Map popup resources", PACKAGES["map.popup_resources"]["ids"], check_popup),
        ("ETA pause panel", PACKAGES["navigation.pause_panel"]["ids"], check_pause),
    ]:
        try:
            check()
        except (OSError, BadZipFile, KeyError, ValueError, RuntimeError, struct.error) as error:
            report(label, ids, [str(error)])
        else:
            report(label, ids, [])
    return base


class Smali:
    def __init__(self, decoded, inputs=None):
        self.roots = sorted(p for p in decoded.glob("smali*") if p.is_dir())
        self.local = {}
        self.inputs = inputs

    @lru_cache(maxsize=None)
    def original(self, name):
        result = None
        for root in self.roots:
            path = root / (name + ".smali")
            if path.is_file():
                text = path.read_text(encoding="utf8")
                match = CLASS.search(text)
                if match and match[1] == name:
                    if result is not None:
                        raise ValueError(f"Duplicate class across DEX files: {name}")
                    result = text
                    if self.inputs is not None:
                        key = root.name + "/" + name + ".smali"
                        digest = PATCH["digest"](text)
                        if self.inputs.setdefault(key, digest) != digest:
                            raise ValueError(f"Dependency changed during analysis: {name}")
        return result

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
            if current in seen or external(current):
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
                if name.startswith("L") and not external(name[1:]):
                    name = name[1:-1]
                    errors.add(self.validate(name))
            for name, member in REFERENCE.findall(line):
                if external(name):
                    continue
                static = line.startswith(("invoke-static", "sget", "sput"))
                errors.add(self.validate(name, member, static))
        return sorted(errors - {None})


def check_bridge(source, contract):
    owner, method = contract.split("->")
    if not re.search(r"^\.class public (?:\S+ )*L" + re.escape(owner) + r";\s*$", source, re.M):
        return [f"Missing public bridge class: {owner}"]
    for declaration in MEMBER.findall(source):
        *flags, signature = declaration.split()
        if signature == method and {"public", "static"}.issubset(flags):
            return []
    return [f"Missing public static bridge method: {contract}"]


def missing_guidance(enum, contract):
    return missing_roundabouts(enum, contract) + [
        name for name in contract["guidanceNames"] if f'"{name}"' not in enum]


def missing_roundabouts(enum, contract):
    return [name for name in contract["roundaboutNames"] if f'"{name}"' not in enum]


def check_alert_values(index, contract):
    source = index.original(contract["alertEnum"]) or ""
    fields = dict(re.findall(r"^\.field public static final (\w+):I = (0x[0-9a-fA-F]+|[0-9]+)$", source, re.M))
    return [f"Expected {name} = {value}" for name, value in contract["alertValues"].items()
            if name not in fields or int(fields[name], 0) != value]


def check_smali(decoded, report, *, patched=False, project=None, inputs=None):
    index = Smali(decoded, inputs)
    if project is None:
        catalog = CATALOG
        patches, contracts, reflection = PATCHES, CATALOG["smali"], REFLECTION
    else:
        catalog = json.loads((project / "dependencies.json").read_bytes(), object_pairs_hook=unique_keys)
        patches, contracts = project / catalog["patches"], catalog["smali"]
        reflection = {key: (row["ids"], "\n".join(row["contracts"]))
                      for key, row in catalog["reflection"].items()}
    by_stem = {row["stem"]: row for row in contracts.values()}
    edits = json.loads((patches / "edits.json").read_text(encoding="utf8"))
    additions = {}
    for path in sorted((patches / "added").rglob("*.smali")):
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
        contract = by_stem[path.stem]
        if "roundaboutNames" in contract and "LMoto2Waze;->onInstruction(" in inserted:
            turns = re.findall(r"invoke-virtual \{p1\}, [^\n]+?\(\)L(com/waze/navigate/\w+);\s+move-result-object p1", inserted)
            enum = index.original(turns[0]) if len(turns) == 1 else None
            errors.extend("Missing maneuver: " + name for name in missing_guidance(enum or "", contract))
        report(relative, by_stem[path.stem]["ids"], errors)

    for path, name in additions.items():
        errors = index.references(index.local[name])
        if path.stem == "Moto2RouteMarkers":
            cases = re.search(r"->getInstructionCase\(\)L([^;]+);", index.local[name])
            enum = index.original(cases[1]) if cases else None
            missing = missing_roundabouts(enum or "", contracts["navigation.instructions"])
            errors.extend("Missing route maneuver: " + turn for turn in missing)
        if "alertValues" in by_stem[path.stem]:
            errors.extend(check_alert_values(index, by_stem[path.stem]))
        bridge = by_stem[path.stem].get("publicStaticBridge")
        if bridge:
            errors.extend(check_bridge(index.local[name], bridge))
        if patched:
            target = decoded / path.relative_to(patches / "added")
            try:
                compare_hash(PATCH["digest"](target.read_text(encoding="utf8")),
                             PATCH["digest"](index.local[name]))
            except (OSError, ValueError) as error:
                errors.append(str(error))
        elif index.original(name) is not None:
            errors.append(f"classe já existente L{name};")
        report(str(path.relative_to(patches)), by_stem[path.stem]["ids"], errors)

    for title, (ids, contracts) in reflection.items():
        errors = set()
        row = catalog["reflection"].get(title, {})
        for owner, values in row.get("requiredStrings", {}).items():
            source = index.original(owner) or ""
            literals = set(re.findall(r'^\s*const-string(?:/jumbo)?\s+[vp]\d+,\s*"([^"]*)"', source, re.M))
            for value in values:
                if value not in literals:
                    errors.add(f'Missing string "{value}" in {owner}')
        for line in contracts.strip().splitlines():
            name, *members = line.split()
            for member in members or [""]:
                errors.add(index.validate(name, member.lstrip("+"), member.startswith("+"), True))
        report(title, ids, sorted(errors - {None}))


def assemble_subset(decoded, stage, apktool, *, project=None):
    """Patch a private subset and check every edited DEX before packaging."""
    work = stage / "subset"
    patches = PATCHES if project is None else project / CATALOG["patches"]
    edits = json.loads((patches / "edits.json").read_text(encoding="utf8"))
    for relative in edits:
        destination = work / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(decoded / relative, destination)
    subprocess.run([sys.executable, (project or ROOT) / "patch-waze.py", work], check=True)
    for relative, patch in edits.items():
        compare_hash(PATCH["digest"]((work / relative).read_text(encoding="utf8")),
                     patch["outputSha256"])
    for source in (patches / "added").rglob("*.smali"):
        copy = work / source.relative_to(patches / "added")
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

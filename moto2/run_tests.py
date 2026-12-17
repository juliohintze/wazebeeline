"""Run local suites for one Waze version. Never install or contact a device."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import traceback
import unittest
from unittest.mock import patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
BUILD = ROOT / "build"
sys.path.insert(0, str(ROOT / "tests"))
import compatibility as checks

VERSION = checks.VERSION



def inventory():
    doc = (ROOT.parent / "docs/features.md").read_text(encoding="utf8")
    ids = re.findall(r"^\| ([A-Z]+-\d+) \|", doc, re.M)
    if not ids or len(ids) != len(set(ids)):
        raise ValueError("Inventário vazio ou com IDs duplicados")
    return ids


def labels(name):
    return [f"{prefix}-{number}" for prefix, number in
            re.findall(r"(?:^|[._])([A-Z]+)(\d{2})(?=_|$)", name)]


def coverage(ids, rows):
    result = {}
    for key in ids:
        linked = [r for r in rows if key in r["ids"]]
        passed = {r["suite"] for r in linked if r["status"] == "passed"}
        level = ("partial" if passed & {"jvm", "integration", "python"} else
                 "structural" if "structure" in passed else "none")
        result[key] = dict(level=level, checks=[r["name"] for r in linked],
                           failed=any(r["status"] == "failed" for r in linked))
    return result


def python_tests(add):
    class Result(unittest.TestResult):
        def addSuccess(self, test):
            super().addSuccess(test)
            add("python", test.id(), labels(test.id()))

    result = Result()
    unittest.defaultTestLoader.discover(str(ROOT / "tests")).run(result)
    for test, error in result.failures + result.errors:
        add("python", test.id(), labels(test.id()), "failed", error)
    for test, reason in result.skipped:
        add("python", test.id(), labels(test.id()), "skipped", reason)
    for test in result.unexpectedSuccesses:
        add("python", test.id(), [], "failed", "unexpected success")


def java_tests(add):
    cmd = [sys.executable, ROOT / "run-unit-tests.py", "--events"]
    run = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    events = [line.split("\t") for line in run.stdout.splitlines() if line.startswith("JVM\t")]
    for _, status, name in events:
        add("jvm", name, labels(name), status, run.stderr if status == "failed" else "")
    if not events or (run.returncode and not any(e[1] == "failed" for e in events)):
        reason = run.stderr or run.stdout or "JUnit sem resultados"
        missing = any(s in reason for s in ("Set ANDROID_HOME", "Set JUNIT_JAR", "Set HAMCREST_JAR"))
        add("jvm", "JUnit", [], "skipped" if missing else "failed", reason)


def suites(add, decoded):
    apktool = os.getenv("APKTOOL_JAR", BUILD / "local-tools/apktool_3.0.3.jar")

    def report(label, ids, errors):
        add("structure", label, ids.split(), "failed" if errors else "passed", "\n".join(errors))

    base = checks.check_packages(checks.APKS, report)
    with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        stage = Path(tmp)
        if decoded is None:
            try:
                decoded = checks.decode(base, apktool, stage)
            except (OSError, subprocess.CalledProcessError):
                python_tests(add)
                raise
        with patch.dict(os.environ, MOTO2_DECODED=str(decoded)):
            python_tests(add)
        checks.check_smali(decoded, report)
        checks.assemble_subset(decoded, stage, apktool)
        add("integration", "patch + AssembleSmali", ["APK-01"])


def package_code(line, name, version, base_code):
    fields = dict(re.findall(r"(\w+)='([^']*)'", line))
    code = fields.get("versionCode")
    if fields.get("name") != "com.waze" or not code:
        raise ValueError(f"Pacote inválido em {name}")
    if name == "base.apk":
        if fields.get("versionName") != version or fields.get("split"):
            raise ValueError(f"Base incompatível com {version}")
    elif code != base_code or fields.get("split") != name[6:-4]:
        raise ValueError(f"Split incompatível em {name}")
    return code


def check_payload(folder):
    with ZipFile(checks.APKS / "base.apk") as original, ZipFile(folder / "base.apk") as base:
        manifest = "AndroidManifest.xml"
        names = base.namelist()
        for name in [manifest, checks.INTEGRATION_DEX, *(f"classes{i}.dex" for i in checks.DEX)]:
            if names.count(name) != 1 or not base.getinfo(name).file_size:
                raise ValueError(f"Missing, duplicate or empty {name}")
        if base.read(manifest) != checks.MANIFEST(original.read(manifest)):
            raise ValueError("Unexpected signed manifest")
        for i in checks.DEX:
            name = f"classes{i}.dex"
            with original.open(name) as before, base.open(name) as after:
                if checks.sha(before) == checks.sha(after):
                    raise ValueError(f"Unmodified {name}")
    with ZipFile(folder / checks.NATIVE["split"]) as arm:
        name = checks.NATIVE["library"]
        if arm.namelist().count(name) != 1:
            raise ValueError(f"Expected exactly one {name}")
        with arm.open(name) as lib:
            checks.compare_hash(checks.sha(lib), checks.NATIVE["outputSha256"])


def signed_apks(version, folder, add):
    if not folder:
        options = list(BUILD.glob(f"waze-{version}-*/signed"))
        folder = max(options, key=lambda p: p.stat().st_mtime if p.exists() else 0, default=None)
    ids = ["APK-01", "APK-02"]
    if not folder or not folder.is_dir() or not os.getenv("ANDROID_HOME"):
        add("integration", "APKs", ids, "skipped", "Faltam APKs assinados ou ANDROID_HOME")
        return
    tools = Path(os.environ["ANDROID_HOME"]) / "build-tools/36.0.0"
    java = Path(os.environ["JAVA_HOME"]) / "bin/java" if os.getenv("JAVA_HOME") else "java"
    for tool in (tools / "aapt", tools / "zipalign", java):
        if not shutil.which(str(tool)):
            add("integration", "APKs", ids, "skipped", f"Falta {tool}")
            return
    if not (tools / "lib/apksigner.jar").is_file():
        add("integration", "APKs", ids, "skipped", "Falta apksigner.jar")
        return
    names = ["base.apk", *sorted(set(checks.HASHES) - {"base.apk"})]
    code = None
    for name in names:
        apk = folder / name
        if not apk.is_file():
            raise ValueError(f"Falta {apk}")
        info = subprocess.check_output([tools / "aapt", "dump", "badging", apk], errors="replace")
        code = package_code(info.splitlines()[0], name, version, code)
        subprocess.run([tools / "zipalign", "-c", "-P", "16", "4", apk], check=True)
        result = subprocess.run([java, "-jar", tools / "lib/apksigner.jar",
                                 "verify", "--print-certs", apk], capture_output=True, text=True)
        if result.returncode:
            raise ValueError(f"{apk}: {result.stdout} {result.stderr}")
        checks.check_signers(result.stdout)
    check_payload(folder)
    add("integration", str(folder.resolve()), ids)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", nargs="?", default=VERSION, choices=[VERSION])
    parser.add_argument("--signed", type=Path)
    parser.add_argument("--decoded", type=Path)
    args = parser.parse_args()
    ids = inventory()
    BUILD.mkdir(exist_ok=True)
    rows = []

    def add(suite, name, linked, status="passed", detail=""):
        rows.append(dict(suite=suite, name=name, ids=linked, status=status, detail=detail))

    for name, action in [("jvm", lambda: java_tests(add)),
                         ("compatibility", lambda: suites(add, args.decoded)),
                         ("integration", lambda: signed_apks(args.version, args.signed, add))]:
        try:
            action()
        except (Exception, SystemExit):
            add(name, name, ["APK-01","APK-02"] if name == "integration" else [],
                "failed", traceback.format_exc())

    report = coverage(ids, rows)
    counts = Counter(item["level"] for item in report.values())
    unknown = sorted({key for r in rows for key in r["ids"]} - set(ids))
    hardware = "Aparelho e Moto II não exercitados"
    lines = [f"Waze {args.version} | {hardware}", f"{len(ids)} IDs | {dict(counts)}"]
    for suite in sorted({r["suite"] for r in rows}):
        lines.append(f"{suite} {dict(Counter(r['status'] for r in rows if r['suite'] == suite))}")
    for key, item in report.items():
        flag = " FALHA" if item["failed"] else ""
        lines.append(f"{key} {item['level']}{flag} | " + ", ".join(item["checks"]))
    lines.extend(f"{r['status']} {r['name']} {r['detail']}" for r in rows if r["status"] != "passed")
    if unknown:
        lines.append(f"IDs desconhecidos {unknown}")
    path = BUILD / f"coverage-{args.version}"
    data = dict(version=args.version, hardware=dict(status="skipped", reason=hardware),
                counts=counts, scenarios=report, checks=rows, unknown=unknown)
    Path(str(path)+".json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8")
    Path(str(path)+".txt").write_text("\n".join(lines)+"\n", encoding="utf8")
    print("\n".join(lines))
    print(path)
    if unknown or counts["none"] or any(r["status"] == "failed" for r in rows):
        return 1
    return 2 if any(r["status"] == "skipped" for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())

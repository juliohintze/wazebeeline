"""Run local suites for one Waze version. Never install or contact a device."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
import traceback
import unittest

ROOT = Path(__file__).resolve().parent
BUILD = ROOT / "build"
BASE = "5.28.5.0"
NEW = "5.29.5.0"
PORT = ROOT / "ports" / NEW
CERT = "b81f5e5839ecbff5b8bddaf799041e6439b6c84bf5f7c3cc0c8a29dafa9d2b25"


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


def java_tests(add, sources, extra):
    cmd = [sys.executable, ROOT / "run-unit-tests.py", "--events", "--sources", sources]
    if extra:
        cmd.extend(["--extra", extra])
    run = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    events = [line.split("\t") for line in run.stdout.splitlines() if line.startswith("JVM\t")]
    for _, status, name in events:
        add("jvm", name, labels(name), status, run.stderr if status == "failed" else "")
    if not events or (run.returncode and not any(e[1] == "failed" for e in events)):
        reason = run.stderr or run.stdout or "JUnit sem resultados"
        missing = any(s in reason for s in ("Set ANDROID_HOME", "Set JUNIT_JAR", "Set HAMCREST_JAR"))
        add("jvm", "JUnit", [], "skipped" if missing else "failed", reason)


def structural_rows(rows, add):
    if not rows:
        raise ValueError("Nenhum contrato verificado")
    for row in rows:
        add("structure", row["check"], row["ids"], "failed" if row["errors"] else "passed",
            "\n".join(row["errors"]))


def suites(version, add):
    ref = BUILD / "compat-original"
    candidate = BUILD / ("original-" + NEW)
    if version == BASE:
        java_tests(add, ROOT, None)
        cmd = [sys.executable, ROOT / "tests/compatibility.py", "--json"]
        if ref.is_dir():
            cmd.extend(["--decoded", ref])
        run = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
        if not run.stdout:
            raise RuntimeError(run.stderr)
        structural_rows(json.loads(run.stdout), add)
    else:
        for folder in (ref, candidate):
            if not folder.is_dir():
                for suite in ("structure", "jvm", "integration"):
                    add(suite, "prepare", [], "skipped", f"Falta {folder}")
                return
        port = runpy.run_path(str(PORT / "prepare.py"))
        with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
            stage = Path(tmp)
            status = port["review"](ref, candidate, stage)
            structural_rows(json.loads((stage / "review.json").read_text(encoding="utf8")), add)
            if not status:
                java_tests(add, stage, PORT / "WaypointRequestTest.java")
                port["verify"](stage, candidate, run_tests=False)
                add("integration", "patch + AssembleSmali", ["APK-01"])
            else:
                add("jvm", "prepare", [], "skipped", "Contratos incompatíveis")


def check_signers(output):
    digests = re.findall(r"^Signer #\d+ certificate SHA-256 digest: (\S+)", output, re.M)
    if digests != [CERT]:
        raise ValueError("Certificado incompatível ou ausente")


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


def signed_apks(version, folder, add):
    if not folder:
        options = ([ROOT / "test-apks"] if version == BASE else
                   list(BUILD.glob(f"port-{NEW}-*/signed")))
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
    names = ["base.apk", "split_config.arm64_v8a.apk", "split_config.en.apk",
             "split_config.pt.apk", "split_config.xxhdpi.apk"]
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
        check_signers(result.stdout)
    add("integration", str(folder.resolve()), ids)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", choices=[BASE, NEW])
    parser.add_argument("--signed", type=Path)
    args = parser.parse_args()
    ids = inventory()
    BUILD.mkdir(exist_ok=True)
    rows = []

    def add(suite, name, linked, status="passed", detail=""):
        rows.append(dict(suite=suite, name=name, ids=linked, status=status, detail=detail))

    for name, action in [("python", lambda: python_tests(add)),
                         ("compatibility", lambda: suites(args.version, add)),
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

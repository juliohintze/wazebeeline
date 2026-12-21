"""Coordinate local Waze upgrade checks without installing or editing the app."""
import argparse
from hashlib import sha256
import json
import os
import re
from collections import Counter, defaultdict
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import BadZipFile

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"
sys.path.insert(0, str(ROOT / "tests"))
import compatibility as c
import migration
import native_analysis
import proposals
import review_benchmark
import adaptation
import staging


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT.parent, text=True).strip()


def checkpoint():
    if git("status", "--porcelain"):
        raise ValueError("Commit the intended changes before creating a checkpoint.")
    head = git("rev-parse", "HEAD")
    tag = f"pre-upgrade-{c.VERSION}-{head[:12]}"
    if git("tag", "--list", tag):
        if git("rev-parse", f"refs/tags/{tag}^{{commit}}") != head:
            raise ValueError(f"Existing tag points elsewhere: {tag}")
    else:
        git("tag", tag, head)
    print(tag)


def save(path, data):
    with path.open("x", encoding="utf8") as output:
        json.dump(data, output, ensure_ascii=False, indent=2)
        output.write("\n")


def export_review(report, folder):
    save(folder / "report.json", report)
    tasks = []

    def add(kind, label, ids, content):
        name = f"{kind}-{len(tasks)+1:03d}.json"
        response = proposals.contract(kind, content)
        save(folder / name, {**content, "version": c.VERSION, "review_only": True, "response": response})
        tasks.append(dict(kind=kind, label=label, ids=ids, file=name, task_id=response["task_id"],
                          sha256=sha256((folder / name).read_bytes()).hexdigest()))

    for site in report["sites"]:
        selector = f"{site['dependency']}:{site['index']}"
        context = migration.site_context(report, selector)
        add("site", selector, site["ids"], context)
    for change in report["changes"]:
        hints = {key: (c.CATALOG["smali"].get(key) or c.CATALOG["reflection"][key])["review"]
                 for key in change["dependencies"]}
        add("method", change["original"]["method"], change["ids"], dict(change=change, hints=hints))
    for check in report["checks"]:
        if check["errors"]:
            add("check", check["check"], check["ids"], dict(check=check))
    if "native" in report:
        native = report["native"]
        for key, routine in native["routines"].items():
            packet = {**native, "routines": {key: routine}}
            add("native", key, c.PACKAGES["native.arm64"]["ids"].split(), dict(native=packet))
    index = dict(format=proposals.FORMAT, version=c.VERSION, reference=report["reference"], candidate=report["candidate"],
                 mode=report["mode"], review_ids=report["review_ids"], packages=report["packages"],
                 review_only=True, tasks=tasks)
    if report["mode"] == review_benchmark.MODE:
        index["seed"] = report["seed"]
    save(folder / "index.json", index)


def summary(report):
    groups = defaultdict(list)
    affected = defaultdict(set)
    for check in report["checks"]:
        for error in check["errors"]:
            cause = "hash" if "SHA-256" in error else "failure"
            groups[cause].append(dict(check=check["check"], error=error))
            affected[cause].update(check["ids"])
    for site in report["sites"]:
        groups[site["status"]].append(f"{site['dependency']}:{site['index']}")
        affected[site["status"]].update(site["ids"])
    for row in report["changes"]:
        cause = "method_" + row["change"]
        groups[cause].append(row["original"]["method"])
        affected[cause].update(row["ids"])
    direct = affected["failure"] | affected["ambiguous"] | affected["unresolved"]
    indirect = set().union(*(ids for cause, ids in affected.items() if cause.startswith("method_"))) - direct
    preventive = affected["hash"] - direct - indirect
    routines = report.get("native", {}).get("routines", {})
    return dict(exit_code=int(bool(report["review_ids"])),
                status="review_required" if report["review_ids"] else "clear",
                causes={key: dict(count=len(items), items=items, affected_ids=sorted(affected[key]))
                        for key, items in groups.items()},
                impact=dict(direct=sorted(direct), hash_only=sorted(preventive), indirect=sorted(indirect)),
                native_states=Counter(row["status"] for row in routines.values()))


def analyze(args):
    candidate = args.candidate.resolve(strict=True)
    if not candidate.is_dir():
        raise ValueError("Expected an APK or decoded directory")
    reference = args.reference.resolve(strict=True)
    decoded = bool(c.Smali(candidate).roots) and not args.native_only
    if not decoded and not (candidate / c.NATIVE["split"]).is_file():
        raise ValueError(f"Missing {c.NATIVE['split']} in {candidate}")
    if not args.native_only and not c.Smali(reference).roots:
        base = reference / "waze.apk"
        if not base.is_file():
            base = reference / "base.apk"
        with base.open("rb") as source:
            c.compare_hash(c.sha(source), c.HASHES["base.apk"])
    report = migration.run(argparse.Namespace(candidate=candidate, reference=reference,
                           apktool=args.apktool, post_patch=None, native_only=args.native_only))
    if report["packages"]:
        report["apk_sha256"] = {}
        for apk in sorted(candidate.glob("*.apk")):
            with apk.open("rb") as source:
                report["apk_sha256"][apk.name] = c.sha(source)
    BUILD.mkdir(exist_ok=True)
    version = re.search(r"(?<![0-9.])\d+(?:\.\d+){3}(?![0-9.])", candidate.name)
    target = f"to-{version[0]}-" if version else ""
    folder = Path(tempfile.mkdtemp(prefix=f"upgrade-{c.VERSION}-{target}", dir=BUILD))
    report["summary"] = summary(report)
    export_review(report, folder)
    if args.json:
        print(json.dumps(dict(index=str(folder / "index.json"), report=str(folder / "report.json"),
                              review_ids=report["review_ids"], mode=report["mode"],
                              packages=report["packages"], **report["summary"])))
    else:
        migration.display(report)
        print(folder / "index.json")
    return int(bool(report["review_ids"]))


def verify(decoded=None, signed=None):
    for name, digest in c.HASHES.items():
        with (c.APKS / name).open("rb") as source:
            c.compare_hash(c.sha(source), digest)
    native = native_analysis.analyze(c.APKS)
    if native["errors"]:
        raise ValueError("\n".join(native["errors"]))
    command = [sys.executable, ROOT / "run_tests.py"]
    for flag, path in (("--decoded", decoded), ("--signed", signed)):
        if path is not None:
            if not path.is_dir():
                raise ValueError(f"Missing directory for {flag}: {path}")
            command.extend([flag, path.resolve()])
    return subprocess.run(command).returncode


def build_and_verify():
    sys.path.insert(0, str(ROOT))
    import build
    stage = build.build(c.APKS)
    result = verify(stage / "decoded", stage / "signed")
    if result == 0:
        print(stage / "signed")
    return result


def retry(args):
    report, packets = proposals.retry(args.index, args.rounds, args.max_attempts)
    BUILD.mkdir(exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix=f"review-{c.VERSION}-", dir=BUILD))
    queue = folder / "pending"
    queue.mkdir()
    for name, packet in packets.items():
        save(queue / name, packet)
    save(folder / "report.json", report)
    summary = {key: len(report[key]) for key in ("pending", "manual", "exhausted", "decisions")}
    print(json.dumps(dict(**summary, review_only=True, complete=report["complete"],
                          report=str(folder / "report.json"), queue=str(queue))))
    return int(not report["complete"] or bool(report["manual"]))


def certificate(apk):
    jar = Path(os.environ["ANDROID_HOME"]) / "build-tools/36.0.0/lib/apksigner.jar"
    java = Path(os.environ["JAVA_HOME"]) / "bin/java"
    output = subprocess.check_output([java, "-jar", jar, "verify", "--print-certs", apk],
                                     text=True, encoding="utf8", errors="replace")
    signers = re.findall(r"^Signer #\d+ certificate SHA-256 digest: ([0-9a-f]{64})$", output, re.M)
    if len(signers) != 1:
        raise ValueError(f"Expected a single verified signer for {apk}")
    return signers[0]


def device_signer(serial):
    adb = ["adb"] + (["-s", serial] if serial else [])
    paths = subprocess.check_output([*adb, "shell", "pm", "path", "com.waze"], text=True)
    bases = re.findall(r"^package:(/[^ \r\n]+/base\.apk)$", paths, re.M)
    if len(bases) != 1:
        raise ValueError("Could not identify one installed Waze base APK")
    BUILD.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        apk = Path(tmp) / "installed.apk"
        subprocess.run([*adb, "pull", bases[0], apk], stdout=subprocess.PIPE, check=True)
        installed = certificate(apk)
    original = c.APKS / "base.apk"
    with original.open("rb") as source:
        c.compare_hash(c.sha(source), c.HASHES["base.apk"])
    identity = "integrated" if installed == c.CERT else "original" if installed == certificate(original) else "unknown"
    return dict(signer=identity, installed_sha256=installed, expected_sha256=c.CERT,
                compatible=installed == c.CERT,
                warning=None if installed == c.CERT else "Signature mismatch. Stop before updating Waze.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    signer = commands.add_parser("device-signer", help="Read installed Waze signer over ADB without installing")
    signer.add_argument("--serial")
    commands.add_parser("checkpoint", help="Tag a clean local commit before changing releases")
    comparison = commands.add_parser("analyze", help="Compare originals and export local review tasks")
    comparison.add_argument("candidate", type=Path)
    comparison.add_argument("--reference", type=Path, default=c.APKS)
    comparison.add_argument("--native-only", action="store_true")
    comparison.add_argument("--json", action="store_true", help="Print report paths and summary as JSON")
    comparison.add_argument("--apktool", default=os.getenv("APKTOOL_JAR", BUILD / "local-tools/apktool_3.0.3.jar"))
    checks = commands.add_parser("verify", help="Check all catalog inputs and run local regression suites")
    checks.add_argument("--decoded", type=Path)
    checks.add_argument("--signed", type=Path)
    commands.add_parser("build", help="Build the catalog release and verify that exact staging directory")
    adapt = commands.add_parser("adapt", help="Preview or assemble an isolated smali overlay")
    adapt.add_argument("decoded", type=Path)
    adapt.add_argument("index", type=Path, nargs="?")
    adapt.add_argument("responses", type=Path, nargs="*")
    adapt.add_argument("--historical", action="store_true")
    adapt.add_argument("--old", type=Path, default=BUILD / "compat-original",
                       help="Original 5.28.5.0 decode for historical register evidence")
    adapt.add_argument("--approve", metavar="PLAN_SHA256")
    adapt.add_argument("--apktool", default=os.getenv("APKTOOL_JAR", BUILD / "local-tools/apktool_3.0.3.jar"))
    stage = commands.add_parser("stage", help="Preview or assemble a complete isolated smali patch set")
    stage.add_argument("decoded", type=Path)
    stage.add_argument("index", type=Path, nargs="?")
    stage.add_argument("responses", type=Path, nargs="*")
    stage.add_argument("--control", action="store_true", help="Replay the unchanged catalog without proposals")
    stage.add_argument("--approve", metavar="PLAN_SHA256")
    stage.add_argument("--apktool", default=os.getenv("APKTOOL_JAR", BUILD / "local-tools/apktool_3.0.3.jar"))
    validation = commands.add_parser("validate", help="Check JSON review decisions without applying them")
    validation.add_argument("index", type=Path)
    validation.add_argument("responses", type=Path, nargs="+")
    validation.add_argument("--complete", action="store_true", help="Require a decision for every task")
    correction = commands.add_parser("retry", help="Replay answer folders and export outstanding tasks")
    correction.add_argument("index", type=Path)
    correction.add_argument("rounds", type=Path, nargs="+", help="Response directories, oldest first")
    correction.add_argument("--max-attempts", type=int, default=3)
    benchmark = commands.add_parser("benchmark", help="Prepare blinded historical review packets offline")
    benchmark.add_argument("--old", type=Path, default=BUILD / "compat-original")
    benchmark.add_argument("--new", type=Path, default=BUILD / "original-5.29.5.0")
    benchmark.add_argument("--seed", type=int, default=1)
    scoring = commands.add_parser("score", help="Score offline benchmark answer folders, oldest first")
    scoring.add_argument("index", type=Path)
    scoring.add_argument("rounds", type=Path, nargs="+")
    args = parser.parse_args(argv)
    try:
        if args.action == "device-signer":
            result = device_signer(args.serial)
            print(json.dumps(result))
            return int(not result["compatible"])
        if args.action == "checkpoint":
            checkpoint()
            return 0
        if args.action == "analyze":
            return analyze(args)
        if args.action == "adapt":
            print(json.dumps(adaptation.run(args, BUILD)))
            return 0
        if args.action == "stage":
            result = staging.run(args, BUILD)
            print(json.dumps(result))
            return int(bool(result["blocked"]))
        if args.action == "verify":
            return verify(args.decoded, args.signed)
        if args.action == "validate":
            report = proposals.validate(args.index, args.responses, args.complete)
            print(json.dumps(report, indent=2))
            return int(not report["valid"])
        if args.action == "retry":
            return retry(args)
        if args.action == "benchmark":
            report = review_benchmark.prepare(args.old, args.new, args.seed)
            BUILD.mkdir(exist_ok=True)
            folder = Path(tempfile.mkdtemp(prefix="benchmark-", dir=BUILD))
            export_review(report, folder)
            print(json.dumps(dict(index=str(folder / "index.json"), tasks=len(report["changes"]), seed=args.seed)))
            return 0
        if args.action == "score":
            result = review_benchmark.score(args.index, args.rounds)
            print(json.dumps(result, indent=2))
            return int(not result["passed"])
        return build_and_verify()
    except (OSError, ValueError, KeyError, TypeError, RecursionError, BadZipFile, subprocess.CalledProcessError) as error:
        if args.action in ("adapt", "stage", "validate", "retry", "benchmark", "score") or getattr(args, "json", False):
            print(json.dumps(dict(error=str(error))))
        else:
            print(f"Upgrade incomplete: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

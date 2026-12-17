"""Replay the 5.28.5.0 to 5.29.5.0 migration without importing historical code."""
import argparse
import ast
from io import BytesIO
import json
from pathlib import Path
import subprocess
import zipfile

import migration as m

BUILD = m.c.ROOT / "build"
REVISION = "425f1bc17d6a75bbc3284ce8b8880e60de317dcd"


def replay(old, new, sites=None):
    archive = subprocess.check_output(
        ["git", "archive", "--format=zip", REVISION, "moto2/tests/compatibility.py",
         "moto2/smali-patches"], cwd=m.c.ROOT.parent)
    with zipfile.ZipFile(BytesIO(archive)) as files:
        module = ast.parse(files.read("moto2/tests/compatibility.py"))
        data = {node.targets[0].id: ast.literal_eval(node.value)
                for node in module.body if isinstance(node, ast.Assign)
                and getattr(node.targets[0], "id", None) in ("IMPACT", "REFLECTION")}
        edits = json.loads(files.read("moto2/smali-patches/edits.json"))
        additions = [zipfile.Path(files, name) for name in files.namelist()
                     if name.startswith("moto2/smali-patches/added/") and name.endswith(".smali")]
        targets = m.collect(old, edits, additions, data["REFLECTION"], sites,
                            impact=data["IMPACT"], keys={key: key for key in data["IMPACT"]})
    count, changes = m.compare(old, new, targets)
    if sites is not None:
        m.locate_sites(old, new, sites, changes)
    return count, changes


def same_boundary(lines, point, start, end):
    if point["index"] == start and point["end"] == end:
        return "exact"
    if start != end or point["index"] != point["end"]:
        return None
    lo, hi = sorted((start, point["index"]))
    if all(not s.strip() or s.strip().startswith(".line ") for s in lines[lo:hi]):
        return "equivalent"
    return None


def evaluate_sites(report, sites, new):
    expected = json.loads(Path(__file__).with_name("history-sites.json").read_text(encoding="utf8"))
    results = []
    for site in sites:
        key = f"{Path(site['file']).stem}:{site['index']}"
        case = expected.pop(key)
        outcome = "unresolved"
        if case is None:
            outcome = "removed"
            if site["suggestions"]:
                report["errors"].append(f"Suggested obsolete edit: {key}")
        else:
            path, start, end, required = case
            lines = (new.root / path).read_text(encoding="utf8").splitlines()
            for point in site["suggestions"]:
                if point["file"] == path:
                    match = same_boundary(lines, point, start, end)
                    if match:
                        outcome = match
                        break
            if (required or site["suggestions"]) and outcome == "unresolved":
                report["errors"].append(f"Missed or incorrect edit: {key}")
        results.append(dict(source=key, outcome=outcome, status=site["status"],
                            suggestions=site["suggestions"]))
    if expected:
        report["errors"].append(f"Missing source edits: {sorted(expected)}")
    report["sites"] = results
    for outcome in ("exact", "equivalent", "unresolved", "removed"):
        report["summary"]["sites_" + outcome] = sum(r["outcome"] == outcome for r in results)
    report["summary"]["sites_ambiguous"] = sum(r["status"] == "ambiguous" for r in results)


def resolve(tree, descriptor):
    owner, signature = descriptor[1:].split(";->")
    match = tree.lookup(owner, signature)
    return match is not None and match.location()["method"] == descriptor


def package(descriptor):
    return descriptor.split(";->", 1)[0].rpartition("/")[0]


def evaluate(count, changes, fixture, new):
    rows = {row["original"]["method"]: row for row in changes}
    errors, results = [], []
    if count != 124:
        errors.append(f"Expected 124 historical dependencies, got {count}")
    expected = set()
    for kind, status in (("mappings", "ausente"), ("removed", "ausente"),
                         ("redesigned", "ausente"), ("changed", "alterado"), ("moved", "movido")):
        for source in fixture[kind]:
            if source in expected:
                errors.append(f"Duplicate case: {source}")
            expected.add(source)
            if rows.get(source, {}).get("change") != status:
                errors.append(f"Expected {status}: {source}")
    if len(expected) != 64 or len(rows) != len(changes) or set(rows) - expected:
        errors.append("Unexpected historical change set")
    for source in fixture["removed"]:
        if resolve(new, source):
            errors.append(f"Removed method still present: {source}")
    for source, case in fixture["mappings"].items():
        target = case["target"]
        if not resolve(new, target):
            errors.append(f"Invalid target: {target}")
        candidates = rows.get(source, {}).get("candidates", [])
        names = [item["method"] for item in candidates[:3]]
        rank = names.index(target) + 1 if target in names else None
        ambiguous = m.ambiguous(candidates)
        if names and rank != 1 and not ambiguous:
            errors.append(f"Wrong unambiguous suggestion for {source}: {names[0]}")
        if "maxRank" in case and (rank is None or rank > case["maxRank"]):
            errors.append(f"Lost rank for {source} -> {target}")
        if case.get("clear") and ambiguous:
            errors.append(f"New ambiguity for {source}")
        results.append(dict(source=source, target=target, rank=rank, ambiguous=ambiguous,
                            cross_package=package(source) != package(target),
                            possible_split=rows.get(source, {}).get("possible_split", []),
                            possible_merge=rows.get(source, {}).get("possible_merge", []),
                            suggestions=names))
    moved = [r for r in results if r["cross_package"]]
    summary = dict(methods=count, differences=len(changes), mappings=len(results),
                   cross_package=len(moved),
                   cross_package_first=sum(r["rank"] == 1 for r in moved),
                   first=sum(r["rank"] == 1 for r in results),
                   clear_first=sum(r["rank"] == 1 and not r["ambiguous"] for r in results),
                   top_three=sum(r["rank"] is not None for r in results),
                   missed=sum(r["rank"] is None for r in results),
                   no_suggestion=sum(not r["suggestions"] for r in results))
    return dict(summary=summary, errors=errors, results=results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--old", type=Path, default=BUILD / "compat-original")
    parser.add_argument("--new", type=Path, default=BUILD / "original-5.29.5.0")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    old, new = m.Tree(args.old), m.Tree(args.new)
    if not old.roots or not new.roots:
        parser.error("Provide clean decoded trees with --old and --new (see docs/upgrade-waze.md)")
    sites = []
    count, changes = replay(old, new, sites)
    fixture = json.loads(Path(__file__).with_name("history-5.28-5.29.json").read_text(encoding="utf8"))
    report = evaluate(count, changes, fixture, new)
    evaluate_sites(report, sites, new)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for name, value in report["summary"].items():
            print(f"{name}: {value}")
        for row in report["results"]:
            if row["rank"] != 1 or row["ambiguous"]:
                print(f"Review: {row['source']} -> {row['target']} (rank {row['rank']})")
        for error in report["errors"]:
            print(f"FAIL: {error}")
    return int(bool(report["errors"]))


if __name__ == "__main__":
    raise SystemExit(main())

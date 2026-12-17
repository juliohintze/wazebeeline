"""Prepare review-only overlays from trusted local hooks. Never modify an input tree."""
from collections import defaultdict
from difflib import unified_diff
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

import compatibility as c
import history_check
import migration
import proposals

digest = c.PATCH["digest"]


def hook(edit):
    if edit["start"] != edit["end"] or not all(isinstance(x, str) for x in edit["replacement"]):
        return None
    code = "".join(edit["replacement"])
    if not code.endswith("\n") or not re.fullmatch(
            r"invoke-static \{(?:[vp]\d+(?:, [vp]\d+)*)?\}, LMoto2Waze;->\w+\([^()\n]*\)V", code.strip()):
        return None
    return code


def read_target(root, name):
    if not re.fullmatch(r"smali(?:_classes\d+)?/(?:[\w$-]+/)*[\w$-]+\.smali", name):
        raise ValueError("Invalid smali path")
    path = (root / name).resolve(strict=True)
    if not path.is_relative_to(root) or path.relative_to(root).as_posix() != name:
        raise ValueError("Unexpected target path")
    return path.read_text(encoding="utf8")


def reviewed(index, responses):
    if proposals.parse(index.read_bytes())["mode"] != "compare":
        raise ValueError("Expected a comparison index")
    packets = {}
    tasks = proposals.load_tasks(index, packets)
    report = proposals.validate(index, responses)
    if not report["valid"]:
        raise ValueError(str(report["errors"]))
    patches = proposals.parse((c.PATCHES / "edits.json").read_bytes())
    for answer in report["decisions"]:
        key = answer["task_id"]
        entry, _ = tasks[key]
        if entry["kind"] != "site" or answer["decision"] != "propose":
            raise ValueError("Supply only proposed site responses")
        site = packets[key]["site"]
        label = f"{site['dependency']}:{site['index']}"
        if (entry["label"] != label or site["status"] != "review" or len(site["suggestions"]) != 1
                or not site["original"] or site["anchor"] not in ("entry", "before", "after")):
            raise ValueError(f"Manual placement required: {label}")
        edit, = [e for e in patches[site["file"]]["edits"] if e["start"] == site["index"]]
        if migration.edit_digest(edit) != site.get("edit_sha256"):
            raise ValueError("Patch changed or old packet. Run analyze again.")
        point = answer["target"]
        old_method = site["original"]["method"]
        if (site["static"] != point["static"]
                or old_method.split("(", 1)[1] != point["method"].split("(", 1)[1]):
            raise ValueError("Changed method descriptor requires manual review")
        if any(reg.startswith("v") for reg in site["patch_registers"]) and site["context"] != point["context"]:
            raise ValueError("Changed local register context requires manual review")
        yield label, edit, point


def historical(root, skipped):
    # Replay known placements, never count these as analyzer predictions.
    raw = subprocess.check_output(["git", "show", history_check.REVISION + ":moto2/smali-patches/edits.json"],
                                  cwd=c.ROOT.parent)
    old = proposals.parse(raw)
    current = proposals.parse((c.PATCHES / "edits.json").read_bytes())
    cases = proposals.parse(Path(__file__).with_name("history-sites.json").read_bytes())
    for name, patch in old.items():
        for edit in patch["edits"]:
            label = f"{Path(name).stem}:{edit['start']}"
            case = cases.pop(label)
            if not case or not hook(edit) or not case[3]:
                skipped.append(label)
                continue
            file, start, end, _ = case
            target = current[file]
            known, = [e for e in target["edits"] if e["start"] == start]
            if known["replacement"] != edit["replacement"] or known["end"] != end:
                skipped.append(label)
                continue
            source = read_target(root, file)
            method, = [m for m in migration.methods(file, source) if m.line <= start < m.end]
            yield label, edit, dict(**method.location(), index=start, end=end, source_sha256=target["inputSha256"])
    if cases:
        raise ValueError("Incomplete historical replay")


def prepare(root, rows):
    sources, edits, labels = {}, defaultdict(dict), set()
    for label, edit, point in rows:
        file, start = point["file"], point["index"]
        code = hook(edit)
        if (not code or type(start) is not int or start != point["end"] or label in labels
                or start in edits[file]):
            raise ValueError(f"Unsupported or conflicting insertion: {label}")
        labels.add(label)
        if file not in sources:
            sources[file] = read_target(root, file)
        source = sources[file]
        c.compare_hash(digest(source), point["source_sha256"])
        method, = [m for m in migration.methods(file, source) if m.line <= start < m.end]
        if method.location()["method"] != point["method"] or code.strip() in method.body:
            raise ValueError(f"Wrong method or existing hook: {label}")
        following = next((line for i, line in migration.patch_sites.body(method) if i >= start), "")
        if following.startswith(("move-result", "move-exception", ".locals", ".registers")):
            raise ValueError(f"Unsafe insertion boundary: {label}")
        edits[file][start] = dict(start=start, end=start, replacement=edit["replacement"], label=label)
    if not sources:
        raise ValueError("No insertions selected")
    plan, outputs, diff = {}, {}, []
    for file in sorted(sources):
        source = sources[file]
        patch = dict(inputSha256=digest(source), edits=[edits[file][i] for i in sorted(edits[file])])
        result = c.PATCH["patched_text"](source, patch)
        patch["outputSha256"] = digest(result)
        plan[file], outputs[file] = patch, result
        diff.extend(unified_diff(source.splitlines(True), result.splitlines(True), "a/"+file, "b/"+file))
    return plan, outputs, "".join(diff)


def run(args, build):
    root = args.decoded.resolve(strict=True)
    skipped = []
    if args.historical:
        if args.index or args.responses or c.VERSION != "5.29.5.0":
            raise ValueError("Historical replay requires the 5.29.5.0 catalog and no responses")
        rows = historical(root, skipped)
    else:
        if not args.index or not args.responses:
            raise ValueError("Supply an index and selected site responses")
        rows = reviewed(args.index, args.responses)
    patches, outputs, diff = prepare(root, rows)
    plan = dict(version=c.VERSION, historical=args.historical, review_only=True, skipped=skipped,
                patches=patches, diff_sha256=digest(diff))
    content = json.dumps(plan, sort_keys=True, indent=2) + "\n"
    approval = digest(content)
    if args.approve is not None and args.approve != approval:
        raise ValueError("Plan changed or approval does not match")
    build.mkdir(exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="adapt-", dir=build))
    (folder / "plan.json").write_bytes(content.encode())
    (folder / "changes.diff").write_bytes(diff.encode())
    if args.approve:
        overlay = folder / "overlay"
        for file, result in outputs.items():
            path = overlay / file
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(result.encode())
        java = Path(os.environ["JAVA_HOME"]) / "bin/java" if os.getenv("JAVA_HOME") else "java"
        for dex in sorted(overlay.iterdir()):
            subprocess.run([java, "-cp", args.apktool, c.ROOT / "tools/AssembleSmali.java",
                            dex, folder / (dex.name + ".dex")], check=True, stdout=subprocess.DEVNULL)
        (folder / "assembled.sha256").write_text(approval, encoding="ascii")
    return dict(directory=str(folder), approval=approval, assembled=bool(args.approve),
                insertions=sum(len(p["edits"]) for p in patches.values()), skipped=len(skipped))

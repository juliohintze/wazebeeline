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
import sequences
import route_edits
import predicates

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


def rebind(edit, site, method, start):
    """Move one scalar hook from a forwarded parameter to its proven getter result."""
    old = site["original"]["method"]
    desc = migration.descriptor(old)
    types = site.get("forwarded", [])
    call = re.fullmatch(r"invoke-static \{(p[1-9]\d*)\}, LMoto2Waze;->\w+\(([ZBCSIF])\)V",
                        (hook(edit) or "").strip())
    if (not call or site["anchor"] != "entry" or site["static"] or "static" in method.flags
            or len(types) < 2 or desc != "(" + "".join(types) + ")V"
            or int(call[1][1:]) > len(types) or types[int(call[1][1:])-1] != call[2]):
        raise ValueError("Changed descriptor requires a forwarded scalar entry hook")
    bindings = {}
    if sum(line.startswith("invoke-interface {") and line.endswith(desc)
           for line in migration.instructions(method)) != 1:
        raise ValueError("Expected one interface call matching the old signature")
    migration.unpacked_arguments(method, desc, bindings)
    if call[1] not in bindings:
        raise ValueError("Missing forwarded getter result")
    reg, getter = bindings[call[1]]
    # Positions alone cannot distinguish minutes from another integer.
    if "->onRemainingMinutes(I)V" in call[0]:
        if getter not in {"getMinutes()I", "getCurrentDurationMinutes()I"}:
            raise ValueError("Unknown duration units require manual semantic review")
    elif types.count(call[2]) > 1:
        raise ValueError("Repeated parameter type requires manual semantic review")
    ops = migration.patch_sites.body(method)
    owner = migration.descriptor(method.signature)[1:-2]
    invoke = "invoke-virtual {p1}, " + owner + "->" + getter
    calls = [i for i, (_, line) in enumerate(ops) if line == invoke]
    if (len(calls) != 1 or not re.fullmatch(r"v(?:[0-9]|1[0-5])", reg)
            or getter.split("()")[-1] != call[2]
            or ops[calls[0]+1:calls[0]+2] != [(start-1, "move-result " + reg)]):
        raise ValueError("Ambiguous or misplaced getter result")
    replacement = [line.replace("{"+call[1]+"}", "{"+reg+"}") for line in edit["replacement"]]
    return dict(edit, replacement=replacement), dict(original=old, target=method.location()["method"],
                                                    parameter=call[1], register=reg, getter=getter)


def same_local_context(site, point):
    """Allow an owner rename only on unrelated self-field reads."""
    before, after = site["context"], point["context"]
    if before == after:
        return True
    if site["static"] or set(before) != {"before", "after"}:
        return False
    old = site["original"]["method"].partition("->")[0]
    new = point["method"].partition("->")[0]
    read = re.compile(r"iget-object (v\d+), p0, " + re.escape(old) + r"->\w+:L[\w$/]+;")
    expected = {}
    for side, lines in before.items():
        expected[side] = []
        for line in lines:
            match = read.fullmatch(line)
            if match and match[1] not in site["patch_registers"]:
                line = line.replace(", p0, " + old, ", p0, " + new, 1)
            expected[side].append(line)
    return expected == after


def reviewed(index, responses, review, *, metadata=None, catalog=None):
    if metadata is None:
        metadata = proposals.parse(index.read_bytes())
    if metadata["mode"] != "compare":
        raise ValueError("Expected a comparison index")
    packets = {}
    tasks = proposals.load_tasks(index, packets, index=metadata)
    report = proposals.validate_tasks(tasks, responses)
    if not report["valid"]:
        raise ValueError(str(report["errors"]))
    patches = proposals.parse((c.PATCHES / "edits.json").read_bytes())
    selected = set()
    for answer in report["decisions"]:
        key = answer["task_id"]
        entry, _ = tasks[key]
        if entry["kind"] != "site" or answer["decision"] != "propose":
            raise ValueError("Supply only proposed site responses")
        site = packets[key]["site"]
        if catalog is not None:
            contract = catalog["smali"][site["dependency"]]
            if (contract["stem"] != Path(site["file"]).stem
                    or sorted(contract["ids"].split()) != sorted(site["ids"])):
                raise ValueError("Site disagrees with the source catalog. Analyze again.")
        if (any(packets[key][field] != metadata[field] for field in ("reference", "candidate"))
                or entry["ids"] != site["ids"]):
            raise ValueError("Site metadata disagrees with the analysis index")
        label = f"{site['dependency']}:{site['index']}"
        if entry["label"] != label or site["status"] != "review" or len(site["suggestions"]) != 1:
            raise ValueError(f"Manual placement required: {label}")
        origin = site["file"], site["index"]
        if origin in selected:
            raise ValueError(f"Duplicate source edit: {label}")
        selected.add(origin)
        review[label] = dict(task_id=key, packet_sha256=entry["sha256"],
                             decision_sha256=digest(json.dumps(answer, sort_keys=True)))
        edit, = [e for e in patches[site["file"]]["edits"] if e["start"] == site["index"]]
        if migration.edit_digest(edit) != site.get("edit_sha256"):
            raise ValueError("Patch changed or old packet. Run analyze again.")
        point = answer["target"]
        if site["dependency"] == "native.predicates" and site["anchor"] == "append":
            yield label, edit, dict(point, predicates=True)
            continue
        if migration.patch_sites.route_role(edit):
            yield label, edit, dict(point, route_site=site)
            continue
        if not site["original"] or site["anchor"] not in ("entry", "before", "after"):
            raise ValueError(f"Manual placement required: {label}")
        yield label, edit, dict(point, reviewed_site=site)


def resolve_point(label, edit, point):
    site = point.get("reviewed_site")
    if site:
        old_method = site["original"]["method"]
        if site["static"] != point["static"] and sequences.kind(edit) != "popup":
            raise ValueError("Changed dispatch requires manual review")
        if sequences.kind(edit):
            return dict(point, sequence_site=site)
        if migration.descriptor(old_method) != migration.descriptor(point["method"]):
            point = dict(point, rebind_site=site)
        if any(reg.startswith("v") for reg in site["patch_registers"]) and not same_local_context(site, point):
            raise ValueError(f"Changed local register context requires manual review: {label} "
                             f"{point['file']} {point['method']} @{point['index']} "
                             f"registers={site['patch_registers']} expected={site['context']} "
                             f"actual={point['context']}")
    return point


def historical(root, skipped, old_root):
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
            if case and name.endswith("/" + predicates.BASE + ".smali"):
                file, start, end, _ = case
                original = read_target(old_root, name)
                c.compare_hash(digest(original), patch["inputSha256"])
                if edit["start"] != len(original.splitlines()):
                    raise ValueError("Expected historical predicate append")
                known, = current[file]["edits"]
                if not predicates.check_methods(known).startswith(predicates.check_methods(edit, True)):
                    raise ValueError("Historical keep-alive predicate changed")
                yield label, edit, dict(file=file, index=start, end=end, predicates=True, legacy=True,
                                        source_sha256=current[file]["inputSha256"])
                continue
            if case and migration.patch_sites.route_role(edit):
                file, start, end, _ = case
                original = read_target(old_root, name)
                source = read_target(root, file)
                c.compare_hash(digest(original), patch["inputSha256"])
                c.compare_hash(digest(source), current[file]["inputSha256"])
                point = route_edits.replay(name, original, edit, file, source)
                if (point["index"], point["end"]) != (start, end):
                    raise ValueError(f"Unexpected historical route boundary: {label}")
                known, = [e for e in current[file]["edits"] if e["start"] == start and e["end"] == end]
                lines = source.splitlines(True)
                point["expected"] = [lines[x] if type(x) is int else x for x in known["replacement"]]
                yield label, edit, point
                continue
            sequence = sequences.kind(edit)
            if not case or not (hook(edit) or sequence) or (not case[3] and sequence != "popup"):
                skipped.append(label)
                continue
            file, start, end, _ = case
            target = current[file]
            known, = [e for e in target["edits"] if e["start"] == start]
            if known["end"] != end:
                skipped.append(label)
                continue
            source = read_target(root, file)
            method, = [m for m in migration.methods(file, source) if m.line <= start < m.end]
            point = dict(**method.location(), index=start, end=end, source_sha256=target["inputSha256"])
            if sequence or known["replacement"] != edit["replacement"]:
                original = read_target(old_root, name)
                c.compare_hash(digest(original), patch["inputSha256"])
                old_method, = [m for m in migration.methods(name, original) if m.line <= edit["start"] < m.end]
                site = migration.patch_sites.describe(original.splitlines(), old_method, edit)
                site.update(original=old_method.location(), static="static" in old_method.flags,
                            forwarded=migration.forwarded_parameters(old_method))
                if sequence:
                    point["sequence_site"] = site
                    lines = source.splitlines(True)
                    point["expected"] = [lines[x] if type(x) is int else x for x in known["replacement"]]
                else:
                    point["rebind_site"] = site
                    rewritten, _ = rebind(edit, site, method, start)
                    if rewritten["replacement"] != known["replacement"]:
                        raise ValueError(f"Unexpected historical register mapping: {label}")
            yield label, edit, point
    if cases:
        raise ValueError("Incomplete historical replay")


VOID_CALLBACK = re.compile(
    r"^[ \t]*invoke-static(?:/range)?\s+\{[^}\n]*\},\s*(LMoto2Waze;->\w+\([^)\n]*\)V)", re.M)


def check_combination(sources, edits):
    """Check shared effects that individual site proofs cannot establish."""
    # The two boolean keep-alive queries intentionally share a signature.
    callbacks = {name: file for file, source in sources.items() for name in VOID_CALLBACK.findall(source)}
    for file, source in sources.items():
        methods = list(migration.methods(file, source))
        eof = len(source.splitlines())
        grouped = defaultdict(list)
        for row in edits[file].values():
            for callback in VOID_CALLBACK.findall("".join(row["replacement"])):
                if callback in callbacks:
                    raise ValueError(f"Duplicate callback {callback}: {callbacks[callback]} and {row['label']}")
                callbacks[callback] = row["label"]
            if row["start"] == eof:
                continue
            method, = [m for m in methods if m.line <= row["start"] < m.end]
            grouped[method.signature].append(row)
        for signature, group in grouped.items():
            if len(group) == 1:
                continue
            kinds = {row.get("sequence", {}).get("kind") for row in group}
            if len(group) != 2 or kinds != {"spacing_branch", "spacing_target"}:
                raise ValueError(f"Review combined edits in the same method: {file} {signature}")


def prepare(root, rows, inputs=None):
    sources, edits, labels = {}, defaultdict(dict), set()
    for label, edit, point in rows:
        point = resolve_point(label, edit, point)
        file, start = point["file"], point["index"]
        code = hook(edit)
        if (type(start) is not int or type(point["end"]) is not int or label in labels or start in edits[file]
                or (not point.get("predicates") and "route_site" not in point
                    and (not (code or "sequence_site" in point) or start != point["end"]))):
            raise ValueError(f"Unsupported or conflicting insertion: {label}")
        labels.add(label)
        if file not in sources:
            sources[file] = read_target(root, file)
            owner = file.split("/", 1)[1][:-len(".smali")]
            if c.Smali(root).original(owner) != sources[file]:
                raise ValueError("Target class does not match path")
        source = sources[file]
        c.compare_hash(digest(source), point["source_sha256"])
        if point.get("predicates"):
            edits[file][start] = dict(predicates.validate(root, source, edit, point), label=label)
            continue
        if "route_site" in point:
            row = route_edits.translate(root, source, edit, point)
            if "expected" in point and row["replacement"] != point["expected"]:
                raise ValueError(f"Unexpected historical route patch: {label}")
            edits[file][start] = dict(row, label=label)
            continue
        method, = [m for m in migration.methods(file, source) if m.line <= start < m.end]
        evidence = {}
        if "sequence_site" in point:
            lines, evidence["sequence"] = sequences.translate(root, edit, point["sequence_site"], method, start)
            if "expected" in point and lines != point["expected"]:
                raise ValueError(f"Unexpected historical sequence: {label}")
            edit = dict(edit, replacement=lines)
            code = "".join(lines)
        elif "rebind_site" in point:
            edit, evidence["binding"] = rebind(edit, point["rebind_site"], method, start)
            code = hook(edit)
        if method.location()["method"] != point["method"] or code.strip() in method.body:
            raise ValueError(f"Wrong method or existing hook: {label}")
        following = next((line for i, line in migration.patch_sites.body(method) if i >= start), "")
        if following.startswith(("move-result", "move-exception", ".locals", ".registers")):
            raise ValueError(f"Unsafe insertion boundary: {label}")
        edits[file][start] = dict(start=start, end=start, replacement=edit["replacement"], label=label, **evidence)
    if not sources:
        raise ValueError("No insertions selected")
    check_combination(sources, edits)
    plan, outputs, diff = {}, {}, []
    for file in sorted(sources):
        source = sources[file]
        patch = dict(inputSha256=digest(source), edits=[edits[file][i] for i in sorted(edits[file])])
        sequences.validate_pairs(patch["edits"])
        result = c.PATCH["patched_text"](source, patch)
        route_edits.validate(root, file, patch, result, inputs)
        patch["outputSha256"] = digest(result)
        plan[file], outputs[file] = patch, result
        diff.extend(unified_diff(source.splitlines(True), result.splitlines(True), "a/"+file, "b/"+file))
    return plan, outputs, "".join(diff)


def run(args, build):
    root = args.decoded.resolve(strict=True)
    skipped = []
    review = {}
    if args.historical:
        if args.index or args.responses or c.VERSION != "5.29.5.0":
            raise ValueError("Historical replay requires the 5.29.5.0 catalog and no responses")
        rows = historical(root, skipped, args.old.resolve(strict=True))
    else:
        if not args.index or not args.responses:
            raise ValueError("Supply an index and selected site responses")
        rows = reviewed(args.index, args.responses, review)
    inputs = {}
    patches, outputs, diff = prepare(root, rows, inputs)
    helpers = sequences.dependencies(root, patches, inputs)
    for name in sorted(helpers):
        diff += "".join(unified_diff([], helpers[name].splitlines(True), "/dev/null", "b/"+name))
    outputs.update(helpers)
    partial = {e["label"]: e["predicates"]["missing"] for p in patches.values() for e in p["edits"]
               if e.get("predicates", {}).get("missing")}
    plan = dict(version=c.VERSION, historical=args.historical, review_only=True, skipped=skipped, partial=partial,
                dependencies=inputs, catalog_sha256=digest(json.dumps(c.CATALOG, sort_keys=True)),
                edits_sha256=digest((c.PATCHES / "edits.json").read_text(encoding="utf8")),
                helpers={name: digest(source) for name, source in helpers.items()},
                patches=patches, diff_sha256=digest(diff))
    if review:
        plan["review"] = review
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
                insertions=sum(len(p["edits"]) for p in patches.values())-len(partial),
                partial=partial, helpers=len(helpers), skipped=len(skipped))

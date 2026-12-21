"""Prepare a review-only smali port from a complete set of existing integration contracts."""
from collections import defaultdict
from copy import deepcopy
from difflib import unified_diff
import json
from pathlib import Path
import re
import shutil
import tempfile

import adaptation as a
import compatibility as c
import migration as m
import proposals


def encode(value):
    return json.dumps(value, indent=2, ensure_ascii=False) + "\n"


def fingerprint(value):
    return a.digest(json.dumps(value, sort_keys=True))


def project_hooks(file, result, contract, moved):
    """Keep callback identities and recover the enclosing method after a reviewed move."""
    methods = list(m.methods(file, result))
    hooks = {}
    for old, hook in contract["hooks"].items():
        token = hook if hook.startswith(":") else "->" + hook + "("
        matches = [method.signature.split("(")[0] for method in methods if token in method.body]
        if len(matches) != 1 or matches[0] in hooks or (not moved and old != matches[0]):
            raise ValueError(f"Missing or ambiguous hook {hook} in {file}")
        hooks[matches[0]] = hook
    contract.update(stem=Path(file).stem, hooks=hooks)


def portable_edits(source, patch):
    # Restore only the original copied slots, never arbitrary matching literals.
    lines = source.splitlines(keepends=True)
    indices = {}
    if any(row.get("sequence", {}).get("copy_slots") for row in patch["edits"]):
        for i, line in enumerate(lines):
            indices.setdefault(line, i)
    result = []
    for edit in patch["edits"]:
        parts = list(edit["replacement"])
        for slot in edit.get("sequence", {}).get("copy_slots", []):
            if parts[slot] not in indices:
                raise ValueError(f"Missing route instruction {parts[slot]!r}")
            parts[slot] = indices[parts[slot]]
        result.append(dict(start=edit["start"], end=edit["end"], replacement=parts))
    return result


def draft(root, catalog, original, selected, issues):
    """One source class must map to one complete destination class."""
    projected = deepcopy(catalog)
    patches, mapping = {}, {}
    remaining = {row["label"] for patch in selected.values() for row in patch["edits"]}
    keys = {row["stem"]: key for key, row in catalog["smali"].items()}
    expected = {row["stem"] for row in catalog["smali"].values() if "hooks" in row}
    if expected != {Path(file).stem for file in original} or len(expected) != len(original):
        raise ValueError("Source catalog and patch set disagree")
    index = c.Smali(root)
    for file, old in original.items():
        key = keys[Path(file).stem]
        contract = projected["smali"][key]
        labels = {f"{key}:{e['start']}" for e in old["edits"]}
        if any(issue["check"] == key for issue in issues):
            remaining -= labels
            continue
        chosen = labels & remaining
        remaining -= chosen
        target = file
        try:
            if chosen:
                if labels != chosen:
                    raise ValueError("Missing site decisions: " + ", ".join(sorted(labels - chosen)))
                targets = [path for path, patch in selected.items()
                           if any(e["label"] in chosen for e in patch["edits"])]
                if len(targets) != 1:
                    raise ValueError("Split class requires catalog review")
                target = targets[0]
                patch = selected[target]
                if {e["label"] for e in patch["edits"]} != labels:
                    raise ValueError("Merged class requires catalog review")
            else:
                target, patch = file, old
            if target in patches:
                raise ValueError("Destination already claimed")
            source = a.read_target(root, target)
            if index.original(target.split("/", 1)[1][:-6]) != source:
                raise ValueError("Unexpected class declaration")
            c.compare_hash(a.digest(source), patch["inputSha256"])
            result = c.PATCH["patched_text"](source, patch)
            c.compare_hash(a.digest(result), patch["outputSha256"])
            project_hooks(target, result, contract, bool(chosen))
            projected_patch = dict(inputSha256=a.digest(source), outputSha256=a.digest(result),
                                   edits=portable_edits(source, patch))
            if c.PATCH["patched_text"](source, projected_patch) != result:
                raise ValueError("Reconstructed instructions changed the patch")
            patches[target] = projected_patch
            mapping[key] = dict(source=file, target=target, mode="reviewed" if chosen else "unchanged")
        except (ValueError, FileNotFoundError) as exc:
            issues.append(dict(check=key, ids=contract["ids"].split(), file=target, error=f"{target}: {exc}"))
    if remaining:
        raise ValueError("Unknown source sites: " + ", ".join(sorted(remaining)))
    stems = [v["stem"] for v in projected["smali"].values()]
    if len(stems) != len(set(stems)):
        raise ValueError("Duplicate catalog stem after migration")
    return projected, patches, mapping


def materialize(project, catalog, patches):
    if not re.fullmatch(r"[\w-]+", catalog["patches"]):
        raise ValueError("Expected a local patch directory name")
    patchdir = project / catalog["patches"]
    patchdir.mkdir(parents=True)
    shutil.copyfile(c.ROOT / "patch-waze.py", project / "patch-waze.py")
    additions = {}
    for path in sorted((c.PATCHES / "added").rglob("*.smali")):
        relative = path.relative_to(c.PATCHES / "added")
        source = path.read_text(encoding="utf8")
        match = c.CLASS.search(source)
        if not match or relative.as_posix().partition("/")[2] != match[1] + ".smali" or match[1] in additions:
            raise ValueError(f"Invalid or duplicate added class: {relative}")
        additions[match[1]] = relative.as_posix()
        output = patchdir / "added" / relative
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(source.encode())
    expected = {row["stem"] for row in catalog["smali"].values() if "hooks" not in row}
    if expected != {Path(name).stem for name in additions}:
        raise ValueError("Added classes disagree with the catalog")
    dex = set()
    for name in [*patches, *additions.values()]:
        match = re.fullmatch(r"smali_classes([1-9]\d*)", name.split("/")[0])
        if not match or int(match[1]) in (1, catalog["integrationDex"]):
            raise ValueError(f"Unsupported or reserved DEX: {name}")
        dex.add(int(match[1]))
    catalog["dex"] = sorted(dex)
    (project / "dependencies.json").write_bytes(encode(catalog).encode())
    (patchdir / "edits.json").write_bytes(encode(patches).encode())


def hashes(folder):
    result = {}
    for path in sorted(folder.rglob("*")):
        if path.is_file():
            with path.open("rb") as source:
                result[path.relative_to(folder).as_posix()] = c.sha(source)
    return result


def recover_sites(root, catalog, patches, issues):
    """Ask the migration analyzer to rediscover each drafted edit on its new baseline."""
    tree = m.Tree(root)
    sites = []
    keys = {row["stem"]: key for key, row in catalog["smali"].items()}
    impact = {row["stem"]: row["ids"] for row in catalog["smali"].values()}
    m.collect(tree, patches, [], {}, sites, impact=impact, keys=keys)
    m.locate_sites(tree, tree, sites, [])
    for site in sites:
        if (site["status"] != "review" or len(site["suggestions"]) != 1
                or any(site["suggestions"][0][k] != site[k] for k in ("file", "index", "end"))):
            issues.append(dict(check=site["dependency"], ids=site["ids"],
                               error=f"Cannot recover boundary at {site['file']}:{site['index']}"))
    return len(sites)


def run(args, build):
    root = args.decoded.resolve(strict=True)
    if not c.Smali(root).roots:
        raise ValueError("Supply a clean decoded candidate")
    if args.control:
        if args.index or args.responses:
            raise ValueError("The unchanged control does not accept proposals")
    elif not args.index:
        raise ValueError("Supply a comparison index or --control")
    original = proposals.parse((c.PATCHES / "edits.json").read_bytes())
    review, inputs, selected = {}, {}, {}
    issues, pending = [], []
    metadata = None
    if args.index:
        metadata = proposals.parse(args.index.read_bytes())
        if metadata["mode"] != "compare":
            raise ValueError("Expected comparison tasks")
        if args.responses:
            rows = a.reviewed(args.index, args.responses, review, metadata=metadata, catalog=c.CATALOG)
            groups = defaultdict(list)
            for row in rows:
                groups[row[2]["file"]].append(row)
            accepted = []
            for file, group in groups.items():
                try:
                    a.prepare(root, group)
                    accepted.extend(group)
                except (ValueError, FileNotFoundError) as exc:
                    for label, _, point in group:
                        key = label.rsplit(":", 1)[0]
                        issues.append(dict(check=key, ids=c.CATALOG["smali"][key]["ids"].split(),
                                           file=file, site=label, method=point.get("method"),
                                           index=point["index"], error=f"{file}: {exc}"))
            if accepted:
                # Repeat together to retain cross-class checks and input hashes.
                selected, _, _ = a.prepare(root, accepted, inputs)
        else:
            proposals.load_tasks(args.index, index=metadata)
        for task in metadata["tasks"]:
            if task["kind"] not in ("site", "check") or (
                    task["kind"] == "check" and task["label"] not in original):
                pending.append(dict(check=task["label"], ids=task["ids"], task=task["file"]))
    catalog, patches, mapping = draft(root, c.CATALOG, original, selected, issues)
    if (root / f"smali_classes{catalog['integrationDex']}").exists():
        issues.append(dict(check="package.dex", ids=catalog["packages"]["package.dex"]["ids"].split(),
                           error="Candidate already occupies the integration DEX"))
    build.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="stage-", dir=build))
    project = folder / "draft"
    checks = []

    def report(name, ids, errors):
        checks.append(name)
        for error in errors:
            issues.append(dict(check=name, ids=ids.split(), error=error))

    diff, sites = [], 0
    if not issues:
        materialize(project, catalog, patches)
        c.check_smali(root, report, project=project, inputs=inputs)
        if not issues:
            sites = recover_sites(root, catalog, patches, issues)
        for name, before, after in (("dependencies.json", c.CATALOG, catalog),
                                    ("edits.json", original, patches)):
            diff.extend(unified_diff(encode(before).splitlines(True), encode(after).splitlines(True),
                                     "a/"+name, "b/"+name))
    for key, row in catalog["packages"].items():
        pending.append(dict(check=key, ids=row["ids"].split(), reason="Outside smali validation"))
    by_id = defaultdict(list)
    for row in issues + pending:
        for feature in row["ids"]:
            by_id[feature].append(row["check"])
    plan = dict(review_only=True, scope="smali", baseline=c.VERSION, control=args.control,
                analysis_sha256=fingerprint(metadata), review=review, mapping=mapping, checks=checks,
                catalog_sha256=fingerprint(c.CATALOG), edits_sha256=fingerprint(original), sites=sites,
                inputs=inputs, files=hashes(project), issues=issues, pending=pending,
                pending_by_id={key: sorted(set(value)) for key, value in sorted(by_id.items())},
                diff_sha256=a.digest("".join(diff)))
    approval = None if issues else fingerprint(plan)
    (folder / "plan.json").write_bytes(encode(plan).encode())
    (folder / "changes.diff").write_bytes("".join(diff).encode())
    if args.approve is not None:
        if not approval or args.approve != approval:
            raise ValueError(f"Stage blocked or approval changed. Inspect {folder}")
        for file, expected in inputs.items():
            c.compare_hash(a.digest(a.read_target(root, file)), expected)
        c.assemble_subset(root, folder, args.apktool, project=project)
        if hashes(project) != plan["files"]:
            raise ValueError("Draft changed during assembly")
        (folder / "assembled.sha256").write_text(approval, encoding="ascii")
    return dict(directory=str(folder), approval=approval, assembled=args.approve is not None,
                blocked=len(issues), pending_ids=len(by_id), checks=len(checks), sites=sites, classes=len(patches),
                edits=sum(len(p["edits"]) for p in patches.values()))

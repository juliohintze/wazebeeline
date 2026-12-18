"""Narrow, review-only translations for coupled smali instructions."""
import re

import compatibility as c
import migration

LIST = "Ljava/util/List;"
PAGE = "com/waze/settings/BeelineSetting->insertPage(" + LIST + ")" + LIST
RADAR = "com/waze/rtalerts/Moto2RadarQuery->install(Lcom/waze/MainActivity;)V"
ATTACH = "invoke-static {p0}, LMoto2Waze;->attach(Landroid/app/Activity;)V"


def invoke(reg, contract):
    return "invoke-static {" + reg + "}, L" + contract.replace("->", ";->")


def kind(edit):
    if edit["start"] != edit["end"]:
        return None
    parts = [x.strip() if isinstance(x, str) else x for x in edit["replacement"]
             if not isinstance(x, str) or x.strip()]
    if parts == [ATTACH, invoke("p0", RADAR)]:
        return "resume"
    if (len(parts) == 2 and type(parts[1]) is int and isinstance(parts[0], str)
            and parts[0] == invoke("v5", PAGE)):
        return "settings"
    if (len(parts) == 3 and type(parts[0]) is type(parts[1]) is int and isinstance(parts[2], str)
            and re.fullmatch(r"invoke-static \{v0\}, LMoto2Waze;->\w+\([IZ]\)V", parts[2])):
        return "getter"
    return None


def helper(root, contract):
    owner = contract.split("->")[0]
    if c.Smali(root).original(owner) is not None:
        raise ValueError("Helper already present in candidate")
    path, = (c.PATCHES / "added").glob("smali*/" + owner + ".smali")
    source = path.read_text(encoding="utf8")
    if c.check_bridge(source, contract):
        raise ValueError("Missing helper contract")
    return dict(helper=contract, helper_sha256=c.PATCH["digest"](source))


def dependencies(root, patches):
    """Resolve the transitive subset of project-owned smali classes for this overlay."""
    pending = {edit["sequence"]["helper"].split("->")[0] for patch in patches.values()
               for edit in patch["edits"] if "helper" in edit.get("sequence", {})}
    if not pending:
        return {}
    index = c.Smali(root)
    names = {}
    added = c.PATCHES / "added"
    for path in added.rglob("*.smali"):
        text = path.read_text(encoding="utf8")
        match = c.CLASS.search(text)
        relative = path.relative_to(added)
        if (not match or match[1] in names or relative.parts[0] not in {f"smali_classes{i}" for i in c.DEX}
                or relative.as_posix().split("/", 1)[-1] != match[1] + ".smali"):
            raise ValueError(f"Invalid helper declaration: {relative}")
        names[match[1]] = relative.as_posix()
        index.local[match[1]] = text
    outputs = {}
    while pending:
        owner = pending.pop()
        name = names[owner]
        if name in outputs:
            continue
        if name in patches or any((dex / (owner + ".smali")).exists() for dex in index.roots):
            raise ValueError(f"Helper collision: {owner}")
        text = index.local[owner]
        errors = index.references(text)
        if errors:
            raise ValueError(f"Incompatible helper {owner}: {errors}")
        outputs[name] = text
        pending.update(set(re.findall(r"L([\w$/]+);", text)) & names.keys())
    return outputs


def before(ops, start):
    return [line for index, line in ops if index < start]


def producer(lines):
    factory = re.fullmatch(
        r"invoke-static \{([vp]\d+)\}, L[\w$/]+;->\w+\(\[Ljava/lang/Object;\)Ljava/util/List;",
        lines[-2]) if len(lines) >= 3 else None
    if not factory or not re.fullmatch(r"aput-object [vp]\d+, " + factory[1] + r", [vp]\d+", lines[-3]):
        raise ValueError("Expected a list factory immediately before insertion")
    result = re.fullmatch(r"move-result-object (v(?:[0-9]|1[0-5]))", lines[-1])
    if not result:
        raise ValueError("Expected the list result in a narrow local register")
    return result[1]


def translate(root, edit, site, method, start):
    mode = kind(edit)
    if (not mode or site["static"] or "static" in method.flags
            or migration.descriptor(site["original"]["method"]) != migration.descriptor(method.signature)):
        raise ValueError("Incompatible sequence method")
    ops = migration.patch_sites.body(method)
    prefix = before(ops, start)
    replacement = [site["copied"][str(x)] if type(x) is int else x.strip() for x in edit["replacement"]]
    lines = [s for s in replacement if s]
    evidence = dict(kind=mode, original=site["original"]["method"], target=method.location()["method"])
    if mode == "getter":
        desc = migration.descriptor(method.signature)
        owner = desc[1:-2]
        if (not re.fullmatch(r"\(L[\w$/]+;\)V", desc) or site["anchor"] != "entry"
                or len(prefix) != 1 or not re.fullmatch(r"\.locals [1-9]\d*", prefix[0])
                or not re.fullmatch(r"invoke-virtual \{p1\}, " + re.escape(owner) + r"->\w+\(\)[IZ]", lines[0])
                or lines[1] != "move-result v0" or not lines[2].endswith("(" + lines[0][-1] + ")V")
                or not any(line == lines[0] for _, line in ops)):
            raise ValueError("Unverified getter, result type or scratch register")
        evidence.update(getter=lines[0], register="v0")
    elif mode == "settings":
        previous = site["context"]["before"]
        reg = producer(prefix)
        if (producer(previous) != "v5" or lines[1] != "move-result-object v5" or previous[-3] != prefix[-3]):
            raise ValueError("Changed list construction context")
        replacement = [s.replace("v5", reg) for s in replacement]
        evidence.update(helper(root, PAGE), register=reg, factory=prefix[-2], previous_factory=previous[-2])
    else:
        if (method.owner != "com/waze/MainActivity" or method.signature != "onResume()V"
                or not prefix or not re.fullmatch(r"invoke-super \{p0\}, L[\w$/]+;->onResume\(\)V", prefix[-1])):
            raise ValueError("Expected MainActivity.onResume after the superclass call")
        evidence.update(helper(root, RADAR), lifecycle=prefix[-1])
    for line in replacement:
        if line.startswith("invoke-static ") and line.split("}, ")[-1] in method.body:
            raise ValueError("Existing sequence hook")
    return [("    " + line if line else "") + "\n" for line in replacement], evidence

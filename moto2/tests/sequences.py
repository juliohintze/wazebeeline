"""Narrow, review-only translations for coupled smali instructions."""
import re

import compatibility as c
import migration
import instruction_edit

LIST = "Ljava/util/List;"
PAGE = "com/waze/settings/BeelineSetting->insertPage(" + LIST + ")" + LIST
RADAR = "com/waze/rtalerts/Moto2RadarQuery->install(Lcom/waze/MainActivity;)V"
ATTACH = "invoke-static {p0}, LMoto2Waze;->attach(Landroid/app/Activity;)V"
SPACING = ":tpms_header_spacing"
TPMS = "com/waze/settings/TpmsPage"
KEEP = "invoke-static {}, LMoto2Waze;->shouldKeepWazeAlive()Z"


def invoke(reg, contract):
    return "invoke-static {" + reg + "}, L" + contract.replace("->", ";->")


ETA = "Lcom/waze/jni/protos/navigate/EtaUpdate;"
MINUTES = [f"invoke-virtual {{p1}}, {ETA}->getCurrentArrivalTimeString()Ljava/lang/String;",
           "move-result-object v3",
           "invoke-static {v2, v3}, LMoto2Waze;->onRemainingMinutes(ILjava/lang/String;)V"]


def kind(edit):
    if edit["start"] != edit["end"]:
        return None
    parts = [x.strip() if isinstance(x, str) else x for x in edit["replacement"]
             if not isinstance(x, str) or x.strip()]
    if parts == MINUTES:
        return "minutes"
    if parts == [ATTACH, invoke("p0", RADAR)]:
        return "resume"
    if parts == [migration.patch_sites.POPUP_CALL]:
        return "popup"
    if parts and parts[-1] == instruction_edit.CALL:
        return "instruction"
    if parts == [SPACING]:
        return "spacing_target"
    if (len(parts) == 3 and isinstance(parts[0], str)
            and parts[1:] == [f"instance-of v1, v1, L{TPMS};", "if-nez v1, " + SPACING]
            and parts[0].startswith("iget-object v1, p0, ")):
        return "spacing_branch"
    if (len(parts) == 3 and parts[:2] == [KEEP, "move-result p0"]
            and isinstance(parts[2], str) and re.fullmatch(r"if-nez p0, :cond_\w+", parts[2])):
        return "service"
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


def dependencies(root, patches, inputs=None):
    """Resolve the transitive subset of project-owned smali classes for this overlay."""
    pending = {edit["sequence"]["helper"].split("->")[0] for patch in patches.values()
               for edit in patch["edits"] if "helper" in edit.get("sequence", {})}
    if any(e.get("sequence", {}).get("kind") == "spacing_branch"
           for p in patches.values() for e in p["edits"]):
        pending.add(TPMS)
    if not pending:
        return {}
    index = c.Smali(root, inputs)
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


def validate_pairs(edits):
    pairs = {}
    for edit in edits:
        info = edit.get("sequence", {})
        if info.get("kind") in ("spacing_branch", "spacing_target"):
            key = info["original"], info["target"]
            pairs.setdefault(key, []).append((info["kind"], info["join"]))
    for pair in pairs.values():
        if pair != [("spacing_branch", pair[0][1]), ("spacing_target", pair[0][1])]:
            raise ValueError("Select both TPMS spacing sites in order within one method and branch")


def spacing(mode, site, method, ops, pos, replacement, evidence):
    if SPACING in method.body or not pos or pos >= len(ops):
        raise ValueError("Invalid or existing TPMS spacing label")
    prev, following = ops[pos-1][1], ops[pos][1]
    if mode == "spacing_branch":
        region = migration.patch_sites.spacing_region(ops, pos)
        old_owner = site["original"]["method"].split(";->")[0]
        field = f"iget-object v1, p0, {old_owner};->f:Lcom/waze/settings/tree/g;"
        if (not region or region != site.get("spacing_region") or field not in replacement
                or following != field.replace(old_owner + ";", "L" + method.owner + ";")):
            raise ValueError("Changed TPMS spacing region or field")
        replacement[replacement.index(field)] = following
        evidence.update(field=following, region=region)
    else:
        if (not re.fullmatch(r"if-eq v1, v4, :cond_\w+", prev)
                or not following.startswith("new-instance v1, Lcom/waze/settings/tree/")
                or following != site["context"]["after"][0]):
            raise ValueError("Changed TPMS spacing destination")
    join = prev.split()[-1]
    if not any(line == join for _, line in ops[pos:]):
        raise ValueError("TPMS branch must rejoin after spacing")
    if mode == "spacing_target" and sum(
            ops[i-1][1] == prev and ops[i][1] == following for i in range(1, len(ops))) != 1:
        raise ValueError("Ambiguous TPMS spacing destination")
    evidence.update(join=join)


def service(method, ops, pos, replacement, evidence):
    prior = [line for _, line in ops[max(0, pos-3):pos]]
    after = [line for _, line in ops[pos:pos+5]]
    if (method.owner != "com/waze/WazeAppService" or method.signature != "onDestroy()V"
            or len(prior) != 3 or not prior[0].endswith(")Z") or prior[1] != "move-result p0"
            or not re.fullmatch(r"if-eqz p0, :cond_\w+", prior[2]) or len(after) != 5):
        raise ValueError("Expected service shutdown guard")
    join = prior[2].split()[-1]
    if (not re.fullmatch(r"invoke-static \{\}, Lcom/waze/NativeManager;->\w+\(\)Lcom/waze/NativeManager;", after[0])
            or after[1] != "move-result-object p0"
            or not re.fullmatch(r"invoke-virtual \{p0\}, Lcom/waze/NativeManager;->\w+\(\)V", after[2])
            or after[3:] != [join, 'const-string p0, "Service destroyed"']
            or sum(line == join for _, line in ops) != 1):
        raise ValueError("Changed shutdown block or unsafe register reuse")
    branch = next(i for i, line in enumerate(replacement) if line.startswith("if-nez "))
    replacement[branch] = "if-nez p0, " + join
    evidence.update(join=join, guarded_call=after[2])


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


def main_list(ops, reg):
    """Require a straight-line settings_main constructor with the list in slot five."""
    title = False
    for _, line in ops[:12]:
        if re.fullmatch(r"invoke-direct/range \{v0 \.\. v6\}, Lcom/waze/settings/tree/[\w$/]+;"
                        r"-><init>\(Ljava/lang/String;Ljava/lang/String;L[\w$/]+;L[\w$/]+;Ljava/util/List;I\)V", line):
            return title and reg == "v5"
        assignment = re.fullmatch(r"(?:const(?:/4|/16|-string)|move-object/from16) (v\d+), .+", line)
        if not assignment or assignment[1] == reg:
            return False
        if assignment[1] == "v1":
            title = line == 'const-string v1, "settings_main"'
    return False


def translate(root, edit, site, method, start):
    mode = kind(edit)
    if (not mode or (site["static"] and mode != "popup") or "static" in method.flags
            or (mode not in ("instruction", "popup") and
                migration.descriptor(site["original"]["method"]) != migration.descriptor(method.signature))):
        raise ValueError("Incompatible sequence method")
    ops = migration.patch_sites.body(method)
    prefix = before(ops, start)
    replacement = [site["copied"][str(x)] if type(x) is int else x.strip() for x in edit["replacement"]]
    lines = [s for s in replacement if s]
    evidence = dict(kind=mode, original=site["original"]["method"], target=method.location()["method"])
    if mode == "popup":
        if (not migration.patch_sites.popup_source(site) or not migration.patch_sites.popup_bridge(method)
                or start != ops[0][0]+1):
            raise ValueError("Unverified alert popup bridge or item register")
        evidence.update(helper(root, migration.patch_sites.POPUP), forwarded=ops[-2][1], item="p1")
    elif mode == "instruction":
        instruction_edit.translate(root, method, start, replacement, evidence)
    elif mode in ("spacing_branch", "spacing_target"):
        spacing(mode, site, method, ops, len(prefix), replacement, evidence)
    elif mode == "service":
        service(method, ops, len(prefix), replacement, evidence)
    elif mode == "getter":
        desc = migration.descriptor(method.signature)
        owner = desc[1:-2]
        if (not re.fullmatch(r"\(L[\w$/]+;\)V", desc) or site["anchor"] != "entry"
                or len(prefix) != 1 or not re.fullmatch(r"\.locals [1-9]\d*", prefix[0])
                or not re.fullmatch(r"invoke-virtual \{p1\}, " + re.escape(owner) + r"->\w+\(\)[IZ]", lines[0])
                or lines[1] != "move-result v0" or not lines[2].endswith("(" + lines[0][-1] + ")V")
                or not any(line == lines[0] for _, line in ops)):
            raise ValueError("Unverified getter, result type or scratch register")
        evidence.update(getter=lines[0], register="v0")
    elif mode == "minutes":
        getter = f"invoke-virtual {{p1}}, {ETA}->getCurrentDurationMinutes()I"
        if (prefix[-2:] != [getter, "move-result v2"] or not prefix[0].startswith(".locals ")
                or not 4 <= int(prefix[0].split()[1]) <= 14
                or not migration.descriptor(method.signature).startswith("(" + ETA)
                or not re.fullmatch(r"iget-object v3, p0, L[\w$/]+;->\w+:Ljava/lang/String;",
                                    next((line for i, line in ops if i >= start), ""))):
            raise ValueError("Unverified duration unit, ETA argument or scratch register")
        evidence.update(getter=getter, unit="minutes")
    elif mode == "settings":
        previous = site["context"]["before"]
        reg = producer(prefix)
        if (producer(previous) != "v5" or lines[1] != "move-result-object v5"
                or (previous[-3] != prefix[-3] and not main_list(ops[len(prefix):], reg))):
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

"""Read-only, zero-based review locations for smali edits."""
from bisect import bisect_left
from hashlib import sha256
import re

REGISTER = re.compile(r"(?<![\w/$])([vp]\d+)\b")
SHORT_TYPE = re.compile(r"(?<=/)[a-z]{1,3}(?=;)")
DEBUG = (".line ", ".local ", ".end local", ".restart local", ".prologue", "#")
ALERT = "Lcom/waze/jni/protos/rtalerts/RtAlertItem;"
POPUP = f"com/waze/navigate/Moto2RouteMarkers->onAlertPopup({ALERT})V"
POPUP_CALL = "invoke-static {p1}, L" + POPUP.replace("->", ";->")


def popup_source(site):
    if site.get("patch_preview") != [POPUP_CALL] or not site.get("original"):
        return False
    method = site["original"]["method"]
    if not site["static"]:
        return site["anchor"] == "entry" and method.endswith(f"({ALERT}I)V")
    after = site["context"]["after"]
    owner = method.split(";->")[0] + ";"
    return (site["anchor"] == "before" and method.endswith(f"({owner}{ALERT}I)V")
            and after == ["invoke-virtual {p0, p1, p2}, Lcom/waze/rtalerts/RtAlertsNativeManager;"
                          + f"->openAlertPopup({ALERT}I)V", "return-void"])


def popup_bridge(method):
    if (not method or "static" in method.flags or "public" not in method.flags
            or not method.owner.startswith("com/waze/rtalerts/")
            or not method.signature.endswith(f"({ALERT}I)V")):
        return False
    ops = [s for _, s in body(method)]
    if (len(ops) != 6 or ops[0] != ".locals 1" or ops[1] != 'const-string v0, "alertData"'
            or not re.fullmatch(r"invoke-static \{p1, v0\}, L[\w$/]+;->\w+\(Ljava/lang/Object;Ljava/lang/String;\)V", ops[2])
            or ops[-1] != "return-void"):
        return False
    field = re.fullmatch(r"iget-object p0, p0, L" + re.escape(method.owner)
                         + r";->\w+:(Lcom/waze/rtalerts/\w+;)", ops[3])
    return bool(field and re.fullmatch(r"invoke-interface \{p0, p1, p2\}, " + re.escape(field[1])
                                       + r"->\w+\(" + re.escape(ALERT) + r"I\)V", ops[4]))


def route_role(edit):
    text = "".join(s for s in edit["replacement"] if isinstance(s, str))
    if ".method private static moto2RouteGeometry(" in text and ".method private static moto2RoutePoints(" in text:
        return "helpers"
    if "->moto2RoutePoints(" in text and "LMoto2Waze;->onRoute(" in text:
        return "route"
    if "->moto2RouteGeometry(" in text:
        return "geometry"


def locate_route_helpers(root, sites):
    for site in sites:
        if site.get("route_role") != "helpers":
            continue
        site.update(status="unresolved", suggestions=[])
        callers = [s for s in sites if s["file"] == site["file"] and s.get("route_role") in ("route", "geometry")]
        if (site["anchor"] != "append" or len(callers) != 2 or len({s["route_role"] for s in callers}) != 2
                or any(s["status"] != "review" or len(s["suggestions"]) != 1 for s in callers)):
            continue
        points = [s["suggestions"][0] for s in callers]
        file = points[0]["file"]
        if points[1]["file"] != file:
            continue
        source = (root / file).read_text(encoding="utf8")
        if "moto2RouteGeometry(" in source or "moto2RoutePoints(" in source:
            continue
        end = len(source.splitlines())
        site.update(status="review", suggestions=[dict(file=file, index=end, end=end,
                    reason="append to shared route callback owner", callers=sorted(p["method"] for p in points),
                    source_sha256=sha256(source.encode()).hexdigest())])


def body(method):
    return [(i, line.strip()) for i, line in enumerate(method.body.splitlines(), method.line)
            if line.strip() and not line.strip().startswith(DEBUG)]


def window(ops, pos):
    return dict(before=[s for _, s in ops[max(0, pos-3):pos]],
                after=[s for _, s in ops[pos:pos+3]])


def spacing_region(ops, pos):
    """Bind both settings anchors to the same block, preserving register use and type identity."""
    if not pos:
        return None
    branch = re.fullmatch(r"if-nez v1, (:cond_\w+)", ops[pos-1][1])
    if not branch:
        return None
    joins = [i for i, (_, line) in enumerate(ops) if line == branch[1]]
    if len(joins) != 1 or not pos < joins[0] < len(ops)-1:
        return None
    names = {}
    def alias(match):
        return str(names.setdefault(match[0], len(names)))
    # Normalize only the proven join, keeping every other branch target literal.
    block = "\n".join(re.sub(r"(^|, )" + re.escape(branch[1]) + r"$", r"\1<join>", line)
                      for _, line in ops[pos-1:joins[0]+2])
    block = re.sub(r"(?<=Lcom/waze/settings/)[a-z]{1,3}(?=;)", alias, block)
    return sha256(block.encode()).hexdigest()


def describe(lines, method, edit):
    start, end = edit["start"], edit["end"]
    copied = {str(i): lines[i].strip() for i in edit["replacement"] if isinstance(i, int)}
    inserted = [s.strip() for s in edit["replacement"] if isinstance(s, str) and s.strip()]
    result = dict(end=end, copied=copied, patch_preview=inserted[:4],
                  patch_registers=sorted(set(REGISTER.findall("\n".join(inserted)))))
    role = route_role(edit)
    if role:
        result["route_role"] = role
    if not method:
        result["anchor"] = "append" if start == end == len(lines) else "outside"
        return result
    ops = body(method)
    pos = bisect_left([i for i, _ in ops], start)
    result["context"] = window(ops, pos)
    if "if-nez v1, :tpms_header_spacing" in inserted:
        result["spacing_region"] = spacing_region(ops, pos)
    if start != end:
        result["anchor"] = ("locals" if end == start + 1 and lines[start].strip().startswith(".locals ")
                            else "replace")
    elif pos and ops[pos-1][1].startswith((".locals ", ".registers ")) and (
            ops[pos-1][0]+1 == start or start < len(lines) and lines[start].strip().startswith(DEBUG)):
        result["anchor"] = "entry"
    elif pos < len(ops) and ops[pos][0] == start:
        result["anchor"] = "before"
    else:
        result["anchor"] = "after"
    return result


def normalized(line):
    code, quote, literal = line.partition('"')
    code = REGISTER.sub(lambda match: match[1][0] + "#", code)
    code = re.sub(r":(cond|goto)_[0-9a-f]+", r":\1", code)
    return SHORT_TYPE.sub("*", code) + quote + literal


def strength(left, right):
    if left == right:
        return 3
    if normalized(left) == normalized(right):
        return 2
    return 0


def positions(site, method, bindings):
    """Return all best ties. Never infer an arbitrary replacement or split an invoke/result pair."""
    ops = body(method)
    anchor = site["anchor"]
    coordinator = anchor == "replace" and site.get("dependency") == "settings.coordinator"
    if not ops or anchor == "outside" or (anchor == "replace" and not coordinator):
        return []
    matches = []

    def add(pos, index, end, reason, score=1):
        if pos < len(ops) and ops[pos][1].startswith(("move-result", "move-exception")):
            return
        context = window(ops, pos)
        registers = sorted(set(REGISTER.findall("\n".join(context["before"] + context["after"]))))
        matches.append(dict(index=index, end=end, reason=reason, context=context,
                            nearby_registers=registers, score=score))

    if coordinator:
        for n, (idx, op) in enumerate(ops):
            if op == "if-nez v0, :cond_0" and window(ops, n) == site["context"]:
                add(n, idx, idx + 1, "previous FragmentManager guard")
        return matches

    if bindings:
        used = [bindings[r] for r in site["patch_registers"] if r in bindings]
        if len(used) == 1:
            register, getter = used[0]
            for n, (idx, line) in enumerate(ops):
                if (n and ops[n-1][1].endswith("->" + getter)
                        and re.fullmatch(r"move-result(?:-object|-wide)? " + register, line)):
                    add(n+1, idx+1, idx+1, f"{register} ← {getter}")
        return matches
    if anchor in ("entry", "locals"):
        if ops[0][1].startswith(".locals ") or (anchor == "entry" and ops[0][1].startswith(".registers ")):
            idx = ops[0][0]
            add(int(anchor == "entry"), idx + int(anchor == "entry"), idx+1, anchor)
        return matches

    left, right = site["context"]["before"], site["context"]["after"]
    for pos in range(1, len(ops)+1):
        previous, following = ops[pos-1], ops[pos] if pos < len(ops) else None
        if anchor == "before":
            if not following or not right:
                continue
            if strength(right[0], following[1]):
                idx = following[0]
            elif len(left) >= 2 and left[-1].startswith("if-") and left[-2:] == window(ops, pos)["before"][-2:]:
                idx = previous[0]+1
            else:
                continue
        else:
            if not left or not strength(left[-1], previous[1]):
                continue
            idx = previous[0]+1
        context = window(ops, pos)
        pairs = [*zip(reversed(left), reversed(context["before"])), *zip(right, context["after"])]
        score = sum(strength(x, y) for x, y in pairs)
        if score >= 4 or (right and right[0] == "return-void" and anchor == "before"):
            add(pos, idx, idx, anchor, score)
    if (not matches and site.get("dependency") == "navigation.street" and "static" not in method.flags
            and method.signature.endswith("(Lcom/waze/jni/protos/location/ProviderPosition;)V")
            and len(ops) >= 5 and ops[0][1] == ".locals 1"
            and ops[1][1] == 'const-string v0, "providerPosition"'
            and re.fullmatch(r"invoke-static \{p1, v0\}, L[\w$/]+;->\w+\(Ljava/lang/Object;Ljava/lang/String;\)V", ops[2][1])
            and re.fullmatch(r"invoke-static \{p1\}, L[\w$/]+;->\w+\(Lcom/waze/jni/protos/location/ProviderPosition;\)L[\w$/]+;", ops[3][1])
            and ops[4][1] == "move-result-object p1"):
        add(3, ops[3][0], ops[3][0], "ProviderPosition after validation, before conversion")
    best = max((hit["score"] for hit in matches), default=0)
    return [hit for hit in matches if hit["score"] == best]

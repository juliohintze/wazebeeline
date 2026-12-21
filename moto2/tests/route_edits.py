"""Keep both route callbacks and their private geometry helpers in one reviewed class."""
import re

import compatibility as c
import migration as m
import patch_sites
import sequences

ROUTE = "Lcom/waze/jni/protos/navigate/NavigationRoute;"
LINE = "Lcom/waze/jni/protos/navigate/PolylineGeometry;"
MARKERS = f"com/waze/navigate/Moto2RouteMarkers->read({ROUTE})LMoto2Route$Markers;"
COPIES = {
    "route": [".locals 5", "move-result-object v0", "move-result-object v0", "move-result-object v1"],
    "geometry": [],
    "helpers": [".locals 1", "move-result-object v0", "return-void", ".end method",
                ".locals 6", "move-result v0", "move-result v5", "move-result v5", ".end method"],
}


def callback(file, source, role):
    desc = "(" + (ROUTE if role == "route" else LINE) + ")V"
    matches = [method for method in m.methods(file, source)
               if m.descriptor(method.signature) == desc and not method.signature.startswith("<")]
    if len(matches) != 1 or matches[0].flags & {"static", "native", "abstract"}:
        raise ValueError(f"Expected one instance callback for {role}")
    return matches[0]


def replay(name, original, edit, file, source):
    """Take the target file as given and derive the three boundaries from its contents."""
    role = patch_sites.route_role(edit)
    old = None if role == "helpers" else callback(name, original, role)
    site = patch_sites.describe(original.splitlines(), old, edit)
    site.update(file=name, static=False, original=old.location() if old else None)
    if role == "helpers":
        end = len(source.splitlines())
        point = dict(file=file, index=end, end=end,
                     callers=sorted(callback(file, source, r).location()["method"] for r in ("route", "geometry")))
    else:
        method = callback(file, source, role)
        position, = patch_sites.positions(site, method, {})
        point = dict(**method.location(), **position)
    return dict(point, source_sha256=c.PATCH["digest"](source), route_site=site)


def expand(edit, site, owner):
    role = patch_sites.route_role(edit)
    parts = edit["replacement"]
    copied = [site["copied"][str(x)] for x in parts if type(x) is int]
    # Some releases store the position result and array return as literal lines.
    expected = COPIES[role]
    if role == "helpers" and "move-result-object v4" in copied:
        expected = expected[:6] + ["move-result-object v4"] + expected[6:8] + ["return-object v1", ".end method"]
    if copied != expected:
        raise ValueError("Unexpected copied instructions in route patch")
    old = "L" + site["file"].split("/", 1)[1][:-6] + ";"
    lines = []
    for part in parts:
        if type(part) is int:
            value = site["copied"][str(part)]
            part = ("" if value == ".end method" else "    ") + value + "\n"
        lines.append(part.replace(old + "->moto2Route", f"L{owner};->moto2Route"))
    if sum(f"L{owner};->moto2Route" in line for line in lines) != 1:
        raise ValueError("Wrong route helper owner")
    if role == "route":
        ops = [s.strip() for s in "".join(lines).splitlines() if s.strip()]
        if ops[-3:] != [
                f"invoke-virtual {{p1}}, {ROUTE}->getTotalLengthMeters()J",
                "move-result-wide v3",
                "invoke-static {v0, v1, v2, v3, v4}, LMoto2Waze;->onRoute([ILMoto2Route$Markers;Ljava/lang/String;J)V"]:
            raise ValueError("Unverified route length source or register pair")
    return lines


def translate(root, source, edit, point):
    site = point["route_site"]
    file, start, end = point["file"], point["index"], point["end"]
    role = patch_sites.route_role(edit)
    match = c.CLASS.search(source)
    if (not match or not file.endswith("/" + match[1] + ".smali") or site.get("route_role") != role
            or "moto2RouteGeometry(" in source or "moto2RoutePoints(" in source):
        raise ValueError("Unexpected route class or existing helpers")
    owner = match[1]
    lines = expand(edit, site, owner)
    info = dict(role=role, original=site["file"], owner=owner,
                copy_slots=[i for i, part in enumerate(edit["replacement"]) if type(part) is int])
    if role == "helpers":
        callers = sorted(callback(file, source, r).location()["method"] for r in ("route", "geometry"))
        if (site["anchor"] != "append" or start != end or start != len(source.splitlines())
                or not source.rstrip().endswith(".end method") or point.get("callers") != callers):
            raise ValueError("Invalid geometry helper destination")
        info["callers"] = callers
    else:
        method = callback(file, source, role)
        ops = patch_sites.body(method)
        if (not ops or method.location()["method"] != point["method"] or site["static"]
                or m.descriptor(site["original"]["method"]) != m.descriptor(method.signature)
                or not re.fullmatch(r"\.locals \d+", ops[0][1])):
            raise ValueError("Invalid route callback signature or register layout")
        if role == "route":
            if (site["anchor"] != "locals" or (start, end) != (ops[0][0], ops[0][0]+1)
                    or ops[0][1] != ".locals 2" or re.search(r"\bv(?:[2-9]|\d{2,})\b|/range\b", method.body)
                    or "LMoto2Waze;->onRoute(" in method.body):
                raise ValueError("Unsafe route local register expansion")
            info.update(sequences.helper(root, MARKERS))
        elif site["anchor"] != "entry" or start != end or start != ops[0][0]+1:
            raise ValueError("Expected geometry callback entry")
        info["method"] = point["method"]
    return dict(start=start, end=end, replacement=lines, sequence=info)


def validate(root, file, patch, result, inputs=None):
    group = [e for e in patch["edits"] if "role" in e.get("sequence", {})]
    if not group:
        return
    if (len(group) != 3 or {e["sequence"]["role"] for e in group} != set(COPIES)
            or len({e["sequence"]["original"] for e in group}) != 1):
        raise ValueError("Select both route callbacks and the helper append in the same class")
    index = c.Smali(root, inputs)
    index.local[c.CLASS.search(result)[1]] = result
    marker = MARKERS.split("->")[0]
    path, = (c.PATCHES / "added").glob("smali*/" + marker + ".smali")
    index.local[marker] = path.read_text(encoding="utf8")
    errors = index.references("".join(s for e in group for s in e["replacement"]))
    if errors:
        raise ValueError(f"Incompatible geometry references in {file}: {errors}")

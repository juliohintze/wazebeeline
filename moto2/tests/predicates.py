"""Validate the managed side of the JNI predicates without touching any library."""
import re

import compatibility as c

BASE = "com/waze/NativeManagerBase"
ROOT = "com/waze/NativeManager"


def contracts():
    if c.NATIVE["signature"] != "()Z":
        raise ValueError("Unexpected JNI predicate signature")
    return [c.NATIVE[k] + "()Z" for k in ("keepAlive", "skipWaypoint", "holdArrival")]


def check_methods(edit, legacy=False):
    expected = contracts()
    if legacy:
        expected = expected[:1]
    if edit["start"] != edit["end"] or not all(isinstance(x, str) for x in edit["replacement"]):
        raise ValueError("Expected a literal predicate append")
    text = "".join(edit["replacement"])
    pattern = re.compile(r"^\.method protected final (\S+)\n(.*?)^\.end method$", re.M | re.S)
    methods = pattern.findall(text)
    if ([name for name, _ in methods] != expected or not text.startswith("\n")
            or pattern.sub("", text).strip() or text.count(".method ") != len(expected)
            or text.count(".end method") != len(expected)):
        raise ValueError("Unexpected managed JNI predicates")
    bodies = [[line.strip() for line in body.splitlines() if line.strip()] for _, body in methods]
    if bodies[0] != [".locals 1", "invoke-static {}, LMoto2Waze;->shouldKeepWazeAlive()Z",
                     "move-result v0", "return v0"]:
        raise ValueError("Changed keep-alive predicate")
    if not legacy and bodies[1] != [
            ".locals 1", "invoke-static {}, LMoto2WaypointRequest;->consume()Z", "move-result v0",
            "if-eqz v0, :done", "invoke-static {}, LMoto2Waze;->onWaypointSkipStarted()V", ":done", "return v0"]:
        raise ValueError("Changed waypoint predicate")
    if not legacy and bodies[2] != [
            ".locals 1", "invoke-static {}, LMoto2Waze;->isBeelineConnected()Z", "move-result v0", "return v0"]:
        raise ValueError("Changed arrival predicate")
    return text


def validate(root, source, edit, point):
    legacy = point.get("legacy", False)
    text = check_methods(edit, legacy)
    if (not point["file"].endswith("/" + BASE + ".smali") or point["index"] != len(source.splitlines())
            or point["index"] != point["end"] or not source.rstrip().endswith(".end method")):
        raise ValueError("Expected NativeManagerBase end of file")
    index = c.Smali(root)
    chain = {}
    owner = ROOT
    while True:
        current = index.original(owner)
        if current is None or owner in chain:
            raise ValueError("Missing or cyclic NativeManager hierarchy")
        if any(line.split()[-1] in contracts() for line in c.MEMBER.findall(current)):
            raise ValueError(f"Existing JNI predicate in {owner}")
        chain[owner] = c.PATCH["digest"](current)
        if owner == BASE:
            if current != source or ".super Ljava/lang/Object;" not in source.splitlines():
                raise ValueError("Unexpected NativeManagerBase hierarchy")
            break
        parent = re.search(r"^\.super L(com/waze/[\w$/]+);$", current, re.M)
        if not parent:
            raise ValueError("NativeManager does not inherit the predicate owner")
        owner = parent[1]
    missing = contracts()[1:] if legacy else []
    return dict(start=point["index"], end=point["end"], replacement=text.splitlines(True),
                predicates=dict(hierarchy=chain, missing=missing, native_review_required=True))

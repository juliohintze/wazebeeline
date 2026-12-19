"""Resolve the four instruction getters using field labels and direct reads."""
import re

import compatibility as c
import migration as m

CALL = "invoke-static {p1, v0, p2}, LMoto2Waze;->onInstruction(Ljava/lang/Enum;ILjava/lang/Integer;)V"
BUILDER = "Ljava/lang/StringBuilder;"


def field(methods, label):
    strings = [method for method in methods if method.signature == "toString()Ljava/lang/String;"]
    if len(strings) != 1:
        raise ValueError("Missing unique instruction field description")
    method = strings[0]
    ops = m.instructions(method)
    pattern = re.compile(r'const-string(?:/jumbo)? (v\d+), "' + re.escape(label) + '="')
    indices = [i for i, line in enumerate(ops) if pattern.fullmatch(line)]
    if len(indices) != 1 or indices[0]+3 >= len(ops):
        raise ValueError(f"Missing or ambiguous label {label}")
    push, load, append = ops[indices[0]+1:indices[0]+4]
    string = pattern.fullmatch(ops[indices[0]])[1]
    receiver = re.match(r"invoke-(?:virtual|direct) \{(v\d+), ", push)
    if not receiver or receiver[1] == string or "static" in method.flags:
        raise ValueError("Invalid string builder receiver")
    builder = receiver[1]
    pair = f"{{{builder}, {string}}}, {BUILDER}"
    expected = (f"invoke-virtual {pair}->append(Ljava/lang/String;){BUILDER}"
                if label.startswith(", ") else f"invoke-direct {pair}-><init>(Ljava/lang/String;)V")
    match = re.fullmatch(r"iget(-object)? (v\d+|p0), p0, L" + re.escape(method.owner)
                         + r";->(\w+):(I|L[\w$/]+;)", load)
    if not match or push != expected or bool(match[1]) != (match[4] != "I"):
        raise ValueError(f"Unverified field for {label}")
    arg = "I" if match[4] == "I" else "Ljava/lang/Object;"
    if builder == match[2] or append != f"invoke-virtual {{{builder}, {match[2]}}}, {BUILDER}->append({arg}){BUILDER}":
        raise ValueError(f"Unverified field use for {label}")
    return match[3] + ":" + match[4]


def getter(methods, label):
    member = field(methods, label)
    result = member.split(":")[1]
    hits = [method for method in methods if "public" in method.flags and "static" not in method.flags
            and re.fullmatch(r"\w+\(\)" + re.escape(result), method.signature)
            and m.returned_field(method) == member]
    if len(hits) != 1:
        raise ValueError(f"Expected one public direct getter for {label}")
    return hits[0].location()["method"], result


def translate(root, method, start, lines, evidence):
    shape = re.fullmatch(r"<init>\((Lcom/waze/navigate/\w+;)\1Z\)V", method.signature)
    ops = m.patch_sites.body(method)
    before = [line for i, line in ops if i < start]
    after = [line for i, line in ops if i >= start]
    if (not shape or "static" in method.flags or len(before) < 4 or before[0] != ".locals 1"
            or after != ["return-void"] or ":moto2_" in method.body or CALL in method.body):
        raise ValueError("Unsafe instruction constructor boundary")

    index = c.Smali(root)
    hashes = {}

    def read(owner):
        source = index.original(owner)
        if not source:
            raise ValueError(f"Missing instruction dependency {owner}")
        hashes[owner] = c.PATCH["digest"](source)
        return list(m.methods(owner, source))

    state = read(method.owner)
    for reg, label in (("p1", "InstructionState(currentInstruction"), ("p2", ", nextInstruction")):
        member = field(state, label)
        if (not member.endswith(":" + shape[1])
                or before[-3 if reg == "p1" else -2] != f"iput-object {reg}, p0, L{method.owner};->{member}"):
            raise ValueError("Current and next instruction stores disagree")
    if not re.fullmatch(r"iput-boolean p3, p0, L" + re.escape(method.owner) + r";->\w+:Z", before[-1]):
        raise ValueError("Unexpected instruction constructor tail")
    instruction = read(shape[1][1:-1])
    distance, distance_type = getter(instruction, ", distance")
    turn, turn_type = getter(instruction, "Instruction(instructionType")
    exit_number, exit_type = getter(instruction, ", roundaboutExitNumber")
    if (exit_type != "Ljava/lang/Integer;" or not all(re.fullmatch(r"Lcom/waze/navigate/\w+;", t)
                                                     for t in (distance_type, turn_type))):
        raise ValueError("Incompatible turn, distance or exit type")
    meters, unit = getter(read(distance_type[1:-1]), ", meters")
    read(turn_type[1:-1])
    enum = index.original(turn_type[1:-1])
    if (unit != "I" or ".super Ljava/lang/Enum;" not in enum.splitlines()
            or not all(f'"{name}"' in enum for name in ("TURN_LEFT", "TURN_RIGHT"))
            or c.missing_guidance(enum, c.CATALOG["smali"]["navigation.instructions"])):
        raise ValueError("Unexpected meters type or maneuver enum")
    calls = {0: ("p1", distance), 3: ("v0", meters), 9: ("p1", exit_number), 11: ("p1", turn)}
    if (len(lines) != 14 or lines[4] != "move-result v0" or lines[-1] != CALL
            or lines[1:3] != ["move-result-object v0", "if-eqz v0, :moto2_no_distance"]
            or lines[10] != "move-result-object p2" or lines[12] != "move-result-object p1"
            or lines[5:9] != ["goto :moto2_send", ":moto2_no_distance", "const/4 v0, -0x1", ":moto2_send"]):
        raise ValueError("Unexpected instruction hook layout")
    for i, (reg, target) in calls.items():
        prefix = "invoke-virtual {" + reg + "}, "
        if not lines[i].startswith(prefix):
            raise ValueError("Unexpected instruction getter receiver")
        lines[i] = prefix + target
    evidence.update(getters=dict(distance=distance, meters=meters, exit=exit_number, turn=turn),
                    dependencies=hashes)

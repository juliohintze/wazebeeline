"""Deterministic mutations. Each generated test has one expected decision."""
import struct
import unittest

import migration as m
import native_analysis as native
import patch_sites
import route_edits
import test_instruction_edit as turns
import test_native_analysis as arm
import test_patch_sites as sites
import test_migration as classes
import test_sequences as settings


class MutationTests(unittest.TestCase):
    pass


def case(name, decision, probe, expected):
    key = f"test_{decision}_{name}"
    if hasattr(MutationTests, key):
        raise ValueError(f"Duplicate mutation: {key}")

    def check(self):
        try:
            actual = probe()
        except ValueError:
            if decision != "reject":
                raise
        else:
            self.assertNotEqual("reject", decision, actual)
            self.assertEqual(expected, actual)
    setattr(MutationTests, key, check)


def arguments(body):
    method = m.Method("X", "f(LData;)V", set(), "", 1, 30, body)
    return m.unpacked_arguments(method, "(II)V")


wrapper = """.locals 4
invoke-virtual {p1}, LData;->a()I
move-result v3
invoke-virtual {p1}, LData;->b()I
move-result v1
invoke-interface {v2, v3, v1}, LS;->a(II)V
return-void"""
for name, body in {
    "wide_high": wrapper.replace("invoke-interface", "const-wide/16 v0, 0x0\ninvoke-interface"),
    "conversion": wrapper.replace("invoke-interface", "int-to-long v0, v3\ninvoke-interface"),
    "wide_result": wrapper.replace("invoke-interface", "invoke-static {}, LX;->x()J\nmove-result-wide v0\ninvoke-interface"),
    "receiver_alias": wrapper.replace("invoke-virtual {p1}, LData;->b", "move-object v5, v4\ninvoke-virtual {p1}, LData;->b"),
    "absolute_alias": wrapper.replace(".locals 4", ".registers 6\nmove-object v5, v4"),
    "duplicate": wrapper.replace("v3, v1", "v1, v1"),
    "wrong_kind": wrapper.replace("move-result v3", "move-result-object v3"),
    "overwritten": wrapper.replace("invoke-interface", "const/4 v1, 0x1\ninvoke-interface"),
    "loop": wrapper.replace("invoke-interface", ":loop\ngoto :loop\ninvoke-interface"),
    "catch": wrapper + "\n.catchall {:start .. :stop} :handler",
    "range": wrapper.replace("invoke-interface {v2, v3, v1}", "invoke-interface/range {v1 .. v3}"),
}.items():
    case(name, "review", lambda b=body: arguments(b), [])
for name, body, order in [
    ("locals", wrapper, ["v3 ← a()I", "v1 ← b()I"]),
    ("registers", wrapper.replace(".locals 4", ".registers 6"), ["v3 ← a()I", "v1 ← b()I"]),
    ("swap", wrapper.replace("v3, v1", "v1, v3"), ["v1 ← b()I", "v3 ← a()I"]),
    ("intermediate", wrapper.replace("invoke-interface", "invoke-static {}, LX;->log()V\ninvoke-interface"),
     ["v3 ← a()I", "v1 ← b()I"]),
]:
    case(name, "match", lambda b=body: arguments(b), order)


def resolve(description, body):
    fixture = turns.InstructionTests()
    return fixture.resolve(description, fixture.method("x()I", body))


label = turns.InstructionTests.description
getter = "iget v0, p0, LDistance;->z:I\nreturn v0"
for builder, string, value in [(2, 3, "v4"), (4, 0, "p0"), (0, 2, "v2")]:
    desc = label.replace("v0", "BUILDER").replace("v1", f"v{string}").replace("BUILDER", f"v{builder}")
    desc = desc.replace("iget p0", "iget " + value).replace(", p0}", ", " + value + "}")
    case(f"builder_{builder}", "match", lambda d=desc: resolve(d, getter), ("LDistance;->x()I", "I"))
for name, desc, body in [
    ("label_removed", "", getter), ("wrong_append", label.replace("append(I)", "append(Z)"), getter),
    ("transformed", label, getter.replace("return", "neg-int v0, v0\nreturn")),
    ("object_return", label, getter.replace("return", "return-object")),
    ("wrong_load", label, getter.replace("iget", "iget-wide")),
    ("shadow_label", label + '\nconst-string v3, ", meters="', getter),
    ("branch", label.replace("iget", ":join\niget"), getter),
]:
    case(name, "reject", lambda d=desc, g=body: resolve(d, g), None)


def locate(words, blocks):
    report = native.locate(arm.text(words), arm.text(*blocks), 0)
    return report["status"], [item["offset"] for item in report["candidates"]]


words = [0x52800000 + 32*i for i in range(16)]
short = words[:6] + [0xd65f03c0] + words[7:]
for name, ref, blocks, status, offsets in [
    ("moved", words, [[0]*16, words], "unique", ["0x40"]),
    ("insert", words, [words[:5]+[0]+words[5:15]], "missing", []),
    ("delete", words, [words[:5]+words[6:]+[0]], "missing", []),
    ("register", words, [[words[0]+1]+words[1:]], "missing", []),
    ("repeat", words, [words, words], "ambiguous", ["0x0", "0x40"]),
    ("shared_short", short, [short, short[:7]+[0]*9], "ambiguous", ["0x0", "0x40"]),
]:
    case(name, "match" if status == "unique" else "review",
         lambda r=ref, b=blocks: locate(r, b), (status, offsets))


popup = f""".locals 1
const-string v0, "alertData"
invoke-static {{p1, v0}}, Lx;->g(Ljava/lang/Object;Ljava/lang/String;)V
iget-object p0, p0, Lcom/waze/rtalerts/Z;->renamed:Lcom/waze/rtalerts/Q;
invoke-interface {{p0, p1, p2}}, Lcom/waze/rtalerts/Q;->z({patch_sites.ALERT}I)V
return-void"""
for name, body, ok in [
    ("bridge", popup, True), ("popup_order", popup.replace("p1, p2", "p2, p1"), False),
    ("owner", popup.replace("Q;->", "T;->"), False),
    ("popup_write", popup.replace("invoke-interface", "move-object p1, p0\ninvoke-interface"), False),
]:
    target = m.Method("com/waze/rtalerts/Z", f"x({patch_sites.ALERT}I)V", {"public"}, "", 1, 8, body)
    case(name, "match" if ok else "review", lambda t=target: patch_sites.popup_bridge(t), ok)

route = f""".class public Lpkg/New;
.super Ljava/lang/Object;
.method public x({route_edits.ROUTE})V
.locals 2
return-void
.end method
"""
for name, source in [
    ("static", route.replace("public x", "public static x")),
    ("protobuf", route.replace("NavigationRoute", "Route")),
    ("return_type", route.replace(")V", ")I")),
    ("collision", route + route[route.index(".method"):].replace("public x", "public y")),
]:
    case(name, "reject", lambda s=source: route_edits.callback("New.smali", s, "route"), None)

boundary = ".locals 2\ninvoke-static {}, LInfo;->count()I\nmove-result v1\nreturn-void"
for n in range(1, 5):
    shifted = boundary.replace("move-result", ("\n.line 90\n"*n) + "move-result")
    site = sites.describe(boundary, 4)
    case(f"debug_{n}", "match", lambda b=shifted: [
        p["index"] for p in patch_sites.positions(site, sites.method(b), {})], [4+2*n])


# A conditional branch can skip an early return. Keep the rest of that window.
early = words[:4] + [0x34000048, 0xd65f03c0] + words[6:]
case("early_return", "match", lambda: locate(early, [early, early[:6]+[0]*10]), ("unique", ["0x0"]))
tiny = words[:2] + [0xd65f03c0] + words[3:]
case("tiny", "review", lambda: locate(tiny, [tiny]), ("insufficient", []))


def compare_class(source):
    fixture = classes.MigrationTests()
    fixture.setUp()
    try:
        fixture.write(fixture.new, "q", source, "smali_classes2")
        row, = fixture.changes()
        return [hit["method"] for hit in row["candidates"][:1]]
    finally:
        fixture.doCleanups()


renamed = classes.source("q", "z")
noise = ".method public zz()V\n.locals 0\nreturn-void\n.end method\n"
for name, source in [
    ("reorder", renamed.replace(".method", noise + ".method")),
    ("append", renamed + noise),
    ("metadata", renamed.replace(".line 5", "\n.line 800\n\n")),
]:
    case(name, "match", lambda s=source: compare_class(s), ["Lexample/q;->z(I)V"])
case("removed", "review", lambda: compare_class(renamed.split(".method")[0] + noise), [])


def spacing(body):
    fixture = settings.SequenceTests()
    fixture.setUp()
    try:
        fixture.site.update(original={"method": "Lcom/waze/settings/ab;->x()V"},
                            spacing_region=patch_sites.spacing_region(list(enumerate(region.splitlines())), 1))
        fixture.edit["replacement"] = [field, "instance-of v1, v1, Lcom/waze/settings/TpmsPage;",
                                       "if-nez v1, :tpms_header_spacing"]
        lines, _ = fixture.translate(body, 2, "x()V", "com/waze/settings/cd")
        return [line.strip() for line in lines]
    finally:
        fixture.doCleanups()


field = "iget-object v1, p0, Lcom/waze/settings/ab;->f:Lcom/waze/settings/tree/g;"
region = "\n".join(["if-nez v1, :cond_0", field, "const/4 v4, 0x0", "if-eq v1, v4, :cond_0",
                    "new-instance v1, Lcom/waze/settings/tree/d/r;", ":cond_0", field])
moved = region.replace("/ab;", "/cd;").replace("cond_0", "cond_a")
case("spacing", "adapt", lambda: spacing(moved),
     [field.replace("/ab;", "/cd;"), "instance-of v1, v1, Lcom/waze/settings/TpmsPage;",
      "if-nez v1, :tpms_header_spacing"])
for name, changed in [
    ("condition", moved.replace("if-nez", "if-eqz")),
    ("jump", moved.replace("cond_a", "cond_b", 1)),
    ("block", moved.replace("const/4", "goto :cond_a\nconst/4")),
]:
    case(name, "reject", lambda s=changed: spacing(s), None)


def elf(base=0, padding=0, exported=True, size=24, flags=5):
    data = bytearray(768)
    data[:7] = b"\x7fELF\x02\x01\x01"
    struct.pack_into("<HHIQQQ", data, 16, 3, 183, 1, 0, 64, 176)
    struct.pack_into("<6H", data, 52, 64, 56, 2, 64, 4, 1)
    struct.pack_into("<II6Q", data, 64, 1, flags, 512, 512+base, 0, 64, 64, 4)
    struct.pack_into("<II6Q", data, 120, 1, 4, 640, 640+base, 0, 64, 64, 4)
    names = b"\0.text\0Java_Test_run\0"
    data[432:432+len(names)] = names
    struct.pack_into("<II4QII2Q", data, 240, 0, 3, 0, 0, 432, len(names), 0, 0, 1, 0)
    struct.pack_into("<II4QII2Q", data, 304, 1, 1, 6, 512+base, 512, 64, 0, 0, 4, 0)
    struct.pack_into("<II4QII2Q", data, 368, 0, 11, 0, 0, 464, 24, 1, 0, 8, 24)
    struct.pack_into("<IBBHQQ", data, 464, 7, 18, 0, 2 if exported else 0, 512+base, size)
    native.WINDOW.pack_into(data, 512, *words)
    data[600] = padding
    return native.Elf(bytes(data))


def export_info(**changes):
    report = native.compare(elf(), elf(**changes), {"run": 512}, {"run": "Java_Test_run"})
    row = report["exports"]["run"]
    layout = report["candidate_layout"]
    return row["candidate"], row["candidate_size"], layout["identity_mapping"], layout["zero_gap"]


case("relocation", "review", lambda: export_info(base=4096), ("0x200", 24, False, True))
case("padding", "review", lambda: export_info(padding=1), ("0x200", 24, True, False))
case("missing_jni", "review", lambda: export_info(exported=False), (None, None, True, True))
case("jni_size", "review", lambda: export_info(size=16), ("0x200", 16, True, True))
case("non_executable", "reject", lambda: elf(flags=4), None)

for name, layout in [("local_alias", ".locals 1"), ("register_alias", ".registers 4")]:
    old = m.Method("X", "f(II)V", set(), "", 1, 8,
                   layout + "\nconst/4 v2, 0x0\ninvoke-interface {v0, p1, p2}, LS;->a(II)V")
    case(name, "review", lambda t=old: m.forwarded_parameters(t), [])

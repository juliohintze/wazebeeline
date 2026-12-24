"""Patch boundary tests without APKs or a model runtime."""
import unittest

import history_check
import migration as m
import patch_sites as sites


def method(body):
    return m.Method("sample/Owner", "read()V", set(), "Owner.smali", 1, 99, body)


def describe(body, index, end=None):
    lines = [".method public read()V", *body.splitlines(), ".end method"]
    return sites.describe(lines, method(body), dict(start=index, end=index if end is None else end,
                                                   replacement=[1, "invoke-static {v1}, LHook;->use(I)V"]))


class PatchSiteTests(unittest.TestCase):
    def test_UI04_only_replace_unchanged_coordinator_guard(self):
        source = ".locals 6\nif-nez v0, :cond_0\ninvoke-static {}, Lx;->create()V"
        site = describe(source, 2, 3)
        site["dependency"] = "settings.coordinator"
        hit, = sites.positions(site, method(source), {})
        self.assertEqual((2, 3), (hit["index"], hit["end"]))
        for changed in ("if-eqz v0, :cond_0", "if-nez v1, :other"):
            self.assertFalse(sites.positions(site, method(source.replace("if-nez v0, :cond_0", changed)), {}))
        self.assertFalse(sites.positions(site, method(source.replace("create", "dispose")), {}))

    def test_NAV10_GPS02_street_before_provider_conversion(self):
        provider = "Lcom/waze/jni/protos/location/ProviderPosition;"
        body = ('.locals 1\nconst-string v0, "providerPosition"\n'
                'invoke-static {p1, v0}, Lx;->g(Ljava/lang/Object;Ljava/lang/String;)V\n'
                f'invoke-static {{p1}}, Lx;->convert({provider})LPosition;\n'
                'move-result-object p1\nreturn-void')
        target = method(body)
        target.signature = f"receive({provider})V"
        site = dict(dependency="navigation.street", anchor="before", context=dict(before=[], after=[]))
        point, = sites.positions(site, target, {})
        self.assertEqual(4, point["index"])
        for bad in (body.replace("p1, v0", "p0, v0"), body.replace("move-result-object p1", "return-void")):
            target.body = bad
            self.assertFalse(sites.positions(site, target, {}))

    def test_popup_requires_forwarded_item_and_unchanged_argument_order(self):
        owner = "com/waze/rtalerts/New"
        bridge = "Lcom/waze/rtalerts/Bridge;"
        signature = f"a({sites.ALERT}I)V"
        body = ('.locals 1\nconst-string v0, "alertData"\n'
                'invoke-static {p1, v0}, Lx;->g(Ljava/lang/Object;Ljava/lang/String;)V\n'
                f'iget-object p0, p0, L{owner};->a:{bridge}\n'
                f'invoke-interface {{p0, p1, p2}}, {bridge}->{signature}\nreturn-void')
        target = m.Method(owner, signature, {"public"}, "New.smali", 1, 20, body)
        self.assertTrue(sites.popup_bridge(target))
        for invalid in (body.replace("p1, p2", "p2, p1"), body.replace("alertData", "ping"),
                        body.replace("invoke-interface", "invoke-virtual"), body.replace("a:L", "a:Lother/")):
            target.body = invalid
            self.assertFalse(sites.popup_bridge(target))

    def test_popup_static_source_requires_matching_forwarder(self):
        call = ("invoke-virtual {p0, p1, p2}, Lcom/waze/rtalerts/RtAlertsNativeManager;"
                f"->openAlertPopup({sites.ALERT}I)V")
        site = dict(original=dict(method=f"LOld;->bridge(LOld;{sites.ALERT}I)V"), static=True,
                    patch_preview=[sites.POPUP_CALL], anchor="before", context=dict(after=[call, "return-void"]))
        self.assertTrue(sites.popup_source(site))
        site["context"]["after"][0] = call.replace("openAlertPopup", "openPingPopup")
        self.assertFalse(sites.popup_source(site))

    def test_shifted_result_register_and_copied_source(self):
        body = ".locals 2\ninvoke-static {}, LInfo;->count()I\nmove-result v1\n\nreturn-void"
        site = describe(body, 4)
        self.assertEqual({"1": ".locals 2"}, site["copied"])
        self.assertEqual(["v1"], site["patch_registers"])
        moved = body.replace("invoke-", ".line 10\ninvoke-").replace("v1", "v0")
        point, = sites.positions(site, method(moved), {})
        self.assertEqual((5, 5), (point["index"], point["end"]))
        self.assertEqual(["v0"], point["nearby_registers"])
        self.assertFalse(sites.positions(describe(body, 3), method(body), {}))

    def test_tied_boundaries_are_retained(self):
        body = ".locals 1\n" + "const/4 v0, 0x1\n" * 8 + "return-void"
        points = sites.positions(describe(body, 5), method(body), {})
        self.assertGreater(len(points), 1)

    def test_only_locals_replacement_is_inferred(self):
        body = ".locals 2\nconst/4 v0, 0x0\nreturn-void"
        hit, = sites.positions(describe(body, 1, 2), method(body), {})
        self.assertEqual((1, 2), (hit["index"], hit["end"]))
        self.assertFalse(sites.positions(describe(body, 2, 3), method(body), {}))

    def test_move_past_getter_not_before_result(self):
        site = dict(anchor="entry", patch_registers=["p3"])
        body = ".locals 3\ninvoke-virtual {p1}, LInfo;->minutes()I\nmove-result v2\nreturn-void"
        hit, = sites.positions(site, method(body), {"p3": ("v2", "minutes()I")})
        self.assertEqual(4, hit["index"])
        self.assertFalse(sites.positions(site, method(body), {"p3": ("v0", "minutes()I")}))

    def test_equivalence_never_crosses_executable_code_or_labels(self):
        point = dict(index=0, end=0)
        self.assertEqual("equivalent", history_check.same_boundary(["", ".line 1"], point, 2, 2))
        for line in ("return-void", ":cond_0", ".locals 1"):
            self.assertIsNone(history_check.same_boundary([line], point, 1, 1))

    def test_single_site_context_excludes_unrelated_checks(self):
        site = dict(dependency="navigation.progress", index=10, original=None, file="a")
        data = dict(reference="old", candidate="new", sites=[site], changes=[],
                    checks=[dict(check="a"), dict(check="b")])
        context = m.site_context(data, "navigation.progress:10")
        self.assertTrue(context["review_only"])
        self.assertEqual([dict(check="a")], context["checks"])
        with self.assertRaises(ValueError):
            m.site_context(data, "navigation.progress:11")

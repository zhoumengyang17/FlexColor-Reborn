"""设置模型 / XML plist / 0xB4C5 二进制往返测试。"""
from __future__ import annotations

import copy
import unittest

from fcr import settings as S
from fcr import settings_binary as SB


class SettingsTests(unittest.TestCase):
    def test_presets_registered(self):
        ids = [p["id"] for p in S.PRESETS]
        self.assertEqual(len(ids), len(set(ids)))
        for want in ("positive", "film_look", "highkey", "color_negative", "bw_negative", "none"):
            self.assertIn(want, ids)
            corr = S.preset_correction(want)
            self.assertEqual(S.preset_for_correction(corr), want, want)

    def test_default_setting_shape(self):
        sl = S.new_settings_list()
        setting = S.current_setting(sl)
        corr = setting["ImageCorrection"]
        self.assertEqual(corr["streamableVersion"], S.CORRECTION_VERSION)
        self.assertEqual(corr["Mode"], 0)
        self.assertEqual(corr["FilmType"], S.FILM_POSITIVE)
        self.assertEqual(len(corr["Gradations"]), S.CURVE_COUNT)
        for g in corr["Gradations"]:
            self.assertEqual([(p["X"], p["Y"]) for p in g["Points"]], [(0, 0), (255, 255)])
        desc = setting["ImageDescription"]
        self.assertEqual(desc["streamableVersion"], S.DESCRIPTION_VERSION)
        self.assertEqual(desc["Resolution"], 300)
        self.assertTrue(sl["ImageSettings"])

    def test_normalize_partial(self):
        sl = S.new_settings_list()
        raw = {"ImageSettings": [{"Name": "x", "ImageCorrection": {"Brightness": 12.6, "Gamma": 2.4}}]}
        norm = S.normalize_settings_list(raw)
        corr = S.current_setting(norm)["ImageCorrection"]
        self.assertAlmostEqual(float(corr["Brightness"]), 12.6, places=4)
        self.assertAlmostEqual(float(corr["Gamma"]), 2.4, places=4)
        # 缺失的曲线/色阶由访问器回退到默认，不应崩溃
        pts = S.gradation_points(corr, 0)
        self.assertEqual([(x, y) for x, y, _dy in pts], [(0, 0), (255, 255)])
        self.assertEqual(S.highlight4(corr), [16383] * 4)
        self.assertEqual(S.shadow4(corr), [1024] * 4)
        from fcr import pipeline
        import numpy as np
        dev = pipeline.develop(np.full((4, 4, 3), 5000, dtype=np.uint16), corr)
        self.assertEqual(dev.shape, (4, 4, 3))
        # 归一化幂等
        again = S.normalize_settings_list(copy.deepcopy(norm))
        self.assertEqual(again, norm)

    def test_set_current_correction(self):
        sl = S.new_settings_list()
        before = S.current_setting(sl)["Name"]
        new = S.set_current_correction(sl, S.preset_correction("film_look"), name="胶片感")
        self.assertEqual(S.current_setting(new)["Name"], "胶片感")
        self.assertEqual(S.preset_for_correction(S.current_setting(new)["ImageCorrection"]), "film_look")
        self.assertEqual(S.current_setting(sl)["Name"], before, "不应就地修改原对象")

    def test_xml_roundtrip(self):
        sl = S.new_settings_list()
        sl = S.set_current_correction(sl, S.preset_correction("film_look"), name="胶片感 <&>")
        xml = S.settings_to_xml(sl)
        self.assertTrue(xml.startswith(b"<?xml"))
        back = S.settings_from_xml(xml)
        corr_a = S.current_setting(sl)["ImageCorrection"]
        corr_b = S.current_setting(back)["ImageCorrection"]
        self.assertEqual(corr_a["Highlight"], corr_b["Highlight"])
        self.assertEqual(corr_a["Gamma"], corr_b["Gamma"])
        self.assertEqual(corr_a["USMAmount"], corr_b["USMAmount"])
        self.assertEqual(S.current_setting(back)["Name"], "胶片感 <&>")
        self.assertEqual(S.gradation_points(corr_a, 0), S.gradation_points(corr_b, 0))

    def test_binary_roundtrip(self):
        corr = S.preset_correction("film_look")
        grad = corr["Gradations"][0]
        grad["Points"] = [{"X": 0, "Y": 0, "DY": 1}, {"X": 64, "Y": 50, "DY": 1},
                          {"X": 180, "Y": 205, "DY": 1}, {"X": 255, "Y": 255, "DY": 1}]
        corr["ColorCorr"][1] = -17
        corr["NeutralPoint"] = [9000, 8100, 7300]
        for order in (">", "<"):
            body = SB.correction_to_binary_body(corr, order)
            back = SB.correction_from_binary_body(body, order)
            self.assertEqual(back["Highlight"], corr["Highlight"])
            self.assertAlmostEqual(float(back["Gamma"]), float(corr["Gamma"]), places=5)
            self.assertEqual(back["ColorCorr"][1], -17)
            self.assertEqual(back["DotColor"], corr["DotColor"])
            self.assertEqual(back["EndPoints"], corr["EndPoints"])
            self.assertEqual([(p[0], p[1]) for p in S.gradation_points(back, 0)],
                             [(0, 0), (64, 50), (180, 205), (255, 255)])
        desc = S.default_description()
        desc["Resolution"] = 2400
        desc["Mirror"] = True
        for order in (">", "<"):
            d2 = SB.description_from_binary_body(SB.description_to_binary_body(desc, order), order)
            self.assertEqual(d2["Resolution"], 2400)
            self.assertTrue(d2["Mirror"])

    def test_settings_binary_roundtrip(self):
        sl = S.new_settings_list()
        for order in (">", "<"):
            data = SB.settings_to_binary(sl, order)
            back = SB.settings_from_binary(data, order)
            self.assertEqual(len(back["ImageSettings"]), 1)
            self.assertEqual(S.current_setting(back)["Name"], S.current_setting(sl)["Name"])
        xml = S.settings_to_xml(sl)
        payload = SB.xml_tag_payload(xml)
        self.assertEqual(len(payload), 400000)
        self.assertEqual(int.from_bytes(payload[:4], "big"), len(xml))
        self.assertEqual(payload[4:4 + len(xml)], xml)
        self.assertEqual(payload[4 + len(xml):].strip(b"\x00"), b"")
        bpayload = SB.binary_tag_payload(sl)
        self.assertEqual(len(bpayload), 200000)
        self.assertEqual(SB.settings_from_binary(bpayload)["CurrentIx"], sl["CurrentIx"])


if __name__ == "__main__":
    unittest.main()
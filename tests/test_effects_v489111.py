"""4.8.9.1.11 新特效后端与 HTTP API 测试：HSL / 黑白 / 镜头 / 颗粒 / 暗角 / 除尘 / 自动裁边 / 同卷特效。"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np

from fcr import edits, effects, firmware as FW
from fcr import server as SRV

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "examples" / "demo_848.fff"

if not os.environ.get("FCR_FIRMWARE_DIR"):
    _fw = FW.find_firmware_dir(ROOT)
    if _fw:
        os.environ["FCR_FIRMWARE_DIR"] = str(_fw)


def post_json(url: str, body: dict | None = None):
    data = json.dumps(body or {}).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST", headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


class EffectsUnitTests(unittest.TestCase):
    def test_01_normalize_merge_neutral_and_summary(self):
        d = effects.default_effects()
        self.assertTrue(effects.is_neutral(d))
        self.assertEqual(set(d["hsl"]["bands"]), set(effects.HSL_BANDS))
        fx = effects.merge_effects(d, {"hsl": {"bands": {"red": {"s": 40}}}, "finish": {"structure": 25}})
        self.assertEqual(fx["hsl"]["bands"]["red"]["s"], 40.0)
        self.assertEqual(fx["hsl"]["bands"]["blue"]["s"], 0.0)
        self.assertEqual(fx["finish"]["structure"], 25.0)
        self.assertFalse(effects.is_neutral(fx))
        s = effects.summary(fx)
        self.assertTrue(s["hsl_active"])
        self.assertEqual(s["structure"], 25.0)
        self.assertIn("effects", s)
        # 越界与非法值被规范化
        bad = effects.normalize_effects({"mono": {"enabled": True, "filter": "bogus", "contrast": 999},
                                         "grain": {"amount": -5}, "dust": {"spots": [[2, -1, 99], {"x": 0.5, "y": 0.5, "r": 0.004}]}})
        self.assertEqual(bad["mono"]["filter"], "none")
        self.assertEqual(bad["mono"]["contrast"], 100.0)
        self.assertEqual(bad["grain"]["amount"], 0.0)
        self.assertEqual(len(bad["dust"]["spots"]), 2)
        self.assertLessEqual(bad["dust"]["spots"][0][2], 0.05)

    def test_02_hsl_band_selectivity(self):
        arr = np.zeros((8, 24, 3), dtype=np.float32)
        arr[:, 0:8] = (0.85, 0.10, 0.10)   # 红
        arr[:, 8:16] = (0.10, 0.10, 0.85)  # 蓝
        arr[:, 16:24] = (0.50, 0.50, 0.50)  # 灰
        base = arr.copy()
        out = effects.apply_hsl(arr, {"master": {}, "bands": {"red": {"s": -80, "l": -10}}})
        # 红色段变化显著
        self.assertGreater(np.abs(out[:, 0:8] - base[:, 0:8]).mean(), 0.1)
        # 其他色段与中性灰基本不变
        self.assertLess(np.abs(out[:, 8:16] - base[:, 8:16]).mean(), 0.02)
        self.assertLess(np.abs(out[:, 16:24] - base[:, 16:24]).mean(), 0.02)
        # 门控色相偏移
        shifted = effects.apply_hsl(base, {"master": {}, "bands": {"red": {"h": 100}}})
        self.assertGreater(np.abs(shifted[:, 0:8] - base[:, 0:8]).mean(), 0.05)
        # 主控关闭时返回同一数组内容
        same = effects.apply_hsl(base, {"master": {}, "bands": {}})
        self.assertTrue(np.array_equal(same, base))

    def test_03_mono_filters_and_contrast(self):
        arr = np.zeros((6, 18, 3), dtype=np.float32)
        arr[:, 0:6] = (0.9, 0.1, 0.1)
        arr[:, 6:12] = (0.1, 0.1, 0.9)
        arr[:, 12:18] = (0.4, 0.4, 0.4)
        off, is_mono = effects.apply_mono(arr, {"enabled": False})
        self.assertFalse(is_mono)
        self.assertIs(off, arr)
        red, is_mono = effects.apply_mono(arr, {"enabled": True, "filter": "red", "contrast": 0})
        self.assertTrue(is_mono)
        self.assertTrue(np.allclose(red[..., 0], red[..., 1]) and np.allclose(red[..., 1], red[..., 2]))
        self.assertGreater(red[0, 1, 0], red[0, 7, 0] + 0.2)  # 红滤镜下红比蓝亮
        hard, _ = effects.apply_mono(arr, {"enabled": True, "filter": "none", "contrast": 80})
        soft = arr.mean(axis=2)
        self.assertGreater(float(np.ptp(hard[..., 0])), float(np.ptp(soft)))

    def test_04_structure_glow_and_neutral_identity(self):
        yy, xx = np.mgrid[0:96, 0:128].astype(np.float32)
        img = np.clip((xx / 127.0) * 0.6 + (yy / 95.0) * 0.3, 0, 1)
        img[30:60, 40:80] = 0.85
        rgb = np.stack([img, img * 0.9, img * 0.8], axis=2).astype(np.float32)
        res = effects.apply_structure_glow(rgb, {"structure": 45, "glow": 30})
        self.assertEqual(res.shape, rgb.shape)
        self.assertFalse(np.array_equal(res, rgb))
        self.assertTrue(np.all(np.isfinite(res)))
        # 中性参数不改变像素
        skip = effects.apply_finish((rgb * 255).astype(np.uint8), effects.default_effects())
        self.assertTrue(np.array_equal(skip, (rgb * 255).astype(np.uint8)))

    def test_05_lens_distortion_ca_shape_dtype(self):
        yy, xx = np.mgrid[0:64, 0:96].astype(np.float32)
        rgb = np.stack([xx / 95.0, yy / 63.0, 0.5 + 0 * xx], axis=2)
        u8 = np.clip(rgb * 255, 0, 255).astype(np.uint8)
        out = effects.apply_lens(u8, {"distortion": 35, "ca": 50})
        self.assertEqual(out.shape, u8.shape)
        self.assertEqual(out.dtype, np.uint8)
        self.assertFalse(np.array_equal(out, u8))
        self.assertTrue(np.all(np.isfinite(out)))
        # 16-bit 保持位深
        u16 = np.clip(rgb * 65535, 0, 65535).astype(np.uint16)
        out16 = effects.apply_lens(u16, {"distortion": -25, "ca": -30})
        self.assertEqual(out16.dtype, np.uint16)
        self.assertEqual(out16.shape, u16.shape)
        # 灰度二维保持形状
        gray = u8[..., 0]
        outg = effects.apply_lens(gray, {"distortion": 20, "ca": 40})
        self.assertEqual(outg.shape, gray.shape)
        # 中性直接返回原对象
        self.assertIs(effects.apply_lens(u8, {"distortion": 0, "ca": 0}), u8)

    def test_06_grain_deterministic_and_vignette(self):
        rng = np.random.default_rng(7)
        rgb = rng.uniform(0.25, 0.75, (80, 120, 3)).astype(np.float32)
        g1 = effects.apply_grain(rgb, {"enabled": True, "amount": 60, "size": 40, "roughness": 50})
        g2 = effects.apply_grain(rgb, {"enabled": True, "amount": 60, "size": 40, "roughness": 50})
        self.assertTrue(np.array_equal(g1, g2))
        self.assertFalse(np.array_equal(g1, rgb))
        self.assertEqual(g1.shape, rgb.shape)
        self.assertTrue(np.all((g1 >= 0) & (g1 <= 1)))
        # 关闭/零强度不变
        self.assertTrue(np.array_equal(effects.apply_grain(rgb, {"enabled": False, "amount": 60}), rgb))
        self.assertTrue(np.array_equal(effects.apply_grain(rgb, {"enabled": True, "amount": 0}), rgb))
        # 暗角：四角变暗、中心基本不变
        flat = np.full((101, 151, 3), 0.7, dtype=np.float32)
        v = effects.apply_vignette(flat, {"enabled": True, "amount": 60, "midpoint": 40, "feather": 60})
        self.assertLess(float(v[0, 0, 0]), float(v[50, 75, 0]) - 0.1)
        self.assertAlmostEqual(float(v[50, 75, 0]), 0.7, places=3)
        # 负值产生提亮（复古镜头风格）
        vb = effects.apply_vignette(flat, {"enabled": True, "amount": -50})
        self.assertGreater(float(vb[0, 0, 0]), float(vb[50, 75, 0]))

    def test_07_detect_dust_and_repair_synthetic(self):
        h, w = 360, 540
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        base = 0.30 + 0.25 * (xx / (w - 1)) + 0.12 * (yy / (h - 1))
        clean = np.stack([base, base * 0.96, base * 0.9], axis=2).astype(np.float32)
        self.assertEqual(effects.detect_dust((clean * 255).astype(np.uint8), 50), [])
        dirty = clean.copy()
        cx, cy, rad = 320, 190, 3.0
        dist = np.hypot(xx - cx, yy - cy)
        blob = np.clip((rad - dist) / 1.0, 0.0, 1.0)
        dirty += blob[..., None] * 0.55  # 亮斑
        dx, dy = 130, 240
        db = np.clip((2.4 - np.hypot(xx - dx, yy - dy)) / 0.9, 0.0, 1.0)
        dirty -= db[..., None] * 0.35  # 暗斑
        u8 = np.clip(dirty * 255, 0, 255).astype(np.uint8)
        spots = effects.detect_dust(u8, 50, "both")
        self.assertGreaterEqual(len(spots), 2)
        self.assertLessEqual(len(spots), 6)
        near_light = min(abs(s[0] * (w - 1) - cx) + abs(s[1] * (h - 1) - cy) for s in spots)
        near_dark = min(abs(s[0] * (w - 1) - dx) + abs(s[1] * (h - 1) - dy) for s in spots)
        self.assertLess(near_light, 8)
        self.assertLess(near_dark, 8)
        # 模式过滤
        bright = effects.detect_dust(u8, 50, "bright")
        self.assertTrue(all(0 <= s[0] <= 1 and 0 <= s[1] <= 1 for s in bright))
        # 修补后亮斑处误差明显减小
        repaired = effects.apply_dust_spots(dirty, {"enabled": True, "spots": spots})
        err_before = float(np.abs(dirty[cy - 2:cy + 3, cx - 2:cx + 3] - clean[cy - 2:cy + 3, cx - 2:cx + 3]).mean())
        err_after = float(np.abs(repaired[cy - 2:cy + 3, cx - 2:cx + 3] - clean[cy - 2:cy + 3, cx - 2:cx + 3]).mean())
        self.assertLess(err_after, err_before * 0.6)
        self.assertEqual(effects.detect_dust(u8, 50, "both"), effects.detect_dust(u8, 50, "both"))
        self.assertEqual(effects.detect_dust(None, 50), [])

    def test_08_detect_borders_clean_black_white(self):
        yy, xx = np.mgrid[0:120, 0:180].astype(np.float32)
        clean = np.stack([60 + xx * 0.5, 80 + yy * 0.6, 100 + 0 * xx], axis=2).astype(np.uint8)
        self.assertIsNone(effects.detect_borders(clean))
        # 黑边（左 6% 右 4% 上 5% 下 4%）
        black = clean.copy()
        black[:, :11] = 2
        black[:, -7:] = 3
        black[:6, :] = 1
        black[-5:, :] = 2
        det = effects.detect_borders(black)
        self.assertIsNotNone(det)
        self.assertGreater(det["left"], 0.05)
        self.assertLess(det["right"], 0.97)
        self.assertGreater(det["top"], 0.04)
        self.assertLess(det["bottom"], 0.97)
        # 白边
        white = clean.copy()
        white[:, :12] = 253
        white[-6:, :] = 252
        detw = effects.detect_borders(white)
        self.assertIsNotNone(detw)
        self.assertGreater(detw["left"], 0.06)
        self.assertLess(detw["bottom"], 0.96)
        # 纯黑或过小图像返回 None
        self.assertIsNone(effects.detect_borders(np.zeros((120, 180, 3), dtype=np.uint8)))
        self.assertIsNone(effects.detect_borders(np.zeros((20, 20, 3), dtype=np.uint8)))

    def test_09_apply_all_keeps_16bit_and_combines_geometry(self):
        u16 = np.full((80, 160, 3), 30000, dtype=np.uint16)
        u16[:, 80:] = 45000
        sl = {"ImageSettings": [], "CurrentIx": 0,
              "FlexEdit": {"geometry": {"angle": 0, "crop": {"left": 0.0, "top": 0.0, "right": 0.75, "bottom": 1.0}},
                           "heal": {"enabled": True, "strokes": []},
                           "effects": {"hsl": {"master": {"s": 20}},
                                       "finish": {"structure": 15},
                                       "vignette": {"enabled": True, "amount": 30},
                                       "grain": {"enabled": True, "amount": 20}}}}
        out = edits.apply_all(u16, sl)
        self.assertEqual(out.dtype, np.uint16)
        self.assertEqual(out.shape, (80, 120, 3))
        self.assertFalse(np.array_equal(out[:, :, 0], u16[:, :120, 0]))
        s = edits.summary(sl)
        self.assertTrue(s["effects"]["hsl_active"])
        self.assertTrue(s["has_geometry"])
        # 中性 effects 不应改变打包像素
        sl2 = {"ImageSettings": [], "CurrentIx": 0}
        self.assertTrue(np.array_equal(edits.apply_all(u16, sl2), u16))


class EffectsHttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="fcr_fx_")
        cls.root = Path(cls.tmp.name)
        (cls.root / "assets").mkdir(parents=True, exist_ok=True)
        scene = ROOT / "assets" / "demo_scene.jpg"
        if scene.exists():
            shutil.copyfile(scene, cls.root / "assets" / "demo_scene.jpg")
        cls.inputs = cls.root / "inputs"
        cls.inputs.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(DEMO, cls.inputs / "demo_a.fff")
        shutil.copyfile(DEMO, cls.inputs / "demo_b.fff")
        cls.httpd = SRV.create_server("127.0.0.1", 0, project_root=cls.root, open_demo=True)
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.thread.join(timeout=5)
        st = cls.httpd.state
        if st.doc is not None:
            st.doc.close()
        cls.tmp.cleanup()

    def _fresh(self, two: bool = False):
        post_json(self.base + "/api/library/clear")
        paths = [str(self.inputs / "demo_a.fff")]
        if two:
            paths.append(str(self.inputs / "demo_b.fff"))
        status, st = post_json(self.base + "/api/library/add", {"paths": paths})
        self.assertEqual(status, 200, st)
        status, st = post_json(self.base + "/api/reset")
        self.assertEqual(status, 200, st)
        for r in st.get("roll_presets", []):
            post_json(self.base + "/api/rolls/delete", {"id": r["id"]})
        return st

    def test_01_fx_update_reset_and_history(self):
        st = self._fresh()
        status, st = post_json(self.base + "/api/fx/update",
                               {"effects": {"hsl": {"bands": {"green": {"s": 30}}},
                                            "finish": {"structure": 20, "glow": 10},
                                            "lens": {"distortion": 15, "ca": 8},
                                            "grain": {"enabled": True, "amount": 25, "size": 50, "roughness": 55},
                                            "vignette": {"enabled": True, "amount": 30, "midpoint": 45, "feather": 70}},
                                "label": "特效测试"})
        self.assertEqual(status, 200, st)
        fx = st["flex_edit"]["effects"]
        self.assertTrue(fx["hsl_active"])
        self.assertEqual(fx["structure"], 20.0)
        self.assertEqual(fx["glow"], 10.0)
        self.assertEqual(fx["lens"], {"distortion": 15.0, "ca": 8.0})
        self.assertEqual(fx["grain"]["amount"], 25.0)
        self.assertEqual(fx["vignette"]["amount"], 30.0)
        self.assertTrue(any(h["label"] == "特效测试" for h in st["history_entries"]))
        # 第二次只更新 mono，不覆盖已有参数
        status, st = post_json(self.base + "/api/fx/update",
                               {"effects": {"mono": {"enabled": True, "filter": "red", "contrast": 25}}})
        self.assertEqual(status, 200, st)
        fx = st["flex_edit"]["effects"]
        self.assertTrue(fx["mono"])
        self.assertEqual(fx["lens"]["distortion"], 15.0)
        self.assertEqual(fx["effects"]["mono"]["filter"], "red")
        # 重置
        status, st = post_json(self.base + "/api/fx/reset")
        self.assertEqual(status, 200, st)
        fx = st["flex_edit"]["effects"]
        self.assertFalse(fx["hsl_active"])
        self.assertFalse(fx["mono"])
        self.assertEqual(fx["lens"], {"distortion": 0.0, "ca": 0.0})
        self.assertEqual(fx["effects"]["grain"]["amount"], 0.0)

    def test_02_dust_detect_clear_and_crop_auto(self):
        self._fresh()
        status, st = post_json(self.base + "/api/dust/detect", {"sensitivity": 50, "mode": "both"})
        self.assertEqual(status, 200, st)
        self.assertIn("dust_found", st)
        self.assertEqual(st["flex_edit"]["effects"]["dust_count"], st["dust_found"])
        self.assertLessEqual(st["dust_found"], 30)  # 干净演示风景不应误报大量斑点
        status, st = post_json(self.base + "/api/dust/clear")
        self.assertEqual(status, 200, st)
        self.assertEqual(st["flex_edit"]["effects"]["dust_count"], 0)
        # 再次清除给出提示但不报错
        status, st = post_json(self.base + "/api/dust/clear")
        self.assertEqual(status, 200, st)
        # 干净演示图自动裁边不改 crop
        status, st = post_json(self.base + "/api/crop/auto")
        self.assertEqual(status, 200, st)
        self.assertFalse(st["flex_edit"]["has_geometry"])
        geo = st["flex_edit"]["geometry"]
        self.assertEqual(geo["crop"], {"left": 0.0, "top": 0.0, "right": 1.0, "bottom": 1.0})

    def test_03_roll_preset_inherits_effects_but_keeps_target_geometry(self):
        st = self._fresh(two=True)
        status, st = post_json(self.base + "/api/fx/update",
                               {"effects": {"hsl": {"bands": {"blue": {"h": -20, "s": 35}}},
                                            "mono": {"enabled": True, "filter": "orange", "contrast": 15},
                                            "finish": {"structure": 30, "glow": 12},
                                            "grain": {"enabled": True, "amount": 40},
                                            "vignette": {"enabled": True, "amount": 35},
                                            "dust": {"enabled": True, "spots": [[0.5, 0.5, 0.01]]}}})
        self.assertEqual(status, 200, st)
        status, st = post_json(self.base + "/api/rolls/save", {"name": "特效同卷"})
        self.assertEqual(status, 200, st)
        roll = next(r for r in st["roll_presets"] if r["name"] == "特效同卷")
        # 保存的同卷参数包含 effects 且不携带逐张除尘点
        status, st = post_json(self.base + "/api/rolls/apply", {"id": roll["id"], "scope": "current"})
        self.assertEqual(status, 200, st)
        # 目标照片保留自身几何与修复笔，同时继承特效
        status, st = post_json(self.base + "/api/crop/apply", {"crop": {"left": 0.05, "top": 0.05, "right": 0.95, "bottom": 0.95}})
        self.assertEqual(status, 200, st)
        status, st = post_json(self.base + "/api/rolls/apply", {"id": roll["id"], "scope": "current"})
        self.assertEqual(status, 200, st)
        geo = st["flex_edit"]["geometry"]
        self.assertAlmostEqual(geo["crop"]["left"], 0.05, places=3)
        fx = st["flex_edit"]["effects"]
        self.assertEqual(fx["effects"]["mono"]["filter"], "orange")
        self.assertEqual(fx["effects"]["finish"]["structure"], 30.0)
        self.assertEqual(fx["effects"]["vignette"]["amount"], 35.0)
        self.assertEqual(fx["dust_count"], 0)


if __name__ == "__main__":
    unittest.main()
"""模拟扫描端到端测试（小尺寸色卡，避免拖慢测试）。"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import numpy as np

from fcr import holders as H
from fcr import protocol as P
from fcr import scanner as SC
from fcr.threef import ScanFile


class ScannerTests(unittest.TestCase):
    def test_finish_dark_and_white(self):
        dark = np.array([35.0, 35.5, 34.5], dtype=np.float32)
        white = np.array([17400.0, 17410.0, 17390.0], dtype=np.float32)
        gain = SC.finish_dark_and_white(dark, white, 17406.0, 35.0)
        self.assertEqual(gain.shape, (3,))
        self.assertTrue(np.all(np.abs(gain - 1.0) < 0.01))

    def test_apply_calibration_is_linear(self):
        raw = np.full((4, 5, 3), 100, dtype=np.float32)
        out = SC.apply_calibration(raw, np.zeros(3), np.ones(3), 35.0)
        self.assertEqual(out.dtype, np.uint16)
        np.testing.assert_allclose(out.astype(np.float64), 135.0, atol=1.0)
        # 钳位到 0..16383
        hi = SC.apply_calibration(np.full((2, 2, 3), 16000.0, dtype=np.float32), np.zeros(3), np.ones(3), 1000.0)
        self.assertEqual(int(hi.max()), 16383)
        lo = SC.apply_calibration(np.zeros((2, 2, 3), dtype=np.float32), np.ones(3) * 50, np.ones(3), 35.0)
        self.assertEqual(int(lo.min()), 0)

    def test_realign_rgb_lines(self):
        # 每行通道常量：R/G/B 对齐后通道值来自不同延迟行，结果应逐通道恒等
        h, w = 40, 8
        scene = np.zeros((h, w, 3), dtype=np.float32)
        scene[:, :, 0] = 0.8
        scene[:, :, 1] = 0.5
        scene[:, :, 2] = 0.2
        for take in (1, 2, 3, 4):
            lines = np.repeat(scene.reshape(h, 1, w, 3), take, axis=1).reshape(h, w * take, 3)
            g = P.line_gap(take)
            out = SC.realign_rgb_lines(lines, take)
            self.assertEqual(g, 12 // take)
            # realign_rgb_lines 取 lines[2g:] / lines[g:-g] / lines[:-2g]
            self.assertEqual(out.shape, (h - 2 * g, w * take, 3))
            np.testing.assert_allclose(out[:, :, 0], 0.8, atol=1e-6)
            np.testing.assert_allclose(out[:, :, 1], 0.5, atol=1e-6)
            np.testing.assert_allclose(out[:, :, 2], 0.2, atol=1e-6)
        with self.assertRaises(ValueError):
            SC.realign_rgb_lines(np.zeros((4, 8, 3), dtype=np.float32), 1)

    def test_procedural_scene(self):
        s = SC.procedural_scene(320, 240)
        self.assertEqual(s.shape, (240, 320, 3))
        self.assertEqual(s.dtype, np.float32)
        self.assertGreaterEqual(float(s.min()), 0.0)
        self.assertLessEqual(float(s.max()), 1.0)
        self.assertGreater(float(s.std()), 0.05)

    def test_simulate_scan_end_to_end(self):
        frame = H.get_frame(0x7604, 1)  # 6×6
        self.assertIsNotNone(frame)
        chart = np.zeros((240, 320, 3), dtype=np.float32)
        chart[:, :, 0] = np.linspace(0.05, 0.9, 320)[None, :]
        chart[:, :, 1] = np.linspace(0.1, 0.7, 240)[:, None]
        chart[:, :, 2] = 0.3
        with tempfile.TemporaryDirectory(prefix="fcr_scan_") as td:
            out = Path(td) / "scan.fff"
            res = SC.simulate_scan(None, frame.key, 320, out, scene_array=chart, seed=42)
            self.assertTrue(res["ok"])
            self.assertTrue(out.exists())
            self.assertEqual(len(res["log"]), 9)
            self.assertEqual([e["no"] for e in res["log"]], list(range(1, 10)))
            self.assertEqual(res["take"], P.find_take_value(res["width"]))
            self.assertEqual(res["width"], 756)
            self.assertEqual(res["height"], 756)
            fw = res.get("firmware") or {}
            if fw.get("ok"):
                self.assertEqual(fw["summary"]["os_revision"], "R185")
                self.assertTrue(any("848 四件套校验通过" in e["detail"] for e in res["log"]))
            else:
                # 公开仓库不附带哈苏固件；缺失时扫描应降级为 warn 并继续
                self.assertTrue(any(e["status"] == "warn" and "固件" in e["detail"] for e in res["log"]))
            with ScanFile.open(out) as doc:
                info = doc.info()
                self.assertEqual(info["width"], 756)
                self.assertEqual(info["height"], 756)
                self.assertEqual(info["metadata"]["Take"], res["take"])
                self.assertTrue(info["metadata"]["Simulated"])
                self.assertEqual(info["metadata"]["FrameName"], "6×6（上）")
                raw = doc.load_raw()
                self.assertEqual(raw.shape, (756, 756, 3))
                self.assertEqual(raw.dtype, np.uint16)
                self.assertLessEqual(int(raw.max()), 16383)
                self.assertGreater(int(raw.max()), 12000)
                # 场景 sRGB 0.3 蓝 → 线性 0.073 × 曝光缩放；3F 读出为 gamma-2 工作域（未平方）
                b_mean = float(raw[:, :, 2].mean())
                self.assertGreater(b_mean, 800)
                self.assertLess(b_mean, 7000)
                # 3F 内非损坏提示
                self.assertEqual(info["notices"], [])

    def test_scan_unknown_frame_raises(self):
        with self.assertRaises(ValueError):
            SC.simulate_scan(None, "ffff:9", 300, None, scene_array=np.zeros((32, 32, 3), dtype=np.float32))


if __name__ == "__main__":
    unittest.main()
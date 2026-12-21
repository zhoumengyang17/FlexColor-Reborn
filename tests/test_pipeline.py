"""14-bit 显影管线测试。"""
from __future__ import annotations

import copy
import unittest

import numpy as np

from fcr import pipeline
from fcr import settings as S


def gradient_raw(h=32, w=300, top=6000.0):
    """平缓渐变（相邻列差 < 64，不触发斜率限制），值域 0..top。"""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    fx = xx / max(1, w - 1)
    fy = yy / max(1, h - 1)
    raw = np.stack([fx, fy, 0.5 * (fx + fy)], axis=-1) * top
    return np.clip(np.rint(raw), 0, 16383).astype(np.uint16)


def corr_linear():
    """数学恒等设置：关曲线（Gamma 2.0 为恒等），Highlight 16383 / Shadow 0。"""
    c = S.preset_correction("none")
    c["ApplyCurves"] = False
    c["Gamma"] = 2.0
    return c


def corr_none():
    return S.preset_correction("none")


class PipelineTests(unittest.TestCase):
    def test_linear_preset_is_identity_up_to_lut(self):
        raw = gradient_raw()
        dev = pipeline.develop(raw, corr_linear())
        self.assertEqual(dev.dtype, np.uint16)
        self.assertEqual(dev.shape, raw.shape)
        self.assertTrue(np.array_equal(dev, raw), "关曲线 + 无色阶（平缓渐变）应为 14-bit 直通")

    def test_none_preset_identity_gamma(self):
        # Gamma 2.0 在公开公式里 d=1 → 恒等；none 预设因此也只是恒等 + 色阶 0..16383
        raw = gradient_raw()
        dev = pipeline.develop(raw, corr_none())
        self.assertTrue(np.array_equal(dev, raw), "none 预设（平缓渐变）应为 14-bit 直通")

    def test_gradation_lut14_identity_and_scaling(self):
        lut = pipeline.gradation_lut14({"Gradations": [S.identity_gradation()]}, 0)
        self.assertEqual(len(lut), 16384)
        self.assertTrue(np.array_equal(lut, np.arange(16384, dtype=np.uint16)))
        # 提亮中间调的点曲线 (0,0)-(128,192)-(255,255)：Bezier 端点固定，中段应显著抬高
        lift = S.identity_gradation()
        lift["Points"] = [{"X": 0, "Y": 0, "DY": 1}, {"X": 128, "Y": 192, "DY": 1},
                          {"X": 255, "Y": 255, "DY": 1}]
        lut2 = pipeline.gradation_lut14({"Gradations": [lift]}, 0)
        self.assertEqual(int(lut2[0]), 0)
        self.assertEqual(int(lut2[16383]), 16383)
        self.assertGreater(int(lut2[8192]), 9800)
        self.assertTrue(np.all(np.diff(lut2.astype(np.int32)) >= 0), "提亮曲线应单调不降")

    def test_brightness_moves_mean(self):
        raw = gradient_raw()
        c0 = corr_linear()
        c1 = copy.deepcopy(c0)
        c1["Brightness"] = 25
        m0 = float(pipeline.develop(raw, c0).astype(np.float32).mean())
        m1 = float(pipeline.develop(raw, c1).astype(np.float32).mean())
        self.assertGreater(m1, m0 + 400)

    def test_contrast_changes_spread(self):
        l0 = pipeline.contrast_brightness_lut(0, 0)
        l1 = pipeline.contrast_brightness_lut(40, 0)
        self.assertLess(int(l1[2000]), int(l0[2000]), "正对比应压暗暗部")
        self.assertGreater(int(l1[12000]), int(l0[12000]), "正对比应提亮亮部")
        self.assertEqual(int(l1[0]), 0)
        self.assertEqual(int(l1[16383]), 16383)
        l2 = pipeline.contrast_brightness_lut(-40, 0)
        self.assertGreater(int(l2[2000]), int(l0[2000]), "负对比压缩暗部")
        self.assertLess(int(l2[12000]), int(l0[12000]), "负对比压缩亮部")

    def test_gray_mode_output(self):
        raw = gradient_raw()
        corr = S.preset_correction("bw_negative")
        dev = pipeline.develop(raw, corr)
        self.assertEqual(dev.shape, raw.shape)  # 显影始终产出 14-bit RGB
        p8 = pipeline.pack_output(dev, corr, 8)
        self.assertEqual(p8.dtype, np.uint8)
        self.assertEqual(p8.shape, raw.shape[:2])
        p16 = pipeline.pack_output(dev, corr, 16)
        self.assertEqual(p16.dtype, np.uint16)
        self.assertTrue(p16.max() > 255)
        # 黑白负片：应输出灰度 2D，且 RGB 成片在输出前被压成同值
        self.assertEqual(S.mode(corr), 2)
        self.assertTrue(S.is_gray_mode(corr))

    def test_pack_rgb_bits(self):
        raw = gradient_raw()
        corr = S.preset_correction("positive")
        dev = pipeline.develop(raw, corr)
        p8 = pipeline.pack_output(dev, corr, 8)
        p16 = pipeline.pack_output(dev, corr, 16)
        self.assertEqual(p8.dtype, np.uint8)
        self.assertEqual(p16.dtype, np.uint16)
        self.assertEqual(p8.shape, (32, 300, 3))
        # 16-bit 打包：14-bit 左移 2 位并复制高 2 位 → p16>>2 == dev 且 p16&3 == dev>>12
        self.assertTrue(np.array_equal((p16 >> 2).astype(np.uint16), np.clip(dev, 0, 16383)))
        self.assertTrue(np.array_equal((p16 & 3).astype(np.uint16), (np.clip(dev, 0, 16383) >> 12)))

    def test_point_curve_identity_and_linear(self):
        identity = [(0, 0), (255, 255)]
        t = pipeline._point_curve_table(tuple(identity))
        self.assertEqual(len(t), 256)
        self.assertTrue(np.array_equal(t, np.arange(256.0)))
        # 全部落在对角线上的多点：走分段线性退化分支，仍为恒等
        ident2 = [(0, 0), (40, 40), (128, 128), (200, 200), (255, 255)]
        self.assertTrue(np.array_equal(pipeline._point_curve_table(tuple(ident2)), np.arange(256.0)))
        # 4 个点（含端点）→ 3 次 Bernstein Bezier：只保证经过端点，内部点附近应平滑单调
        pts = [(0, 0), (64, 32), (192, 224), (255, 255)]
        t2 = pipeline._point_curve_table(tuple(pts))
        self.assertAlmostEqual(float(t2[0]), 0.0, places=6)
        self.assertAlmostEqual(float(t2[255]), 255.0, places=6)
        self.assertTrue(np.all(np.diff(t2) >= -1e-9), "单调输入应得单调曲线")
        self.assertLess(float(t2[64]), 64.0, "暗部压暗的中间控制点应拉低曲线")
        self.assertGreater(float(t2[192]), 192.0, "亮部提亮的中间控制点应抬高曲线")
        self.assertTrue(np.all(t2 >= 0) and np.all(t2 <= 255))

    def test_contrast_brightness_lut_identity(self):
        lut0 = pipeline.contrast_brightness_lut(0, 0)
        self.assertEqual(len(lut0), 16384)
        self.assertTrue(np.array_equal(lut0, np.arange(16384, dtype=np.uint16)))

    def test_histogram_and_stats(self):
        raw = gradient_raw()
        dev = pipeline.develop(raw, S.preset_correction("positive"))
        h = pipeline.histogram_from_dev(dev)
        for k in ("r", "g", "b", "l"):
            self.assertEqual(len(h[k]), 256)
            self.assertEqual(sum(h[k]), dev.shape[0] * dev.shape[1])
        self.assertGreaterEqual(h["clipped_shadow"], 0.0)
        self.assertLessEqual(h["clipped_shadow"], 1.0)
        st = pipeline.stats_from_dev(dev)
        self.assertEqual(len(st["mean8"]), 3)
        self.assertTrue(all(0.0 <= v <= 255.0 for v in st["mean8"]))

    def test_auto_levels_changes_endpoints(self):
        raw = gradient_raw()
        corr = corr_none()
        corr["Shadow"] = [960, 960, 960, 960]
        corr["Highlight"] = [14400, 14400, 14400, 14400]
        new = pipeline.auto_levels(raw, corr, 0.5, 99.5)
        self.assertIsNot(new, corr)
        self.assertEqual(len(new["Shadow"]), 4)
        self.assertEqual(len(new["Highlight"]), 4)
        s0 = np.mean(corr["Shadow"])
        s1 = np.mean(new["Shadow"])
        self.assertNotEqual(s1, s0)

    def test_downscale_and_preview_size(self):
        raw = gradient_raw(400, 600)
        small = pipeline.downscale_max_side(raw, 300)
        self.assertEqual(max(small.shape[:2]), 300)
        self.assertEqual(small.dtype, np.uint16)
        w, h = pipeline.flexcolor_preview_size(2244, 1683)
        self.assertEqual(w, 561)
        self.assertEqual(h, 420)


if __name__ == "__main__":
    unittest.main()
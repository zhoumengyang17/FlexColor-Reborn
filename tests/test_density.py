"""密度域 / Cineon 去色罩引擎测试。"""
from __future__ import annotations

import copy
import json
import os
import tempfile
import unittest
from pathlib import Path

import numpy as np

from fcr import density
from fcr import settings as S
from fcr import tiffio
from fcr.errors import UnsupportedError
from fcr.server import ApiError, AppState
from fcr.tiffsource import TiffDocument

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "examples" / "demo_848.fff"


def make_negative_raw(h=24, w=32, raw_max=16383):
    """合成带橙色片基的线性负片：三通道片基不同，白场不同，中间调为几何均值。"""
    base = np.array([0.80, 0.55, 0.30], dtype=np.float32) * raw_max
    white = np.array([0.10, 0.05, 0.02], dtype=np.float32) * raw_max
    raw = np.zeros((h, w, 3), dtype=np.float32)
    x = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :]
    # 从白场(raw_white)渐变到片基(raw_base)，中间经过几何均值
    for c in range(3):
        raw[..., c] = white[c] * np.power(base[c] / white[c], x)
    return np.clip(np.rint(raw), 0, raw_max).astype(np.uint16), base, white


def make_tinted_negative_raw(h=24, w=32, raw_max=16383):
    """在标准合成负片上只给中间调加入绿色色偏（片基/白场端点保持不变）。"""
    raw, base, white = make_negative_raw(h, w, raw_max)
    x = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :]
    arr = raw.astype(np.float32)
    arr[..., 1] *= (1.0 - 0.22 * np.sin(np.pi * x))
    arr = np.clip(np.rint(arr), 0, raw_max).astype(np.uint16)
    return arr, base, white


class DensityCoreTests(unittest.TestCase):
    def test_default_and_safe(self):
        d = density.default_density()
        self.assertFalse(d["Enabled"])
        self.assertTrue(d["FitToCineonBase"])
        self.assertEqual(d["OutputSpace"], "sRGB")
        bad = density.safe_density({
            "Enabled": 1, "InputSpace": "nope", "OutputSpace": "nope",
            "InputGain": 999, "MasterGain": -99, "ChannelGain": [9, -9],
            "Blackpoint": [999, -999, 0], "Exposure": 99, "Contrast": -999,
        })
        self.assertTrue(bad["Enabled"])
        self.assertEqual(bad["InputSpace"], "direct")
        self.assertEqual(bad["OutputSpace"], "sRGB")
        self.assertAlmostEqual(bad["InputGain"], 4.0)
        self.assertAlmostEqual(bad["MasterGain"], -0.75)
        self.assertEqual(bad["ChannelGain"], [0.75, -0.75, 0.0])
        self.assertEqual(bad["Blackpoint"][0], 64.0)
        self.assertAlmostEqual(bad["Exposure"], 4.0)
        self.assertAlmostEqual(bad["Contrast"], -100.0)
        self.assertEqual(len(bad["Dmin"]), 3)

    def test_density_formula_anchors_and_neutral_mask_removal(self):
        raw, base, white = make_negative_raw()
        cfg = density.default_density(True)
        cfg["HasBase"] = True
        cfg["RawBase"] = [float(x) for x in base]
        cfg["HasWhite"] = True
        cfg["RawWhite"] = [float(x) for x in white]
        corr = {"DensityCorrection": cfg}
        cfg = density.recalc_density_from_samples(raw, corr, 16383)
        # 合成图最左列 = 白场（高光），最右列 = 片基（黑点）
        self.assertEqual(cfg["Dmin"], sorted(cfg["Dmin"]))
        # 直接取片段映射：片基 Dmin -> 95，白场 Dmax -> 685
        dmin = np.array(cfg["Dmin"], dtype=np.float32).reshape(1, 1, 3)
        dmax = np.array(cfg["Dmax"], dtype=np.float32).reshape(1, 1, 3)
        assert np.allclose(cfg["Dmin"], density.sample_to_density(base, cfg, 16383))
        assert np.allclose(cfg["Dmax"], density.sample_to_density(white, cfg, 16383))
        base_codes = density.map_density_to_codes(dmin, cfg).reshape(3)
        white_codes = density.map_density_to_codes(dmax, cfg).reshape(3)
        np.testing.assert_allclose(base_codes, [95, 95, 95], atol=0.1)
        np.testing.assert_allclose(white_codes, [685, 685, 685], atol=0.1)
        # 三通道中间调（密度的几何中点）必须落在同一码值 -> 橙罩被逐通道消掉
        dmid = 0.5 * (dmin + dmax)
        mid_codes = density.map_density_to_codes(dmid, cfg).reshape(3)
        np.testing.assert_allclose(mid_codes, [390, 390, 390], atol=0.1)
        out, codes = density.render_density(raw, corr, 16383)
        # 中间列：密度中点 -> 三通道相等的中性灰
        mid_col = out[:, raw.shape[1] // 2, :]
        np.testing.assert_allclose(mid_col[:, 0], mid_col[:, 1], atol=2e-3)
        np.testing.assert_allclose(mid_col[:, 1], mid_col[:, 2], atol=2e-3)
        self.assertGreater(float(mid_col.mean()), 0.1)
        self.assertLess(float(mid_col.mean()), 0.9)

    def test_gray_point_neutralizes_residual_cast_and_clear(self):
        raw, _base, _white = make_tinted_negative_raw()
        corr = {"DensityCorrection": density.default_density(True)}
        cfg = density.auto_align(raw, corr, 16383)
        self.assertFalse(cfg["HasGrayPoint"])
        dmin0, dmax0 = list(cfg["Dmin"]), list(cfg["Dmax"])
        before, _ = density.render_density(raw, corr, 16383)
        h, w = raw.shape[:2]
        mid_x = (w // 2) / (w - 1)
        px_before = before[h // 2, w // 2] * 255.0
        self.assertGreater(float(px_before.max() - px_before.min()), 8.0)  # 确认合成片确实偏绿
        # 取样前 analyze 应报告未启用灰点
        self.assertFalse(density.analyze(raw, corr, 16383)["gray"]["enabled"])
        cfg = density.sample_patch(raw, corr, 16383, mid_x, 0.5, "gray")
        self.assertTrue(cfg["HasGrayPoint"])
        self.assertTrue(cfg["Enabled"])
        self.assertEqual(cfg["GrayPointXY"], [mid_x, 0.5])
        self.assertTrue(all(0.0 < v <= 1.0 for v in cfg["GrayPoint"]))
        # 灰点只做显示域中性平衡，不应改动 Dmin / Dmax 锚点
        np.testing.assert_allclose(cfg["Dmin"], dmin0, atol=1e-6)
        np.testing.assert_allclose(cfg["Dmax"], dmax0, atol=1e-6)
        after, _ = density.render_density(raw, corr, 16383)
        px_after = after[h // 2, w // 2] * 255.0
        self.assertLess(float(px_after.max() - px_after.min()), 0.6)  # 点击处 R=G=B
        # 亮度守恒：点击点的输出近似介于原三通道之间，整体亮度基本不变
        lum_before = 0.2126 * px_before[0] + 0.7152 * px_before[1] + 0.0722 * px_before[2]
        lum_after = 0.2126 * px_after[0] + 0.7152 * px_after[1] + 0.0722 * px_after[2]
        self.assertAlmostEqual(float(lum_after), float(lum_before), delta=1.5)
        ana = density.analyze(raw, corr, 16383)
        gray = ana["gray"]
        self.assertTrue(gray["enabled"])
        self.assertTrue(gray["balanced"])
        self.assertEqual(gray["residual"], 0)
        self.assertEqual(gray["x"], round(mid_x, 4))
        self.assertEqual(len(gray["gains"]), 3)
        self.assertEqual(len(gray["before_rgb"]), 3)
        self.assertEqual(len(gray["after_rgb"]), 3)
        # 改变曝光 / 对比等后续设置，灰点仍按当前渲染动态保持中性
        corr["DensityCorrection"]["Exposure"] = 0.75
        exp_out, _ = density.render_density(raw, corr, 16383)
        px_exp = exp_out[h // 2, w // 2] * 255.0
        self.assertLess(float(px_exp.max() - px_exp.min()), 0.6)
        self.assertGreater(float(exp_out.mean()), float(after.mean()))
        corr["DensityCorrection"]["Exposure"] = 0.0
        # 所有输出空间下点击处三通道一致（Cineon10 走码值平移）
        for sp in density.OUTPUT_SPACES:
            corr["DensityCorrection"]["OutputSpace"] = sp
            out_sp, _ = density.render_density(raw, corr, 16383)
            px_sp = out_sp[h // 2, w // 2] * 255.0
            self.assertLess(float(px_sp.max() - px_sp.min()), 1.0, sp)
        corr["DensityCorrection"]["OutputSpace"] = "sRGB"
        # 清除灰点：只撤掉灰点，渲染结果回到取样前
        cleared = density.clear_gray_point(corr)
        self.assertFalse(cleared["HasGrayPoint"])
        self.assertEqual(cleared["GrayPoint"], [0.0, 0.0, 0.0])
        restored, _ = density.render_density(raw, corr, 16383)
        np.testing.assert_allclose(restored, before, atol=1e-6)
        self.assertFalse(density.analyze(raw, corr, 16383)["gray"]["enabled"])

    def test_gray_point_rejects_black_or_blown_patch(self):
        raw, _base, _white = make_tinted_negative_raw()
        corr = {"DensityCorrection": density.default_density(True)}
        cfg = density.auto_align(raw, corr, 16383)
        # 固定片基/白场锚点，避免人工修改小区域后自动百分位重新贴合
        cfg["HasBase"] = True
        cfg["RawBase"] = [float(v) for v in raw[0, -1]]
        cfg["HasWhite"] = True
        cfg["RawWhite"] = [float(v) for v in raw[0, 0]]
        density.recalc_density_from_samples(raw, corr, 16383)
        dark = raw.copy()
        dark[10:14, 14:18, :] = 16383  # 高透射率 = 未曝光片基 = 密度黑位
        with self.assertRaises(ValueError) as cm:
            density.sample_patch(dark, corr, 16383, (16 + 0.5) / 31, (12 + 0.5) / 23, "gray")
        self.assertIn("太暗", str(cm.exception))
        blown = raw.copy()
        blown[10:14, 14:18, :] = 1  # 极低透射率 = 密度白位溢出
        with self.assertRaises(ValueError) as cm2:
            density.sample_patch(blown, corr, 16383, (16 + 0.5) / 31, (12 + 0.5) / 23, "gray")
        self.assertIn("高光溢出", str(cm2.exception))
        self.assertFalse(corr["DensityCorrection"].get("HasGrayPoint", False))

    def test_fit_toggle_gain_shift_blackpoint(self):
        d = np.array([[[0.2, 0.3, 0.4], [1.8, 1.9, 2.0]]], dtype=np.float32)
        cfg = density.default_density(True)
        cfg["Dmin"] = [0.2, 0.3, 0.4]
        cfg["Dmax"] = [1.8, 1.9, 2.0]
        codes = density.map_density_to_codes(d, cfg).reshape(-1, 3)
        np.testing.assert_allclose(codes[0], [95, 95, 95], atol=0.1)
        np.testing.assert_allclose(codes[1], [685, 685, 685], atol=0.1)
        # 关闭 Fit -> 0..1023
        cfg["FitToCineonBase"] = False
        codes_off = density.map_density_to_codes(d, cfg).reshape(-1, 3)
        np.testing.assert_allclose(codes_off[0], [0, 0, 0], atol=0.1)
        np.testing.assert_allclose(codes_off[1], [1023, 1023, 1023], atol=0.1)
        # MasterShift + 黑位 + ChannelGain
        cfg["FitToCineonBase"] = True
        cfg["MasterShift"] = 0.05
        cfg["Blackpoint"] = [10.0, 0.0, -10.0]
        cfg["ChannelGain"] = [0.1, 0.0, -0.1]
        c2 = density.map_density_to_codes(d, cfg).reshape(-1, 3)
        self.assertAlmostEqual(c2[0, 0], 95 + 0.05 * 590 + 10, places=1)
        self.assertAlmostEqual(c2[0, 2], 95 + 0.05 * 590 - 10, places=1)
        self.assertGreater(c2[1, 0] - c2[0, 0], 590)  # gain > 1
        self.assertLess(c2[1, 2] - c2[0, 2], 590)     # gain < 1

    def test_sample_auto_analyze(self):
        raw, base, white = make_negative_raw()
        corr = {"DensityCorrection": density.default_density(True)}
        cfg = density.auto_align(raw, corr, 16383)
        self.assertTrue(cfg["Enabled"])
        self.assertEqual(cfg["ChannelGain"], [0.0, 0.0, 0.0])
        self.assertTrue(_valid_anchors(cfg))
        # 在右端片基取样；最右列是片基、最左列是白场
        cfg2 = density.sample_patch(raw, corr, 16383, 0.999, 0.5, "base")
        self.assertTrue(cfg2["HasBase"])
        self.assertAlmostEqual(cfg2["Dmin"][0], float(density.sample_to_density(cfg2["RawBase"], cfg2, 16383)[0]), places=3)
        cfg3 = density.sample_patch(raw, corr, 16383, 0.0, 0.5, "white")
        self.assertTrue(cfg3["HasWhite"])
        with self.assertRaises(ValueError):
            density.sample_patch(raw, corr, 16383, 0.5, 0.5, "bogus")
        ana = density.analyze(raw, {"DensityCorrection": cfg3}, 16383)
        self.assertTrue(ana["enabled"])
        self.assertEqual(len(ana["waveform"]), 3)
        self.assertEqual(len(ana["waveform"][0]), 256)
        self.assertEqual(len(ana["curves"]), 3)
        self.assertEqual(len(ana["curves"][0]), 96)
        self.assertEqual(len(ana["base_codes"]), 3)
        for key in ("clip_low", "clip_high", "clip_black", "clip_max", "dmin", "dmax", "slopes", "anchors"):
            self.assertIn(key, ana)
        self.assertEqual(ana["anchors"]["black"], 95)
        self.assertEqual(ana["anchors"]["grey18"], 470)
        self.assertEqual(ana["anchors"]["white"], 685)
        # 未启用时 analyze 返回 enabled False
        ana_off = density.analyze(raw, {"DensityCorrection": density.default_density(False)}, 16383)
        self.assertFalse(ana_off["enabled"])

    def test_output_spaces_and_pack(self):
        raw, base, white = make_negative_raw()
        corr = {"DensityCorrection": density.default_density(True)}
        density.auto_align(raw, corr, 16383)
        outs = {}
        for sp in density.OUTPUT_SPACES:
            corr["DensityCorrection"]["OutputSpace"] = sp
            out, codes = density.render_density(raw, corr, 16383)
            outs[sp] = out
            self.assertEqual(out.shape, raw.shape)
            self.assertTrue(np.all(out >= 0.0) and np.all(out <= 1.0))
        # Cineon10 输出 = 码值 / 1023
        np.testing.assert_allclose(outs["Cineon10"], np.clip(codes / 1023.0, 0, 1), atol=1e-5)
        # sRGB 中间调比 Log 中间调更亮；LogC3 值约在 0.39 附近
        self.assertGreater(float(outs["sRGB"].mean()), float(outs["ARRI LogC3"].mean()))
        self.assertGreater(float(outs["Rec709"].mean()), 0.1)
        # 输出空间名齐全
        self.assertEqual(set(density.OUTPUT_SPACE_NAMES), set(density.OUTPUT_SPACES))
        # 8/16-bit pack
        corr["DensityCorrection"]["OutputSpace"] = "sRGB"
        p8 = density.pack_density(raw, corr, 8, 16383)
        p16 = density.pack_density(raw, corr, 16, 16383)
        self.assertEqual(p8.dtype, np.uint8)
        self.assertEqual(p16.dtype, np.uint16)
        self.assertEqual(p8.shape, raw.shape)
        self.assertLessEqual(int(p16.max()), 65535)
        with self.assertRaises(ValueError):
            density.pack_density(raw, corr, 12, 16383)
        # 灰度模式
        corr["Mode"] = 2
        pg = density.pack_density(raw, corr, 8, 16383)
        self.assertEqual(pg.ndim, 2)
        # 线稿模式只含 0 / 255
        corr["Mode"] = 3
        pl = density.pack_density(raw, corr, 8, 16383)
        self.assertTrue(set(np.unique(pl)).issubset({0, 255}))

    def test_input_space_matrix_and_gain(self):
        raw = np.full((4, 4, 3), 8000, dtype=np.uint16)
        cfg = density.default_density(True)
        cfg["Dmin"] = [0.2, 0.2, 0.2]
        cfg["Dmax"] = [2.0, 2.0, 2.0]
        d_direct = density.raw_to_density(raw, cfg, 16383)
        cfg2 = copy.deepcopy(cfg)
        cfg2["InputSpace"] = "AdobeRGB"
        d_adobe = density.raw_to_density(raw, cfg2, 16383)
        self.assertFalse(np.allclose(d_direct, d_adobe))
        cfg3 = copy.deepcopy(cfg)
        cfg3["InputGain"] = 2.0
        d_gain = density.raw_to_density(raw, cfg3, 16383)
        import math
        self.assertTrue(np.all(np.abs(d_gain - (d_direct - math.log10(2.0))) < 0.02))

    def test_grading_controls(self):
        raw, _base, _white = make_negative_raw()
        corr = {"DensityCorrection": density.default_density(True)}
        density.auto_align(raw, corr, 16383)
        base_out, _ = density.render_density(raw, corr, 16383)
        corr["DensityCorrection"]["Exposure"] = 1.0
        exp_out, _ = density.render_density(raw, corr, 16383)
        self.assertGreater(float(exp_out.mean()), float(base_out.mean()))
        corr["DensityCorrection"]["Exposure"] = 0.0
        corr["DensityCorrection"]["Saturation"] = 100.0
        sat_out, _ = density.render_density(raw, corr, 16383)
        spread0 = float(np.mean(base_out.max(axis=2) - base_out.min(axis=2)))
        spread1 = float(np.mean(sat_out.max(axis=2) - sat_out.min(axis=2)))
        self.assertGreater(spread1, spread0)
        corr["DensityCorrection"]["Saturation"] = 0.0
        corr["DensityCorrection"]["Contrast"] = 60.0
        con_out, _ = density.render_density(raw, corr, 16383)
        self.assertFalse(np.allclose(con_out, base_out))
        corr["DensityCorrection"]["Contrast"] = 0.0
        corr["DensityCorrection"]["Temperature"] = 80.0
        temp_out, _ = density.render_density(raw, corr, 16383)
        self.assertGreater(float(temp_out[..., 0].mean() - temp_out[..., 2].mean()),
                           float(base_out[..., 0].mean() - base_out[..., 2].mean()))

    def test_rolls_store(self):
        with tempfile.TemporaryDirectory(prefix="fcr_rolls_") as td:
            cfg = density.default_density(True)
            cfg["RawBase"] = [1000, 1200, 1400]
            cfg["HasBase"] = True
            entry, rolls = density.save_roll(td, "5207 第 3 卷", cfg)
            self.assertEqual(entry["name"], "5207 第 3 卷")
            self.assertEqual(len(rolls), 1)
            loaded = density.load_rolls(td)
            self.assertEqual(loaded[0]["id"], entry["id"])
            # 同名覆盖
            cfg["MasterGain"] = 0.12
            entry2, rolls2 = density.save_roll(td, "5207 第 3 卷", cfg)
            self.assertEqual(len(rolls2), 1)
            self.assertNotEqual(entry2["id"], entry["id"])
            # 套用
            corr = {"DensityCorrection": density.default_density(False)}
            applied = density.apply_roll(td, entry2["id"], corr)
            self.assertTrue(applied["Enabled"])
            self.assertAlmostEqual(corr["DensityCorrection"]["MasterGain"], 0.12)
            with self.assertRaises(KeyError):
                density.apply_roll(td, "nope", corr)
            with self.assertRaises(ValueError):
                density.save_roll(td, "  ", cfg)
            # 删除
            left = density.delete_roll(td, entry2["id"])
            self.assertEqual(left, [])
            self.assertTrue((Path(td) / "out" / "density_rolls.json").exists())


def _valid_anchors(cfg):
    return all(cfg["Dmax"][i] - cfg["Dmin"][i] >= 0.02 for i in range(3))


class DensityTiffAndStateTests(unittest.TestCase):
    def test_tiff_document_16bit_and_reject_8bit(self):
        raw, _base, _white = make_negative_raw(20, 30, raw_max=65535)
        with tempfile.TemporaryDirectory(prefix="fcr_tiff_") as td:
            p16 = Path(td) / "linear16.tif"
            tiffio.write_tiff(p16, raw, bits=16, dpi=300)
            doc = TiffDocument.open(p16)
            self.assertTrue(doc.is_external_tiff)
            self.assertEqual((doc.width, doc.height), (30, 20))
            got = doc.load_raw()
            self.assertEqual(got.dtype, np.uint16)
            np.testing.assert_array_equal(got, raw)
            info = doc.info()
            self.assertEqual(info["kind"], "tiff")
            self.assertFalse(info["can_save_3f"])
            self.assertEqual(info["settings_source"], "tiff")
            corr = info["description"]  # 只是 ImageDescription；真正设置检查如下
            del corr
            setting = S.current_setting(doc.settings_list)
            dc = setting["ImageCorrection"]["DensityCorrection"]
            self.assertTrue(dc["Enabled"])
            self.assertEqual(dc["InputSpace"], "AdobeRGB")
            doc.close()
            # 8-bit TIFF 被拒绝
            p8 = Path(td) / "linear8.tif"
            tiffio.write_tiff(p8, (raw >> 8).astype(np.uint8), bits=8, dpi=300)
            with self.assertRaises(UnsupportedError):
                TiffDocument.open(p8)
            # 损坏文件
            bad = Path(td) / "bad.tif"
            bad.write_bytes(b"not a tiff")
            with self.assertRaises(Exception):
                TiffDocument.open(bad)

    def test_appstate_density_flow_and_export(self):
        with tempfile.TemporaryDirectory(prefix="fcr_state_") as td:
            st = AppState(td)
            res = st.open_path(DEMO)
            self.assertEqual(res["file"]["kind"], "3f")
            self.assertFalse(res["density"]["enabled"])
            res = st.apply_preset("density_negative")
            self.assertTrue(res["density"]["enabled"])
            d = res["density"]
            self.assertEqual(d["base_codes"], [95.0, 95.0, 95.0])
            self.assertEqual(d["white_codes"], [685.0, 685.0, 685.0])
            self.assertAlmostEqual(d["clip_low"] + d["clip_high"] < 1.0, True)
            # 自动对齐 / 取样 / 重置
            res = st.density_auto()
            self.assertTrue(res["density"]["enabled"])
            res = st.density_sample("base", 0.5, 0.5)
            cfg = res["settings"]["ImageSettings"][0]["ImageCorrection"]["DensityCorrection"]
            self.assertTrue(cfg["HasBase"])
            res = st.density_sample("white", 0.05, 0.95)
            cfg = res["settings"]["ImageSettings"][0]["ImageCorrection"]["DensityCorrection"]
            self.assertTrue(cfg["HasWhite"])
            # 灰点吸管：取样后在中性参考点三通道收敛；清除只撤掉灰点
            res = st.density_sample("gray", 0.8, 0.8)
            cfg = res["settings"]["ImageSettings"][0]["ImageCorrection"]["DensityCorrection"]
            self.assertTrue(cfg["HasGrayPoint"])
            self.assertEqual(cfg["GrayPointXY"], [0.8, 0.8])
            self.assertTrue(res["density"]["gray"]["enabled"])
            self.assertTrue(res["density"]["gray"]["balanced"])
            self.assertLessEqual(res["density"]["gray"]["residual"], 2)
            cleared = st.density_clear_gray()
            cfg_clr = cleared["settings"]["ImageSettings"][0]["ImageCorrection"]["DensityCorrection"]
            self.assertFalse(cfg_clr["HasGrayPoint"])
            self.assertFalse(cleared["density"]["gray"]["enabled"])
            self.assertTrue(cfg_clr["HasWhite"])
            # 重新取一次灰点，继续后面的输出空间与导出测试
            res = st.density_sample("gray", 0.8, 0.8)
            # 修改输出空间 & 参数后 develop
            corr = res["settings"]["ImageSettings"][0]["ImageCorrection"]
            corr["DensityCorrection"]["OutputSpace"] = "ARRI LogC3"
            corr["DensityCorrection"]["Saturation"] = 20
            res = st.develop(res["settings"])
            self.assertEqual(res["density"]["output_space"], "ARRI LogC3")
            # 导出 Log 中间片：不嵌 ICC 且有说明
            rlog = st.export_image(fmt="tif", bits=16, path=str(Path(td) / "out" / "logc3.tif"))
            self.assertEqual(rlog["pipeline"], "density")
            self.assertEqual(rlog["output_space"], "ARRI LogC3")
            self.assertFalse(rlog["icc"])
            self.assertIn("Log", rlog["note"])
            # sRGB 成片：嵌入 ICC
            corr["DensityCorrection"]["OutputSpace"] = "sRGB"
            st.develop(res["settings"])
            rs = st.export_image(fmt="tif", bits=16, path=str(Path(td) / "out" / "srgb.tif"))
            self.assertEqual(rs["pipeline"], "density")
            self.assertTrue(rs["icc"])
            self.assertIsNone(rs["note"])
            self.assertEqual(rs["output_space"], "sRGB")
            # 同卷保存 / 套用 / 删除
            st2 = st.density_save_roll("测试卷 1")
            self.assertEqual(len(st2["density_rolls"]), 1)
            rid = st2["density_rolls"][0]["id"]
            st.density_reset()
            st3 = st.density_apply_roll(rid)
            applied = st3["settings"]["ImageSettings"][0]["ImageCorrection"]["DensityCorrection"]
            self.assertEqual(applied["OutputSpace"], "sRGB")
            st4 = st.density_delete_roll(rid)
            self.assertEqual(st4["density_rolls"], [])
            # 另存 3F 保留 DensityCorrection
            saved = st.save_3f(path=str(Path(td) / "out" / "density.fff"))
            self.assertTrue(saved["saved"]["ok"])
            opened = st.open_path(saved["saved"]["path"])
            self.assertTrue(opened["density"]["enabled"])
            op_cfg = opened["settings"]["ImageSettings"][0]["ImageCorrection"]["DensityCorrection"]
            self.assertEqual(op_cfg["OutputSpace"], "sRGB")
            # 禁用后回到原 14-bit 管线
            off = st.density_enable(False)
            self.assertFalse(off["density"]["enabled"])
            self.assertNotEqual(off["active_preset"], "density_negative")
            # 未启用时 render_density 报错
            with self.assertRaises(ValueError):
                density.render_density(np.zeros((2, 2, 3), dtype=np.uint16),
                                       {"DensityCorrection": density.default_density(False)})
            if getattr(st, "doc", None) is not None:
                st.doc.close()

    def test_appstate_gray_live_preview_uses_half_res_and_keeps_full_sample(self):
        import io
        from PIL import Image

        with tempfile.TemporaryDirectory(prefix="fcr_gray_live_") as td:
            st = AppState(td)
            res = st.open_path(DEMO)
            self.assertEqual(res["preview_size"], [1400, 1050])
            st.apply_preset("density_negative")
            rev0 = st.state()["preview_rev"]
            live = st.density_sample("gray", 0.8, 0.8, live=True)
            cfg_live = live["settings"]["ImageSettings"][0]["ImageCorrection"]["DensityCorrection"]
            self.assertTrue(cfg_live["HasGrayPoint"])
            self.assertEqual(cfg_live["GrayPointXY"], [0.8, 0.8])
            self.assertTrue(live["density"]["gray"]["balanced"])
            self.assertLessEqual(live["density"]["gray"]["residual"], 2)
            self.assertGreater(live["preview_rev"], rev0)
            # 拖动预览仍报告全尺寸布局，但 JPEG 本身走半分辨率以提速
            self.assertEqual(live["preview_size"], [1400, 1050])
            with Image.open(io.BytesIO(st.preview_jpeg)) as im:
                self.assertEqual(im.size, (700, 525))
            # 松开后全分辨率重算：灰点原始取样值不因预览分辨率变化
            final = st.density_sample("gray", 0.8, 0.8)
            cfg_final = final["settings"]["ImageSettings"][0]["ImageCorrection"]["DensityCorrection"]
            self.assertEqual(cfg_final["GrayPoint"], cfg_live["GrayPoint"])
            self.assertGreater(final["preview_rev"], live["preview_rev"])
            with Image.open(io.BytesIO(st.preview_jpeg)) as im:
                self.assertEqual(im.size, (1400, 1050))
            if getattr(st, "doc", None) is not None:
                st.doc.close()

    def test_appstate_tiff_open_export_and_save_guard(self):
        raw, _b, _w = make_negative_raw(24, 32, raw_max=65535)
        with tempfile.TemporaryDirectory(prefix="fcr_tiff_app_") as td:
            st = AppState(td)
            p = Path(td) / "linear16.tif"
            tiffio.write_tiff(p, raw, bits=16, dpi=300)
            res = st.open_path(p)
            self.assertTrue(res["has_file"])
            self.assertEqual(res["file"]["kind"], "tiff")
            self.assertFalse(res["file"]["can_save_3f"])
            self.assertTrue(res["density"]["enabled"])
            self.assertEqual(res["file"]["width"], 32)
            self.assertEqual(res["file"]["height"], 24)
            self.assertEqual(res["file"]["raw_bits"], 16)
            self.assertEqual(res["file"]["settings_source"], "tiff")
            r = st.export_image(fmt="tif", bits=16, path=str(Path(td) / "out" / "tiff_out.tif"))
            self.assertEqual(r["pipeline"], "density")
            self.assertTrue(Path(r["path"]).exists())
            with self.assertRaises(ApiError):
                st.save_3f()
            # 8-bit TIFF 报错
            p8 = Path(td) / "bad8.tif"
            tiffio.write_tiff(p8, (raw >> 8).astype(np.uint8), bits=8, dpi=300)
            with self.assertRaises(ApiError):
                st.open_path(p8)


if __name__ == "__main__":
    unittest.main()
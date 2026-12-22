"""回归测试：灰度特效形状、虚拟副本批量操作与历史重做分支。"""
from __future__ import annotations

import io
import tempfile
import types
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from fcr import edits, effects, pngio, server as SRV

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "examples" / "demo_848.fff"


class RegressionV481310Tests(unittest.TestCase):
    def test_gray_finish_and_lens_keep_2d_shape(self):
        rng = np.random.default_rng(7)
        u8 = rng.integers(0, 256, (32, 48), dtype=np.uint8)
        fix = {
            "hsl": {"master": {"l": 12}},
            "grain": {"enabled": True, "amount": 35},
            "vignette": {"enabled": True, "amount": 25},
        }
        out = effects.apply_finish(u8, fix)
        self.assertEqual(out.shape, u8.shape)
        self.assertEqual(out.dtype, np.uint8)
        self.assertFalse(np.array_equal(out, u8))
        # 任何进入管线的 (H,W,1) 单通道数组都应按灰度处理，而不是被当成 RGB。
        out_sq = effects.apply_finish(u8[..., None], fix)
        self.assertEqual(out_sq.shape, u8.shape)
        u16 = (u8.astype(np.uint16) * 257)
        out16 = effects.apply_finish(u16, fix)
        self.assertEqual(out16.shape, u16.shape)
        self.assertEqual(out16.dtype, np.uint16)
        # 镜头畸变/色差在灰度输入下同样返回 H×W
        lens = effects.apply_lens(u8, {"distortion": 25, "ca": 30})
        self.assertEqual(lens.shape, u8.shape)
        lens16 = effects.apply_lens(u16, {"distortion": -20, "ca": -15})
        self.assertEqual(lens16.shape, u16.shape)

    def test_gray_image_with_finish_effect_preview_and_export(self):
        with tempfile.TemporaryDirectory(prefix="fcr_gray_fx_") as td:
            st = SRV.AppState(td)
            st.open_path(DEMO)
            st.apply_preset("bw_negative")
            st.fx_update({"grain": {"enabled": True, "amount": 25},
                          "hsl": {"master": {"l": 5}}}, "灰度特效")
            with Image.open(io.BytesIO(st.preview_jpeg)) as im:
                self.assertEqual(im.size, tuple(st.preview_size))
            root = Path(td) / "out"
            rj = st.export_image(fmt="jpg", bits=8, path=str(root / "gray_fx.jpg"))
            self.assertEqual(rj["pixels"], "gray")
            with Image.open(rj["path"]) as im:
                self.assertEqual(im.mode, "L")
            rp = st.export_image(fmt="png", bits=16, path=str(root / "gray_fx.png"))
            self.assertEqual(rp["pixels"], "gray")
            hdr = pngio.png_header(rp["path"])
            self.assertEqual((hdr["bit_depth"], hdr["color_type"]), (16, 0))
            rt = st.export_image(fmt="tif", bits=16, path=str(root / "gray_fx.tif"))
            self.assertEqual(rt["pixels"], "gray")
            if getattr(st, "doc", None) is not None:
                st.doc.close()

    def test_virtual_copy_batch_auto_and_export_keep_active_and_root(self):
        with tempfile.TemporaryDirectory(prefix="fcr_vc_batch_") as td:
            st = SRV.AppState(td)
            st.open_path(DEMO)
            root_id = st.active_id
            st.fx_update({"hsl": {"master": {"l": 25}}}, "根条目调整")
            st.create_virtual_copy(root_id)
            lib = st.state()["library"]
            vc_id = next(e["id"] for e in lib if e.get("virtual_copy"))
            st.switch_library_item(vc_id)
            st.fx_update({"hsl": {"master": {"l": -35}}}, "副本调整")
            self.assertEqual(st.active_id, vc_id)

            st.batch_auto()
            self.assertEqual(st.active_id, vc_id)
            self.assertTrue(st.state()["active_virtual"])
            root_l = edits.get_flexedit(st._find_entry(root_id)["settings_list"])["effects"]["hsl"]["master"]["l"]
            vc_l = edits.get_flexedit(st._find_entry(vc_id)["settings_list"])["effects"]["hsl"]["master"]["l"]
            self.assertEqual(root_l, 25.0)
            self.assertEqual(vc_l, -35.0)

            out_dir = Path(td) / "batch_out"
            st.batch_export(fmt="jpg", bits=8, quality=80, out_dir=str(out_dir))
            self.assertEqual(st.active_id, vc_id)
            self.assertTrue(st.state()["active_virtual"])
            root_l = edits.get_flexedit(st._find_entry(root_id)["settings_list"])["effects"]["hsl"]["master"]["l"]
            vc_l = edits.get_flexedit(st._find_entry(vc_id)["settings_list"])["effects"]["hsl"]["master"]["l"]
            self.assertEqual(root_l, 25.0)
            self.assertEqual(vc_l, -35.0)
            if getattr(st, "doc", None) is not None:
                st.doc.close()

    def test_append_history_truncates_redo_branch(self):
        with tempfile.TemporaryDirectory(prefix="fcr_hist_") as td:
            st = SRV.AppState(td)
            st.open_path(DEMO)
            st.fx_update({"hsl": {"master": {"l": 10}}}, "步骤一")
            st.fx_update({"hsl": {"master": {"l": 20}}}, "步骤二")
            st.history_jump(0)
            entry = st._find_entry(st.active_id)
            self.assertEqual(st.state()["history_index"], 0)
            st._append_history_to_entry(entry, "批量应用")
            hist = entry["history"]
            self.assertEqual(len(hist), 2)
            self.assertEqual(hist[-1]["label"], "批量应用")
            self.assertEqual(entry["history_index"], 1)
            if getattr(st, "doc", None) is not None:
                st.doc.close()


    def test_batch_export_reports_jpeg_effective_8bit(self):
        with tempfile.TemporaryDirectory(prefix="fcr_batch_bits_") as td:
            st = SRV.AppState(td)
            st.open_path(DEMO.resolve())
            res = st.batch_export(fmt="jpg", bits=16, quality=80, out_dir=str(Path(td) / "out"))
            br = res["batch_result"]
            self.assertEqual(br["format"], "jpg")
            self.assertEqual(br["bits"], 8)
            row = br["results"][0]["result"]
            self.assertEqual(row["bits"], 8)
            self.assertEqual(row["requested_bits"], 16)
            if getattr(st, "doc", None) is not None:
                st.doc.close()

    def test_route_post_invalid_numeric_params_raise_400(self):
        class FakeHandler(SRV.Handler):
            def __init__(self, st):
                self.server = types.SimpleNamespace(state=st)
                self.sent = []

            def _json(self, obj, status=200):
                self.sent.append((status, obj))

        with tempfile.TemporaryDirectory(prefix="fcr_arg_") as td:
            st = SRV.AppState(td)
            h = FakeHandler(st)
            cases = [
                ("/api/auto-levels", {"low_pct": "abc"}, "low_pct"),
                ("/api/auto-levels", {"high_pct": "nan"}, "high_pct"),
                ("/api/density/sample", {"kind": "gray", "x": "nan", "y": 0.5}, "x"),
                ("/api/density/sample", {"kind": "gray", "x": 0.5, "y": "oops"}, "y"),
                ("/api/export", {"format": "jpg", "bits": "abc"}, "bits"),
                ("/api/export", {"format": "jpg", "bits": 8, "quality": "high"}, "quality"),
                ("/api/library/export", {"format": "jpg", "bits": "x"}, "bits"),
                ("/api/library/move", {"id": "x", "direction": "up"}, "direction"),
            ]
            for path, body, name in cases:
                with self.subTest(path=path, name=name):
                    with self.assertRaises(SRV.ApiError) as cm:
                        h._route_post(path, body)
                    self.assertEqual(cm.exception.status, 400)
                    self.assertIn(name, cm.exception.message)

    def test_frontend_debounce_and_tiff_guards_source_contract(self):
        js = (ROOT / "fcr" / "web" / "app.js").read_text(encoding="utf-8")
        for token in (
            "function flushDevelopNow()",
            "function settlePendingCrop()",
            "developSeq += 1;",
            "if (!(await settlePendingCrop()))",
            "await flushDevelopNow();",
            "if (state.cropPending) flushCropApply();",
            "const canvasTiff = state.file.kind === 'tiff' || state.file.raw_encoding === 'tiff16';",
            "const isTiff = state.file.kind === 'tiff' || state.file.raw_encoding === 'tiff16';",
            "Math.min(16383, Math.max(v14, s[ch] + 64))",
            "Math.min(16383, Math.max(v14, Math.max(...s.slice(1)) + 64))",
            "state.grayDrag = null;",
            "grayLiveQueued = null;",
            "densityActionEpoch += 1;",
            "let densityActionChain = Promise.resolve();",
            "const p = densityActionChain.then(task, task);",
            "if (!samePhoto()) return false;",
        ):
            self.assertIn(token, js)
        # runSave3f 的 finally 必须先还原按钮再同步 TIFF 禁用状态，避免把 TIFF 的另存按钮错误启用。
        save_fn = js[js.index("async function runSave3f()"):js.index("// 输出面板", js.index("async function runSave3f()"))]
        self.assertIn("syncRequiresFileState();", save_fn)
        self.assertLess(save_fn.index("btns.forEach((b) => { if (b) b.disabled = !state.file; });"),
                        save_fn.rindex("syncRequiresFileState();"))
        # 裁剪 reset 重试与新的裁剪输入不能互相覆盖。
        self.assertIn("cancelPendingCropReset();", js)
        self.assertIn("state.cropResetRetryTimer", js)


if __name__ == "__main__":
    unittest.main()

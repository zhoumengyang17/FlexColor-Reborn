# -*- coding: utf-8 -*-
"""AI 强力除尘（PURE Neg + film-dust + FibreNet）自动化测试。

不依赖本机已下载的可选运行时组件：覆盖参数规范化、增量渲染（全分辨率 / 预览 /
镜像 / 灰度 / 浮点）、增量文件校验、压缩包安全解压，以及 AppState 的开关、
清除、撤销 / 重做与镜像坐标翻转；真实组件推理由 testroot E2E 另行验证。
"""
from __future__ import annotations

import io
import json
import os
import shutil
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image

from fcr import ai_dust, edits, effects
from fcr import server as SRV

REPO = Path(__file__).resolve().parent.parent
DEMO = REPO / "examples" / "demo_848.fff"


def _make_zip(path: Path, entries: list[tuple[str, bytes, int]]):
    with zipfile.ZipFile(path, "w") as zf:
        for name, data, mode in entries:
            info = zipfile.ZipInfo(name)
            info.external_attr = mode << 16
            zf.writestr(info, data)


class AiDustSchemaTests(unittest.TestCase):
    def test_defaults_and_normalization(self):
        fx = effects.default_effects()
        ai = fx["dust"]["ai"]
        self.assertFalse(ai["enabled"])
        self.assertEqual(ai["id"], "")
        self.assertEqual(ai["mode"], "auto")
        self.assertEqual(ai["categories"], list(effects.AI_DUST_CATEGORIES))
        self.assertEqual(ai["engine"], "PURE Neg + film-dust + FibreNet")
        self.assertTrue(effects.is_neutral(fx))

        mid = "a1b2c3d4e5f60718293a4b5c"
        norm = effects.normalize_effects({"dust": {"ai": {
            "id": mid.upper(), "enabled": True, "width": -5, "height": "120",
            "count": 7, "pixels": 900, "sensitivity": 9, "mode": "BRIGHT",
            "categories": ["scratches", "bogus", "dust"], "runtime": "CoreML",
            "provider": "x" * 40, "by_kind": {"scratch": 2, "bad": -1},
            "stats": {"healed": 7, "healed_pixels": 900, "learned_fibre_map": True,
                      "total_seconds": 2.345, "polarity": ["bright", "nope"]},
        }}})["dust"]["ai"]
        self.assertEqual(norm["id"], mid)
        self.assertTrue(norm["enabled"])
        self.assertEqual(norm["width"], 0)
        self.assertEqual(norm["height"], 120)
        self.assertEqual(norm["sensitivity"], 2.0)
        self.assertEqual(norm["mode"], "bright")
        self.assertEqual(norm["categories"], ["dust", "scratches"])
        self.assertEqual(norm["runtime"], "coreml")
        self.assertEqual(len(norm["provider"]), 24)
        self.assertEqual(norm["by_kind"], {"scratch": 2, "bad": 0})
        self.assertEqual(norm["stats"]["healed"], 7)
        self.assertTrue(norm["stats"]["learned_fibre_map"])
        self.assertEqual(norm["stats"]["total_seconds"], 2.35)
        self.assertEqual(norm["stats"]["polarity"], ["bright"])

        # 非法 id 必须清空并强制关闭，越界参数回退
        bad = effects.normalize_effects({"dust": {"ai": {
            "id": "../../evil", "enabled": True, "sensitivity": -1, "mode": "weird",
            "categories": ["none"], "runtime": "directml", "stats": {"total_seconds": -3},
        }}})["dust"]["ai"]
        self.assertEqual(bad["id"], "")
        self.assertFalse(bad["enabled"])
        self.assertEqual(bad["sensitivity"], 0.5)
        self.assertEqual(bad["mode"], "auto")
        self.assertEqual(bad["categories"], list(effects.AI_DUST_CATEGORIES))
        self.assertEqual(bad["runtime"], "")
        self.assertEqual(bad["stats"]["total_seconds"], 0.0)

    def test_merge_preserves_ai_and_summary(self):
        mid = "00112233445566778899aabb"
        base = effects.normalize_effects({"dust": {"ai": {
            "id": mid, "enabled": True, "width": 100, "height": 80,
            "count": 3, "pixels": 1234, "runtime": "onnx", "provider": "directml",
            "by_kind": {"scratch": 3}, "stats": {"healed": 3},
        }}})
        # 修改其他参数和局部除尘点，不得丢失 AI 元数据
        merged = effects.merge_effects(base, {
            "grain": {"amount": 20},
            "dust": {"spots": [{"x": 0.1, "y": 0.2, "r": 0.01, "mode": "heal"}]},
        })
        ai = merged["dust"]["ai"]
        self.assertEqual(ai["id"], mid)
        self.assertTrue(ai["enabled"])
        self.assertEqual(ai["width"], 100)
        self.assertEqual(ai["by_kind"], {"scratch": 3})
        self.assertEqual(ai["provider"], "directml")

        off = effects.merge_effects(merged, {"dust": {"ai": {"enabled": False}}})
        self.assertFalse(off["dust"]["ai"]["enabled"])
        self.assertEqual(off["dust"]["ai"]["id"], mid)
        self.assertEqual(off["dust"]["ai"]["count"], 3)
        sm = effects.summary(off)
        self.assertFalse(sm["dust_ai_enabled"])
        self.assertEqual(sm["dust_ai_count"], 0)
        self.assertEqual(sm["dust_ai_pixels"], 0)
        self.assertEqual(sm["dust_ai_id"], "")

        on = effects.merge_effects(off, {"dust": {"ai": {"enabled": True}}})
        sm2 = effects.summary(on)
        self.assertTrue(sm2["dust_ai_enabled"])
        self.assertEqual(sm2["dust_ai_count"], 3)
        self.assertEqual(sm2["dust_ai_pixels"], 1234)
        self.assertEqual(sm2["dust_ai_id"], mid)
        self.assertFalse(effects.is_neutral(on))
        self.assertTrue(effects.is_neutral(effects.merge_effects(on, {
            "grain": {"amount": 0}, "dust": {"spots": [], "ai": {"enabled": False}},
        })))

    def test_ai_only_does_not_block_other_effects(self):
        mid = "ffeeddccbbaa998877665544"
        sl = edits.set_flexedit({}, {
            "effects": {
                "mono": {"enabled": True, "filter": "none", "contrast": 0},
                "dust": {"ai": {"id": mid, "enabled": True, "width": 2, "height": 2}},
            },
        })
        arr = np.full((2, 2, 3), 120, dtype=np.uint8)
        # 增量文件缺失时静默跳过 AI，但其余黑白效果照常生效
        out = edits.apply_all(arr.copy(), sl, mask_loader=lambda ai, _sl: None)
        self.assertEqual(out.shape, arr.shape)
        self.assertTrue(np.all(out[..., 0] == out[..., 1]))
        self.assertTrue(np.all(out[..., 1] == out[..., 2]))
        # loader 抛异常同样不阻断渲染
        def boom(_ai, _sl):
            raise RuntimeError("mask unreadable")
        out2 = edits.apply_all(arr.copy(), sl, mask_loader=boom)
        self.assertEqual(out2.shape, arr.shape)
        # loader 返回增量时确实应用到输入
        delta = {"idx": np.array([0], np.int32),
                 "delta": np.array([[0.5, 0.5, 0.5]], np.float16), "preview": None, "flip": False}
        out3 = edits.apply_all(arr.copy(), sl, mask_loader=lambda ai, _sl: delta)
        self.assertGreater(int(out3[0, 0, 0]), int(out[0, 0, 0]))


class AiDustDeltaTests(unittest.TestCase):
    def test_apply_delta_full_resolution_variants(self):
        w, h = 20, 10
        ai = {"width": w, "height": h}
        idx = np.array([5, 24], np.int32)
        d = np.array([[0.5, 0.25, -0.1], [-0.2, 0.4, 0.1]], np.float16)
        d32 = d.astype(np.float32)
        data = {"idx": idx, "delta": d, "preview": None}

        a = np.zeros((h, w, 3), np.uint16)
        out = ai_dust.apply_delta(a, data, ai)
        self.assertEqual(out.dtype, np.uint16)
        self.assertEqual(int(out[0, 5, 0]), int(round(float(d32[0, 0]) * 65535)))
        self.assertEqual(int(out[0, 5, 1]), int(round(float(d32[0, 1]) * 65535)))
        self.assertEqual(int(out[0, 5, 2]), 0)
        self.assertEqual(int(out[1, 4, 0]), 0)
        self.assertEqual(int(out[1, 4, 1]), int(round(float(d32[1, 1]) * 65535)))

        # 水平镜像：x=5 -> 14，x=4 -> 15
        flipped = ai_dust.apply_delta(np.zeros((h, w, 3), np.uint16), data, ai, flip=True)
        self.assertEqual(int(flipped[0, 14, 0]), int(round(0.5 * 65535)))
        self.assertEqual(int(flipped[0, 5, 0]), 0)
        self.assertEqual(int(flipped[1, 15, 1]), int(round(float(d32[1, 1]) * 65535)))

        # 灰度 2D：按 Rec.601 亮度权重
        g = ai_dust.apply_delta(np.zeros((h, w), np.uint16), data, ai)
        lum = float(d32[0, 0] * 0.299 + d32[0, 1] * 0.587 + d32[0, 2] * 0.114)
        self.assertEqual(int(g[0, 5]), int(round(lum * 65535)))
        lum2 = float(d32[1, 0] * 0.299 + d32[1, 1] * 0.587 + d32[1, 2] * 0.114)
        self.assertEqual(int(g[1, 4]), int(round(lum2 * 65535)))

        # 浮点 0..1：裁剪到 1.0
        f = ai_dust.apply_delta(np.full((h, w, 3), 0.9, np.float32), data, ai)
        self.assertEqual(float(f[0, 5, 0]), 1.0)
        self.assertEqual(float(f[0, 5, 1]), 1.0)

        # RGBA：只改 RGB，alpha 原样保留
        rgba = np.zeros((h, w, 4), np.uint8)
        rgba[..., 3] = 200
        ro = ai_dust.apply_delta(rgba, data, ai)
        self.assertEqual(int(ro[0, 5, 0]), int(round(0.5 * 255)))
        self.assertEqual(int(ro[0, 5, 3]), 200)
        self.assertEqual(int(ro[0, 8, 3]), 200)

    def test_apply_delta_preview_and_flip(self):
        pv = np.zeros((4, 6, 3), np.float32)
        pv[1, 2] = (0.4, 0.0, 0.0)
        pv[3, 5] = (0.0, 0.2, 0.0)
        data = {"idx": None, "delta": None, "preview": pv.astype(np.float16)}
        ai = {"width": 12, "height": 8}
        arr = np.zeros((8, 12, 3), np.uint8)
        out = ai_dust.apply_delta(arr, data, ai)
        self.assertEqual(out.dtype, np.uint8)
        self.assertGreater(int(out[3, 5, 0]), 50)
        self.assertEqual(int(out[3, 5, 2]), 0)
        self.assertGreater(int(out[6, 10, 1]), 20)
        # 不等尺寸（缩略图）：预览增量双线性缩放后同样生效
        thumb = np.zeros((20, 30, 3), np.uint8)
        small = ai_dust.apply_delta(thumb, data, ai)
        self.assertEqual(small.shape, thumb.shape)
        self.assertGreater(int(small.max()), 0)
        # 镜像：预览水平翻转
        left = np.zeros((4, 6, 3), np.float32)
        left[1, 0] = (1.0, 0.0, 0.0)
        dleft = {"idx": None, "delta": None, "preview": left.astype(np.float16)}
        raw = ai_dust.apply_delta(np.zeros((8, 12, 3), np.float32), dleft, ai)
        flip = ai_dust.apply_delta(np.zeros((8, 12, 3), np.float32), dleft, ai, flip=True)
        self.assertGreater(float(raw[3, 1, 0]), 0.5)
        self.assertEqual(float(raw[3, 10, 0]), 0.0)
        self.assertEqual(float(flip[3, 1, 0]), 0.0)
        self.assertGreater(float(flip[3, 10, 0]), 0.5)

    def test_save_load_delta_and_id_validation(self):
        with tempfile.TemporaryDirectory(prefix="fcr_ai_delta_") as td:
            idx = np.array([1, 7, 13], np.int32)
            delta = np.array([[0.1, 0.2, 0.3], [-0.1, 0.0, 0.1], [0.5, -0.5, 0.0]], np.float32)
            preview = np.zeros((3, 4, 3), np.float32)
            preview[1, 2] = (0.2, -0.1, 0.3)
            mid = ai_dust.save_delta(td, idx, delta, preview)
            self.assertRegex(mid, r"^[0-9a-f]{24}$")
            self.assertTrue((Path(td) / "dust_masks" / f"{mid}.npz").is_file())
            loaded = ai_dust.load_delta(td, mid)
            self.assertIsNotNone(loaded)
            np.testing.assert_array_equal(loaded["idx"], idx)
            np.testing.assert_allclose(loaded["delta"].astype(np.float32), delta, atol=1e-3)
            np.testing.assert_allclose(loaded["preview"].astype(np.float32), preview, atol=1e-3)
            self.assertEqual(loaded["delta"].dtype, np.float16)
            # 非法 / 路径穿越 id 必须拒绝
            for bad in ("", "../" + mid, mid + "/..", "zzzz", mid.upper()):
                self.assertIsNone(ai_dust.load_delta(td, bad))
            self.assertIsNone(ai_dust.load_delta(td, "0" * 24))
            # 损坏文件返回 None，不抛异常
            (Path(td) / "dust_masks" / ("f" * 24 + ".npz")).write_bytes(b"not a zip")
            self.assertIsNone(ai_dust.load_delta(td, "f" * 24))
            ai_dust.remove_delta(td, mid)
            self.assertIsNone(ai_dust.load_delta(td, mid))
            # 再调用一次不存在的删除也不应抛异常
            ai_dust.remove_delta(td, mid)

    def test_safe_extract_zip_rejects_unsafe_archives(self):
        with tempfile.TemporaryDirectory(prefix="fcr_ai_zip_") as td:
            root = Path(td)
            ok = root / "ok.zip"
            _make_zip(ok, [("runtime/a.bin", b"abc", 0o100644)])
            dest = root / "out_ok"
            ai_dust._safe_extract_zip(ok, dest, prefixes=("runtime/",))
            self.assertEqual((dest / "runtime" / "a.bin").read_bytes(), b"abc")

            traversal = root / "trav.zip"
            _make_zip(traversal, [("../evil.txt", b"x", 0o100644)])
            with self.assertRaises(ai_dust.AiDustError):
                ai_dust._safe_extract_zip(traversal, root / "out_trav")
            self.assertFalse((root / "evil.txt").exists())

            absolute = root / "abs.zip"
            _make_zip(absolute, [("/etc/evil", b"x", 0o100644)])
            with self.assertRaises(ai_dust.AiDustError):
                ai_dust._safe_extract_zip(absolute, root / "out_abs")

            symlink = root / "sym.zip"
            _make_zip(symlink, [("runtime/link", b"/etc/passwd", 0o120777)])
            with self.assertRaises(ai_dust.AiDustError):
                ai_dust._safe_extract_zip(symlink, root / "out_sym", prefixes=("runtime/",))

            unexpected = root / "extra.zip"
            _make_zip(unexpected, [("runtime/ok.bin", b"1", 0o100644),
                                   ("other/extra.bin", b"2", 0o100644)])
            with self.assertRaises(ai_dust.AiDustError):
                ai_dust._safe_extract_zip(unexpected, root / "out_extra", prefixes=("runtime/",))

            exact_bad = root / "exact.zip"
            _make_zip(exact_bad, [("runtime/ok.bin", b"1", 0o100644)])
            with self.assertRaises(ai_dust.AiDustError):
                ai_dust._safe_extract_zip(exact_bad, root / "out_exact", exact={"expected.bin"})

            big = root / "big.zip"
            _make_zip(big, [("runtime/a.bin", b"0" * 2048, 0o100644)])
            with self.assertRaises(ai_dust.AiDustError):
                ai_dust._safe_extract_zip(big, root / "out_big", prefixes=("runtime/",), max_total=1024)
            self.assertFalse((root / "out_big" / "runtime" / "a.bin").exists())


@unittest.skipUnless(DEMO.is_file(), "缺少演示 3F 素材")
class AiDustAppStateTests(unittest.TestCase):
    def test_status_without_component_and_installed_detection(self):
        with tempfile.TemporaryDirectory(prefix="fcr_ai_status_") as td:
            info = ai_dust.status(td)
            self.assertIn("platform", info)
            self.assertIn("supported", info)
            self.assertEqual(info["engine"], "PURE Neg + film-dust")
            self.assertEqual(info["model"], "FibreNet")
            self.assertFalse(info["installed"])
            self.assertEqual(info["provider"], "")
            # 构造必填运行文件后应判定为已安装（仅验证路径契约，不运行模型）
            pk = ai_dust.platform_key()
            spec = ai_dust.PLATFORMS.get(pk)
            if spec is not None:
                comp = ai_dust.component_dir(td)
                for p in ai_dust._runtime_paths(comp, spec):
                    if p.name == "FibreNet.mlmodelc":
                        p.mkdir(parents=True, exist_ok=True)
                    else:
                        p.parent.mkdir(parents=True, exist_ok=True)
                        p.write_bytes(b"stub")
                (comp / "provider.txt").write_text("directml\n", encoding="utf-8")
                self.assertTrue(ai_dust.is_installed(td))
                info2 = ai_dust.status(td)
                self.assertTrue(info2["installed"])
                self.assertEqual(info2["provider"], "directml")

    def test_toggle_clear_undo_redo_and_mirror(self):
        with tempfile.TemporaryDirectory(prefix="fcr_ai_state_") as td:
            st = SRV.AppState(td)
            try:
                st.open_path(str(DEMO))
                f = st.state()["file"]
                w, h = int(f["width"]), int(f["height"])
                self.assertGreater(w, 100)

                def preview_arr():
                    with Image.open(io.BytesIO(st.preview_jpeg)) as im:
                        return np.asarray(im.convert("RGB"), dtype=np.int16).copy()

                base = preview_arr()
                pw, ph = 140, 105
                pv = np.zeros((ph, pw, 3), np.float32)
                pv[40:60, 50:70, :] = 0.35
                idx = np.array([(h // 2) * w + (w // 2)], np.int32)
                delta = np.array([[0.5, 0.3, -0.2]], np.float32)
                mid = ai_dust.save_delta(td, idx, delta, pv)
                ai = {
                    "id": mid, "enabled": True, "width": w, "height": h,
                    "preview_width": pw, "preview_height": ph, "mirror": False,
                    "count": 1, "pixels": 400, "sensitivity": 1.0, "mode": "auto",
                    "categories": ["dust", "fibers", "scratches", "patches"],
                    "runtime": "onnx", "provider": "directml", "by_kind": {"scratch": 1},
                    "stats": {"healed": 1, "healed_pixels": 400, "learned_fibre_map": True},
                }
                st.fx_update({"dust": {"ai": ai}}, "AI 除尘测试")
                st1 = st.state()
                fx = st1["flex_edit"]["effects"]
                self.assertTrue(fx["dust_ai_enabled"])
                self.assertEqual(fx["dust_ai_id"], mid)
                self.assertEqual(fx["dust_ai_count"], 1)
                self.assertEqual(fx["dust_ai_pixels"], 400)
                self.assertEqual(st._load_ai_delta(ai, st.settings_list)["flip"], False)
                on = preview_arr()
                self.assertTrue(np.any(on != base), "启用 AI 增量后预览应发生变化")

                # 暂停 AI：保留增量 id 与统计，但画面回到基线
                st.fx_update({"dust": {"ai": {"enabled": False}}}, "暂停 AI 除尘")
                fx_off = st.state()["flex_edit"]["effects"]
                self.assertFalse(fx_off["dust_ai_enabled"])
                self.assertEqual(fx_off["effects"]["dust"]["ai"]["id"], mid)
                self.assertEqual(fx_off["effects"]["dust"]["ai"]["count"], 1)
                self.assertTrue(np.array_equal(preview_arr(), base))

                # 恢复 AI：预览重新变化
                st.fx_update({"dust": {"ai": {"enabled": True}}}, "开启 AI 除尘")
                self.assertTrue(np.any(preview_arr() != base))

                # 清除：id 归零，预览回到基线
                st.dust_ai_clear()
                cleared = st.state()["flex_edit"]["effects"]
                self.assertEqual(cleared["effects"]["dust"]["ai"]["id"], "")
                self.assertFalse(cleared["dust_ai_enabled"])
                self.assertEqual(cleared["dust_ai_count"], 0)
                self.assertTrue(np.array_equal(preview_arr(), base))

                # 撤销恢复 AI 结果；重做再次清除
                st.history_undo()
                undone = st.state()["flex_edit"]["effects"]
                self.assertTrue(undone["dust_ai_enabled"])
                self.assertEqual(undone["effects"]["dust"]["ai"]["id"], mid)
                self.assertTrue(np.any(preview_arr() != base))
                st.history_redo()
                redone = st.state()["flex_edit"]["effects"]
                self.assertEqual(redone["effects"]["dust"]["ai"]["id"], "")
                self.assertTrue(np.array_equal(preview_arr(), base))

                # 再次撤销，检查镜像后增量需要水平翻转
                st.history_undo()
                cur = SRV.S.current_setting(st.settings_list)
                cur.setdefault("ImageDescription", {})["Mirror"] = True
                loaded = st._load_ai_delta(ai, st.settings_list)
                self.assertIsNotNone(loaded)
                self.assertTrue(loaded["flip"])
                # 镜像状态下渲染仍应成功
                st._render_preview()
                with Image.open(io.BytesIO(st.preview_jpeg)) as im:
                    self.assertEqual(im.size, tuple(st.preview_size))
            finally:
                if getattr(st, "doc", None) is not None:
                    st.doc.close()


def _fake_release(prefix: str = "aaaaaaaaaaaa", seq: int = 2,
                  name_prefix: str = "pureneg") -> dict:
    pk = ai_dust.platform_key()
    spec = ai_dust.PLATFORMS[pk]
    runtime_key = spec["runtime_key"]
    runtime_file = f"pureneg-runtime-{runtime_key}.zip"
    node_suffix = runtime_key.replace("osx-", "darwin-")
    node_ext = "zip" if spec["node_kind"] == "zip" else "tar.gz"
    node_file = f"node-v24.14.1-{node_suffix}.{node_ext}"
    rt_sha = "e" * 64
    assets = {
        "components.json": {"size": 939, "sha256": "1" * 64},
        ai_dust.ENGINE_FILE: {"size": 2499591, "sha256": "2" * 64},
        node_file: {"size": 36358527, "sha256": "3" * 64},
        runtime_file: {"size": 50682508, "sha256": rt_sha},
    }
    manifest = {
        "revision": prefix + "b" * (40 - len(prefix)),
        "platforms": {
            runtime_key: {
                "file": runtime_file, "size": 50682508,
                "sha256": rt_sha, "modelFormat": spec["model_format"],
            },
        },
    }
    return {
        "tag": f"{name_prefix}-{prefix}-v{seq}", "seq": seq,
        "revision_prefix": prefix, "published_at": "2026-12-20T00:00:00Z",
        "assets": assets, "source": "github", "manifest": manifest,
    }


def _write_fake_installed(root: Path, release: dict) -> Path:
    pk = ai_dust.platform_key()
    spec = ai_dust.PLATFORMS[pk]
    dirname = ai_dust._component_dir_name(release["tag"], pk)
    comp = root / "components" / dirname
    comp.mkdir(parents=True, exist_ok=True)
    for p in ai_dust._runtime_paths(comp, spec):
        if p.name.endswith(".mlmodelc"):
            p.mkdir(parents=True, exist_ok=True)
            (p / "model.mil").write_text("stub", encoding="utf-8")
        else:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"stub")
    (comp / "provider.txt").write_text("cpu\n", encoding="utf-8")
    (comp / "runtime-ready").write_text(release["tag"] + "\n", encoding="utf-8")
    (comp / "installed").write_text(release["manifest"]["revision"] + "\n", encoding="utf-8")
    (comp / "component-meta.json").write_text(json.dumps({
        "release": release["tag"], "revision": release["manifest"]["revision"],
        "node": "v24.14.1", "platform": pk,
    }), encoding="utf-8")
    ai_dust._write_active_pointer(root, dirname, {
        "release": release["tag"], "revision": release["manifest"]["revision"],
    })
    return comp


class AiDustUpdateTests(unittest.TestCase):
    def test_release_order_parse_and_digest(self):
        self.assertGreater(ai_dust._release_order("pureneg-aaaaaaaaaaaa-v2"),
                           ai_dust._release_order("pureneg-bbbbbbbbbbbb-v1"))
        self.assertGreater(ai_dust._release_order("pureneg-aaaaaaaaaaaa-v10"),
                           ai_dust._release_order("pureneg-aaaaaaaaaaaa-v2"))
        self.assertTrue(ai_dust._is_newer_release("pureneg-aaaaaaaaaaaa-v2",
                                                  "pureneg-bbbbbbbbbbbb-v1"))
        self.assertFalse(ai_dust._is_newer_release("pureneg-aaaaaaaaaaaa-v1",
                                                   "pureneg-aaaaaaaaaaaa-v1"))
        self.assertEqual(ai_dust._parse_digest("sha256:" + "A" * 64), "a" * 64)
        self.assertEqual(ai_dust._parse_digest("bad"), "")

        draft = {"tag_name": "pureneg-aaaaaaaaaaaa-v2", "draft": True, "assets": []}
        pre = {"tag_name": "pureneg-aaaaaaaaaaaa-v3", "prerelease": True, "assets": []}
        junk = {"tag_name": "deep-wb-v1", "assets": []}
        good = {
            "tag_name": "pureneg-aaaaaaaaaaaa-v2", "published_at": "2026-12-20T00:00:00Z",
            "assets": [{"name": "components.json", "size": 939, "digest": "sha256:" + "a" * 64}],
        }
        self.assertIsNone(ai_dust._parse_release_obj(draft))
        self.assertIsNone(ai_dust._parse_release_obj(pre))
        self.assertIsNone(ai_dust._parse_release_obj(junk))
        parsed = ai_dust._parse_release_obj(good)
        self.assertEqual(parsed["tag"], "pureneg-aaaaaaaaaaaa-v2")
        self.assertEqual(parsed["seq"], 2)
        self.assertEqual(parsed["revision_prefix"], "aaaaaaaaaaaa")
        self.assertEqual(parsed["assets"]["components.json"]["sha256"], "a" * 64)

    def test_validate_release_requires_digests_and_matches_manifest(self):
        pk = ai_dust.platform_key()
        spec = ai_dust.PLATFORMS[pk]
        rel = _fake_release()
        run = ai_dust._validate_release(rel, rel["manifest"], spec)
        self.assertEqual(run["tag"], rel["tag"])
        self.assertEqual(run["revision"], rel["manifest"]["revision"])
        self.assertEqual(run["runtime_sha"], "e" * 64)
        self.assertEqual(run["node_version"], "v24.14.1")
        self.assertTrue(run["bases"])

        # 缺少 Node 摘要必须拒绝，不能安装未校验包
        broken = _fake_release()
        node_asset = [k for k in broken["assets"] if k.startswith("node-v")][0]
        broken["assets"][node_asset]["sha256"] = ""
        with self.assertRaises(ai_dust.AiDustError):
            ai_dust._validate_release(broken, broken["manifest"], spec)

        # 清单 revision 与发行版标签不一致必须拒绝
        bad_man = dict(rel["manifest"])
        bad_man["revision"] = "f" * 40
        with self.assertRaises(ai_dust.AiDustError):
            ai_dust._validate_release(rel, bad_man, spec)

        # 清单运行时摘要与发行版附件不一致必须拒绝
        bad_rel = _fake_release()
        rt_file = [k for k in bad_rel["assets"] if k.startswith("pureneg-runtime-")][0]
        bad_rel["assets"][rt_file]["sha256"] = "9" * 64
        with self.assertRaises(ai_dust.AiDustError):
            ai_dust._validate_release(bad_rel, bad_rel["manifest"], spec)

    def test_check_update_cache_and_error_preserves_latest(self):
        with tempfile.TemporaryDirectory(prefix="fcr_ai_update_cache_") as td:
            root = Path(td)
            ai_dust._write_update_cache(root, {
                "checked_ts": time.time(), "checked_at": "2026-12-20 10:00:00",
                "latest_tag": "pureneg-aaaaaaaaaaaa-v2", "latest_seq": 2,
                "source": "github", "error": "",
            })
            with mock.patch.object(ai_dust, "_discover_latest_release",
                                   side_effect=AssertionError("fresh cache 不应联网")):
                cached = ai_dust.check_update(root, force=False)
            self.assertTrue(cached["checked"])
            self.assertEqual(cached["latest_tag"], "pureneg-aaaaaaaaaaaa-v2")
            self.assertEqual(cached["error"], "")

            with mock.patch.object(ai_dust, "_discover_latest_release",
                                   side_effect=ai_dust.AiDustError("offline")):
                failed = ai_dust.check_update(root, force=True)
            self.assertIn("offline", failed["error"])
            # 失败不清空已知最新版本，下次可继续提示可用更新
            self.assertEqual(failed["latest_tag"], "pureneg-aaaaaaaaaaaa-v2")
            cache = ai_dust._read_update_cache(root)
            self.assertEqual(cache["latest_tag"], "pureneg-aaaaaaaaaaaa-v2")
            self.assertIn("offline", cache["error"])

    def test_active_pointer_and_noop_update(self):
        with tempfile.TemporaryDirectory(prefix="fcr_ai_pointer_") as td:
            root = Path(td)
            rel_v2 = _fake_release(seq=2)
            comp_v2 = _write_fake_installed(root, rel_v2)
            # 构造一个旧命名目录，active 指针必须优先
            pk = ai_dust.platform_key()
            legacy = root / "components" / f"pureneg-{ai_dust.REVISION[:12]}-{ai_dust.NODE_VERSION}-{pk}"
            legacy.mkdir(parents=True, exist_ok=True)
            (legacy / "runtime-ready").write_text(ai_dust.RELEASE + "\n", encoding="utf-8")
            self.assertEqual(ai_dust.component_dir(root), comp_v2)
            self.assertEqual(ai_dust.installed_release(root), rel_v2["tag"])
            self.assertTrue(ai_dust.is_installed(root))

            # 目标版本不比已装版本新：不下载、不改目录，返回 unchanged
            rel_v1 = _fake_release(prefix="bbbbbbbbbbbb", seq=1)
            with mock.patch.object(ai_dust, "_fetch",
                                   side_effect=AssertionError("不应下载非更新版本")):
                res = ai_dust.install(root, release=rel_v2)
                self.assertTrue(res["unchanged"])
                self.assertFalse(res["updated"])
                res_old = ai_dust.install(root, release=rel_v1)
                self.assertTrue(res_old["unchanged"])
            self.assertEqual(ai_dust.component_dir(root), comp_v2)

            # active 指针损坏时回退到完整目录扫描（仍能找到 comp_v2）
            shutil.rmtree(legacy)
            ai_dust._active_pointer(root).write_text("{broken", encoding="utf-8")
            self.assertEqual(ai_dust.component_dir(root), comp_v2)

    def test_failed_update_keeps_previous_component_and_pointer(self):
        with tempfile.TemporaryDirectory(prefix="fcr_ai_update_fail_") as td:
            root = Path(td)
            rel_v1 = _fake_release(seq=1)
            comp_v1 = _write_fake_installed(root, rel_v1)
            pointer_before = ai_dust._active_pointer(root).read_text(encoding="utf-8")
            rel_v2 = _fake_release(seq=2)

            with mock.patch.object(ai_dust, "_fetch",
                                   side_effect=ai_dust.AiDustError("simulated network failure")):
                with self.assertRaises(ai_dust.AiDustError):
                    ai_dust.install(root, release=rel_v2)
            self.assertEqual(ai_dust.component_dir(root), comp_v1)
            self.assertEqual(ai_dust.installed_release(root), rel_v1["tag"])
            self.assertTrue(ai_dust.is_installed(root))
            self.assertEqual(ai_dust._active_pointer(root).read_text(encoding="utf-8"),
                             pointer_before)
            # 暂存目录必须清理干净
            self.assertEqual(list((root / "components").glob(".install-*")), [])

            # 自检失败也必须保留旧版本（模拟清单校验通过但探测抛错）
            def fake_fetch(name, dest, **kwargs):
                if name == "components.json":
                    dest.write_text(json.dumps(rel_v2["manifest"]), encoding="utf-8")
                    return
                dest.write_bytes(b"not a real archive")
            with mock.patch.object(ai_dust, "_fetch", side_effect=fake_fetch):
                with self.assertRaises(ai_dust.AiDustError):
                    ai_dust.install(root, release=rel_v2)
            self.assertEqual(ai_dust.component_dir(root), comp_v1)
            self.assertEqual(ai_dust.installed_release(root), rel_v1["tag"])
            self.assertEqual(ai_dust._active_pointer(root).read_text(encoding="utf-8"),
                             pointer_before)


class AiDustServerUpdateTests(unittest.TestCase):
    def test_check_update_and_update_api_states(self):
        if not ai_dust.platform_info()["supported"]:
            self.skipTest("当前平台暂无组件运行时")
        with tempfile.TemporaryDirectory(prefix="fcr_ai_srv_update_") as td:
            with mock.patch.dict(os.environ, {"FCR_PURENEG_AUTO_UPDATE": "0"}):
                st = SRV.AppState(td)
                try:
                    with mock.patch.object(ai_dust, "check_update", return_value={
                        "checked": True, "checked_at": "2026-12-23 10:00:00",
                        "source": "github", "error": "", "current": "",
                        "latest_tag": "pureneg-aaaaaaaaaaaa-v2", "latest_seq": 2,
                        "update_available": True,
                    }):
                        s1 = st.dust_ai_check_update()
                    self.assertIn("发现新版本", s1["toast"])
                    with mock.patch.object(ai_dust, "check_update", return_value={
                        "checked": False, "checked_at": "", "source": "github",
                        "error": "offline", "current": "", "latest_tag": "",
                        "latest_seq": 0, "update_available": False,
                    }):
                        s2 = st.dust_ai_check_update()
                    self.assertIn("检查更新失败", s2["toast"])

                    # 未安装时更新接口必须明确拒绝
                    with self.assertRaises(SRV.ApiError) as ctx:
                        st.dust_ai_update()
                    self.assertEqual(ctx.exception.status, 409)

                    # 安装失败时 job 必须记录错误而不是假装完成
                    with mock.patch.object(ai_dust, "install",
                                           side_effect=ai_dust.AiDustError("simulated failure")):
                        with self.assertRaises(SRV.ApiError) as ctx2:
                            st.dust_ai_install(force=False)
                    self.assertEqual(ctx2.exception.status, 500)
                    job = st._ai_job_snapshot()
                    self.assertFalse(job["running"])
                    self.assertEqual(job["stage"], "error")
                    self.assertIn("simulated failure", job["error"])

                    # 自动更新任务的消息与完成态
                    with mock.patch.object(ai_dust, "install", return_value={
                        "installed": True, "installed_release": "pureneg-aaaaaaaaaaaa-v2",
                        "updated": True, "unchanged": False,
                    }):
                        with st._ai_install_lock:
                            st._ai_run_install_locked(kind="update", force=False, auto=True)
                    job2 = st._ai_job_snapshot()
                    self.assertFalse(job2["running"])
                    self.assertEqual(job2["stage"], "done")
                    self.assertIn("自动更新", job2["message"])
                finally:
                    if getattr(st, "doc", None) is not None:
                        st.doc.close()


class BundledComponentSeedTests(unittest.TestCase):
    def _make_seed(self, seed: Path, release: str = "pureneg-bbbbbbbbbbbb-v2"):
        comp = "pureneg-bbbbbbbbbbbb-v2-win-x64"
        cdir = seed / "components" / comp
        cdir.mkdir(parents=True)
        (cdir / "runtime-ready").write_text("1", encoding="utf-8")
        (cdir / "node.exe").write_bytes(b"node")
        ptr = seed / "components" / "pureneg-active-win-x64.json"
        ptr.write_text(json.dumps({"dir": comp, "release": release, "platform": "win-x64"}),
                       encoding="utf-8")
        return comp

    def test_seed_bundle_released_to_data_root_and_upgrades_old_pointer(self):
        from fcr import desktop
        with tempfile.TemporaryDirectory(prefix="fcr_ai_seed_") as td:
            home = Path(td) / "home"
            seed = Path(td) / "seed"
            comp = self._make_seed(seed)
            # 首次释放：必须把组件本体与 active 指针复制到可写数据目录
            data = desktop.prepare_data_root(seed, home)
            self.assertTrue((data / "components" / comp / "node.exe").is_file())
            ptr = data / "components" / "pureneg-active-win-x64.json"
            self.assertEqual(json.loads(ptr.read_text(encoding="utf-8"))["dir"], comp)

            # 旧版用户指针：内置组件更新时应释放新目录并原子切到新版指针
            old_comp = "pureneg-aaaaaaaaaaaa-v1-win-x64"
            (data / "components" / old_comp).mkdir(parents=True)
            ptr.write_text(json.dumps({
                "dir": old_comp, "release": "pureneg-aaaaaaaaaaaa-v1", "platform": "win-x64",
            }), encoding="utf-8")
            desktop._seed_bundled_components(seed, data)
            self.assertEqual(json.loads(ptr.read_text(encoding="utf-8"))["release"],
                             "pureneg-bbbbbbbbbbbb-v2")

            # 用户已更新到更高版本：再次释放不得覆盖现有指针与目录
            newer_comp = "pureneg-cccccccccccc-v3-win-x64"
            (data / "components" / newer_comp).mkdir(parents=True)
            ptr.write_text(json.dumps({
                "dir": newer_comp, "release": "pureneg-cccccccccccc-v3", "platform": "win-x64",
            }), encoding="utf-8")
            desktop._seed_bundled_components(seed, data)
            self.assertEqual(json.loads(ptr.read_text(encoding="utf-8"))["release"],
                             "pureneg-cccccccccccc-v3")
            self.assertTrue((data / "components" / newer_comp).is_dir())

            # 指针指向的目录缺失（数据损坏 / 手动删除）：回退到内置版本
            ptr.write_text(json.dumps({
                "dir": "pureneg-dddddddddddd-v9-win-x64",
                "release": "pureneg-dddddddddddd-v9", "platform": "win-x64",
            }), encoding="utf-8")
            desktop._seed_bundled_components(seed, data)
            self.assertEqual(json.loads(ptr.read_text(encoding="utf-8"))["release"],
                             "pureneg-bbbbbbbbbbbb-v2")
            # 既不存在的目录不应被误建
            self.assertFalse((data / "components" / "pureneg-dddddddddddd-v9-win-x64").exists())

    def test_seed_bundle_rejects_unsafe_pointer_dir(self):
        from fcr import desktop
        with tempfile.TemporaryDirectory(prefix="fcr_ai_seed_bad_") as td:
            home = Path(td) / "home"
            seed = Path(td) / "seed"
            (seed / "components").mkdir(parents=True)
            outside = Path(td) / "outside"
            outside.mkdir()
            (outside / "marker.txt").write_text("x", encoding="utf-8")
            (seed / "components" / "pureneg-active-win-x64.json").write_text(json.dumps({
                "dir": "../outside", "release": "pureneg-bbbbbbbbbbbb-v2", "platform": "win-x64",
            }), encoding="utf-8")
            data = desktop.prepare_data_root(seed, home)
            self.assertFalse((data / "components" / "pureneg-active-win-x64.json").exists())
            self.assertFalse((data / "components" / "outside").exists())


if __name__ == "__main__":
    unittest.main()
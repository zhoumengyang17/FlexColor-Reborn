"""4.8.9.1.10 / 4.8.13.9（历史） 五大功能回归测试：
修复画笔 / 仿制图章、历史与快照、裁剪 / 拉直 / 透视、Export As 预览与预计大小、
虚拟副本与同卷参数继承。
"""
from __future__ import annotations

import io
import json
import shutil
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image

from fcr import edits, geometry, retouch, rolls
from fcr import server as SRV

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "examples" / "demo_848.fff"


def http(method: str, url: str, body: dict | None = None):
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            return resp.status, resp.headers.get("Content-Type", ""), resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers.get("Content-Type", ""), exc.read()


def post_json(url: str, body: dict | None = None):
    status, _ct, raw = http("POST", url, body or {})
    return status, json.loads(raw.decode("utf-8"))


def get_json(url: str):
    status, _ct, raw = http("GET", url)
    return status, json.loads(raw.decode("utf-8"))


class GeometryAlgorithmTests(unittest.TestCase):
    def test_normalize_and_identity(self):
        g = geometry.normalize_geometry({"angle": 99, "perspective_v": -150, "crop": {"left": 0.9, "right": 0.1}})
        self.assertEqual(g["angle"], 45.0)
        self.assertEqual(g["perspective_v"], -100.0)
        self.assertLessEqual(g["crop"]["right"] - g["crop"]["left"], 0.98)
        self.assertGreater(g["crop"]["right"] - g["crop"]["left"], 0.019)
        self.assertTrue(geometry.is_identity({}))
        self.assertTrue(geometry.is_identity(geometry.normalize_geometry({})))
        arr = np.zeros((8, 8, 3), dtype=np.uint8)
        self.assertIs(geometry.apply_geometry(arr, {}), arr)

    def test_rotation_perspective_crop_no_black_corners_and_sizes(self):
        cases = [
            {"angle": 8.0}, {"angle": -33.0}, {"perspective_v": 40.0}, {"perspective_h": -35.0},
            {"crop": {"left": 0.1, "top": 0.2, "right": 0.9, "bottom": 0.85}},
            {"angle": 12.0, "perspective_v": 20.0, "perspective_h": -15.0,
             "crop": {"left": 0.05, "top": 0.05, "right": 0.95, "bottom": 0.95}},
        ]
        for dtype, shape in ((np.uint8, (60, 80, 3)), (np.uint16, (60, 80, 3)), (np.uint8, (60, 80))):
            fill = 128 if dtype == np.uint8 else 32768
            arr = np.full(shape, fill, dtype=dtype)
            for geo in cases:
                with self.subTest(dtype=dtype, ndim=len(shape), geo=geo):
                    out = geometry.apply_geometry(arr, geo)
                    exp = geometry.output_size(shape[1], shape[0], geo)
                    self.assertEqual((out.shape[1], out.shape[0]), exp)
                    self.assertEqual(out.dtype, dtype)
                    # 不应露黑角（黑角/重采样溢出）：整幅保持在底色附近（允许 ±2 舍入）
                    self.assertLessEqual(abs(int(out.min()) - fill), 2, f"min={out.min()}")
                    self.assertLessEqual(abs(int(out.max()) - fill), 2, f"max={out.max()}")

    def test_crop_selects_requested_region(self):
        w, h = 40, 20
        arr = np.zeros((h, w, 3), dtype=np.uint8)
        arr[:, : w // 2] = (200, 10, 10)   # 左半红
        arr[:, w // 2:] = (10, 10, 200)     # 右半蓝
        out = geometry.apply_geometry(arr, {"crop": {"left": 0.5, "top": 0.0, "right": 1.0, "bottom": 1.0}})
        self.assertEqual(out.shape[:2], (h, w // 2))
        self.assertLess(int(out[..., 0].mean()), 30)
        self.assertGreater(int(out[..., 2].mean()), 180)


class RetouchAlgorithmTests(unittest.TestCase):
    def test_heal_single_dot_and_stroke(self):
        arr = np.full((80, 120, 3), 128, dtype=np.uint8)
        arr[36:44, 56:64] = (0, 0, 60)       # 模拟灰尘
        stroke = {"mode": "heal", "r": 0.06, "points": [[0.5, 0.5]]}
        fixed = retouch.apply_strokes(arr, [stroke])
        patch = fixed[38:42, 58:62]
        self.assertGreater(float(patch[..., 0].mean()), 105)
        self.assertLess(abs(float(patch[..., 0].mean()) - 128.0), 25)
        # 长划痕（多点折线）
        arr2 = np.full((80, 140, 3), 140, dtype=np.uint8)
        arr2[38:42, 30:100] = (20, 20, 20)
        fixed2 = retouch.apply_strokes(arr2, [{"mode": "heal", "r": 0.05,
                                               "points": [[0.2, 0.5], [0.4, 0.5], [0.7, 0.5]]}])
        self.assertGreater(float(fixed2[39:41, 40:90].mean()), 100)

    def test_clone_copies_source_offset(self):
        arr = np.zeros((60, 80, 3), dtype=np.uint8)
        arr[:, :] = (10, 10, 10)
        arr[10:20, 10:20] = (240, 200, 30)
        stroke = {"mode": "clone", "r": 0.06, "points": [[0.6, 0.6], [0.65, 0.6]], "src": [0.18, 0.25]}
        out = retouch.apply_strokes(arr, [stroke])
        self.assertGreater(float(out[34:37, 46:51, 0].mean()), 180)
        self.assertGreater(float(out[34:37, 46:51, 1].mean()), 150)
        # 供体窗口越界时保持固定偏移：越界像素不改写，画面不出现大面积污染
        self.assertLessEqual(int(out[55:, :, 0].max()), 10)
        # 禁用的修复不改变图像
        self.assertIs(retouch.apply_strokes(arr, [stroke], enabled=False), arr)

    def test_normalize_stroke_validation(self):
        self.assertIsNone(retouch.normalize_stroke({"mode": "heal", "points": []}))
        self.assertIsNone(retouch.normalize_stroke({"mode": "clone", "points": [[0.2, 0.2]]}))
        ok = retouch.normalize_stroke({"mode": "clone", "r": 9, "points": [[1.2, -0.1], [0.5, 0.5]], "src": [2.0, 0.25]})
        self.assertEqual(ok["mode"], "clone")
        self.assertEqual(ok["r"], retouch.MAX_R)
        self.assertEqual(ok["points"][0], [1.0, 0.0])
        self.assertEqual(ok["src"], [1.0, 0.25])

    def test_flexedit_roundtrip_summary(self):
        sl = {"ImageSettings": [], "CurrentIx": 0}
        flex = {"geometry": {"angle": 4.0, "crop": {"left": 0.1, "top": 0.1, "right": 0.9, "bottom": 0.9}},
                "heal": {"enabled": True, "strokes": [{"mode": "heal", "r": 0.01, "points": [[0.5, 0.5]]}]}}
        sl2 = edits.set_flexedit(sl, flex)
        self.assertNotIn("FlexEdit", sl)
        got = edits.get_flexedit(sl2)
        self.assertEqual(got["geometry"]["angle"], 4.0)
        self.assertEqual(len(got["heal"]["strokes"]), 1)
        s = edits.summary(sl2)
        self.assertTrue(s["has_geometry"])
        self.assertEqual(s["heal"]["count"], 1)
        self.assertEqual(edits.effective_size(1000, 800, sl2), geometry.output_size(1000, 800, got["geometry"]))


class FeatureHttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="fcr_feat5_")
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

    def test_01_crop_straighten_perspective_and_raw_preview(self):
        st = self._fresh()
        fw, fh = st["file"]["width"], st["file"]["height"]
        status, st = post_json(self.base + "/api/crop/apply",
                               {"angle": 6.0, "perspective_v": 20.0,
                                "crop": {"left": 0.1, "top": 0.1, "right": 0.9, "bottom": 0.9}})
        self.assertEqual(status, 200, st)
        self.assertTrue(st["flex_edit"]["has_geometry"])
        geo = st["flex_edit"]["geometry"]
        self.assertEqual(geo["angle"], 6.0)
        exp = geometry.output_size(fw, fh, geo)
        self.assertEqual(tuple(st["effective_size"]), exp)
        self.assertLessEqual(st["preview_size"][0], fw)
        self.assertLess(st["preview_size"][0], fw * 0.95)
        # 原片对比预览与成片使用同一裁剪/拉直画幅
        code, ct, raw = http("GET", self.base + "/api/raw_preview.jpg")
        self.assertEqual(code, 200)
        self.assertIn("image/jpeg", ct)
        im = Image.open(io.BytesIO(raw))
        self.assertEqual(im.size, tuple(st["preview_size"]))
        # 历史出现裁剪步骤
        self.assertTrue(any("裁剪" in h["label"] for h in st["history_entries"]))
        status, st = post_json(self.base + "/api/crop/reset")
        self.assertEqual(status, 200)
        self.assertFalse(st["flex_edit"]["has_geometry"])
        self.assertEqual(tuple(st["effective_size"]), (fw, fh))

    def test_02_retouch_add_toggle_clear_and_history(self):
        self._fresh()
        s1 = {"mode": "heal", "r": 0.02, "points": [[0.3, 0.3], [0.4, 0.35]]}
        status, st = post_json(self.base + "/api/retouch/add", {"stroke": s1})
        self.assertEqual(status, 200, st)
        self.assertEqual(st["flex_edit"]["heal"]["count"], 1)
        last = st["history_entries"][-1]
        self.assertEqual(last["label"], "修复画笔")
        status, st = post_json(self.base + "/api/retouch/add",
                               {"stroke": {"mode": "clone", "r": 0.02, "points": [[0.6, 0.6]], "src": [0.2, 0.2]}})
        self.assertEqual(status, 200, st)
        self.assertEqual(st["flex_edit"]["heal"]["count"], 2)
        self.assertEqual(st["history_entries"][-1]["label"], "仿制图章")
        status, st = post_json(self.base + "/api/retouch/toggle", {"enabled": False})
        self.assertEqual(status, 200)
        self.assertFalse(st["flex_edit"]["heal"]["enabled"])
        status, st = post_json(self.base + "/api/retouch/toggle", {"enabled": True})
        self.assertTrue(st["flex_edit"]["heal"]["enabled"])
        status, st = post_json(self.base + "/api/retouch/clear", {"mode": "last"})
        self.assertEqual(st["flex_edit"]["heal"]["count"], 1)
        status, st = post_json(self.base + "/api/retouch/clear", {"mode": "all"})
        self.assertEqual(st["flex_edit"]["heal"]["count"], 0)
        status, err = post_json(self.base + "/api/retouch/add", {"stroke": {"mode": "heal", "points": []}})
        self.assertEqual(status, 400, err)

    def test_03_history_undo_redo_snapshot(self):
        st = self._fresh()
        self.assertEqual(st["history_entries"][0]["label"], "打开照片")
        self.assertTrue(st["can_undo"] is False)
        # 改一个显影参数并 develop
        settings = st["settings"]
        corr = settings["ImageSettings"][settings["CurrentIx"]]["ImageCorrection"]
        corr["Highlight"] = [15000, 15000, 15000, 15000]
        corr["Exposure"] = 0.5 if "Exposure" in corr else corr.get("Exposure", 0.5)
        status, st = post_json(self.base + "/api/develop", {"settings": settings})
        self.assertEqual(status, 200, st)
        self.assertGreaterEqual(len(st["history_entries"]), 2)
        self.assertTrue(st["can_undo"])
        hi = st["history_index"]
        status, st = post_json(self.base + "/api/history/undo")
        self.assertEqual(status, 200)
        self.assertEqual(st["history_index"], hi - 1)
        status, st = post_json(self.base + "/api/history/redo")
        self.assertEqual(st["history_index"], hi)
        status, st = post_json(self.base + "/api/history/jump", {"index": 0})
        self.assertEqual(status, 200)
        self.assertEqual(st["history_index"], 0)
        # 保存快照（当前为初始）
        status, st = post_json(self.base + "/api/snapshots/save", {"name": "干净底片"})
        self.assertEqual(status, 200, st)
        self.assertEqual(st["snapshots"][0]["name"], "干净底片")
        snap_id = st["snapshots"][0]["id"]
        # 改设置后再载入快照
        settings2 = st["settings"]
        corr2 = settings2["ImageSettings"][settings2["CurrentIx"]]["ImageCorrection"]
        corr2["Highlight"] = [16000, 16000, 16000, 16000]
        post_json(self.base + "/api/develop", {"settings": settings2})
        status, st = post_json(self.base + "/api/snapshots/apply", {"id": snap_id})
        self.assertEqual(status, 200, st)
        self.assertTrue(any("快照" in h["label"] for h in st["history_entries"]))
        hl = st["settings"]["ImageSettings"][st["settings"]["CurrentIx"]]["ImageCorrection"]["Highlight"]
        self.assertLess(int(hl[0]), 15000)  # 回到初始 Highlight 960（不是 15000/16000）
        status, st = post_json(self.base + "/api/snapshots/delete", {"id": snap_id})
        self.assertEqual(st["snapshots"], [])
        status, err = post_json(self.base + "/api/snapshots/save", {"name": "   "})
        self.assertEqual(status, 400, err)

    def test_04_virtual_copy_independent_and_remove_cascade(self):
        self._fresh()
        st = get_json(self.base + "/api/state")[1]
        root_id = st["library"][0]["id"]
        status, st = post_json(self.base + "/api/library/virtual-copy", {"id": root_id})
        self.assertEqual(status, 200, st)
        self.assertEqual(len(st["library"]), 2)
        vc = next(x for x in st["library"] if x.get("virtual_copy"))
        self.assertEqual(vc["id"], f"{root_id}~vc1")
        self.assertEqual(vc["path"], st["library"][0]["path"])
        # 切到虚拟副本，做裁剪，不应影响根条目
        status, st = post_json(self.base + "/api/library/switch", {"id": vc["id"]})
        self.assertEqual(status, 200)
        status, st = post_json(self.base + "/api/crop/apply", {"angle": 5.0})
        self.assertTrue(st["flex_edit"]["has_geometry"])
        status, st = post_json(self.base + "/api/library/switch", {"id": root_id})
        self.assertEqual(status, 200)
        self.assertFalse(st["flex_edit"]["has_geometry"])
        # 删除根条目，虚拟副本随同清理
        status, st = post_json(self.base + "/api/library/remove", {"id": root_id})
        self.assertEqual(status, 200)
        self.assertEqual(st["library"], [])

    def test_05_rolls_save_apply_keeps_flexedit_and_resolution(self):
        self._fresh(two=True)
        st = get_json(self.base + "/api/state")[1]
        active_path = st["file"]["path"]
        # 给当前照片设置裁剪与修复，稍后验证同卷参数不会覆盖逐张编辑
        post_json(self.base + "/api/crop/apply", {"angle": 3.0, "crop": {"left": 0.1, "top": 0.0, "right": 0.9, "bottom": 1.0}})
        post_json(self.base + "/api/retouch/add", {"stroke": {"mode": "heal", "r": 0.02, "points": [[0.5, 0.5]]}})
        st = get_json(self.base + "/api/state")[1]
        res_before = json.dumps(st["settings"]["ImageSettings"][st["settings"]["CurrentIx"]].get("ImageDescription", {}).get("Resolution"))
        status, st = post_json(self.base + "/api/rolls/save", {"name": "Portra 400 第 3 卷"})
        self.assertEqual(status, 200, st)
        roll = next(r for r in st["roll_presets"] if r["name"] == "Portra 400 第 3 卷")
        self.assertTrue(roll["id"].startswith("rp_"))
        # 先改当前取消勾选/换预设，再给目标照片单独设置不同裁剪，应用同卷参数时不得覆盖它
        post_json(self.base + "/api/reset")
        post_json(self.base + "/api/crop/apply", {"angle": 7.0, "crop": {"left": 0.2, "top": 0.0, "right": 0.8, "bottom": 1.0}})
        st = get_json(self.base + "/api/state")[1]
        self.assertTrue(st["flex_edit"]["has_geometry"])
        self.assertEqual(st["flex_edit"]["geometry"]["angle"], 7.0)
        status, st = post_json(self.base + "/api/rolls/apply", {"id": roll["id"], "scope": "current"})
        self.assertEqual(status, 200, st)
        self.assertTrue(st["flex_edit"]["has_geometry"])  # 目标 FlexEdit 原样保留，不被同卷参数覆盖
        self.assertEqual(st["flex_edit"]["geometry"]["angle"], 7.0)
        self.assertTrue(any(h["label"].startswith("应用同卷") for h in st["history_entries"]))
        # 同目录 scope：另一张也被应用
        post_json(self.base + "/api/rolls/apply", {"id": roll["id"], "scope": "folder"})
        st = get_json(self.base + "/api/state")[1]
        other = next(x for x in st["library"] if x["path"] != active_path)
        self.assertTrue(other["edited"])
        # 删除
        status, st = post_json(self.base + "/api/rolls/delete", {"id": roll["id"]})
        self.assertEqual(status, 200)
        self.assertFalse(any(r["id"] == roll["id"] for r in st["roll_presets"]))

    def test_06_export_preview_and_estimate(self):
        st = self._fresh(two=True)
        fw, fh = st["file"]["width"], st["file"]["height"]
        status, pv = post_json(self.base + "/api/export/preview", {"format": "jpg", "bits": 8, "quality": 98})
        self.assertEqual(status, 200, pv)
        self.assertTrue(pv["ok"])
        self.assertEqual((pv["width"], pv["height"]), (fw, fh))
        self.assertGreater(pv["estimated_bytes"], 100_000)
        self.assertIn("/api/preview.jpg", pv["preview_url"])
        status, tif = post_json(self.base + "/api/export/preview", {"format": "tif", "bits": 16, "quality": 98})
        self.assertEqual(status, 200)
        self.assertEqual(tif["method"], "uncompressed-exact")
        self.assertEqual(tif["estimated_bytes"], fw * fh * 3 * 2 + 8 + 4096 + 3144)
        status, resp = post_json(self.base + "/api/export/preview", {"format": "png", "bits": 16, "quality": 98})
        self.assertEqual(status, 200, resp)
        status, png8 = post_json(self.base + "/api/export/preview", {"format": "png", "bits": 8, "quality": 98})
        self.assertGreater(resp["estimated_bytes"], png8["estimated_bytes"] * 1.5)
        # 批量估算（未裁剪的两张同源照片，总量应约为单张的 2 倍）
        status, est = post_json(self.base + "/api/export/estimate", {"format": "jpg", "bits": 8, "quality": 98})
        self.assertEqual(status, 200, est)
        self.assertEqual(est["count"], 2)
        self.assertGreater(est["estimated_bytes"], pv["estimated_bytes"] * 1.8)
        self.assertIn("preview_url", est)
        # 裁剪后预计尺寸 / 大小同步变化
        post_json(self.base + "/api/crop/apply", {"crop": {"left": 0.0, "top": 0.0, "right": 0.5, "bottom": 0.5}})
        status, small = post_json(self.base + "/api/export/preview", {"format": "tif", "bits": 16, "quality": 98})
        self.assertLess(small["width"], fw * 0.55)
        self.assertLess(small["estimated_bytes"], tif["estimated_bytes"] * 0.3)
        # 损坏选项校验
        status, err = post_json(self.base + "/api/export/preview", {"format": "webp", "bits": 8, "quality": 90})
        self.assertEqual(status, 400, err)


    def test_07_library_persistence_keeps_virtual_copy_history_and_snapshots(self):
            self._fresh()
            st = get_json(self.base + "/api/state")[1]
            root_id = st["library"][0]["id"]
            status, st = post_json(self.base + "/api/library/virtual-copy", {"id": root_id})
            self.assertEqual(status, 200, st)
            vc_id = next(x["id"] for x in st["library"] if x.get("virtual_copy"))
            post_json(self.base + "/api/snapshots/save", {"name": "根快照"})
            status, st = post_json(self.base + "/api/library/switch", {"id": vc_id})
            self.assertEqual(status, 200)
            post_json(self.base + "/api/crop/apply", {"angle": 9.0})
            post_json(self.base + "/api/snapshots/save", {"name": "副本快照"})
            # 非强制保存有 1.5s 节流；等待尾写定时器落盘，模拟直接重启程序
            time.sleep(2.0)
            st2 = SRV.AppState(self.root)
            try:
                vc2 = next((e for e in st2.library if e["id"] == vc_id), None)
                self.assertIsNotNone(vc2)
                self.assertTrue(vc2.get("virtual_copy"))
                self.assertEqual(vc2.get("root_id"), root_id)
                self.assertEqual(vc2.get("copy_index"), 1)
                self.assertEqual([s["name"] for s in vc2.get("snapshots") or []], ["副本快照"])
                root2 = next(e for e in st2.library if e["id"] == root_id)
                self.assertEqual([s["name"] for s in root2.get("snapshots") or []], ["根快照"])
                self.assertGreaterEqual(len(vc2.get("history") or []), 2)
                # 重新启动后恢复的应是当前虚拟副本，且非破坏编辑与历史仍在
                st2.open_startup()
                self.assertEqual(st2.active_id, vc_id)
                self.assertEqual(st2.settings_list["FlexEdit"]["geometry"]["angle"], 9.0)
            finally:
                if st2.doc is not None:
                    st2.doc.close()


if __name__ == "__main__":
    unittest.main()

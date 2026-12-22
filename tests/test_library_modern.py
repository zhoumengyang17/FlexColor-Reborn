"""v1.4.3 经典外观 + 三态主题 + 现代图库 + 灰点吸管 / 批量自动校正 / 批量导出 / JPEG 质量回归测试。"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image, JpegImagePlugin

from fcr import __version__, version_for_platform
from fcr import server as SRV
from fcr import tiffio
from fcr.server import AppState

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "examples" / "demo_848.fff"
WEB = ROOT / "fcr" / "web"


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


def get_json(url: str):
    status, _ct, raw = http("GET", url)
    return status, json.loads(raw.decode("utf-8"))


def post_json(url: str, body: dict | None = None):
    status, _ct, raw = http("POST", url, body or {})
    return status, json.loads(raw.decode("utf-8"))


def make_linear_rgb(h: int = 120, w: int = 160) -> np.ndarray:
    """合成 16-bit 线性负片（带片基/白场与横向渐变），用于 TIFF 导入与密度自动对齐。"""
    raw_max = 65535.0
    base = np.array([0.80, 0.55, 0.30], dtype=np.float32) * raw_max
    white = np.array([0.10, 0.05, 0.02], dtype=np.float32) * raw_max
    x = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :]
    raw = np.zeros((h, w, 3), dtype=np.float32)
    for c in range(3):
        raw[..., c] = white[c] * np.power(base[c] / white[c], x)
    return np.clip(np.rint(raw), 0, raw_max).astype(np.uint16)


class ModernLibraryHttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="fcr_modern_")
        cls.root = Path(cls.tmp.name)
        (cls.root / "assets").mkdir(parents=True, exist_ok=True)
        scene = ROOT / "assets" / "demo_scene.jpg"
        if scene.exists():
            shutil.copyfile(scene, cls.root / "assets" / "demo_scene.jpg")
        cls.inputs = cls.root / "inputs"
        cls.inputs.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(DEMO, cls.inputs / "a_demo_copy.fff")
        tiffio.write_tiff(cls.inputs / "b_linear16.tif", make_linear_rgb(), bits=16, dpi=300)
        (cls.inputs / "c_broken.fff").write_bytes(b"not a 3f file")
        (cls.inputs / "readme.txt").write_text("ignored", encoding="utf-8")
        cls.httpd = SRV.create_server("127.0.0.1", 0, project_root=cls.root, open_demo=True)
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        cls.thread.start()
        st = cls.httpd.state
        cls.demo_path = str(st.path)

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.thread.join(timeout=5)
        st = cls.httpd.state
        if st.doc is not None:
            st.doc.close()
        cls.tmp.cleanup()

    def _fresh(self):
        status, st = post_json(self.base + "/api/library/clear")
        self.assertEqual(status, 200, st)
        status, st = post_json(self.base + "/api/library/add", {"paths": [self.demo_path]})
        self.assertEqual(status, 200, st)
        self.assertEqual(st["library_count"], 1)
        self.assertTrue(st["has_file"])
        return st

    # ---- 初始状态 / 静态契约 ----
    def test_01_initial_state_static_contract_and_version(self):
        status, st = get_json(self.base + "/api/state")
        self.assertEqual(status, 200)
        expected_version = "4.8.13.11" if sys.platform == "darwin" else "4.8.9.1.12"
        self.assertEqual(__version__, expected_version)
        self.assertEqual(st["app"]["version"], expected_version)
        self.assertEqual(version_for_platform("darwin"), "4.8.13.11")
        self.assertEqual(version_for_platform("win32"), "4.8.9.1.12")
        self.assertEqual(st["library_count"], 1)
        self.assertEqual(st["active_id"], st["library"][0]["id"])
        self.assertTrue(st["library"][0]["active"])
        self.assertTrue(st["library"][0]["thumb_url"].startswith("/api/library/thumb/"))
        status, ctype, raw = http("GET", self.base + st["library"][0]["thumb_url"])
        self.assertEqual(status, 200)
        self.assertIn("image/jpeg", ctype)
        self.assertTrue(raw.startswith(b"\xff\xd8"))
        status, prog = get_json(self.base + "/api/progress")
        self.assertEqual(status, 200)
        self.assertFalse(prog.get("running"))

        html_raw = (WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn("{{APP_VERSION}}", html_raw)
        status, _ctype, html_bytes = http("GET", self.base + "/")
        self.assertEqual(status, 200)
        html = html_bytes.decode("utf-8")
        self.assertIn(f"FlexColor Reborn {__version__}", html)
        self.assertNotIn("{{APP_VERSION}}", html)
        css = (WEB / "app.css").read_text(encoding="utf-8")
        js = (WEB / "app.js").read_text(encoding="utf-8")
        # 视觉保持原版 FlexColor / Windows 7 老电脑风格；深色 .modern-ui 主题已移除
        self.assertRegex(html, r'<body class="[^"]*\bclassic-ui\b')
        self.assertNotIn('modern-ui', html + css + js)
        for marker in ('id="commandbar"', 'id="btn-import"', 'id="btn-import-folder"',
                       'id="filmstrip"', 'id="filmstrip-track"', 'id="btn-batch-auto"',
                       'id="btn-batch-export"', 'id="modal-batch-export"', 'id="modal-confirm"',
                       'id="btn-export-top"', 'id="btn-theme-cycle"', 'id="btn-theme-label"',
                       'data-cmd="theme-light"', 'data-cmd="theme-dark"', 'data-cmd="theme-auto"',
                       'data-theme="light"', 'data-theme-mode="light"', f'v{__version__}',
                       'id="density-pick-gray"', 'id="density-pick-clear-gray"',
                       'id="density-gray-status"', 'id="gray-marker"',
                       'data-density-pick="gray"',
                       # 前后对比 / 右键菜单 / 胶片条升级
                       'id="btn-before"', 'id="compare-bar"', 'data-compare="original"',
                       'data-compare="split"', 'data-compare="developed"',
                       'data-cmd="before"', 'data-cmd="split"',
                       'id="fs-filter"', 'id="fs-sort"', 'id="fs-scroll-left"',
                       'id="fs-scroll-right"', 'id="ctx-menu"',
                       'id="zoom-marquee"', 'id="zoom-marquee-label"'):
            self.assertIn(marker, html, marker)
        # 经典 Win7/FlexColor 视觉契约：浅灰面板、Aero 蓝标题栏、经典凸起按钮、白底直方图
        for token in ("--face: #f0f0f0", "body.classic-ui #app.app-window",
                      "[hidden] { display: none !important; }", ".commandbar", ".filmstrip",
                      ".fs-item", "body.desktop-app.classic-ui #app.app-window",
                      ".compare-bar", ".compare-original", ".compare-btn",
                      ".ctx-menu", ".ctx-item", ".ctx-row", ".ctx-mark-btns",
                      ".fs-rating", ".fs-flag", ".fs-exported", ".fs-label-dot",
                      ".zoom-marquee", ".zoom-marquee-label", "body.canvas-panning",
                      ".fs-filter-btn", ".fs-sort-wrap",
                      'html[data-theme="dark"] .ctx-menu', 'html[dir="rtl"] .ctx-item'):
            self.assertIn(token, css, token)
        for legacy_dark in ("body.modern-ui", "--m-bg: #0d0f12", "backdrop-filter: blur(7px)",
                            "rgba(230, 162, 60", "rgb(26, 29, 35)"):
            self.assertNotIn(legacy_dark, css, legacy_dark)
        self.assertNotIn("modern-ui", js)
        self.assertIn("/api/library/add", js)
        self.assertIn("/api/library/auto", js)
        self.assertIn("/api/library/export", js)
        self.assertIn("pickAndImportFiles", js)
        # 三态外观主题：仅在经典皮肤内切换浅色/深色/自适应，不改布局结构
        for theme_token in ('html[data-theme="dark"]', '--face: #2b2b2b', '.theme-item', '.theme-cycle'):
            self.assertIn(theme_token, css, theme_token)
        for js_token in ("/api/theme", "/api/system-theme", "fcr.themeMode", "cycleThemeMode",
                         "initThemeSystem", "data-theme-mode", "/api/density/gray/clear",
                         "dataset.densityPick", "densityClearGray", "gray-marker",
                         "/api/library/mark", "/api/reveal",
                         "setCompareMode", "beginCompareHold", "endCompareHold",
                         "openContextMenu", "closeContextMenu", "handleCtxAction", "ctxMarksHtml",
                         "fsVisibleLibrary", "setFsFilter", "setFsSort", "markLibraryItem",
                         "scrollFilmstrip",
                         "onCanvasZoomPointerDown", "onCanvasWheel", "onCanvasDblClick",
                         "zoomTargetForBox", "spacePan", "beginPanDrag",
                         "e.code === 'Backslash'", "data-ctx-mark"):
            self.assertIn(js_token, js, js_token)
        # 灰点吸管：仪表盘样式、深色覆盖与原理帮助均存在
        self.assertIn(".gray-point-marker", css)
        self.assertIn(".density-gray-status", css)
        self.assertIn("灰点吸管", html)
        self.assertIn("helpx.adobe.com", html)

    # ---- 多选 / 文件夹导入 ----
    def test_02_import_folder_multi_and_thumbnails(self):
        st = self._fresh()
        status, st = post_json(self.base + "/api/library/add", {"paths": [str(self.inputs)]})
        self.assertEqual(status, 200, st)
        res = st["library_result"]
        self.assertEqual(res["total"], 3)
        self.assertEqual(res["ok"], 2)
        self.assertEqual(res["failed"], 1)
        self.assertEqual(len(res["added"]), 2)
        self.assertEqual(res["errors"][0]["name"], "c_broken.fff")
        self.assertTrue(res["switched"])
        self.assertEqual(st["library_count"], 3)
        names = [it["name"] for it in st["library"]]
        self.assertEqual(names, ["demo_848.fff", "a_demo_copy.fff", "b_linear16.tif"])
        kinds = {it["name"]: it["kind"] for it in st["library"]}
        self.assertEqual(kinds["b_linear16.tif"], "tiff")
        self.assertEqual(kinds["a_demo_copy.fff"], "3f")
        # 首张新导入照片被激活
        self.assertEqual(st["file"]["name"], "a_demo_copy.fff")
        active = [it for it in st["library"] if it["active"]]
        self.assertEqual(len(active), 1)
        self.assertEqual(active[0]["name"], "a_demo_copy.fff")
        # 缩略图全部可读；未知 id 返回 404
        for it in st["library"]:
            status, ctype, raw = http("GET", self.base + it["thumb_url"])
            self.assertEqual(status, 200, it["name"])
            self.assertIn("image/jpeg", ctype)
            self.assertGreater(len(raw), 800)
        status, _ct, raw = http("GET", self.base + "/api/library/thumb/deadbeef0000")
        self.assertEqual(status, 404)
        # 重复导入同一批：不重复入图库
        status, st_dup = post_json(self.base + "/api/library/add", {"paths": [str(self.inputs / "b_linear16.tif")]})
        self.assertEqual(status, 200, st_dup)
        self.assertEqual(st_dup["library_count"], 3)
        self.assertEqual(st_dup["library_result"]["existing"][0]["name"], "b_linear16.tif")
        self.assertEqual(st_dup["library_result"]["ok"], 0)
        self.assertEqual(st_dup["file"]["name"], "b_linear16.tif")  # 再次导入已在图库的照片：直接切换到它

    # ---- 每张独立设置 + 图库持久化 ----
    def test_03_per_photo_settings_and_library_persistence(self):
        st = self._fresh()
        status, st = post_json(self.base + "/api/library/add", {"paths": [str(self.inputs / "b_linear16.tif")]})
        self.assertEqual(status, 200, st)
        self.assertEqual(st["library_count"], 2)
        self.assertEqual(st["file"]["name"], "b_linear16.tif")
        tiff_id = st["active_id"]
        demo_id = next(it["id"] for it in st["library"] if it["name"] == "demo_848.fff")
        # 修改 TIFF 的 Brightness
        sl = st["settings"]
        ix = sl["CurrentIx"]
        sl["ImageSettings"][ix]["ImageCorrection"]["Brightness"] = 27
        status, st_t = post_json(self.base + "/api/develop", {"settings": sl})
        self.assertEqual(status, 200, st_t)
        self.assertEqual(st_t["settings"]["ImageSettings"][ix]["ImageCorrection"]["Brightness"], 27)
        self.assertTrue(next(it for it in st_t["library"] if it["id"] == tiff_id)["edited"])
        # 切到 demo，设置应仍是 demo 自己文件内的原始值
        status, st_d = post_json(self.base + "/api/library/switch", {"id": demo_id})
        self.assertEqual(status, 200, st_d)
        self.assertEqual(st_d["file"]["name"], "demo_848.fff")
        self.assertNotEqual(st_d["settings"]["ImageSettings"][0]["ImageCorrection"].get("Brightness", 0), 27)
        # 切回 TIFF，独立设置应恢复
        status, st_back = post_json(self.base + "/api/library/switch", {"id": tiff_id})
        self.assertEqual(status, 200, st_back)
        self.assertEqual(st_back["file"]["name"], "b_linear16.tif")
        self.assertEqual(st_back["settings"]["ImageSettings"][ix]["ImageCorrection"]["Brightness"], 27)
        self.assertEqual(st_back["preview_rev"] >= st_t["preview_rev"], True)
        # 图库索引已写入磁盘并包含两张与独立设置
        lib_file = self.root / "out" / "library" / "library.json"
        self.assertTrue(lib_file.is_file())
        disk = json.loads(lib_file.read_text(encoding="utf-8"))
        self.assertEqual(len(disk["items"]), 2)
        self.assertEqual(disk["active_id"], tiff_id)
        disk_tiff = next(it for it in disk["items"] if it["id"] == tiff_id)
        self.assertEqual(disk_tiff["settings_list"]["ImageSettings"][ix]["ImageCorrection"]["Brightness"], 27)
        # 模拟重启：新 AppState 从同一根目录启动，恢复图库与活动照片及其调整
        st2 = AppState(str(self.root))
        try:
            st2.open_startup()
            self.assertEqual(st2.active_id, tiff_id)
            self.assertEqual(len(st2.library), 2)
            self.assertEqual(st2.path.name, "b_linear16.tif")
            corr = st2.settings_list["ImageSettings"][ix]["ImageCorrection"]
            self.assertEqual(corr["Brightness"], 27)
        finally:
            if st2.doc is not None:
                st2.doc.close()

    # ---- 批量自动校正 / 批量导出（JPEG Q98 4:4:4、重复导出、16-bit TIFF）----
    def test_04_batch_auto_and_export_workflow(self):
        st = self._fresh()
        status, st = post_json(self.base + "/api/library/add", {"paths": [str(self.inputs / "a_demo_copy.fff"),
                                                                         str(self.inputs / "b_linear16.tif")]})
        self.assertEqual(status, 200, st)
        self.assertEqual(st["library_count"], 3)
        active_before = st["active_id"]
        rev_before = {it["id"]: it["thumb_rev"] for it in st["library"]}
        self.assertFalse(any(it["edited"] for it in st["library"]))

        status, st_auto = post_json(self.base + "/api/library/auto", {})
        self.assertEqual(status, 200, st_auto)
        res = st_auto["batch_result"]
        self.assertEqual(res["kind"], "auto")
        self.assertEqual((res["total"], res["succeeded"], res["failed"]), (3, 3, 0))
        self.assertEqual(st_auto["active_id"], active_before)
        self.assertEqual(st_auto["file"]["name"], "a_demo_copy.fff")
        for it in st_auto["library"]:
            self.assertTrue(it["edited"], it["name"])
            self.assertGreater(it["thumb_rev"], rev_before[it["id"]], it["name"])
            status, _ct, raw = http("GET", self.base + it["thumb_url"])
            self.assertEqual(status, 200)
            self.assertTrue(raw.startswith(b"\xff\xd8"))
        status, prog = get_json(self.base + "/api/progress")
        self.assertFalse(prog.get("running"))
        self.assertEqual(prog.get("kind"), "auto")
        self.assertEqual(prog.get("ok"), 3)

        # 第一次批量导出：默认 JPEG Q98 4:4:4，输出到指定目录
        out1 = self.root / "batch_a"
        status, st_exp = post_json(self.base + "/api/library/export",
                                   {"format": "jpg", "bits": 8, "quality": 98, "dir": str(out1)})
        self.assertEqual(status, 200, st_exp)
        er = st_exp["batch_result"]
        self.assertEqual(er["kind"], "export")
        self.assertEqual((er["total"], er["succeeded"], er["failed"]), (3, 3, 0))
        self.assertEqual(Path(er["out_dir"]), out1)
        self.assertEqual(st_exp["active_id"], active_before)
        self.assertTrue(st_exp["has_file"])
        files1 = sorted(p.name for p in out1.iterdir() if p.suffix.lower() == ".jpg")
        self.assertEqual(files1, ["a_demo_copy_developed.jpg", "b_linear16_developed.jpg", "demo_848_developed.jpg"])
        by_name = {row["name"]: row["result"] for row in er["results"]}
        for name, r in by_name.items():
            self.assertEqual(r["format"], "jpg")
            self.assertEqual(r["bits"], 8)
            self.assertEqual(r["quality"], 98)
            self.assertEqual(r["subsampling"], "4:4:4")
            p = Path(r["path"])
            self.assertTrue(p.is_file(), name)
            with Image.open(p) as im:
                self.assertEqual(im.format, "JPEG")
                self.assertEqual(im.size, (r["width"], r["height"]))
                self.assertEqual(JpegImagePlugin.get_sampling(im), 0, name)  # 4:4:4
                self.assertIn("icc_profile", im.info)
        demo_r = by_name["a_demo_copy.fff"]
        self.assertEqual((demo_r["width"], demo_r["height"]), (2244, 1683))
        self.assertGreater(demo_r["size"], 1_200_000)  # 高细节场景在 Q98 4:4:4 下体积充足
        tiff_r = by_name["b_linear16.tif"]
        self.assertEqual((tiff_r["width"], tiff_r["height"]), (160, 120))

        # 第二次导出到同一目录：自动加序号，不覆盖已有文件；Q92 → 4:2:2
        status, st_exp2 = post_json(self.base + "/api/library/export",
                                    {"format": "jpg", "bits": 8, "quality": 92, "dir": str(out1)})
        self.assertEqual(status, 200, st_exp2)
        er2 = st_exp2["batch_result"]
        self.assertEqual(er2["succeeded"], 3)
        for row in er2["results"]:
            self.assertNotEqual(Path(row["result"]["path"]).name, Path(by_name[row["name"]]["path"]).name)
            self.assertIn("_2", Path(row["result"]["path"]).stem)
            self.assertEqual(row["result"]["subsampling"], "4:2:2")
            with Image.open(row["result"]["path"]) as im:
                self.assertEqual(JpegImagePlugin.get_sampling(im), 1)
        all_jpg = sorted(p.name for p in out1.iterdir() if p.suffix.lower() == ".jpg")
        self.assertEqual(len(all_jpg), 6)

        # 16-bit TIFF 批量导出
        out2 = self.root / "batch_tif16"
        status, st_tif = post_json(self.base + "/api/library/export",
                                   {"format": "tif", "bits": 16, "dir": str(out2)})
        self.assertEqual(status, 200, st_tif)
        et = st_tif["batch_result"]
        self.assertEqual(et["succeeded"], 3)
        for row in et["results"]:
            r = row["result"]
            self.assertEqual((r["format"], r["bits"]), ("tif", 16))
            self.assertTrue(Path(r["path"]).is_file())
            with Image.open(r["path"]) as im:
                self.assertEqual(im.size, (r["width"], r["height"]))
        status, prog = get_json(self.base + "/api/progress")
        self.assertFalse(prog.get("running"))
        self.assertEqual(prog.get("kind"), "export")
        self.assertEqual(prog.get("ok"), 3)

    # ---- 移除 / 清空 / 排序 / 校验 ----
    def test_05_remove_clear_move_and_validation(self):
        st = self._fresh()
        status, st = post_json(self.base + "/api/library/add", {"paths": [str(self.inputs / "b_linear16.tif")]})
        self.assertEqual(status, 200, st)
        demo_id = next(it["id"] for it in st["library"] if it["name"] == "demo_848.fff")
        tiff_id = st["active_id"]
        self.assertEqual(st["file"]["name"], "b_linear16.tif")
        # 排序：把 TIFF 前移一位
        status, st_mv = post_json(self.base + "/api/library/move", {"id": tiff_id, "direction": -1})
        self.assertEqual(status, 200, st_mv)
        self.assertEqual([it["name"] for it in st_mv["library"]], ["b_linear16.tif", "demo_848.fff"])
        self.assertEqual(st_mv["active_id"], tiff_id)
        # 未知 id 返回 404
        status, err = post_json(self.base + "/api/library/switch", {"id": "nope00000000"})
        self.assertEqual(status, 404)
        self.assertIn("error", err)
        # 移除当前活动项：自动切到相邻照片，源文件不被删除
        status, st_rm = post_json(self.base + "/api/library/remove", {"id": tiff_id})
        self.assertEqual(status, 200, st_rm)
        self.assertEqual(st_rm["library_count"], 1)
        self.assertEqual(st_rm["active_id"], demo_id)
        self.assertEqual(st_rm["file"]["name"], "demo_848.fff")
        self.assertTrue((self.inputs / "b_linear16.tif").is_file())
        # 清空后回到无照片状态
        status, st_clr = post_json(self.base + "/api/library/clear")
        self.assertEqual(status, 200, st_clr)
        self.assertEqual(st_clr["library_count"], 0)
        self.assertFalse(st_clr["has_file"])
        self.assertIsNone(st_clr["file"])
        self.assertIsNone(st_clr["settings"])
        self.assertTrue((self.inputs / "b_linear16.tif").is_file())
        status, _ct, raw = http("GET", self.base + "/api/preview.jpg")
        self.assertEqual(status, 404)
        # 空图库 / 无照片时各项操作给出明确错误
        status, err = post_json(self.base + "/api/library/auto", {})
        self.assertEqual(status, 409)
        self.assertIn("图库为空", err["error"])
        status, err = post_json(self.base + "/api/library/export", {"format": "jpg"})
        self.assertEqual(status, 409)
        status, err = post_json(self.base + "/api/export", {"format": "jpg"})
        self.assertEqual(status, 409)
        self.assertIn("尚未打开任何照片", err["error"])
        # 参数校验
        status, err = post_json(self.base + "/api/library/add", {"paths": [str(self.inputs / "readme.txt")]})
        self.assertEqual(status, 400)
        self.assertIn("不支持的文件类型", err["error"])
        status, err = post_json(self.base + "/api/library/add", {"paths": [str(self.root / "no_such_file.fff")]})
        self.assertEqual(status, 400)
        status, err = post_json(self.base + "/api/library/add", {"paths": [""]})
        self.assertEqual(status, 400)
        # 重新导入恢复
        status, st_readd = post_json(self.base + "/api/library/add", {"paths": [self.demo_path]})
        self.assertEqual(status, 200, st_readd)
        self.assertEqual(st_readd["library_count"], 1)
        self.assertTrue(st_readd["has_file"])
        # 批量导出参数校验（非空图库）
        status, err = post_json(self.base + "/api/library/export", {"format": "bmp", "bits": 8})
        self.assertEqual(status, 400)
        status, err = post_json(self.base + "/api/library/export", {"format": "tif", "bits": 12})
        self.assertEqual(status, 400)

    # ---- 浅色/深色/自适应（跟随系统）外观主题 ----
    def test_06_theme_modes_api_and_persistence(self):
        status, st = get_json(self.base + "/api/state")
        self.assertEqual(status, 200)
        self.assertIn(st["theme_mode"], ("light", "dark", "auto"))
        self.assertIn(st.get("system_dark"), (True, False, None))
        status, rep = get_json(self.base + "/api/system-theme")
        self.assertEqual(status, 200)
        self.assertIn("system_dark", rep)
        self.assertIn(rep["system_dark"], (True, False, None))

        lib_file = self.root / "out" / "library" / "library.json"
        try:
            for mode in ("dark", "auto", "light", "dark"):
                status, res = post_json(self.base + "/api/theme", {"mode": mode})
                self.assertEqual(status, 200, res)
                self.assertEqual(res, {"ok": True, "theme_mode": mode})
                status, st = get_json(self.base + "/api/state")
                self.assertEqual(st["theme_mode"], mode)
                disk = json.loads(lib_file.read_text(encoding="utf-8"))
                self.assertEqual(disk.get("theme_mode"), mode)
            # 非法主题被拒绝，且不改变当前状态
            status, err = post_json(self.base + "/api/theme", {"mode": "blue"})
            self.assertEqual(status, 400)
            self.assertIn("不支持的外观主题", err["error"])
            status, st = get_json(self.base + "/api/state")
            self.assertEqual(st["theme_mode"], "dark")
            # 重启后仍保持用户上次选择的外观主题
            st2 = AppState(str(self.root))
            try:
                st2.open_startup()
                self.assertEqual(st2.theme_mode, "dark")
            finally:
                if st2.doc is not None:
                    st2.doc.close()
        finally:
            post_json(self.base + "/api/theme", {"mode": "light"})
        status, st = get_json(self.base + "/api/state")
        self.assertEqual(st["theme_mode"], "light")

    # ---- 图库标记（星级 / 旗标 / 色标 / 已导出）与文件管理器定位 ----
    def test_07_library_marks_exported_and_reveal_select(self):
        st = self._fresh()
        entry = st["library"][0]
        eid = entry["id"]
        self.assertEqual(entry["rating"], 0)
        self.assertEqual(entry["flag"], "")
        self.assertEqual(entry["color_label"], "")
        self.assertFalse(entry["exported"])
        lib_file = self.root / "out" / "library" / "library.json"

        # 星级 / 旗标 / 色标：每次更新返回完整状态，并持久化到图库索引
        status, st = post_json(self.base + "/api/library/mark", {"id": eid, "rating": 4})
        self.assertEqual(status, 200, st)
        self.assertEqual(next(it for it in st["library"] if it["id"] == eid)["rating"], 4)
        status, st = post_json(self.base + "/api/library/mark",
                               {"id": eid, "flag": "pick", "color_label": "green"})
        self.assertEqual(status, 200, st)
        mark = next(it for it in st["library"] if it["id"] == eid)
        self.assertEqual((mark["rating"], mark["flag"], mark["color_label"]), (4, "pick", "green"))
        disk = json.loads(lib_file.read_text(encoding="utf-8"))
        disk_item = next(it for it in disk["items"] if it["id"] == eid)
        self.assertEqual((disk_item["rating"], disk_item["flag"], disk_item["color_label"]),
                         (4, "pick", "green"))
        # 模拟重启后标记仍在
        st2 = AppState(str(self.root))
        try:
            st2.open_startup()
            kept = next(it for it in st2.library if it["id"] == eid)
            self.assertEqual((kept["rating"], kept["flag"], kept["color_label"]), (4, "pick", "green"))
        finally:
            if st2.doc is not None:
                st2.doc.close()

        # 清除标记：0 星 / unflag / none 归一化为空
        status, st = post_json(self.base + "/api/library/mark",
                               {"id": eid, "rating": 0, "flag": "none", "color_label": "clear"})
        self.assertEqual(status, 200, st)
        mark = next(it for it in st["library"] if it["id"] == eid)
        self.assertEqual((mark["rating"], mark["flag"], mark["color_label"]), (0, "", ""))

        # 非法值返回 400 且不改动已保存标记；未知条目返回 404
        for bad in ({"rating": 6}, {"rating": -1}, {"rating": 2.5}, {"rating": True},
                    {"flag": "maybe"}, {"color_label": "pink"}):
            status, err = post_json(self.base + "/api/library/mark", dict({"id": eid}, **bad))
            self.assertEqual(status, 400, (bad, err))
            self.assertIn("error", err)
        status, err = post_json(self.base + "/api/library/mark", {"id": "nope00000000", "rating": 3})
        self.assertEqual(status, 404, err)
        status, st = get_json(self.base + "/api/state")
        mark = next(it for it in st["library"] if it["id"] == eid)
        self.assertEqual((mark["rating"], mark["flag"], mark["color_label"]), (0, "", ""))

        # 重新标记并单张导出：导出成功后条目自动标记 exported 并写盘
        status, st = post_json(self.base + "/api/library/mark",
                               {"id": eid, "rating": 5, "flag": "pick", "color_label": "blue"})
        self.assertEqual(status, 200, st)
        out_file = self.root / "single_export.jpg"
        status, payload = post_json(self.base + "/api/export",
                                    {"format": "jpg", "quality": 92, "path": str(out_file)})
        self.assertEqual(status, 200, payload)
        self.assertTrue(out_file.is_file())
        status, st = get_json(self.base + "/api/state")
        mark = next(it for it in st["library"] if it["id"] == eid)
        self.assertTrue(mark["exported"])
        self.assertEqual((mark["rating"], mark["flag"], mark["color_label"]), (5, "pick", "blue"))
        disk = json.loads(lib_file.read_text(encoding="utf-8"))
        self.assertTrue(next(it for it in disk["items"] if it["id"] == eid)["exported"])

        # 资源管理器定位：select_file=True 走系统文件管理器选中文件，不真的弹出窗口
        with mock.patch.object(SRV.subprocess, "Popen") as popen:
            status, rev = post_json(self.base + "/api/reveal",
                                    {"path": str(out_file), "select_file": True})
        self.assertEqual(status, 200, rev)
        self.assertTrue(rev["ok"])
        self.assertTrue(rev["selected"])
        self.assertEqual(Path(rev["path"]), out_file)
        self.assertTrue(popen.called)
        # 不存在的路径明确 404
        status, err = post_json(self.base + "/api/reveal",
                                {"path": str(self.root / "missing_dir"), "select_file": False})
        self.assertEqual(status, 404, err)


class JpegExportQualityTests(unittest.TestCase):
    """单张导出默认质量：Q98 + 4:4:4，伴随质量下降采用 4:2:2 / 4:2:0。"""

    def test_default_quality_and_subsampling(self):
        with tempfile.TemporaryDirectory(prefix="fcr_jpegq_") as td:
            root = Path(td)
            (root / "assets").mkdir(parents=True, exist_ok=True)
            scene = ROOT / "assets" / "demo_scene.jpg"
            if scene.exists():
                shutil.copyfile(scene, root / "assets" / "demo_scene.jpg")
            st = AppState(str(root))
            try:
                st.open_path(DEMO)
                out = root / "out"
                # 不传 quality：默认 Q98 / 4:4:4
                r_default = st.export_image(fmt="jpg", path=str(out / "q_default.jpg"))
                self.assertEqual(r_default["quality"], 98)
                self.assertEqual(r_default["subsampling"], "4:4:4")
                self.assertEqual(r_default["bits"], 8)
                self.assertGreater(r_default["size"], 1_200_000)
                with Image.open(r_default["path"]) as im:
                    self.assertEqual(JpegImagePlugin.get_sampling(im), 0)
                    self.assertEqual(im.size, (2244, 1683))
                # Q92 → 4:2:2；Q85 → 4:2:0；Q100 → 4:4:4
                cases = [(92, "4:2:2", 1), (85, "4:2:0", 2), (100, "4:4:4", 0)]
                for q, sub, sampling in cases:
                    r = st.export_image(fmt="jpg", quality=q, path=str(out / f"q{q}.jpg"))
                    self.assertEqual(r["quality"], q)
                    self.assertEqual(r["subsampling"], sub)
                    with Image.open(r["path"]) as im:
                        self.assertEqual(JpegImagePlugin.get_sampling(im), sampling, q)
                # 越界 quality 被夹到 1..100
                r_low = st.export_image(fmt="jpg", quality=-5, path=str(out / "q_clamp.jpg"))
                self.assertEqual(r_low["quality"], 1)
            finally:
                if st.doc is not None:
                    st.doc.close()


if __name__ == "__main__":
    unittest.main()
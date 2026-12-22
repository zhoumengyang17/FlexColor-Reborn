"""本地 Web 工作台 API 与前端静态一致性测试。"""
from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from PIL import Image

from fcr import firmware as FW
from fcr import pngio
from fcr import server as SRV

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "fcr" / "web"

if not os.environ.get("FCR_FIRMWARE_DIR"):
    _fw = FW.find_firmware_dir(ROOT)
    if _fw:
        os.environ["FCR_FIRMWARE_DIR"] = str(_fw)


def http(method: str, url: str, body: dict | None = None):
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            raw = resp.read()
            return resp.status, resp.headers.get("Content-Type", ""), raw
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        return exc.code, exc.headers.get("Content-Type", ""), raw


def get_json(url: str):
    status, _ct, raw = http("GET", url)
    return status, json.loads(raw.decode("utf-8"))


def post_json(url: str, body: dict | None = None):
    status, _ct, raw = http("POST", url, body or {})
    return status, json.loads(raw.decode("utf-8"))


class WebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="fcr_web_")
        cls.proj = Path(cls.tmp.name)
        (cls.proj / "assets").mkdir(parents=True, exist_ok=True)
        scene = ROOT / "assets" / "demo_scene.jpg"
        if scene.exists():
            shutil.copyfile(scene, cls.proj / "assets" / "demo_scene.jpg")
        cls.httpd = SRV.create_server("127.0.0.1", 0, project_root=cls.proj, open_demo=True)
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

    # ---- 静态资源 ----
    def test_static_files(self):
        status, ctype, raw = http("GET", self.base + "/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", ctype)
        self.assertIn("FlexColor Reborn", raw.decode("utf-8"))
        for name, expect in (("/static/app.js", "javascript"), ("/static/app.css", "text/css")):
            status, ctype, raw = http("GET", self.base + name)
            self.assertEqual(status, 200, name)
            self.assertIn(expect, ctype)
            self.assertGreater(len(raw), 2000)
        status, _, _ = http("GET", self.base + "/static/../server.py")
        self.assertEqual(status, 400)
        status, _, _ = http("GET", self.base + "/static/nope.js")
        self.assertEqual(status, 404)
        status, ctype, raw = http("GET", self.base + "/favicon.ico")
        self.assertEqual(status, 200)
        self.assertIn("icon", ctype)
        self.assertTrue(raw.startswith(b"\x00\x00\x01\x00"))

    def test_i18n_static_assets_and_selector(self):
        status, _ct, html = http("GET", self.base + "/")
        self.assertEqual(status, 200)
        html = html.decode("utf-8")
        self.assertIn('/static/i18n-data.js', html)
        self.assertIn('/static/i18n.js', html)
        self.assertIn('id="lang-select"', html)
        for lang in ('zh-CN', 'zh-TW', 'en', 'ja', 'ar', 'fr', 'ru', 'es'):
            self.assertIn(f'value="{lang}"', html)
        for path in ('/static/i18n.js', '/static/i18n-data.js'):
            status, ctype, raw = http("GET", self.base + path)
            self.assertEqual(status, 200, path)
            self.assertIn('javascript', ctype)
            self.assertGreater(len(raw), 1000)
        status, _ct, raw = http("GET", self.base + "/static/i18n-data.js")
        js = raw.decode('utf-8')
        self.assertIn('window.FCR_I18N_DATA', js)
        payload = json.loads(js.split('window.FCR_I18N_DATA = ', 1)[1].rstrip().rstrip(';'))
        self.assertEqual(set(payload['strings']), {'zh-TW', 'en', 'ja', 'ar', 'fr', 'ru', 'es'})
        self.assertEqual(set(payload['blocks']), {'zh-TW', 'en', 'ja', 'ar', 'fr', 'ru', 'es'})
        for lang in ('zh-TW', 'en', 'ja', 'ar', 'fr', 'ru', 'es'):
            self.assertEqual(len(payload['blocks'][lang]), 13, lang)
            self.assertNotIn('[[', ''.join(payload['blocks'][lang].values()), lang)

    def test_ui_language_api_and_persistence(self):
        status, st = get_json(self.base + "/api/state")
        self.assertEqual(status, 200)
        self.assertEqual(st.get("ui_language"), "zh-CN")

        for lang in ("zh-TW", "en", "ja", "ar", "fr", "ru", "es"):
            status, res = post_json(self.base + "/api/language", {"language": lang})
            self.assertEqual(status, 200, (lang, res))
            self.assertEqual(res, {"ok": True, "ui_language": lang})
            status, st = get_json(self.base + "/api/state")
            self.assertEqual(st["ui_language"], lang)

        # 别名与读写同一状态
        status, res = post_json(self.base + "/api/language", {"language": "zh-Hant"})
        self.assertEqual(status, 200)
        self.assertEqual(res["ui_language"], "zh-TW")
        status, res = post_json(self.base + "/api/language", {"lang": "en-US"})
        self.assertEqual(status, 200)
        self.assertEqual(res["ui_language"], "en")

        # 非法值拒绝且不改变当前值
        status, res = post_json(self.base + "/api/language", {"language": "de-DE"})
        self.assertEqual(status, 400)
        self.assertIn("不支持的界面语言", res.get("error", ""))
        status, st = get_json(self.base + "/api/state")
        self.assertEqual(st["ui_language"], "en")

        # 持久化到 library.json
        lib = self.proj / "out" / "library" / "library.json"
        self.assertTrue(lib.exists())
        saved = json.loads(lib.read_text(encoding="utf-8"))
        self.assertEqual(saved.get("ui_language"), "en")

        # 恢复默认，避免影响其它测试
        status, _ = post_json(self.base + "/api/language", {"language": "zh-CN"})
        self.assertEqual(status, 200)

    # ---- 启动状态 ----
    def test_initial_state(self):
        status, st = get_json(self.base + "/api/state")
        self.assertEqual(status, 200)
        for key in ("app", "file", "has_file", "settings", "presets", "active_preset", "preview_rev",
                    "has_raw_preview", "preview_size", "histogram", "stats", "density", "density_rolls",
                    "density_constants", "develop_ms", "recent",
                    "firmware", "frames", "out_dir", "examples", "scan_log", "startup_error", "project_root"):
            self.assertIn(key, st, key)
        self.assertIsNone(st["startup_error"])
        self.assertTrue(st["has_file"], st["startup_error"])
        self.assertEqual(st["file"]["name"], "demo_848.fff")
        self.assertEqual(st["file"]["width"], 2244)
        self.assertEqual(st["file"]["height"], 1683)
        self.assertEqual(st["preview_size"], [1400, 1050])
        self.assertEqual(st["active_preset"], "positive")
        self.assertEqual(len(st["presets"]), 7)
        self.assertIn("density_negative", [p["id"] for p in st["presets"]])
        self.assertFalse(st["density"]["enabled"])
        self.assertEqual(st["density_constants"], {"black": 95, "grey18": 470, "white": 685, "max": 1023})
        self.assertEqual(len(st["frames"]), 11)
        self.assertTrue(st["has_raw_preview"])
        self.assertEqual(len(st["histogram"]["l"]), 256)
        self.assertEqual(len(st["stats"]["mean8"]), 3)
        self.assertEqual(st["examples"][0]["name"], "demo_848.fff")
        if os.environ.get("FCR_FIRMWARE_DIR"):
            # 仓库不随分发哈苏固件；仅在本地提供固件目录时断言完整校验结果
            self.assertEqual(st["firmware"]["summary"]["os_revision"], "R185")
            self.assertTrue(st["firmware"]["roles_ready_848"])
        else:
            self.assertIsInstance(st["firmware"], dict)
        self.assertFalse(st["app"]["software"] == "")

    def test_preview_images(self):
        for path in ("/api/preview.jpg", "/api/raw_preview.jpg"):
            status, ctype, raw = http("GET", self.base + path)
            self.assertEqual(status, 200, path)
            self.assertIn("image/jpeg", ctype)
            self.assertTrue(raw.startswith(b"\xff\xd8"), path)
            self.assertGreater(len(raw), 5000)

    # ---- 显影 / 预设 / 自动色阶 / 重置 ----
    def test_develop_and_presets_flow(self):
        _, st = get_json(self.base + "/api/state")
        rev0 = st["preview_rev"]
        sl = st["settings"]
        ix = sl["CurrentIx"]
        corr = sl["ImageSettings"][ix]["ImageCorrection"]
        corr["Brightness"] = int(corr.get("Brightness", 0)) + 30
        # 预设判定只看签名字段（Highlight/Shadow/FilmType/USM），仅改 Brightness 仍高亮 positive
        corr["Highlight"] = [15000, 15000, 15000, 15000]
        status, st2 = post_json(self.base + "/api/develop", {"settings": sl})
        self.assertEqual(status, 200)
        self.assertEqual(st2["preview_rev"], rev0 + 1)
        self.assertEqual(st2["active_preset"], "custom")
        self.assertEqual(st2["settings"]["ImageSettings"][ix]["ImageCorrection"]["Brightness"],
                         corr["Brightness"])
        self.assertNotEqual(st2["histogram"], st["histogram"])

        status, st3 = post_json(self.base + "/api/preset", {"id": "film_look"})
        self.assertEqual(status, 200)
        self.assertEqual(st3["active_preset"], "film_look")
        status, st4 = post_json(self.base + "/api/preset", {"id": "none"})
        self.assertEqual(status, 200)
        self.assertEqual(st4["active_preset"], "none")
        status, st5 = post_json(self.base + "/api/preset", {"id": "no_such"})
        self.assertEqual(status, 400)
        self.assertIn("error", st5)

        status, st6 = post_json(self.base + "/api/auto-levels", {"low_pct": 0.5, "high_pct": 99.5})
        self.assertEqual(status, 200)
        self.assertNotEqual(st6["settings"]["ImageSettings"][0]["ImageCorrection"]["Shadow"],
                            st4["settings"]["ImageSettings"][0]["ImageCorrection"]["Shadow"])
        self.assertEqual(st6["active_preset"], "custom")

        status, st7 = post_json(self.base + "/api/reset")
        self.assertEqual(status, 200)
        self.assertEqual(st7["active_preset"], "positive")
        self.assertEqual(st7["settings"]["ImageSettings"][0]["Name"], "Scan")

        status, bad = post_json(self.base + "/api/develop", {"settings": {"ImageSettings": "bad"}})
        self.assertEqual(status, 400)
        self.assertIn("error", bad)

    # ---- 导出 ----
    def test_export_formats(self):
        out_dir = self.proj / "out"
        # JPG 8
        status, resp = post_json(self.base + "/api/export", {"format": "jpg", "bits": 16, "quality": 88})
        self.assertEqual(status, 200, resp)
        r = resp["result"]
        self.assertTrue(r["ok"])
        self.assertEqual(r["bits"], 8)
        self.assertEqual(r["requested_bits"], 16)
        self.assertIsNotNone(r["note"])
        self.assertEqual((r["width"], r["height"]), (2244, 1683))
        p = Path(r["path"])
        self.assertTrue(p.exists())
        self.assertTrue(os.path.samefile(p.parent, out_dir))
        with Image.open(p) as im:
            self.assertEqual(im.format, "JPEG")
            self.assertEqual(im.size, (2244, 1683))
            self.assertIn("icc_profile", im.info)
        # PNG 8
        status, resp = post_json(self.base + "/api/export", {"format": "png", "bits": 8})
        r = resp["result"]
        self.assertEqual(r["bits"], 8)
        with Image.open(r["path"]) as im:
            self.assertEqual(im.format, "PNG")
            self.assertEqual(im.size, (2244, 1683))
        png8_size = Path(r["path"]).stat().st_size
        # PNG 16（自写编码器，每通道 16-bit）
        status, resp = post_json(self.base + "/api/export", {"format": "png", "bits": 16})
        self.assertEqual(status, 200, resp)
        r = resp["result"]
        self.assertEqual(r["bits"], 16)
        self.assertEqual(r["requested_bits"], 16)
        self.assertEqual(r["pixels"], "rgb")
        self.assertTrue(r["icc"])
        self.assertIn("16-bit", r["note"] or "")
        png16_path = Path(r["path"])
        hdr = pngio.png_header(png16_path)
        self.assertEqual(hdr["bit_depth"], 16)
        self.assertEqual(hdr["color_type"], 2)
        self.assertEqual((hdr["width"], hdr["height"]), (2244, 1683))
        self.assertGreater(png16_path.stat().st_size, png8_size)
        with Image.open(png16_path) as im:
            self.assertEqual(im.format, "PNG")
            self.assertEqual(im.size, (2244, 1683))
            self.assertIn("icc_profile", im.info)
        # TIFF 16
        status, resp = post_json(self.base + "/api/export", {"format": "tif", "bits": 16})
        self.assertEqual(status, 200, resp)
        r = resp["result"]
        self.assertEqual(r["bits"], 16)
        self.assertTrue(r["icc"])
        with Image.open(r["path"]) as im:
            self.assertEqual(im.size, (2244, 1683))
        # 自定义路径 + 不覆盖同名自动加序号
        custom = self.proj / "custom" / "my_export.tif"
        status, resp = post_json(self.base + "/api/export", {"format": "tif", "bits": 8, "path": str(custom)})
        self.assertEqual(Path(resp["result"]["path"]), custom)
        status, resp = post_json(self.base + "/api/export", {"format": "tif", "bits": 8, "path": str(custom)})
        self.assertNotEqual(Path(resp["result"]["path"]), custom)
        self.assertTrue(Path(resp["result"]["path"]).exists())
        status, bad = post_json(self.base + "/api/export", {"format": "bmp", "bits": 8})
        self.assertEqual(status, 400)

    def test_export_gray_from_bw_preset(self):
        status, _ = post_json(self.base + "/api/preset", {"id": "bw_negative"})
        self.assertEqual(status, 200)
        status, resp = post_json(self.base + "/api/export", {"format": "tif", "bits": 16})
        self.assertEqual(status, 200, resp)
        r = resp["result"]
        self.assertEqual(r["pixels"], "gray")
        self.assertFalse(r["icc"])
        with Image.open(r["path"]) as im:
            self.assertEqual(im.mode, "I;16")
        status, resp = post_json(self.base + "/api/export", {"format": "png", "bits": 16})
        self.assertEqual(status, 200, resp)
        r = resp["result"]
        self.assertEqual(r["bits"], 16)
        self.assertEqual(r["pixels"], "gray")
        self.assertFalse(r["icc"])
        hdr = pngio.png_header(r["path"])
        self.assertEqual(hdr["bit_depth"], 16)
        self.assertEqual(hdr["color_type"], 0)
        post_json(self.base + "/api/reset")

    # ---- 另存 3F ----
    def test_save_3f(self):
        _, st = get_json(self.base + "/api/state")
        sl = st["settings"]
        sl["ImageSettings"][0]["ImageCorrection"]["Gamma"] = 2.25
        post_json(self.base + "/api/develop", {"settings": sl})
        status, resp = post_json(self.base + "/api/save3f", {})
        self.assertEqual(status, 200, resp)
        saved = resp["saved"]
        p = Path(saved["path"])
        self.assertTrue(p.exists())
        self.assertTrue(os.path.samefile(p.parent, self.proj / "out"))
        self.assertEqual(p.suffix, ".fff")
        self.assertEqual(resp["file"]["name"], p.name)
        self.assertEqual(resp["file"]["metadata"]["EditedBy"].split()[0], "FlexColor")
        # 另存后的文件重新打开，Gamma 保留且像素不变
        status, resp2 = post_json(self.base + "/api/open", {"path": str(p)})
        self.assertEqual(status, 200, resp2)
        corr = resp2["settings"]["ImageSettings"][0]["ImageCorrection"]
        self.assertAlmostEqual(corr["Gamma"], 2.25, places=2)
        self.assertEqual(resp2["file"]["width"], 2244)
        # 再打开原始示例
        status, _ = post_json(self.base + "/api/open", {"path": "examples/demo_848.fff"})
        self.assertEqual(status, 200)

    def test_open_errors(self):
        status, resp = post_json(self.base + "/api/open", {"path": "Z:/definitely/missing.fff"})
        self.assertEqual(status, 404)
        self.assertIn("error", resp)
        status, resp = post_json(self.base + "/api/open", {})
        self.assertEqual(status, 400)
        junk = self.proj / "junk.fff"
        junk.write_bytes(b"XXXX not a 3f")
        status, resp = post_json(self.base + "/api/open", {"path": str(junk)})
        self.assertEqual(status, 400)

    # ---- 模拟扫描 / 固件 / 实机探测 ----
    def test_scan_simulate(self):
        status, resp = post_json(self.base + "/api/scan/simulate", {
            "frame_code": 0x7604, "subframe": 1, "dpi": 300, "scene": "chart"})
        self.assertEqual(status, 200, resp)
        scan = resp["scan"]
        self.assertTrue(scan["ok"])
        self.assertEqual(len(scan["log"]), 9)
        self.assertEqual(scan["width"], 709)  # 6cm / 2.54 * 300 = 708.66 → 709
        self.assertEqual(resp["file"]["name"], scan["name"])
        self.assertEqual(resp["file"]["metadata"]["FrameCode"], 0x7604)
        self.assertEqual(resp["scan_log"], scan["log"])
        if os.environ.get("FCR_FIRMWARE_DIR"):
            self.assertEqual(resp["firmware"]["summary"]["os_revision"], "R185")
        else:
            self.assertIsInstance(resp["firmware"], dict)
        self.assertTrue(Path(scan["path"]).exists())
        # 返回原始示例，避免影响其它测试
        post_json(self.base + "/api/open", {"path": "examples/demo_848.fff"})
        status, bad = post_json(self.base + "/api/scan/simulate", {"frame_code": 0xFFFF, "subframe": 9, "dpi": 300})
        self.assertEqual(status, 400)
        status, bad = post_json(self.base + "/api/scan/simulate", {"frame_code": 0x7604, "subframe": 1, "dpi": 50})
        self.assertEqual(status, 400)
        status, bad = post_json(self.base + "/api/scan/simulate", {"frame_code": 0x7604, "subframe": 1, "dpi": 300, "scene": "nope"})
        self.assertEqual(status, 400)

    def test_holders_presets_firmware_hardware(self):
        status, data = get_json(self.base + "/api/holders")
        self.assertEqual(status, 200)
        self.assertGreaterEqual(len(data["holders"]), 20)
        self.assertEqual(len(data["sim_frames"]), 11)
        status, data = get_json(self.base + "/api/presets")
        self.assertEqual(len(data["presets"]), 7)
        self.assertIn("density_negative", [p["id"] for p in data["presets"]])
        status, data = post_json(self.base + "/api/firmware/scan", {"dir": str(self.proj)})
        self.assertEqual(status, 200)
        self.assertFalse(data["ok"])
        status, data = post_json(self.base + "/api/firmware/scan", {})
        self.assertEqual(status, 200)
        self.assertIn("ok", data)
        status, data = post_json(self.base + "/api/hardware/probe", {})
        self.assertEqual(status, 200)
        self.assertIn("layout", data)
        self.assertEqual(data["layout"]["size"], data["layout"]["expected"])
        status, data = get_json(self.base + "/api/nope")
        self.assertEqual(status, 404)

    # ---- 前端静态一致性 ----
    def test_dom_ids_used_by_js_exist_in_html(self):
        html = (WEB / "index.html").read_text(encoding="utf-8")
        js = (WEB / "app.js").read_text(encoding="utf-8")
        html_ids = set(re.findall(r'\bid="([^"]+)"', html))
        js_ids = set(re.findall(r"\$\$?\('#([A-Za-z][A-Za-z0-9_-]*)", js))
        # app.js 运行时动态创建的元素 id（不在 index.html 中）
        dynamic_ids = {"scan-running-line"}
        missing = sorted(i for i in js_ids if i not in html_ids and i not in dynamic_ids)
        self.assertEqual(missing, [], f"app.js 引用了 index.html 中不存在的 id: {missing}")

    def test_data_bind_keys_match(self):
        html = (WEB / "index.html").read_text(encoding="utf-8")
        js = (WEB / "app.js").read_text(encoding="utf-8")
        html_binds = set(re.findall(r'data-bind="([^"]+)"', html))
        js_binds = set(re.findall(r'^\s{4}([A-Za-z]+): \{ get: \(c\)', js, re.M))
        js_binds |= set(re.findall(r"\b(cc\d+|neutral[RGB]):\s*\d+", js))
        self.assertTrue(html_binds, "index.html 应包含 data-bind 控件")
        self.assertEqual(html_binds, js_binds)
        html_vals = set(re.findall(r'data-val="([^"]+)"', html))
        self.assertEqual(html_vals, html_binds)

    def test_classic_desktop_ui_contract(self):
        html = (WEB / "index.html").read_text(encoding="utf-8")
        css = (WEB / "app.css").read_text(encoding="utf-8")
        js = (WEB / "app.js").read_text(encoding="utf-8")
        # 经典 FlexColor / Windows 7 桌面结构：Aero 标题栏 + 七项菜单栏 + 三栏工作区 + 状态栏
        self.assertIn('class="app-window', html)
        self.assertEqual(len(re.findall(r'class="menu-btn"', html)), 7)
        self.assertGreaterEqual(html.count('data-cmd="'), 30)
        self.assertEqual(html.count('class="lv-input'), 12)
        for cid in ("histogram", "hist-r", "hist-g", "hist-b", "menubar"):
            self.assertIn(f'id="{cid}"', html)
        for klass in ('class="titlebar"', 'class="statusbar"'):
            self.assertIn(klass, html)
        self.assertIn('class="canvas-wrap no-split"', html)
        for token in (".titlebar", ".menubar", ".lv-field", ".statusbar"):
            self.assertIn(token, css)
        for fn in ("switchTab", "runCommand", "applyLevelInput"):
            self.assertIn(f"function {fn}", js)
        # 旧暗色主题已淘汰
        for legacy in ("#121316", "#17181b", "#e8a35c"):
            self.assertNotIn(legacy, css + js)

    def test_toggle_and_segment_values(self):
        html = (WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn('data-toggle="ApplyUSM"', html)
        self.assertIn('data-toggle="ApplyColorNoise"', html)
        self.assertEqual(set(re.findall(r'data-tab="([^"]+)"', html)), {"tone", "curves", "color", "hsl", "density", "detail", "fx", "repair", "history", "crop", "output"})
        self.assertEqual(set(re.findall(r'data-panel="([^"]+)"', html)), {"tone", "curves", "color", "hsl", "density", "detail", "fx", "repair", "history", "crop", "output"})
        for fid in ('id="zoom-slider"', 'id="btn-hsl-target"', 'id="btn-curve-target"', 'id="btn-dust-detect"', 'id="crop-auto"', 'id="target-marker"', 'data-fx-bind="hsl.master.h"', 'data-fx-toggle="grain.enabled"'):
            self.assertIn(fid, html)
        self.assertIn('id="edit-overlay"', html)
        self.assertIn('id="repair-mode-seg"', html)
        self.assertIn('id="crop-tool-toggle"', html)
        self.assertIn('id="export-preview-box"', html)
        self.assertIn('id="batch-preview-box"', html)
        self.assertIn('id="modal-density-help"', html)
        self.assertIn("去色罩原理与依据", html)
        self.assertIn("D = log10(1 / T)", html)
        self.assertEqual(set(re.findall(r'data-format="([^"]+)"', html)), {"tif", "jpg", "png"})
        self.assertEqual(set(re.findall(r'data-bits="([^"]+)"', html)), {"8", "16"})
        self.assertEqual(set(re.findall(r'data-dpi="([^"]+)"', html)), {"950", "1200", "1600"})
        self.assertEqual(set(re.findall(r'data-scene="([^"]+)"', html)), {"demo", "procedural", "chart"})
        self.assertEqual(set(re.findall(r'data-ch="([^"]+)"', html)), {"0", "1", "2", "3"})


if __name__ == "__main__":
    unittest.main()
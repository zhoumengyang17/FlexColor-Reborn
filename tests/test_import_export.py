"""导入（上传/重存 3F/3FR 拒绝）与导出回归测试。"""
from __future__ import annotations

import json
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np

from fcr import server as SRV
from fcr import tiffio
from fcr.errors import FormatError
from fcr.threef import ScanFile

ROOT = Path(__file__).resolve().parents[1]


class ImportExportTests(unittest.TestCase):
    def test_resaved_single_ifd_3f_opens(self):
        with tempfile.TemporaryDirectory(prefix="fcr_ps3f_") as tmp:
            d = Path(tmp)
            raw = np.zeros((24, 32, 3), dtype=np.uint16)
            raw[..., 0] = np.arange(32, dtype=np.uint16)[None, :] * 100
            raw[..., 1] = np.arange(24, dtype=np.uint16)[:, None] * 150
            raw[..., 2] = 2048
            p = d / "ps_resaved.fff"
            tiffio.write_tiff(p, raw << 2, bits=16)
            with ScanFile.open(p) as doc:
                self.assertEqual((doc.width, doc.height), (32, 24))
                self.assertTrue(doc.info().get("resaved"))
                self.assertFalse(doc.info().get("has_flexcolor_tags"))
                got = doc.load_raw()
                self.assertEqual(got.shape, (24, 32, 3))
                self.assertLessEqual(int(np.abs(got.astype(np.int32) - raw.astype(np.int32)).max()), 2)
                prev = doc.preview_raw(1400)
                self.assertEqual(prev.shape, (24, 32, 3))
                self.assertTrue(any("重存" in n for n in doc.info().get("notices", [])))

    def test_3fr_is_rejected_with_explanation(self):
        with tempfile.TemporaryDirectory(prefix="fcr_3fr_") as tmp:
            p = Path(tmp) / "camera.3fr"
            p.write_bytes(b"II*\x00" + b"\x00" * 16)
            with self.assertRaises(FormatError) as cm:
                ScanFile.open(p)
            self.assertIn("3fr", str(cm.exception).lower())

    def test_tiff_without_meaningful_resolution_defaults_to_300dpi(self):
        """tifffile 未指定分辨率时写 1/1、单位=无；应回退 300 dpi，而不是 1 dpi。"""
        from fcr.tiffsource import TiffDocument
        with tempfile.TemporaryDirectory(prefix="fcr_tifdpi_") as tmp:
            p = Path(tmp) / "nores.tif"
            raw = np.full((12, 16, 3), 30000, dtype=np.uint16)
            tiffio.write_tiff(p, raw, bits=16, dpi=1.0)
            doc = TiffDocument.open(p)
            try:
                self.assertEqual(doc.dpi, 300.0)
                self.assertEqual(doc.info()["dpi"], 300.0)
            finally:
                doc.close()


class UploadExportHttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="fcr_upload_")
        cls.proj = Path(cls.tmp.name)
        (cls.proj / "assets").mkdir(parents=True, exist_ok=True)
        scene = ROOT / "assets" / "demo_scene.jpg"
        if scene.exists():
            shutil.copyfile(scene, cls.proj / "assets" / "demo_scene.jpg")
        cls.httpd = SRV.create_server("127.0.0.1", 0, project_root=cls.proj, open_demo=False)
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

    def _upload(self, name: str, data: bytes):
        url = self.base + "/api/upload?name=" + urllib.parse.quote(name)
        req = urllib.request.Request(url, data=data, method="POST",
                                     headers={"Content-Type": "application/octet-stream"})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.status, json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))

    def _post(self, path: str, body: dict):
        req = urllib.request.Request(self.base + path, data=json.dumps(body).encode("utf-8"),
                                     method="POST", headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read().decode("utf-8"))

    def test_01_upload_demo_and_export(self):
        demo = ROOT / "examples" / "demo_848.fff"
        code, st = self._upload(demo.name, demo.read_bytes())
        self.assertEqual(code, 200, st)
        self.assertEqual(st["file"]["name"], demo.name)
        self.assertEqual(st["preview_size"], [1400, 1050])
        self.assertTrue(Path(st["file"]["path"]).is_file())
        # 上传的文件位于 out/imports 下
        self.assertEqual(Path(st["file"]["path"]).parent.name, "imports")
        # 导出 8-bit JPEG，覆盖前端 showExportResult 所用的 bits 字段
        ex = self._post("/api/export", {"format": "jpg", "bits": 8, "quality": 88, "path": ""})
        self.assertTrue(ex.get("ok"))
        r = ex["result"]
        self.assertEqual(r["format"], "jpg")
        self.assertEqual(r["bits"], 8)
        self.assertEqual((r["width"], r["height"]), (2244, 1683))
        self.assertTrue(Path(r["path"]).is_file())

    def test_02_reject_bad_extension_and_bad_file(self):
        code, data = self._upload("bad.xyz", b"abc")
        self.assertEqual(code, 400)
        self.assertIn("仅支持", data.get("error", ""))
        code, data = self._upload("broken.fff", b"not a 3f")
        self.assertEqual(code, 400)
        self.assertIn("无法打开 3F", data.get("error", ""))


if __name__ == "__main__":
    unittest.main()
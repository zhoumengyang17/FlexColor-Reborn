"""3F 读写引擎测试（小尺寸快速样本）。"""
from __future__ import annotations

import struct
import tempfile
import unittest
from pathlib import Path

import numpy as np

from fcr import settings as S
from fcr.errors import FormatError
from fcr.threef import ScanFile, SourceInfo, write_3f


def make_raw(h=48, w=64, seed=7):
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    r = 2000 + 11000 * (xx / max(1, w - 1))
    g = 2500 + 9000 * (yy / max(1, h - 1))
    b = 3000 + 6000 * ((xx + yy) / max(1, w + h - 2))
    raw = np.stack([r, g, b], axis=-1)
    raw += rng.normal(0, 15, raw.shape)
    return np.clip(np.rint(raw), 0, 16383).astype(np.uint16)


class ThreeFTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="fcr_3f_")
        cls.dir = Path(cls.tmp.name)
        cls.raw = make_raw()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def _write(self, name, **kw):
        sl = kw.pop("settings_list", None) or S.new_settings_list(S.new_setting("测试扫描", S.preset_correction("positive")))
        src = kw.pop("source", SourceInfo.scanner_848(300.0, 2, 2.1, "TESTSN", "Test App"))
        p = self.dir / name
        info = write_3f(p, self.raw, sl, src, **kw)
        return p, info

    def test_roundtrip_big_endian(self):
        p, info = self._write("a.fff", metadata={"DPI": 300.0, "Scanner": "Flextight 848", "Take": 4})
        self.assertEqual(info["width"], 64)
        self.assertEqual(info["height"], 48)
        self.assertEqual(info["ifd0_entries"], 20)
        self.assertEqual(info["xml_tag_len"], 400000)
        self.assertEqual(info["binary_tag_len"], 200000)
        with ScanFile.open(p) as doc:
            got = doc.load_raw()
            # 原始像素以 gamma-2 编码存储（有损），解码后与线性 14-bit 输入误差 ≤ 2 LSB
            self.assertEqual(got.dtype, np.uint16)
            diff = np.abs(got.astype(np.int32) - self.raw.astype(np.int32))
            self.assertLessEqual(int(diff.max()), 2)
            self.assertLess(float(diff.mean()), 1.0)
            d = doc.info()
            self.assertEqual(d["width"], 64)
            self.assertEqual(d["height"], 48)
            self.assertAlmostEqual(d["dpi"], 300.0, places=2)
            self.assertEqual(d["order"], "大端 MM")
            self.assertEqual(d["raw_encoding"], "gamma2")
            self.assertEqual(d["settings_source"], "xml")
            self.assertEqual(d["settings_count"], 1)
            self.assertEqual(d["current_name"], "测试扫描")
            self.assertEqual(d["ifd_count"], 3)
            self.assertTrue(d["has_xml"] and d["has_binary"] and d["has_thumbnail"])
            self.assertEqual(d["thumbnail"], [32, 24])
            self.assertEqual(d["preview1_size"], [32, 24])
            self.assertEqual(d["metadata"]["Take"], 4)
            self.assertEqual(d["source"]["scanner_model"], 5)
            self.assertEqual(d["source"]["scanner"], "TESTSN")
            self.assertEqual(d["source"]["frame"], 2)
            self.assertEqual(d["source"]["scan_ppi"], 300)
            self.assertEqual(d["notices"], [])
            self.assertEqual(len(d["sha256_16"]), 16)
            self.assertEqual(d["preview1_size"], d["preview2_size"])
            p1 = doc.load_preview1()
            p2 = doc.load_preview2()
            self.assertEqual(p1.dtype, np.uint8)
            self.assertEqual(p1.shape[2], 3)
            self.assertEqual(p2.dtype, np.uint16)
            self.assertGreater(int(p1.max()), int(p1.min()))

    def test_roundtrip_little_endian(self):
        p, _ = self._write("b.fff", order="<")
        with ScanFile.open(p) as doc:
            self.assertEqual(doc.order, "<")
            self.assertEqual(doc.info()["order"], "小端 II")
            got = doc.load_raw()
            diff = np.abs(got.astype(np.int32) - self.raw.astype(np.int32))
            self.assertLessEqual(int(diff.max()), 2)
            p1 = doc.load_preview1()
            p2 = doc.load_preview2()
            self.assertEqual(p1.shape[0] + 0, doc.info()["preview1_size"][1])
            self.assertEqual(p2.shape[2], 3)

    def test_iptc_and_multiple_settings(self):
        iptc = b"\x1c\x02\x05\x00\x05Title\x1c\x02\x50\x00\x03abc"
        sl = S.new_settings_list(S.new_setting("A", S.preset_correction("positive")))
        sl["ImageSettings"].append(S.new_setting("B", S.preset_correction("film_look")))
        sl["CurrentIx"] = 1
        p, _ = self._write("c.fff", settings_list=sl, iptc=iptc)
        with ScanFile.open(p) as doc:
            d = doc.info()
            self.assertEqual(d["settings_count"], 2)
            self.assertEqual(d["current_name"], "B")
            self.assertEqual(d["current_index"], 1)
            self.assertEqual(doc.iptc, iptc)

    def test_legacy_binary_settings(self):
        sl = S.new_settings_list(S.new_setting("仅二进制", S.preset_correction("highkey")))
        p, _ = self._write("d.fff", settings_list=sl, binary_settings=True)
        # 破坏 XML 结束标签使其无法解析，验证回退到 0xB4C5
        data = bytearray(p.read_bytes())
        end = data.rfind(b"</plist>")
        self.assertGreater(end, 0)
        data[end:end + 8] = b"</plisX>"
        p.write_bytes(bytes(data))
        with ScanFile.open(p) as doc:
            d = doc.info()
            self.assertEqual(d["settings_source"], "binary")
            self.assertEqual(d["current_name"], "仅二进制")

    def test_invalid_file_raises(self):
        bad = self.dir / "bad.fff"
        bad.write_bytes(b"not a tiff at all")
        with self.assertRaises(FormatError):
            ScanFile.open(bad)
        missing = self.dir / "nope.fff"
        with self.assertRaises(Exception):
            ScanFile.open(missing)

    def test_truncated_raw_raises(self):
        p, _ = self._write("e.fff")
        data = p.read_bytes()
        # 截掉尾部一半（含预览/缩略图/设置），打开时应有提示或读 raw 失败
        p.write_bytes(data[: int(len(data) * 0.5)])
        try:
            with ScanFile.open(p) as doc:
                with self.assertRaises(Exception):
                    doc.load_raw()
        except FormatError:
            pass


if __name__ == "__main__":
    unittest.main()
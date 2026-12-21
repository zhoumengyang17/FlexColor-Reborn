"""自写 16-bit PNG 写出器测试（RGB / 灰度、ICC、DPI、字节级像素校验）。"""
from __future__ import annotations

import struct
import tempfile
import unittest
import zlib
from pathlib import Path

import numpy as np

from fcr import pngio


def _read_chunks(path: Path):
    data = path.read_bytes()
    if not data.startswith(pngio.PNG_SIGNATURE):
        raise AssertionError("PNG 签名错误")
    out = []
    pos = 8
    while pos < len(data):
        ln = struct.unpack(">I", data[pos:pos + 4])[0]
        tag = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + ln]
        crc = struct.unpack(">I", data[pos + 8 + ln:pos + 12 + ln])[0]
        if crc != (zlib.crc32(tag + body) & 0xFFFFFFFF):
            raise AssertionError(f"{tag!r} CRC 错误")
        out.append((tag, body))
        pos += 12 + ln
    return out


class Png16WriterTests(unittest.TestCase):
    def test_rgb_roundtrip_with_icc_and_dpi(self):
        arr = np.array([
            [[0, 257, 65535], [1000, 2000, 3000]],
            [[65535, 32768, 12345], [1, 2, 3]],
        ], dtype=np.uint16)
        with tempfile.TemporaryDirectory(prefix="fcr_png16_") as tmp:
            p = Path(tmp) / "rgb16.png"
            n = pngio.write_png16(p, arr, dpi=300.0, icc_profile=b"fake-profile")
            self.assertEqual(n, p.stat().st_size)
            hdr = pngio.png_header(p)
            self.assertEqual(hdr["bit_depth"], 16)
            self.assertEqual(hdr["color_type"], 2)
            self.assertEqual((hdr["width"], hdr["height"]), (2, 2))
            chunks = _read_chunks(p)
            tags = [t for t, _ in chunks]
            self.assertEqual(tags[0], b"IHDR")
            self.assertEqual(tags[-1], b"IEND")
            self.assertIn(b"iCCP", tags)
            self.assertIn(b"pHYs", tags)
            self.assertEqual([t for t in tags if t != b"IDAT"], [b"IHDR", b"iCCP", b"pHYs", b"IEND"])
            icc = dict(chunks)[b"iCCP"]
            self.assertTrue(icc.startswith(b"sRGB IEC61966-2.1\x00\x00"))
            phys = dict(chunks)[b"pHYs"]
            self.assertEqual(struct.unpack(">IIB", phys), (11811, 11811, 1))
            raw = zlib.decompress(b"".join(body for t, body in chunks if t == b"IDAT"))
            row_bytes = 1 + 2 * 3 * 2
            self.assertEqual(len(raw), row_bytes * 2)
            self.assertEqual(raw[0], 0)
            self.assertEqual(raw[row_bytes], 0)
            pixels = np.frombuffer(raw, dtype=np.uint8).reshape(2, row_bytes)[:, 1:]
            got = np.frombuffer(pixels.tobytes(), dtype=">u2").reshape(2, 2, 3)
            self.assertTrue(np.array_equal(got, arr))
            from PIL import Image
            with Image.open(p) as im:
                self.assertEqual(im.format, "PNG")
                self.assertEqual(im.size, (2, 2))
                self.assertEqual(im.info.get("icc_profile"), b"fake-profile")
                self.assertAlmostEqual(im.info.get("dpi", (0, 0))[0], 300.0, delta=0.1)

    def test_gray_roundtrip_and_float_clip(self):
        arr = np.array([[0.0, 257.4, 300.6], [65535.0, 70000.0, -5.0]], dtype=np.float64)
        with tempfile.TemporaryDirectory(prefix="fcr_png16_") as tmp:
            p = Path(tmp) / "gray16.png"
            pngio.write_png16(p, arr)
            hdr = pngio.png_header(p)
            self.assertEqual(hdr["bit_depth"], 16)
            self.assertEqual(hdr["color_type"], 0)
            self.assertEqual(hdr["channels"], 1)
            chunks = _read_chunks(p)
            raw = zlib.decompress(b"".join(body for t, body in chunks if t == b"IDAT"))
            row_bytes = 1 + 2 * 3
            pixels = np.frombuffer(raw, dtype=np.uint8).reshape(2, row_bytes)[:, 1:]
            got = np.frombuffer(pixels.tobytes(), dtype=">u2").reshape(2, 3)
            expect = np.array([[0, 257, 301], [65535, 65535, 0]], dtype=np.uint16)
            self.assertTrue(np.array_equal(got, expect))

    def test_invalid_shape_rejected(self):
        with tempfile.TemporaryDirectory(prefix="fcr_png16_") as tmp:
            with self.assertRaises(ValueError):
                pngio.write_png16(Path(tmp) / "bad.png", np.zeros((2, 2, 4), dtype=np.uint16))
            self.assertFalse((Path(tmp) / "bad.png").exists())


if __name__ == "__main__":
    unittest.main()
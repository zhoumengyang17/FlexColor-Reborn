"""协议 / 片夹光学码 / 固件目录校验测试。"""
from __future__ import annotations

import os
import unittest

import numpy as np

from fcr import firmware as FW
from fcr import holders as H
from fcr import protocol as P


class ProtocolTests(unittest.TestCase):
    def test_cdb_lengths_selection(self):
        self.assertEqual(P.cdb_length(0x12), 6)
        self.assertEqual(P.cdb_length(0xDF), 6)
        self.assertEqual(P.cdb_length(0x00), 6)
        self.assertEqual(P.cdb_length(0x28), 10)
        self.assertEqual(P.cdb_length(0x24), 10)
        self.assertEqual(P.cdb_length(0xD0), 6)
        self.assertEqual(P.cdb_length(0xF0), 10)
        self.assertEqual(len(P.inquiry_cdb()), 6)
        self.assertEqual(P.inquiry_cdb()[:1], b"\x12")
        self.assertEqual(P.set_window_cdb(), bytes.fromhex("24 00 00 00 00 00 00 00 44 00"))
        self.assertEqual(P.reboot_cdb(), bytes.fromhex("d0 00 00 00 00 00"))
        self.assertEqual(P.stop_cdb(), bytes.fromhex("db 00 00 00 00 00"))

    def test_read10_cdb_layout(self):
        cdb = P.read10_cdb(1, 20, 20 * 4572)
        self.assertEqual(len(cdb), 10)
        self.assertEqual(cdb[0], 0x28)
        # 字节布局：[op, 0, type, lines_hi, lines_lo, flag, len_hi, len_mid, len_lo, 0]
        self.assertEqual((cdb[1], cdb[2], cdb[3], cdb[4], cdb[5]), (0, 1, 0, 20, 0))
        self.assertEqual(int.from_bytes(cdb[6:9], "big"), 20 * 4572)
        # 公开 trace 值：READ(10) type 0、10 行、4560 B → 28 00 00 00 0A 00 00 11 D0 00
        self.assertEqual(P.read10_cdb(0, 10, 4560).hex(" "), "28 00 00 00 0a 00 00 11 d0 00")

    def test_write10_cdb_layout(self):
        cdb = P.write10_cdb(0x000005, 8)
        self.assertEqual(len(cdb), 10)
        self.assertEqual(cdb[0], 0x2A)
        self.assertEqual(int.from_bytes(cdb[2:6], "big"), 5)
        self.assertEqual(int.from_bytes(cdb[6:9], "big"), 8)

    def test_inquiry_roundtrip(self):
        raw = P.make_inquiry_response("Imacon", "Flextight 848", "R185")
        self.assertEqual(len(raw), 36)
        info = P.parse_inquiry(raw)
        self.assertEqual(info["vendor"], "Imacon")
        self.assertEqual(info["product"], "Flextight 848")
        self.assertEqual(info["revision"], "R185")
        self.assertTrue(P.looks_like_flextight(info))
        self.assertFalse(P.looks_like_flextight({"vendor": "Other", "product": "xFlextight"}))
        self.assertEqual(P.MODEL_848["model"], 5)
        self.assertEqual(P.MODEL_848["ccd_pixels"], 7992)

    def test_window_params_68_bytes(self):
        w = P.WindowParams(resolution=123456, x=10, y=20, width=2244, rows=1700, transmission=1,
                           take=3, integration=1052, ccd_pos=1, optical_pos=2, drum_pos=3, flatbed=0)
        payload = w.to_bytes()
        self.assertEqual(len(payload), P.SET_WINDOW_LEN)
        back = P.WindowParams.from_bytes(payload)
        self.assertEqual(back, w)

    def test_sense_parse(self):
        fixed = bytearray(18)
        fixed[0] = 0x70
        fixed[2] = 0x05
        fixed[12] = 0x25
        info = P.parse_sense(bytes(fixed))
        self.assertEqual(info["code"], 0x0525)
        self.assertIn("LUN", info["name"])
        desc = bytearray(18)
        desc[0] = 0x72
        desc[2] = 0x09
        desc[3] = 0x20
        self.assertEqual(P.parse_sense(bytes(desc))["code"], 0x0920)
        self.assertEqual(P.parse_sense(b"\x70\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00")["code"], 0)
        self.assertEqual(P.parse_sense(b"")["code"], 0)

    def test_mode_sense_roundtrip(self):
        mainboard = P.encode_mainboard_page(black_pixel=3, black_offset=(1, 2, 3),
                                            gain=(510, 512, 514), integration_us=4000, buffer_lines=20)
        self.assertEqual(len(mainboard), 0x19)
        dec = P.decode_mainboard_page(mainboard)
        self.assertEqual(dec["black_pixel"], 3)
        self.assertEqual(dec["black_offset"], [1, 2, 3])
        self.assertEqual(dec["gain"], [510, 512, 514])
        self.assertEqual(dec["integration_us"], 4000)
        self.assertEqual(dec["buffer_lines"], 20)
        resp = P.build_mode_sense_response([(0x20, mainboard), (0x21, bytes(0x21))])
        pages = P.parse_mode_sense(resp)
        self.assertEqual([p["page"] for p in pages], [0x20, 0x21])
        self.assertEqual(pages[0]["name"], "Mainboard")
        self.assertEqual(pages[0]["params"], mainboard.hex(" "))

    def test_take_and_line_geometry(self):
        self.assertEqual(P.find_take_value(2244), 3)
        self.assertEqual(P.find_take_value(1998), 4)
        self.assertEqual(P.find_take_value(666), 4)
        self.assertEqual(P.find_take_value(7000), 1)
        self.assertEqual(P.preview_take(), 4)
        self.assertEqual(P.line_gap(1), 12)
        self.assertEqual(P.line_gap(3), 4)
        self.assertEqual(P.line_gap(4), 3)
        self.assertEqual(P.special_pixels(4), 6)
        # 1 行 = (width + special) * 2 B * take
        self.assertEqual(P.raw_line_bytes(2244, 3), (2244 + P.special_pixels(3)) * 2 * 3)


class HolderTests(unittest.TestCase):
    def test_frame_table(self):
        f = H.get_frame(0x760A, 2)
        self.assertIsNotNone(f)
        self.assertEqual((f.width_cm, f.height_cm), (6.0, 4.5))
        self.assertEqual(len(H.sim_frames()), 11)
        tbl = H.holder_table()
        self.assertGreaterEqual(len(tbl["holders"]), 20)
        self.assertEqual(H.find_code_by_name("6x4.5").key, "760a:2")
        self.assertEqual(H.find_code_by_name("4x5").code, 0x7602)
        self.assertEqual(H.find_code_by_name("760a:2").key, "760a:2")
        self.assertEqual(H.find_code_by_name("24×36").code, 0x7601)

    def test_optical_code_roundtrip(self):
        for code in (0x760A, 0x7601, 0x7602, 0x7603, 0x7277, 0x0001):
            cells = H.code_to_cells(code)
            self.assertEqual(len(cells), 33)
            self.assertTrue(cells[0] and cells[32])
            self.assertTrue(all(not cells[i] for i in range(1, 32, 2)))
            res = H.cells_to_code(cells)
            self.assertEqual(res["result"], 0, hex(code))
            self.assertEqual(res["code"], code)

    def test_error_codes(self):
        # 全暗 → -1 空鼓
        self.assertEqual(H.cells_to_code([False] * 33)["result"], -1)
        # 校验格错（首格灭 / 奇数格亮）→ -2
        cells = H.code_to_cells(0x760A)
        cells[0] = False
        self.assertEqual(H.cells_to_code(cells)["result"], -2)
        cells = H.code_to_cells(0x760A)
        cells[1] = True
        self.assertEqual(H.cells_to_code(cells)["result"], -2)
        # 格数不对 → -2；代码为 0 → -2
        self.assertEqual(H.cells_to_code([True] * 10)["result"], -2)
        self.assertEqual(H.cells_to_code(H.code_to_cells(0))["result"], -2)

    def test_render_and_decode_with_noise(self):
        for code in (0x760A, 0x7604, 0x7602):
            line = H.render_code_line(code, total_px=1200, bar_frac=H.BAR_CM / 8.0)
            self.assertEqual(len(line), 1200)
            res = H.decode_code_line(line)
            self.assertEqual(res["result"], 0, res)
            self.assertEqual(res["code"], code)
            # 加噪声后仍应能解出原代码（或报告无法识别，但不应解成别的代码）
            rng = np.random.default_rng(1)
            noisy = np.asarray(line, dtype=np.float64) + rng.normal(0, 250.0, 1200)
            res2 = H.decode_code_line(noisy)
            self.assertIn(res2["result"], (0, -3))
            if res2["result"] == 0:
                self.assertEqual(res2["code"], code)
        # 黑线：空鼓 -1
        self.assertEqual(H.decode_code_line(np.zeros(1200))["result"], -1)

    def test_unknown_code_maps_to_error(self):
        res = H.code_result_to_frame(0x1234)
        self.assertEqual(res["result"], -3)
        self.assertEqual(H.code_result_to_frame(0x760A)["result"], 0)


class FirmwareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not os.environ.get("FCR_FIRMWARE_DIR"):
            found = FW.find_firmware_dir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            if found:
                os.environ["FCR_FIRMWARE_DIR"] = str(found)

    def _find_dir(self):
        d = os.environ.get("FCR_FIRMWARE_DIR")
        if d and os.path.isdir(d):
            return d
        local = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "firmware", "848")
        if os.path.isdir(local):
            return local
        return None

    def test_real_dir_if_available(self):
        d = self._find_dir()
        if not d:
            self.skipTest("本机未找到已解包的 848 固件目录")
        rep = FW.validate_firmware_dir(d)
        self.assertTrue(rep["ok"], rep["issues"])
        self.assertTrue(rep["roles_ready_848"])
        self.assertEqual(rep["summary"]["os_revision"], "R185")
        self.assertEqual(rep["summary"]["main_fpga_version"], 10)
        self.assertEqual(rep["summary"]["ccd_fpga_version"], 3)
        plans = FW.build_download_plan_from_dir(d)
        self.assertEqual(plans["main_fpga"]["header"]["data"], "74 7d 01 00 ad 9d 60 00")
        self.assertEqual(plans["ccd_fpga"]["header"]["data"], "0c 11 01 00 67 95 41 00")
        self.assertEqual(plans["main_fpga"]["target"], 2)
        self.assertEqual(plans["os"]["target"], 6)
        self.assertEqual(plans["ccd_fpga"]["target"], 4)
        self.assertEqual(plans["main_fpga"]["chunk_count"], 24)  # ceil(97652/4096)

    def test_xilinx_header_strip(self):
        # 构造带同步字前缀的 .bit：前导结构 + FFFFFFFF 同步字 + 比特流
        payload = bytes(range(256)) * 10  # 2560 B
        prefix = bytearray(88)
        prefix[0] = 10
        prefix[1] = 0x09
        prefix[2:10] = b"\x0f\xf0" * 4
        prefix[10:14] = b"\x00\x00\x01a"
        body = bytes(prefix) + b"\xff\xff\xff\xff" + payload
        out = FW.strip_xilinx_header(body)
        # 从同步字开始取（同步字本身属于下载 payload）
        self.assertEqual(out, b"\xff\xff\xff\xff" + payload)
        # 无同步字时原样返回
        self.assertEqual(FW.strip_xilinx_header(b"\x00" * 64), b"\x00" * 64)


if __name__ == "__main__":
    unittest.main()
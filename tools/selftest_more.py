"""扩展自测：协议、固件、片夹、校准、模拟扫描、实机结构布局。"""
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np

from fcr import firmware as FW
from fcr import holders as H
from fcr import pipeline
from fcr import protocol as P
from fcr import scanner as SC
from fcr import settings as S
from fcr import win_scsi as W
from fcr.threef import ScanFile, write_3f


def main():
    print("== protocol ==")
    assert P.cdb_length(0x12) == 6 and P.cdb_length(0x28) == 10 and P.cdb_length(0xF0) == 10
    assert P.inquiry_cdb().hex(" ") == "12 00 00 00 24 00"
    assert P.set_window_cdb() == bytes.fromhex("24 00 00 00 00 00 00 00 44 00")
    assert P.read10_cdb(1, 20, 1097576).hex(" ") == "28 00 01 00 14 00 10 bf 68 00"
    assert P.status_cdb() == bytes.fromhex("df 00 00 00 02 00")
    assert P.stop_cdb() == bytes.fromhex("db 00 00 00 00 00")
    assert P.scan_mode_cdb(1, 2, 1) == bytes.fromhex("f0 00 01 02 01 00 00 00 02 00")
    win = P.WindowParams(resolution=9500000, x=0, y=0, width=2244, rows=1692, transmission=1,
                         take=4, integration=1403, ccd_pos=10, optical_pos=20, drum_pos=30, flatbed=0)
    b = win.to_bytes()
    assert len(b) == 68 and P.WindowParams.from_bytes(b) == win
    assert int.from_bytes(b[0x0A:0x0E], "little") == 9500000 and b[0x31] == 4
    assert P.find_take_value(2244) == 3 and P.find_take_value(1500) == 4 and P.find_take_value(666) == 4
    assert P.find_take_value(9000) == 1
    inq = P.parse_inquiry(P.make_inquiry_response())
    assert inq["product"] == "Flextight 848" and P.looks_like_flextight(inq)
    assert P.parse_status(b"\x00\x00")["ready"] and not P.parse_status(b"\x00\x01")["ready"]
    sense = bytes([0x70, 0, 0x09, 0, 0, 0, 0, 10, 0, 0, 0, 0, 0x00])
    ps = P.parse_sense(sense)
    assert ps["code"] == 0x0900, ps
    assert "白校准过曝" in ps["desc"]
    pages = P.parse_mode_sense(P.build_mode_sense_response([(0x20, P.encode_mainboard_page())]))
    assert pages[0]["page"] == 0x20 and len(pages[0]["bytes"]) == 0x19
    assert P.decode_mainboard_page(P.encode_mainboard_page(integration_us=9000))["integration_us"] == 9000
    print("  protocol OK")

    print("== holders ==")
    for code in (0x7601, 0x760A, 0x7715, 0x07D3, 0x770D):
        cells = H.code_to_cells(code)
        assert len(cells) == 33 and cells[0] and cells[32] and not any(cells[i] for i in range(1, 32, 2))
        res = H.cells_to_code(cells)
        assert res["result"] == 0 and res["code"] == code, (hex(code), res)
        line = H.render_code_line(code, total_px=1600)
        dec = H.decode_code_line(line)
        assert dec["result"] == 0 and dec["code"] == code, (hex(code), dec)
    line = H.render_code_line(0x760A, total_px=1600, white=14000, dark=2000)
    rng = np.random.default_rng(1)
    noisy = np.asarray(line) + rng.normal(0, 120, len(line))
    dec = H.decode_code_line(noisy, expected_white=14000)
    assert dec["code"] == 0x760A, dec
    empty = H.decode_code_line(np.full(1200, 15000.0))
    assert empty["result"] == -1 and empty["message"] == "No holder inserted!", empty
    bad = H.cells_to_code([True] * 33)
    assert bad["result"] == -2
    unk = H.code_to_cells(0x1234)
    assert H.cells_to_code(unk)["code"] == 0x1234
    assert H.code_result_to_frame(0x1234)["result"] == -3
    assert len(H.sim_frames()) >= 8
    print("  holders OK, frames:", len(H.FRAMES))

    print("== calibration ==")
    dark = np.array([35.0, 35.0, 35.0], dtype=np.float32)
    white = np.array([17406.0, 17406.0, 17406.0], dtype=np.float32)
    gain = SC.finish_dark_and_white(dark, white)
    raw = np.full((4, 5, 3), 8700.0, dtype=np.float32)
    cal = SC.apply_calibration(raw, dark, gain)
    assert cal.dtype == np.uint16 and cal.shape == raw.shape
    assert abs(int(cal[0, 0, 0]) - (8700 - 35 + 35)) <= 2, cal[0, 0, 0]
    cal_hi = SC.apply_calibration(np.full((2, 2, 3), 30000.0), dark, gain)
    assert cal_hi.max() == 16383
    lines = np.zeros((100, 8, 3), dtype=np.uint16)
    out = SC.realign_rgb_lines(lines, take=1)
    assert out.shape == (76, 8, 3)
    print("  calibration OK")

    print("== firmware ==")
    fw_dir = FW.find_firmware_dir(ROOT)
    print("  firmware dir:", fw_dir)
    if fw_dir:
        rep = FW.validate_firmware_dir(fw_dir)
        print("  ok:", rep["ok"], "ready:", rep["roles_ready_848"], "summary:", rep["summary"])
        for it in rep["issues"]:
            print("  ISSUE:", it)
        assert rep["roles_ready_848"], rep["issues"]
        for f in rep["files"]:
            print("   ", f["role"], f["filename"], f["size"], f["ok"], f["version"], f["fields"])
        os_p = Path(fw_dir) / "oscode.bin"
        plan = FW.plan_firmware_download("os", os_p.read_bytes())
        assert plan["target"] == 6 and plan["header"]["addr"] == 5
        assert len(plan["chunks"]) == 32 and plan["payload_len"] == 131072
        main_p = Path(fw_dir) / "p3main.bit"
        pm = FW.plan_firmware_download("main_fpga", main_p.read_bytes())
        assert pm["target"] == 2 and pm["payload_len"] == 97724 - 72
        print("  main payload len:", pm["payload_len"], "header:", pm["header"]["data"])
        ccd_p = Path(fw_dir) / "p3ccd.bit"
        pc = FW.plan_firmware_download("ccd_fpga", ccd_p.read_bytes())
        assert pc["target"] == 4 and pc["payload_len"] == 69971 - 71
        print("  ccd payload len:", pc["payload_len"], "header:", pc["header"]["data"])
        assert pc["chunks"]
    print("  firmware OK")

    print("== win_scsi layout ==")
    print(" ", W.struct_layout())
    if sys.platform == "win32":
        assert W.struct_layout()["size"] == W.struct_layout()["expected"]
    print("  win_scsi OK")

    print("== simulated scan (small) ==")
    t0 = time.time()
    res = SC.simulate_scan(None, "7601:2", 950, ROOT / "out" / "_t.fff", seed=7)
    print(f"  scan {res['width']}x{res['height']} in {time.time()-t0:.2f}s size={res['size']:,} take={res['take']}")
    for e in res["log"]:
        print(f"   {e['no']:>2} {e['title']}: {e['detail'][:110]}")
    with ScanFile.open(ROOT / "out" / "_t.fff") as doc:
        info = doc.info()
        print("  open:", info["width"], info["height"], info["dpi"], info["settings_source"],
              info["source"]["scanner_model"], info["metadata"].get("FrameName"), info["metadata"].get("Take"))
        raw = doc.load_raw()
        print("  raw stats:", raw.shape, raw.dtype, int(raw.min()), int(raw.max()), float(raw.mean()))
        p1 = doc.load_preview1()
        print("  p1:", p1.shape, p1.dtype, float(p1.mean()))
        p2 = doc.load_preview2()
        print("  p2:", p2.shape, p2.dtype, int(p2.max()))
    (ROOT / "out" / "_t.fff").unlink()
    print("ALL OK")


if __name__ == "__main__":
    main()
"""Flextight 扫描仪 SCSI 命令层（以 848 / Protocol 2 为基准）。

公开资料（flexdrum docs/re/scsi-commands.md、scan-flow.md）给出的关键规则：

* ``CHWInterface::SendCommand`` 按 ``op >> 5`` 选择 CDB 长度：
  - ``op >> 5`` 为 0 或 6（opcode 0x00–0x1F、0xC0–0xDF）→ 6 字节
    ``[op, addr>>16, addr>>8, addr, len&0xFF, 0]``；
  - 其余 → 10 字节 ``[op, byte1, addr BE32, len BE24, 0]``。
* SET WINDOW（0x24）数据载荷 68 字节小端；READ(10) 的地址字段里依次是
  ``type, lines_hi, lines_lo, flag``；厂商 ``DF`` 返回 2 字节状态，``00 00`` 表示空闲。
* Sense 码 = ``(sense[2] << 8) | sense[12]``（固定格式）。
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Any

SET_WINDOW_LEN = 68
MAX_READ_LINES = 20
MAX_READ_BLOCK = 0x1F4000  # 2,048,000 B 双缓冲上限
RING_GAP_BASE = 12         # 行距 g = 12 / take

OPCODES = {
    0x00: "TEST UNIT READY", 0x12: "INQUIRY", 0x1B: "SCAN（厂商用法）",
    0x1D: "SEND DIAGNOSTIC", 0x24: "SET WINDOW", 0x28: "READ(10)", 0x2A: "WRITE(10)",
    0x3B: "WRITE BUFFER", 0x3C: "READ BUFFER", 0x4D: "LOG SENSE", 0x55: "MODE SELECT(10)",
    0x5A: "MODE SENSE(10)", 0xCF: "LED 控制", 0xD0: "重启 / 启动代码", 0xD2: "扫描键使能",
    0xD3: "读扫描键", 0xD4: "灯控制", 0xD8: "Flash 命令", 0xDB: "中止扫描",
    0xDF: "扫描仪状态 / 忙", 0xE0: "移动电机", 0xE1: "读电机位置", 0xE3: "读寄存器",
    0xE4: "写寄存器列表", 0xEE: "NVRAM 读写", 0xEF: "电机设置", 0xF0: "扫描模式",
}

SENSE_TABLE: dict[int, tuple[str, str]] = {
    0x0000: ("NO SENSE", "无错误"),
    0x0400: ("FPGA hardware error", "FPGA 硬件错误"),
    0x0401: ("Flash hardware error", "Flash 硬件错误"),
    0x0525: ("LUN not supported", "不支持的 LUN"),
    0x0800: ("Command aborted by target", "目标中止命令"),
    0x0900: ("White calibration overexposed", "白校准过曝"),
    0x0901: ("White calibration underexposed", "白校准欠曝"),
    0x0902: ("White calibration value not found", "白校准未找到有效值"),
    0x0910: ("Black calibration offset too low", "黑校准偏移过低"),
    0x0911: ("Black calibration offset too high", "黑校准偏移过高"),
    0x0912: ("Black calibration value not found", "黑校准未找到有效值"),
    0x0920: ("Buffer nearly full", "缓冲区将满"),
    0x0921: ("Downloaded code checksum error", "下载代码校验和错误"),
    0x0930: ("Feeder / switch error", "送稿器 / 开关错误"),
    0x0931: ("Feeder position error", "送稿器位置错误"),
    0x0932: ("Holder position error", "片夹位置错误"),
    0x09F0: ("User cancel", "用户取消（FlexColor 静默处理）"),
}

MODE_PAGES: dict[int, tuple[str, int]] = {
    0x20: ("Mainboard", 0x19), 0x21: ("CCD", 0x21), 0x22: ("Conf", 0x22),
    0x23: ("ExtConf", 0x23), 0x24: ("Focus", 0x24), 0x25: ("Drum", 0x25),
    0x26: ("MotorConv", 0x26), 0x27: ("ScannerStatus", 0x27), 0x28: ("Registry", 0x28),
    0x29: ("MotorTable", 0x29),
}

# 848 扫描仪的取数（take）候选与默认值
TAKES_848 = (1, 2, 3, 4)
PREVIEW_TAKE = 4
CCD_PIXELS_848 = 7992
PREVIEW_WIDTH_848 = 666


# ---------------------------------------------------------------------------
# CDB 构造
# ---------------------------------------------------------------------------

def cdb_length(opcode: int) -> int:
    return 6 if (opcode >> 5) in (0, 6) else 10


def build_cdb(opcode: int, addr: int = 0, length: int = 0, byte1: int = 0) -> bytes:
    """按 `CHWInterface::SendCommand` 规则构造 CDB。"""
    op = opcode & 0xFF
    if cdb_length(op) == 6:
        return bytes([op, (addr >> 16) & 0xFF, (addr >> 8) & 0xFF, addr & 0xFF,
                      length & 0xFF, 0])
    return bytes([
        op, byte1 & 0xFF,
        (addr >> 24) & 0xFF, (addr >> 16) & 0xFF, (addr >> 8) & 0xFF, addr & 0xFF,
        (length >> 16) & 0xFF, (length >> 8) & 0xFF, length & 0xFF, 0,
    ])


def inquiry_cdb(alloc_len: int = 36) -> bytes:
    return build_cdb(0x12, 0, alloc_len)


def tur_cdb() -> bytes:
    return build_cdb(0x00, 0, 0)


def read10_cdb(read_type: int, lines: int, byte_len: int, flag: int = 0) -> bytes:
    """READ(10)：``28 00 <type> <lines hi> <lines lo> <flag> <len24> 00``。"""
    addr = ((read_type & 0xFF) << 24) | ((lines & 0xFFFF) << 8) | (flag & 0xFF)
    return build_cdb(0x28, addr, byte_len, 0)


def write10_cdb(addr: int, byte_len: int) -> bytes:
    return build_cdb(0x2A, addr, byte_len, 0)


def set_window_cdb(stage: int = 0) -> bytes:
    cdb = build_cdb(0x24, 0, SET_WINDOW_LEN, stage)
    assert cdb == bytes.fromhex("24 00 00 00 00 00 00 00 44 00") if stage == 0 else True
    return cdb


def send_diagnostic_cdb(byte_len: int = 0) -> bytes:
    return build_cdb(0x1D, 0, byte_len, 0)


def scan_cdb(byte1: int = 0, byte_len: int = 0) -> bytes:
    return build_cdb(0x1B, 0, byte_len, byte1)


def read_buffer_cdb(addr: int, byte_len: int) -> bytes:
    return build_cdb(0x3C, addr, byte_len, 0)


def write_buffer_cdb(addr: int, byte_len: int) -> bytes:
    return build_cdb(0x3B, addr, byte_len, 0)


def log_sense_cdb(page: int = 0x30, alloc_len: int = 0x100) -> bytes:
    return build_cdb(0x4D, (page & 0x3F) << 24, alloc_len, 0)


def mode_sense10_cdb(page: int, alloc_len: int = 0x100, page_control: int = 0) -> bytes:
    return build_cdb(0x5A, (page & 0x3F) << 24, alloc_len, (page_control & 0x3) << 6)


def mode_select10_cdb(param_len: int, save: bool = False, page_format: bool = True) -> bytes:
    byte1 = (0x10 if page_format else 0) | (1 if save else 0)
    return build_cdb(0x55, 0, param_len, byte1)


# ---------------------------------------------------------------------------
# 厂商命令
# ---------------------------------------------------------------------------

def status_cdb() -> bytes:
    """DF：返回 2 字节状态（00 00 空闲）。"""
    return build_cdb(0xDF, 0, 2, 0)


def stop_cdb() -> bytes:
    """DB：中止扫描。"""
    return bytes([0xDB, 0, 0, 0, 0, 0])


def reboot_cdb() -> bytes:
    """D0：固件下载完成后重启。"""
    return bytes([0xD0, 0, 0, 0, 0, 0])


def lamp_cdb(select: int, off: bool) -> bytes:
    """D4：灯控制（ll 灯选择；oo 1=灭 0=亮）。"""
    addr = ((select & 0xFF) << 8) | (1 if off else 0)
    return build_cdb(0xD4, addr, 0, 0)


def scan_mode_cdb(h: int, mm: int, l: int, bb: int = 0) -> bytes:
    """F0 扫描模式：``F0 00 h mm l bb 00 00 02 00``，2 字节 out。"""
    return bytes([0xF0, 0, h & 0xFF, mm & 0xFF, l & 0xFF, bb & 0xFF, 0, 0, 0x02, 0])


def motor_move_cdb(position: int) -> bytes:
    return build_cdb(0xE0, position & 0xFFFFFFFF, 0, 0)


def motor_read_cdb() -> bytes:
    return build_cdb(0xE1, 0, 4, 0)


# ---------------------------------------------------------------------------
# SET WINDOW（0x24）68 字节小端载荷
# ---------------------------------------------------------------------------

@dataclass
class WindowParams:
    resolution: int = 0            # 1/10000 dpi：R = TakeOneDpi*10000/take*gearing*yScale
    x: int = 0
    y: int = 0
    width: int = 0
    rows: int = 0                  # 图像行 + 1 + 环行
    transmission: int = 1          # 0x30 透射标志
    take: int = 4                  # 0x31
    integration: int = 0           # 0x32 u32 积分时间
    ccd_pos: int = 0               # 0x36
    optical_pos: int = 0           # 0x3A
    drum_pos: int = 0              # 0x3E
    flatbed: int = 0               # 0x42（848 恒 0）

    def to_bytes(self) -> bytes:
        b = bytearray(SET_WINDOW_LEN)
        struct.pack_into("<I", b, 0x0A, self.resolution & 0xFFFFFFFF)
        struct.pack_into("<I", b, 0x0E, self.x & 0xFFFFFFFF)
        struct.pack_into("<I", b, 0x12, self.y & 0xFFFFFFFF)
        struct.pack_into("<I", b, 0x16, self.width & 0xFFFFFFFF)
        struct.pack_into("<I", b, 0x1A, self.rows & 0xFFFFFFFF)
        b[0x30] = self.transmission & 0xFF
        b[0x31] = self.take & 0xFF
        struct.pack_into("<I", b, 0x32, self.integration & 0xFFFFFFFF)
        struct.pack_into("<i", b, 0x36, int(self.ccd_pos))
        struct.pack_into("<i", b, 0x3A, int(self.optical_pos))
        struct.pack_into("<i", b, 0x3E, int(self.drum_pos))
        b[0x42] = self.flatbed & 0xFF
        return bytes(b)

    @classmethod
    def from_bytes(cls, data: bytes) -> "WindowParams":
        if len(data) < SET_WINDOW_LEN:
            raise ValueError("SET WINDOW 载荷不足 68 字节")
        return cls(
            resolution=struct.unpack_from("<I", data, 0x0A)[0],
            x=struct.unpack_from("<I", data, 0x0E)[0],
            y=struct.unpack_from("<I", data, 0x12)[0],
            width=struct.unpack_from("<I", data, 0x16)[0],
            rows=struct.unpack_from("<I", data, 0x1A)[0],
            transmission=data[0x30], take=data[0x31],
            integration=struct.unpack_from("<I", data, 0x32)[0],
            ccd_pos=struct.unpack_from("<i", data, 0x36)[0],
            optical_pos=struct.unpack_from("<i", data, 0x3A)[0],
            drum_pos=struct.unpack_from("<i", data, 0x3E)[0],
            flatbed=data[0x42],
        )


def build_set_window_payload(**kwargs: Any) -> bytes:
    return WindowParams(**kwargs).to_bytes()


def dpi_to_window_resolution(dpi: float, take: int = 1, gearing: int = 1, y_scale: float = 1.0) -> int:
    """公开公式：R = TakeOneDpi*10000/take*gearing*yScale（TakeOneDpi 即请求 dpi）。"""
    return int(round(dpi * 10000.0 / max(1, take) * gearing * y_scale))


# ---------------------------------------------------------------------------
# 状态 / INQUIRY / Sense
# ---------------------------------------------------------------------------

def parse_status(data: bytes) -> dict[str, Any]:
    raw = bytes(data[:2]).ljust(2, b"\x00")
    return {"raw": raw.hex(" "), "busy": raw != b"\x00\x00", "ready": raw == b"\x00\x00"}


def make_inquiry_response(vendor: str = "Imacon", product: str = "Flextight 848",
                          revision: str = "R185") -> bytes:
    b = bytearray(36)
    b[0] = 0x06          # 外围设备类型：扫描仪
    b[1] = 0x80          # RMB=1
    b[2] = 0x02          # SCSI-2
    b[3] = 0x02          # response data format
    b[4] = 31            # 额外长度
    b[8:16] = vendor.encode("ascii", "replace").ljust(8, b" ")[:8]
    b[16:32] = product.encode("ascii", "replace").ljust(16, b" ")[:16]
    b[32:36] = revision.encode("ascii", "replace").ljust(4, b" ")[:4]
    return bytes(b)


def parse_inquiry(data: bytes) -> dict[str, Any]:
    raw = bytes(data[:36])
    raw = raw.ljust(36, b"\x00")

    def txt(a: int, b: int) -> str:
        return raw[a:b].decode("ascii", "replace").strip()

    return {
        "peripheral_type": raw[0] & 0x1F,
        "vendor": txt(8, 16), "product": txt(16, 32), "revision": txt(32, 36),
        "vendor_raw": raw[8:16].hex(" "),
    }


def looks_like_flextight(info: dict[str, Any]) -> bool:
    v = str(info.get("vendor", ""))
    return any(v.startswith(p) for p in ("Imacon", "Hasselbl", "ColrCrsp", "LEICA"))


def parse_sense(data: bytes) -> dict[str, Any]:
    raw = bytes(data or b"")
    code = 0
    if len(raw) >= 13 and (raw[0] & 0x7F) in (0x70, 0x71, 0x72, 0x73):
        if (raw[0] & 0x7F) == 0x72:
            code = (raw[2] << 8) | raw[3]
        else:
            code = (raw[2] << 8) | raw[12]
    name, desc = SENSE_TABLE.get(code, ("Unknown sense", "未知 Sense 码"))
    return {"code": code, "code_hex": f"0x{code:04X}", "name": name, "desc": desc,
            "raw": raw.hex(" ")}


# ---------------------------------------------------------------------------
# 模式页
# ---------------------------------------------------------------------------

def parse_mode_sense(data: bytes) -> list[dict[str, Any]]:
    """解析 MODE SENSE(10) 返回的页列表（8 字节头 + 可选块描述符 + 若干页）。"""
    raw = bytes(data)
    pages: list[dict[str, Any]] = []
    if len(raw) < 8:
        return pages
    block_len = struct.unpack(">H", raw[6:8])[0]
    pos = 8 + block_len
    guard = 0
    while pos + 2 <= len(raw) and guard < 32:
        guard += 1
        page_code = raw[pos] & 0x3F
        page_len = raw[pos + 1]
        body = raw[pos + 2:pos + 2 + page_len]
        name, _expected = MODE_PAGES.get(page_code, (f"Page 0x{page_code:02X}", 0))
        pages.append({"page": page_code, "name": name, "length": page_len,
                      "params": body.hex(" "), "bytes": body})
        pos += 2 + page_len
        if page_code == 0x3F:
            break
    return pages


def build_mode_sense_response(pages: list[tuple[int, bytes]]) -> bytes:
    """构造模拟的 MODE SENSE(10) 返回（8 字节头 + 页）。"""
    body = bytearray()
    for code, params in pages:
        body.append(code & 0x3F)
        body.append(len(params))
        body.extend(params)
    total = 8 + len(body)
    header = struct.pack(">HBBBBH", total - 2, 0, 0, 0, 0, 0)
    return header + bytes(body)


def build_mode_select_payload(page_code: int, params: bytes) -> bytes:
    body = bytes([page_code & 0x3F, len(params)]) + bytes(params)
    header = struct.pack(">HBBBBH", len(body), 0, 0, 0, 0, 0)
    return header + body


def decode_mainboard_page(params: bytes) -> dict[str, Any]:
    """Mainboard（0x20，长度 0x19）公开摘要里的字段：黑像素、每通道黑偏移/增益、积分时间、缓冲行数。"""
    b = bytes(params)
    if len(b) < 0x19:
        return {"error": f"Mainboard 页长度不足（{len(b)}，期望 0x19）", "hex": b.hex(" ")}
    # 字段偏移来自公开笔记的语义描述，具体切片为重建（见 COMPATIBILITY.md）
    return {
        "length": len(b),
        "black_pixel": struct.unpack_from("<H", b, 0)[0],
        "black_offset": [struct.unpack_from("<H", b, 2 + 2 * i)[0] for i in range(3)],
        "gain": [struct.unpack_from("<H", b, 8 + 2 * i)[0] for i in range(3)],
        "integration_us": struct.unpack_from("<I", b, 14)[0],
        "buffer_lines": struct.unpack_from("<H", b, 18)[0],
        "hex": b.hex(" "),
    }


def encode_mainboard_page(black_pixel: int = 0, black_offset: tuple[int, int, int] = (0, 0, 0),
                          gain: tuple[int, int, int] = (512, 512, 512),
                          integration_us: int = 4000, buffer_lines: int = 20) -> bytes:
    b = bytearray(0x19)
    struct.pack_into("<H", b, 0, black_pixel & 0xFFFF)
    for i in range(3):
        struct.pack_into("<H", b, 2 + 2 * i, black_offset[i] & 0xFFFF)
        struct.pack_into("<H", b, 8 + 2 * i, gain[i] & 0xFFFF)
    struct.pack_into("<I", b, 14, integration_us & 0xFFFFFFFF)
    struct.pack_into("<H", b, 18, buffer_lines & 0xFFFF)
    return bytes(b)


# ---------------------------------------------------------------------------
# 848 扫描参数与取数（take）
# ---------------------------------------------------------------------------

MODEL_848: dict[str, Any] = {
    "model": 5, "name": "Flextight 848", "protocol": 2, "base_model": 0,
    "ccd_type": 1, "ccd_pixel_um": 9.0, "ccd_pixels": CCD_PIXELS_848,
    "takes": TAKES_848, "default_take": PREVIEW_TAKE, "preview_width": PREVIEW_WIDTH_848,
    "max_dpi": 8000, "min_dpi": 950, "has_mirror": False, "model_has_option": 7,
    "perform_autofocus_before_white": False,
}


def find_take_value(request_width_px: int, available: tuple[int, ...] = TAKES_848) -> int:
    """选择满足 ``7992 // take >= 请求宽度`` 的最大 take（848 可用 1..4）。"""
    req = max(1, int(request_width_px))
    for take in sorted(available, reverse=True):
        if CCD_PIXELS_848 // take >= req:
            return int(take)
    return 1


def preview_take() -> int:
    """预览：满足 ``4*666/take >= 666`` 的最大 take，即 4。"""
    return 4


def special_pixels(take: int) -> int:
    """行首暗参考像素数 = 24 / take。"""
    return 24 // max(1, int(take))


def line_gap(take: int) -> int:
    """R/G/B 对齐行距 g = 12 / take。"""
    return max(1, 12 // max(1, int(take)))


def raw_line_bytes(width: int, take: int) -> int:
    return (width + special_pixels(take)) * 3 * 2


# ---------------------------------------------------------------------------
# LOG SENSE（服务记录摘要，仅展示）
# ---------------------------------------------------------------------------

def parse_log_sense(data: bytes) -> dict[str, Any]:
    raw = bytes(data)
    return {"length": len(raw), "hex": raw[:64].hex(" ") + ("…" if len(raw) > 64 else "")}
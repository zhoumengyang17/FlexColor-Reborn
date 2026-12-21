"""3F（.fff）扫描文件容器：读写 FlexColor 4.8 兼容的 TIFF/IFD 结构。

写出布局（与公开逆向资料一致）：

* 大端 ``MM`` 头；IFD0 指向私有载荷之后。
* 偏移 8 起依次为 0xB4C7 SourceInfo（u32 长度 + body）、0xC519 XML 设置
  （400000 预留）、0xB4C5 二进制设置（200000 预留）。
* IFD0 共 20 项；全分辨率 16-bit RGB 原始扫描存在单 strip 中，像素是
  **gamma-2.0 14-bit 左移 2 位**（与 FlexColor 4.8 相同，不是线性 14-bit）。
* IFD1：校正后的 8-bit RGB 预览（NewSubfileType=1），尺寸按 `CalcPreviewResize`。
* IFD2：未校正 16-bit 预览，值 = ``v14*4 + (v14>>12)``，v14 为 gamma-2 编码值。
* 0xC51A 缩略图 v3：``u16 version=3, u16 w, u16 h, RGB8``。
* IPTC 存 0x83BB / 0x8568，Photoshop IRB 8BIM 0x0404 存 0x8649。

读取端兼容大/小端、多 strip、仅有二进制设置或 XML 设置的文件，以及 FlexColor
4.8.11+ 的附加标签（只展示，不解释）。
"""

from __future__ import annotations

import hashlib
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import numpy as np

from . import pipeline, settings as S
from .errors import FormatError, UnsupportedError
from . import tiffio as T
from .settings_binary import binary_tag_payload, binary_tag_size, settings_from_binary, \
    settings_to_binary, xml_tag_payload

SCANNER_MODEL_NAMES = {5: "Flextight 848", 9: "Flextight 2848", 10: "Flextight 646",
                       11: "Flextight 343", 12: "Flextight 949", 13: "Flextight RF",
                       14: "Flextight X1", 15: "Flextight X5"}
FLEXCOLOR_MAX_LINES = 65501
DEFAULT_IPTC = bytes([0x1C, 0x02, 0x00, 0x00, 0x02, 0x00, 0x04])
SOFTWARE_APP = "FlexColor Reborn 1.0"

# gamma-2.0 存储编码（FlexColor 的 AddGamma）及其逆变换
_GAMMA2_ENCODE = np.floor(np.sqrt(np.arange(16384, dtype=np.float64) / 16383.0) * 16383.0)
_GAMMA2_ENCODE = np.clip(_GAMMA2_ENCODE, 0, 16383).astype(np.uint16)
_GAMMA2_DECODE = np.rint(np.arange(16384, dtype=np.float64) ** 2 / 16383.0)
_GAMMA2_DECODE = np.clip(_GAMMA2_DECODE, 0, 16383).astype(np.uint16)


def gamma2_encode(raw14: np.ndarray) -> np.ndarray:
    return _GAMMA2_ENCODE[np.clip(raw14, 0, 16383).astype(np.int32)]


def gamma2_decode(v14: np.ndarray) -> np.ndarray:
    return _GAMMA2_DECODE[np.clip(v14, 0, 16383).astype(np.int32)]


def expand_to16(v14: np.ndarray) -> np.ndarray:
    v = np.clip(v14, 0, 16383).astype(np.uint32)
    return ((v << 2) | (v >> 12)).astype(np.uint16)


def encode_sqrt16(lin: np.ndarray) -> np.ndarray:
    x = np.clip(lin, 0, 16383).astype(np.float64)
    return np.clip(np.rint(np.sqrt(x / 16383.0) * 65535.0), 0, 65535).astype(np.uint16)


def decode_sqrt16(v: np.ndarray) -> np.ndarray:
    t = v.astype(np.float64) / 65535.0
    return np.clip(np.rint(t * t * 16383.0), 0, 16383).astype(np.uint16)


# ---------------------------------------------------------------------------
# CSourceInfo (0xB4C7)
# ---------------------------------------------------------------------------

@dataclass
class SourceInfo:
    approved: bool = True
    device_type: int = 0          # 0 扫描仪，1 相机
    scanner_model: int = 5        # eScannerModel，848 = 5
    dark_std_dev: float = 2.0
    created: dict[str, int] = field(default_factory=S.date_dict)
    scan_ppi: int = 3200
    frame: int = 0
    flag: bool = False
    application: str = SOFTWARE_APP
    scanner: str = "SIM0000848"
    approval_level: int = 0

    @classmethod
    def scanner_848(cls, dpi: float, frame: int = 0, dark_std_dev: float = 2.0,
                    scanner: str = "SIM0000848", application: str = SOFTWARE_APP,
                    created: dict[str, int] | None = None) -> "SourceInfo":
        return cls(
            approved=True, device_type=0, scanner_model=5, dark_std_dev=float(dark_std_dev),
            created=created or S.date_dict(), scan_ppi=int(max(0, min(65535, round(dpi)))),
            frame=int(frame), flag=False, application=application, scanner=scanner,
            approval_level=0,
        )

    def encode(self, order: str = ">") -> bytes:
        """`WriteWithOffset`：u32 body 长度 + body（version 4）。"""
        b = bytearray()
        b += bytes([4, 1 if self.approved else 0])
        b += struct.pack(order + "HH", self.device_type & 0xFFFF, self.scanner_model & 0xFFFF)
        b += struct.pack(order + "I", struct.unpack(">I", struct.pack(">f", float(self.dark_std_dev)))[0])
        c = S.date_dict(zero=True)
        c.update({k: int(v) for k, v in (self.created or {}).items() if k in c})
        # CDateTime WithOffset：u32 长度，u8 版本 1，i16 年，月日时分秒，0
        b += struct.pack(order + "I", 9)
        b += bytes([1])
        b += struct.pack(order + "H", c["Year"] & 0xFFFF)
        b += bytes([c["Month"] & 0xFF, c["Day"] & 0xFF, c["Hour"] & 0xFF,
                    c["Minute"] & 0xFF, c["Second"] & 0xFF, 0])
        b += struct.pack(order + "H", int(self.scan_ppi) & 0xFFFF)
        b += struct.pack(order + "H", int(self.frame) & 0xFFFF)
        b += bytes([1 if self.flag else 0])
        for s in (self.application, self.scanner):
            raw = str(s or "").encode("utf-8", "replace").replace(b"\x00", b"")[:254]
            b += raw + b"\x00"
        b += struct.pack(order + "H", int(self.approval_level) & 0xFFFF)
        return struct.pack(order + "I", len(b)) + bytes(b)

    @classmethod
    def decode(cls, data: bytes, order: str = ">") -> "SourceInfo | None":
        try:
            if len(data) < 4:
                return None
            blen = struct.unpack(order + "I", data[:4])[0]
            body = data[4:4 + blen]
            if len(body) < blen or blen < 14:
                return None
            pos = 0

            def u8() -> int:
                nonlocal pos
                v = body[pos]
                pos += 1
                return v

            def u16() -> int:
                nonlocal pos
                v = struct.unpack(order + "H", body[pos:pos + 2])[0]
                pos += 2
                return v

            def u32() -> int:
                nonlocal pos
                v = struct.unpack(order + "I", body[pos:pos + 4])[0]
                pos += 4
                return v

            def cstr() -> str:
                nonlocal pos
                i = body.index(b"\x00", pos)
                s = body[pos:i].decode("utf-8", "replace")
                pos = i + 1
                return s

            version = u8()
            approved = u8() != 0
            device_type = u16()
            if device_type >= 0x8000:
                device_type -= 65536
            scanner_model = u16()
            if scanner_model >= 0x8000:
                scanner_model -= 65536
            dark_bits = u32()
            dark = struct.unpack(">f", struct.pack(">I", dark_bits))[0]
            dt_len = u32()
            dt_end = pos + dt_len
            u8()  # date version
            created = {"Year": u16()}
            for k in ("Month", "Day", "Hour", "Minute", "Second"):
                created[k] = u8()
            pos = dt_end
            if device_type == 1:
                n = u32()
                pos += n
            scan_ppi, frame, flag = 0, 0, False
            app, scanner, approval = "", "", (0 if approved else 1)
            if version >= 2:
                scan_ppi = u16()
                frame = u16()
                if frame >= 0x8000:
                    frame -= 65536
            if version >= 3:
                flag = u8() != 0
                app = cstr()
                scanner = cstr()
            if version >= 4:
                approval = u16()
                if approval >= 0x8000:
                    approval -= 65536
            return cls(approved=approved, device_type=device_type, scanner_model=scanner_model,
                       dark_std_dev=float(dark), created=created, scan_ppi=scan_ppi,
                       frame=frame, flag=flag, application=app, scanner=scanner,
                       approval_level=approval)
        except Exception:
            return None


# ---------------------------------------------------------------------------
# 写 3F
# ---------------------------------------------------------------------------

def _cstr_bin(s: str, limit: int = 254) -> bytes:
    return str(s or "").encode("utf-8", "replace").replace(b"\x00", b"")[:limit] + b"\x00"


def _dims_entries(order: str, w: int, h: int) -> list[dict[str, Any]]:
    """与 FlexColor Verify4Writing 一致：<16384 用 SHORT，否则 LONG。"""
    out = []
    for tag, v in ((T.T_IMAGE_WIDTH, w), (T.T_IMAGE_LENGTH, h)):
        if v < 16384:
            out.append(T.entry_shorts(tag, [v], order))
        else:
            out.append(T.entry_longs(tag, [v], order))
    return out


def _photoshop_irb(iptc: bytes, order: str) -> bytes:
    buf = bytearray(b"8BIM")
    buf += struct.pack(order + "H", 0x0404)
    buf += b"\x00\x00"
    buf += struct.pack(order + "I", len(iptc))
    buf += iptc
    if len(buf) & 1:
        buf.append(0)
    return bytes(buf)


def write_3f(path: str | Path, raw14: np.ndarray, settings_list: dict[str, Any],
             source: SourceInfo | None = None, *, preview_developer: Callable[..., np.ndarray] | None = None,
             iptc: bytes | None = None, order: str = ">", binary_settings: bool = True,
             metadata: dict[str, Any] | None = None,
             thumbnail_side: int = 300) -> dict[str, Any]:
    """把 14-bit 工作域原始扫描 + 设置写成 FlexColor 4.8 兼容的 3F 文件。

    ``raw14`` 是 FlexColor 的 gamma-2 采样工作域值（0..16383），不是显示线性值；
    文件里按规范存为 ``raw14 << 2``。如需从场景线性值生成，请先调用 :func:`gamma2_encode`。
    ``preview_developer(raw_small, setting) -> 14-bit 成片``；缺省用 pipeline 默认显影。
    返回写出摘要（供日志/UI 显示）。
    """
    raw14 = np.ascontiguousarray(raw14)
    if raw14.ndim != 3 or raw14.shape[2] != 3:
        raise ValueError("raw14 必须是 H×W×3 数组")
    if raw14.dtype != np.uint16:
        raw14 = np.clip(raw14, 0, 16383).astype(np.uint16)
    h, w = int(raw14.shape[0]), int(raw14.shape[1])
    if w <= 0 or h <= 0:
        raise ValueError("空图像")
    raw_len = w * h * 6
    if w * h * 6 > 0x7FFFFFFF or h >= FLEXCOLOR_MAX_LINES:
        raise UnsupportedError(
            f"FlexColor 4.8 无法打开该 3F：IFD0 数据 {raw_len / 2**30:.2f} GiB 或行数 {h} ≥ {FLEXCOLOR_MAX_LINES}"
            "（原版限制 2 GiB / 65501 行；BigTIFF 不在洁净室重写范围）")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    sl = S.normalize_settings_list(settings_list)
    if metadata:
        sl["FCReborn"] = metadata
    src = source or SourceInfo.scanner_848(3200.0)
    src.scan_ppi = int(src.scan_ppi) if src.scan_ppi else int(S.current_setting(sl)["ImageDescription"].get("Resolution", 300) or 300)
    cur_setting = S.current_setting(sl)

    # ---- 预览与缩略图 ----
    pw, ph = pipeline.flexcolor_preview_size(w, h)
    raw_small = pipeline.downscale_to(np.clip(raw14, 0, 16383), pw, ph)
    if preview_developer is None:
        corr14 = pipeline.develop_setting(raw_small, cur_setting)
    else:
        corr14 = np.clip(np.asarray(preview_developer(raw_small, cur_setting)), 0, 16383).astype(np.uint16)
    if corr14.shape[0] != ph or corr14.shape[1] != pw:
        corr14 = pipeline.downscale_to(corr14, pw, ph)
    preview8 = (corr14 >> 6).astype(np.uint8)
    preview16 = expand_to16(raw_small)
    side = min(thumbnail_side, 300)
    if max(pw, ph) > side:
        tw = max(1, int(round(pw * side / max(pw, ph))))
        th = max(1, int(round(ph * side / max(pw, ph))))
        thumb14 = pipeline.downscale_to(corr14, tw, th)
    else:
        tw, th, thumb14 = pw, ph, corr14
    thumb_rgb = (thumb14 >> 6).astype(np.uint8)
    thumb_blob = struct.pack(order + "HHH", 3, tw, th) + thumb_rgb.tobytes()

    # ---- 私有载荷 ----
    xml_payload = xml_tag_payload(S.settings_to_xml(sl))
    binary_payload = binary_tag_payload(sl, order) if binary_settings else None
    source_blob = src.encode(order)
    iptc = DEFAULT_IPTC if iptc is None else bytes(iptc)
    iptc_longs = iptc + b"\x00" * ((4 - len(iptc) % 4) % 4)
    photoshop = _photoshop_irb(iptc, order)

    # ---- 原始扫描像素（工作域 14-bit << 2，按文件字节序） ----
    enc = (np.clip(raw14, 0, 16383).astype(np.uint32) << 2).astype(np.uint16)
    raw_bytes = enc.astype(order + "u2").tobytes()
    del enc
    p8_bytes = preview8.tobytes()
    p16_bytes = preview16.astype(order + "u2").tobytes()

    # ---- 布局：头(8) + 私有载荷 + IFD0 + IFD1 + IFD2 + 像素 ----
    pos = 8
    source_off = pos
    pos += len(source_blob)
    xml_off = pos
    pos += len(xml_payload)
    binary_off = pos if binary_payload is not None else 0
    if binary_payload is not None:
        pos += len(binary_payload)
    ifd0_off = pos

    def ifd0_entries(raw_off: int) -> list[dict[str, Any]]:
        width_entry = T.entry_longs(T.T_IMAGE_WIDTH, [w], order)
        height_entry = T.entry_longs(T.T_IMAGE_LENGTH, [h], order)
        for e in _dims_entries(order, w, h):
            if e["tag"] == T.T_IMAGE_WIDTH:
                width_entry = e
            else:
                height_entry = e
        entries = [
            T.entry_longs(T.T_NEW_SUBFILE_TYPE, [0], order),
            width_entry, height_entry,
            T.entry_shorts(T.T_BITS_PER_SAMPLE, [16, 16, 16], order),
            T.entry_shorts(T.T_COMPRESSION, [1], order),
            T.entry_shorts(T.T_PHOTOMETRIC, [2], order),
            T.entry_longs(T.T_STRIP_OFFSETS, [raw_off], order),
            T.entry_shorts(T.T_SAMPLES_PER_PIXEL, [3], order),
            T.entry_longs(T.T_ROWS_PER_STRIP, [h], order),
            T.entry_longs(T.T_STRIP_BYTE_COUNTS, [raw_len], order),
            T.entry_rational(T.T_X_RESOLUTION, 1179648, 16384, order),
            T.entry_rational(T.T_Y_RESOLUTION, 1179648, 16384, order),
            T.entry_shorts(T.T_RESOLUTION_UNIT, [1], order),
            T.entry_raw(T.T_IPTC, 4, iptc_longs, count=len(iptc_longs) // 4),
            T.entry_raw(T.T_IPTC_KODAK, 4, iptc_longs, count=len(iptc_longs) // 4),
            T.entry_bytes(T.T_PHOTOSHOP, photoshop),
            T.entry_bytes(T.T_SOURCE_INFO, source_blob),
            T.entry_bytes(T.T_SETTINGS_XML, xml_payload),
            T.entry_bytes(T.T_THUMBNAIL_V3, thumb_blob),
        ]
        if binary_payload is not None:
            entries.append(T.entry_bytes(T.T_SETTINGS_BINARY, binary_payload))
        return entries

    def preview_entries(order_: str, preview_off: int, bits: int, byte_len: int,
                        new_subfile: int) -> list[dict[str, Any]]:
        entries = [
            T.entry_rational(T.T_X_RESOLUTION, 72, 1, order_),
            T.entry_rational(T.T_Y_RESOLUTION, 72, 1, order_),
            T.entry_shorts(T.T_RESOLUTION_UNIT, [1], order_),
            T.entry_longs(T.T_NEW_SUBFILE_TYPE, [new_subfile], order_),
            T.entry_shorts(T.T_BITS_PER_SAMPLE, [bits, bits, bits], order_),
            T.entry_shorts(T.T_COMPRESSION, [1], order_),
            T.entry_shorts(T.T_PHOTOMETRIC, [2], order_),
            T.entry_longs(T.T_STRIP_OFFSETS, [preview_off], order_),
            T.entry_shorts(T.T_SAMPLES_PER_PIXEL, [3], order_),
            T.entry_longs(T.T_ROWS_PER_STRIP, [ph], order_),
            T.entry_longs(T.T_STRIP_BYTE_COUNTS, [byte_len], order_),
        ]
        entries += _dims_entries(order_, pw, ph)
        return entries

    # 第一遍：仅用于量出各 IFD 块大小
    e0_ph = ifd0_entries(0)
    e1_ph = preview_entries(order, 0, 8, len(p8_bytes), 1)
    e2_ph = preview_entries(order, 0, 16, len(p16_bytes), 0)
    b0, b1, b2 = T.ifd_block_size(e0_ph), T.ifd_block_size(e1_ph), T.ifd_block_size(e2_ph)
    ifd1_off = ifd0_off + b0
    ifd2_off = ifd1_off + b1
    data_off = ifd2_off + b2
    raw_off = data_off
    p8_off = raw_off + len(raw_bytes)
    p16_off = p8_off + len(p8_bytes)

    block0 = T.build_ifd(ifd0_entries(raw_off), ifd0_off, ifd1_off, order)
    block1 = T.build_ifd(preview_entries(order, p8_off, 8, len(p8_bytes), 1), ifd1_off, ifd2_off, order)
    block2 = T.build_ifd(preview_entries(order, p16_off, 16, len(p16_bytes), 0), ifd2_off, 0, order)
    assert len(block0) == b0 and len(block1) == b1 and len(block2) == b2

    with open(path, "wb") as f:
        f.write(b"MM" if order == ">" else b"II")
        f.write(struct.pack(order + "HI", 42, ifd0_off))
        assert f.tell() == 8
        f.write(source_blob)
        assert f.tell() == xml_off
        f.write(xml_payload)
        if binary_payload is not None:
            assert f.tell() == binary_off
            f.write(binary_payload)
        assert f.tell() == ifd0_off
        f.write(block0)
        f.write(block1)
        f.write(block2)
        assert f.tell() == raw_off
        f.write(raw_bytes)
        f.write(p8_bytes)
        f.write(p16_bytes)

    size = path.stat().st_size
    return {
        "path": str(path), "size": size, "width": w, "height": h,
        "preview": [pw, ph], "thumbnail": [tw, th],
        "offsets": {"source": source_off, "xml": xml_off, "binary": binary_off,
                    "ifd0": ifd0_off, "ifd1": ifd1_off, "ifd2": ifd2_off,
                    "raw": raw_off, "preview8": p8_off, "preview16": p16_off},
        "xml_len": int(struct.unpack(order + "I", xml_payload[:4])[0]),
        "xml_tag_len": len(xml_payload),
        "binary_len": len(settings_to_binary(sl, order)) if binary_payload is not None else 0,
        "binary_tag_len": len(binary_payload) if binary_payload is not None else 0,
        "ifd0_entries": len(ifd0_entries(raw_off)),
        "raw_bytes": len(raw_bytes),
    }


# ---------------------------------------------------------------------------
# 读 3F
# ---------------------------------------------------------------------------

@dataclass
class ScanFile:
    path: Path
    tiff: T.TiffFile
    order: str
    width: int
    height: int
    dpi: float
    settings_list: dict[str, Any]
    settings_source: str
    source: SourceInfo
    iptc: bytes
    thumbnail: dict[str, Any] | None
    preview1_size: tuple[int, int] | None
    preview2_size: tuple[int, int] | None
    raw_encoding: str
    has_smin: bool
    notices: list[str]
    file_size: int
    resaved: bool = False
    has_flexcolor_tags: bool = True
    _raw: np.ndarray | None = field(default=None, repr=False)
    _preview1: np.ndarray | None = field(default=None, repr=False)
    _preview2: np.ndarray | None = field(default=None, repr=False)

    # ---- 打开 ----
    @classmethod
    def open(cls, path: str | Path, load_pixels: bool = False) -> "ScanFile":
        path = Path(path)
        if not path.exists():
            raise FormatError(f"文件不存在：{path}")
        if path.suffix.lower() == ".3fr":
            raise FormatError(
                "这是哈苏相机的 .3fr RAW，不是 Flextight/Imacon 扫描仪的 3F（.fff）；"
                "请改用扫描生成的 .fff 文件")
        tf = T.TiffFile.open(path)
        try:
            notices: list[str] = []
            ifd0 = tf.ifds[0]
            has_smin = ifd0.get(T.T_SMIN_SAMPLE_VALUE) is not None
            # 只校验 IFD 元数据与 strip 边界，不把整幅 1 GB 级原始像素复制进内存
            try:
                w, h, samples, bits = tf.validate_image(0)
            except (FormatError, UnsupportedError):
                raise
            if samples != 3 or bits != 16:
                raise FormatError(
                    f"不支持的 3F 像素布局：{samples} 通道 / {bits}-bit（FlexColor 扫描 3F 为 RGB 16-bit）")
            has_thumb = ifd0.get(T.T_THUMBNAIL_V3) is not None or ifd0.get(T.T_THUMBNAIL_LEGACY) is not None
            has_settings_tag = any(ifd0.get(t) is not None for t in
                                   (T.T_SETTINGS_XML, T.T_SETTINGS_BINARY, T.T_SETTINGS_LEGACY))
            # 很多工作流（例如 Photoshop + FlexColor 3F 插件）重存 3F 后会只剩 IFD0：
            # 此时没有 FlexColor 私有标签/预览，属于合法可读的 3F 变体，不再一刀切拒绝。
            resaved = not has_thumb and not has_settings_tag
            if resaved:
                notices.append(
                    "这是被 Photoshop 等软件重存的 3F：FlexColor 私有设置、缩略图与 IFD1/IFD2 预览已丢失；"
                    "已按单幅 RGB 16-bit 原始扫描打开，默认使用正片设置（可在右栏改选负片/去色罩）")

            # ---- 设置 ----
            settings_list = None
            settings_source = "default"
            xml_e = ifd0.get(T.T_SETTINGS_XML)
            if xml_e is not None and len(xml_e.raw) >= 4:
                try:
                    n = struct.unpack(tf.order + "I", xml_e.raw[:4])[0]
                    xml = xml_e.raw[4:4 + n]
                    settings_list = S.settings_from_xml(xml)
                    settings_source = "xml"
                except Exception as exc:  # 损坏的 XML 回退到二进制
                    notices.append(f"0xC519 XML 解析失败（{exc}），尝试二进制设置")
            if settings_list is None:
                bin_e = ifd0.get(T.T_SETTINGS_BINARY)
                if bin_e is not None:
                    try:
                        settings_list = settings_from_binary(bin_e.raw, tf.order)
                        settings_source = "binary"
                    except Exception as exc:
                        notices.append(f"0xB4C5 二进制设置解析失败（{exc}）")
            if settings_list is None:
                legacy_e = ifd0.get(T.T_SETTINGS_LEGACY)
                if legacy_e is not None:
                    notices.append("仅发现旧版 0xB4C0 设置；已使用默认正片设置")
                elif not resaved:
                    notices.append("文件没有设置标签；已使用默认正片设置")
                settings_list = S.new_settings_list(S.new_setting(path.stem, S.preset_correction("positive")))
                settings_source = "default"
            settings_list = S.normalize_settings_list(settings_list)

            # ---- 源信息 ----
            src = None
            si = ifd0.get(T.T_SOURCE_INFO)
            if si is not None:
                src = SourceInfo.decode(si.raw, tf.order)
            if src is None:
                src = SourceInfo.scanner_848(0.0, 0, 0.0, "", "")
                if not resaved:
                    notices.append("缺少或无法解析 0xB4C7 SourceInfo")

            # ---- 元数据 ----
            meta = settings_list.get("FCReborn") or settings_list.get("Flexdrum") or {}
            if not isinstance(meta, dict):
                meta = {}
            enc = str(meta.get("Encoding", "") or "")
            if enc == "sqrt16":
                raw_encoding = "sqrt16"
            elif resaved:
                raw_encoding = "raw16"
            else:
                raw_encoding = "gamma2"
            cur = S.current_setting(settings_list)
            desc = cur.get("ImageDescription") or {}
            dpi = 0.0
            for cand in (meta.get("DPI"), src.scan_ppi, desc.get("Resolution")):
                try:
                    if cand is not None and float(cand) > 0:
                        dpi = float(cand)
                        break
                except (TypeError, ValueError):
                    pass
            if dpi <= 0:
                xr = ifd0.get(T.T_X_RESOLUTION)
                if xr is not None:
                    dpi = xr.rational(0.0)
                    unit = ifd0.get(T.T_RESOLUTION_UNIT)
                    if unit is not None and unit.int(2) == 3:
                        dpi *= 2.54

            # ---- IPTC ----
            iptc = DEFAULT_IPTC
            e = ifd0.get(T.T_IPTC)
            if e is not None and e.raw:
                iptc = e.raw.rstrip(b"\x00") or DEFAULT_IPTC
            else:
                e = ifd0.get(T.T_PHOTOSHOP)
                if e is not None:
                    parsed = _parse_photoshop_iptc(e.raw, tf.order)
                    if parsed:
                        iptc = parsed

            # ---- 缩略图 ----
            thumb = None
            for tag, legacy in ((T.T_THUMBNAIL_V3, False), (T.T_THUMBNAIL_LEGACY, True)):
                te = ifd0.get(tag)
                if te is None:
                    continue
                parsed = _parse_thumbnail(te.raw, tf.order, legacy)
                if parsed:
                    thumb = parsed
                    break

            # ---- 预览尺寸 ----
            p1 = None
            p2 = None
            if len(tf.ifds) > 1:
                i1 = tf.ifds[1]
                if i1.get(T.T_IMAGE_WIDTH) is not None and i1.get(T.T_IMAGE_LENGTH) is not None:
                    p1 = (i1.get(T.T_IMAGE_WIDTH).int(), i1.get(T.T_IMAGE_LENGTH).int())
            if len(tf.ifds) > 2:
                i2 = tf.ifds[2]
                if i2.get(T.T_IMAGE_WIDTH) is not None and i2.get(T.T_IMAGE_LENGTH) is not None:
                    p2 = (i2.get(T.T_IMAGE_WIDTH).int(), i2.get(T.T_IMAGE_LENGTH).int())
            if p1 is None and p2 is None:
                notices.append("文件没有 IFD1/IFD2 预览")

            doc = cls(path=path, tiff=tf, order=tf.order, width=w, height=h, dpi=dpi,
                      settings_list=settings_list, settings_source=settings_source,
                      source=src, iptc=iptc, thumbnail=thumb, preview1_size=p1,
                      preview2_size=p2, raw_encoding=raw_encoding, has_smin=has_smin,
                      notices=notices, file_size=path.stat().st_size,
                      resaved=resaved, has_flexcolor_tags=has_thumb or has_settings_tag)
            if load_pixels:
                doc.load_raw()
            return doc
        except Exception:
            tf.close()
            raise

    # ---- 资源 ----
    def close(self) -> None:
        self._raw = None
        self._preview1 = None
        self._preview2 = None
        try:
            self.tiff.close()
        except Exception:
            pass

    def __enter__(self) -> "ScanFile":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    # ---- 像素 ----
    def _storage_to_work(self, arr_u16: np.ndarray) -> np.ndarray:
        """把磁盘上的 16-bit 样本转成 FlexColor 的 14-bit 工作域。

        * 经典 FlexColor 3F：样本 = ``v14 << 2``，``v14`` 已经是 gamma-2 采样域，
          直接 ``>> 2`` 即可进入显影管线；**不能**再做平方（那会把真实 3F 压暗）。
        * 0x0154 SMinSampleValue（16-bit 相机路径）：样本本身就是未移位的 14-bit。
        * Flexdrum ``sqrt16`` 编码：先还原为 14-bit 线性，再转回 gamma-2 工作域。
        """
        if self.raw_encoding == "sqrt16":
            return np.ascontiguousarray(gamma2_encode(decode_sqrt16(arr_u16)))
        if self.has_smin:
            return np.ascontiguousarray(np.clip(arr_u16, 0, 16383).astype(np.uint16))
        return np.ascontiguousarray(np.clip(arr_u16.astype(np.uint32) >> 2, 0, 16383).astype(np.uint16))

    def _decode_ifd0(self, data: bytes) -> np.ndarray:
        dt = np.dtype(self.order + "u2")
        arr = np.frombuffer(data, dtype=dt)
        need = self.width * self.height * 3
        if arr.size < need:
            raise FormatError("IFD0 像素数据不足")
        arr = arr[:need].reshape(self.height, self.width, 3)
        return self._storage_to_work(arr)

    def load_raw(self) -> np.ndarray:
        if self._raw is None:
            data = self.tiff.read_rows_raw(0, 0, self.height)
            self._raw = self._decode_ifd0(data)
        return self._raw

    def read_raw_rows(self, y0: int, y1: int) -> np.ndarray:
        """按行块读取 IFD0 并转为 14-bit 工作域（导出分块用，避免整幅常驻）。"""
        y0 = max(0, min(self.height, int(y0)))
        y1 = max(y0, min(self.height, int(y1)))
        if y1 <= y0:
            return np.empty((0, self.width, 3), dtype=np.uint16)
        data = self.tiff.read_rows_raw(0, y0, y1)
        arr = np.frombuffer(data, dtype=np.dtype(self.order + "u2"))
        need = (y1 - y0) * self.width * 3
        if arr.size < need:
            raise FormatError("IFD0 行块像素数据不足")
        return self._storage_to_work(arr[:need].reshape(y1 - y0, self.width, 3))

    def load_preview1(self) -> np.ndarray:
        """IFD1：校正后的 8-bit RGB。"""
        if self._preview1 is None:
            w, h, samples, bits, data = self.tiff.read_image(1)
            if bits != 8:
                raise FormatError("IFD1 不是 8-bit 预览")
            arr = np.frombuffer(data, dtype=np.uint8)
            need = w * h * samples
            if arr.size < need:
                raise FormatError("IFD1 像素数据不足")
            arr = arr[:need].reshape(h, w, samples)
            if samples == 1:
                arr = np.repeat(arr, 3, axis=2)
            self._preview1 = np.ascontiguousarray(arr[..., :3])
        return self._preview1

    def load_preview2(self) -> np.ndarray:
        """IFD2：未校正 16-bit 预览 → 14-bit 工作域（H×W×3 uint16）。"""
        if self._preview2 is None:
            w, h, samples, bits, data = self.tiff.read_image(2)
            if bits != 16:
                raise FormatError("IFD2 不是 16-bit 预览")
            arr = np.frombuffer(data, dtype=np.dtype(self.order + "u2"))
            need = w * h * samples
            if arr.size < need:
                raise FormatError("IFD2 像素数据不足")
            arr = arr[:need].reshape(h, w, samples)
            if samples == 1:
                arr = np.repeat(arr, 3, axis=2)
            self._preview2 = self._storage_to_work(arr[..., :3].astype(np.uint16))
        return self._preview2

    def _sample_ifd0_preview(self, max_side: int = 1400) -> np.ndarray:
        """从 IFD0 mmap 跨步抽样生成低内存预览（不读整幅像素）。"""
        info = self.tiff.image_info(0)
        w, h, samples, bits = info["width"], info["height"], info["samples"], info["bits"]
        if w <= max_side and h <= max_side:
            if samples == 3 and bits == 16:
                return self.load_raw().copy()
            raise FormatError("不支持的 3F 像素布局（预览仅支持 RGB 16-bit）")
        if samples != 3 or bits != 16:
            raise FormatError("不支持的 3F 像素布局（预览仅支持 RGB 16-bit）")
        step = max(1, int(np.ceil(max(w, h) / float(max_side))))
        xs = np.arange(step // 2, w, step, dtype=np.int64)
        ys = np.arange(step // 2, h, step, dtype=np.int64)
        if xs.size == 0:
            xs = np.array([0], dtype=np.int64)
        if ys.size == 0:
            ys = np.array([0], dtype=np.int64)
        out = np.empty((ys.size, xs.size, 3), dtype=np.uint16)
        dtype = np.dtype(self.order + "u2")
        offs = info["offsets"]
        cnts = info["counts"]
        rps = info["rows_per_strip"]
        row_bytes = info["row_bytes"]
        for ri, y in enumerate(ys):
            yi = int(y)
            si = min(len(offs) - 1, yi // rps)
            strip_y0 = si * rps
            strip_start = offs[si]
            strip_end = strip_start + cnts[si]
            row_off = strip_start + (yi - strip_y0) * row_bytes
            last_need = row_off + (int(xs[-1]) + 1) * 6
            if row_off < strip_start or last_need > strip_end or last_need > self.tiff.size:
                raise FormatError("IFD0 跨步预览采样越界")
            view = np.ndarray(shape=(xs.size, 3), dtype=dtype, buffer=self.tiff.data,
                              offset=row_off + int(xs[0]) * 6,
                              strides=(step * 6, 2))
            out[ri, :, :] = view
        return self._storage_to_work(out)

    def sample_raw_preview(self, max_side: int = 1400) -> np.ndarray:
        """低内存预览：IFD2 分辨率够用则优先；否则从 IFD0 安全跨步抽样，IFD2 兜底。"""
        preview2 = None
        if self.preview2_size is not None:
            try:
                preview2 = self.load_preview2()
                if max(preview2.shape[0], preview2.shape[1]) >= max(700, int(max_side * 0.5)):
                    if max(preview2.shape[0], preview2.shape[1]) > max_side:
                        preview2 = pipeline.downscale_max_side(preview2, max_side)
                    return preview2
            except Exception:
                preview2 = None
        try:
            return self._sample_ifd0_preview(max_side)
        except Exception:
            if preview2 is not None:
                return preview2
            if self.preview2_size is not None:
                try:
                    p2 = self.load_preview2()
                    if max(p2.shape[0], p2.shape[1]) > max_side:
                        p2 = pipeline.downscale_max_side(p2, max_side)
                    return p2
                except Exception:
                    pass
            raise

    def preview_raw(self, max_side: int = 1400) -> np.ndarray:
        """交互预览用 14-bit 工作域原片。

        小图（≤1200 万像素）直接载入全幅再缩到预览尺寸，画质最好；
        大图走低内存抽样（IFD2 过小则改为抽样 IFD0，分辨率约 max_side）。
        注意：不会退回到 IFD1（IFD1 是已校正的成片预览，二次套用校正会错误叠加）。
        """
        if self.width * self.height <= 12_000_000:
            try:
                raw = self.load_raw()
                return pipeline.downscale_max_side(raw, max_side)
            except Exception:
                pass
        return self.sample_raw_preview(max_side=max_side)

    # ---- 信息 ----
    def tags_info(self) -> list[dict[str, Any]]:
        ifd0 = self.tiff.ifds[0]
        out = []
        for tag in sorted(ifd0.entries):
            e = ifd0.entries[tag]
            out.append({
                "tag": tag, "tag_hex": f"0x{tag:04X}",
                "name": T.TAG_NAMES.get(tag, "Unknown"),
                "type": e.type_name, "count": e.count, "size": len(e.raw),
                "note": T.TAG_NOTES.get(tag, ""),
            })
        return out

    def info(self) -> dict[str, Any]:
        cur = S.current_setting(self.settings_list)
        meta = self.settings_list.get("FCReborn") or self.settings_list.get("Flexdrum") or {}
        if not isinstance(meta, dict):
            meta = {}
        return {
            "name": self.path.name, "path": str(self.path), "file_size": self.file_size,
            "width": self.width, "height": self.height, "dpi": round(self.dpi, 2),
            "order": "大端 MM" if self.order == ">" else "小端 II",
            "ifd_count": len(self.tiff.ifds),
            "preview1_size": list(self.preview1_size) if self.preview1_size else None,
            "preview2_size": list(self.preview2_size) if self.preview2_size else None,
            "settings_source": self.settings_source,
            "settings_count": len(self.settings_list["ImageSettings"]),
            "current_name": cur.get("Name", ""),
            "current_index": int(self.settings_list.get("CurrentIx", 0)),
            "has_xml": self.tiff.ifds[0].get(T.T_SETTINGS_XML) is not None,
            "has_binary": self.tiff.ifds[0].get(T.T_SETTINGS_BINARY) is not None,
            "has_thumbnail": self.thumbnail is not None,
            "thumbnail": ([self.thumbnail["w"], self.thumbnail["h"]] if self.thumbnail else None),
            "raw_encoding": self.raw_encoding,
            "resaved": self.resaved,
            "has_flexcolor_tags": self.has_flexcolor_tags,
            "tags": self.tags_info(),
            "tag_count": len(self.tiff.ifds[0].entries),
            "source": {
                "approved": self.source.approved, "device_type": self.source.device_type,
                "scanner_model": self.source.scanner_model,
                "scanner_name": SCANNER_MODEL_NAMES.get(self.source.scanner_model,
                                                          f"Model {self.source.scanner_model}"),
                "dark_std_dev": round(self.source.dark_std_dev, 3),
                "scan_ppi": self.source.scan_ppi, "frame": self.source.frame,
                "application": self.source.application, "scanner": self.source.scanner,
                "created": self.source.created,
            },
            "metadata": meta,
            "description": cur.get("ImageDescription") or {},
            "notices": list(self.notices),
            "sha256_16": self._sha256_16(),
        }

    def _sha256_16(self) -> str:
        h = hashlib.sha256()
        try:
            size = self.file_size
            with open(self.path, "rb") as f:
                h.update(struct.pack(">Q", int(size)))
                if size <= 32 * 1024 * 1024:
                    while True:
                        chunk = f.read(1 << 20)
                        if not chunk:
                            break
                        h.update(chunk)
                else:
                    # 大 3F 只对头/中/尾各 4 MiB 做抽样指纹，避免打开时同步读完整 1 GB 文件
                    span = 4 * 1024 * 1024
                    for pos in (0, max(0, size // 2 - span // 2), max(0, size - span)):
                        f.seek(pos)
                        h.update(f.read(span))
            return h.hexdigest()[:16]
        except OSError:
            return ""


def _parse_photoshop_iptc(raw: bytes, order: str) -> bytes | None:
    pos = 0
    while pos + 12 <= len(raw):
        if raw[pos:pos + 4] != b"8BIM":
            nxt = raw.find(b"8BIM", pos + 1)
            if nxt < 0:
                return None
            pos = nxt
            continue
        res_id = struct.unpack(order + "H", raw[pos + 4:pos + 6])[0]
        name_len = raw[pos + 6]
        name_total = 1 + name_len
        if name_total & 1:
            name_total += 1
        size_pos = pos + 6 + name_total
        if size_pos + 4 > len(raw):
            return None
        size = struct.unpack(order + "I", raw[size_pos:size_pos + 4])[0]
        data = raw[size_pos + 4:size_pos + 4 + size]
        if res_id == 0x0404:
            return data or None
        pos = size_pos + 4 + size + (size & 1)
    return None


def _parse_thumbnail(raw: bytes, order: str, legacy: bool) -> dict[str, Any] | None:
    if len(raw) < 6:
        return None
    for start in ([0, 20] if legacy else [0]):
        if len(raw) < start + 6:
            continue
        try:
            version, w, h = struct.unpack(order + "HHH", raw[start:start + 6])
        except struct.error:
            continue
        if not (1 <= w <= 1024 and 1 <= h <= 1024 and version >= 1):
            continue
        need = w * h * 3
        rgb = raw[start + 6:]
        if len(rgb) < need:
            continue
        return {"version": version, "w": w, "h": h, "rgb": rgb[:need], "offset": start}
    return None
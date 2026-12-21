"""极简 baseline TIFF 6.0 读写工具（大端/小端、8/16-bit 未压缩 RGB）。

供 3F 容器与 16-bit TIFF 导出共用。刻意只实现需要的子集：
无压缩、chunky、单 strip 写出；读取时支持多 strip 与 1/3 采样。
"""

from __future__ import annotations

import datetime as _dt
import mmap
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .errors import FormatError, UnsupportedError

TYPE_SIZES = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8}
TYPE_NAMES = {
    1: "BYTE", 2: "ASCII", 3: "SHORT", 4: "LONG", 5: "RATIONAL", 6: "SBYTE",
    7: "UNDEFINED", 8: "SSHORT", 9: "SLONG", 10: "SRATIONAL", 11: "FLOAT", 12: "DOUBLE",
}

# 3F 用到的标签编号
T_NEW_SUBFILE_TYPE = 0x00FE
T_IMAGE_WIDTH = 0x0100
T_IMAGE_LENGTH = 0x0101
T_BITS_PER_SAMPLE = 0x0102
T_COMPRESSION = 0x0103
T_PHOTOMETRIC = 0x0106
T_MAKE = 0x010F
T_MODEL = 0x0110
T_STRIP_OFFSETS = 0x0111
T_ORIENTATION = 0x0112
T_SAMPLES_PER_PIXEL = 0x0115
T_ROWS_PER_STRIP = 0x0116
T_STRIP_BYTE_COUNTS = 0x0117
T_X_RESOLUTION = 0x011A
T_Y_RESOLUTION = 0x011B
T_PLANAR_CONFIG = 0x011C
T_RESOLUTION_UNIT = 0x0128
T_SOFTWARE = 0x0131
T_DATE_TIME = 0x0132
T_SMIN_SAMPLE_VALUE = 0x0154
T_IPTC = 0x83BB
T_IPTC_KODAK = 0x8568
T_PHOTOSHOP = 0x8649
T_ICC = 0x8773
T_SOURCE_INFO = 0xB4C7
T_SETTINGS_LEGACY = 0xB4C0
T_THUMBNAIL_LEGACY = 0xB4C1
T_SETTINGS_BINARY = 0xB4C5
T_SETTINGS_XML = 0xC519
T_THUMBNAIL_V3 = 0xC51A

TAG_NAMES = {
    0x00FE: "NewSubfileType", 0x0100: "ImageWidth", 0x0101: "ImageLength",
    0x0102: "BitsPerSample", 0x0103: "Compression", 0x0106: "Photometric",
    0x010F: "Make", 0x0110: "Model", 0x0111: "StripOffsets", 0x0112: "Orientation",
    0x0115: "SamplesPerPixel", 0x0116: "RowsPerStrip", 0x0117: "StripByteCounts",
    0x011A: "XResolution", 0x011B: "YResolution", 0x011C: "PlanarConfig",
    0x0128: "ResolutionUnit", 0x0131: "Software", 0x0132: "DateTime",
    0x0154: "SMinSampleValue", 0x83BB: "IPTC", 0x8568: "IPTC-Kodak", 0x8649: "Photoshop",
    0x8773: "ICCProfile", 0xB4C0: "SettingsLegacy", 0xB4C1: "ThumbnailLegacy",
    0xB4C5: "SettingsBinary", 0xB4C7: "SourceInfo", 0xC519: "SettingsXML",
    0xC51A: "ThumbnailV3", 0x8858: "Version", 0x8892: "RemovalMap", 0xB4DF: "LuminanceMap",
}

TAG_NOTES = {
    0xB4C7: "CSourceInfo v4（扫描仪型号/PPI/片夹/序列号）",
    0xC519: "设置列表 XML plist（400000 预留）",
    0xB4C5: "设置列表二进制（200000 预留，version 11）",
    0xC51A: "缩略图 v3（u16 版本 / 宽 / 高 + RGB8）",
    0xB4C0: "旧版设置（只读）",
    0xB4C1: "旧版缩略图（只读）",
    0x83BB: "IPTC-NAA",
    0x8568: "IPTC（Kodak 镜像）",
    0x8649: "Photoshop IRB 8BIM 0x0404",
    0x8773: "ICC 色彩配置",
    0x8858: "FlexColor 4.8.9 版本字段（24）",
    0x8892: "removal map（4.8.11+）",
    0xB4DF: "亮度图（4.8.11+）",
}


# ---------------------------------------------------------------------------
# 条目构造
# ---------------------------------------------------------------------------

def entry_raw(tag: int, type_id: int, raw: bytes, count: int | None = None) -> dict[str, Any]:
    size = TYPE_SIZES.get(type_id)
    if size is None:
        raise ValueError(f"未知 TIFF 类型 {type_id}")
    raw = bytes(raw)
    if count is None:
        if len(raw) % size:
            raise ValueError("条目原始长度与类型大小不整除")
        count = len(raw) // size
    return {"tag": int(tag), "type": int(type_id), "count": int(count), "raw": raw}


def entry_ascii(tag: int, s: str) -> dict[str, Any]:
    raw = s.encode("ascii", "replace") + b"\x00"
    return {"tag": int(tag), "type": 2, "count": len(raw), "raw": raw}


def entry_shorts(tag: int, vals: list[int] | tuple[int, ...], order: str = ">") -> dict[str, Any]:
    vals = list(vals)
    return {"tag": int(tag), "type": 3, "count": len(vals),
            "raw": struct.pack(order + "H" * len(vals), *[int(v) & 0xFFFF for v in vals])}


def entry_longs(tag: int, vals: list[int] | tuple[int, ...], order: str = ">") -> dict[str, Any]:
    vals = list(vals)
    return {"tag": int(tag), "type": 4, "count": len(vals),
            "raw": struct.pack(order + "I" * len(vals), *[int(v) & 0xFFFFFFFF for v in vals])}


def entry_rational(tag: int, num: int, den: int, order: str = ">") -> dict[str, Any]:
    return {"tag": int(tag), "type": 5, "count": 1,
            "raw": struct.pack(order + "II", int(num) & 0xFFFFFFFF, int(den) & 0xFFFFFFFF)}


def entry_bytes(tag: int, data: bytes) -> dict[str, Any]:
    data = bytes(data)
    return {"tag": int(tag), "type": 1, "count": len(data), "raw": data}


def build_ifd(entries: list[dict[str, Any]], base_off: int, next_off: int,
              order: str = ">") -> bytes:
    """在 base_off 处构建一个 IFD 及其随后的外部值区。返回完整字节块。"""
    items = sorted(entries, key=lambda e: e["tag"])
    header_len = 2 + 12 * len(items) + 4
    pool = bytearray()
    pool_base = base_off + header_len
    out = bytearray(struct.pack(order + "H", len(items)))
    for e in items:
        raw = bytes(e["raw"])
        total = len(raw)
        if total <= 4:
            value = raw.ljust(4, b"\x00")
        else:
            off = pool_base + len(pool)
            value = struct.pack(order + "I", off)
            pool.extend(raw)
            if len(pool) & 1:
                pool.append(0)
        out.extend(struct.pack(order + "HHI", int(e["tag"]), int(e["type"]),
                               int(e["count"])))
        out.extend(value)
    out.extend(struct.pack(order + "I", int(next_off) & 0xFFFFFFFF))
    out.extend(pool)
    return bytes(out)


def ifd_block_size(entries: list[dict[str, Any]]) -> int:
    """与 build_ifd 输出长度一致（不含外部偏移依赖，但长度只由 raw 大小决定）。"""
    total = 2 + 12 * len(entries) + 4
    for e in entries:
        raw_len = len(e["raw"])
        if raw_len > 4:
            total += raw_len + (raw_len & 1)
    return total


# ---------------------------------------------------------------------------
# 读取
# ---------------------------------------------------------------------------

@dataclass
class TiffEntry:
    tag: int
    type: int
    count: int
    raw: bytes
    order: str

    @property
    def type_name(self) -> str:
        return TYPE_NAMES.get(self.type, str(self.type))

    def ints(self) -> list[int]:
        size = TYPE_SIZES.get(self.type, 1)
        n = len(self.raw) // size
        if n == 0:
            return []
        fmt = {1: "B", 3: "H", 4: "I", 6: "b", 8: "h", 9: "i", 11: "f", 12: "d"}.get(self.type)
        if fmt is None:
            return list(self.raw)
        try:
            return list(struct.unpack(self.order + fmt * n, self.raw[:n * size]))
        except struct.error:
            return []

    def int(self, default: int = 0) -> int:
        v = self.ints()
        return int(v[0]) if v else default

    def rationals(self) -> list[tuple[int, int]]:
        if self.type not in (5, 10):
            return []
        fmt = "II" if self.type == 5 else "ii"
        n = len(self.raw) // 8
        vals = struct.unpack(self.order + fmt * n, self.raw[:n * 8])
        return [(vals[i], vals[i + 1]) for i in range(0, len(vals), 2)]

    def rational(self, default: float = 0.0) -> float:
        rs = self.rationals()
        if not rs:
            return default
        num, den = rs[0]
        return float(num) / float(den) if den else default

    def text(self) -> str:
        return self.raw.split(b"\x00", 1)[0].decode("ascii", "replace")

    def data(self) -> bytes:
        return self.raw


@dataclass
class TiffIfd:
    offset: int
    entries: dict[int, TiffEntry]
    next_offset: int

    def get(self, tag: int) -> TiffEntry | None:
        return self.entries.get(tag)


class TiffFile:
    """解析经典 TIFF（42）；BigTIFF（43）给出明确的不支持提示。"""

    def __init__(self, data: Any, order: str, ifds: list[TiffIfd], size: int, owns: bool = False):
        self.data = data
        self.order = order
        self.ifds = ifds
        self.size = size
        self._owns = owns
        self._closed = False

    @classmethod
    def open(cls, path: str | Path) -> "TiffFile":
        path = Path(path)
        with open(path, "rb") as f:
            size = path.stat().st_size
            if size < 8:
                raise FormatError("文件过短，不是 TIFF/3F")
            mm = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
        try:
            tf = cls._parse(mm, size, owns=True)
            return tf
        except Exception:
            mm.close()
            raise

    @classmethod
    def from_bytes(cls, data: bytes) -> "TiffFile":
        return cls._parse(data, len(data), owns=False)

    @classmethod
    def _parse(cls, data: Any, size: int, owns: bool) -> "TiffFile":
        if bytes(data[:2]) == b"II":
            order = "<"
        elif bytes(data[:2]) == b"MM":
            order = ">"
        else:
            raise FormatError("不是 TIFF/3F 文件（字节序标记既非 II 也非 MM）")

        def u16(off: int) -> int:
            if off < 0 or off + 2 > size:
                raise FormatError(f"TIFF 结构越界（off={off}）")
            return struct.unpack(order + "H", data[off:off + 2])[0]

        def u32(off: int) -> int:
            if off < 0 or off + 4 > size:
                raise FormatError(f"TIFF 结构越界（off={off}）")
            return struct.unpack(order + "I", data[off:off + 4])[0]

        magic = u16(2)
        if magic == 43:
            raise UnsupportedError("这是 BigTIFF（magic 43），当前洁净室实现仅支持 FlexColor 的经典 32 位 3F")
        if magic != 42:
            raise FormatError(f"TIFF magic 异常：{magic}")
        ifd_off = u32(4)
        ifds: list[TiffIfd] = []
        seen: set[int] = set()
        while ifd_off and ifd_off not in seen and len(ifds) < 16:
            seen.add(ifd_off)
            n = u16(ifd_off)
            if n > 4096:
                raise FormatError(f"IFD 条目数异常：{n}")
            entries: dict[int, TiffEntry] = {}
            pos = ifd_off + 2
            for _ in range(n):
                if pos + 12 > size:
                    raise FormatError("IFD 条目越界")
                tag, typ, count = struct.unpack(order + "HHI", data[pos:pos + 8])
                size_per = TYPE_SIZES.get(typ, 1)
                total = count * size_per
                if total > size:
                    raise FormatError(f"tag 0x{tag:04X} 的 count 异常")
                if total <= 4:
                    raw = bytes(data[pos + 8:pos + 8 + total])
                else:
                    val_off = struct.unpack(order + "I", data[pos + 8:pos + 12])[0]
                    if val_off + total > size:
                        raise FormatError(f"tag 0x{tag:04X} 的外部值区越界")
                    raw = bytes(data[val_off:val_off + total])
                if tag not in entries:
                    entries[tag] = TiffEntry(tag, typ, count, raw, order)
                pos += 12
            nxt = u32(pos)
            ifds.append(TiffIfd(ifd_off, entries, nxt))
            ifd_off = nxt
        if not ifds:
            raise FormatError("文件中没有任何 IFD")
        return cls(data, order, ifds, size, owns)

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._owns and isinstance(self.data, mmap.mmap):
            try:
                self.data.close()
            except BufferError:
                pass

    def __enter__(self) -> "TiffFile":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    # ---- 像素读取 ----

    def image_info(self, ifd_index: int) -> dict[str, Any]:
        """只读取 IFD 元数据并校验 strip 布局，不复制整幅像素。"""
        if ifd_index >= len(self.ifds):
            raise FormatError(f"缺少 IFD{ifd_index}")
        ifd = self.ifds[ifd_index]
        w_e, h_e = ifd.get(T_IMAGE_WIDTH), ifd.get(T_IMAGE_LENGTH)
        if w_e is None or h_e is None:
            raise FormatError(f"IFD{ifd_index} 缺少宽高")
        w, h = w_e.int(), h_e.int()
        if w <= 0 or h <= 0 or w * h > 500_000_000:
            raise FormatError(f"IFD{ifd_index} 宽高异常：{w}×{h}")
        comp = ifd.get(T_COMPRESSION)
        if comp is not None and comp.int(1) != 1:
            raise UnsupportedError("3F 像素压缩（非 1）不在当前支持范围")
        bits_e = ifd.get(T_BITS_PER_SAMPLE)
        bits = bits_e.int(8) if bits_e else 8
        samples_e = ifd.get(T_SAMPLES_PER_PIXEL)
        samples = samples_e.int(1) if samples_e else 1
        if samples not in (1, 3) or bits not in (8, 16):
            raise FormatError(f"IFD{ifd_index} 像素格式不支持：{samples} 通道 / {bits}-bit")
        planar = ifd.get(T_PLANAR_CONFIG)
        if planar is not None and planar.int(1) == 2:
            raise UnsupportedError("PlanarConfiguration=2 的 3F 不在支持范围")
        offs_e = ifd.get(T_STRIP_OFFSETS)
        cnts_e = ifd.get(T_STRIP_BYTE_COUNTS)
        if offs_e is None or cnts_e is None:
            raise FormatError(f"IFD{ifd_index} 缺少 StripOffsets/StripByteCounts")
        offs = offs_e.ints()
        cnts = cnts_e.ints()
        if not offs or not cnts:
            raise FormatError(f"IFD{ifd_index} 的 strip 列表为空")
        if len(cnts) == 1 and len(offs) > 1:
            cnts = cnts * len(offs)
        if len(offs) != len(cnts):
            raise FormatError(f"IFD{ifd_index} 的 strip 数量不一致")
        total = 0
        for off, cnt in zip(offs, cnts):
            if off < 0 or cnt < 0 or off + cnt > self.size:
                raise FormatError(f"IFD{ifd_index} strip 越界")
            total += cnt
        row_bytes = w * samples * (bits // 8)
        rps_e = ifd.get(T_ROWS_PER_STRIP)
        rps = rps_e.int() if rps_e is not None else h
        rps = max(1, min(h, rps))
        expected = h * row_bytes
        if total < expected:
            # 某些扫描仪/相机把 strip 截成最后一行不足，仍按实际字节判断
            raise FormatError(
                f"IFD{ifd_index} 像素数据不足：{total} B < 预期 {expected} B")
        return {"width": w, "height": h, "samples": samples, "bits": bits,
                "compression": 1, "planar": 1, "offsets": offs, "counts": cnts,
                "rows_per_strip": rps, "row_bytes": row_bytes, "total_bytes": total}

    def validate_image(self, ifd_index: int) -> tuple[int, int, int, int]:
        info = self.image_info(ifd_index)
        return info["width"], info["height"], info["samples"], info["bits"]

    def read_strips(self, ifd_index: int) -> bytes:
        ifd = self.ifds[ifd_index] if 0 <= ifd_index < len(self.ifds) else None
        if ifd is None:
            raise FormatError(f"缺少 IFD{ifd_index}")
        # 不预先读取整幅像素，避免打开大文件时产生成百上千 MB 的临时副本
        info = self.image_info(ifd_index)
        out = bytearray()
        for off, cnt in zip(info["offsets"], info["counts"]):
            out.extend(self.data[off:off + cnt])
        return bytes(out)

    def read_rows_raw(self, ifd_index: int, y0: int, y1: int) -> bytes:
        """读取第 [y0, y1) 行的未压缩原始字节（支持多 strip，保留文件字节序）。"""
        info = self.image_info(ifd_index)
        h, row_bytes = info["height"], info["row_bytes"]
        y0 = max(0, min(h, int(y0)))
        y1 = max(y0, min(h, int(y1)))
        if y1 <= y0:
            return b""
        if len(info["offsets"]) == 1:
            base = info["offsets"][0] + y0 * row_bytes
            return bytes(self.data[base:base + (y1 - y0) * row_bytes])
        rps = info["rows_per_strip"]
        out = bytearray()
        y = y0
        while y < y1:
            si = y // rps
            if si >= len(info["offsets"]):
                raise FormatError(f"IFD{ifd_index} strip 索引越界")
            strip_y0 = si * rps
            strip_y1 = min(h, strip_y0 + rps)
            seg_y1 = min(y1, strip_y1)
            local_off = info["offsets"][si] + (y - strip_y0) * row_bytes
            n = (seg_y1 - y) * row_bytes
            # 最后一块可能带填充，只按实际所需行读取
            if local_off + n > info["offsets"][si] + info["counts"][si]:
                raise FormatError(f"IFD{ifd_index} strip 越界")
            out.extend(self.data[local_off:local_off + n])
            y = seg_y1
        return bytes(out)

    def read_image(self, ifd_index: int) -> tuple[int, int, int, int, bytes]:
        """返回 (width, height, samples, bits, 原始 strip 字节)。"""
        w, h, samples, bits = self.validate_image(ifd_index)
        data = self.read_strips(ifd_index)
        return w, h, samples, bits, data


# ---------------------------------------------------------------------------
# 写出 16-bit / 8-bit TIFF（导出用）
# ---------------------------------------------------------------------------

def write_tiff(path: str | Path, arr: Any, bits: int = 16, order: str = "<",
               software: str = "FlexColor Reborn", dpi: float = 300.0,
               icc_profile: bytes | None = None) -> int:
    """写未压缩 baseline TIFF。arr: HxWx3 (RGB) 或 HxW (Gray)，uint8 / uint16。"""
    import numpy as np

    arr = np.asarray(arr)
    if arr.ndim == 2:
        h, w = arr.shape
        samples = 1
        photometric = 1
    elif arr.ndim == 3 and arr.shape[2] == 3:
        h, w, _ = arr.shape
        samples = 3
        photometric = 2
    else:
        raise ValueError("仅支持 HxW 或 HxWx3")
    if bits == 8:
        pix = np.clip(arr, 0, 255).astype(np.uint8).tobytes()
    elif bits == 16:
        pix = np.clip(arr, 0, 65535).astype(order + "u2").tobytes()
    else:
        raise ValueError("仅支持 8 或 16 bit")

    now = _dt.datetime.now().strftime("%Y:%m:%d %H:%M:%S")
    dpi_num = max(1, int(round(dpi * 1000)))
    entries = [
        entry_longs(T_NEW_SUBFILE_TYPE, [0], order),
        entry_longs(T_IMAGE_WIDTH, [w], order),
        entry_longs(T_IMAGE_LENGTH, [h], order),
        entry_shorts(T_BITS_PER_SAMPLE, [bits] * samples, order),
        entry_shorts(T_COMPRESSION, [1], order),
        entry_shorts(T_PHOTOMETRIC, [photometric], order),
        entry_longs(T_STRIP_OFFSETS, [0], order),
        entry_shorts(T_ORIENTATION, [1], order),
        entry_shorts(T_SAMPLES_PER_PIXEL, [samples], order),
        entry_longs(T_ROWS_PER_STRIP, [h], order),
        entry_longs(T_STRIP_BYTE_COUNTS, [len(pix)], order),
        entry_rational(T_X_RESOLUTION, dpi_num, 1000, order),
        entry_rational(T_Y_RESOLUTION, dpi_num, 1000, order),
        entry_shorts(T_PLANAR_CONFIG, [1], order),
        entry_shorts(T_RESOLUTION_UNIT, [2], order),
        entry_ascii(T_SOFTWARE, software),
        entry_ascii(T_DATE_TIME, now),
    ]
    if icc_profile:
        entries.append(entry_bytes(T_ICC, icc_profile))
    block_len = ifd_block_size(entries)
    strip_off = 8 + block_len
    entries = [dict(e) for e in entries]
    for e in entries:
        if e["tag"] == T_STRIP_OFFSETS:
            e.update(entry_longs(T_STRIP_OFFSETS, [strip_off], order))
    block = build_ifd(entries, 8, 0, order)
    if len(block) != block_len:
        raise AssertionError("TIFF IFD 长度计算不一致")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        f.write((b"II" if order == "<" else b"MM"))
        f.write(struct.pack(order + "HI", 42, 8))
        f.write(block)
        f.write(pix)
    return path.stat().st_size
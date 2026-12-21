"""16-bit PNG 写出工具（RGB / 灰度，单通道 16-bit，无外部依赖）。

Pillow 目前不能直接写出 16-bit RGB PNG（``Image.fromarray`` 不接受 uint16 RGB），
因此这里按 PNG 规范（ISO/IEC 15948）实现所需的最小子集：

- 真彩色 RGB（color type 2）或灰度（color type 0），bit depth 固定 16；
- 每通道按大端序写入 16-bit 样本，扫描线使用 None filter（0）；
- 可选 iCCP（嵌入 ICC）与 pHYs（DPI）；
- IDAT 使用 zlib 流式分块写出，避免整幅原始扫描线常驻内存。
"""

from __future__ import annotations

import struct
import zlib
from pathlib import Path
from typing import Any

import numpy as np

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _chunk(tag: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(tag)
    crc = zlib.crc32(data, crc) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)


def write_png16(path: str | Path, image: np.ndarray, *, dpi: float = 300.0,
                icc_profile: bytes | None = None, compress_level: int = 6) -> int:
    """写出 16-bit PNG，返回文件字节数。

    ``image`` 为 ``H×W``（灰度）或 ``H×W×3``（RGB）。float 输入按 0..65535
    取整；整数输入裁剪到 0..65535 后转 uint16。
    """
    arr = np.asarray(image)
    if arr.ndim == 2:
        h, w = arr.shape
        channels = 1
        color_type = 0
    elif arr.ndim == 3 and arr.shape[2] == 3:
        h, w, _ = arr.shape
        channels = 3
        color_type = 2
    else:
        raise ValueError("16-bit PNG 仅支持 H×W 灰度或 H×W×3 RGB 数组")
    if h <= 0 or w <= 0:
        raise ValueError("16-bit PNG 尺寸必须大于 0")
    if arr.dtype != np.uint16:
        if np.issubdtype(arr.dtype, np.floating):
            arr = np.clip(np.rint(arr.astype(np.float64, copy=False)), 0, 65535).astype(np.uint16)
        else:
            arr = np.clip(arr, 0, 65535).astype(np.uint16)
    icc = bytes(icc_profile) if icc_profile else None
    level = max(0, min(9, int(compress_level)))
    out_path = Path(path)
    tmp_path = out_path.with_name(out_path.name + ".png16tmp")
    try:
        with tmp_path.open("wb") as fh:
            fh.write(PNG_SIGNATURE)
            fh.write(_chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 16, color_type, 0, 0, 0)))
            if icc:
                # iCCP: profile name (Latin-1, 1..79) + NUL + compression method (0) + zlib(profile)
                fh.write(_chunk(b"iCCP", b"sRGB IEC61966-2.1\x00\x00" + zlib.compress(icc, 9)))
            try:
                dpi_v = float(dpi)
            except (TypeError, ValueError):
                dpi_v = 300.0
            if dpi_v > 0:
                ppm = max(1, int(round(dpi_v / 0.0254)))
                fh.write(_chunk(b"pHYs", struct.pack(">IIB", ppm, ppm, 1)))

            comp = zlib.compressobj(level)
            buf = bytearray()
            row_prefix = b"\x00"  # filter type 0 (None)
            for y in range(h):
                row = arr[y].astype(">u2", copy=False).tobytes()
                data = comp.compress(row_prefix + row)
                if data:
                    buf.extend(data)
                if len(buf) >= 1 << 20:
                    fh.write(_chunk(b"IDAT", bytes(buf)))
                    buf.clear()
            tail = comp.flush()
            if tail:
                buf.extend(tail)
            if buf:
                fh.write(_chunk(b"IDAT", bytes(buf)))
            fh.write(_chunk(b"IEND", b""))
        tmp_path.replace(out_path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return int(out_path.stat().st_size)


def png_header(path: str | Path) -> dict[str, Any]:
    """读取 PNG IHDR 关键字段（供测试与诊断使用）。"""
    with Path(path).open("rb") as fh:
        sig = fh.read(8)
        if sig != PNG_SIGNATURE:
            raise ValueError("不是 PNG 文件")
        raw_len = fh.read(4)
        if len(raw_len) < 4:
            raise ValueError("PNG 缺少 IHDR")
        length = struct.unpack(">I", raw_len)[0]
        tag = fh.read(4)
        data = fh.read(length)
    if tag != b"IHDR" or len(data) < 13:
        raise ValueError("PNG IHDR 无效")
    w, h, depth, color_type, comp, filt, interlace = struct.unpack(">IIBBBBB", data[:13])
    return {
        "width": w, "height": h, "bit_depth": depth, "color_type": color_type,
        "channels": {0: 1, 2: 3, 6: 4}.get(color_type, 0),
        "compression": comp, "filter": filt, "interlace": interlace,
    }
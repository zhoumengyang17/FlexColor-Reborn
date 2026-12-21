"""16-bit 线性 TIFF 输入（给密度域去色罩使用）。

只接受未压缩 baseline TIFF，16-bit RGB / RGBA，单平面（PlanarConfig=1）。
拒绝 8-bit TIFF / JPEG，因为去色罩需要 scene-linear 且足够位深的数据。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

from . import settings as S
from . import tiffio
from .errors import FormatError, UnsupportedError


class TiffDocument:
    """与 threef.ScanFile 对齐的最小文档接口，供 AppState 复用。"""

    is_external_tiff = True

    def __init__(self, path: str | Path, *, raw: np.ndarray, width: int, height: int,
                 dpi: float, file_size: int, notices: list[str], icc_present: bool,
                 samples: int):
        self.path = Path(path).resolve()
        self.width = int(width)
        self.height = int(height)
        self.dpi = float(dpi or 300.0)
        self.file_size = int(file_size)
        self.notices = list(notices)
        self.icc_present = bool(icc_present)
        self.samples = int(samples)
        self._raw = raw
        self.source: dict[str, Any] = {
            "scanner_name": "16-bit 线性 TIFF 输入",
            "scanner_model": 0,
            "scan_ppi": round(self.dpi, 2),
        }
        self.iptc: bytes = b""
        self.order = "<"
        self.settings_source = "tiff"
        self.settings_count = 1
        self.current_index = 0
        corr = S.new_correction(S.FILM_COLOR_NEGATIVE)
        from . import density
        cfg = density.default_density(True)
        cfg["InputSpace"] = "AdobeRGB"
        cfg["OutputSpace"] = "sRGB"
        corr["DensityCorrection"] = cfg
        self.settings_list = S.new_settings_list(S.new_setting(self.path.stem, corr))

    @classmethod
    def open(cls, path: str | Path) -> "TiffDocument":
        path = Path(path)
        tf = tiffio.TiffFile.open(path)
        try:
            if not tf.ifds:
                raise FormatError("TIFF 中没有 IFD")
            ifd = tf.ifds[0]
            # 选第一个非缩略图 IFD：通常是 IFD0
            w_e, h_e = ifd.get(tiffio.T_IMAGE_WIDTH), ifd.get(tiffio.T_IMAGE_LENGTH)
            if w_e is None or h_e is None:
                raise FormatError("TIFF 缺少宽高")
            w, h = w_e.int(), h_e.int()
            comp = ifd.get(tiffio.T_COMPRESSION)
            if comp is not None and comp.int(1) != 1:
                raise UnsupportedError("只支持未压缩 TIFF（Compression=1）；请用 MakeTiff / FlexColor 导出未压缩 16-bit TIFF")
            bits_e = ifd.get(tiffio.T_BITS_PER_SAMPLE)
            bits_list = bits_e.ints() if bits_e else [8]
            if not bits_list or any(b != 16 for b in bits_list[:3]):
                raise UnsupportedError("去色罩只接受 16-bit TIFF；8-bit TIFF / JPG 位深不足，无法可靠还原色罩")
            spp_e = ifd.get(tiffio.T_SAMPLES_PER_PIXEL)
            samples = spp_e.int(1) if spp_e else len(bits_list)
            if samples not in (3, 4):
                raise UnsupportedError("只支持 RGB / RGBA（3 或 4 采样）16-bit TIFF")
            planar = ifd.get(tiffio.T_PLANAR_CONFIG)
            if planar is not None and planar.int(1) == 2:
                raise UnsupportedError("不支持 PlanarConfig=2 的 TIFF，请导出 chunky RGB TIFF")
            photometric = ifd.get(tiffio.T_PHOTOMETRIC)
            if photometric is not None and photometric.int(2) != 2:
                raise UnsupportedError("只支持 RGB 彩色 TIFF（Photometric=2）")
            data = tf.read_strips(0)
            expected = w * h * samples * 2
            if len(data) < expected:
                raise FormatError(f"TIFF 像素数据不足：期望 {expected} 字节，实际 {len(data)}")
            dtype = np.dtype(tf.order + "u2")
            arr = np.frombuffer(data[:expected], dtype=dtype).reshape(h, w, samples)
            raw = np.ascontiguousarray(arr[..., :3].astype(np.uint16, copy=True))
            dpi = 300.0
            xres = ifd.get(tiffio.T_X_RESOLUTION)
            unit = ifd.get(tiffio.T_RESOLUTION_UNIT)
            if xres is not None:
                # tifffile 等工具在未指定分辨率时会写 XResolution=1/1、ResolutionUnit=1（无单位）；
                # 这不代表 1 dpi，按未知处理回退到 300 dpi，避免界面与导出文件写入 1 dpi。
                val = xres.rational(300.0)
                if unit is not None and unit.int(2) == 3:  # cm
                    val *= 2.54
                if val > 1.0:
                    dpi = val
            notices: list[str] = []
            if samples == 4:
                notices.append("TIFF 含 Alpha 通道，已忽略第 4 通道")
            if ifd.get(tiffio.T_ICC) is not None:
                notices.append("检测到 TIFF 内嵌 ICC；本引擎不解析任意 ICC，请手动选择对应“输入色域”")
            return cls(path, raw=raw, width=w, height=h, dpi=dpi,
                       file_size=path.stat().st_size, notices=notices,
                       icc_present=ifd.get(tiffio.T_ICC) is not None, samples=samples)
        finally:
            tf.close()

    def load_raw(self) -> np.ndarray:
        return self._raw

    def preview_raw(self, max_side: int = 1400) -> np.ndarray:
        from . import pipeline
        return pipeline.downscale_max_side(self._raw, int(max_side), max_value=65535)

    def info(self) -> dict[str, Any]:
        return {
            "kind": "tiff",
            "name": self.path.name,
            "path": str(self.path),
            "width": self.width,
            "height": self.height,
            "dpi": round(self.dpi, 2),
            "file_size": self.file_size,
            "raw_encoding": "tiff16",
            "raw_bits": 16,
            "settings_source": "tiff",
            "settings_count": 1,
            "current_index": 0,
            "preview1_size": None,
            "preview2_size": None,
            "thumbnail": None,
            "order": "little",
            "tag_count": 0,
            "tags": [],
            "sha256_16": "",
            "source": dict(self.source),
            "iptc": b"",
            "metadata": {
                "FrameName": "16-bit TIFF 输入",
                "Simulated": False,
            },
            "notices": list(self.notices) + [
                "输入 TIFF 默认按 Adobe RGB (1998) 线性解释；如来源不同请在“去色罩”面板更改输入色域。",
            ],
            "description": self.settings_list["ImageSettings"][0].get("ImageDescription", {}),
            "can_save_3f": False,
        }

    def close(self) -> None:
        self._raw = None  # type: ignore[assignment]
"""密度域 / Cineon 去色罩引擎（独立实现）。

流程依据公开理论整理（不复制任何 GPL 代码）：

1. 输入必须是 scene-linear 的线性透射率数据（3F 的线性 14-bit 或 16-bit TIFF）；
2. 透射率转密度：``D = -log10(max(T, eps))``；
3. 每个通道用片基 Dmin 与高光 Dmax 对齐到 Cineon 锚点 95/1023 和 685/1023；
4. 输出 Cineon Film Log，再经显示变换（sRGB / Rec.709）或 LogC3 / Cineon 中间片输出；
5. 曝光、对比、饱和、色温等个性化调整放在密度对齐之后，与“去色罩”本身分离。

扩展设置保存在 ``ImageCorrection.DensityCorrection``，XML 序列化自动保留；
FlexColor 原版与二进制设置编码会忽略该未知键，不影响原 14-bit 管线。
"""

from __future__ import annotations

import copy
import json
import math
import re
import time
from pathlib import Path
from typing import Any

import numpy as np

CINEON_MAX = 1023.0
CINEON_BLACK = 95.0
CINEON_GREY18 = 470.0
CINEON_WHITE = 685.0
CINEON_RANGE = CINEON_WHITE - CINEON_BLACK
EPS = 1e-5

INPUT_SPACES = ("direct", "AdobeRGB", "ProPhoto", "Rec2020", "Rec709")
OUTPUT_SPACES = ("sRGB", "Rec709", "ARRI LogC3", "Cineon10")
INPUT_SPACE_NAMES = {
    "direct": "3F 线性原片（不转换）",
    "AdobeRGB": "Adobe RGB (1998)",
    "ProPhoto": "ProPhoto RGB",
    "Rec2020": "Rec.2020",
    "Rec709": "Rec.709 / sRGB",
}
OUTPUT_SPACE_NAMES = {
    "sRGB": "sRGB 显示（Gamma 2.2 / sRGB）",
    "Rec709": "Rec.709 显示（Gamma 2.4）",
    "ARRI LogC3": "ARRI LogC3（EI 800，中间片）",
    "Cineon10": "Cineon 10-bit 对数（中间片）",
}

# ---------------------------------------------------------------------------
# 色彩空间矩阵（RGB -> XYZ D65 -> Rec.2020 线性）
# ---------------------------------------------------------------------------

_ADOBE_TO_XYZ = np.array([
    [0.5767309, 0.1855540, 0.1881852],
    [0.2973769, 0.6273491, 0.0752741],
    [0.0270343, 0.0706872, 0.9911085],
], dtype=np.float64)
_PROPHOTO_TO_XYZ_D50 = np.array([
    [0.7976749, 0.1351917, 0.0313534],
    [0.2880402, 0.7118741, 0.0000857],
    [0.0000000, 0.0000000, 0.8252100],
], dtype=np.float64)
_REC709_TO_XYZ = np.array([
    [0.4124564, 0.3575761, 0.1804375],
    [0.2126729, 0.7151522, 0.0721750],
    [0.0193339, 0.1191920, 0.9503041],
], dtype=np.float64)
_BRADFORD_D50_TO_D65 = np.array([
    [0.9555766, -0.0230393, 0.0631636],
    [-0.0282895, 1.0099416, 0.0210077],
    [0.0122982, -0.0204830, 1.3299098],
], dtype=np.float64)
_XYZ_TO_REC2020 = np.array([
    [1.7166512, -0.3556708, -0.2533663],
    [-0.6666844, 1.6164812, 0.0157685],
    [0.0176399, -0.0427706, 0.9421031],
], dtype=np.float64)

_MATRICES: dict[str, np.ndarray] = {
    "direct": np.eye(3, dtype=np.float64),
    "Rec2020": np.eye(3, dtype=np.float64),
    "AdobeRGB": _XYZ_TO_REC2020 @ _ADOBE_TO_XYZ,
    "ProPhoto": _XYZ_TO_REC2020 @ _BRADFORD_D50_TO_D65 @ _PROPHOTO_TO_XYZ_D50,
    "Rec709": _XYZ_TO_REC2020 @ _REC709_TO_XYZ,
}


# ---------------------------------------------------------------------------
# 默认设置 / 规范化
# ---------------------------------------------------------------------------

def default_density(enabled: bool = False) -> dict[str, Any]:
    return {
        "Enabled": bool(enabled),
        "Version": 1,
        "InputSpace": "direct",
        "OutputSpace": "sRGB",
        "InputGain": 1.0,
        "MasterGain": 0.0,
        "MasterShift": 0.0,
        "ChannelGain": [0.0, 0.0, 0.0],
        "ChannelShift": [0.0, 0.0, 0.0],
        "Blackpoint": [0.0, 0.0, 0.0],
        "FitToCineonBase": True,
        "RawBase": [0.0, 0.0, 0.0],
        "RawWhite": [0.0, 0.0, 0.0],
        "HasBase": False,
        "HasWhite": False,
        "Dmin": [0.0, 0.0, 0.0],
        "Dmax": [0.0, 0.0, 0.0],
        # 可选的中性灰点校准：GrayPoint 保存归一化 scene-linear 原始样本（raw / raw_max），
        # GrayPointXY 保存显示坐标（0..1），渲染时按当前设置动态推导三通道中性平衡增益。
        "GrayPoint": [0.0, 0.0, 0.0],
        "GrayPointXY": [0.0, 0.0],
        "HasGrayPoint": False,
        "Exposure": 0.0,
        "Contrast": 0.0,
        "Saturation": 0.0,
        "Temperature": 0.0,
        "Tint": 0.0,
        "Note": "",
    }


def _f(v: Any, default: float) -> float:
    try:
        n = float(v)
        return n if math.isfinite(n) else default
    except (TypeError, ValueError):
        return default


def _arr3(v: Any, default: float = 0.0) -> list[float]:
    out = [float(default)] * 3
    if isinstance(v, (list, tuple)):
        for i in range(min(3, len(v))):
            out[i] = _f(v[i], default)
    return out


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(v)))


def safe_density(cfg: Any = None) -> dict[str, Any]:
    """返回补全默认值并限制范围后的密度设置副本。"""
    base = default_density()
    if isinstance(cfg, dict):
        base.update(copy.deepcopy(cfg))
    base["Enabled"] = bool(base.get("Enabled", False))
    if base.get("InputSpace") not in INPUT_SPACES:
        base["InputSpace"] = "direct"
    if base.get("OutputSpace") not in OUTPUT_SPACES:
        base["OutputSpace"] = "sRGB"
    base["InputGain"] = _clamp(_f(base.get("InputGain"), 1.0), 0.25, 4.0)
    base["MasterGain"] = _clamp(_f(base.get("MasterGain"), 0.0), -0.75, 0.75)
    base["MasterShift"] = _clamp(_f(base.get("MasterShift"), 0.0), -1.0, 1.0)
    base["ChannelGain"] = [_clamp(x, -0.75, 0.75) for x in _arr3(base.get("ChannelGain"))]
    base["ChannelShift"] = [_clamp(x, -1.0, 1.0) for x in _arr3(base.get("ChannelShift"))]
    base["Blackpoint"] = [_clamp(x, -64.0, 64.0) for x in _arr3(base.get("Blackpoint"))]
    base["RawBase"] = [_clamp(x, 0.0, 65535.0) for x in _arr3(base.get("RawBase"))]
    base["RawWhite"] = [_clamp(x, 0.0, 65535.0) for x in _arr3(base.get("RawWhite"))]
    base["Dmin"] = [_f(x, 0.0) for x in _arr3(base.get("Dmin"))]
    base["Dmax"] = [_f(x, 0.0) for x in _arr3(base.get("Dmax"))]
    base["HasBase"] = bool(base.get("HasBase", False))
    base["HasWhite"] = bool(base.get("HasWhite", False))
    base["GrayPoint"] = [_clamp(x, 0.0, 1.0) for x in _arr3(base.get("GrayPoint"), 0.0)]
    xy = base.get("GrayPointXY")
    if isinstance(xy, (list, tuple)) and len(xy) >= 2:
        base["GrayPointXY"] = [_clamp(_f(xy[0], 0.0), 0.0, 1.0),
                               _clamp(_f(xy[1], 0.0), 0.0, 1.0)]
    else:
        base["GrayPointXY"] = [0.0, 0.0]
    base["HasGrayPoint"] = bool(base.get("HasGrayPoint", False))
    base["FitToCineonBase"] = bool(base.get("FitToCineonBase", True))
    base["Exposure"] = _clamp(_f(base.get("Exposure"), 0.0), -4.0, 4.0)
    base["Contrast"] = _clamp(_f(base.get("Contrast"), 0.0), -100.0, 100.0)
    base["Saturation"] = _clamp(_f(base.get("Saturation"), 0.0), -100.0, 100.0)
    base["Temperature"] = _clamp(_f(base.get("Temperature"), 0.0), -100.0, 100.0)
    base["Tint"] = _clamp(_f(base.get("Tint"), 0.0), -100.0, 100.0)
    base["Note"] = str(base.get("Note") or "")[:400]
    return base


def density_from_corr(corr: dict[str, Any] | None, *, create: bool = False) -> dict[str, Any]:
    raw = (corr or {}).get("DensityCorrection") if isinstance(corr, dict) else None
    if raw is None and create:
        raw = default_density(False)
    return safe_density(raw)


def is_enabled(corr: dict[str, Any] | None) -> bool:
    cfg = (corr or {}).get("DensityCorrection") if isinstance(corr, dict) else None
    return bool(isinstance(cfg, dict) and cfg.get("Enabled"))


def set_density(corr: dict[str, Any], cfg: dict[str, Any]) -> None:
    corr["DensityCorrection"] = safe_density(cfg)


# ---------------------------------------------------------------------------
# 基础数学
# ---------------------------------------------------------------------------

def _prepare_normalized(t: np.ndarray, cfg: dict[str, Any]) -> np.ndarray:
    """对已归一化（0..1）的 scene-linear RGB 应用输入增益与输入色域矩阵。"""
    arr = np.asarray(t, dtype=np.float32)
    if arr.ndim != 3 or arr.shape[2] != 3:
        raise ValueError("归一化 RGB 必须是 H×W×3 数组")
    t = np.clip(arr, EPS, 1.0)
    gain = float(cfg.get("InputGain", 1.0))
    if abs(gain - 1.0) > 1e-6:
        t = np.clip(t * gain, EPS, 1.0)
    space = str(cfg.get("InputSpace", "direct"))
    if space != "direct" and space in _MATRICES:
        m = _MATRICES[space].astype(np.float32)
        t = np.clip(t @ m.T, EPS, 1.0)
    return t


def _prepare_rgb(raw: np.ndarray, cfg: dict[str, Any], raw_max: float) -> np.ndarray:
    """归一化原始线性 RGB，应用输入增益与输入色域 → 线性 Rec.2020。"""
    arr = np.asarray(raw)
    if arr.ndim != 3 or arr.shape[2] != 3:
        raise ValueError("raw 必须是 H×W×3 数组")
    return _prepare_normalized(arr.astype(np.float32) / float(raw_max), cfg)


def raw_to_density(raw: np.ndarray, cfg: dict[str, Any], raw_max: float = 16383.0) -> np.ndarray:
    t = _prepare_rgb(raw, cfg, raw_max)
    return -np.log10(t)


def _valid_anchors(cfg: dict[str, Any]) -> bool:
    dmin = cfg.get("Dmin") or []
    dmax = cfg.get("Dmax") or []
    if len(dmin) < 3 or len(dmax) < 3:
        return False
    for c in range(3):
        if not (math.isfinite(float(dmin[c])) and math.isfinite(float(dmax[c]))):
            return False
        if float(dmax[c]) - float(dmin[c]) < 0.02:
            return False
    return True


def _auto_anchors(raw_preview: np.ndarray, cfg: dict[str, Any], raw_max: float) -> tuple[list[float], list[float]]:
    """从预览估计 Dmin/Dmax（低/高密度百分位，步进抽样以控耗时）。"""
    arr = np.asarray(raw_preview)
    step = max(1, int(arr.shape[0] * arr.shape[1] // 120_000))
    sub = arr[::step, ::step, :]
    d = raw_to_density(sub, cfg, raw_max).reshape(-1, 3)
    dmin: list[float] = []
    dmax: list[float] = []
    for c in range(3):
        lo, hi = np.percentile(d[:, c], [0.5, 99.5])
        lo = float(lo)
        hi = float(hi)
        if hi - lo < 0.08:
            mid = 0.5 * (lo + hi)
            lo, hi = mid - 0.04, mid + 0.04
        dmin.append(lo)
        dmax.append(hi)
    return dmin, dmax


def sample_to_density(raw_rgb: list[float] | tuple[float, ...], cfg: dict[str, Any], raw_max: float) -> list[float]:
    arr = np.array(raw_rgb, dtype=np.float32).reshape(1, 1, 3)
    return [float(x) for x in raw_to_density(arr, cfg, raw_max).reshape(3)]


def ensure_anchors(raw_preview: np.ndarray, corr: dict[str, Any], raw_max: float = 16383.0) -> dict[str, Any]:
    """确保 DensityCorrection 含有可用的 Dmin/Dmax；必要时用预览自动估计并写回。

    返回更新后的密度设置字典（不直接修改传入 corr，调用方自行写回）。
    """
    cfg = density_from_corr(corr, create=True)
    if not cfg.get("Enabled"):
        return cfg
    need = not _valid_anchors(cfg)
    dmin = list(cfg.get("Dmin") or [0.0, 0.0, 0.0])
    dmax = list(cfg.get("Dmax") or [0.0, 0.0, 0.0])
    if need:
        auto_min, auto_max = _auto_anchors(raw_preview, cfg, raw_max)
        if cfg.get("HasBase"):
            dmin = sample_to_density(cfg.get("RawBase") or [0, 0, 0], cfg, raw_max)
        else:
            dmin = auto_min
        if cfg.get("HasWhite"):
            dmax = sample_to_density(cfg.get("RawWhite") or [0, 0, 0], cfg, raw_max)
        else:
            dmax = auto_max
        for c in range(3):
            if dmax[c] - dmin[c] < 0.02:
                dmax[c] = dmin[c] + 0.05
        cfg["Dmin"], cfg["Dmax"] = dmin, dmax
    return cfg


def recalc_density_from_samples(raw_preview: np.ndarray, corr: dict[str, Any],
                                raw_max: float = 16383.0) -> dict[str, Any]:
    """根据 RawBase/RawWhite（未采样的通道用自动百分位）重算 Dmin/Dmax 并写回 corr。"""
    cfg = density_from_corr(corr, create=True)
    auto_min, auto_max = _auto_anchors(raw_preview, cfg, raw_max)
    dmin = sample_to_density(cfg.get("RawBase") or [0, 0, 0], cfg, raw_max) if cfg.get("HasBase") else auto_min
    dmax = sample_to_density(cfg.get("RawWhite") or [0, 0, 0], cfg, raw_max) if cfg.get("HasWhite") else auto_max
    for c in range(3):
        if dmax[c] - dmin[c] < 0.02:
            dmax[c] = dmin[c] + 0.05
    cfg["Dmin"], cfg["Dmax"] = [float(x) for x in dmin], [float(x) for x in dmax]
    corr["DensityCorrection"] = cfg
    return cfg


def sample_patch(raw_preview: np.ndarray, corr: dict[str, Any], raw_max: float,
                 x: float, y: float, kind: str) -> dict[str, Any]:
    """在预览图上按归一化坐标取小片区域中位数，记录片基或白场原始值。"""
    cfg = density_from_corr(corr, create=True)
    arr = np.asarray(raw_preview)
    if arr.ndim != 3 or arr.shape[2] != 3:
        raise ValueError("预览数据无效")
    h, w = arr.shape[:2]
    x = _clamp(x, 0.0, 1.0)
    y = _clamp(y, 0.0, 1.0)
    cx = int(round(x * (w - 1)))
    cy = int(round(y * (h - 1)))
    r = max(2, int(round(min(w, h) * 0.012)))
    x0, x1 = max(0, cx - r), min(w, cx + r + 1)
    y0, y1 = max(0, cy - r), min(h, cy + r + 1)
    patch = arr[y0:y1, x0:x1, :].reshape(-1, 3).astype(np.float32)
    med = [float(np.median(patch[:, c])) for c in range(3)]
    if kind == "base":
        cfg["RawBase"] = med
        cfg["HasBase"] = True
    elif kind == "white":
        cfg["RawWhite"] = med
        cfg["HasWhite"] = True
    elif kind == "gray":
        cfg["GrayPoint"] = [float(_clamp(v / float(raw_max), EPS, 1.0)) for v in med]
        cfg["GrayPointXY"] = [float(x), float(y)]
        cfg["HasGrayPoint"] = True
        cfg["Enabled"] = True
        cfg = recalc_density_from_samples(arr, {"DensityCorrection": cfg}, raw_max)
        # 在真正写回 corr 前检查取样点是否可用；太暗/死白会让三通道比例失去意义。
        codes = _gray_sample_codes(cfg, cfg["GrayPoint"])
        lin = _code_to_linear(codes.reshape(1, 1, 3)).reshape(3)
        if float(np.max(lin)) < 0.004 or float(np.max(codes)) <= CINEON_BLACK + 1.5:
            raise ValueError("灰点太暗：请点在中间调的中性灰区域（灰卡、水泥地、白墙阴影等），避开纯黑与暗部")
        if float(np.min(codes)) >= CINEON_MAX - 2.0 or float(np.min(lin)) >= 3.99:
            raise ValueError("灰点高光溢出：请避开纯白高光/死白，改点有细节的中性灰区域")
        corr["DensityCorrection"] = cfg
        return cfg
    else:
        raise ValueError("kind 仅支持 base、white 或 gray")
    cfg["Enabled"] = True
    cfg = recalc_density_from_samples(arr, {"DensityCorrection": cfg}, raw_max)
    corr["DensityCorrection"] = cfg
    return cfg


def clear_gray_point(corr: dict[str, Any]) -> dict[str, Any]:
    """清除灰点取样并保留其它密度设置。"""
    cfg = density_from_corr(corr, create=True)
    cfg["GrayPoint"] = [0.0, 0.0, 0.0]
    cfg["GrayPointXY"] = [0.0, 0.0]
    cfg["HasGrayPoint"] = False
    corr["DensityCorrection"] = cfg
    return cfg


def auto_align(raw_preview: np.ndarray, corr: dict[str, Any], raw_max: float = 16383.0) -> dict[str, Any]:
    """自动对齐：按预览密度百分位生成 Dmin/Dmax，清空手动 gain/shift/black。"""
    cfg = density_from_corr(corr, create=True)
    cfg["Enabled"] = True
    cfg["MasterGain"] = 0.0
    cfg["MasterShift"] = 0.0
    cfg["ChannelGain"] = [0.0, 0.0, 0.0]
    cfg["ChannelShift"] = [0.0, 0.0, 0.0]
    cfg["Blackpoint"] = [0.0, 0.0, 0.0]
    cfg["FitToCineonBase"] = True
    cfg["HasBase"] = False
    cfg["HasWhite"] = False
    auto_min, auto_max = _auto_anchors(raw_preview, cfg, raw_max)
    cfg["Dmin"], cfg["Dmax"] = auto_min, auto_max
    corr["DensityCorrection"] = cfg
    return cfg


def _mapping_params(cfg: dict[str, Any]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    mg = float(cfg.get("MasterGain", 0.0))
    ms = float(cfg.get("MasterShift", 0.0))
    cg = np.array(cfg.get("ChannelGain") or [0.0, 0.0, 0.0], dtype=np.float32)
    cs = np.array(cfg.get("ChannelShift") or [0.0, 0.0, 0.0], dtype=np.float32)
    bp = np.array(cfg.get("Blackpoint") or [0.0, 0.0, 0.0], dtype=np.float32)
    gain = np.clip(1.0 + mg + cg, 0.05, 4.0)
    shift = ms + cs
    return gain, shift, bp


def map_density_to_codes(d: np.ndarray, cfg: dict[str, Any]) -> np.ndarray:
    """把密度数组（H×W×3 或任意 ...×3）映射到 0..1023 Cineon 码值。"""
    d = np.asarray(d, dtype=np.float32)
    dmin = np.array(cfg.get("Dmin") or [0.0, 0.0, 0.0], dtype=np.float32)
    dmax = np.array(cfg.get("Dmax") or [1.0, 1.0, 1.0], dtype=np.float32)
    span = np.maximum(dmax - dmin, 0.02)
    gain, shift, bp = _mapping_params(cfg)
    v = (d - dmin) / span
    v = v * gain + shift
    if bool(cfg.get("FitToCineonBase", True)):
        code = CINEON_BLACK + v * CINEON_RANGE
    else:
        code = v * CINEON_MAX
    code = code + bp
    return np.clip(code, 0.0, CINEON_MAX).astype(np.float32)


def _srgb_encode(lin: np.ndarray) -> np.ndarray:
    x = np.clip(lin, 0.0, None)
    return np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(np.maximum(x, 0.0031308), 1.0 / 2.4) - 0.055)


def _rec709_encode(lin: np.ndarray) -> np.ndarray:
    x = np.clip(lin, 0.0, None)
    return np.where(x < 0.018, 4.5 * x, 1.099 * np.power(np.maximum(x, 0.018), 0.45) - 0.099)


def _logc3_encode(lin: np.ndarray) -> np.ndarray:
    """ARRI LogC3 EI 800 编码公式。"""
    x = np.clip(lin, 0.0, None)
    cut = 0.010591
    a, b, c, d = 5.555556, 0.052272, 0.247190, 0.385537
    e, f = 5.367655, 0.092809
    log_part = c * np.log10(np.maximum(a * x + b, 1e-6)) + d
    return np.where(x > cut, log_part, e * x + f)


def _code_to_linear(code: np.ndarray) -> np.ndarray:
    """Cineon 10-bit 码值 → 显示参考线性光（相对 0..1，黑点 95 归一）。"""
    lin = 0.9 * np.power(10.0, (code.astype(np.float32) - CINEON_WHITE) / 300.0)
    lin_black = 0.9 * math.pow(10.0, (CINEON_BLACK - CINEON_WHITE) / 300.0)
    lin_white = 0.9
    return np.clip((lin - lin_black) / (lin_white - lin_black), 0.0, 4.0)


def _grade_linear(lin: np.ndarray, cfg: dict[str, Any]) -> np.ndarray:
    x = np.clip(lin.astype(np.float32), 0.0, 4.0)
    exp = float(cfg.get("Exposure", 0.0))
    if abs(exp) > 1e-6:
        x = x * (2.0 ** exp)
    temp = float(cfg.get("Temperature", 0.0)) / 100.0
    tint = float(cfg.get("Tint", 0.0)) / 100.0
    if abs(temp) > 1e-6 or abs(tint) > 1e-6:
        rg = np.array([
            1.0 + 0.16 * temp + 0.04 * tint,
            1.0 - 0.04 * tint,
            1.0 - 0.16 * temp + 0.04 * tint,
        ], dtype=np.float32)
        x = x * rg.reshape(1, 1, 3)
    contrast = float(cfg.get("Contrast", 0.0)) / 100.0
    if abs(contrast) > 1e-6:
        x = np.clip(x, 0.0, None)
        gamma = 1.0 + 0.5 * contrast
        x = 0.18 * np.power(np.maximum(x, 1e-6) / 0.18, gamma)
    sat = float(cfg.get("Saturation", 0.0)) / 100.0
    if abs(sat) > 1e-6:
        lum = 0.2126 * x[..., 0] + 0.7152 * x[..., 1] + 0.0722 * x[..., 2]
        x = lum[..., None] + (x - lum[..., None]) * (1.0 + sat)
    return np.clip(x, 0.0, 4.0)


_GRAY_GAIN_MIN = 0.20
_GRAY_GAIN_MAX = 5.00
_LUMA_WEIGHTS = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)


def _gray_sample_codes(cfg: dict[str, Any], sample: Any = None) -> np.ndarray:
    """把归一化原始灰点样本按当前密度设置映射为 Cineon 码值（含 Master/Channel Gain 等）。"""
    if sample is None:
        sample = cfg.get("GrayPoint")
    arr = np.array(_arr3(sample), dtype=np.float32).reshape(1, 1, 3)
    t = _prepare_normalized(arr, cfg)
    d = -np.log10(np.clip(t, EPS, 1.0))
    return map_density_to_codes(d, cfg).reshape(3)


def _encode_display(lin: np.ndarray, output_space: str) -> np.ndarray:
    if output_space == "Rec709":
        return _rec709_encode(lin)
    if output_space == "ARRI LogC3":
        return _logc3_encode(lin)
    return _srgb_encode(lin)


def gray_point_state(cfg: dict[str, Any]) -> dict[str, Any] | None:
    """推导灰点中性平衡增益。

    对应 Photoshop 色阶/曲线「灰点吸管」：点击一个应当为中性灰的参考点后，
    让该点的 R/G/B 相等，从而中和整幅画面的残留色偏。这里不改动密度对齐的
    Dmin/Dmax 锚点，只在显示线性域（sRGB / Rec.709 / LogC3）对三通道乘上
    与亮度守恒的中性增益；Cineon10 中间片则在 Cineon 码值域做等效平移。
    """
    if not bool(cfg.get("HasGrayPoint", False)):
        return None
    sample = _arr3(cfg.get("GrayPoint"), 0.0)
    if max(sample) < EPS:
        return None
    codes = _gray_sample_codes(cfg, sample)
    out_space = str(cfg.get("OutputSpace", "sRGB"))
    if out_space == "Cineon10":
        q = np.power(10.0, (codes - CINEON_WHITE) / 300.0).astype(np.float32)
        y = float(np.dot(q, _LUMA_WEIGHTS))
        if not math.isfinite(y) or y <= 1e-9:
            return None
        gains = np.clip(y / np.maximum(q, 1e-9), _GRAY_GAIN_MIN, _GRAY_GAIN_MAX).astype(np.float32)
        offsets = (300.0 * np.log10(gains)).astype(np.float32)
        return {"mode": "code", "gains": gains, "offsets": offsets, "sample_codes": codes}
    lin = _code_to_linear(codes.reshape(1, 1, 3)).reshape(3)
    graded = _grade_linear(lin.reshape(1, 1, 3), cfg).reshape(3)
    y = float(np.dot(graded, _LUMA_WEIGHTS))
    if not math.isfinite(y) or y <= 1e-7 or float(np.max(graded)) <= 1e-6:
        return None
    gains = np.clip(y / np.maximum(graded, 1e-6), _GRAY_GAIN_MIN, _GRAY_GAIN_MAX).astype(np.float32)
    return {"mode": "linear", "gains": gains, "sample_codes": codes, "sample_graded": graded}


def gray_point_info(cfg: dict[str, Any]) -> dict[str, Any]:
    """返回给 UI 的灰点校准摘要（增益、校正前后 8-bit RGB、残差）。"""
    cfg = safe_density(cfg)
    xy = cfg.get("GrayPointXY") or [0.0, 0.0]
    info: dict[str, Any] = {
        "enabled": bool(cfg.get("HasGrayPoint", False)),
        "x": round(float(xy[0]), 4),
        "y": round(float(xy[1]), 4),
        "sample_raw": [round(float(v), 5) for v in _arr3(cfg.get("GrayPoint"), 0.0)],
        "gains": [1.0, 1.0, 1.0],
        "before_rgb": [0, 0, 0],
        "after_rgb": [0, 0, 0],
        "residual": 0,
        "balanced": False,
        "clamped": False,
    }
    if not info["enabled"]:
        return info
    state = gray_point_state(cfg)
    if state is None:
        return info
    gains = state["gains"]
    info["gains"] = [round(float(g), 4) for g in gains]
    info["clamped"] = bool(np.any(gains <= _GRAY_GAIN_MIN + 1e-4) or
                           np.any(gains >= _GRAY_GAIN_MAX - 1e-4))
    out_space = str(cfg.get("OutputSpace", "sRGB"))
    if state["mode"] == "code":
        codes = state["sample_codes"]
        corrected = np.clip(codes + state["offsets"], 0.0, CINEON_MAX)
        before8 = np.clip(np.rint(codes / CINEON_MAX * 255.0), 0, 255).astype(int)
        after8 = np.clip(np.rint(corrected / CINEON_MAX * 255.0), 0, 255).astype(int)
    else:
        before_lin = state["sample_graded"].reshape(1, 1, 3)
        after_lin = np.clip(before_lin * gains.reshape(1, 1, 3), 0.0, 4.0)
        enc_before = np.clip(_encode_display(before_lin, out_space), 0.0, 1.0).reshape(3)
        enc_after = np.clip(_encode_display(after_lin, out_space), 0.0, 1.0).reshape(3)
        before8 = np.clip(np.rint(enc_before * 255.0), 0, 255).astype(int)
        after8 = np.clip(np.rint(enc_after * 255.0), 0, 255).astype(int)
    residual = int(max(after8) - min(after8))
    info["before_rgb"] = [int(v) for v in before8]
    info["after_rgb"] = [int(v) for v in after8]
    info["residual"] = residual
    info["balanced"] = bool(residual <= 2 and not info["clamped"])
    return info


def render_density(raw: np.ndarray, corr: dict[str, Any], raw_max: float = 16383.0) -> tuple[np.ndarray, np.ndarray]:
    """把原始线性数据渲染为最终输出编码 RGB（float32 0..1）与 Cineon 码值。

    返回 ``(out_rgb, codes)``；``out_rgb`` 根据 OutputSpace 为 sRGB / Rec.709 /
    ARRI LogC3 / Cineon10 编码。Cineon10 模式不再叠加显示调色，保持对数码值原样
    （灰点校准时只做三通道码值平移）。
    """
    cfg = density_from_corr(corr)
    if not cfg.get("Enabled"):
        raise ValueError("DensityCorrection 未启用")
    if not _valid_anchors(cfg):
        # 没经过 ensure_anchors 时退化为对当前 raw 的自动估计
        auto_min, auto_max = _auto_anchors(raw, cfg, raw_max)
        cfg["Dmin"], cfg["Dmax"] = auto_min, auto_max
    d = raw_to_density(raw, cfg, raw_max)
    codes = map_density_to_codes(d, cfg)
    out_space = str(cfg.get("OutputSpace", "sRGB"))
    if out_space == "Cineon10":
        gstate = gray_point_state(cfg)
        if gstate is not None and gstate["mode"] == "code":
            codes = np.clip(codes + gstate["offsets"].astype(np.float32).reshape(1, 1, 3),
                            0.0, CINEON_MAX).astype(np.float32)
        return np.clip(codes / CINEON_MAX, 0.0, 1.0).astype(np.float32), codes
    lin = _code_to_linear(codes)
    lin = _grade_linear(lin, cfg)
    gstate = gray_point_state(cfg)
    if gstate is not None and gstate["mode"] == "linear":
        lin = np.clip(lin * gstate["gains"].astype(np.float32).reshape(1, 1, 3), 0.0, 4.0)
    if out_space == "Rec709":
        out = _rec709_encode(lin)
    elif out_space == "ARRI LogC3":
        out = _logc3_encode(lin)
    else:
        out = _srgb_encode(lin)
    return np.clip(out, 0.0, 1.0).astype(np.float32), codes


def render_preview(raw: np.ndarray, corr: dict[str, Any], raw_max: float = 16383.0) -> np.ndarray:
    out, _codes = render_density(raw, corr, raw_max)
    return out


def pack_density(raw: np.ndarray, corr: dict[str, Any], bits: int = 8, raw_max: float = 16383.0) -> np.ndarray:
    """打包输出为 uint8 / uint16；支持现有 Mode（RGB / Gray / Line-art）。"""
    out, _codes = render_density(raw, corr, raw_max)
    mode_v = 0
    try:
        mode_v = int(corr.get("Mode", 0) or 0)
    except (TypeError, ValueError):
        mode_v = 0
    if mode_v in (2, 3, 5):
        y = 0.2126 * out[..., 0] + 0.7152 * out[..., 1] + 0.0722 * out[..., 2]
        if mode_v == 3:
            y = np.where(y >= 0.5, 1.0, 0.0).astype(np.float32)
        a = y
    else:
        a = out
    if bits == 8:
        return np.clip(np.rint(a * 255.0), 0, 255).astype(np.uint8)
    if bits == 16:
        return np.clip(np.rint(a * 65535.0), 0, 65535).astype(np.uint16)
    raise ValueError("bits 仅支持 8 或 16")


def analyze(raw_preview: np.ndarray, corr: dict[str, Any], raw_max: float = 16383.0) -> dict[str, Any]:
    """生成波形、绝对密度响应曲线与对齐诊断数据，供 UI 显示。"""
    cfg = density_from_corr(corr)
    if not cfg.get("Enabled"):
        return {"enabled": False}
    if not _valid_anchors(cfg):
        cfg = ensure_anchors(raw_preview, {"DensityCorrection": cfg}, raw_max)
    arr = np.asarray(raw_preview)
    step = max(1, int(arr.shape[0] * arr.shape[1] // 240_000))
    sub = arr[::step, ::step, :]
    d = raw_to_density(sub, cfg, raw_max)
    codes = map_density_to_codes(d, cfg)

    # Cineon 波形：256 桶覆盖 0..1023（按全局最大归一）
    waveform: list[list[float]] = []
    hist_max = 1.0
    raws_hist: list[np.ndarray] = []
    for c in range(3):
        h, _edges = np.histogram(codes[..., c], bins=256, range=(0.0, CINEON_MAX))
        hf = h.astype(np.float64)
        hist_max = max(hist_max, float(np.sqrt(hf.max())))
        raws_hist.append(hf)
    for c in range(3):
        waveform.append([round(float(np.sqrt(v) / hist_max), 4) for v in raws_hist[c]])

    dmin = [float(x) for x in cfg.get("Dmin") or [0, 0, 0]]
    dmax = [float(x) for x in cfg.get("Dmax") or [1, 1, 1]]
    gain, shift, bp = _mapping_params(cfg)
    base_codes = map_density_to_codes(np.array(dmin, dtype=np.float32).reshape(1, 1, 3), cfg).reshape(3)
    white_codes = map_density_to_codes(np.array(dmax, dtype=np.float32).reshape(1, 1, 3), cfg).reshape(3)

    # 绝对密度响应曲线：横轴为统一密度范围，纵轴为映射后的 10-bit 码值
    margin = 0.12
    lo = min(dmin) - margin * max(1.0, max(dmax) - min(dmin))
    hi = max(dmax) + margin * max(1.0, max(dmax) - min(dmin))
    if hi <= lo + 1e-6:
        hi = lo + 1.0
    xs = np.linspace(lo, hi, 96, dtype=np.float32)
    curves: list[list[float]] = []
    for c in range(3):
        dc = np.repeat(xs.reshape(-1, 1, 1), 3, axis=2)
        dc[:, :, :] = xs.reshape(-1, 1, 1)
        # 逐通道使用相同的绝对密度输入，观察三通道映射差异
        d3 = np.stack([xs, xs, xs], axis=-1).reshape(-1, 1, 3)
        cc = map_density_to_codes(d3, cfg).reshape(-1, 3)[:, c]
        curves.append([round(float(v) / CINEON_MAX, 4) for v in cc])

    # 末端响应斜率（码值/密度，基线与白场附近），用于辅助判断“末端曲率”
    slopes: list[dict[str, float]] = []
    for c in range(3):
        span = max(dmax[c] - dmin[c], 0.02)
        slope_base = float((CINEON_RANGE if cfg.get("FitToCineonBase", True) else CINEON_MAX) * gain[c] / span)
        slopes.append({"base": round(slope_base, 2), "white": round(slope_base, 2)})

    clip_low = float(np.mean(codes < CINEON_BLACK)) if codes.size else 0.0
    clip_high = float(np.mean(codes > CINEON_WHITE)) if codes.size else 0.0
    clip_black = float(np.mean(codes <= 0.5)) if codes.size else 0.0
    clip_max = float(np.mean(codes >= 1022.5)) if codes.size else 0.0

    return {
        "enabled": True,
        "fit": bool(cfg.get("FitToCineonBase", True)),
        "input_space": cfg.get("InputSpace"),
        "output_space": cfg.get("OutputSpace"),
        "dmin": [round(x, 4) for x in dmin],
        "dmax": [round(x, 4) for x in dmax],
        "gain": [round(float(x), 4) for x in gain],
        "shift": [round(float(x), 4) for x in shift],
        "blackpoint": [round(float(x), 2) for x in bp],
        "base_codes": [round(float(x), 1) for x in base_codes],
        "white_codes": [round(float(x), 1) for x in white_codes],
        "curve_x_min": round(float(lo), 4),
        "curve_x_max": round(float(hi), 4),
        "curves": curves,
        "slopes": slopes,
        "waveform": waveform,
        "clip_low": round(clip_low, 4),
        "clip_high": round(clip_high, 4),
        "clip_black": round(clip_black, 4),
        "clip_max": round(clip_max, 4),
        "anchors": {
            "black": CINEON_BLACK, "grey18": CINEON_GREY18, "white": CINEON_WHITE,
        },
        "gray": gray_point_info(cfg),
    }


# ---------------------------------------------------------------------------
# 同卷设置（JSON 持久化）
# ---------------------------------------------------------------------------

def rolls_path(root: str | Path) -> Path:
    return Path(root) / "out" / "density_rolls.json"


def load_rolls(root: str | Path) -> list[dict[str, Any]]:
    p = rolls_path(root)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return []
    if not isinstance(data, list):
        return []
    out: list[dict[str, Any]] = []
    for it in data[:80]:
        if isinstance(it, dict) and it.get("name") and isinstance(it.get("settings"), dict):
            out.append(it)
    return out


def _write_rolls(root: str | Path, rolls: list[dict[str, Any]]) -> None:
    p = rolls_path(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(rolls[:80], ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(p)


def save_roll(root: str | Path, name: str, cfg: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    clean = re.sub(r"\s+", " ", str(name or "").strip())[:60]
    if not clean:
        raise ValueError("请填写同卷设置名称")
    rolls = load_rolls(root)
    used_ids = {str(r.get("id") or "") for r in rolls}
    base_id = f"roll_{int(time.time() * 1000)}"
    roll_id = base_id
    n = 1
    while roll_id in used_ids:
        roll_id = f"{base_id}_{n}"
        n += 1
    entry = {
        "id": roll_id,
        "name": clean,
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
        "settings": safe_density(cfg),
    }
    # 同名覆盖，保持列表短小；不同名追加
    rolls = [r for r in rolls if r.get("name") != clean]
    rolls.insert(0, entry)
    _write_rolls(root, rolls)
    return entry, rolls


def apply_roll(root: str | Path, roll_id: str, corr: dict[str, Any]) -> dict[str, Any]:
    rolls = load_rolls(root)
    found = next((r for r in rolls if r.get("id") == roll_id), None)
    if found is None:
        raise KeyError("找不到该同卷设置")
    cfg = safe_density(found.get("settings"))
    cfg["Enabled"] = True
    corr["DensityCorrection"] = cfg
    return cfg


def delete_roll(root: str | Path, roll_id: str) -> list[dict[str, Any]]:
    rolls = [r for r in load_rolls(root) if r.get("id") != roll_id]
    _write_rolls(root, rolls)
    return rolls
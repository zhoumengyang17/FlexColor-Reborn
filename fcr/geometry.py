"""非破坏几何变换：拉直、透视校正与真实裁剪。

约定
----
* 变换在显影 / 去色罩并完成镜像之后、导出打包之前作用于 8-bit 或 16-bit 图像。
* ``crop`` 的 ``left/top/right/bottom`` 是相对「拉直 + 透视后画幅」的 0..1 归一化坐标。
* ``angle`` 单位为度，正值表示顺时针拉直；旋转后自动居中缩放到不露黑角。
* ``perspective_v`` / ``perspective_h`` 取值 -100..100，用于收紧上下 / 左右梯形。
* 只有默认参数（全幅、0°、无透视）时返回原数组，不做任何重采样。
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np
from PIL import Image

try:  # Pillow >= 9.1
    _BICUBIC = Image.Resampling.BICUBIC
except AttributeError:  # pragma: no cover - 旧 Pillow
    _BICUBIC = Image.BICUBIC


DEFAULT_CROP: dict[str, float] = {"left": 0.0, "top": 0.0, "right": 1.0, "bottom": 1.0}


def normalize_geometry(raw: Any) -> dict[str, Any]:
    """把任意输入整理为合法几何参数，越界时夹到可用范围。"""
    src = raw if isinstance(raw, dict) else {}
    crop_in = src.get("crop") if isinstance(src.get("crop"), dict) else {}

    def f(key: str, default: float, lo: float, hi: float) -> float:
        try:
            v = float(crop_in.get(key, default))
        except (TypeError, ValueError):
            v = default
        if not math.isfinite(v):
            v = default
        return max(lo, min(hi, v))

    left = f("left", 0.0, 0.0, 0.98)
    top = f("top", 0.0, 0.0, 0.98)
    right = f("right", 1.0, 0.02, 1.0)
    bottom = f("bottom", 1.0, 0.02, 1.0)
    if right - left < 0.02:
        if left > 0.5:
            left = max(0.0, right - 0.02)
        else:
            right = min(1.0, left + 0.02)
    if bottom - top < 0.02:
        if top > 0.5:
            top = max(0.0, bottom - 0.02)
        else:
            bottom = min(1.0, top + 0.02)
    try:
        angle = float(src.get("angle", 0.0) or 0.0)
    except (TypeError, ValueError):
        angle = 0.0
    if not math.isfinite(angle):
        angle = 0.0
    angle = max(-45.0, min(45.0, angle))
    out: dict[str, Any] = {
        "crop": {"left": round(left, 6), "top": round(top, 6),
                 "right": round(right, 6), "bottom": round(bottom, 6)},
        "angle": round(angle, 3),
        "perspective_v": 0.0,
        "perspective_h": 0.0,
    }
    for key in ("perspective_v", "perspective_h"):
        try:
            v = float(src.get(key, 0.0) or 0.0)
        except (TypeError, ValueError):
            v = 0.0
        if not math.isfinite(v):
            v = 0.0
        out[key] = round(max(-100.0, min(100.0, v)), 1)
    return out


def is_identity(geo: dict[str, Any] | None) -> bool:
    if not geo:
        return True
    g = normalize_geometry(geo)
    c = g["crop"]
    return (abs(g["angle"]) < 1e-6 and abs(g["perspective_v"]) < 1e-6
            and abs(g["perspective_h"]) < 1e-6
            and c["left"] <= 1e-6 and c["top"] <= 1e-6
            and c["right"] >= 1 - 1e-6 and c["bottom"] >= 1 - 1e-6)


def rotate_scale(angle_deg: float, w: int, h: int) -> float:
    """旋转后不露黑角时，居中保留区域相对原画幅的线性缩放系数。"""
    if not angle_deg or w <= 0 or h <= 0:
        return 1.0
    rad = abs(math.radians(angle_deg))
    c, s = math.cos(rad), math.sin(rad)
    if c <= 1e-9:
        return 0.0
    a = 1.0 / (c + (h / w) * s)
    b = 1.0 / (c + (w / h) * s)
    # 内缩约 3px 安全边距：避免双三次重采样核在旋转后画幅边缘采到黑角而出现暗边/过冲
    margin = 3.0 / max(1.0, float(min(w, h)))
    return max(0.01, min(1.0, min(a, b)) - margin)


def output_size(w: int, h: int, geo: dict[str, Any] | None) -> tuple[int, int]:
    """计算几何变换后的输出像素尺寸（不发生活动像素读写）。"""
    g = normalize_geometry(geo)
    s = rotate_scale(g["angle"], w, h)
    ws = max(1, int(math.floor(w * s)))
    hs = max(1, int(math.floor(h * s)))
    c = g["crop"]
    ow = max(1, int(round(ws * (c["right"] - c["left"]))))
    oh = max(1, int(round(hs * (c["bottom"] - c["top"]))))
    return ow, oh


def _has_rotation(g: dict[str, Any]) -> bool:
    return abs(g["angle"]) > 1e-6


def _has_perspective(g: dict[str, Any]) -> bool:
    return abs(g["perspective_v"]) > 1e-6 or abs(g["perspective_h"]) > 1e-6


def _crop_box_full(g: dict[str, Any]) -> bool:
    c = g["crop"]
    return (c["left"] <= 1e-6 and c["top"] <= 1e-6
            and c["right"] >= 1 - 1e-6 and c["bottom"] >= 1 - 1e-6)


def _quad_points(w: int, h: int, g: dict[str, Any]) -> tuple[float, float, float, float, float, float, float, float]:
    """PIL QUAD 顺序：左上、左下、右下、右上（源四边形内接于图像）。"""
    kv = g["perspective_v"] / 100.0 * 0.30
    kh = g["perspective_h"] / 100.0 * 0.30
    top_in = max(0.0, kv) * w
    bottom_in = max(0.0, -kv) * w
    left_in = max(0.0, kh) * h
    right_in = max(0.0, -kh) * h
    # 保持内接并预留至少 1px 边距
    max_in = 0.46
    top_in = min(top_in, w * max_in)
    bottom_in = min(bottom_in, w * max_in)
    left_in = min(left_in, h * max_in)
    right_in = min(right_in, h * max_in)
    return (top_in, left_in,
            bottom_in, h - left_in,
            w - bottom_in, h - right_in,
            w - top_in, right_in)


def _transform_u8_rgb(arr: np.ndarray, g: dict[str, Any]) -> np.ndarray:
    im = Image.fromarray(np.ascontiguousarray(arr), "RGB")
    w, h = im.size
    if _has_rotation(g):
        # PIL rotate 逆时针为正，这里取负让正角度=顺时针
        im = im.rotate(-g["angle"], resample=_BICUBIC, expand=False)
        s = rotate_scale(g["angle"], w, h)
        ws = max(1, int(math.floor(w * s)))
        hs = max(1, int(math.floor(h * s)))
        x0, y0 = (w - ws) / 2.0, (h - hs) / 2.0
        im = im.transform((ws, hs), Image.Transform.EXTENT,
                          (x0, y0, x0 + ws, y0 + hs), resample=_BICUBIC)
    if _has_perspective(g):
        w2, h2 = im.size
        quad = _quad_points(w2, h2, g)
        im = im.transform((w2, h2), Image.Transform.QUAD, quad, resample=_BICUBIC)
    if not _crop_box_full(g):
        c = g["crop"]
        w3, h3 = im.size
        ow, oh = output_size(w, h, g)
        box = (c["left"] * w3, c["top"] * h3, c["right"] * w3, c["bottom"] * h3)
        im = im.transform((ow, oh), Image.Transform.EXTENT, box, resample=_BICUBIC)
    return np.asarray(im, dtype=np.uint8).copy()


def _transform_channel_float(chan: np.ndarray, g: dict[str, Any], out_size: tuple[int, int]) -> np.ndarray:
    """对单通道 float32 执行同样的旋转 / 透视 / 裁剪（用于 16-bit 与灰度）。"""
    arr = np.ascontiguousarray(chan, dtype=np.float32)
    im = Image.fromarray(arr, mode="F")
    w, h = im.size
    if _has_rotation(g):
        im = im.rotate(-g["angle"], resample=_BICUBIC, expand=False)
        s = rotate_scale(g["angle"], w, h)
        ws = max(1, int(math.floor(w * s)))
        hs = max(1, int(math.floor(h * s)))
        x0, y0 = (w - ws) / 2.0, (h - hs) / 2.0
        im = im.transform((ws, hs), Image.Transform.EXTENT,
                          (x0, y0, x0 + ws, y0 + hs), resample=_BICUBIC)
    if _has_perspective(g):
        w2, h2 = im.size
        im = im.transform((w2, h2), Image.Transform.QUAD, _quad_points(w2, h2, g),
                          resample=_BICUBIC)
    if not _crop_box_full(g):
        c = g["crop"]
        w3, h3 = im.size
        box = (c["left"] * w3, c["top"] * h3, c["right"] * w3, c["bottom"] * h3)
        im = im.transform(out_size, Image.Transform.EXTENT, box, resample=_BICUBIC)
    return np.asarray(im, dtype=np.float32)


def apply_geometry(arr: np.ndarray, geo: dict[str, Any] | None) -> np.ndarray:
    """把几何变换应用到打包后的图像数组（H×W×3 或 H×W，uint8 或 uint16）。"""
    if arr is None:
        return arr
    g = normalize_geometry(geo)
    if is_identity(g):
        return arr
    a = np.asarray(arr)
    if a.ndim not in (2, 3):
        return arr
    h, w = int(a.shape[0]), int(a.shape[1])
    if w < 2 or h < 2:
        return arr
    out_w, out_h = output_size(w, h, g)
    out_w = max(1, min(w, out_w))
    out_h = max(1, min(h, out_h))
    if a.dtype == np.uint8 and a.ndim == 3 and a.shape[2] == 3:
        return _transform_u8_rgb(a, g)
    # 16-bit 或灰度：逐通道 float32 变换，避免 Pillow 对 16-bit RGB 支持不完整
    maxval = 65535.0 if a.dtype == np.uint16 else (255.0 if a.dtype == np.uint8 else float(a.max() or 1))
    if a.ndim == 2:
        ch = _transform_channel_float(a.astype(np.float32), g, (out_w, out_h))
        return np.clip(np.round(ch), 0, maxval).astype(a.dtype)
    chans: list[np.ndarray] = []
    for k in range(a.shape[2]):
        ch = _transform_channel_float(a[..., k].astype(np.float32), g, (out_w, out_h))
        chans.append(np.clip(np.round(ch), 0, maxval).astype(a.dtype))
    return np.stack(chans, axis=2)
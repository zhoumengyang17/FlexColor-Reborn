"""14-bit 显影管线（0..16383 工作域）。

按公开逆向资料（flexdrum ``image-pipeline.md`` / 本项目逆向报告）重建
FlexColor 4.8 的逐行处理顺序：

1. 原始 14-bit 扫描行（3F 内就是 gamma-2 采样工作域，直接 ``>>2`` 进入）
2. 胶片修复（本项目未实现灰尘/划痕自动修复）
3. 三张 16384 项逐通道 LUT（顺序严格照逆向）：
   - ``LUT_c(x) = A_c( HS_c( GammaNeg_c(x) ) )``
   - ``A_c``：Gamma → Grad[master] → 负片曲线 master/RGB（仅彩色负片）
     → ``t + Grad[c](t) - Grad[c+3](t)`` → Contrast/Brightness → 灰点中性曲线
   - ``HS_c``：Highlight/Shadow/DotColor 线性拉伸（在 GammaNeg 之后、A_c 之前）
   - 采样后做斜率限制 ``LUT[i] ≤ LUT[i-1] + 64``
4. ColorMap14bit：6×6 ColorCorr + Saturation
5. ApplyYGrad：Lightness（仅正值且 ApplySliders）
6. Mirror → USM 锐化（带噪点阈值/暗部限制，可带彩色降噪）
7. 位深打包 / 灰度输出

所有公式来自公开逆向资料；``ColorCorr`` 的 6×6 区域矩阵与 Saturation、
``GammaNeg``、``CNegativeCurve``、``CHighShadow``、``CSinglePointCurve``、
USM 的二维高斯核/阈值表均按原式重建。
"""

from __future__ import annotations

import math
from functools import lru_cache
from typing import Any

import numpy as np

from . import settings as S

MAX14 = 16383
X14 = np.arange(16384, dtype=np.float64)

# 公开笔记给出的负片相切抛物线控制点（8-bit 坐标）
NEG_MASTER = (158.7, 100.6)
NEG_RGB = ((107.5, 145.1), (139.9, 124.5), (146.7, 90.4))


# ---------------------------------------------------------------------------
# 曲线 LUT
# ---------------------------------------------------------------------------

@lru_cache(maxsize=64)
def _gamma_lut(q: int) -> np.ndarray:
    """CGammaCurve：d=Gamma-1；d<1 时 d=1-0.8*(1-d)；y=trunc((x/16383)^(1/d)*16383)。"""
    g = q / 100.0
    d = g - 1.0
    if d < 1.0:
        d = 1.0 - 0.8 * (1.0 - d)
    if abs(d) < 1e-9:
        return np.arange(16384, dtype=np.uint16)
    d = max(d, 0.04)
    x = X14 / 16383.0
    y = np.floor(np.power(x, 1.0 / d) * 16383.0)
    return np.clip(y, 0, 16383).astype(np.uint16)


def gamma_lut(g: float) -> np.ndarray:
    return _gamma_lut(int(round(float(g) * 100)))


@lru_cache(maxsize=8)
def gamma_neg_lut(enhanced: bool = False) -> np.ndarray:
    """CGammaNegCurve：y=trunc((1-(x/D)^2)^5*16383)，D=16383 或 EnhancedShadow 时 17700。"""
    D = 17700.0 if enhanced else 16383.0
    t = np.clip(X14 / D, 0.0, 1.0)
    y = np.floor(np.power(1.0 - t * t, 5.0) * 16383.0)
    return np.clip(y, 0, 16383).astype(np.uint16)


def _two_parabola_lut(A: float, B: float) -> np.ndarray:
    """两段在 (A,B) 相切且斜率为 1 的抛物线（CNegativeCurve / CSinglePointCurve）。

    * x < A:  y = ((A-B)/A²)x² + x(1-(2A-2B)/A)；结果 ≤0 或 ≥16384 → 0
    * x >= A: u=x-A；y = ((A-B)/(16383-A)²)u² + u + B；越界 → 16384
    这是公开逆向里两个类共用的公式（0..16383 采样后截到 uint16）。
    """
    y = np.zeros(16384, dtype=np.float64)
    A = float(A)
    B = float(B)
    if A <= 0.0:
        # 点在最左：整条取右支，保持端点不炸
        return np.clip(np.full(16384, B, dtype=np.float64), 0, 16383).astype(np.uint16)
    if A >= 16383.0:
        A = 16382.999
    # x < A 左支
    ileft = int(math.ceil(A))  # 索引 0..ileft-1 满足 x<A（若 A 是整数则 x=A 走右支）
    if ileft > 0:
        xl = np.arange(ileft, dtype=np.float64)
        yl = ((A - B) / (A * A)) * xl * xl + xl * (1.0 - (2.0 * A - 2.0 * B) / A)
        yl = np.where((yl <= 0.0) | (yl >= 16384.0), 0.0, yl)
        y[:ileft] = yl
    if ileft < 16384:
        xr = np.arange(ileft, 16384, dtype=np.float64)
        u = xr - A
        yr = ((A - B) / ((16383.0 - A) ** 2)) * u * u + u + B
        yr = np.where((yr <= 0.0) | (yr >= 16384.0), 16384.0, yr)
        y[ileft:] = yr
    return np.clip(y, 0, 16383).astype(np.uint16)


@lru_cache(maxsize=64)
def _neg_curve_lut(a_x10: int, a_y10: int) -> np.ndarray:
    return _two_parabola_lut(a_x10 / 10.0 * 64.0, a_y10 / 10.0 * 64.0)


def negative_curve_lut(a_x10: int, a_y10: int) -> np.ndarray:
    """CNegativeCurve：参数以 8-bit 的 0.1 单位传入（如 107.5 → 1075）。"""
    return _neg_curve_lut(int(a_x10), int(a_y10))


@lru_cache(maxsize=128)
def _point_curve_table(points_key: tuple[tuple[int, int], ...]) -> np.ndarray:
    """CPointCurve：<3 点或全 X==Y 时分段线性，否则整条 n-1 次 Bezier。返回 256 项表。"""
    pts = [(int(x), int(y)) for x, y in points_key]
    xs8 = np.arange(256, dtype=np.float64)
    # 首尾强制 (0,0)/(255,255)
    pts = [p for p in pts if 0 < p[0] < 255]
    pts = sorted([(0, 0)] + pts + [(255, 255)], key=lambda p: p[0])
    # 去掉重复 X（保留最后出现的）
    dedup: list[tuple[int, int]] = []
    for p in pts:
        if dedup and dedup[-1][0] == p[0]:
            dedup[-1] = p
        else:
            dedup.append(p)
    pts = dedup
    if len(pts) < 3 or all(x == y for x, y in pts):
        px = [p[0] for p in pts]
        py = [p[1] for p in pts]
        return np.interp(xs8, px, py)
    ctrl = np.array(pts, dtype=np.float64)
    n = len(ctrl) - 1
    ts = np.linspace(0.0, 1.0, 2049)
    # Bernstein 基
    bx = np.zeros_like(ts)
    by = np.zeros_like(ts)
    for i in range(n + 1):
        bern = math.comb(n, i) * (ts ** i) * ((1.0 - ts) ** (n - i))
        bx += bern * ctrl[i, 0]
        by += bern * ctrl[i, 1]
    if np.all(np.diff(bx) >= -1e-7):
        table = np.interp(xs8, bx, by)
    else:
        # x 不单调时退化为分段线性，保证 LUT 可用
        table = np.interp(xs8, ctrl[:, 0], ctrl[:, 1])
    return np.clip(table, 0.0, 255.0)


@lru_cache(maxsize=256)
def _gradation_lut14(points_key: tuple[tuple[int, int], ...]) -> np.ndarray:
    table = _point_curve_table(points_key)  # 8-bit 域（X/Y 均 0..255）
    # 输入是 14-bit（0..16383）：先换算到 8-bit 域查曲线，再把输出放大到 14-bit
    x8 = X14 * (255.0 / 16383.0)
    y = np.interp(x8, np.arange(256, dtype=np.float64), table / 255.0 * 16383.0)
    return np.clip(np.floor(y + 0.5), 0, 16383).astype(np.uint16)


def gradation_lut14(corr: dict[str, Any], i: int) -> np.ndarray:
    pts = S.gradation_points(corr, i)
    key = tuple((x, y) for x, y, _dy in pts)
    if not key:
        return np.arange(16384, dtype=np.uint16)
    return _gradation_lut14(key)


def point_curve_eval(points: list[tuple[int, int]], x: float) -> float:
    """供测试/前端对照：在 8-bit 域计算点曲线。"""
    key = tuple((int(px), int(py)) for px, py in points)
    table = _point_curve_table(key)
    x = min(255.0, max(0.0, float(x)))
    i0 = int(math.floor(x))
    i1 = min(255, i0 + 1)
    t = x - i0
    return float(table[i0] * (1 - t) + table[i1] * t)


@lru_cache(maxsize=32)
def contrast_brightness_lut(contrast: int, brightness: int) -> np.ndarray:
    """CContrastCurve 原式：c=2*Contrast/50，b=Brightness/50（公开逆向确认）。"""
    contrast = max(-100, min(100, int(contrast)))
    brightness = max(-100, min(100, int(brightness)))
    if contrast == 0 and brightness == 0:
        return np.arange(16384, dtype=np.uint16)
    c = 2.0 * contrast / 50.0
    b = brightness / 50.0
    x = X14
    y = np.empty(16384, dtype=np.float64)
    lo = x < 8192.0
    klo = np.where(b > 0.0, x / 8192.0, 1.0)
    ylo = x + klo * b * 8192.0 + (x - 8192.0) * c * x / 16384.0
    khi = np.where(b <= 0.0, (16383.0 - x) / 8192.0, 1.0)
    yhi = x + khi * b * 8192.0 + (x - 8192.0) * c * (16384.0 - x) / 16384.0
    y[lo] = ylo[lo]
    y[~lo] = yhi[~lo]
    return np.clip(np.trunc(y), 0, 16383).astype(np.uint16)


def neutral_lut(neutral: int) -> np.ndarray:
    """单点灰点曲线的兼容封装：中性点 neutral 映射到 8192。"""
    x0 = float(neutral) / 64.0
    return _two_parabola_lut(x0 * 64.0, 128.0 * 64.0)


def _dotcolor4(corr: dict[str, Any]) -> tuple[list[int], list[int]]:
    v = corr.get("DotColor")
    lo = [0, 0, 0]
    hi = [255, 255, 255]
    if isinstance(v, (list, tuple)):
        vals = []
        for i in range(min(14, len(v))):
            try:
                vals.append(int(v[i]))
            except (TypeError, ValueError):
                vals.append(0)
        while len(vals) < 14:
            vals.append(0 if len(vals) < 7 else 255)
        lo = [max(0, min(255, x)) for x in vals[0:3]]
        hi = [max(0, min(255, x)) for x in vals[7:10]]
    return lo, hi


def _hs_params(corr: dict[str, Any], c: int) -> tuple[float, float, float, float]:
    """返回 (S, H, Dlo, Dhi) 供 CHighShadowCurve 使用。"""
    if not bool(corr.get("ApplyHistogram", True)):
        return 0.0, 16383.0, 0.0, 16383.0
    shadow = S.shadow4(corr)
    highlight = S.highlight4(corr)
    lo_dot, hi_dot = _dotcolor4(corr)
    S_h = float(max(0, min(16383, shadow[c + 1])))
    H_h = float(max(0, min(16383, highlight[c + 1])))
    if H_h <= S_h + 1:
        H_h = min(16383.0, S_h + 1.0)
    Dlo = float(lo_dot[c]) * 16383.0 / 255.0
    Dhi = float(hi_dot[c]) * 16383.0 / 255.0
    return S_h, H_h, Dlo, Dhi


def levels_lut(corr: dict[str, Any], c: int) -> np.ndarray:
    """CHighShadowCurve 的纯线性映射（不含 A_c；保留给外部测试/诊断）。"""
    S_h, H_h, Dlo, Dhi = _hs_params(corr, c)
    x = X14
    out = np.empty(16384, dtype=np.float64)
    out[x < S_h] = Dlo
    out[x >= H_h] = Dhi
    mid = (x >= S_h) & (x < H_h)
    t = (x[mid] - S_h) * 16383.0 / (H_h - S_h)
    out[mid] = Dlo + t * (Dhi - Dlo) / 16383.0
    return np.clip(np.trunc(out), 0, 16383).astype(np.uint16)


def _slope_limit(lut: np.ndarray, limit: int = 64) -> np.ndarray:
    """LUT[i+1] ≤ LUT[i] + 64，用累积最小值向量化。"""
    v = lut.astype(np.int64)
    ramp = np.arange(16384, dtype=np.int64) * limit
    out = np.minimum.accumulate(v - ramp) + ramp
    return np.clip(out, 0, 16383).astype(np.uint16)


# ---------------------------------------------------------------------------
# 最终 LUT 构建
# ---------------------------------------------------------------------------

@lru_cache(maxsize=64)
def _build_lut_triplet(key: tuple[Any, ...]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """key: (film, apply_curves, apply_hist, apply_sliders, gamma_q, grad_keys,
    contrast, brightness, neutral_on, gray, shadow, highlight, dotlo, dothi, enhanced)"""
    (film, apply_curves, apply_hist, apply_sliders, gamma_q, grad_keys,
     contrast, brightness, neutral_on, gray, shadow, highlight, dotlo, dothi,
     enhanced) = key
    x = X14

    # 7 张 Gradation LUT（点曲线）
    grad_luts: list[np.ndarray] = []
    for idx in range(7):
        pts = grad_keys[idx]
        if pts and apply_curves:
            grad_luts.append(_gradation_lut14(tuple(pts)))
        else:
            grad_luts.append(np.arange(16384, dtype=np.uint16))

    # --- A_c: 内层曲线（对每个通道分别构建）---
    # 公共前缀：Gamma → Grad[master]
    prefix = X14.copy()
    if apply_hist:
        prefix = gamma_lut(gamma_q / 100.0)[np.clip(prefix, 0, 16383).astype(np.int32)].astype(np.float64)
    if apply_curves:
        prefix = grad_luts[0][np.clip(prefix, 0, 16383).astype(np.int32)].astype(np.float64)

    cb_lut = contrast_brightness_lut(int(contrast), int(brightness)) if apply_sliders else None
    gn_lut = gamma_neg_lut(bool(enhanced))
    neg_master = _neg_curve_lut(int(round(NEG_MASTER[0] * 10)), int(round(NEG_MASTER[1] * 10)))
    # 灰点中性曲线：x0 = Gray[c]，y0 = mean(Gray[R,G,B])
    mean_gray = (gray[1] + gray[2] + gray[3]) / 3.0
    neutral_luts = []
    for c in range(3):
        if apply_hist and neutral_on:
            neutral_luts.append(_two_parabola_lut(gray[c + 1] * 64.0, mean_gray * 64.0))
        else:
            neutral_luts.append(None)

    t_after_neg: list[np.ndarray] = []
    for c in range(3):
        v = prefix.copy()
        if film == S.FILM_COLOR_NEGATIVE:
            # 负片曲线 master，再按通道曲线（都不受 ApplyCurves 控制）
            v = neg_master[np.clip(v, 0, 16383).astype(np.int32)].astype(np.float64)
            ax, ay = NEG_RGB[c]
            nc = _neg_curve_lut(int(round(ax * 10)), int(round(ay * 10)))
            v = nc[np.clip(v, 0, 16383).astype(np.int32)].astype(np.float64)
        # Grad[c] (RGB) op1 与 Grad[c+3] (CMY) op2：acc = t + grad_rgb(t) - grad_cmy(t)
        if apply_curves:
            ti = np.clip(v, 0, 16383).astype(np.int32)
            rgb_g = grad_luts[1 + c][ti].astype(np.float64)
            cmy_g = grad_luts[4 + c][ti].astype(np.float64)
            acc = v + rgb_g
            v = np.clip(acc - cmy_g, 0.0, 16383.0)
        t_after_neg.append(v)

    luts: list[np.ndarray] = []
    for c in range(3):
        v = t_after_neg[c]
        if apply_sliders and cb_lut is not None:
            v = cb_lut[np.clip(v, 0, 16383).astype(np.int32)].astype(np.float64)
        nl = neutral_luts[c]
        if nl is not None:
            v = nl[np.clip(v, 0, 16383).astype(np.int32)].astype(np.float64)
        A_c = np.clip(np.trunc(v), 0.0, 16383.0).astype(np.uint16)

        # --- HS_c( GammaNeg_c(x) ) ---
        if film in (S.FILM_COLOR_NEGATIVE, S.FILM_BW_NEGATIVE):
            gin = gn_lut[np.clip(x, 0, 16383).astype(np.int32)].astype(np.float64)
        else:
            gin = x

        if apply_hist:
            S_h = float(max(0, min(16383, shadow[c + 1])))
            H_h = float(max(0, min(16383, highlight[c + 1])))
            if H_h <= S_h + 1.0:
                H_h = min(16383.0, S_h + 1.0)
            Dlo = float(dotlo[c]) * 16383.0 / 255.0
            Dhi = float(dothi[c]) * 16383.0 / 255.0
        else:
            S_h, H_h, Dlo, Dhi = 0.0, 16383.0, 0.0, 16383.0

        out = np.empty(16384, dtype=np.float64)
        below = gin < S_h
        above = gin >= H_h
        mid = ~(below | above)
        out[below] = Dlo
        out[above] = Dhi
        if np.any(mid):
            tmid = np.trunc((gin[mid] - S_h) * 16383.0 / (H_h - S_h))
            tmid = np.clip(tmid, 0, 16383).astype(np.int32)
            out[mid] = Dlo + A_c[tmid].astype(np.float64) * (Dhi - Dlo) / 16383.0
        lut = np.clip(np.trunc(out), 0.0, 16383.0).astype(np.uint16)
        luts.append(_slope_limit(lut))
    return tuple(luts)  # type: ignore[return-value]


def build_luts(corr: dict[str, Any], *, neutral_on: bool = True) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    film = S.film_type(corr)
    apply_curves = bool(corr.get("ApplyCurves", True))
    apply_hist = bool(corr.get("ApplyHistogram", True))
    apply_sliders = bool(corr.get("ApplySliders", True))
    gamma_q = int(round(S.gamma(corr) * 100))
    grad_keys = []
    for i in range(7):
        pts = S.gradation_points(corr, i)
        grad_keys.append(tuple((x, y) for x, y, _dy in pts))
    contrast = int(corr.get("Contrast", 0) or 0)
    brightness = int(corr.get("Brightness", 0) or 0)
    gray = S.gray4(corr)
    shadow = S.shadow4(corr)
    highlight = S.highlight4(corr)
    dotlo, dothi = _dotcolor4(corr)
    key = (
        film, apply_curves, apply_hist, apply_sliders, gamma_q, tuple(grad_keys),
        contrast, brightness, bool(neutral_on), tuple(gray), tuple(shadow),
        tuple(highlight), tuple(dotlo), tuple(dothi), bool(corr.get("EnhancedShadow", False)),
    )
    return _build_lut_triplet(key)


def apply_tone(raw: np.ndarray, corr: dict[str, Any]) -> np.ndarray:
    luts = build_luts(corr)
    idx = np.clip(raw, 0, 16383).astype(np.int32)
    out = np.empty(raw.shape, dtype=np.uint16)
    for c in range(3):
        out[..., c] = luts[c][idx[..., c]]
    return out


# ---------------------------------------------------------------------------
# 色彩映射 / 亮度 / 模糊 / USM
# ---------------------------------------------------------------------------

def apply_color_map(img: np.ndarray, corr: dict[str, Any]) -> np.ndarray:
    """ColorMap14bit：六色区域 6×6 ColorCorr + Saturation（公开逆向原式）。"""
    cc = S.color_corr(corr)
    sat = int(corr.get("Saturation", 0) or 0)
    apply_cc = bool(corr.get("ApplyCC", True))
    if not apply_cc or (not any(int(x) for x in cc) and sat == 0):
        return img
    c = np.asarray(cc, dtype=np.float64).reshape(6, 6)
    S_ = float(sat)
    # 三个通道的六项权重系数（行=R,G,B,C,M,Y；列=R,G,B,C,M,Y）
    kr = np.array([
        c[0, 1] + c[0, 2] + c[0, 3],
        c[1, 1] + c[1, 2] + c[1, 3] + S_,
        c[2, 1] + c[2, 2] + c[2, 3] + S_,
        c[3, 1] + c[3, 2] + c[3, 3] + S_,
        c[4, 1] + c[4, 2] + c[4, 3],
        c[5, 1] + c[5, 2] + c[5, 3],
    ]) / 100.0
    kg = np.array([
        c[0, 0] + c[0, 2] + c[0, 4] + S_,
        c[1, 0] + c[1, 2] + c[1, 4],
        c[2, 0] + c[2, 2] + c[2, 4] + S_,
        c[3, 0] + c[3, 2] + c[3, 4],
        c[4, 0] + c[4, 2] + c[4, 4] + S_,
        c[5, 0] + c[5, 2] + c[5, 4],
    ]) / 100.0
    kb = np.array([
        c[0, 0] + c[0, 1] + c[0, 5] + S_,
        c[1, 0] + c[1, 1] + c[1, 5] + S_,
        c[2, 0] + c[2, 1] + c[2, 5],
        c[3, 0] + c[3, 1] + c[3, 5],
        c[4, 0] + c[4, 1] + c[4, 5],
        c[5, 0] + c[5, 1] + c[5, 5] + S_,
    ]) / 100.0
    h, w = img.shape[:2]
    out = np.empty_like(img, dtype=np.uint16)
    # 分块控制内存：每块约 1M 像素
    rows_per = max(1, min(h, 1_000_000 // max(1, w)))
    for y0 in range(0, h, rows_per):
        y1 = min(h, y0 + rows_per)
        blk = img[y0:y1].astype(np.float64)
        r = blk[..., 0]
        g = blk[..., 1]
        b = blk[..., 2]
        wR = np.maximum(0.0, r - np.maximum(g, b))
        wG = np.maximum(0.0, g - np.maximum(r, b))
        wB = np.maximum(0.0, b - np.maximum(r, g))
        wC = np.maximum(0.0, np.minimum(g, b) - r)
        wM = np.maximum(0.0, np.minimum(r, b) - g)
        wY = np.maximum(0.0, np.minimum(r, g) - b)
        dr = wR * kr[0] + wG * kr[1] + wB * kr[2] + wC * kr[3] + wM * kr[4] + wY * kr[5]
        dg = wR * kg[0] + wG * kg[1] + wB * kg[2] + wC * kg[3] + wM * kg[4] + wY * kg[5]
        db = wR * kb[0] + wG * kb[1] + wB * kb[2] + wC * kb[3] + wM * kb[4] + wY * kb[5]
        r2 = np.trunc(r - dr)
        g2 = np.trunc(g - dg)
        b2 = np.trunc(b - db)
        blk[..., 0] = np.clip(r2, 0.0, 16383.0)
        blk[..., 1] = np.clip(g2, 0.0, 16383.0)
        blk[..., 2] = np.clip(b2, 0.0, 16383.0)
        out[y0:y1] = blk.astype(np.uint16)
    return out


@lru_cache(maxsize=64)
def _lightness_lut(lightness: int) -> np.ndarray:
    """ApplyYGrad 的 CPointCurve：(0,0),(2,2+trunc(L*250/100)),(50,50),(255,255)。"""
    L = max(0, min(100, int(lightness)))
    y2 = 2 + int(L * 250 / 100)
    key = ((0, 0), (2, y2), (50, 50), (255, 255))
    return _gradation_lut14(key)


def apply_lightness(img: np.ndarray, lightness: int) -> np.ndarray:
    if int(lightness) <= 0:
        return img
    lut = _lightness_lut(int(lightness))
    h, w = img.shape[:2]
    out = np.empty_like(img, dtype=np.uint16)
    rows_per = max(1, min(h, 1_000_000 // max(1, w)))
    for y0 in range(0, h, rows_per):
        y1 = min(h, y0 + rows_per)
        blk = img[y0:y1].astype(np.int32)
        # CColorManager::RGBToY：0.333 三通道等权整数
        Y = (333 * blk[..., 0] + 333 * blk[..., 1] + 333 * blk[..., 2]) // 1000
        Y = np.clip(Y, 0, 16383)
        delta = lut[Y].astype(np.int32) - Y
        blk = blk + delta[..., None]
        out[y0:y1] = np.clip(blk, 0, 16383).astype(np.uint16)
    return out


def mirror_image(img: np.ndarray) -> np.ndarray:
    return np.ascontiguousarray(img[:, ::-1, :])


def _blur_axis(a: np.ndarray, kernel: np.ndarray, axis: int) -> np.ndarray:
    r = len(kernel) // 2
    if axis == 0:
        pad = np.pad(a, ((r, r), (0, 0)), mode="edge")
        out = np.zeros_like(a, dtype=np.float32)
        h = a.shape[0]
        for i, k in enumerate(kernel):
            out += k * pad[i:i + h, :]
        return out
    pad = np.pad(a, ((0, 0), (r, r)), mode="edge")
    out = np.zeros_like(a, dtype=np.float32)
    w = a.shape[1]
    for i, k in enumerate(kernel):
        out += k * pad[:, i:i + w]
    return out


def gaussian_blur(a: np.ndarray, sigma: float, *, exp_half: bool = True) -> np.ndarray:
    sigma = float(sigma)
    if sigma < 0.05:
        return a.astype(np.float32, copy=True)
    r = max(1, int(math.ceil(3.0 * sigma)))
    xs = np.arange(-r, r + 1, dtype=np.float64)
    if exp_half:
        kernel = np.exp(-0.5 * (xs / sigma) ** 2)
    else:
        kernel = np.exp(-((xs / sigma) ** 2))
    kernel /= kernel.sum()
    out = _blur_axis(a.astype(np.float32), kernel, axis=0)
    out = _blur_axis(out, kernel, axis=1)
    return out


def _usm_kernel(radius: int) -> np.ndarray:
    """CalcMatrix：sigma = radius/10（满分辨率）；w(x)=exp(-(x/sigma)^2)，
    x=-4..4，保留 trunc(10000*w)>1000 的 tap，不足 3 个退回 x=-1..1。"""
    sigma = max(0.05, float(radius) / 10.0)
    xs = list(range(-4, 5))
    taps = []
    for x in xs:
        w = math.exp(-((float(x) / sigma) ** 2)) if sigma > 0 else 1.0
        ki = int(w * 10000.0)
        if ki > 1000:
            taps.append((x, w))
    if len(taps) < 3:
        taps = [(-1, math.exp(-((1.0 / sigma) ** 2))), (0, 1.0),
                (1, math.exp(-((1.0 / sigma) ** 2)))]
        # sigma 很小时保留三抽头高斯归一
        s = sum(w for _, w in taps)
        taps = [(x, w / s) for x, w in taps]
    else:
        s = sum(w for _, w in taps)
        taps = [(x, w / s) for x, w in taps]
    return np.array([w for _, w in taps], dtype=np.float64)


def _usm_apply_blur(a: np.ndarray, kernel: np.ndarray) -> np.ndarray:
    """与 gaussian_blur 相同但可传入任意对称核。"""
    return _blur_axis(_blur_axis(a.astype(np.float32), kernel.astype(np.float32), axis=0),
                      kernel.astype(np.float32), axis=1)


def _usm_amount_table(amount: int, dark_limit: int) -> np.ndarray:
    """CalcAmountTab：A<1 为常数，否则两段二次曲线（公开逆向原式）。"""
    A = int(amount)
    if A < 1:
        return np.full(16384, float(A), dtype=np.float64)
    Dc = min(max(0, int(dark_limit)), 16383)
    K = max(1000.0, min(10000.0, 1638400.0 / (A + 100.0)))
    g = (A + 100.0) / 16384.0
    x = X14
    tab = np.empty(16384, dtype=np.float64)
    if Dc > 0:
        vl = x < Dc
        xl = x[vl]
        f = ((3.0 * Dc - K) / (Dc * Dc)) * xl * xl + xl * (3.0 - (6.0 * Dc - 2.0 * K) / Dc)
        out = np.trunc(f * g - 100.0)
        out = np.where((f <= 0.0) | (f >= 16384.0), -100.0, out)
        tab[vl] = out
    e = 16383.0 - Dc
    vh = x >= Dc
    u = x[vh] - Dc
    if e > 1e-9:
        f2 = ((16383.0 - K - 3.0 * e) / (e * e)) * u * u + 3.0 * u + K
        out2 = np.trunc(f2 * g - 100.0)
        out2 = np.where((f2 <= 0.0) | (f2 >= 16384.0), float(A), out2)
        tab[vh] = out2
    else:
        tab[vh] = float(A)
    return tab


def _usm_noise_table(noise_limit: int) -> np.ndarray:
    N = max(0, int(noise_limit)) * 64
    if N <= 0:
        return np.full(16384, 255.0, dtype=np.float64)
    wdt = max(N >> 2, 128)
    d = np.arange(16384, dtype=np.float64)
    tab = np.full(16384, 255.0, dtype=np.float64)
    lo = N - wdt
    if lo > 0:
        tab[:lo] = 0.0
    seg = (d >= lo) & (d < N)
    tab[seg] = np.trunc((d[seg] - lo) * 255.0 / wdt)
    tab[d >= N] = 255.0
    return tab


def apply_usm(img: np.ndarray, amount: int, radius: int, dark_limit: int,
              noise_limit: int) -> np.ndarray:
    """USM：CCIR601 亮度 → 对称高斯 → 逐亮度阈值/暗部限制 → 三通道同加。"""
    if int(amount) == 0:
        return img
    x = img.astype(np.int32)
    h, w = img.shape[:2]
    out = np.empty_like(img, dtype=np.uint16)
    kernel = _usm_kernel(int(radius))
    r = len(kernel) // 2
    tab = _usm_amount_table(int(amount), int(dark_limit))
    noise_tab = _usm_noise_table(int(noise_limit))
    rows_per = max(1, min(h, 500_000 // max(1, w)))
    for y0 in range(0, h, rows_per):
        y1 = min(h, y0 + rows_per)
        # 带上下 halo 计算模糊，避免分块边界出现横向接痕
        e0 = max(0, y0 - r)
        e1 = min(h, y1 + r)
        blk = x[e0:e1]
        Y = (blk[..., 0] * 299 + blk[..., 1] * 587 + blk[..., 2] * 114) // 1000
        Yb = _usm_apply_blur(Y.astype(np.float32), kernel)
        lo = y0 - e0
        hi = lo + (y1 - y0)
        Yc = Y[lo:hi]
        Ybc = Yb[lo:hi]
        diff = Yc.astype(np.float64) - Ybc.astype(np.float64)
        ad = np.clip(np.abs(diff), 0, 16383).astype(np.int32)
        nz = noise_tab[ad]
        amt = tab[np.clip(Yc, 0, 16383)]
        delta = np.trunc(nz * amt * diff / 25500.0).astype(np.int32)
        res = x[y0:y1] + delta[..., None]
        out[y0:y1] = np.clip(res, 0, 16383).astype(np.uint16)
    return out


def apply_color_noise(img: np.ndarray, radius: int) -> np.ndarray:
    """彩色降噪（近似）：在 YCbCr 色度上做高斯平滑，保持亮度。"""
    if radius <= 0:
        return img
    x = img.astype(np.float32)
    r, g, b = x[..., 0], x[..., 1], x[..., 2]
    y = 0.299 * r + 0.587 * g + 0.114 * b
    cb = (b - y) * 0.564
    cr = (r - y) * 0.713
    sigma = max(0.2, float(radius) / 10.0)
    cb = gaussian_blur(cb, sigma)
    cr = gaussian_blur(cr, sigma)
    r2 = y + 1.403 * cr
    g2 = y - 0.344 * cb - 0.714 * cr
    b2 = y + 1.773 * cb
    return np.clip(np.rint(np.stack([r2, g2, b2], axis=-1)), 0, 16383).astype(np.uint16)


def develop(raw: np.ndarray, corr: dict[str, Any], *, mirror: bool = False,
            with_usm: bool = True, with_color_noise: bool = True) -> np.ndarray:
    """把 14-bit 工作域原始数据显影为 14-bit 成片数组（H×W×3 uint16）。"""
    raw = np.asarray(raw)
    if raw.ndim != 3 or raw.shape[2] != 3:
        raise ValueError("raw 必须是 H×W×3 数组")
    out = apply_tone(raw, corr)
    out = apply_color_map(out, corr)
    if bool(corr.get("ApplySliders", True)):
        lightness = int(corr.get("Lightness", 0) or 0)
        if lightness > 0:
            out = apply_lightness(out, lightness)
    if mirror:
        out = mirror_image(out)
    if with_usm and corr.get("ApplyUSM", True):
        amount = S.usm_amount(corr)
        if amount:
            out = apply_usm(out, amount, int(corr.get("USMRadius", 10) or 10),
                            int(corr.get("USMDarkLimit", 10) or 10),
                            int(corr.get("USMNoiseLimit", 0) or 0))
    if with_color_noise and corr.get("ApplyColorNoise", False):
        r = int(corr.get("ColorNoiseRadius", 0) or 0)
        if r > 0:
            out = apply_color_noise(out, r)
    return out


def develop_setting(raw: np.ndarray, setting: dict[str, Any], **kwargs: Any) -> np.ndarray:
    corr = setting.get("ImageCorrection") or {}
    desc = setting.get("ImageDescription") or {}
    mirror = bool(desc.get("Mirror", False))
    return develop(raw, corr, mirror=mirror, **kwargs)


# ---------------------------------------------------------------------------
# 打包 / 下采样 / 统计
# ---------------------------------------------------------------------------

def luma14(dev: np.ndarray) -> np.ndarray:
    """CColorManager::RGBToGray：0.2125R + 0.7154G + 0.0721B，截断到 14-bit。"""
    x = dev.astype(np.float32)
    y = 0.2125 * x[..., 0] + 0.7154 * x[..., 1] + 0.0721 * x[..., 2]
    return np.clip(np.trunc(y), 0, 16383).astype(np.uint16)


def pack_rgb(dev: np.ndarray, bits: int) -> np.ndarray:
    if bits == 8:
        return (np.clip(dev, 0, 16383).astype(np.uint16) >> 6).astype(np.uint8)
    if bits == 16:
        v = np.clip(dev, 0, 16383).astype(np.uint32)
        return ((v << 2) | (v >> 12)).astype(np.uint16)
    raise ValueError("bits 仅支持 8 或 16")


def pack_output(dev: np.ndarray, corr: dict[str, Any], bits: int = 8) -> np.ndarray:
    """按 Mode 打包：RGB 8/16 或 Gray 8/16。返回 H×W×3 或 H×W 数组。"""
    mode_v = S.mode(corr)
    if mode_v in (2, 3, 5):
        y = luma14(dev)
        if mode_v == 3:  # line-art：阈值二值化
            th = int(corr.get("Threshold", 128) or 128) << 6
            y = np.where(y > th, 16383, 0).astype(np.uint16)
        return pack_rgb(np.repeat(y[..., None], 3, axis=2), bits)[..., 0]
    return pack_rgb(dev, bits)


def downscale_to(arr: np.ndarray, w: int, h: int, max_value: int = 16383) -> np.ndarray:
    """盒式滤波下采样到 w×h（uint16 14/16-bit 友好）。"""
    from PIL import Image

    w = max(1, min(int(w), arr.shape[1]))
    h = max(1, min(int(h), arr.shape[0]))
    if w == arr.shape[1] and h == arr.shape[0]:
        return arr.astype(np.uint16, copy=True)
    chans = []
    for c in range(3):
        f = Image.fromarray(arr[..., c].astype(np.float32), mode="F")
        chans.append(np.asarray(f.resize((w, h), Image.Resampling.BOX)))
    out = np.stack(chans, axis=-1)
    return np.clip(np.rint(out), 0, int(max_value)).astype(np.uint16)


def downscale_max_side(arr: np.ndarray, max_side: int, max_value: int = 16383) -> np.ndarray:
    h, w = arr.shape[:2]
    long_side = max(w, h)
    if long_side <= max_side:
        return arr.astype(np.uint16, copy=True)
    nw = max(1, round(w * max_side / long_side))
    nh = max(1, round(h * max_side / long_side))
    return downscale_to(arr, nw, nh, max_value=max_value)


def flexcolor_preview_size(width: int, height: int) -> tuple[int, int]:
    """`CalcPreviewResize`：d = max(w,h)//800 + 1，向上取偶；预览 = w//d, h//d。"""
    d = max(int(width), int(height)) // 800 + 1
    if d % 2 == 1:
        d += 1
    return max(1, width // d), max(1, height // d)


def histogram_from_dev(dev: np.ndarray) -> dict[str, Any]:
    """由 14-bit 成片（任意大小）计算 256 bin 直方图与剪切统计。"""
    d8 = (np.clip(dev, 0, 16383).astype(np.uint16) >> 6).astype(np.uint8)
    hists = []
    for c in range(3):
        hists.append(np.bincount(d8[..., c].ravel(), minlength=256).astype(np.int64).tolist())
    y8 = (luma14(dev) >> 6).astype(np.uint8)
    hl = np.bincount(y8.ravel(), minlength=256).astype(np.int64).tolist()
    total = int(d8.shape[0] * d8.shape[1])
    clipped_lo = float(np.count_nonzero(np.all(dev <= 1, axis=-1))) / max(total, 1)
    clipped_hi = float(np.count_nonzero(np.any(dev >= 16382, axis=-1))) / max(total, 1)
    return {
        "bins": 256, "r": hists[0], "g": hists[1], "b": hists[2], "l": hl,
        "clipped_shadow": round(clipped_lo, 5), "clipped_highlight": round(clipped_hi, 5),
    }


def stats_from_dev(dev: np.ndarray) -> dict[str, Any]:
    x = dev.astype(np.float64)
    means = [float(x[..., c].mean()) / 16383.0 for c in range(3)]
    return {
        "mean8": [round(m * 255.0, 2) for m in means],
        "mean14": [round(m * 16383.0, 1) for m in means],
        "max14": int(dev.max()) if dev.size else 0,
        "min14": int(dev.min()) if dev.size else 0,
    }


def auto_levels(raw: np.ndarray, corr: dict[str, Any], low_pct: float = 0.5,
                high_pct: float = 99.5) -> dict[str, Any]:
    """按直方图取百分位生成 Shadow / Highlight（64 的倍数，便于二进制保存）。"""
    import copy

    c = copy.deepcopy(corr)
    film = S.film_type(c)
    step = max(1, int(raw.shape[0] * raw.shape[1] // 200_000))
    sample = raw[::step if step > 1 else 1, ::step if step > 1 else 1, :].reshape(-1, 3)
    if film == S.FILM_BW_NEGATIVE:
        lum = (0.299 * sample[:, 0] + 0.587 * sample[:, 1] + 0.114 * sample[:, 2])
        lo = int(np.percentile(lum, low_pct))
        hi = int(np.percentile(lum, high_pct))
        sh = [lo] * 4
        hl = [hi] * 4
    else:
        sh = [0] * 4
        hl = [0] * 4
        for ch in range(3):
            col = sample[:, ch].astype(np.float64)
            lo = int(np.percentile(col, low_pct))
            hi = int(np.percentile(col, high_pct))
            if film == S.FILM_COLOR_NEGATIVE:
                shv, hlv = 16383 - hi, 16383 - lo
            else:
                shv, hlv = lo, hi
            sh[ch + 1] = int(round(shv / 64.0)) * 64
            hl[ch + 1] = int(round(hlv / 64.0)) * 64
        sh[0] = int(round(sum(sh[1:]) / 3 / 64.0)) * 64
        hl[0] = int(round(sum(hl[1:]) / 3 / 64.0)) * 64
    for ch in range(4):
        sh[ch] = max(0, min(16320, sh[ch]))
        hl[ch] = max(sh[ch] + 256, min(16383, hl[ch]))
    c["Shadow"], c["Highlight"] = sh, hl
    c["Gray"] = [128, 128, 128, 128]
    return c
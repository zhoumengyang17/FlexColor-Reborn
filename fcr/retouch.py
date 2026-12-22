"""本地灰尘 / 划痕手动修复：内容感知修复画笔（heal）与仿制图章（clone）。

不依赖 OpenCV / SciPy，也不需要下载模型：
* ``heal``（修复画笔）：在笔画周围寻找颜色与纹理最接近的邻近区域作为修复源，
  对齐环带均值后按羽化蒙版混合，适合灰尘点、细小划痕。
* ``clone``（仿制图章）：从用户指定的取样点（Alt + 点击）按固定偏移复制像素，
  适合较大污点或需要精确控制的区域。
* 坐标均为相对输出画幅（几何变换之后）的 0..1 归一化值；半径 ``r`` 是相对图像宽度的比例，
  因此同一组笔画在预览与全分辨率导出上保持相同位置与比例。
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np

MAX_STROKES = 240
MAX_POINTS = 600
MIN_R = 0.0004
MAX_R = 0.15


def _clamp01(v: Any, default: float = 0.0) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(x):
        return default
    return max(0.0, min(1.0, x))


def normalize_stroke(raw: Any) -> dict[str, Any] | None:
    """校验并整理一笔修复；无效返回 None。"""
    if not isinstance(raw, dict):
        return None
    mode = str(raw.get("mode") or "heal").lower()
    if mode not in ("heal", "clone"):
        mode = "heal"
    try:
        r = float(raw.get("r", raw.get("radius", 0.008)))
    except (TypeError, ValueError):
        r = 0.008
    if not math.isfinite(r):
        r = 0.008
    r = max(MIN_R, min(MAX_R, r))
    pts_raw = raw.get("points")
    if not isinstance(pts_raw, list) or not pts_raw:
        return None
    pts: list[list[float]] = []
    for p in pts_raw[:MAX_POINTS]:
        if isinstance(p, (list, tuple)) and len(p) >= 2:
            x, y = _clamp01(p[0], -1.0), _clamp01(p[1], -1.0)
            if x < 0 or y < 0:
                continue
            pts.append([round(x, 5), round(y, 5)])
        elif isinstance(p, dict):
            x, y = _clamp01(p.get("x"), -1.0), _clamp01(p.get("y"), -1.0)
            if x < 0 or y < 0:
                continue
            pts.append([round(x, 5), round(y, 5)])
    if not pts:
        return None
    out: dict[str, Any] = {"mode": mode, "r": round(r, 5), "points": pts}
    if mode == "clone":
        src = raw.get("src")
        if not (isinstance(src, (list, tuple)) and len(src) >= 2):
            return None
        sx, sy = _clamp01(src[0], -1.0), _clamp01(src[1], -1.0)
        if sx < 0 or sy < 0:
            return None
        out["src"] = [round(sx, 5), round(sy, 5)]
    return out


def normalize_heal(raw: Any) -> dict[str, Any]:
    src = raw if isinstance(raw, dict) else {}
    strokes_raw = src.get("strokes") if isinstance(src.get("strokes"), list) else []
    strokes: list[dict[str, Any]] = []
    for s in strokes_raw[-MAX_STROKES:]:
        ns = normalize_stroke(s)
        if ns is not None:
            strokes.append(ns)
    return {"enabled": bool(src.get("enabled", True)), "strokes": strokes}


def _points_px(points: list[list[float]], w: int, h: int) -> np.ndarray:
    arr = np.asarray(points, dtype=np.float64)
    arr[:, 0] = arr[:, 0] * (w - 1)
    arr[:, 1] = arr[:, 1] * (h - 1)
    return arr


def _dist_field(xs: np.ndarray, ys: np.ndarray, pts: np.ndarray) -> np.ndarray:
    """网格点到折线（或单点）的最短欧氏距离；xs/ys 为同形网格。"""
    if len(pts) == 1:
        dx = xs - pts[0, 0]
        dy = ys - pts[0, 1]
        return np.hypot(dx, dy)
    best = np.full(xs.shape, np.inf, dtype=np.float32)
    for i in range(len(pts) - 1):
        ax, ay = pts[i]
        bx, by = pts[i + 1]
        vx, vy = bx - ax, by - ay
        denom = vx * vx + vy * vy
        if denom < 1e-9:
            d = np.hypot(xs - ax, ys - ay)
        else:
            t = np.clip(((xs - ax) * vx + (ys - ay) * vy) / denom, 0.0, 1.0)
            d = np.hypot(xs - (ax + t * vx), ys - (ay + t * vy))
        best = np.minimum(best, d)
    return best


def _smoothstep(x: np.ndarray) -> np.ndarray:
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3.0 - 2.0 * x)


def _shift_bounds(bx0: int, by0: int, bx1: int, by1: int, dx: int, dy: int,
                  w: int, h: int) -> tuple[int, int] | None:
    """给定目标框与期望偏移，保证供体框完整落在图像内；不可行返回 None。"""
    # 需要 bx0+dx >= 0, bx1+dx <= w
    lo_dx, hi_dx = -bx0, w - bx1
    lo_dy, hi_dy = -by0, h - by1
    if lo_dx > hi_dx or lo_dy > hi_dy:
        return None
    return max(lo_dx, min(hi_dx, dx)), max(lo_dy, min(hi_dy, dy))


def _heal_candidates(r: float, pts: np.ndarray) -> list[tuple[int, int]]:
    """围绕笔画生成候选供体偏移（沿法线、水平、垂直与对角线）。"""
    if len(pts) >= 2:
        vx = float(pts[-1, 0] - pts[0, 0])
        vy = float(pts[-1, 1] - pts[0, 1])
        ln = math.hypot(vx, vy) or 1.0
        n1, n2 = -vy / ln, vx / ln
    else:
        n1, n2 = 1.0, 0.0
    dirs = [(n1, n2), (-n1, -n2), (1.0, 0.0), (-1.0, 0.0), (0.0, 1.0), (0.0, -1.0),
            (0.7071, 0.7071), (-0.7071, 0.7071), (0.7071, -0.7071), (-0.7071, -0.7071)]
    seen: set[tuple[int, int]] = set()
    out: list[tuple[int, int]] = []
    for mult in (2.6, 4.2, 6.0):
        dist = max(4.0, r * mult)
        for ux, uy in dirs:
            # 用整像素，避免供体位移后出现亚像素模糊
            dx, dy = int(round(ux * dist)), int(round(uy * dist))
            if dx == 0 and dy == 0:
                continue
            key = (dx, dy)
            if key in seen:
                continue
            seen.add(key)
            out.append(key)
    return out


def _apply_one(arr: np.ndarray, stroke: dict[str, Any]) -> np.ndarray:
    h, w = int(arr.shape[0]), int(arr.shape[1])
    if w < 2 or h < 2:
        return arr
    pts = _points_px(stroke["points"], w, h)
    radius = max(1.2, float(stroke["r"]) * w)
    radius = min(radius, 0.45 * min(w, h))
    pad = int(math.ceil(radius * 2.6)) + 2
    bx0 = max(0, int(math.floor(pts[:, 0].min())) - pad)
    bx1 = min(w, int(math.ceil(pts[:, 0].max())) + pad + 1)
    by0 = max(0, int(math.floor(pts[:, 1].min())) - pad)
    by1 = min(h, int(math.ceil(pts[:, 1].max())) + pad + 1)
    if bx1 - bx0 < 2 or by1 - by0 < 2:
        return arr
    bh, bw = by1 - by0, bx1 - bx0
    xs, ys = np.meshgrid(np.arange(bx0, bx1, dtype=np.float32),
                         np.arange(by0, by1, dtype=np.float32))
    dist = _dist_field(xs, ys, pts)
    feather = max(0.75, radius * 0.38)
    alpha = _smoothstep((radius - dist) / feather)
    if float(alpha.max()) <= 0.0:
        return arr
    alpha = alpha.astype(np.float32)

    target = arr[by0:by1, bx0:bx1]
    target_f = target.astype(np.float32)
    mode = stroke.get("mode", "heal")
    if mode == "clone":
        sx, sy = stroke["src"]
        # 固定偏移仿制：逐像素按「笔画起点 → 取样点」偏移取值；
        # 供体越界的像素不做修改（保持固定偏移，不挪动供体窗口）。
        gx = xs + (sx * (w - 1) - pts[0, 0])
        gy = ys + (sy * (h - 1) - pts[0, 1])
        valid = (gx >= 0) & (gx <= w - 1) & (gy >= 0) & (gy <= h - 1)
        ix = np.clip(np.rint(gx).astype(np.int32), 0, w - 1)
        iy = np.clip(np.rint(gy).astype(np.int32), 0, h - 1)
        donor_f = arr[iy, ix].astype(np.float32)
        alpha = (alpha * valid.astype(np.float32)).astype(np.float32)
        shift = 0.0
        if float(alpha.max()) <= 0.0:
            return arr
    else:
        ring = (dist > radius * 1.02) & (dist <= radius * 2.1)
        if int(ring.sum()) < 8:
            ring = dist > radius * 0.9
        if int(ring.sum()) < 4:
            return arr
        target_ring = target_f[ring]
        t_mean = target_ring.mean(axis=0)
        t_std = target_ring.std(axis=0)
        best_score = float("inf")
        best: tuple[int, int, np.ndarray] | None = None
        for cdx, cdy in _heal_candidates(radius, pts):
            fixed = _shift_bounds(bx0, by0, bx1, by1, cdx, cdy, w, h)
            if fixed is None:
                continue
            cdx, cdy = fixed
            if cdx == 0 and cdy == 0:
                continue
            cand = arr[by0 + cdy:by1 + cdy, bx0 + cdx:bx1 + cdx]
            cand_f = cand.astype(np.float32)
            c_ring = cand_f[ring]
            diff_mean = np.abs(c_ring.mean(axis=0) - t_mean).sum()
            diff_std = np.abs(c_ring.std(axis=0) - t_std).sum()
            score = float(diff_mean + 0.35 * diff_std + 0.015 * radius * math.hypot(cdx, cdy) / max(1.0, radius))
            if score < best_score:
                best_score = score
                best = (cdx, cdy, cand_f)
        if best is None:
            return arr
        dx, dy, donor_f = best
        # 环带均值对齐：供体整体色偏与目标环带相同时 shift 为 0
        d_ring = donor_f[ring]
        shift = t_mean - d_ring.mean(axis=0)
        if target_f.ndim == 2:
            shift = float(shift)

    if target_f.ndim == 3:
        a = alpha[..., None]
        patch = np.clip(donor_f + shift, 0.0, 255.0 if arr.dtype == np.uint8 else 65535.0)
        blended = target_f * (1.0 - a) + patch * a
    else:
        patch = np.clip(donor_f + shift, 0.0, 255.0 if arr.dtype == np.uint8 else 65535.0)
        blended = target_f * (1.0 - alpha) + patch * alpha
    out = arr.copy()
    out[by0:by1, bx0:bx1] = np.clip(np.round(blended), 0, 255 if arr.dtype == np.uint8 else 65535).astype(arr.dtype)
    return out


def apply_strokes(arr: np.ndarray, strokes: list[dict[str, Any]] | None,
                  enabled: bool = True) -> np.ndarray:
    """按顺序把所有修复笔应用到打包后的图像（原地不改输入，返回新数组）。"""
    if arr is None or not enabled or not strokes:
        return arr
    out = np.asarray(arr)
    if out.ndim not in (2, 3):
        return arr
    for raw in strokes[:MAX_STROKES]:
        s = normalize_stroke(raw)
        if s is None:
            continue
        try:
            out = _apply_one(out, s)
        except Exception:  # noqa: BLE001 — 单笔异常不应破坏整张导出
            try:
                import traceback
                traceback.print_exc()
            except Exception:
                pass
            continue
    return out
"""胶片收尾与镜头校正效果（非破坏、纯 NumPy + Pillow）。

包含：
* HSL 颜色混合器（8 个色段 + 主控）
* 黑白胶片渲染（Silver Efex 风格彩色滤镜）
* 局部对比 Structure / 柔焦辉光 Glow（Color Efex 风格）
* 镜头畸变与横向色差（DxO Perspective / 镜头校正风格）
* 胶片颗粒与暗角（Analog Efex 风格）
* 智能除尘（Dfine 风格启发式亮/暗斑检测 + 径向修补）
* 自动裁黑边 / 白边（画幅边缘校正）

所有参数在 ``FlexEdit["effects"]`` 中规范化保存；坐标与半径均为归一化值，
因此预览与全分辨率导出一致。
"""
from __future__ import annotations

import math
import re
from typing import Any

import numpy as np
from PIL import Image

try:  # Pillow >= 9.1
    _BILINEAR = Image.Resampling.BILINEAR
except AttributeError:  # pragma: no cover
    _BILINEAR = Image.BILINEAR

HSL_BANDS: tuple[str, ...] = ("red", "orange", "yellow", "green", "aqua", "blue", "purple", "magenta")
HSL_CENTERS: tuple[float, ...] = (0.0, 30.0, 60.0, 120.0, 180.0, 240.0, 280.0, 320.0)
MONO_FILTERS: tuple[str, ...] = ("none", "red", "orange", "yellow", "green", "blue")
MAX_DUST_SPOTS = 160
AI_DUST_ID_RE = re.compile(r"^[0-9a-f]{24}$")
AI_DUST_CATEGORIES: tuple[str, ...] = ("dust", "fibers", "scratches", "patches")
AI_DUST_MODES: tuple[str, ...] = ("auto", "bright", "dark")


def _int_nonneg(v: Any) -> int:
    try:
        return max(0, int(v))
    except (TypeError, ValueError):
        return 0


def default_ai_dust() -> dict[str, Any]:
    return {
        "enabled": False,
        "id": "",
        "width": 0,
        "height": 0,
        "preview_width": 0,
        "preview_height": 0,
        "mirror": False,
        "count": 0,
        "pixels": 0,
        "sensitivity": 1.0,
        "mode": "auto",
        "categories": list(AI_DUST_CATEGORIES),
        "runtime": "",
        "provider": "",
        "engine": "PURE Neg + film-dust + FibreNet",
        "by_kind": {},
        "stats": {},
    }


def _normalize_ai_dust(raw: Any) -> dict[str, Any]:
    out = default_ai_dust()
    src = raw if isinstance(raw, dict) else {}
    mid = str(src.get("id") or "").strip().lower()
    if not AI_DUST_ID_RE.fullmatch(mid):
        mid = ""
    out["id"] = mid
    out["enabled"] = bool(src.get("enabled", False)) and bool(mid)
    out["width"] = _int_nonneg(src.get("width"))
    out["height"] = _int_nonneg(src.get("height"))
    out["preview_width"] = _int_nonneg(src.get("preview_width"))
    out["preview_height"] = _int_nonneg(src.get("preview_height"))
    out["mirror"] = bool(src.get("mirror", False))
    out["count"] = _int_nonneg(src.get("count"))
    out["pixels"] = _int_nonneg(src.get("pixels"))
    out["sensitivity"] = round(_num(src.get("sensitivity", 1.0), 1.0, 0.5, 2.0), 3)
    mode = str(src.get("mode") or "auto").lower()
    out["mode"] = mode if mode in AI_DUST_MODES else "auto"
    cats_raw = src.get("categories")
    cats = [c for c in AI_DUST_CATEGORIES
            if isinstance(cats_raw, list) and c in cats_raw]
    out["categories"] = cats or list(AI_DUST_CATEGORIES)
    rt = str(src.get("runtime") or "").strip().lower()
    out["runtime"] = rt if rt in ("onnx", "coreml") else ""
    out["provider"] = str(src.get("provider") or "").strip()[:24]
    by_kind = src.get("by_kind") if isinstance(src.get("by_kind"), dict) else {}
    out["by_kind"] = {str(k)[:24]: _int_nonneg(v) for k, v in list(by_kind.items())[:12]}
    st = src.get("stats") if isinstance(src.get("stats"), dict) else {}
    stats: dict[str, Any] = {}
    for key in ("working_factor", "healed", "healed_pixels", "protected_scene_pixels",
                "protected_frame_pixels", "protected_twin_rail_pixels", "eyes_found"):
        if key in st:
            stats[key] = _int_nonneg(st.get(key))
    if "learned_fibre_map" in st:
        stats["learned_fibre_map"] = bool(st.get("learned_fibre_map"))
    if "total_seconds" in st:
        stats["total_seconds"] = round(_num(st.get("total_seconds"), 0.0, 0.0, 3600.0), 2)
    pol = st.get("polarity")
    if isinstance(pol, list):
        vals = [str(x) for x in pol if str(x) in ("bright", "dark")][:2]
        if vals:
            stats["polarity"] = vals
    elif isinstance(pol, str) and pol in ("bright", "dark", "auto"):
        stats["polarity"] = pol
    out["stats"] = stats
    return out


def _num(v: Any, default: float, lo: float, hi: float) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(x):
        return default
    return max(lo, min(hi, x))


def _triple(raw: Any) -> dict[str, float]:
    src = raw if isinstance(raw, dict) else {}
    return {
        "h": round(_num(src.get("h", src.get("hue", 0)), 0.0, -100.0, 100.0), 3),
        "s": round(_num(src.get("s", src.get("sat", 0)), 0.0, -100.0, 100.0), 3),
        "l": round(_num(src.get("l", src.get("lum", 0)), 0.0, -100.0, 100.0), 3),
    }


def default_effects() -> dict[str, Any]:
    return {
        "hsl": {
            "master": {"h": 0.0, "s": 0.0, "l": 0.0},
            "bands": {name: {"h": 0.0, "s": 0.0, "l": 0.0} for name in HSL_BANDS},
        },
        "mono": {"enabled": False, "filter": "none", "contrast": 0.0},
        "finish": {"structure": 0.0, "glow": 0.0},
        "lens": {"distortion": 0.0, "ca": 0.0},
        "grain": {"enabled": True, "amount": 0.0, "size": 45.0, "roughness": 45.0},
        "vignette": {"enabled": True, "amount": 0.0, "midpoint": 50.0, "feather": 60.0},
        "dust": {"enabled": True, "spots": [], "ai": default_ai_dust()},
    }


def normalize_effects(raw: Any) -> dict[str, Any]:
    src = raw if isinstance(raw, dict) else {}
    out = default_effects()

    hsl_in = src.get("hsl") if isinstance(src.get("hsl"), dict) else {}
    out["hsl"]["master"] = _triple(hsl_in.get("master"))
    bands_in = hsl_in.get("bands") if isinstance(hsl_in.get("bands"), dict) else {}
    for name in HSL_BANDS:
        out["hsl"]["bands"][name] = _triple(bands_in.get(name, hsl_in.get(name)))

    mono_in = src.get("mono") if isinstance(src.get("mono"), dict) else {}
    flt = str(mono_in.get("filter") or "none").lower()
    if flt not in MONO_FILTERS:
        flt = "none"
    out["mono"] = {
        "enabled": bool(mono_in.get("enabled", False)),
        "filter": flt,
        "contrast": round(_num(mono_in.get("contrast", 0), 0.0, -100.0, 100.0), 3),
    }

    fin = src.get("finish") if isinstance(src.get("finish"), dict) else {}
    out["finish"] = {
        "structure": round(_num(fin.get("structure", 0), 0.0, -100.0, 100.0), 3),
        "glow": round(_num(fin.get("glow", 0), 0.0, 0.0, 100.0), 3),
    }

    lens = src.get("lens") if isinstance(src.get("lens"), dict) else {}
    out["lens"] = {
        "distortion": round(_num(lens.get("distortion", 0), 0.0, -100.0, 100.0), 3),
        "ca": round(_num(lens.get("ca", 0), 0.0, -100.0, 100.0), 3),
    }

    gr = src.get("grain") if isinstance(src.get("grain"), dict) else {}
    out["grain"] = {
        "enabled": bool(gr.get("enabled", True)),
        "amount": round(_num(gr.get("amount", 0), 0.0, 0.0, 100.0), 3),
        "size": round(_num(gr.get("size", 45), 45.0, 0.0, 100.0), 3),
        "roughness": round(_num(gr.get("roughness", 45), 45.0, 0.0, 100.0), 3),
    }

    vg = src.get("vignette") if isinstance(src.get("vignette"), dict) else {}
    out["vignette"] = {
        "enabled": bool(vg.get("enabled", True)),
        "amount": round(_num(vg.get("amount", 0), 0.0, -100.0, 100.0), 3),
        "midpoint": round(_num(vg.get("midpoint", 50), 50.0, 0.0, 100.0), 3),
        "feather": round(_num(vg.get("feather", 60), 60.0, 0.0, 100.0), 3),
    }

    dust = src.get("dust") if isinstance(src.get("dust"), dict) else {}
    spots: list[list[float]] = []
    raw_spots = dust.get("spots") if isinstance(dust.get("spots"), list) else []
    for sp in raw_spots[:MAX_DUST_SPOTS]:
        if isinstance(sp, (list, tuple)) and len(sp) >= 3:
            x = _num(sp[0], 0.0, 0.0, 1.0)
            y = _num(sp[1], 0.0, 0.0, 1.0)
            r = _num(sp[2], 0.004, 0.0008, 0.05)
            spots.append([round(x, 5), round(y, 5), round(r, 5)])
        elif isinstance(sp, dict):
            x = _num(sp.get("x", 0.0), 0.0, 0.0, 1.0)
            y = _num(sp.get("y", 0.0), 0.0, 0.0, 1.0)
            r = _num(sp.get("r", 0.004), 0.004, 0.0008, 0.05)
            spots.append([round(x, 5), round(y, 5), round(r, 5)])
    out["dust"] = {
        "enabled": bool(dust.get("enabled", True)),
        "spots": spots,
        "ai": _normalize_ai_dust(dust.get("ai")),
    }
    return out


def merge_effects(base: Any, updates: Any) -> dict[str, Any]:
    """把局部更新深合并到效果参数中，并返回规范化结果。"""
    cur = normalize_effects(base)
    if not isinstance(updates, dict):
        return cur
    for key, val in updates.items():
        if key == "hsl" and isinstance(val, dict):
            if isinstance(val.get("master"), dict):
                cur["hsl"]["master"].update(val["master"])
            if isinstance(val.get("bands"), dict):
                for band, bv in val["bands"].items():
                    if band in cur["hsl"]["bands"] and isinstance(bv, dict):
                        cur["hsl"]["bands"][band].update(bv)
        elif key == "dust" and isinstance(val, dict):
            if "spots" in val:
                cur["dust"]["spots"] = val.get("spots")
            if "enabled" in val:
                cur["dust"]["enabled"] = bool(val.get("enabled"))
            if isinstance(val.get("ai"), dict):
                merged = dict(cur["dust"].get("ai") or {})
                merged.update(val["ai"])
                cur["dust"]["ai"] = merged
        elif key in cur and isinstance(val, dict):
            cur[key].update(val)
        elif key == "lens" and isinstance(val, dict):
            cur["lens"].update(val)
    return normalize_effects(cur)


def is_neutral(fx: Any) -> bool:
    f = normalize_effects(fx)
    hsl = f["hsl"]
    if any(abs(v) > 1e-6 for v in hsl["master"].values()):
        return False
    if any(abs(v) > 1e-6 for b in hsl["bands"].values() for v in b.values()):
        return False
    if f["mono"]["enabled"] or abs(f["mono"]["contrast"]) > 1e-6:
        return False
    if abs(f["finish"]["structure"]) > 1e-6 or abs(f["finish"]["glow"]) > 1e-6:
        return False
    if abs(f["lens"]["distortion"]) > 1e-6 or abs(f["lens"]["ca"]) > 1e-6:
        return False
    if f["grain"]["enabled"] and f["grain"]["amount"] > 1e-6:
        return False
    if f["vignette"]["enabled"] and abs(f["vignette"]["amount"]) > 1e-6:
        return False
    if f["dust"]["enabled"] and f["dust"]["spots"]:
        return False
    if f["dust"]["ai"]["enabled"] and f["dust"]["ai"]["id"]:
        return False
    return True


# ---------------------------------------------------------------------------
# 基础浮点转换
# ---------------------------------------------------------------------------

def _to_float01(arr: np.ndarray) -> tuple[np.ndarray, int, bool]:
    a = np.asarray(arr)
    if a.ndim == 3 and a.shape[2] == 1:
        a = a[..., 0]
    gray = a.ndim == 2
    if a.dtype == np.uint8:
        maxv = 255
    elif a.dtype == np.uint16:
        maxv = 65535
    else:
        maxv = int(round(float(a.max()))) if a.size else 1
        maxv = max(1, maxv)
    if a.ndim == 2:
        rgb = np.repeat(a.astype(np.float32)[..., None], 3, axis=2) / float(maxv)
    else:
        rgb = a[..., :3].astype(np.float32) / float(maxv)
    return np.clip(rgb, 0.0, 1.0), maxv, gray


def _from_float01(rgb: np.ndarray, maxv: int, gray: bool) -> np.ndarray:
    rgb = np.clip(rgb, 0.0, 1.0)
    if gray:
        # 契约：灰度输入/输出统一为 H×W 二维数组，不能保留单通道尾维，
        # 否则后续直方图、JPEG 编码与 TIFF/PNG 写出都会把 (H,W,1) 误判为 RGB。
        rgb = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
    out = np.rint(rgb * float(maxv))
    if maxv <= 255:
        return out.astype(np.uint8)
    if maxv <= 65535:
        return out.astype(np.uint16)
    return out.astype(np.float32)


# ---------------------------------------------------------------------------
# HSL 颜色混合器
# ---------------------------------------------------------------------------

def _rgb_to_hsv(rgb: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    maxc = np.maximum(np.maximum(r, g), b)
    minc = np.minimum(np.minimum(r, g), b)
    delta = maxc - minc
    v = maxc
    s = np.where(maxc > 1e-6, delta / np.maximum(maxc, 1e-6), 0.0).astype(np.float32)
    hue = np.zeros_like(maxc, dtype=np.float32)
    nz = delta > 1e-6
    if np.any(nz):
        rc = np.where(nz, (maxc - r) / np.maximum(delta, 1e-6), 0.0)
        gc = np.where(nz, (maxc - g) / np.maximum(delta, 1e-6), 0.0)
        bc = np.where(nz, (maxc - b) / np.maximum(delta, 1e-6), 0.0)
        h = np.where(r == maxc, bc - gc, np.where(g == maxc, 2.0 + rc - bc, 4.0 + gc - rc))
        hue = np.where(nz, (h / 6.0) % 1.0, 0.0).astype(np.float32)
    return hue * 360.0, s, v


def _hsv_to_rgb(h: np.ndarray, s: np.ndarray, v: np.ndarray) -> np.ndarray:
    h = (h % 360.0) / 60.0
    i = np.floor(h).astype(np.int32) % 6
    f = (h - np.floor(h)).astype(np.float32)
    p = (v * (1.0 - s)).astype(np.float32)
    q = (v * (1.0 - s * f)).astype(np.float32)
    t = (v * (1.0 - s * (1.0 - f))).astype(np.float32)
    out = np.empty(h.shape + (3,), dtype=np.float32)
    m0 = i == 0
    m1 = i == 1
    m2 = i == 2
    m3 = i == 3
    m4 = i == 4
    m5 = i == 5
    out[..., 0] = np.select([m0, m1, m2, m3, m4, m5], [v, q, p, p, t, v])
    out[..., 1] = np.select([m0, m1, m2, m3, m4, m5], [t, v, v, q, p, p])
    out[..., 2] = np.select([m0, m1, m2, m3, m4, m5], [p, p, t, v, v, q])
    return out


def apply_hsl(rgb: np.ndarray, hsl: dict[str, Any]) -> np.ndarray:
    master = hsl.get("master") or {}
    bands = hsl.get("bands") or {}
    mh, ms, ml = (_num(master.get(k, 0), 0.0, -100.0, 100.0) for k in ("h", "s", "l"))
    active = []
    for name, center in zip(HSL_BANDS, HSL_CENTERS):
        b = bands.get(name) or {}
        bh, bs, bl = (_num(b.get(k, 0), 0.0, -100.0, 100.0) for k in ("h", "s", "l"))
        if abs(bh) > 1e-6 or abs(bs) > 1e-6 or abs(bl) > 1e-6:
            active.append((center, bh, bs, bl))
    if not active and abs(mh) < 1e-6 and abs(ms) < 1e-6 and abs(ml) < 1e-6:
        return rgb
    hue, sat, val = _rgb_to_hsv(rgb)
    h_acc = np.zeros_like(hue, dtype=np.float32)
    s_acc = np.zeros_like(hue, dtype=np.float32)
    l_acc = np.zeros_like(hue, dtype=np.float32)
    if active:
        w_sum = np.zeros_like(hue, dtype=np.float32)
        weights = []
        # 中性灰/白/黑没有可靠色相（HSV 里 hue=0 会被误当成红段），按饱和度衰减色段权重。
        sat_w = np.clip(sat * 3.0, 0.0, 1.0).astype(np.float32)
        for center, bh, bs, bl in active:
            dist = np.abs(((hue - center + 180.0) % 360.0) - 180.0)
            w = (np.clip(1.0 - dist / 62.0, 0.0, 1.0).astype(np.float32)) * sat_w
            weights.append(w)
            w_sum += w
        valid = w_sum > 1e-6
        for (center, bh, bs, bl), w in zip(active, weights):
            wn = np.where(valid, w / np.maximum(w_sum, 1e-6), 0.0).astype(np.float32)
            h_acc += wn * bh
            s_acc += wn * bs
            l_acc += wn * bl
    h_shift = (mh + h_acc) * 0.30
    s_adj = np.clip((ms + s_acc) / 100.0, -1.0, 1.0)
    v_adj = np.clip((ml + l_acc) / 100.0, -1.0, 1.0)
    hue2 = hue + h_shift
    sat2 = sat * np.where(s_adj >= 0, 1.0 + s_adj * 0.9, np.maximum(0.0, 1.0 + s_adj))
    val2 = np.clip(val * np.maximum(0.0, 1.0 + v_adj * 0.45), 0.0, 1.0)
    return _hsv_to_rgb(hue2, np.clip(sat2, 0.0, 1.0), val2)


# ---------------------------------------------------------------------------
# 黑白胶片渲染
# ---------------------------------------------------------------------------

_MONO_WEIGHTS = {
    "none": (0.299, 0.587, 0.114),
    "red": (0.56, 0.33, 0.11),
    "orange": (0.45, 0.45, 0.10),
    "yellow": (0.34, 0.56, 0.10),
    "green": (0.20, 0.70, 0.10),
    "blue": (0.15, 0.35, 0.50),
}


def apply_mono(rgb: np.ndarray, mono: dict[str, Any]) -> tuple[np.ndarray, bool]:
    if not mono.get("enabled", False):
        return rgb, False
    flt = str(mono.get("filter") or "none").lower()
    wr, wg, wb = _MONO_WEIGHTS.get(flt, _MONO_WEIGHTS["none"])
    y = rgb[..., 0] * wr + rgb[..., 1] * wg + rgb[..., 2] * wb
    c = _num(mono.get("contrast", 0), 0.0, -100.0, 100.0) / 100.0
    if abs(c) > 1e-6:
        y = np.clip((y - 0.5) * (1.0 + c * 0.65) + 0.5, 0.0, 1.0)
    return np.repeat(np.clip(y, 0.0, 1.0)[..., None], 3, axis=2), True


# ---------------------------------------------------------------------------
# 盒式模糊 / Structure / Glow
# ---------------------------------------------------------------------------

def _box_axis(a: np.ndarray, r: int, axis: int) -> np.ndarray:
    if r <= 0:
        return a
    if axis == 0:
        return _box_axis(a.T, r, 1).T
    h, w = a.shape
    pad = np.pad(a, ((0, 0), (r, r)), mode="edge")
    cs = np.cumsum(pad, axis=1, dtype=np.float32)
    zero = np.zeros((h, 1), dtype=np.float32)
    cs = np.concatenate([zero, cs], axis=1)
    out = (cs[:, 2 * r + 1:2 * r + 1 + w] - cs[:, :w]) / float(2 * r + 1)
    return out.astype(np.float32)


def _blur2d(a: np.ndarray, radius: int, passes: int = 2) -> np.ndarray:
    out = a.astype(np.float32)
    r = max(1, int(radius))
    for _ in range(max(1, passes)):
        out = _box_axis(_box_axis(out, r, 1), r, 0)
    return out


def apply_structure_glow(rgb: np.ndarray, finish: dict[str, Any]) -> np.ndarray:
    st = _num(finish.get("structure", 0), 0.0, -100.0, 100.0)
    gl = _num(finish.get("glow", 0), 0.0, 0.0, 100.0)
    if abs(st) < 1e-6 and gl < 1e-6:
        return rgb
    h, w = rgb.shape[:2]
    out = rgb
    if abs(st) > 1e-6:
        lum = 0.299 * out[..., 0] + 0.587 * out[..., 1] + 0.114 * out[..., 2]
        rad = max(3, int(round(min(h, w) * 0.012)))
        base = _blur2d(lum, rad, passes=2)
        detail = lum - base
        amt = st / 100.0
        delta = detail * (amt * 1.15 if amt >= 0 else amt * 0.55)
        out = np.clip(out + delta[..., None], 0.0, 1.0)
    if gl > 1e-6:
        rad = max(4, int(round(min(h, w) * 0.022)))
        blurred = np.stack([_blur2d(out[..., c], rad, passes=2) for c in range(3)], axis=2)
        strength = gl / 100.0 * 0.55
        glow_layer = blurred * strength
        out = 1.0 - (1.0 - out) * (1.0 - glow_layer)
        out = np.clip(out, 0.0, 1.0)
    return out


# ---------------------------------------------------------------------------
# 镜头畸变与色差
# ---------------------------------------------------------------------------

def _sample_plane(plane: np.ndarray, sx: np.ndarray, sy: np.ndarray) -> np.ndarray:
    h, w = plane.shape
    sx = np.clip(sx, 0.0, float(w - 1))
    sy = np.clip(sy, 0.0, float(h - 1))
    x0 = np.floor(sx).astype(np.int32)
    y0 = np.floor(sy).astype(np.int32)
    x1 = np.minimum(x0 + 1, w - 1)
    y1 = np.minimum(y0 + 1, h - 1)
    fx = (sx - x0).astype(np.float32)
    fy = (sy - y0).astype(np.float32)
    top = plane[y0, x0] * (1.0 - fx) + plane[y0, x1] * fx
    bot = plane[y1, x0] * (1.0 - fx) + plane[y1, x1] * fx
    return (top * (1.0 - fy) + bot * fy).astype(np.float32)


def apply_lens(arr: np.ndarray, lens: dict[str, Any]) -> np.ndarray:
    """镜头畸变 + 横向色差；保持输入 dtype / 通道数。"""
    if arr is None:
        return arr
    dist = _num(lens.get("distortion", 0), 0.0, -100.0, 100.0)
    ca = _num(lens.get("ca", 0), 0.0, -100.0, 100.0)
    if abs(dist) < 1e-6 and abs(ca) < 1e-6:
        return arr
    a = np.asarray(arr)
    gray = a.ndim == 2
    if gray:
        ca = 0.0
    rgb, maxv, _ = _to_float01(a)
    h, w = rgb.shape[:2]
    if w < 4 or h < 4:
        return arr
    cx, cy = (w - 1) / 2.0, (h - 1) / 2.0
    k = dist / 100.0 * 0.35
    ca_scale = ca / 100.0 * 0.0025
    scales = (1.0 + ca_scale, 1.0, 1.0 - ca_scale) if not gray else (1.0, 1.0, 1.0)
    out = np.empty_like(rgb)
    chunk_rows = max(48, int(1_500_000 // max(1, w)))
    xs = np.arange(w, dtype=np.float32)
    for y0 in range(0, h, chunk_rows):
        y1 = min(h, y0 + chunk_rows)
        ys = np.arange(y0, y1, dtype=np.float32)
        gx, gy = np.meshgrid(xs, ys)
        u = (gx - cx) / max(cx, 1.0)
        v = (gy - cy) / max(cy, 1.0)
        r2 = u * u + v * v
        factor = 1.0 + k * 0.5 * r2
        if k > 1e-6:
            factor = factor / (1.0 + k)
        sx = cx + (u * factor) * cx
        sy = cy + (v * factor) * cy
        for c in range(3):
            sc = scales[c]
            if abs(sc - 1.0) > 1e-9:
                scx = cx + (sx - cx) * sc
                scy = cy + (sy - cy) * sc
            else:
                scx, scy = sx, sy
            out[y0:y1, :, c] = _sample_plane(rgb[..., c], scx, scy)
    res = _from_float01(out, maxv, gray)
    return res


# ---------------------------------------------------------------------------
# 智能除尘
# ---------------------------------------------------------------------------

def apply_dust_spots(rgb: np.ndarray, dust: dict[str, Any]) -> np.ndarray:
    if not dust or not dust.get("enabled", True):
        return rgb
    spots = dust.get("spots") or []
    if not spots:
        return rgb
    h, w = rgb.shape[:2]
    out = rgb.copy()
    for sp in spots[:MAX_DUST_SPOTS]:
        x, y, r = float(sp[0]), float(sp[1]), float(sp[2])
        cx, cy = x * (w - 1), y * (h - 1)
        rad = max(1.5, r * w)
        pad = int(math.ceil(rad * 2.1)) + 1
        bx0 = max(0, int(math.floor(cx)) - pad)
        bx1 = min(w, int(math.ceil(cx)) + pad + 1)
        by0 = max(0, int(math.floor(cy)) - pad)
        by1 = min(h, int(math.ceil(cy)) + pad + 1)
        if bx1 - bx0 < 3 or by1 - by0 < 3:
            continue
        yy, xx = np.mgrid[by0:by1, bx0:bx1].astype(np.float32)
        dist = np.hypot(xx - cx, yy - cy)
        feather = max(0.7, rad * 0.55)
        t = np.clip((rad - dist) / feather, 0.0, 1.0)
        alpha = (t * t * (3.0 - 2.0 * t)).astype(np.float32)
        if float(alpha.max()) <= 0.0:
            continue
        patch = out[by0:by1, bx0:bx1]
        ring = (dist > rad * 1.12) & (dist <= rad * 1.9)
        if int(ring.sum()) < 6:
            ring = dist > rad * 1.05
        if int(ring.sum()) < 3:
            continue
        donor = patch[ring].mean(axis=0).astype(np.float32)
        a = alpha[..., None]
        out[by0:by1, bx0:bx1] = patch * (1.0 - a) + donor[None, None, :] * a
    return out


def _detect_dust_sign(luma: np.ndarray, diff: np.ndarray, sens: float, sign: float) -> list[tuple[float, list[float]]]:
    """单极性（sign=+1 亮斑 / -1 暗斑）检测；亮暗分开找，避免高通光晕把暗斑吞并。"""
    h, w = luma.shape
    thr = 34.0 - 0.24 * sens  # 默认 50 → 22 灰阶，偏高以避免把正常纹理当成灰尘
    signed = diff * sign
    cand_mask = signed > thr
    b = 3
    if h > 2 * b + 2 and w > 2 * b + 2:
        cand_mask[:b, :] = False
        cand_mask[-b:, :] = False
        cand_mask[:, :b] = False
        cand_mask[:, -b:] = False
    coords = np.argwhere(cand_mask)
    if len(coords) == 0:
        return []
    if len(coords) > 24000:
        vals = signed[coords[:, 0], coords[:, 1]]
        idx = np.argpartition(vals, -24000)[-24000:]
        coords = coords[idx]
    remaining = {(int(y), int(x)) for y, x in coords}
    max_area = max(14, int(190 * (min(h, w) / 800.0) ** 2))
    min_area = 2 if min(h, w) < 1100 else 3
    spots: list[tuple[float, list[float]]] = []
    neigh = ((-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1))
    std_lim = 3.2 + 0.035 * sens  # 50 → 4.95，60 → 5.3，80 → 6.0
    while remaining:
        seed = remaining.pop()
        stack = [seed]
        comp = [seed]
        while stack:
            cy, cx = stack.pop()
            for dy, dx in neigh:
                nb = (cy + dy, cx + dx)
                if nb in remaining:
                    remaining.remove(nb)
                    stack.append(nb)
                    comp.append(nb)
                    if len(comp) > max_area + 4:
                        break
        area = len(comp)
        if area < min_area or area > max_area:
            continue
        ys = np.array([p[0] for p in comp], dtype=np.float32)
        xs = np.array([p[1] for p in comp], dtype=np.float32)
        bw = float(xs.max() - xs.min() + 1)
        bh = float(ys.max() - ys.min() + 1)
        if max(bw, bh) > 28 or max(bw, bh) / max(1.0, min(bw, bh)) > 3.2:
            continue
        # 紧实度：灰尘多为圆/椭圆实心斑点；细长纹理或破碎噪点填充率低。
        if area / max(1.0, bw * bh) < 0.38:
            continue
        cx = float(xs.mean())
        cy = float(ys.mean())
        contrast = float(np.mean(signed[ys.astype(np.int32), xs.astype(np.int32)]))
        # 孤立性检查：真实灰尘周围是平滑片基/天空；岩石草叶等高纹理场景的局部亮度标准差很大。
        chk = max(2.2, 0.5 * (bw + bh) * 0.8)
        x0 = max(0, int(math.floor(cx - chk * 1.9)))
        x1 = min(w, int(math.ceil(cx + chk * 1.9)) + 1)
        y0 = max(0, int(math.floor(cy - chk * 1.9)))
        y1 = min(h, int(math.ceil(cy + chk * 1.9)) + 1)
        if x1 - x0 >= 4 and y1 - y0 >= 4:
            gy, gx = np.ogrid[y0:y1, x0:x1]
            gd = np.sqrt((gx - cx) ** 2 + (gy - cy) ** 2)
            ring = (gd > chk) & (gd <= chk * 1.9)
            if int(ring.sum()) >= 6:
                patch = luma[y0:y1, x0:x1]
                s_patch = signed[y0:y1, x0:x1]
                ring_energy = float(np.mean(s_patch[ring]))
                ring_std = float(np.std(patch[ring]))
                if ring_energy > max(4.0, 5.0 + 0.08 * contrast) or ring_std > std_lim:
                    continue
        radius_px = math.sqrt(area / math.pi)
        score = contrast * math.sqrt(area)
        r_norm = max(0.0017, min(0.022, radius_px / float(w) * 1.45))
        spots.append((score, [round(cx / (w - 1), 5), round(cy / (h - 1), 5), round(r_norm, 5)]))
    return spots


def detect_dust(arr: np.ndarray, sensitivity: float = 50.0, mode: str = "both") -> list[list[float]]:
    """在预览图上启发式检测细小亮斑 / 暗斑，返回 [[x, y, r], ...]（归一化）。"""
    if arr is None:
        return []
    a = np.asarray(arr)
    if a.ndim == 3:
        luma = 0.299 * a[..., 0].astype(np.float32) + 0.587 * a[..., 1].astype(np.float32) + 0.114 * a[..., 2].astype(np.float32)
    else:
        luma = a.astype(np.float32)
    if float(luma.max()) <= 1.5:
        luma = luma * 255.0
    h, w = luma.shape
    if w < 40 or h < 40:
        return []
    base = _blur2d(luma, 2, passes=2)
    diff = luma - base
    sens = _num(sensitivity, 50.0, 0.0, 100.0)
    mode_s = str(mode or "both").lower()
    signs = (1.0,) if mode_s == "bright" else ((-1.0,) if mode_s == "dark" else (1.0, -1.0))
    spots: list[tuple[float, list[float]]] = []
    for sign in signs:
        spots.extend(_detect_dust_sign(luma, diff, sens, sign))
    spots.sort(key=lambda t: t[0], reverse=True)
    out: list[list[float]] = []
    for _score, sp in spots:
        if len(out) >= 80:
            break
        px, py = sp[0] * (w - 1), sp[1] * (h - 1)
        if any(math.hypot(px - q[0] * (w - 1), py - q[1] * (h - 1)) < 3.0 for q in out):
            continue
        out.append(sp)
    return out

def apply_vignette(rgb: np.ndarray, vg: dict[str, Any]) -> np.ndarray:
    if not vg or not vg.get("enabled", True):
        return rgb
    amt = _num(vg.get("amount", 0), 0.0, -100.0, 100.0)
    if abs(amt) < 1e-6:
        return rgb
    h, w = rgb.shape[:2]
    mid = _num(vg.get("midpoint", 50), 50.0, 0.0, 100.0) / 100.0
    feather = _num(vg.get("feather", 60), 60.0, 0.0, 100.0)
    dx = (np.arange(w, dtype=np.float32) / max(1.0, w - 1.0)) * 2.0 - 1.0
    dy = (np.arange(h, dtype=np.float32) / max(1.0, h - 1.0)) * 2.0 - 1.0
    r = np.sqrt((dy[:, None] * dy[:, None] + dx[None, :] * dx[None, :]) * 0.5)
    start = 0.12 + mid * 0.72
    t = np.clip((r - start) / max(1e-4, 1.0 - start), 0.0, 1.0)
    t = t * t * (3.0 - 2.0 * t)
    expo = 1.0 + (100.0 - feather) / 90.0
    if abs(expo - 1.0) > 1e-3:
        t = np.power(t, expo)
    if amt >= 0:
        factor = 1.0 - (amt / 100.0) * 0.82 * t
    else:
        factor = 1.0 + (-amt / 100.0) * 0.55 * t
    return np.clip(rgb * factor[..., None], 0.0, 1.0)


def _noise_field(h: int, w: int, scale: float, rng: np.random.Generator) -> np.ndarray:
    if scale <= 1.05:
        return rng.standard_normal((h, w)).astype(np.float32)
    gh = max(2, int(math.ceil(h / scale)) + 2)
    gw = max(2, int(math.ceil(w / scale)) + 2)
    coarse = rng.standard_normal((gh, gw)).astype(np.float32)
    im = Image.fromarray(coarse, mode="F").resize((w, h), _BILINEAR)
    return np.asarray(im, dtype=np.float32)


def apply_grain(rgb: np.ndarray, grain: dict[str, Any], mono: bool = False) -> np.ndarray:
    if not grain or not grain.get("enabled", True):
        return rgb
    amt = _num(grain.get("amount", 0), 0.0, 0.0, 100.0)
    if amt < 1e-6:
        return rgb
    h, w = rgb.shape[:2]
    if w < 4 or h < 4:
        return rgb
    size = _num(grain.get("size", 45), 45.0, 0.0, 100.0)
    rough = _num(grain.get("roughness", 45), 45.0, 0.0, 100.0) / 100.0
    scale = max(1.0, (0.55 + (size / 100.0) ** 1.25 * 3.3) * max(w, h) / 1400.0)
    rng = np.random.default_rng(20261222)
    coarse = _noise_field(h, w, scale, rng)
    fine = rng.standard_normal((h, w)).astype(np.float32)
    mix = 0.18 + rough * 0.72
    n = (1.0 - mix) * coarse + mix * fine
    std = float(n.std()) or 1.0
    n = n / std
    lum = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
    weight = 0.28 + 0.72 * (4.0 * lum * (1.0 - lum))
    amp = (amt / 100.0) * 0.068
    delta = n * amp * weight
    if mono:
        return np.clip(rgb + delta[..., None], 0.0, 1.0)
    # 彩色负片：亮度颗粒 + 轻微色度颗粒（独立相移）
    dr = np.roll(n, 1, axis=1) * (amp * 0.22) * weight
    dg = n * (amp * 0.22) * weight
    db = np.roll(n, -1, axis=1) * (amp * 0.22) * weight
    out = rgb + delta[..., None]
    out[..., 0] += dr
    out[..., 1] += dg
    out[..., 2] += db
    return np.clip(out, 0.0, 1.0)


# ---------------------------------------------------------------------------
# 对外入口
# ---------------------------------------------------------------------------

def apply_finish(arr: np.ndarray, effects: dict[str, Any] | None) -> np.ndarray:
    """应用 HSL / 黑白 / Structure / Glow / 除尘 / 暗角 / 颗粒（几何之后）。"""
    if arr is None:
        return arr
    fx = normalize_effects(effects)
    if is_neutral(fx):
        return arr
    rgb, maxv, gray = _to_float01(arr)
    rgb = apply_hsl(rgb, fx["hsl"])
    rgb, mono = apply_mono(rgb, fx["mono"])
    rgb = apply_structure_glow(rgb, fx["finish"])
    rgb = apply_dust_spots(rgb, fx["dust"])
    rgb = apply_vignette(rgb, fx["vignette"])
    rgb = apply_grain(rgb, fx["grain"], mono=mono or gray)
    return _from_float01(rgb, maxv, gray)


# ---------------------------------------------------------------------------
# 自动裁边检测
# ---------------------------------------------------------------------------

def detect_borders(arr: np.ndarray, threshold: float = 14.0, max_frac: float = 0.32) -> dict[str, float] | None:
    """检测均匀黑边 / 白边并返回相对当前画幅的裁剪框；无明显边框时返回 None。"""
    if arr is None:
        return None
    a = np.asarray(arr)
    if a.ndim == 3:
        luma = 0.299 * a[..., 0].astype(np.float32) + 0.587 * a[..., 1].astype(np.float32) + 0.114 * a[..., 2].astype(np.float32)
        if float(luma.max()) <= 1.5:
            luma = luma * 255.0
    else:
        luma = a.astype(np.float32)
        if float(luma.max()) <= 1.5:
            luma = luma * 255.0
    h, w = luma.shape
    if w < 40 or h < 40:
        return None
    thr = float(threshold)
    white_thr = 255.0 - thr

    def is_border_row(row: np.ndarray) -> bool:
        return float(np.percentile(row, 98)) <= thr or float(np.percentile(row, 2)) >= white_thr

    def is_border_col(col: np.ndarray) -> bool:
        return float(np.percentile(col, 98)) <= thr or float(np.percentile(col, 2)) >= white_thr

    lim_y = int(h * max_frac)
    lim_x = int(w * max_frac)
    top = 0
    while top < lim_y and is_border_row(luma[top, :]):
        top += 1
    bottom = h - 1
    while bottom > h - 1 - lim_y and is_border_row(luma[bottom, :]):
        bottom -= 1
    left = 0
    while left < lim_x and is_border_col(luma[:, left]):
        left += 1
    right = w - 1
    while right > w - 1 - lim_x and is_border_col(luma[:, right]):
        right -= 1
    # 安全边距 2px：仅对实际检测到边框的方向内缩，避免干净画面被无谓裁掉 2px
    if top > 0:
        top = min(h - 2, top + 2)
    if bottom < h - 1:
        bottom = max(1, bottom - 2)
    if left > 0:
        left = min(w - 2, left + 2)
    if right < w - 1:
        right = max(1, right - 2)
    if right - left < w * 0.45 or bottom - top < h * 0.45:
        return None
    removed = 1.0 - ((right - left + 1) * (bottom - top + 1)) / float(w * h)
    if removed < 0.004:
        return None
    if left <= 1 and top <= 1 and right >= w - 2 and bottom >= h - 2:
        return None
    return {
        "left": round(left / float(w), 5),
        "top": round(top / float(h), 5),
        "right": round((right + 1) / float(w), 5),
        "bottom": round((bottom + 1) / float(h), 5),
    }


def summary(effects: dict[str, Any] | None) -> dict[str, Any]:
    fx = normalize_effects(effects)
    hsl_active = sum(1 for name in HSL_BANDS
                     if any(abs(v) > 1e-6 for v in fx["hsl"]["bands"][name].values()))
    master_active = any(abs(v) > 1e-6 for v in fx["hsl"]["master"].values())
    ai = fx["dust"]["ai"]
    ai_active = bool(ai["enabled"] and ai["id"])
    return {
        "hsl_active": bool(hsl_active or master_active),
        "mono": bool(fx["mono"]["enabled"]),
        "structure": fx["finish"]["structure"],
        "glow": fx["finish"]["glow"],
        "lens": fx["lens"],
        "grain": fx["grain"],
        "vignette": fx["vignette"],
        "dust_count": len(fx["dust"]["spots"]) if fx["dust"]["enabled"] else 0,
        "dust_enabled": bool(fx["dust"]["enabled"]),
        "dust_ai_enabled": ai_active,
        "dust_ai_count": ai["count"] if ai_active else 0,
        "dust_ai_pixels": ai["pixels"] if ai_active else 0,
        "dust_ai_id": ai["id"] if ai_active else "",
        "effects": fx,
    }
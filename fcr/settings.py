"""FlexColor 4.8 图像设置模型：XML plist (0xC519) 与公共访问器。

独立实现 FlexColor 4.8 的 ``CImageSetting`` / ``CImageCorrection`` /
``CImageDescription`` 模型（依据公开逆向文档）。二进制 0xB4C5 的编解码在
``settings_binary`` 中。未知键一律原样保留，避免丢失 FlexColor / flexdrum 的附加字段。
"""

from __future__ import annotations

import copy
import datetime as _dt
import plistlib
from typing import Any

CORRECTION_VERSION = 11
DESCRIPTION_VERSION = 11
MAX_CURVE_POINTS = 10
MAX_STRING = 255
CURVE_COUNT = 7  # 0 master, 1..3 RGB, 4..6 CMY

FILM_POSITIVE = 0
FILM_COLOR_NEGATIVE = 1
FILM_BW_NEGATIVE = 2


# ---------------------------------------------------------------------------
# 基础构造
# ---------------------------------------------------------------------------

def identity_gradation() -> dict[str, Any]:
    return {"Points": [
        {"X": 0, "Y": 0, "DY": 1.0},
        {"X": 255, "Y": 255, "DY": 1.0},
    ]}


def profile_dict(name: str, vref: int = 0, par_id: int = 0) -> dict[str, Any]:
    """FlexColor `CFileSpec` 的 XML 形态；3F 只用 Name / VRefNum / ParID。"""
    return {
        "Creator": 0, "Name": name, "ParID": int(par_id), "Path": "",
        "ReadOnly": False, "Type": 0, "VRefNum": int(vref), "streamableVersion": 1,
    }


def date_dict(when: _dt.datetime | None = None, zero: bool = False) -> dict[str, int]:
    if zero:
        return {"Year": 0, "Month": 0, "Day": 0, "Hour": 0, "Minute": 0, "Second": 0}
    when = when or _dt.datetime.now()
    return {
        "Year": when.year, "Month": when.month, "Day": when.day,
        "Hour": when.hour, "Minute": when.minute, "Second": when.second,
    }


def default_description() -> dict[str, Any]:
    return {
        "Frame": 1, "Mirror": False, "Resolution": 300, "Zoom": 100.0,
        "Rotation": 0, "CropLeft": 0.0, "CropTop": 0.0, "CropRight": 0.0, "CropBottom": 0.0,
        "AutoFocus": True,
        "Descreen": 0, "AdaptiveLight": 0, "CaptureType": 0, "Exposure": 12, "Aperture": 9,
        "ResizeLevel": 1, "ISO": 50.0, "FeederPosition": 1, "streamableVersion": 11,
    }


def new_correction(film_type: int = FILM_POSITIVE) -> dict[str, Any]:
    """FlexColor `ResetCorrection` 的默认值。"""
    return {
        "ApplyCC": True, "ApplyCurves": True, "ApplyDust": False, "ApplyHistogram": True,
        "ApplySliders": True, "ApplyUSM": True, "ApplyColorNoise": False,
        "AutoHighlight": 0, "AutoShadow": 0,
        "Brightness": 0, "Contrast": 0, "Lightness": 0, "Saturation": 0,
        "ColorCorr": [0] * 36, "Convert": False,
        "DotColor": [0] * 7 + [255] * 7, "DustLevel": 50, "EmbedProfile": False,
        "EndPoints": [1, 1], "EnhancedShadow": False,
        "FilmType": int(film_type), "Gamma": 2.0,
        "Gradations": [identity_gradation() for _ in range(CURVE_COUNT)],
        "Gray": [128] * 4, "Highlight": [16383] * 4, "Shadow": [1024] * 4,
        "Mode": 0, "RemoveCastHighlight": False, "RemoveCastShadow": False,
        "SoftProof": False, "Threshold": 128,
        "USMAmount": 0, "USMColFactor": [100, 100, 100], "USMDarkLimit": 10,
        "USMNoiseLimit": 0, "USMRadius": 10, "ColorNoiseRadius": 0,
        "InputProfile": profile_dict("Flextight Input"),
        "RGBProfile": profile_dict("Flextight RGB"),
        "CMYKProfile": profile_dict("CMYK"),
        "GrayProfile": profile_dict(""),
        "GradationSliders": [0, 0, 0], "streamableVersion": CORRECTION_VERSION,
    }


def new_setting(name: str, correction: dict[str, Any] | None = None,
                description: dict[str, Any] | None = None,
                created: _dt.datetime | None = None) -> dict[str, Any]:
    stamp = date_dict(created or _dt.datetime.now())
    return {
        "Name": name, "Info": "", "Flags": 0,
        "Created": copy.deepcopy(stamp), "Modified": copy.deepcopy(stamp),
        "ImageCorrection": correction if correction is not None else new_correction(),
        "ImageDescription": description if description is not None else default_description(),
    }


def new_settings_list(setting: dict[str, Any] | None = None,
                      metadata: dict[str, Any] | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {
        "CurrentIx": 0,
        "ImageSettings": [setting or new_setting("Default")],
    }
    if metadata:
        out["FCReborn"] = metadata
    return out


# ---------------------------------------------------------------------------
# 预设
# ---------------------------------------------------------------------------

def _corr_positive() -> dict[str, Any]:
    c = new_correction(FILM_POSITIVE)
    c.update({"Highlight": [14400] * 4, "Shadow": [960] * 4, "Gamma": 2.0})
    return c


def _corr_film_look() -> dict[str, Any]:
    c = _corr_positive()
    c.update({
        "Highlight": [14592] * 4, "Shadow": [704] * 4, "Gamma": 2.05,
        "Contrast": 12, "Saturation": 8,
        "USMAmount": 30, "USMRadius": 10, "USMDarkLimit": 10,
    })
    return c


def _corr_highkey() -> dict[str, Any]:
    c = _corr_positive()
    c.update({
        "Highlight": [14848] * 4, "Shadow": [640] * 4, "Gamma": 2.1,
        "Contrast": -12, "Lightness": 6, "Saturation": -6,
    })
    return c


def _corr_color_negative() -> dict[str, Any]:
    c = new_correction(FILM_COLOR_NEGATIVE)
    c.update({"Gamma": 2.0, "Saturation": 15, "Highlight": [16383] * 4, "Shadow": [1024] * 4})
    return c


def _corr_bw_negative() -> dict[str, Any]:
    c = new_correction(FILM_BW_NEGATIVE)
    c.update({"Gamma": 2.0, "Mode": 2, "Highlight": [16383] * 4, "Shadow": [1024] * 4})
    return c


def _corr_density_negative() -> dict[str, Any]:
    """Cineon 密度域去色罩预设：启用独立密度引擎，原 14-bit 设置保留作回退。"""
    from . import density
    c = new_correction(FILM_COLOR_NEGATIVE)
    c.update({"Gamma": 2.0, "Saturation": 0, "Highlight": [16383] * 4, "Shadow": [1024] * 4})
    c["DensityCorrection"] = density.default_density(True)
    return c


def _corr_none() -> dict[str, Any]:
    c = new_correction(FILM_POSITIVE)
    c.update({"Highlight": [16383] * 4, "Shadow": [0] * 4, "Gamma": 2.0})
    return c


PRESETS: list[dict[str, Any]] = [
    {"id": "positive", "name": "正片 · 标准", "subtitle": "Flextight 正片 14400 / 960 / γ2.0",
     "key": "Highlight 14400 · Shadow 960 · Gamma 2.0", "make": _corr_positive},
    {"id": "film_look", "name": "正片 · 胶片感", "subtitle": "对比 +12 · 饱和 +8 · USM 30",
     "key": "Contrast 12 · Saturation 8 · USM 30", "make": _corr_film_look},
    {"id": "highkey", "name": "正片 · 高调柔光", "subtitle": "提亮中间调 · 低对比 · 柔和",
     "key": "Contrast −12 · Lightness 6", "make": _corr_highkey},
    {"id": "color_negative", "name": "彩色负片 · 标准", "subtitle": "负片曲线 · 反转 · 饱和 +15",
     "key": "FilmType 1 · Saturation 15", "make": _corr_color_negative},
    {"id": "density_negative", "name": "彩色负片 · Cineon 去色罩", "subtitle": "密度域逐通道对齐 95 → 685 · Cineon 对数",
     "key": "DensityCorrection.Enabled · 95/1023 → 685/1023", "make": _corr_density_negative},
    {"id": "bw_negative", "name": "黑白负片 · 标准", "subtitle": "反转 + 灰度输出",
     "key": "FilmType 2 · Mode 2 (Gray 8)", "make": _corr_bw_negative},
    {"id": "none", "name": "原片 · 不校正", "subtitle": "线性 14-bit 直通",
     "key": "Highlight 16383 · Shadow 0", "make": _corr_none},
]

PRESET_INDEX = {p["id"]: p for p in PRESETS}


def preset_correction(preset_id: str) -> dict[str, Any]:
    if preset_id not in PRESET_INDEX:
        raise KeyError(f"未知预设: {preset_id}")
    corr = PRESET_INDEX[preset_id]["make"]()
    return corr


def preset_for_correction(corr: dict[str, Any]) -> str:
    """判断当前设置最接近哪个预设（只用于 UI 高亮）。"""
    dc = corr.get("DensityCorrection")
    if isinstance(dc, dict) and dc.get("Enabled"):
        return "density_negative"
    film = int(corr.get("FilmType", 0) or 0)
    mode_v = int(corr.get("Mode", 0) or 0)
    if film == 1:
        return "color_negative"
    if film == 2:
        return "bw_negative"
    if mode_v in (2, 5):
        return "custom"
    h = _arr4(corr.get("Highlight"), 16383)
    s = _arr4(corr.get("Shadow"), 1024)
    usm = int(corr.get("USMAmount", 0) or 0)
    if h == [14400] * 4 and s == [960] * 4 and usm == 0:
        return "positive"
    if h == [14592] * 4 and s == [704] * 4:
        return "film_look"
    if h == [14848] * 4 and s == [640] * 4:
        return "highkey"
    if h == [16383] * 4 and s == [0] * 4:
        return "none"
    return "custom"


# ---------------------------------------------------------------------------
# 访问器（兼容缺失键）
# ---------------------------------------------------------------------------

def _arr4(v: Any, default: int) -> list[int]:
    out = [default] * 4
    if isinstance(v, (list, tuple)):
        for i, x in enumerate(v[:4]):
            try:
                out[i] = int(x)
            except (TypeError, ValueError):
                pass
    return out


def film_type(corr: dict[str, Any]) -> int:
    try:
        return int(corr.get("FilmType", 0) or 0)
    except (TypeError, ValueError):
        return 0


def mode(corr: dict[str, Any]) -> int:
    try:
        return int(corr.get("Mode", 0) or 0)
    except (TypeError, ValueError):
        return 0


def is_gray_mode(corr: dict[str, Any]) -> bool:
    return mode(corr) in (2, 3, 5)


def gamma(corr: dict[str, Any]) -> float:
    try:
        return float(corr.get("Gamma", 2.0))
    except (TypeError, ValueError):
        return 2.0


def highlight4(corr: dict[str, Any]) -> list[int]:
    return _arr4(corr.get("Highlight"), 16383)


def shadow4(corr: dict[str, Any]) -> list[int]:
    return _arr4(corr.get("Shadow"), 1024)


def gray4(corr: dict[str, Any]) -> list[int]:
    return _arr4(corr.get("Gray"), 128)


def dot_color(corr: dict[str, Any]) -> list[int]:
    out = [0] * 7 + [255] * 7
    v = corr.get("DotColor")
    if isinstance(v, (list, tuple)):
        for i, x in enumerate(v[:14]):
            try:
                out[i] = int(x)
            except (TypeError, ValueError):
                pass
    return out


def end_points(corr: dict[str, Any]) -> list[int]:
    v = corr.get("EndPoints")
    if not isinstance(v, (list, tuple)) or not v:
        return [1, 1]
    out = [1, 1]
    for i in range(min(2, len(v))):
        try:
            out[i] = int(v[i])
        except (TypeError, ValueError):
            pass
    return out


def color_corr(corr: dict[str, Any]) -> list[int]:
    out = [0] * 36
    v = corr.get("ColorCorr")
    if isinstance(v, (list, tuple)):
        for i, x in enumerate(v[:36]):
            try:
                out[i] = int(x)
            except (TypeError, ValueError):
                pass
    return out


def gradation(corr: dict[str, Any], i: int) -> dict[str, Any]:
    gs = corr.get("Gradations")
    if isinstance(gs, list) and 0 <= i < len(gs) and isinstance(gs[i], dict):
        if isinstance(gs[i].get("Points"), list):
            return gs[i]
    return identity_gradation()


def gradation_points(corr: dict[str, Any], i: int) -> list[tuple[int, int, float]]:
    out: list[tuple[int, int, float]] = []
    for p in gradation(corr, i).get("Points", [])[:MAX_CURVE_POINTS]:
        if not isinstance(p, dict):
            continue
        try:
            out.append((int(p.get("X", 0)), int(p.get("Y", 0)), float(p.get("DY", 1.0))))
        except (TypeError, ValueError):
            continue
    return out


def usm_amount(corr: dict[str, Any]) -> int:
    try:
        return int(corr.get("USMAmount", 0) or 0)
    except (TypeError, ValueError):
        return 0


def profile_name(corr: dict[str, Any], key: str) -> str:
    v = corr.get(key)
    if isinstance(v, dict):
        return str(v.get("Name", "") or "")
    return ""


# ---------------------------------------------------------------------------
# XML plist
# ---------------------------------------------------------------------------

def _ensure_plist_types(v: Any) -> Any:
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, str)):
        return v
    if isinstance(v, float):
        return float(v)
    if isinstance(v, dict):
        return {str(k): _ensure_plist_types(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_ensure_plist_types(x) for x in v]
    item = getattr(v, "item", None)
    if callable(item):
        return _ensure_plist_types(item())
    return str(v)


def settings_to_xml(settings_list: dict[str, Any]) -> bytes:
    return plistlib.dumps(_ensure_plist_types(settings_list), fmt=plistlib.FMT_XML,
                          sort_keys=True)


def normalize_settings_list(v: Any) -> dict[str, Any]:
    """把任意 plist 字典归一为 SettingsList 结构；未知键保留。"""
    if not isinstance(v, dict):
        raise ValueError("设置不是字典")
    if "ImageSettings" not in v and isinstance(v.get("ImageSetting"), dict):
        v = {"CurrentIx": 0, "ImageSettings": [v["ImageSetting"]]}
    out: dict[str, Any] = dict(v)
    try:
        out["CurrentIx"] = int(out.get("CurrentIx", 0) or 0)
    except (TypeError, ValueError):
        out["CurrentIx"] = 0
    items = out.get("ImageSettings")
    if not isinstance(items, list):
        items = []
    cleaned: list[dict[str, Any]] = []
    for s in items:
        if not isinstance(s, dict):
            continue
        if not isinstance(s.get("ImageCorrection"), dict):
            s = dict(s)
            s["ImageCorrection"] = new_correction()
        if not isinstance(s.get("ImageDescription"), dict):
            s = dict(s)
            s["ImageDescription"] = default_description()
        cleaned.append(s)
    if not cleaned:
        cleaned = [new_setting("Default")]
    out["ImageSettings"] = cleaned
    out["CurrentIx"] = max(0, min(int(out["CurrentIx"]), len(cleaned) - 1))
    return out


def settings_from_xml(data: bytes) -> dict[str, Any]:
    v = plistlib.loads(data)
    if isinstance(v, dict) and "FlexRebuild" in v and "Flexdrum" not in v:
        v["Flexdrum"] = v.pop("FlexRebuild")
    return normalize_settings_list(v)


def current_setting(settings_list: dict[str, Any]) -> dict[str, Any]:
    items = settings_list["ImageSettings"]
    ix = int(settings_list.get("CurrentIx", 0) or 0)
    ix = max(0, min(ix, len(items) - 1))
    return items[ix]


def set_current_correction(settings_list: dict[str, Any], corr: dict[str, Any],
                           name: str | None = None) -> dict[str, Any]:
    sl = copy.deepcopy(normalize_settings_list(settings_list))
    ix = int(sl.get("CurrentIx", 0))
    cur = sl["ImageSettings"][ix]
    cur["ImageCorrection"] = corr
    if name:
        cur["Name"] = name
    cur["Modified"] = date_dict()
    return sl
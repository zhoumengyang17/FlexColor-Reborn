"""FlexColor 4.8 二进制设置（tag 0xB4C5）的编解码。

布局（公开逆向资料 confirmed）：

* 列表：``u32 currentIx, u32 count, count × {u32 len, body}``。
* ``CImageSetting``（version 1）：version u8、Name cstr、Info cstr、Flags u32、
  Created/Modified（各为 u32 长度 + 9 字节日期）、带长度前缀的 correction 与
  description。
* ``CImageCorrection`` / ``CImageDescription`` 当前版本均为 11；读取端支持旧版本
  的字段门控（与 FlexColor 4.8 `ReadFrom` 一致）。

这里实现的是独立代码，不移植任何原始二进制。
"""

from __future__ import annotations

import struct
from typing import Any

from .settings import (
    CORRECTION_VERSION,
    CURVE_COUNT,
    DESCRIPTION_VERSION,
    MAX_CURVE_POINTS,
    MAX_STRING,
    color_corr,
    default_description,
    dot_color,
    end_points,
    film_type,
    gamma,
    gradation,
    gray4,
    highlight4,
    mode,
    new_correction,
    normalize_settings_list,
    profile_dict,
    shadow4,
)

SETTING_VERSION = 1
DATE_VERSION = 1
CURVE_VERSION = 1
POINT_CURVE_CLASS = 3
# 二进制里 DotColor 每个色调只保留 7 项中的前 3 项（XML 索引 0..2 与 7..9）。
DOT_COLOR_BINARY = (0, 1, 2, 7, 8, 9)


class _BinWriter:
    def __init__(self, order: str = ">"):
        self.order = order
        self.b = bytearray()

    def u8(self, v: int) -> None:
        self.b.append(int(v) & 0xFF)

    def flag(self, v: Any) -> None:
        self.b.append(1 if v else 0)

    def i8(self, v: Any) -> None:
        self.b.append(int(v) & 0xFF)

    def u16(self, v: int) -> None:
        self.b.extend(struct.pack(self.order + "H", int(v) & 0xFFFF))

    def i16(self, v: Any) -> None:
        self.b.extend(struct.pack(self.order + "h", max(-32768, min(32767, int(v)))))

    def u32(self, v: int) -> None:
        self.b.extend(struct.pack(self.order + "I", int(v) & 0xFFFFFFFF))

    def i32(self, v: Any) -> None:
        self.b.extend(struct.pack(self.order + "i", max(-2147483648, min(2147483647, int(v)))))

    def f32(self, v: Any) -> None:
        self.b.extend(struct.pack(self.order + "f", float(v)))

    def cstr(self, s: str | None) -> None:
        raw = (s or "").encode("utf-8", "replace").replace(b"\x00", b"")
        if len(raw) > MAX_STRING:
            raw = raw[:MAX_STRING]
            while raw and (raw[-1] & 0xC0) == 0x80:
                raw = raw[:-1]
            if raw and (raw[-1] & 0x80):
                raw = raw[:-1]
        self.b.extend(raw)
        self.b.append(0)

    def with_offset(self, body: bytes | bytearray | "_BinWriter") -> None:
        data = body.b if isinstance(body, _BinWriter) else bytes(body)
        self.u32(len(data))
        self.b.extend(data)


class _BinReader:
    def __init__(self, data: bytes, order: str = ">", pos: int = 0):
        self.b = data
        self.o = order
        self.pos = pos

    def take(self, n: int) -> bytes:
        end = self.pos + n
        if n < 0 or end > len(self.b):
            raise ValueError("二进制设置被截断")
        s = self.b[self.pos:end]
        self.pos = end
        return s

    def u8(self) -> int:
        return self.take(1)[0]

    def i8(self) -> int:
        v = self.u8()
        return v - 256 if v > 127 else v

    def flag(self) -> bool:
        return self.u8() != 0

    def u16(self) -> int:
        return struct.unpack(self.o + "H", self.take(2))[0]

    def i16(self) -> int:
        return struct.unpack(self.o + "h", self.take(2))[0]

    def u32(self) -> int:
        return struct.unpack(self.o + "I", self.take(4))[0]

    def i32(self) -> int:
        return struct.unpack(self.o + "i", self.take(4))[0]

    def f32(self) -> float:
        return struct.unpack(self.o + "f", self.take(4))[0]

    def cstr(self) -> str:
        rest = self.b[self.pos:]
        idx = rest.find(b"\x00")
        if idx < 0:
            raise ValueError("二进制设置中的字符串未以 NUL 结尾")
        self.pos += idx + 1
        return rest[:idx].decode("utf-8", "replace")

    def with_offset(self) -> "_BinReader":
        n = self.u32()
        return _BinReader(self.take(n), self.o, 0)


# ---------------------------------------------------------------------------
# 日期
# ---------------------------------------------------------------------------

def _date_fields(v: Any) -> dict[str, int]:
    out = {"Year": 0, "Month": 0, "Day": 0, "Hour": 0, "Minute": 0, "Second": 0}
    if isinstance(v, dict):
        for k in out:
            try:
                out[k] = int(v.get(k, 0) or 0)
            except (TypeError, ValueError):
                out[k] = 0
    return out


def _write_date(w: _BinWriter, date: Any) -> None:
    d = _date_fields(date)
    b = _BinWriter(w.order)
    b.u8(DATE_VERSION)
    b.i16(d["Year"])
    for k in ("Month", "Day", "Hour", "Minute", "Second"):
        b.u8(d[k])
    b.u8(0)
    w.with_offset(b)


def _read_date(r: _BinReader) -> dict[str, int]:
    rr = r.with_offset()
    rr.u8()  # version
    out = {"Year": rr.u16()}
    for k in ("Month", "Day", "Hour", "Minute", "Second"):
        out[k] = rr.u8()
    return out


# ---------------------------------------------------------------------------
# 曲线
# ---------------------------------------------------------------------------

def _write_curve(w: _BinWriter, grad: Any) -> None:
    pts: list[tuple[int, int, float]] = []
    if isinstance(grad, dict) and isinstance(grad.get("Points"), list):
        for p in grad["Points"][:MAX_CURVE_POINTS]:
            if isinstance(p, dict):
                try:
                    pts.append((int(p.get("X", 0)) & 0xFF, int(p.get("Y", 0)) & 0xFF,
                                float(p.get("DY", 1.0))))
                except (TypeError, ValueError):
                    continue
    w.i16(POINT_CURVE_CLASS)
    w.u8(CURVE_VERSION)
    w.i16(len(pts))
    for x, y, dy in pts:
        w.u8(x)
        w.u8(y)
        w.f32(dy)
    w.i16(-1)  # 无选中点


def _read_curve(r: _BinReader) -> dict[str, Any]:
    if r.i16() != POINT_CURVE_CLASS:
        raise ValueError("二进制设置：此处应为点曲线（class 3）")
    r.u8()  # version
    n = r.i16()
    if n < 0 or n > MAX_CURVE_POINTS:
        raise ValueError(f"二进制设置：曲线点数异常 {n}")
    points = []
    for _ in range(n):
        x = r.u8()
        y = r.u8()
        dy = r.f32()
        points.append({"X": x, "Y": y, "DY": dy})
    r.i16()  # selected
    return {"Points": points}


# ---------------------------------------------------------------------------
# CImageCorrection
# ---------------------------------------------------------------------------

def _profile_spec(corr: dict[str, Any], key: str) -> tuple[str, int, int]:
    v = corr.get(key)
    if isinstance(v, dict):
        try:
            return (str(v.get("Name", "") or ""), int(v.get("VRefNum", 0) or 0),
                    int(v.get("ParID", 0) or 0))
        except (TypeError, ValueError):
            return ("", 0, 0)
    return ("", 0, 0)


def correction_to_binary_body(corr: dict[str, Any], order: str = ">") -> bytes:
    c = corr or {}
    w = _BinWriter(order)
    w.u8(CORRECTION_VERSION)
    for i in range(CURVE_COUNT):
        _write_curve(w, gradation(c, i))
    w.i8(int(c.get("Contrast", 0) or 0))
    w.i8(int(c.get("Brightness", 0) or 0))
    w.f32(gamma(c))
    shadow, gray, highlight = shadow4(c), gray4(c), highlight4(c)
    for i in range(4):
        w.u8(max(0, min(16383, shadow[i])) >> 6)
        w.u8(max(0, min(255, gray[i])))
        w.u8(max(0, min(16383, highlight[i])) >> 6)
    for v in color_corr(c):
        w.i16(v)
    w.flag(c.get("ApplyCC", True))
    w.i16(int(c.get("USMAmount", 0) or 0))
    w.i16(int(c.get("USMDarkLimit", 10) or 0))
    w.i16(int(c.get("USMRadius", 10) or 0))
    w.i8(int(c.get("AutoShadow", 0) or 0))
    w.i8(int(c.get("AutoHighlight", 0) or 0))
    w.flag(c.get("RemoveCastShadow", False))
    w.flag(c.get("RemoveCastHighlight", False))
    dot, ends = dot_color(c), end_points(c)
    for k, group in enumerate((DOT_COLOR_BINARY[0:3], DOT_COLOR_BINARY[3:6])):
        w.u8(0)
        for idx in group:
            w.u8(dot[idx])
        w.u8(ends[k] if k < len(ends) else 1)
    w.flag(c.get("Convert", False))
    specs = [_profile_spec(c, "InputProfile"), _profile_spec(c, "RGBProfile"),
             _profile_spec(c, "CMYKProfile")]
    gray_profile = _profile_spec(c, "GrayProfile")
    w.cstr(specs[0][0])
    w.cstr(specs[1][0])
    w.flag(c.get("SoftProof", False))
    w.u8(film_type(c))
    w.flag(c.get("ApplyUSM", True))
    w.u8(mode(c))
    w.i16(int(c.get("Saturation", 0) or 0))
    w.i16(int(c.get("Threshold", 128) or 0))
    w.u8(int(c.get("USMNoiseLimit", 0) or 0))
    col = list(c.get("USMColFactor") or []) + [100, 100, 100]
    for i in range(3):
        w.i16(int(col[i]))
    w.flag(c.get("EnhancedShadow", False))
    w.flag(c.get("EmbedProfile", False))
    for _n, vref, par in specs:
        w.i16(vref)
        w.u32(par)
    w.cstr(specs[2][0])
    w.i16(int(c.get("Lightness", 0) or 0))
    sliders = list(c.get("GradationSliders") or []) + [0] * 6
    for i in range(6):
        w.u8(int(sliders[i]) if i < 3 else 0)
    for _ in range(3):
        w.i16(50)  # FilmMidpoint / FilmShadowComp / FilmHighlightComp（仅二进制）
    w.flag(True)  # OptimizeBW（仅二进制）
    w.flag(c.get("ApplyDust", False))
    w.i16(int(c.get("DustLevel", 50) or 0) & 0xFF)
    w.cstr(gray_profile[0])
    w.i16(gray_profile[1])
    w.u32(gray_profile[2])
    return bytes(w.b)


def correction_from_binary_body(data: bytes, order: str = ">") -> dict[str, Any]:
    r = _BinReader(data, order)
    v = r.u8()
    c = new_correction(0)
    c["Gradations"] = [_read_curve(r) for _ in range(CURVE_COUNT)]
    c["Contrast"] = r.i8()
    c["Brightness"] = r.i8()
    c["Gamma"] = r.f32()
    shadow, gray, highlight = [], [], []
    for _ in range(4):
        shadow.append(r.u8() << 6)
        gray.append(r.u8())
        highlight.append(r.u8() << 6)
    c["Shadow"], c["Gray"], c["Highlight"] = shadow, gray, highlight
    c["ColorCorr"] = [r.i16() for _ in range(36)]
    c["ApplyCC"] = r.flag()
    c["USMAmount"] = r.i16()
    c["USMDarkLimit"] = r.i16()
    c["USMRadius"] = r.i16()
    c["AutoShadow"] = r.i8()
    c["AutoHighlight"] = r.i8()
    c["RemoveCastShadow"] = r.flag()
    c["RemoveCastHighlight"] = r.flag()
    dot = dot_color(c)
    ends: list[int] = []
    for _group in (DOT_COLOR_BINARY[0:3], DOT_COLOR_BINARY[3:6]):
        r.u8()
        for idx in _group:
            dot[idx] = r.u8()
        ends.append(r.u8())
    c["DotColor"] = dot
    c["EndPoints"] = ends
    c["Convert"] = r.flag()
    input_name = r.cstr()
    if input_name == "FlexTight Input":
        input_name = "Flextight Input"
    rgb_name = r.cstr()
    c["SoftProof"] = r.flag()
    c["FilmType"] = r.u8()
    c["ApplyUSM"] = r.flag()
    c["Mode"], c["Saturation"], c["Threshold"] = 0, 0, 128
    if v >= 2:
        c["Mode"] = r.u8()
        c["Saturation"] = r.i16()
        c["Threshold"] = r.u16()
    c["USMColFactor"] = [100, 100, 100]
    if v >= 3:
        c["USMNoiseLimit"] = r.u8()
        c["USMColFactor"] = [r.i16() for _ in range(3)]
    else:
        c["USMNoiseLimit"] = 0
        c["USMRadius"] = 10
    c["EnhancedShadow"] = r.flag() if v >= 4 else True
    specs: list[list[Any]] = [[input_name, 0, 0], [rgb_name, 0, 0], [rgb_name, 0, 0]]
    if v >= 5:
        c["EmbedProfile"] = r.flag()
        for spec in specs:
            spec[1] = r.i16()
            spec[2] = r.i32()
        specs[2][0] = r.cstr()
    else:
        c["EmbedProfile"] = False
        c["Convert"] = c["Mode"] == 4
    c["Lightness"] = r.i16() if v >= 6 else 0
    sliders = [0] * 6
    if v >= 7:
        for i in range(6):
            sliders[i] = r.i8()
    if v >= 8:
        r.take(6)
    if v >= 9:
        r.take(1)
    if v >= 10:
        c["ApplyDust"] = r.flag()
        c["DustLevel"] = r.u16() & 0xFF
    else:
        c["ApplyDust"] = False
        c["DustLevel"] = 50
    if v >= 11:
        gray_prof: list[Any] = [r.cstr(), r.i16(), r.i32()]
    else:
        gray_prof = ["", 0, 0]
    for key, spec in zip(("InputProfile", "RGBProfile", "CMYKProfile"), specs):
        c[key] = profile_dict(str(spec[0] or ""), int(spec[1] or 0), int(spec[2] or 0))
    c["GrayProfile"] = profile_dict(str(gray_prof[0] or ""), int(gray_prof[1] or 0),
                                    int(gray_prof[2] or 0))
    c["GradationSliders"] = sliders[:3]
    c["streamableVersion"] = CORRECTION_VERSION
    return c


# ---------------------------------------------------------------------------
# CImageDescription
# ---------------------------------------------------------------------------

def description_to_binary_body(desc: dict[str, Any] | None, order: str = ">") -> bytes:
    d = desc or {}

    def _int(key: str, default: int) -> int:
        v = d.get(key)
        if v is None:
            return default
        try:
            return int(v)
        except (TypeError, ValueError):
            return default

    def _float(key: str, default: float) -> float:
        v = d.get(key)
        if v is None:
            return default
        try:
            return float(v)
        except (TypeError, ValueError):
            return default

    w = _BinWriter(order)
    w.u8(DESCRIPTION_VERSION)
    w.u8(_int("Frame", 1))
    w.flag(d.get("Mirror", False))
    w.i16(_int("Resolution", 300))
    w.i8(_int("Descreen", 0))
    w.flag(True)   # unit is cm（仅二进制）
    w.flag(False)
    w.u8(_int("AdaptiveLight", 0))
    w.f32(_float("Zoom", 100.0))
    w.f32(_float("CropLeft", 0.0))
    w.f32(_float("CropTop", 0.0))
    w.f32(_float("CropRight", 0.0))
    w.f32(_float("CropBottom", 0.0))
    w.flag(True)   # extended white（仅二进制）
    rot = _int("Rotation", 0)
    w.i16(0 if rot == 1 else rot)  # DecodeFrom 把 XML Rotation 1 当作 0
    w.u8(_int("CaptureType", 0))
    w.i16(_int("Exposure", 12))
    w.i16(_int("Aperture", 9))
    w.i8(_int("ResizeLevel", 1))
    w.f32(_float("ISO", 50.0))
    w.flag(d.get("AutoFocus", True) if d.get("AutoFocus") is not None else True)
    w.i16(_int("FeederPosition", 1))
    return bytes(w.b)


def description_from_binary_body(data: bytes, order: str = ">") -> dict[str, Any]:
    r = _BinReader(data, order)
    v = r.u8()
    d = default_description()
    d["streamableVersion"] = v
    d["Frame"] = r.u8()
    if v < 4:
        r.take(2)
    d["Mirror"] = r.flag()
    d["Resolution"] = r.u16()
    d["Descreen"] = r.i8()
    r.take(2)
    d["AdaptiveLight"] = r.u8()
    zoom, crop = 100.0, [0.0, 0.0, 0.0, 0.0]
    rotation, capture, exposure, aperture = 0, 0, 12, 9
    resize, iso, auto_focus, feeder = 1, 50.0, True, 1
    if v >= 2:
        zoom = r.f32()
        crop = [r.f32() for _ in range(4)]
        if v >= 3:
            r.u8()
        if v >= 5:
            rotation = r.i16()
        if v >= 6:
            capture = r.u8()
        if v >= 7:
            exposure = r.i16()
            aperture = r.i16()
        if v >= 8:
            resize = r.i8()
        if v >= 9:
            iso = r.f32()
        if v >= 10:
            auto_focus = r.flag()
        if v >= 11:
            feeder = r.i16()
    d.update({
        "Zoom": zoom, "CropLeft": crop[0], "CropTop": crop[1],
        "CropRight": crop[2], "CropBottom": crop[3], "Rotation": rotation,
        "CaptureType": capture, "Exposure": exposure, "Aperture": aperture,
        "ResizeLevel": resize, "ISO": iso, "AutoFocus": auto_focus,
        "FeederPosition": feeder, "streamableVersion": v,
    })
    return d


# ---------------------------------------------------------------------------
# CImageSetting 与设置列表
# ---------------------------------------------------------------------------

def setting_to_binary_body(setting: dict[str, Any], order: str = ">") -> bytes:
    s = setting or {}
    w = _BinWriter(order)
    w.u8(SETTING_VERSION)
    w.cstr(s.get("Name", "") or "")
    w.cstr(s.get("Info", "") or "")
    w.u32(int(s.get("Flags", 0) or 0))
    _write_date(w, s.get("Created"))
    _write_date(w, s.get("Modified"))
    w.with_offset(correction_to_binary_body(s.get("ImageCorrection") or {}, order))
    w.with_offset(description_to_binary_body(s.get("ImageDescription"), order))
    return bytes(w.b)


def setting_from_binary_body(data: bytes, order: str = ">") -> dict[str, Any]:
    r = _BinReader(data, order)
    r.u8()  # version
    name = r.cstr()
    info = r.cstr()
    flags = r.u32()
    created = _read_date(r)
    modified = _read_date(r)
    corr = correction_from_binary_body(r.with_offset().b, order)
    desc = description_from_binary_body(r.with_offset().b, order)
    return {
        "Name": name, "Info": info, "Flags": flags,
        "Created": created, "Modified": modified,
        "ImageCorrection": corr, "ImageDescription": desc,
    }


def settings_to_binary(settings_list: dict[str, Any], order: str = ">") -> bytes:
    sl = normalize_settings_list(settings_list)
    w = _BinWriter(order)
    w.u32(int(sl.get("CurrentIx", 0) or 0))
    w.u32(len(sl["ImageSettings"]))
    for s in sl["ImageSettings"]:
        w.with_offset(setting_to_binary_body(s, order))
    return bytes(w.b)


def settings_from_binary(data: bytes, order: str = ">") -> dict[str, Any]:
    r = _BinReader(data, order)
    current_ix = r.u32()
    count = r.u32()
    if count > 10000:
        raise ValueError("二进制设置数量异常")
    settings = []
    for _ in range(count):
        settings.append(setting_from_binary_body(r.with_offset().b, order))
    return normalize_settings_list({"CurrentIx": current_ix, "ImageSettings": settings})


# ---------------------------------------------------------------------------
# 标签预留规则
# ---------------------------------------------------------------------------

def binary_tag_size(n: int) -> int:
    """FlexColor 给 0xB4C5 预留的 tag count（略过 200000 的倍数）。"""
    return (max(0, n - 2) // 200000 + 1) * 200000


def xml_tag_payload(xml: bytes) -> bytes:
    """0xC519 的完整载荷：u32 长度 + XML，补齐到 400000 的倍数（至少 400000）。"""
    payload = struct.pack(">I", len(xml)) + xml
    pad = (len(payload) // 400000 + 1) * 400000
    return payload.ljust(pad, b"\x00")


def binary_tag_payload(settings_list: dict[str, Any], order: str = ">") -> bytes:
    raw = settings_to_binary(settings_list, order)
    target = binary_tag_size(len(raw))
    return raw.ljust(target, b"\x00")
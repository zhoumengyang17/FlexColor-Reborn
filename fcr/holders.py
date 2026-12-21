"""片夹（holder）、画幅（frame）与光学码（15-bit）的表与编解码。

* 标准片夹代码（15-bit）取自公开逆向资料的 848 片夹表；画幅尺寸是**标称胶片
  尺寸**，仅用于模拟扫描的取景比例，不是逐像素的片夹几何表。
* 光学码条：33 格 × 0.08 cm = 2.64 cm，位于 CCD 视野中央；校验格 0/32 亮、
  奇数格 1..31 暗；数据位在偶数格 2..30（格 30 = LSB，格 2 = MSB）共 15 bit。
* 解码阈值：``hi = 0.75 × 期望白``、``lo = hi / 2``；读取只使用绿通道。
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

HOLDER_ERRORS = {
    -1: ("No holder inserted!", "未放入片夹（空鼓）"),
    -2: ("Holder not recognized!", "无法识别片夹（4 次重试仍无有效码或 code=0）"),
    -3: ("Invalid holder!", "片夹存在但不适用于该机型/光圈"),
}
RETRY_OFFSETS = (0, 2500, 5000, 7500)  # 鼓位置步进重试偏移
CELLS = 33
CELL_CM = 0.08
BAR_CM = CELLS * CELL_CM  # 2.64 cm


@dataclass(frozen=True)
class FrameSpec:
    code: int
    sub: int
    name: str
    width_cm: float
    height_cm: float
    category: str
    holder_name: str
    dims_inferred: bool = True

    @property
    def code_hex(self) -> str:
        return f"0x{self.code:04x}"

    @property
    def key(self) -> str:
        return f"{self.code:04x}:{self.sub}"

    def as_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["code_hex"] = self.code_hex
        d["key"] = self.key
        return d


# 标准片夹：代码、名称、画幅（标称 cm）
_HOLDER_DEFS: list[dict[str, Any]] = [
    {"code": 0x7601, "name": "35mm 24×36（双光圈）", "frames": [
        {"sub": 1, "name": "24×36", "w": 2.4, "h": 3.6, "cat": "35mm"},
        {"sub": 2, "name": "36×24", "w": 3.6, "h": 2.4, "cat": "35mm"},
    ]},
    {"code": 0x7602, "name": "4×5 大画幅", "frames": [
        {"sub": 1, "name": "4×5", "w": 10.2, "h": 12.7, "cat": "大画幅"}]},
    {"code": 0x7603, "name": "6×7", "frames": [
        {"sub": 1, "name": "6×7", "w": 6.0, "h": 7.0, "cat": "120"}]},
    {"code": 0x7604, "name": "6×6 ×2（双幅）", "frames": [
        {"sub": 1, "name": "6×6（上）", "w": 6.0, "h": 6.0, "cat": "120"},
        {"sub": 2, "name": "6×6（下）", "w": 6.0, "h": 6.0, "cat": "120"},
    ]},
    {"code": 0x7608, "name": "A4 平板稿", "frames": [
        {"sub": 1, "name": "A4", "w": 21.0, "h": 29.7, "cat": "平板/反射"}]},
    {"code": 0x760A, "name": "6×6 / 6×4.5", "frames": [
        {"sub": 1, "name": "6×6", "w": 6.0, "h": 6.0, "cat": "120"},
        {"sub": 2, "name": "6×4.5", "w": 6.0, "h": 4.5, "cat": "120"},
    ]},
    {"code": 0x7701, "name": "6×9", "frames": [
        {"sub": 1, "name": "6×9", "w": 5.6, "h": 8.4, "cat": "120"}]},
    {"code": 0x7702, "name": "6×8", "frames": [
        {"sub": 1, "name": "6×8", "w": 5.6, "h": 7.6, "cat": "120"}]},
    {"code": 0x7703, "name": "4.5×6", "frames": [
        {"sub": 1, "name": "4.5×6", "w": 4.15, "h": 5.6, "cat": "120"}]},
    {"code": 0x7704, "name": "9×12", "frames": [
        {"sub": 1, "name": "9×12", "w": 9.0, "h": 12.0, "cat": "大画幅"}]},
    {"code": 0x7705, "name": "12×17", "frames": [
        {"sub": 1, "name": "12×17", "w": 12.0, "h": 17.0, "cat": "大画幅"}]},
    {"code": 0x7706, "name": "36×24 ×5（整条）", "frames": [
        {"sub": 1, "name": "整条 36×24×5", "w": 3.6, "h": 17.5, "cat": "35mm 条带"}]},
    {"code": 0x7707, "name": "24×36 ×4（整条）", "frames": [
        {"sub": 1, "name": "整条 24×36×4", "w": 2.4, "h": 14.0, "cat": "35mm 条带"}]},
    {"code": 0x7708, "name": "60×170", "frames": [
        {"sub": 1, "name": "6×17", "w": 6.0, "h": 17.0, "cat": "120 宽幅"}]},
    {"code": 0x7709, "name": "60×120", "frames": [
        {"sub": 1, "name": "6×12", "w": 6.0, "h": 12.0, "cat": "120 宽幅"}]},
    {"code": 0x770A, "name": "4×6 Reflective（反射稿）", "frames": [
        {"sub": 1, "name": "4×6 反射稿", "w": 10.2, "h": 15.2, "cat": "反射"}]},
    {"code": 0x770B, "name": "6×6 ×3", "frames": [
        {"sub": 1, "name": "6×6（单幅）", "w": 6.0, "h": 6.0, "cat": "120"}]},
    {"code": 0x770C, "name": "24×36 ×6（整条）", "frames": [
        {"sub": 1, "name": "整条 24×36×6", "w": 2.4, "h": 21.0, "cat": "35mm 条带"}]},
    {"code": 0x770D, "name": "24×65", "frames": [
        {"sub": 1, "name": "24×65", "w": 2.4, "h": 6.5, "cat": "特殊"}]},
    {"code": 0x7715, "name": "35 mm Slide", "frames": [
        {"sub": 1, "name": "35mm 幻灯片", "w": 2.4, "h": 3.6, "cat": "幻灯片"}]},
    {"code": 0x7277, "name": "60 mm Slide", "frames": [
        {"sub": 1, "name": "60mm 幻灯片", "w": 6.0, "h": 6.0, "cat": "幻灯片"}]},
    {"code": 0x07D3, "name": "24×36 ×2", "frames": [
        {"sub": 1, "name": "24×36（双幅）", "w": 2.4, "h": 3.6, "cat": "35mm"}]},
]

# 别名 / 旧代码（15-bit 反转或旧分配，公开资料标为 inferred，仅展示）
HOLDER_ALIASES: list[dict[str, Any]] = [
    {"code": 0x770E, "note": "旧代码 / 别名行"},
    {"code": 0x4001, "alias_of": 0x0837, "note": "别名（15-bit 反转或旧分配）"},
    {"code": 0x6200, "alias_of": 0x0023, "note": "别名（15-bit 反转或旧分配）"},
]

FRAMES: list[FrameSpec] = []
for _h in _HOLDER_DEFS:
    for _f in _h["frames"]:
        FRAMES.append(FrameSpec(code=_h["code"], sub=_f["sub"], name=_f["name"],
                                width_cm=_f["w"], height_cm=_f["h"], category=_f["cat"],
                                holder_name=_h["name"]))
FRAME_BY_KEY = {f.key: f for f in FRAMES}
FRAME_BY_CODE: dict[int, FrameSpec] = {}
for _f in FRAMES:
    FRAME_BY_CODE.setdefault(_f.code, _f)


def get_frame(code: int, sub: int = 1) -> FrameSpec | None:
    return FRAME_BY_KEY.get(f"{int(code):04x}:{int(sub)}") or FRAME_BY_CODE.get(int(code))


def sim_frames() -> list[dict[str, Any]]:
    """UI / 模拟器可选的单片夹画幅（顺序按常用程度）。"""
    wanted = ["760a:1", "760a:2", "7603:1", "7701:1", "7702:1", "7703:1", "7602:1",
              "7601:1", "7715:1", "7277:1", "770b:1"]
    return [FRAME_BY_KEY[k].as_dict() for k in wanted if k in FRAME_BY_KEY]


def holder_table() -> dict[str, Any]:
    return {
        "holders": [
            {"code": f"0x{h['code']:04x}", "code_int": h["code"], "name": h["name"],
             "frames": h["frames"]} for h in _HOLDER_DEFS
        ],
        "aliases": [{"code": f"0x{a['code']:04x}", **{k: v for k, v in a.items() if k != "code"}}
                    for a in HOLDER_ALIASES],
        "errors": {str(k): {"message": v[0], "zh": v[1]} for k, v in HOLDER_ERRORS.items()},
        "note": "代码来自公开逆向资料；画幅宽高为标称胶片尺寸，仅用于模拟取景。",
    }


# ---------------------------------------------------------------------------
# 15-bit 光学码 ↔ 33 格
# ---------------------------------------------------------------------------

def code_to_cells(code: int) -> list[bool]:
    """生成 33 格亮/暗（True=亮）。"""
    if not 0 <= int(code) <= 0x7FFF:
        raise ValueError("holder code 必须为 15-bit（0..0x7FFF）")
    cells = [False] * CELLS
    cells[0] = True
    cells[32] = True
    for cell in range(2, 31, 2):
        bit = (30 - cell) // 2  # 格 30 = LSB，格 2 = MSB
        cells[cell] = bool((int(code) >> bit) & 1)
    return cells


def cells_to_code(cells: list[bool] | tuple[bool, ...]) -> dict[str, Any]:
    """校验 33 格并解出 15-bit 代码。返回 {result, code, message, zh}。"""
    if len(cells) != CELLS:
        return {"result": -2, "code": None, "cells": list(cells),
                "message": HOLDER_ERRORS[-2][0], "zh": HOLDER_ERRORS[-2][1],
                "detail": f"cell count {len(cells)}"}
    if not any(cells):
        return {"result": -1, "code": None, "cells": list(cells),
                "message": HOLDER_ERRORS[-1][0], "zh": HOLDER_ERRORS[-1][1], "detail": "empty drum"}
    if not cells[0] or not cells[32] or any(cells[i] for i in range(1, 32, 2)):
        return {"result": -2, "code": None, "cells": list(cells),
                "message": HOLDER_ERRORS[-2][0], "zh": HOLDER_ERRORS[-2][1],
                "detail": "check cells failed"}
    code = 0
    for cell in range(2, 31, 2):
        if cells[cell]:
            code |= 1 << ((30 - cell) // 2)
    if code == 0:
        return {"result": -2, "code": None, "cells": list(cells),
                "message": HOLDER_ERRORS[-2][0], "zh": HOLDER_ERRORS[-2][1], "detail": "code == 0"}
    return {"result": 0, "code": code, "cells": list(cells),
            "message": "OK", "zh": "已识别", "detail": f"0x{code:04x}"}


def render_code_line(code: int, total_px: int = 1200, bar_frac: float = BAR_CM / 8.0,
                     white: float = 15000.0, dark: float = 2500.0) -> list[float]:
    """渲染一行绿通道数据（33 格码条居中）。"""
    cells = code_to_cells(code)
    total_px = max(66, int(total_px))
    bar_px = max(CELLS, int(round(total_px * bar_frac)))
    x0 = (total_px - bar_px) // 2
    line = [float(white)] * total_px
    cw = bar_px / CELLS
    for i, bright in enumerate(cells):
        a = x0 + int(round(i * cw))
        b = x0 + int(round((i + 1) * cw))
        val = white * (0.97 if bright else 0.0) + (0.0 if bright else dark)
        for x in range(max(0, a), min(total_px, b)):
            line[x] = val
    return line


def decode_code_line(green_line: Any, expected_white: float | None = None) -> dict[str, Any]:
    """从一行绿通道（全宽）中解码光学码。

    阈值：hi = 0.75 × 期望白；首尾亮段定位码条，计算格距，再在每格中心采样。
    返回 ``{result, code, message, cells, ...}``；-1=空鼓，-2=无法识别。
    """
    import numpy as np

    line = np.asarray(green_line, dtype=np.float64).ravel()
    n = line.size
    if n < 40:
        return {"result": -1, "code": None, "message": HOLDER_ERRORS[-1][0],
                "zh": HOLDER_ERRORS[-1][1], "detail": "line too short"}
    if expected_white is None:
        expected_white = float(np.percentile(line, 95.0))
    if expected_white <= 1:
        return {"result": -1, "code": None, "message": HOLDER_ERRORS[-1][0],
                "zh": HOLDER_ERRORS[-1][1], "detail": "no signal"}
    hi = 0.75 * expected_white
    lo = hi / 2.0
    bright = line >= hi
    # 暗段（连续非亮像素）
    dark_idx = np.flatnonzero(~bright)
    if dark_idx.size < 3:
        return {"result": -1, "code": None, "message": HOLDER_ERRORS[-1][0],
                "zh": HOLDER_ERRORS[-1][1], "detail": "no dark run (empty drum)"}
    # 找连续暗段
    runs: list[tuple[int, int]] = []
    start = prev = int(dark_idx[0])
    for v in dark_idx[1:]:
        v = int(v)
        if v == prev + 1:
            prev = v
        else:
            runs.append((start, prev + 1))
            start = prev = v
    runs.append((start, prev + 1))
    long_runs = [(a, b) for a, b in runs if b - a >= 2]
    if not long_runs:
        return {"result": -1, "code": None, "message": HOLDER_ERRORS[-1][0],
                "zh": HOLDER_ERRORS[-1][1], "detail": "no dark run ≥ 3 px"}
    dark_start = long_runs[0][0]
    dark_end = long_runs[-1][1]
    if dark_end - dark_start < 20:
        return {"result": -2, "code": None, "message": HOLDER_ERRORS[-2][0],
                "zh": HOLDER_ERRORS[-2][1], "detail": "bar too narrow"}
    # 暗区覆盖格 1..31：从格 1 起点到格 32 起点共 31 格
    cell_w = (dark_end - dark_start) / 31.0
    bar_start = dark_start - cell_w  # 格 0 左缘在首段暗区（格 1）左侧一格
    dark_level = float(np.percentile(line[~bright], 20.0)) if np.any(~bright) else 0.0
    mid = (hi + max(lo, min(dark_level, lo))) / 2.0
    cells: list[bool] = []
    for i in range(CELLS):
        center = bar_start + (i + 0.5) * cell_w
        a = int(round(center - max(1.0, cell_w * 0.25)))
        b = int(round(center + max(1.0, cell_w * 0.25)))
        a, b = max(0, a), min(n, max(a + 1, b))
        sample = float(np.mean(line[a:b]))
        cells.append(sample >= mid)
    res = cells_to_code(cells)
    res.update({"cell_width_px": round(cell_w, 3), "bar_start_px": round(bar_start, 2),
                "dark_start": dark_start, "dark_end": dark_end, "mid": round(mid, 1)})
    return res


def code_result_to_frame(code: int) -> dict[str, Any]:
    """把识别出的 15-bit 代码映射到本机 848 片夹表。"""
    spec = FRAME_BY_CODE.get(int(code))
    if spec is None:
        return {"result": -3, "code": code, "message": HOLDER_ERRORS[-3][0],
                "zh": HOLDER_ERRORS[-3][1], "frame": None}
    return {"result": 0, "code": code, "message": "OK", "zh": "已识别",
            "frame": spec.as_dict()}


def find_code_by_name(query: str) -> FrameSpec | None:
    raw = query.strip().lower()
    for f in FRAMES:
        if raw == f.code_hex or raw == f.key:
            return f
    # 允许 6x4.5 / 4x5 / 35mm 这类 ASCII 写法，统一成 × 再匹配中文名
    q = raw.replace(" ", "").replace("*", "×").replace("x", "×")
    for f in FRAMES:
        name = f.name.lower().replace(" ", "")
        if q and (q in name or q == f.code_hex.replace("x", "×")):
            return f
    return None
"""FCReborn 非破坏编辑元数据（FlexEdit）与图像处理入口。"""
from __future__ import annotations

import copy
from typing import Any

import numpy as np

from . import ai_dust, effects, geometry, retouch


def default_flexedit() -> dict[str, Any]:
    return {
        "version": 1,
        "geometry": geometry.normalize_geometry({}),
        "heal": {"enabled": True, "strokes": []},
        "effects": effects.default_effects(),
    }


def normalize_flexedit(raw: Any) -> dict[str, Any]:
    src = raw if isinstance(raw, dict) else {}
    heal = src.get("heal") if isinstance(src.get("heal"), dict) else {}
    return {
        "version": 1,
        "geometry": geometry.normalize_geometry(src.get("geometry") if isinstance(src.get("geometry"), dict) else {}),
        "heal": retouch.normalize_heal(heal),
        "effects": effects.normalize_effects(src.get("effects")),
    }


def get_flexedit(settings_list: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(settings_list, dict):
        return default_flexedit()
    return normalize_flexedit(settings_list.get("FlexEdit"))


def set_flexedit(settings_list: dict[str, Any], flex: dict[str, Any]) -> dict[str, Any]:
    """返回写入归一化 FlexEdit 的深拷贝设置（不修改入参）。"""
    sl = copy.deepcopy(settings_list) if isinstance(settings_list, dict) else {}
    sl["FlexEdit"] = normalize_flexedit(flex)
    return sl


def geometry_of(settings_list: dict[str, Any] | None) -> dict[str, Any]:
    return get_flexedit(settings_list)["geometry"]


def heal_of(settings_list: dict[str, Any] | None) -> dict[str, Any]:
    return get_flexedit(settings_list)["heal"]


def apply_all(arr: np.ndarray, settings_list: dict[str, Any] | None,
              mask_loader: Any = None) -> np.ndarray:
    """在打包后的图像上应用几何变换（拉直→透视→裁剪）与修复笔。

    调用前显影 / 去色罩 / 镜像已经完成，因此坐标与界面所见完全一致。
    ``mask_loader(ai, settings_list)`` 返回 AI 强力除尘增量（可选）。
    """
    if arr is None or not isinstance(settings_list, dict):
        return arr
    flex = get_flexedit(settings_list)
    fx = flex.get("effects") or effects.default_effects()
    out = arr
    ai = ((fx.get("dust") or {}).get("ai") or {})
    if ai.get("enabled") and ai.get("id") and mask_loader is not None:
        try:
            data = mask_loader(ai, settings_list)
        except Exception:  # noqa: BLE001 — 增量缺失时保留原图，不阻断其他调整
            data = None
        if data:
            out = ai_dust.apply_delta(out, data, ai, flip=bool(data.get("flip")))
    out = effects.apply_lens(out, fx.get("lens") or {})
    out = geometry.apply_geometry(out, flex["geometry"])
    heal = flex.get("heal") or {}
    if heal.get("enabled", True) and heal.get("strokes"):
        out = retouch.apply_strokes(out, heal["strokes"], enabled=True)
    finish_fx = dict(fx)
    finish_fx["lens"] = {"distortion": 0.0, "ca": 0.0}
    out = effects.apply_finish(out, finish_fx)
    return out


def effective_size(width: int, height: int, settings_list: dict[str, Any] | None) -> tuple[int, int]:
    """按当前 FlexEdit 几何参数估算输出像素尺寸。"""
    geo = geometry_of(settings_list)
    return geometry.output_size(int(width), int(height), geo)


def summary(settings_list: dict[str, Any] | None) -> dict[str, Any]:
    """供状态栏 / 界面展示的非破坏调整栈摘要。"""
    flex = get_flexedit(settings_list)
    g = flex["geometry"]
    h = flex["heal"]
    return {
        "geometry": copy.deepcopy(g),
        "heal": {"enabled": bool(h.get("enabled", True)), "count": len(h.get("strokes") or [])},
        "effects": effects.summary(flex.get("effects")),
        "has_geometry": not geometry.is_identity(g),
    }
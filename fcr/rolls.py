"""同卷参数继承：保存一整套非破坏调整（不含逐张修复/裁剪），应用到同卷其他照片。"""
from __future__ import annotations

import copy
import json
import re
import time
from pathlib import Path
from typing import Any

from . import effects as FX
from . import settings as S


def rolls_file(root: str | Path) -> Path:
    return Path(root) / "out" / "roll_presets.json"


def load_roll_presets(root: str | Path) -> list[dict[str, Any]]:
    p = rolls_file(root)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return []
    if not isinstance(data, list):
        return []
    out: list[dict[str, Any]] = []
    for it in data[:80]:
        if not isinstance(it, dict):
            continue
        if not it.get("id") or not it.get("name"):
            continue
        if not isinstance(it.get("correction"), dict):
            continue
        out.append(it)
    return out


def _write_rolls(root: str | Path, rolls: list[dict[str, Any]]) -> None:
    p = rolls_file(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(rolls[:80], ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(p)


def save_roll_preset(root: str | Path, name: str, correction: dict[str, Any],
                     description: dict[str, Any] | None = None,
                     source_name: str = "",
                     effects: dict[str, Any] | None = None) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    clean = re.sub(r"\s+", " ", str(name or "").strip())[:60]
    if not clean:
        raise ValueError("请填写同卷参数名称")
    rolls = load_roll_presets(root)
    used = {str(r.get("id") or "") for r in rolls}
    base = f"rp_{int(time.time() * 1000)}"
    rid = base
    n = 1
    while rid in used:
        rid = f"{base}_{n}"
        n += 1
    entry = {
        "id": rid,
        "name": clean,
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
        "source_name": str(source_name or "")[:120],
        "correction": copy.deepcopy(correction),
        "description": copy.deepcopy(description or {}),
    }
    if isinstance(effects, dict):
        fx = FX.normalize_effects(effects)
        fx["dust"] = {"enabled": True, "spots": [], "ai": FX.default_ai_dust()}  # 逐张除尘结果不跟随同卷继承
        entry["effects"] = fx
    rolls = [r for r in rolls if r.get("name") != clean]
    rolls.insert(0, entry)
    _write_rolls(root, rolls)
    return entry, rolls


def delete_roll_preset(root: str | Path, roll_id: str) -> list[dict[str, Any]]:
    rolls = [r for r in load_roll_presets(root) if str(r.get("id")) != str(roll_id)]
    _write_rolls(root, rolls)
    return rolls


def roll_public(roll: dict[str, Any]) -> dict[str, Any]:
    """列表接口用的摘要，不返回庞大的参数树。"""
    corr = roll.get("correction") or {}
    mode = {0: "红绿蓝", 2: "灰度", 3: "线稿黑白"}.get(int(corr.get("Mode", 0) or 0), "红绿蓝")
    return {
        "id": roll.get("id"),
        "name": roll.get("name"),
        "created": roll.get("created"),
        "source_name": roll.get("source_name"),
        "mode": mode,
        "density": bool((corr.get("DensityCorrection") or {}).get("Enabled"))
        if isinstance(corr.get("DensityCorrection"), dict) else False,
    }


def apply_roll_preset(settings_list: dict[str, Any], roll: dict[str, Any]) -> dict[str, Any]:
    """把同卷参数写入一份 SettingsList；保留目标照片的 FlexEdit（裁剪/修复按张独立）。"""
    sl = copy.deepcopy(settings_list)
    cur = S.current_setting(sl)
    corr = copy.deepcopy(roll.get("correction") or {})
    if not isinstance(corr, dict):
        raise ValueError("同卷参数缺少 ImageCorrection")
    desc_in = roll.get("description") if isinstance(roll.get("description"), dict) else {}
    desc = copy.deepcopy(cur.get("ImageDescription") or S.default_description())
    for k, v in desc_in.items():
        if k in ("Resolution",):
            continue
        desc[k] = copy.deepcopy(v)
    cur["ImageCorrection"] = corr
    cur["ImageDescription"] = desc
    cur["Name"] = f"同卷 · {roll.get('name')}"
    cur["Modified"] = S.date_dict()
    # FlexEdit：裁剪 / 修复笔逐张独立；HSL / 黑白 / 镜头 / 颗粒 / 暗角等胶片效果随同卷继承（不含逐张除尘斑点）
    roll_fx = roll.get("effects")
    if isinstance(roll_fx, dict):
        from . import edits
        flex = edits.get_flexedit(sl)
        fx = FX.normalize_effects(roll_fx)
        fx["dust"] = {"enabled": True, "spots": [], "ai": FX.default_ai_dust()}
        flex["effects"] = fx
        sl = edits.set_flexedit(sl, flex)
    return sl
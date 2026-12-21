"""内置示例：生成 examples/demo_848.fff（首次运行或用户要求时）。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .scanner import PROJECT_ROOT, simulate_scan

DEMO_FILENAME = "demo_848.fff"
DEMO_SCENE = "demo_scene.jpg"


def demo_path(root: str | Path | None = None) -> Path:
    root = Path(root) if root else PROJECT_ROOT
    return root / "examples" / DEMO_FILENAME


def ensure_demo(root: str | Path | None = None, *, force: bool = False, dpi: int = 950,
                frame_key: str = "760a:2") -> Path:
    """若示例 3F 不存在（或 force），模拟扫描一张 6×4.5 的 848 片夹。"""
    root = Path(root) if root else PROJECT_ROOT
    target = demo_path(root)
    if target.exists() and not force:
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    scene = root / "assets" / DEMO_SCENE
    result = simulate_scan(scene if scene.exists() else None, frame_key=frame_key, dpi=dpi,
                           output_path=target, firmware_dir=None, seed=848)
    log_path = target.with_suffix(".scan.json")
    log_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return target


def demo_summary(root: str | Path | None = None) -> dict[str, Any]:
    p = ensure_demo(root)
    return {"path": str(p), "exists": p.exists(), "size": p.stat().st_size if p.exists() else 0}
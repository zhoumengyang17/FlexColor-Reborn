"""PyInstaller 打包入口（`python tools/desktop_entry.py` 可用于开发调试）。"""
from __future__ import annotations

import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fcr.desktop import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
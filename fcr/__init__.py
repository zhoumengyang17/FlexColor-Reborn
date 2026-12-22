"""FlexColor Reborn —— 洁净室重写的哈苏 FlexColor 4.8.x 显影 / 扫描工作台。

本项目只包含独立编写的源代码，不包含或分发任何哈苏（Hasselblad / Imacon）二进制文件、
固件或 ICC 资源。格式与协议细节来自公开的逆向研究（narrowstacks/flexdrum 文档、本机静态分析）。
"""

from __future__ import annotations

import sys

# 各平台沿用哈苏官方 FlexColor 最终版本线，再追加一位：
#   Windows 官方最终版 4.8.9.1  → 4.8.9.1.12
#   macOS   官方最终版 4.8.13   → 4.8.13.11
WINDOWS_VERSION = "4.8.9.1.12"
MACOS_VERSION = "4.8.13.11"


def version_for_platform(platform_name: str | None = None) -> str:
    """返回指定平台（默认当前运行平台）对应的应用版本号。"""
    plat = sys.platform if platform_name is None else platform_name
    return MACOS_VERSION if plat == "darwin" else WINDOWS_VERSION


__version__ = version_for_platform()
APP_NAME = "FlexColor Reborn"
APP_TITLE = "FlexColor Reborn · 洁净室重写版"
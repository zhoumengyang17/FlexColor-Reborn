"""macOS .app 无浏览器冒烟测试（在 macOS runner 上运行）。

用法：
  python tools/macos_smoke.py "dist/FlexColor Reborn.app"

验证内容：
- Info.plist 版本号、bundle id、图标声明；
- 直接执行 .app/Contents/MacOS 下的入口，带 --no-browser 启动本地服务；
- 首次运行在临时数据目录释放示例；
- GET /、/static/app.js、/api/state、/api/system-theme 正常返回；
- 版本号与 fcr.__version__ 一致；退出后进程正常结束。
"""
from __future__ import annotations

import json
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from fcr import __version__  # noqa: E402

assert __version__ == "4.8.13.14", f"macOS 版本号异常：{__version__!r}"


def fetch(url: str, timeout: float = 5.0) -> bytes:
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        if resp.status != 200:
            raise AssertionError(f"{url} -> HTTP {resp.status}")
        return resp.read()


def main() -> int:
    if len(sys.argv) < 2:
        raise SystemExit("用法：python tools/macos_smoke.py <FlexColor Reborn.app>")
    app = Path(sys.argv[1]).resolve()
    info_path = app / "Contents" / "Info.plist"
    if not info_path.is_file():
        raise SystemExit(f"不是有效的 .app：缺少 {info_path}")
    info = plistlib.loads(info_path.read_bytes())
    bundle_id = str(info.get("CFBundleIdentifier", ""))
    exe_name = str(info.get("CFBundleExecutable") or info.get("CFBundleName") or "FlexColor Reborn")
    exe = app / "Contents" / "MacOS" / exe_name
    assert exe.is_file(), f"缺少可执行文件：{exe}"
    assert info.get("CFBundleShortVersionString") == __version__, info.get("CFBundleShortVersionString")
    assert info.get("LSMinimumSystemVersion") == "11.0", info.get("LSMinimumSystemVersion")
    assert bundle_id == "io.github.zhoumengyang17.flexcolor-reborn", bundle_id
    assert info.get("CFBundleIconFile"), "Info.plist 缺少 CFBundleIconFile"
    icon = app / "Contents" / "Resources" / str(info["CFBundleIconFile"])
    assert icon.is_file(), f"缺少图标：{icon}"

    home = Path(tempfile.mkdtemp(prefix="fcr_macos_smoke_"))
    env = dict(os.environ)
    env["FCR_DESKTOP_HOME"] = str(home)
    env["FCR_BROWSER_EXE"] = "/nonexistent-browser-for-smoke"
    proc = subprocess.Popen([str(exe), "--no-browser"], env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        port_file = home / "server.port"
        port = None
        deadline = time.time() + 90
        while time.time() < deadline:
            if proc.poll() is not None:
                out = proc.stdout.read() if proc.stdout else ""
                raise SystemExit(f"进程提前退出（{proc.returncode}）：\n{out}\n日志：{home / 'app.log'}")
            if port_file.is_file():
                try:
                    port = int(port_file.read_text(encoding="ascii").strip())
                    break
                except (OSError, ValueError):
                    pass
            time.sleep(0.2)
        assert port, "等待 server.port 超时"
        base = f"http://127.0.0.1:{port}"
        html = fetch(base + "/").decode("utf-8", "replace")
        assert "FlexColor" in html, "首页不包含 FlexColor"
        js = fetch(base + "/static/app.js").decode("utf-8", "replace")
        assert "IS_MAC" in js, "静态 app.js 不完整"
        state = json.loads(fetch(base + "/api/state").decode("utf-8"))
        assert state["app"]["version"] == __version__, state["app"]
        assert state["app"]["name"] == "FlexColor Reborn", state["app"]
        assert isinstance(state["system_dark"], bool), f"macOS 系统主题读取异常：{state['system_dark']!r}"
        theme = json.loads(fetch(base + "/api/system-theme").decode("utf-8"))
        assert isinstance(theme.get("system_dark"), bool), theme
        assert (home / "data" / "examples" / "demo_848.fff").is_file(), "未释放示例 3F"
        assert (home / "data" / "assets" / "demo_scene.jpg").is_file(), "未释放演示照片"
        assert state["has_file"] is True, "启动后未自动打开示例"
        bundled_components = any((p / "components").is_dir() for p in app.rglob("seed") if p.is_dir())
        ai = None
        if bundled_components:
            ai = json.loads(fetch(base + "/api/dust/ai/status").decode("utf-8"))
            assert ai.get("installed") is True, f"内置 AI 组件未在首次启动释放：{ai}"
            assert ai.get("installed_release") == "pureneg-cbcc9fc825ba-v1", ai
            assert (home / "data" / "components").is_dir(), "数据目录缺少释放后的 components/"
        print(json.dumps({
            "ok": True, "version": __version__, "bundle_id": bundle_id,
            "executable": exe_name, "platform": state["app"]["platform"],
            "system_dark": state["system_dark"], "library_count": state["library_count"],
            "html_bytes": len(html), "port": port,
            "bundled_ai": bool(ai), "ai_release": (ai or {}).get("installed_release", ""),
            "ai_provider": (ai or {}).get("provider", ""),
        }, ensure_ascii=False))
        return 0
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=10)
        shutil.rmtree(home, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
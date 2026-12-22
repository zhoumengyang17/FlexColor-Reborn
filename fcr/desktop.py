"""跨平台桌面入口：启动内嵌工作台服务，并用 Edge / Chrome / Chromium 应用窗口打开。

Windows（PyInstaller onedir）由 `FlexColorReborn.exe` 调用；macOS 由
`FlexColor Reborn.app/Contents/MacOS/...` 调用：
- 首次运行时把内置示例释放到当前用户的本地数据目录；
- 在 127.0.0.1 的空闲端口上启动 ThreadingHTTPServer；
- 使用独立浏览器配置目录以 `--app=` 应用窗口打开界面（无标签栏 / 地址栏）；
  找不到 Chromium 系浏览器时退回系统默认浏览器；
- 关闭应用窗口后自动停止本地服务。

不修改系统 Python 环境；命令行参数 `--no-browser` 仅供诊断与自动化测试。
"""
from __future__ import annotations

import ctypes
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser
from pathlib import Path

from . import APP_NAME, __version__

MUTEX_NAME = "Local\\FlexColorRebornDesktopApp"
DEFAULT_PORT = 8765
PORT_RANGE = 24


def _is_macos() -> bool:
    return sys.platform == "darwin"


# ---------------------------------------------------------------------------
# 路径与日志
# ---------------------------------------------------------------------------

def _executable_dir() -> Path:
    """返回启动器可执行文件所在目录（源码运行时为项目根目录）。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def _resource_dirs() -> list[Path]:
    """返回可能包含打包资源的目录（兼容 PyInstaller Windows 与 macOS .app 布局）。"""
    if not getattr(sys, "frozen", False):
        return [Path(__file__).resolve().parents[1]]
    out: list[Path] = []
    seen: set[str] = set()

    def add(path: str | Path) -> None:
        try:
            p = Path(path).resolve()
        except OSError:
            return
        key = str(p)
        if key not in seen:
            seen.add(key)
            out.append(p)

    exe_dir = Path(sys.executable).resolve().parent
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        add(meipass)
    add(exe_dir)
    # macOS .app：可执行文件在 Contents/MacOS，资源可能在 Contents/Resources 或 Contents/Frameworks
    add(exe_dir.parent / "Resources")
    add(exe_dir.parent / "Frameworks")
    return out


def _bundle_dir() -> Path:
    """返回随程序打包的资源根（优先 PyInstaller 的 _MEIPASS）。"""
    dirs = _resource_dirs()
    return dirs[0] if dirs else _executable_dir()


def is_portable() -> bool:
    """绿色便携版标记：可执行文件同目录或打包资源内存在 portable.flag。"""
    if (_executable_dir() / "portable.flag").is_file():
        return True
    return any((d / "portable.flag").is_file() for d in _resource_dirs())


def app_home() -> Path:
    """当前用户的 FlexColor Reborn 数据根目录；便携版写入可执行文件旁 Data 目录。"""
    override = os.environ.get("FCR_DESKTOP_HOME")
    if override:
        return Path(override).expanduser().resolve()
    if is_portable():
        return _executable_dir() / "FlexColor_Reborn_Data"
    if _is_macos():
        return Path.home() / "Library" / "Application Support" / APP_NAME
    if sys.platform.startswith("linux"):
        xdg = os.environ.get("XDG_DATA_HOME")
        base_dir = Path(xdg).expanduser() if xdg else Path.home() / ".local" / "share"
        return base_dir / APP_NAME
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        if not base:
            base = str(Path.home() / "AppData" / "Local")
        return Path(base) / APP_NAME
    xdg = os.environ.get("XDG_DATA_HOME")
    base_dir = Path(xdg).expanduser() if xdg else Path.home() / ".local" / "share"
    return base_dir / APP_NAME


def seed_root() -> Path:
    """随程序打包的种子资源目录（示例 3F 与演示照片）。"""
    override = os.environ.get("FCR_DESKTOP_SEED")
    if override:
        return Path(override).expanduser().resolve()
    if getattr(sys, "frozen", False):
        for base in _resource_dirs():
            for cand in (base / "seed", base):
                if (cand / "examples" / "demo_848.fff").is_file() or (cand / "assets" / "demo_scene.jpg").is_file():
                    return cand
    return Path(__file__).resolve().parents[1]


def _log(home: Path, message: str) -> None:
    try:
        home.mkdir(parents=True, exist_ok=True)
        path = home / "app.log"
        if path.exists() and path.stat().st_size > 512 * 1024:
            path.replace(path.with_suffix(".log.1"))
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        with path.open("a", encoding="utf-8") as fh:
            fh.write(f"[{stamp}] {message}\n")
    except OSError:
        pass


def _component_release_rank(tag: object) -> tuple[int, str]:
    m = re.match(r"^pureneg-([0-9a-fA-F]{7,40})-v(\d+)$", str(tag or "").strip())
    if m:
        return (int(m.group(2)), m.group(1).lower())
    return (0, str(tag or ""))


def _seed_bundled_components(seed: Path, data: Path) -> None:
    """把安装包内置的 AI 除尘组件释放到可写数据目录；不覆盖用户已更新的版本。"""
    src = seed / "components"
    if not src.is_dir():
        return
    dst = data / "components"
    dst.mkdir(parents=True, exist_ok=True)
    for ptr in sorted(src.glob("pureneg-active-*.json")):
        try:
            meta = json.loads(ptr.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        if not isinstance(meta, dict):
            continue
        name = str(meta.get("dir") or "")
        if not name or name in (".", "..") or Path(name).name != name:
            continue
        comp_src = src / name
        if not comp_src.is_dir():
            continue
        comp_dst = dst / name
        if not comp_dst.exists():
            tmp = dst / f".seed-{name}-{os.getpid()}"
            if tmp.exists():
                shutil.rmtree(tmp, ignore_errors=True)
            try:
                shutil.copytree(comp_src, tmp)
                os.replace(tmp, comp_dst)
            finally:
                if tmp.exists():
                    shutil.rmtree(tmp, ignore_errors=True)
        cur_ptr = dst / ptr.name
        activate = not cur_ptr.is_file()
        cur_meta: dict[str, object] = {}
        if cur_ptr.is_file():
            try:
                loaded = json.loads(cur_ptr.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    cur_meta = loaded
            except Exception:  # noqa: BLE001
                cur_meta = {}
            cur_dir = str(cur_meta.get("dir") or "")
            if not cur_dir or not (dst / cur_dir).is_dir():
                activate = True
            elif _component_release_rank(meta.get("release")) > _component_release_rank(cur_meta.get("release")):
                activate = True
        if activate:
            tmp_ptr = dst / f".{ptr.name}.{os.getpid()}.tmp"
            shutil.copy2(ptr, tmp_ptr)
            os.replace(tmp_ptr, cur_ptr)


def prepare_data_root(seed: Path, home: Path) -> Path:
    """准备可写的用户数据目录，并在首次运行时释放内置示例与 AI 组件。"""
    data = home / "data"
    for sub in ("assets", "examples", "out"):
        (data / sub).mkdir(parents=True, exist_ok=True)
    copies = (
        (seed / "assets" / "demo_scene.jpg", data / "assets" / "demo_scene.jpg"),
        (seed / "examples" / "demo_848.fff", data / "examples" / "demo_848.fff"),
        (seed / "examples" / "demo_848.scan.json", data / "examples" / "demo_848.scan.json"),
    )
    for src, dst in copies:
        if src.is_file() and not dst.exists():
            shutil.copy2(src, dst)
    _seed_bundled_components(seed, data)
    return data


# ---------------------------------------------------------------------------
# 单实例 / 端口
# ---------------------------------------------------------------------------

def _mutex_suffix() -> str:
    # 可选命名空间（自动化测试并行启动便携版 / 安装版时避免与用户正在运行的实例互斥）
    return "".join(ch for ch in os.environ.get("FCR_MUTEX_SUFFIX", "") if ch.isalnum() or ch in "-_")


def _instance_lock_path(home: Path) -> Path:
    extra = _mutex_suffix()
    return home / ("instance" + (f"-{extra}" if extra else "") + ".lock")


def _acquire_single_instance(home: Path | None = None) -> tuple[object | None, bool]:
    """返回 (锁/互斥量句柄, 是否已有实例在运行)。"""
    if os.name == "nt":
        extra = _mutex_suffix()
        mutex_name = MUTEX_NAME + ("-Portable" if is_portable() else "") + (f"-{extra}" if extra else "")
        try:
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.CreateMutexW.restype = ctypes.c_void_p
            k32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
            handle = k32.CreateMutexW(None, False, mutex_name)
            err = ctypes.get_last_error()
            if handle and err == 183:  # ERROR_ALREADY_EXISTS
                k32.CloseHandle(ctypes.c_void_p(handle))
                return None, True
            return handle, False
        except Exception:  # noqa: BLE001
            return None, False
    if os.name == "posix":
        try:
            import fcntl

            base = home if home is not None else app_home()
            base.mkdir(parents=True, exist_ok=True)
            lock_path = _instance_lock_path(base)
            fh = lock_path.open("a+", encoding="ascii")
            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                fh.close()
                return None, True
            fh.seek(0)
            fh.truncate()
            fh.write(str(os.getpid()))
            fh.flush()
            return fh, False
        except Exception:  # noqa: BLE001
            return None, False
    return None, False


def _release_mutex(handle: object | None) -> None:
    if not handle:
        return
    if os.name == "nt":
        try:
            ctypes.WinDLL("kernel32", use_last_error=True).CloseHandle(ctypes.c_void_p(handle))
        except Exception:  # noqa: BLE001
            pass
    elif hasattr(handle, "close"):
        try:
            handle.close()  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            pass


def _port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def pick_port(start: int = DEFAULT_PORT) -> int:
    for port in range(start, start + PORT_RANGE):
        if _port_free(port):
            return port
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _write_port(home: Path, port: int) -> None:
    try:
        (home / "server.port").write_text(str(port), encoding="ascii")
    except OSError:
        pass


def _read_port(home: Path) -> int | None:
    try:
        raw = (home / "server.port").read_text(encoding="ascii").strip()
        port = int(raw)
        return port if 1 <= port <= 65535 else None
    except (OSError, ValueError):
        return None


def _clear_port(home: Path) -> None:
    try:
        (home / "server.port").unlink(missing_ok=True)
    except OSError:
        pass


def _app_url(port: int) -> str:
    return f"http://127.0.0.1:{port}/?desktop=1"


# ---------------------------------------------------------------------------
# 浏览器应用窗口
# ---------------------------------------------------------------------------

def _mac_browser_candidates() -> list[Path]:
    """macOS 上常见的 Chromium 内核浏览器可执行文件（按优先级）。"""
    apps = (
        ("Google Chrome.app", "Google Chrome"),
        ("Microsoft Edge.app", "Microsoft Edge"),
        ("Brave Browser.app", "Brave Browser"),
        ("Chromium.app", "Chromium"),
        ("Vivaldi.app", "Vivaldi"),
    )
    out: list[Path] = []
    for root in (Path("/Applications"), Path.home() / "Applications"):
        for app, binary in apps:
            out.append(root / app / "Contents" / "MacOS" / binary)
    return out


def _resolve_browser_override(raw: str) -> Path:
    p = Path(raw).expanduser()
    if p.is_dir() and p.suffix.lower() == ".app":
        try:
            import plistlib

            info = plistlib.loads((p / "Contents" / "Info.plist").read_bytes())
            name = str(info.get("CFBundleExecutable") or p.stem)
            p = p / "Contents" / "MacOS" / name
        except Exception:  # noqa: BLE001
            pass
    return p


def find_app_browser() -> Path | None:
    explicit = os.environ.get("FCR_BROWSER_EXE")
    candidates: list[Path] = []
    if explicit:
        candidates.append(_resolve_browser_override(explicit))
    if _is_macos():
        candidates.extend(_mac_browser_candidates())
    elif os.name == "nt":
        local = os.environ.get("LOCALAPPDATA")
        pf = os.environ.get("ProgramFiles", r"C:\Program Files")
        pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
        if local:
            candidates += [
                Path(local) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
                Path(local) / "Google" / "Chrome" / "Application" / "chrome.exe",
            ]
        candidates += [
            Path(pf86) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
            Path(pf) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
            Path(pf86) / "Google" / "Chrome" / "Application" / "chrome.exe",
            Path(pf) / "Google" / "Chrome" / "Application" / "chrome.exe",
        ]
    else:
        for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser",
                     "microsoft-edge", "brave-browser"):
            found = shutil.which(name)
            if found:
                candidates.append(Path(found))
    for cand in candidates:
        try:
            if cand.is_file():
                return cand
        except OSError:
            continue
    return None


def open_app_window(url: str, home: Path, *, wait: bool) -> bool:
    """以独立配置目录的应用窗口打开界面；无 Chromium 系浏览器时退回默认浏览器。"""
    exe = find_app_browser()
    if exe:
        profile = home / "browser-profile"
        profile.mkdir(parents=True, exist_ok=True)
        args = [
            str(exe),
            f"--app={url}",
            f"--user-data-dir={profile}",
            "--window-size=1600,1000",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-background-mode",
            "--disable-extensions",
            "--disable-sync",
            "--disable-background-networking",
            "--disable-component-update",
            "--disable-features=Translate,msEdgeTranslate",
        ]
        if _is_macos():
            # 独立配置目录在 macOS 上避免弹钥匙串授权框
            args += ["--use-mock-keychain", "--password-store=basic"]
        _log(home, f"launch app window: {exe} --app={url}")
        proc = subprocess.Popen(args, stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if wait:
            proc.wait()
        return True
    _log(home, "no Chromium browser found, fallback to default browser")
    if _is_macos():
        try:
            subprocess.run(["open", url], check=False)
        except Exception:  # noqa: BLE001
            webbrowser.open(url)
    else:
        webbrowser.open(url)
    if wait:
        _message_box(APP_NAME, "FlexColor Reborn 已在默认浏览器中打开。\n\n"
                               "使用完毕后点击「好」即可退出本地服务。", error=False)
    return False


def _message_box(title: str, text: str, *, error: bool) -> None:
    if os.name == "nt":
        try:
            flags = 0x10 if error else 0x40
            ctypes.windll.user32.MessageBoxW(0, text, title, flags)
            return
        except Exception:  # noqa: BLE001
            pass
    elif _is_macos():
        try:
            icon = "stop" if error else "note"
            script = (
                "on run argv\n"
                "  display dialog (item 2 of argv) with title (item 1 of argv) "
                f'buttons {{"好"}} default button 1 with icon {icon}\n'
                "end run"
            )
            proc = subprocess.run(["osascript", "-", title, text], input=script,
                                  text=True, capture_output=True, timeout=3600)
            if proc.returncode == 0:
                return
        except Exception:  # noqa: BLE001
            pass
    stream = sys.stderr or sys.stdout
    if stream is not None:
        print(f"{title}: {text}", file=stream)


# ---------------------------------------------------------------------------
# 服务与主流程
# ---------------------------------------------------------------------------

def _wait_ready(port: int, timeout: float = 30.0) -> bool:
    deadline = time.time() + timeout
    url = f"http://127.0.0.1:{port}/api/state"
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1.5) as resp:
                if resp.status == 200:
                    return True
        except Exception:  # noqa: BLE001
            time.sleep(0.15)
    return False


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    no_browser = "--no-browser" in argv
    home = app_home()
    home.mkdir(parents=True, exist_ok=True)
    _log(home, f"start {APP_NAME} {__version__} argv={argv}")

    mutex_handle, already_running = _acquire_single_instance(home)
    if already_running:
        port = None
        for _ in range(50):
            port = _read_port(home)
            if port:
                break
            time.sleep(0.1)
        if port:
            _log(home, f"already running on port {port}, open another window")
            open_app_window(_app_url(port), home, wait=False)
            return 0
        hint = ("请在任务管理器中结束 FlexColorReborn.exe 后重试。" if os.name == "nt"
                else "请退出已运行的 FlexColor Reborn 窗口后重试。")
        _message_box(APP_NAME, f"FlexColor Reborn 已在运行，但未找到本地服务端口。\n{hint}", error=True)
        return 1

    httpd = None
    try:
        seed = seed_root()
        data_root = prepare_data_root(seed, home)
        port = pick_port()
        from .server import create_server  # 延迟导入，缩短错误提示路径

        httpd = create_server("127.0.0.1", port, project_root=data_root,
                              open_demo=True, verbose=False)
        thread = threading.Thread(target=httpd.serve_forever,
                                  kwargs={"poll_interval": 0.1}, daemon=True)
        thread.start()
        if not _wait_ready(port):
            raise RuntimeError(f"本地工作台在端口 {port} 上启动超时")
        _write_port(home, port)
        _log(home, f"server ready: {_app_url(port)} data={data_root}")
        if no_browser:
            while True:
                time.sleep(0.5)
        open_app_window(_app_url(port), home, wait=True)
        _log(home, "app window closed, shutting down")
        return 0
    except KeyboardInterrupt:
        return 0
    except Exception as exc:  # noqa: BLE001
        _log(home, "ERROR " + traceback.format_exc())
        _message_box(APP_NAME, f"FlexColor Reborn 启动失败：\n\n{exc}\n\n"
                               f"日志：{home / 'app.log'}", error=True)
        return 1
    finally:
        if httpd is not None:
            try:
                st = getattr(httpd, "state", None)
                if st is not None and getattr(st, "doc", None) is not None:
                    st.doc.close()
            except Exception:  # noqa: BLE001
                pass
            try:
                httpd.shutdown()
                httpd.server_close()
            except Exception:  # noqa: BLE001
                pass
        _clear_port(home)
        _release_mutex(mutex_handle)


if __name__ == "__main__":
    raise SystemExit(main())
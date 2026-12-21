"""本机原生文件对话框（Windows 系统 API；其他平台退回 tkinter）。

提供三类现代导入/导出所需的入口：
- pick_open_file / pick_open_files：打开 3F / 16-bit TIFF（支持多选）
- pick_directory：选择输出目录或整卷文件夹
"""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path

FILE_FILTER = (
    "照片与扫描文件 (*.fff;*.3f;*.tif;*.tiff)\0*.fff;*.3f;*.FFF;*.3F;*.tif;*.tiff;*.TIF;*.TIFF\0"
    "3F / 扫描文件 (*.fff;*.3f)\0*.fff;*.3f;*.FFF;*.3F\0"
    "16-bit TIFF (*.tif;*.tiff)\0*.tif;*.tiff;*.TIF;*.TIFF\0"
    "所有文件 (*.*)\0*.*\0\0"
)


def pick_open_files(title: str = "导入照片（可多选）",
                    initial_dir: str | Path | None = None,
                    multiple: bool = True) -> list[str]:
    """弹出系统打开文件对话框，返回所选路径列表；取消返回空列表。"""
    if os.name == "nt":
        return _pick_win32(title, initial_dir, multiple)
    return _pick_tk(title, initial_dir, multiple)


def pick_open_file(title: str = "导入照片",
                   initial_dir: str | Path | None = None) -> str | None:
    """兼容旧接口：返回第一个所选路径；取消返回 None。"""
    paths = pick_open_files(title=title, initial_dir=initial_dir, multiple=False)
    return paths[0] if paths else None


def pick_directory(title: str = "选择文件夹",
                   initial_dir: str | Path | None = None) -> str | None:
    """弹出系统文件夹选择框并返回目录路径；取消返回 None。"""
    if os.name == "nt":
        return _pick_dir_win32(title, initial_dir)
    return _pick_dir_tk(title, initial_dir)


# ---------------------------------------------------------------------------
# Windows 原生实现
# ---------------------------------------------------------------------------

def _initial_dir_text(initial_dir: str | Path | None) -> str | None:
    if not initial_dir:
        return None
    d = Path(str(initial_dir))
    if d.is_file():
        d = d.parent
    return str(d) if d.is_dir() else None


# ---------------------------------------------------------------------------
# Win32 窗口归属 / 置前（解决原生对话框落到主窗口后面、任务栏重复图标）
# ---------------------------------------------------------------------------

def _find_owner_window() -> int | None:
    """查找桌面主窗口（Edge/Chrome 应用窗口，标题含 FlexColor Reborn）作为 owner。

    未找到时退回当前前台窗口；都没有则返回 None（对话框仍可正常弹出）。
    """
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, ctypes.c_ssize_t)
        user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user32.GetWindowTextW.restype = ctypes.c_int
        user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user32.GetClassNameW.restype = ctypes.c_int
        user32.IsWindowVisible.argtypes = [wintypes.HWND]
        user32.IsWindowVisible.restype = wintypes.BOOL
        user32.EnumWindows.argtypes = [WNDENUMPROC, ctypes.c_ssize_t]
        user32.EnumWindows.restype = wintypes.BOOL
        user32.GetForegroundWindow.restype = wintypes.HWND

        matches: list[int] = []

        def _cb(hwnd, _lparam):
            try:
                if not user32.IsWindowVisible(hwnd):
                    return True
                cls = ctypes.create_unicode_buffer(256)
                if not user32.GetClassNameW(hwnd, cls, 256):
                    return True
                # Edge / Chrome 的 --app 独立窗口类名均为 Chrome_WidgetWin_1
                if cls.value != "Chrome_WidgetWin_1":
                    return True
                title = ctypes.create_unicode_buffer(512)
                user32.GetWindowTextW(hwnd, title, 512)
                if "FlexColor Reborn" in title.value:
                    matches.append(int(hwnd))
                    return False
            except Exception:
                pass
            return True

        proc = WNDENUMPROC(_cb)
        user32.EnumWindows(proc, 0)
        if matches:
            try:
                fg = int(user32.GetForegroundWindow() or 0)
            except Exception:
                fg = 0
            return fg if fg in matches else matches[0]
        fg = int(user32.GetForegroundWindow() or 0)
        return fg or None
    except Exception:
        return None


def _watch_and_raise_dialog(thread_id: int, owner: int | None, stop: threading.Event) -> None:
    """后台看门线程：等待调用线程创建原生对话框后置前并去掉独立任务栏按钮。"""
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, ctypes.c_ssize_t)
        user32.IsWindowVisible.argtypes = [wintypes.HWND]
        user32.IsWindowVisible.restype = wintypes.BOOL
        user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        user32.GetWindowRect.restype = wintypes.BOOL
        user32.EnumThreadWindows.argtypes = [wintypes.DWORD, WNDENUMPROC, ctypes.c_ssize_t]
        user32.EnumThreadWindows.restype = wintypes.BOOL
        user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.GetWindowLongW.restype = ctypes.c_long
        user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
        user32.SetWindowLongW.restype = ctypes.c_long
        user32.SetWindowPos.argtypes = [
            wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
            ctypes.c_int, ctypes.c_int, wintypes.UINT,
        ]
        user32.SetWindowPos.restype = wintypes.BOOL
        user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.BringWindowToTop.argtypes = [wintypes.HWND]
        user32.SetForegroundWindow.argtypes = [wintypes.HWND]
        user32.SetForegroundWindow.restype = wintypes.BOOL
        user32.SetActiveWindow.argtypes = [wintypes.HWND]
        user32.SetActiveWindow.restype = wintypes.HWND
        user32.SetFocus.argtypes = [wintypes.HWND]
        user32.SetFocus.restype = wintypes.HWND
        user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.c_void_p]
        user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
        user32.AttachThreadInput.restype = wintypes.BOOL
        kernel32 = ctypes.windll.kernel32
        kernel32.GetCurrentThreadId.restype = wintypes.DWORD
        try:
            user32.SwitchToThisWindow.argtypes = [wintypes.HWND, wintypes.BOOL]
            user32.SwitchToThisWindow.restype = None
        except Exception:
            pass

        GWL_EXSTYLE = -20
        WS_EX_APPWINDOW = 0x00040000
        WS_EX_TOOLWINDOW = 0x00000080
        HWND_TOPMOST = ctypes.c_void_p(-1)
        HWND_NOTOPMOST = ctypes.c_void_p(-2)
        SWP_NOSIZE = 0x0001
        SWP_NOMOVE = 0x0002
        SWP_NOACTIVATE = 0x0010
        SWP_SHOWWINDOW = 0x0040
        SWP_FRAMECHANGED = 0x0020
        SW_SHOW = 5

        deadline = time.monotonic() + 12.0
        activated_at: float | None = None
        while not stop.is_set() and time.monotonic() < deadline:
            found: list[int] = []

            def _cb(hwnd, _lparam):
                try:
                    if user32.IsWindowVisible(hwnd):
                        rect = wintypes.RECT()
                        if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                            if rect.right - rect.left >= 120 and rect.bottom - rect.top >= 80:
                                found.append(int(hwnd))
                except Exception:
                    pass
                return True

            proc = WNDENUMPROC(_cb)
            try:
                user32.EnumThreadWindows(thread_id, proc, 0)
            except Exception:
                pass

            for hwnd in found:
                try:
                    # 去掉 WS_EX_APPWINDOW、加上 WS_EX_TOOLWINDOW：不生成独立任务栏按钮
                    ex = int(user32.GetWindowLongW(hwnd, GWL_EXSTYLE))
                    new_ex = (ex & ~WS_EX_APPWINDOW) | WS_EX_TOOLWINDOW
                    if new_ex != ex:
                        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, new_ex)
                        user32.SetWindowPos(
                            hwnd, ctypes.c_void_p(0), 0, 0, 0, 0,
                            SWP_NOMOVE | SWP_NOSIZE | SWP_FRAMECHANGED | SWP_SHOWWINDOW,
                        )
                    if activated_at is None:
                        # 临时置顶并激活（挂接前台线程输入队列，跨进程也能立刻显示在主窗口上方）
                        user32.ShowWindow(hwnd, SW_SHOW)
                        user32.SetWindowPos(
                            hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                            SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW,
                        )
                        attached: list[int] = []
                        try:
                            fg = int(user32.GetForegroundWindow() or 0)
                            cur_tid = int(kernel32.GetCurrentThreadId())
                            tids = set()
                            if fg:
                                tids.add(int(user32.GetWindowThreadProcessId(fg, None)))
                            tids.add(int(user32.GetWindowThreadProcessId(hwnd, None)))
                            for tid in tids:
                                if tid and tid != cur_tid and user32.AttachThreadInput(cur_tid, tid, True):
                                    attached.append(tid)
                            user32.BringWindowToTop(hwnd)
                            user32.SetForegroundWindow(hwnd)
                            user32.SetActiveWindow(hwnd)
                            user32.SetFocus(hwnd)
                        except Exception:
                            pass
                        try:
                            user32.SwitchToThisWindow(hwnd, True)
                        except Exception:
                            pass
                        for tid in attached:
                            try:
                                user32.AttachThreadInput(cur_tid, tid, False)
                            except Exception:
                                pass
                        activated_at = time.monotonic()
                    elif time.monotonic() - activated_at >= 0.45:
                        # 已激活后恢复普通层：有 owner 的对话框仍保持在主窗口之上
                        user32.SetWindowPos(
                            hwnd, HWND_NOTOPMOST, 0, 0, 0, 0,
                            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW,
                        )
                        return
                except Exception:
                    pass
            time.sleep(0.05)
    except Exception:
        return


class _DialogActivation:
    """上下文管理器：为随后的系统对话框准备 owner、置前与任务栏去重。"""

    def __init__(self) -> None:
        self.owner: int | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._com_ready = False

    def __enter__(self) -> "_DialogActivation":
        if os.name == "nt":
            try:
                self.owner = _find_owner_window()
            except Exception:
                self.owner = None
            try:
                # 文件夹选择框依赖 COM；HTTP 处理线程默认未初始化
                import ctypes
                ole32 = ctypes.windll.ole32
                ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
                ole32.CoInitializeEx.restype = ctypes.c_long
                hr = ole32.CoInitializeEx(None, 0x2)  # COINIT_APARTMENTTHREADED
                self._com_ready = hr in (0, 1)  # S_OK / S_FALSE
            except Exception:
                self._com_ready = False
            try:
                import ctypes
                tid = int(ctypes.windll.kernel32.GetCurrentThreadId())
                self._thread = threading.Thread(
                    target=_watch_and_raise_dialog,
                    args=(tid, self.owner, self._stop),
                    name="fcr-dialog-activation",
                    daemon=True,
                )
                self._thread.start()
            except Exception:
                self._thread = None
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self._stop.set()
        if self._com_ready:
            try:
                import ctypes
                ctypes.windll.ole32.CoUninitialize()
            except Exception:
                pass


def _pick_win32(title: str, initial_dir: str | Path | None,
                multiple: bool) -> list[str]:
    import ctypes
    from ctypes import wintypes

    class OPENFILENAMEW(ctypes.Structure):
        _fields_ = [
            ("lStructSize", wintypes.DWORD),
            ("hwndOwner", wintypes.HWND),
            ("hInstance", wintypes.HINSTANCE),
            ("lpstrFilter", wintypes.LPCWSTR),
            ("lpstrCustomFilter", wintypes.LPWSTR),
            ("nMaxCustFilter", wintypes.DWORD),
            ("nFilterIndex", wintypes.DWORD),
            ("lpstrFile", wintypes.LPWSTR),
            ("nMaxFile", wintypes.DWORD),
            ("lpstrFileTitle", wintypes.LPWSTR),
            ("nMaxFileTitle", wintypes.DWORD),
            ("lpstrInitialDir", wintypes.LPCWSTR),
            ("lpstrTitle", wintypes.LPCWSTR),
            ("Flags", wintypes.DWORD),
            ("nFileOffset", wintypes.WORD),
            ("nFileExtension", wintypes.WORD),
            ("lpstrDefExt", wintypes.LPCWSTR),
            ("lCustData", ctypes.c_ssize_t),
            ("lpfnHook", ctypes.c_void_p),
            ("lpTemplateName", wintypes.LPCWSTR),
            ("pvReserved", ctypes.c_void_p),
            ("dwReserved", wintypes.DWORD),
            ("FlagsEx", wintypes.DWORD),
        ]

    buf = ctypes.create_unicode_buffer(65536)
    with _DialogActivation() as act:
        ofn = OPENFILENAMEW()
        ofn.lStructSize = ctypes.sizeof(OPENFILENAMEW)
        # 归属主窗口：保证对话框显示在主窗口上方，且不会生成第二个任务栏按钮
        ofn.hwndOwner = act.owner
        ofn.lpstrFilter = FILE_FILTER
        ofn.nFilterIndex = 1
        ofn.lpstrFile = ctypes.cast(buf, wintypes.LPWSTR)
        ofn.nMaxFile = len(buf)
        d = _initial_dir_text(initial_dir)
        if d:
            ofn.lpstrInitialDir = d
        ofn.lpstrTitle = title
        # OFN_FILEMUSTEXIST(0x1000) | OFN_PATHMUSTEXIST(0x800) | OFN_EXPLORER(0x80000)
        # | OFN_NOCHANGEDIR(0x8) | OFN_HIDEREADONLY(0x4)
        flags = 0x00001000 | 0x00000800 | 0x00080000 | 0x00000008 | 0x00000004
        if multiple:
            flags |= 0x00000200  # OFN_ALLOWMULTISELECT
        ofn.Flags = flags
        ofn.lpstrDefExt = "fff"
        try:
            comdlg32 = ctypes.windll.comdlg32
            comdlg32.GetOpenFileNameW.argtypes = [ctypes.POINTER(OPENFILENAMEW)]
            comdlg32.GetOpenFileNameW.restype = wintypes.BOOL
            ok = comdlg32.GetOpenFileNameW(ctypes.byref(ofn))
        except Exception:
            return _pick_tk(title, initial_dir, multiple)
    if not ok:
        return []
    raw = ctypes.wstring_at(buf, len(buf))
    parts = raw.split("\0")
    first = parts[0].strip()
    rest = [p for p in parts[1:] if p.strip()]
    if rest:
        # 多选时首段是目录，后续每段是一个文件名（相对于首段目录）
        base = Path(first)
        if base.is_dir():
            return [str(base / name) for name in rest]
        return [first] + rest
    return [first] if first else []


def _pick_dir_win32(title: str, initial_dir: str | Path | None) -> str | None:
    import ctypes
    from ctypes import wintypes

    class BROWSEINFOW(ctypes.Structure):
        _fields_ = [
            ("hwndOwner", wintypes.HWND),
            ("pidlRoot", ctypes.c_void_p),
            ("pszDisplayName", wintypes.LPWSTR),
            ("lpszTitle", wintypes.LPCWSTR),
            ("ulFlags", wintypes.UINT),
            ("lpfn", ctypes.c_void_p),
            ("lParam", ctypes.c_ssize_t),
            ("iImage", ctypes.c_int),
        ]

    class SHITEMID(ctypes.Structure):
        _fields_ = [("cb", wintypes.USHORT), ("abID", ctypes.c_ubyte * 1)]

    try:
        shell32 = ctypes.windll.shell32
        ole32 = ctypes.windll.ole32
        display = ctypes.create_unicode_buffer(260)
        with _DialogActivation() as act:
            bi = BROWSEINFOW()
            bi.hwndOwner = act.owner
            bi.pidlRoot = None
            bi.pszDisplayName = ctypes.cast(display, wintypes.LPWSTR)
            bi.lpszTitle = title
            # BIF_RETURNONLYFSDIRS | BIF_NEWDIALOGSTYLE | BIF_EDITBOX
            bi.ulFlags = 0x0001 | 0x0040 | 0x0010
            bi.lpfn = None
            bi.lParam = 0
            bi.iImage = 0
            shell32.SHBrowseForFolderW.argtypes = [ctypes.POINTER(BROWSEINFOW)]
            shell32.SHBrowseForFolderW.restype = ctypes.c_void_p
            pidl = shell32.SHBrowseForFolderW(ctypes.byref(bi))
        if not pidl:
            return None
        try:
            path_buf = ctypes.create_unicode_buffer(32768)
            shell32.SHGetPathFromIDListW.argtypes = [ctypes.c_void_p, wintypes.LPWSTR]
            shell32.SHGetPathFromIDListW.restype = wintypes.BOOL
            if shell32.SHGetPathFromIDListW(pidl, path_buf):
                value = path_buf.value.strip()
                return value or None
            return None
        finally:
            ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
            ole32.CoTaskMemFree(pidl)
    except Exception:
        return _pick_dir_tk(title, initial_dir)


# ---------------------------------------------------------------------------
# tkinter 兜底（非 Windows 或系统 API 异常）
# ---------------------------------------------------------------------------

def _pick_tk(title: str, initial_dir: str | Path | None, multiple: bool) -> list[str]:
    try:
        import tkinter as tk
        from tkinter import filedialog
    except Exception:
        return []
    root = tk.Tk()
    root.withdraw()
    try:
        root.attributes("-topmost", True)
    except Exception:
        pass
    types = [("照片与扫描文件", "*.fff *.3f *.FFF *.3F *.tif *.tiff *.TIF *.TIFF"),
             ("3F / 扫描文件", "*.fff *.3f *.FFF *.3F"),
             ("16-bit TIFF", "*.tif *.tiff *.TIF *.TIFF"),
             ("所有文件", "*.*")]
    try:
        d = _initial_dir_text(initial_dir)
        if multiple:
            result = filedialog.askopenfilenames(title=title, initialdir=d, filetypes=types)
        else:
            one = filedialog.askopenfilename(title=title, initialdir=d, filetypes=types)
            result = (one,) if one else ()
    finally:
        root.destroy()
    return [str(p) for p in result if p]


def _pick_dir_tk(title: str, initial_dir: str | Path | None) -> str | None:
    try:
        import tkinter as tk
        from tkinter import filedialog
    except Exception:
        return None
    root = tk.Tk()
    root.withdraw()
    try:
        root.attributes("-topmost", True)
    except Exception:
        pass
    try:
        d = _initial_dir_text(initial_dir)
        p = filedialog.askdirectory(title=title, initialdir=d, mustexist=True)
    finally:
        root.destroy()
    return str(p) if p else None
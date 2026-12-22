"""本地 Web 工作台后端：stdlib ThreadingHTTPServer + JSON API。

界面完全离线（无 CDN / 无外部字体）；预览与导出共用同一条 14-bit 显影管线。
"""

from __future__ import annotations

import copy
import hashlib
import io
import json
import math
import mimetypes
import os
import platform
import re
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse
import webbrowser
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import numpy as np

from . import __version__, APP_NAME, APP_TITLE
from . import ai_dust
from . import demo as DEMO
from . import density
from . import dialogs
from . import edits
from . import effects
from . import firmware as FW
from . import geometry
from . import holders as H
from . import pipeline
from . import pngio
from . import protocol as P
from . import retouch
from . import rolls as rollmods
from . import scanner as SC
from . import settings as S
from . import tiffio
from . import win_scsi as WS
from .demo import ensure_demo
from .errors import FcrError
from .threef import ScanFile, write_3f
from .tiffsource import TiffDocument

PROJECT_ROOT = Path(__file__).resolve().parents[1]
WEB_DIR = Path(__file__).resolve().parent / "web"
PREVIEW_MAX_SIDE = 1400
SOFTWARE = f"FlexColor Reborn {__version__}"
MAX_BODY = 16 * 1024 * 1024

_SRGB_ICC: bytes | None = None


def srgb_icc() -> bytes:
    global _SRGB_ICC
    if _SRGB_ICC is None:
        try:
            from PIL import ImageCms
            _SRGB_ICC = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
        except Exception:
            _SRGB_ICC = b""
    return _SRGB_ICC


class ApiError(Exception):
    def __init__(self, message: str, status: int = 400, detail: Any = None):
        super().__init__(message)
        self.message = message
        self.status = int(status)
        self.detail = detail


def _arg_float(value: Any, name: str, default: float) -> float:
    """把 JSON 请求中的数值参数转换为有限 float，非法输入返回 400 而不是 500。"""
    if value is None or value == "":
        return float(default)
    try:
        out = float(value)
    except (TypeError, ValueError):
        raise ApiError(f"参数 {name} 必须是数字", 400)
    if not math.isfinite(out):
        raise ApiError(f"参数 {name} 必须是有限数字", 400)
    return out


def _arg_int(value: Any, name: str, default: int) -> int:
    """把 JSON 请求中的整数参数转换，非法输入返回 400 而不是 500。"""
    if value is None or value == "":
        return int(default)
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ApiError(f"参数 {name} 必须是整数", 400)


def _json_default(obj: Any) -> Any:
    if isinstance(obj, Path):
        return str(obj)
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating,)):
        return float(obj)
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    if isinstance(obj, bytes):
        return obj.hex(" ")
    return str(obj)


def encode_jpeg(arr8: np.ndarray, quality: int = 90) -> bytes:
    from PIL import Image

    if arr8.ndim == 2:
        im = Image.fromarray(np.clip(arr8, 0, 255).astype(np.uint8), "L")
    else:
        im = Image.fromarray(np.clip(arr8, 0, 255).astype(np.uint8), "RGB")
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=int(quality), optimize=True, subsampling=1)
    return buf.getvalue()


def _raw_display_rgb(raw_preview: np.ndarray, raw_max: int = 16383,
                     gamma_encoded: bool = False) -> np.ndarray:
    """未校正原片的显示编码。

    3F/Flexdrum 工作域本身已是 gamma-2 采样（直接按比例显示）；16-bit 线性 TIFF
    则走 sRGB OETF，避免把线性数据当显示值。
    """
    if gamma_encoded:
        out = np.clip(np.rint(raw_preview.astype(np.float32) * (255.0 / 16383.0)), 0, 255)
        return out.astype(np.uint8)
    x = np.clip(raw_preview.astype(np.float32) / float(raw_max), 0.0, 1.0)
    srgb = SC.linear_to_srgb(x)
    return np.clip(np.rint(srgb * 255.0), 0, 255).astype(np.uint8)


def _hist_from_u8(out8: np.ndarray) -> dict[str, Any]:
    """从 8-bit 输出计算 256 bin 直方图与剪切统计（密度引擎预览用）。"""
    if out8.ndim == 2:
        out8 = np.repeat(out8[..., None], 3, axis=2)
    hists = [np.bincount(out8[..., c].ravel(), minlength=256).astype(np.int64).tolist() for c in range(3)]
    y = np.rint(0.299 * out8[..., 0] + 0.587 * out8[..., 1] + 0.114 * out8[..., 2]).astype(np.uint8)
    hl = np.bincount(y.ravel(), minlength=256).astype(np.int64).tolist()
    total = int(out8.shape[0] * out8.shape[1])
    clipped_lo = float(np.count_nonzero(np.all(out8 <= 1, axis=-1))) / max(total, 1)
    clipped_hi = float(np.count_nonzero(np.any(out8 >= 254, axis=-1))) / max(total, 1)
    return {"bins": 256, "r": hists[0], "g": hists[1], "b": hists[2], "l": hl,
            "clipped_shadow": round(clipped_lo, 5), "clipped_highlight": round(clipped_hi, 5)}


def _stats_from_u8(out8: np.ndarray) -> dict[str, Any]:
    if out8.ndim == 2:
        out8 = np.repeat(out8[..., None], 3, axis=2)
    x = out8.astype(np.float64)
    means = [float(x[..., c].mean()) for c in range(3)]
    return {
        "mean8": [round(m, 2) for m in means],
        "mean14": [round(m / 255.0 * 16383.0, 1) for m in means],
        "max14": int(round(float(out8.max()) / 255.0 * 16383.0)) if out8.size else 0,
        "min14": int(round(float(out8.min()) / 255.0 * 16383.0)) if out8.size else 0,
    }


THEME_MODES = ("light", "dark", "auto")
UI_LANGUAGES = ("zh-CN", "zh-TW", "en", "ja", "ar", "fr", "ru", "es")
LIBRARY_FLAGS = ("", "pick", "reject")
LIBRARY_COLORS = ("", "red", "yellow", "green", "blue", "purple")


def _clamp_rating(value: Any) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        return 0
    return max(0, min(5, n))


def system_prefers_dark() -> bool | None:
    """读取系统应用深浅色偏好（Windows 注册表 / macOS defaults）；失败返回 None。"""
    if sys.platform == "darwin":
        try:
            proc = subprocess.run(
                ["defaults", "read", "-g", "AppleInterfaceStyle"],
                capture_output=True, text=True, timeout=2.0,
            )
            if proc.returncode == 0:
                return proc.stdout.strip().lower() == "dark"
            # macOS 浅色模式下该键不存在（defaults 返回非 0）
            return False
        except Exception:
            return None
    if os.name == "nt":
        try:
            import winreg
            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
            )
            try:
                value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            finally:
                winreg.CloseKey(key)
            return int(value) == 0
        except Exception:
            return None
    return None


class AppState:
    def __init__(self, project_root: str | Path | None = None):
        self.root = Path(project_root).resolve() if project_root else PROJECT_ROOT
        self.out_dir = self.root / "out"
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.examples_dir = self.root / "examples"
        self.assets_dir = self.root / "assets"
        self.lock = threading.RLock()
        self._ai_job_lock = threading.Lock()
        self._ai_job: dict[str, Any] = {
            "kind": "", "running": False, "percent": 0.0, "message": "",
            "stage": "", "error": "",
        }
        self._ai_install_lock = threading.Lock()
        self._ai_auto_stop = threading.Event()
        self._ai_auto_started = False
        self._ai_cache_lock = threading.Lock()
        self._ai_delta_cache: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self.doc: ScanFile | TiffDocument | None = None
        self.path: Path | None = None
        self.raw_full: np.ndarray | None = None
        self.raw_max: int = 16383
        self.file_info: dict[str, Any] | None = None
        self.settings_list: dict[str, Any] | None = None
        self.base_raw_preview: np.ndarray | None = None
        # 灰点拖动时的半分辨率预览缓存：取样仍用全分辨率 base_raw_preview，
        # 仅显影/编码走小图，保证拖动预览足够跟手，松开后再回全分辨率。
        self.live_raw_preview: np.ndarray | None = None
        self.raw_preview_jpeg: bytes = b""
        self.raw_preview_base_u8: np.ndarray | None = None
        self.raw_preview_geom_jpeg: bytes = b""
        self._raw_geom_key: str = ""
        self.preview_jpeg: bytes = b""
        self._analysis_u8: np.ndarray | None = None
        self.preview_rev = 0
        self.preview_size = (0, 0)
        self.last_hist: dict[str, Any] | None = None
        self.last_stats: dict[str, Any] | None = None
        self.last_density: dict[str, Any] | None = None
        self.last_develop_ms = 0.0
        self.recent: list[dict[str, Any]] = []
        self.firmware_report: dict[str, Any] | None = None
        self.scan_log: list[dict[str, Any]] | None = None
        self.last_scan_summary: dict[str, Any] | None = None
        self.last_export: dict[str, Any] | None = None
        self.startup_error: str | None = None
        self.started_at = time.time()
        # ---- 图库（多张照片 / 每张独立设置 / 批量工作流） ----
        self.library: list[dict[str, Any]] = []
        self.active_id: str | None = None
        self.theme_mode: str = "light"
        self.ui_language: str = "zh-CN"
        self._thumbs: dict[str, bytes] = {}
        self.library_dir = self.out_dir / "library"
        self.library_file = self.library_dir / "library.json"
        self.thumbs_dir = self.library_dir / "thumbs"
        self._library_last_save = 0.0
        self._library_save_timer: threading.Timer | None = None
        # 供前端轮询的实时进度（不加锁读取，整体替换引用保证线程安全）
        self.batch_progress: dict[str, Any] | None = None
        self._load_library()
        self._load_firmware(None)
        self._start_ai_auto_update()

    # ------------------------------------------------------------------
    # 启动 / 固件 / 最近文件
    # ------------------------------------------------------------------
    def open_startup(self) -> None:
        # 优先恢复上次会话的图库与当前照片；失败再退回内置示例。
        if self.library:
            target = next((e for e in self.library if e.get("id") == self.active_id), None)
            if target is None:
                target = next((e for e in self.library if Path(e.get("path", "")).is_file()), None)
            if target is not None:
                try:
                    self.open_path(target["path"], settings_override=target.get("settings_list"),
                                   library_id=target["id"])
                    return
                except Exception as exc:  # noqa: BLE001
                    self.startup_error = f"恢复图库失败：{type(exc).__name__}: {exc}"
                    traceback.print_exc()
        try:
            demo = ensure_demo(self.root)
            self.open_path(demo)
        except Exception as exc:  # 不阻塞服务启动
            self.startup_error = f"{type(exc).__name__}: {exc}"
            traceback.print_exc()

    def _load_firmware(self, directory: str | Path | None) -> dict[str, Any]:
        searched: list[str] = []
        if directory:
            d = Path(directory).expanduser()
            if not d.is_absolute():
                d = self.root / d
            searched.append(str(d))
            target = d if d.is_dir() else None
        else:
            target = FW.find_firmware_dir(self.root)
            if target:
                searched.append(str(target))
        if target is None:
            rep = {
                "dir": None, "searched": searched, "found": 0, "expected": len(FW.FIRMWARE_848),
                "ok": False, "roles_ready_848": False,
                "issues": ["未找到已解包的 848 固件目录（可用 FCR_FIRMWARE_DIR 或 POST /api/firmware/scan 指定）"],
                "files": [], "summary": {"os_revision": None, "main_fpga_version": None,
                                         "ccd_fpga_version": None},
            }
        else:
            rep = FW.validate_firmware_dir(target)
            rep["searched"] = searched
        self.firmware_report = rep
        return rep

    def _add_recent(self, path: Path, info: dict[str, Any]) -> None:
        entry = {
            "path": str(path), "name": path.name, "width": info.get("width"),
            "height": info.get("height"), "dpi": info.get("dpi"),
            "size": info.get("file_size"), "time": time.strftime("%H:%M:%S"),
        }
        self.recent = [r for r in self.recent if r["path"] != str(path)]
        self.recent.insert(0, entry)
        self.recent = self.recent[:8]

    def _examples_list(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        if self.examples_dir.is_dir():
            for p in sorted(self.examples_dir.glob("*.fff")):
                out.append({"path": str(p), "name": p.name, "size": p.stat().st_size})
        return out

    # ------------------------------------------------------------------
    # 图库：多张照片 / 独立设置 / 缩略图 / 持久化
    # ------------------------------------------------------------------
    def _path_id(self, path: str | Path) -> str:
        s = os.path.normcase(str(Path(path).resolve()))
        return hashlib.sha1(s.encode("utf-8")).hexdigest()[:12]

    def _find_entry(self, item_id: str | None) -> dict[str, Any] | None:
        if not item_id:
            return None
        return next((e for e in self.library if e.get("id") == item_id), None)

    def _load_library(self) -> None:
        try:
            if not self.library_file.is_file():
                return
            data = json.loads(self.library_file.read_text(encoding="utf-8"))
            items = data.get("items") if isinstance(data, dict) else None
            if not isinstance(items, list):
                return
            for raw in items:
                if not isinstance(raw, dict) or not raw.get("path"):
                    continue
                path = str(raw.get("path"))
                if not Path(path).is_file():
                    continue
                pid = str(raw.get("id") or self._path_id(path))
                entry = {
                    "id": pid, "path": path, "name": str(raw.get("name") or Path(path).name),
                    "width": raw.get("width"), "height": raw.get("height"), "dpi": raw.get("dpi"),
                    "kind": raw.get("kind") or ("tiff" if Path(path).suffix.lower() in (".tif", ".tiff") else "3f"),
                    "file_size": raw.get("file_size"), "added_at": raw.get("added_at"),
                    "thumb_rev": int(raw.get("thumb_rev") or 0),
                    "edited": bool(raw.get("edited")),
                    "exported": bool(raw.get("exported")),
                    "rating": _clamp_rating(raw.get("rating")),
                    "flag": raw.get("flag") if raw.get("flag") in LIBRARY_FLAGS else "",
                    "color_label": raw.get("color_label") if raw.get("color_label") in LIBRARY_COLORS else "",
                    "settings_list": raw.get("settings_list"),
                }
                # 虚拟副本标记与非破坏编辑台账（重启后保持副本关系 / 历史 / 快照）
                if raw.get("virtual_copy") and raw.get("root_id"):
                    try:
                        entry["copy_index"] = max(1, int(raw.get("copy_index") or 1))
                    except (TypeError, ValueError):
                        entry["copy_index"] = 1
                    entry["virtual_copy"] = True
                    entry["root_id"] = str(raw.get("root_id"))
                hist = raw.get("history")
                if isinstance(hist, list):
                    clean_hist = [h for h in hist if isinstance(h, dict) and isinstance(h.get("settings"), dict)][-30:]
                    if clean_hist:
                        entry["history"] = clean_hist
                        try:
                            hi = int(raw.get("history_index", len(clean_hist) - 1))
                        except (TypeError, ValueError):
                            hi = len(clean_hist) - 1
                        entry["history_index"] = max(0, min(hi, len(clean_hist) - 1))
                snaps = raw.get("snapshots")
                if isinstance(snaps, list):
                    entry["snapshots"] = [s for s in snaps if isinstance(s, dict) and s.get("id") and isinstance(s.get("settings"), dict)][:30]
                if any(e["id"] == pid for e in self.library):
                    continue
                self.library.append(entry)
                thumb_file = self.thumbs_dir / f"{pid}.jpg"
                if thumb_file.is_file():
                    try:
                        self._thumbs[pid] = thumb_file.read_bytes()
                    except OSError:
                        pass
            aid = data.get("active_id")
            if any(e["id"] == aid for e in self.library):
                self.active_id = aid
            tm = data.get("theme_mode")
            if tm in THEME_MODES:
                self.theme_mode = tm
            ul = data.get("ui_language")
            if ul in UI_LANGUAGES:
                self.ui_language = ul
            # 最近打开与图库保持同一来源
            for e in reversed(self.library[-8:]):
                self.recent.insert(0, {
                    "path": e["path"], "name": e["name"], "width": e.get("width"),
                    "height": e.get("height"), "dpi": e.get("dpi"),
                    "size": e.get("file_size"), "time": "",
                })
            self.recent = self.recent[:8]
        except Exception:  # noqa: BLE001 — 损坏的图库索引不应阻塞启动
            traceback.print_exc()
            self.library = []
            self._thumbs = {}

    def _schedule_library_save(self, delay: float) -> None:
        """非强制保存被节流时，安排一次空闲尾写，避免最后一次调整在退出前丢失。"""
        if self._library_save_timer is not None:
            return
        timer = threading.Timer(max(0.2, delay), self._deferred_library_save)
        timer.daemon = True
        self._library_save_timer = timer
        timer.start()

    def _deferred_library_save(self) -> None:
        with self.lock:
            self._library_save_timer = None
            if not self.root.exists():
                return
            self._save_library(force=True)

    def _save_library(self, force: bool = True) -> None:
        now = time.time()
        if not force and (now - self._library_last_save) < 1.5:
            self._schedule_library_save(1.65 - (now - self._library_last_save))
            return
        timer, self._library_save_timer = self._library_save_timer, None
        if timer is not None:
            try:
                timer.cancel()
            except Exception:  # noqa: BLE001
                pass
        self._library_last_save = now
        try:
            self.library_dir.mkdir(parents=True, exist_ok=True)
            payload = {"schema": 1, "active_id": self.active_id, "theme_mode": self.theme_mode,
                       "ui_language": self.ui_language,
                       "saved_at": time.strftime("%Y-%m-%d %H:%M:%S"), "items": self.library}
            tmp = self.library_file.with_name(self.library_file.name + ".tmp")
            tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, self.library_file)
        except Exception:  # noqa: BLE001 — 持久化失败不影响本次会话
            traceback.print_exc()

    def set_theme_mode(self, mode: str) -> dict[str, Any]:
        m = str(mode or "").strip().lower()
        if m not in THEME_MODES:
            raise ApiError(f"不支持的外观主题：{mode}", 400)
        with self.lock:
            self.theme_mode = m
            self._save_library(force=True)
        return {"ok": True, "theme_mode": m}

    def set_ui_language(self, language: str) -> dict[str, Any]:
        raw = str(language or "").strip()
        aliases = {
            "zh": "zh-CN", "zh-cn": "zh-CN", "zh-hans": "zh-CN",
            "zh-tw": "zh-TW", "zh-hant": "zh-TW", "zh-hk": "zh-TW",
            "en-us": "en", "en-gb": "en", "ja-jp": "ja", "fr-fr": "fr",
            "ru-ru": "ru", "es-es": "es", "ar-sa": "ar",
        }
        lang = raw if raw in UI_LANGUAGES else aliases.get(raw.lower())
        if lang not in UI_LANGUAGES:
            raise ApiError(f"不支持的界面语言：{language}", 400)
        with self.lock:
            self.ui_language = lang
            self._save_library(force=True)
        return {"ok": True, "ui_language": lang}

    def _thumb_from_preview(self, preview_jpeg: bytes) -> bytes:
        if not preview_jpeg:
            return b""
        try:
            from PIL import Image
            resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS")
            im = Image.open(io.BytesIO(preview_jpeg)).convert("RGB")
            im.thumbnail((320, 320), resample)
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=82, optimize=True)
            return buf.getvalue()
        except Exception:  # noqa: BLE001
            return b""

    def _develop_preview_u8(self, raw_preview: np.ndarray, raw_max: int,
                            settings_list: dict[str, Any]) -> np.ndarray:
        """对任意预览 raw 应用一份设置，返回 8-bit RGB（用于缩略图与批量自动校正预览）。"""
        setting = S.current_setting(copy.deepcopy(settings_list))
        corr = setting["ImageCorrection"]
        desc = setting.get("ImageDescription") or {}
        mirror = bool(desc.get("Mirror", False))
        if density.is_enabled(corr):
            density.recalc_density_from_samples(raw_preview, corr, raw_max)
            out8 = density.pack_density(raw_preview, corr, 8, raw_max)
            if mirror:
                out8 = out8[:, ::-1] if out8.ndim == 2 else out8[:, ::-1, :]
        else:
            legacy = raw_preview if raw_max == 16383 else (raw_preview.astype(np.uint32) >> 2).astype(np.uint16)
            dev = pipeline.develop(legacy, corr, mirror=mirror)
            out8 = pipeline.pack_output(dev, corr, 8)
        out8 = edits.apply_all(out8, settings_list, mask_loader=self._load_ai_delta)
        if out8.ndim == 2:
            out8 = np.repeat(out8[..., None], 3, axis=2)
        return out8

    def _thumb_from_raw_preview(self, raw_preview: np.ndarray, raw_max: int,
                                settings_list: dict[str, Any]) -> bytes:
        try:
            out8 = self._develop_preview_u8(raw_preview, raw_max, settings_list)
            from PIL import Image
            resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS")
            im = Image.fromarray(np.clip(out8, 0, 255).astype(np.uint8), "RGB")
            im.thumbnail((320, 320), resample)
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=82, optimize=True)
            return buf.getvalue()
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            return b""

    def _write_thumb(self, entry: dict[str, Any], data: bytes) -> None:
        if not data:
            return
        pid = entry["id"]
        self._thumbs[pid] = data
        entry["thumb_rev"] = int(entry.get("thumb_rev") or 0) + 1
        try:
            self.thumbs_dir.mkdir(parents=True, exist_ok=True)
            (self.thumbs_dir / f"{pid}.jpg").write_bytes(data)
        except OSError:
            pass

    def _compute_edited(self) -> bool:
        if self.doc is None or self.settings_list is None:
            return False
        try:
            a = json.dumps(self.settings_list, sort_keys=True, ensure_ascii=False)
            b = json.dumps(self.doc.settings_list, sort_keys=True, ensure_ascii=False)
            return a != b
        except Exception:  # noqa: BLE001
            return False

    def _sync_active_entry(self, save: bool = False) -> None:
        entry = self._find_entry(self.active_id)
        if entry is not None and self.settings_list is not None:
            entry["settings_list"] = copy.deepcopy(self.settings_list)
            entry["edited"] = self._compute_edited()
        if save:
            self._save_library(force=True)

    def _upsert_entry(self, p: Path, info: dict[str, Any], settings_list: dict[str, Any] | None,
                      select: bool = True, entry_id: str | None = None) -> dict[str, Any]:
        pid = entry_id or self._path_id(p)
        entry = self._find_entry(pid)
        if entry is None:
            entry = {"id": pid, "path": str(p), "added_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                     "thumb_rev": 0, "settings_list": None, "edited": False,
                     "exported": False, "rating": 0, "flag": "", "color_label": ""}
            if entry_id and "~vc" in entry_id:
                root_id = entry_id.split("~vc", 1)[0]
                entry.update({"virtual_copy": True, "root_id": root_id,
                              "copy_index": self._next_copy_index(root_id)})
            self.library.append(entry)
        entry.update({
            "name": p.name, "path": str(p), "width": info.get("width"), "height": info.get("height"),
            "dpi": info.get("dpi"), "kind": info.get("kind") or ("tiff" if p.suffix.lower() in (".tif", ".tiff") else "3f"),
            "file_size": info.get("file_size"), "missing": False,
        })
        if settings_list is not None:
            entry["settings_list"] = copy.deepcopy(settings_list)
        if select:
            self.active_id = pid
        return entry

    def _next_copy_index(self, root_id: str) -> int:
        used: set[int] = set()
        for e in self.library:
            if e.get("virtual_copy") and str(e.get("root_id")) == root_id:
                try:
                    used.add(int(e.get("copy_index") or 0))
                except (TypeError, ValueError):
                    pass
        n = 1
        while n in used:
            n += 1
        return n

    def _ensure_entry_history(self, entry: dict[str, Any]) -> tuple[list[dict[str, Any]], int]:
        hist = entry.get("history")
        if not isinstance(hist, list) or not hist:
            sl = entry.get("settings_list") if isinstance(entry.get("settings_list"), dict) else self.settings_list
            hist = [{"label": "打开照片", "time": time.strftime("%H:%M:%S"),
                     "ts": time.time(), "settings": copy.deepcopy(sl)}]
            entry["history"] = hist
            entry["history_index"] = 0
        # 清理缺失 settings 的坏条目
        hist = [h for h in hist if isinstance(h, dict) and isinstance(h.get("settings"), dict)]
        if not hist:
            hist = [{"label": "打开照片", "time": time.strftime("%H:%M:%S"),
                     "ts": time.time(), "settings": copy.deepcopy(entry.get("settings_list") or {})}]
        try:
            idx = int(entry.get("history_index", len(hist) - 1))
        except (TypeError, ValueError):
            idx = len(hist) - 1
        idx = max(0, min(idx, len(hist) - 1))
        entry["history"] = hist
        entry["history_index"] = idx
        entry.setdefault("snapshots", [])
        return hist, idx

    def _history_public(self) -> dict[str, Any]:
        entry = self._find_entry(self.active_id)
        if entry is None or self.settings_list is None:
            return {"entries": [], "index": -1, "can_undo": False, "can_redo": False}
        hist, idx = self._ensure_entry_history(entry)
        out_entries = [{"index": i, "label": str(h.get("label") or "调整"),
                        "time": str(h.get("time") or ""), "current": i == idx}
                       for i, h in enumerate(hist)]
        return {"entries": out_entries, "index": idx,
                "can_undo": idx > 0, "can_redo": idx < len(hist) - 1}

    def _record_history(self, label: str, *, coalesce: bool = False) -> None:
        entry = self._find_entry(self.active_id)
        if entry is None or self.settings_list is None:
            return
        hist, idx = self._ensure_entry_history(entry)
        label = str(label or "调整")
        settings_copy = copy.deepcopy(self.settings_list)
        if idx < len(hist) - 1:
            hist = hist[:idx + 1]
        if coalesce and hist and idx == len(hist) - 1 and hist[-1].get("label") == label:
            hist[-1]["settings"] = settings_copy
            hist[-1]["time"] = time.strftime("%H:%M:%S")
            hist[-1]["ts"] = time.time()
        else:
            same = False
            if hist and idx == len(hist) - 1:
                try:
                    same = json.dumps(hist[-1].get("settings"), sort_keys=True, ensure_ascii=False) == \
                        json.dumps(settings_copy, sort_keys=True, ensure_ascii=False)
                except Exception:  # noqa: BLE001
                    same = False
            if not same:
                hist.append({"label": label, "time": time.strftime("%H:%M:%S"),
                             "ts": time.time(), "settings": settings_copy})
        if len(hist) > 30:
            hist = hist[-30:]
        entry["history"] = hist
        entry["history_index"] = len(hist) - 1
        self._save_library(force=False)

    def _append_history_to_entry(self, entry: dict[str, Any], label: str) -> None:
        """给非当前图库条目追加历史（批量自动校正 / 同卷参数批量应用）。"""
        sl = entry.get("settings_list")
        if not isinstance(sl, dict):
            return
        hist, idx = self._ensure_entry_history(entry)
        # 与交互路径一致：若该条目曾撤销到较早步骤，先丢弃其后的重做分支，
        # 否则新写入的状态会排在旧重做步骤之后，导致撤销跳回陈旧状态。
        if idx < len(hist) - 1:
            hist = hist[:idx + 1]
        hist.append({"label": label, "time": time.strftime("%H:%M:%S"),
                     "ts": time.time(), "settings": copy.deepcopy(sl)})
        if len(hist) > 30:
            hist = hist[-30:]
        entry["history"] = hist
        entry["history_index"] = len(hist) - 1

    def _clear_active_fields(self) -> None:
        if self.doc is not None:
            try:
                self.doc.close()
            except Exception:  # noqa: BLE001
                pass
        self.doc = None
        self.path = None
        self.raw_full = None
        self.file_info = None
        self.settings_list = None
        self.base_raw_preview = None
        self.live_raw_preview = None
        self.raw_preview_jpeg = b""
        self.raw_preview_geom_jpeg = b""
        self.raw_preview_base_u8 = None
        self._raw_geom_key = ""
        self.preview_jpeg = b""
        self.preview_size = (0, 0)
        self.last_hist = None
        self.last_stats = None
        self.last_density = None
        self.active_id = None

    def _delete_thumb(self, item_id: str) -> None:
        self._thumbs.pop(item_id, None)
        try:
            (self.thumbs_dir / f"{item_id}.jpg").unlink(missing_ok=True)
        except OSError:
            pass

    def _library_public(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for e in self.library:
            pid = e["id"]
            path = Path(e.get("path", ""))
            sl = e.get("settings_list") if isinstance(e.get("settings_list"), dict) else None
            flex = edits.summary(sl) if sl else {"geometry": geometry.normalize_geometry({}),
                                                   "heal": {"enabled": True, "count": 0}, "has_geometry": False}
            out.append({
                "id": pid, "name": e.get("name") or path.name, "path": str(path),
                "width": e.get("width"), "height": e.get("height"), "dpi": e.get("dpi"),
                "kind": e.get("kind") or "3f", "file_size": e.get("file_size"),
                "edited": bool(e.get("edited")), "exported": bool(e.get("exported")),
                "rating": _clamp_rating(e.get("rating")),
                "flag": e.get("flag") if e.get("flag") in LIBRARY_FLAGS else "",
                "color_label": e.get("color_label") if e.get("color_label") in LIBRARY_COLORS else "",
                "thumb_rev": int(e.get("thumb_rev") or 0),
                "thumb_url": f"/api/library/thumb/{pid}?v={int(e.get('thumb_rev') or 0)}",
                "active": pid == self.active_id, "missing": not path.is_file(),
                "virtual_copy": bool(e.get("virtual_copy")),
                "root_id": str(e.get("root_id") or pid),
                "copy_index": int(e.get("copy_index") or 0),
                "has_geometry": bool(flex.get("has_geometry")),
                "heal_count": int((flex.get("heal") or {}).get("count") or 0),
                "history_count": len(e.get("history") or []),
                "snapshot_count": len(e.get("snapshots") or []),
            })
        return out

    def library_thumb_bytes(self, item_id: str) -> bytes | None:
        entry = self._find_entry(item_id)
        if entry is None:
            raise ApiError(f"图库中不存在该照片：{item_id}", 404)
        if item_id in self._thumbs:
            return self._thumbs[item_id]
        disk = self.thumbs_dir / f"{item_id}.jpg"
        if disk.is_file():
            try:
                data = disk.read_bytes()
                self._thumbs[item_id] = data
                return data
            except OSError:
                pass
        path = Path(entry.get("path", ""))
        if not path.is_file():
            return None
        doc: ScanFile | TiffDocument | None = None
        try:
            is_tiff = path.suffix.lower() in (".tif", ".tiff")
            doc = TiffDocument.open(path) if is_tiff else ScanFile.open(path)
            raw_max = 65535 if is_tiff else 16383
            preview = doc.preview_raw(420)
            sl = entry.get("settings_list") or doc.settings_list
            try:
                sl = S.normalize_settings_list(copy.deepcopy(sl))
            except Exception:  # noqa: BLE001
                sl = copy.deepcopy(doc.settings_list)
            data = self._thumb_from_raw_preview(preview, raw_max, sl)
            if data:
                self._write_thumb(entry, data)
            return data
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            return None
        finally:
            if doc is not None:
                try:
                    doc.close()
                except Exception:  # noqa: BLE001
                    pass

    def _progress(self, **kw: Any) -> None:
        self.batch_progress = dict(kw, updated_at=time.time())

    def _supported_file(self, p: Path) -> bool:
        return p.suffix.lower() in (".fff", ".3f", ".tif", ".tiff")

    def add_paths(self, raw_paths: Any, select_first: bool = True) -> dict[str, Any]:
        """把一张或多张照片（含整个文件夹）加入图库并打开第一张新照片。"""
        if isinstance(raw_paths, (str, Path)):
            raw_paths = [raw_paths]
        if not isinstance(raw_paths, list) or not raw_paths:
            raise ApiError("请提供要导入的文件或文件夹路径", 400)
        candidates: list[Path] = []
        errors: list[dict[str, str]] = []
        skipped: list[str] = []
        for raw in raw_paths:
            if not isinstance(raw, (str, Path)) or not str(raw).strip():
                continue
            try:
                p = self._resolve_input(str(raw), allow_dir=True)
            except ApiError as exc:
                errors.append({"path": str(raw), "error": exc.message})
                continue
            if p.is_dir():
                found = 0
                for root, dirs, names in os.walk(p):
                    dirs.sort(key=str.lower)
                    for name in sorted(names, key=str.lower):
                        fp = Path(root) / name
                        if self._supported_file(fp):
                            candidates.append(fp)
                            found += 1
                            if len(candidates) >= 5000:
                                break
                    if len(candidates) >= 5000:
                        break
                if found == 0:
                    errors.append({"path": str(p), "error": "文件夹内没有可导入的 .fff / .3f / .tif / .tiff 文件"})
            elif self._supported_file(p):
                candidates.append(p)
            else:
                skipped.append(p.name)
        # 去重（同一批里重复选择）
        uniq: list[Path] = []
        seen_ids: set[str] = set()
        for p in candidates:
            pid = self._path_id(p)
            if pid in seen_ids:
                continue
            seen_ids.add(pid)
            uniq.append(p)
        total = len(uniq)
        if total == 0:
            if errors:
                raise ApiError("导入失败：" + errors[0]["error"], 400)
            if skipped:
                raise ApiError("不支持的文件类型：" + "、".join(skipped[:4]) + "（仅支持 .fff / .3f / .tif / .tiff）", 400)
            raise ApiError("没有可导入的文件", 400)
        t0 = time.time()
        added: list[dict[str, Any]] = []
        existing: list[dict[str, Any]] = []
        ok_count = 0
        fail_count = 0
        first_new_id: str | None = None
        first_existing_id: str | None = None
        self._progress(running=True, kind="import", total=total, done=0, current="准备导入…",
                       ok=0, failed=0, started_at=t0, message="正在导入照片")
        for i, p in enumerate(uniq):
            self._progress(running=True, kind="import", total=total, done=i, current=p.name,
                           ok=ok_count, failed=fail_count, started_at=t0, message="正在导入照片")
            pid = self._path_id(p)
            existing_entry = self._find_entry(pid)
            if existing_entry is not None and Path(existing_entry["path"]).is_file():
                existing.append({"id": pid, "name": p.name})
                if first_existing_id is None:
                    first_existing_id = pid
                continue
            is_tiff = p.suffix.lower() in (".tif", ".tiff")
            doc: ScanFile | TiffDocument | None = None
            try:
                doc = TiffDocument.open(p) if is_tiff else ScanFile.open(p)
                info = doc.info()
                if "kind" not in info:
                    info["kind"] = "3f"
                    info["can_save_3f"] = True
                raw_max = 65535 if is_tiff else 16383
                preview = doc.preview_raw(420)
                sl = copy.deepcopy(doc.settings_list)
                thumb = self._thumb_from_raw_preview(preview, raw_max, sl)
                entry = self._upsert_entry(p, info, sl, select=False)
                entry["edited"] = False
                if thumb:
                    self._write_thumb(entry, thumb)
                added.append({"id": pid, "name": p.name, "width": info.get("width"), "height": info.get("height")})
                ok_count += 1
                if first_new_id is None:
                    first_new_id = pid
            except Exception as exc:  # noqa: BLE001
                msg = f"{type(exc).__name__}: {exc}"
                if isinstance(exc, FcrError):
                    msg = str(exc)
                errors.append({"path": str(p), "name": p.name, "error": msg})
                fail_count += 1
            finally:
                if doc is not None:
                    try:
                        doc.close()
                    except Exception:  # noqa: BLE001
                        pass
        target_id = first_new_id or first_existing_id
        switched = False
        if select_first and target_id and target_id != self.active_id:
            try:
                self.switch_library_item(target_id)
                switched = True
            except Exception as exc:  # noqa: BLE001
                errors.append({"path": target_id, "error": f"打开照片失败：{exc}"})
        self._save_library(force=True)
        self._progress(running=False, kind="import", total=total, done=total, current="",
                       ok=ok_count, failed=fail_count, started_at=t0, finished_at=time.time(),
                       message="导入完成")
        summary = {"total": total, "added": added, "existing": existing, "errors": errors,
                   "skipped": skipped, "ok": ok_count, "failed": fail_count, "switched": switched,
                   "elapsed_ms": round((time.time() - t0) * 1000.0, 1)}
        st = self.state()
        st["library_result"] = summary
        return st

    def switch_library_item(self, item_id: str, force: bool = False) -> dict[str, Any]:
        entry = self._find_entry(item_id)
        if entry is None:
            raise ApiError("图库中不存在该照片（可能已被移除）", 404)
        if self.active_id == item_id and self.doc is not None and not force:
            return self.state()
        if self.active_id != item_id:
            self._sync_active_entry(save=False)
        p = Path(entry["path"])
        if not p.is_file():
            entry["missing"] = True
            self._save_library(force=True)
            raise ApiError(f"源文件不存在或已移动：{p}", 404)
        return self.open_path(p, settings_override=entry.get("settings_list"), library_id=item_id)

    def create_virtual_copy(self, item_id: str | None = None) -> dict[str, Any]:
        """从指定（默认当前）照片创建虚拟副本：共享源文件，设置、历史与快照独立。"""
        src = self._find_entry(item_id or self.active_id)
        if src is None:
            raise ApiError("图库中不存在该照片", 404)
        if src["id"] == self.active_id:
            self._sync_active_entry(save=False)
        p = Path(src.get("path", ""))
        if not p.is_file():
            raise ApiError(f"源文件不存在或已移动：{p}", 404)
        root_id = str(src.get("root_id") or src["id"]) if src.get("virtual_copy") else str(src["id"])
        # 如果源本身是虚拟副本，用其根条目 id 生成新副本编号
        base = self._find_entry(root_id) or src
        n = self._next_copy_index(root_id)
        new_id = f"{root_id}~vc{n}"
        while self._find_entry(new_id) is not None:
            n += 1
            new_id = f"{root_id}~vc{n}"
        src_sl = copy.deepcopy(src.get("settings_list") if isinstance(src.get("settings_list"), dict)
                               else self.settings_list)
        new_entry: dict[str, Any] = {
            "id": new_id, "path": str(p), "name": src.get("name") or p.name,
            "added_at": time.strftime("%Y-%m-%d %H:%M:%S"), "thumb_rev": 0,
            "settings_list": src_sl, "edited": bool(src.get("edited")),
            "exported": False, "rating": _clamp_rating(src.get("rating")),
            "flag": src.get("flag") or "", "color_label": src.get("color_label") or "",
            "width": src.get("width"), "height": src.get("height"), "dpi": src.get("dpi"),
            "kind": src.get("kind") or "3f", "file_size": src.get("file_size"), "missing": False,
            "virtual_copy": True, "root_id": root_id, "copy_index": n,
            "snapshots": copy.deepcopy(src.get("snapshots") or []),
        }
        now = time.strftime("%H:%M:%S")
        new_entry["history"] = [{"label": f"创建虚拟副本 {n}", "time": now, "ts": time.time(),
                                 "settings": copy.deepcopy(src_sl)}]
        new_entry["history_index"] = 0
        # 生成独立缩略图（同一源图，复制现有缓存或重新读取）
        thumb = None
        try:
            thumb = self.library_thumb_bytes(src["id"])
        except Exception:  # noqa: BLE001
            thumb = None
        if not thumb:
            try:
                is_tiff = p.suffix.lower() in (".tif", ".tiff")
                doc: ScanFile | TiffDocument = TiffDocument.open(p) if is_tiff else ScanFile.open(p)
                try:
                    raw_max = 65535 if is_tiff else 16383
                    preview = doc.preview_raw(420)
                    thumb = self._thumb_from_raw_preview(preview, raw_max, src_sl or doc.settings_list)
                finally:
                    doc.close()
            except Exception:  # noqa: BLE001
                thumb = None
        idx = self.library.index(src) + 1
        self.library.insert(idx, new_entry)
        if thumb:
            self._write_thumb(new_entry, thumb)
        self._save_library(force=True)
        st = self.state()
        st["toast"] = f"已创建虚拟副本 · 副本 {n}"
        return st

    def remove_library_item(self, item_id: str) -> dict[str, Any]:
        entry = self._find_entry(item_id)
        if entry is None:
            raise ApiError("图库中不存在该照片", 404)
        # 删除根条目时一并清理它的虚拟副本；删除虚拟副本只影响它自己
        remove_ids = {item_id}
        if not entry.get("virtual_copy"):
            remove_ids |= {e["id"] for e in self.library
                           if e.get("virtual_copy") and str(e.get("root_id")) == item_id}
        idx = min(self.library.index(self._find_entry(i)) for i in remove_ids if self._find_entry(i) is not None)
        was_active = self.active_id in remove_ids
        if was_active:
            self._sync_active_entry(save=False)
            self._clear_active_fields()
        self.library = [e for e in self.library if e["id"] not in remove_ids]
        for rid in remove_ids:
            self._delete_thumb(rid)
        self._save_library(force=True)
        if was_active and self.library:
            nxt = self.library[min(idx, len(self.library) - 1)]
            if Path(nxt["path"]).is_file():
                try:
                    return self.switch_library_item(nxt["id"], force=True)
                except Exception:  # noqa: BLE001
                    pass
        return self.state()

    def clear_library(self) -> dict[str, Any]:
        if self.active_id:
            self._sync_active_entry(save=False)
        self._clear_active_fields()
        for e in list(self.library):
            self._delete_thumb(e["id"])
        self.library = []
        self._thumbs = {}
        self._save_library(force=True)
        return self.state()

    def move_library_item(self, item_id: str, direction: int) -> dict[str, Any]:
        entry = self._find_entry(item_id)
        if entry is None:
            raise ApiError("图库中不存在该照片", 404)
        idx = self.library.index(entry)
        new_idx = max(0, min(len(self.library) - 1, idx + (1 if direction > 0 else -1)))
        if new_idx != idx:
            self.library.pop(idx)
            self.library.insert(new_idx, entry)
            self._save_library(force=True)
        return self.state()

    def mark_library_item(self, item_id: str, *, rating: Any = None, flag: Any = None,
                          color_label: Any = None) -> dict[str, Any]:
        """设置图库标记：星级（0–5）、旗标（pick/reject/清除）、色标（red/yellow/green/blue/purple/清除）。"""
        entry = self._find_entry(item_id)
        if entry is None:
            raise ApiError("图库中不存在该照片", 404)
        changed = False
        if rating is not None:
            if isinstance(rating, bool):
                raise ApiError("星级必须是 0–5 的整数", 400)
            try:
                r = int(rating)
                if isinstance(rating, float) and rating != r:
                    raise ValueError
            except (TypeError, ValueError):
                raise ApiError("星级必须是 0–5 的整数", 400)
            if r < 0 or r > 5:
                raise ApiError("星级必须是 0–5 的整数", 400)
            entry["rating"] = r
            changed = True
        if flag is not None:
            f = str(flag).strip().lower()
            if f in ("none", "clear", "unflag"):
                f = ""
            if f not in LIBRARY_FLAGS:
                raise ApiError(f"不支持的旗标：{flag}", 400)
            entry["flag"] = f
            changed = True
        if color_label is not None:
            c = str(color_label).strip().lower()
            if c in ("none", "clear"):
                c = ""
            if c not in LIBRARY_COLORS:
                raise ApiError(f"不支持的色标：{color_label}", 400)
            entry["color_label"] = c
            changed = True
        if changed:
            self._save_library(force=True)
        return self.state()

    def _auto_correct_settings(self, raw_preview: np.ndarray, raw_max: int,
                               settings_list: dict[str, Any]) -> dict[str, Any]:
        sl = copy.deepcopy(settings_list)
        try:
            sl = S.normalize_settings_list(sl)
        except Exception:  # noqa: BLE001
            pass
        corr = copy.deepcopy(S.current_setting(sl).get("ImageCorrection") or {})
        if density.is_enabled(corr):
            cfg = density.density_from_corr(corr, create=True)
            cfg["Enabled"] = True
            corr["DensityCorrection"] = cfg
            density.auto_align(raw_preview, corr, raw_max)
            return S.set_current_correction(sl, corr)
        legacy = raw_preview if raw_max == 16383 else (raw_preview.astype(np.uint32) >> 2).astype(np.uint16)
        new_corr = pipeline.auto_levels(legacy, corr, low_pct=0.5, high_pct=99.5)
        return S.set_current_correction(sl, new_corr)

    def batch_auto(self, ids: Any = None) -> dict[str, Any]:
        """对图库中全部（或指定）照片执行自动色阶 / 去色罩自动对齐，并刷新缩略图。"""
        targets = list(self.library)
        if isinstance(ids, list) and ids:
            wanted = {str(x) for x in ids}
            targets = [e for e in targets if e["id"] in wanted]
        if not targets:
            raise ApiError("图库为空，请先导入照片", 409)
        self._sync_active_entry(save=False)
        original_id = self.active_id
        t0 = time.time()
        total = len(targets)
        results: list[dict[str, Any]] = []
        ok_count = 0
        fail_count = 0
        self._progress(running=True, kind="auto", total=total, done=0, current=targets[0]["name"],
                       ok=0, failed=0, started_at=t0, message="正在批量自动校正")
        for i, entry in enumerate(targets):
            name = entry.get("name") or Path(entry.get("path", "")).name
            self._progress(running=True, kind="auto", total=total, done=i, current=name,
                           ok=ok_count, failed=fail_count, started_at=t0, message="正在批量自动校正")
            p = Path(entry.get("path", ""))
            if not p.is_file():
                results.append({"id": entry["id"], "name": name, "ok": False, "error": "源文件不存在或已移动"})
                fail_count += 1
                continue
            is_tiff = p.suffix.lower() in (".tif", ".tiff")
            doc: ScanFile | TiffDocument | None = None
            try:
                doc = TiffDocument.open(p) if is_tiff else ScanFile.open(p)
                raw_max = 65535 if is_tiff else 16383
                preview = doc.preview_raw(PREVIEW_MAX_SIDE)
                base_sl = entry.get("settings_list") or copy.deepcopy(doc.settings_list)
                sl = self._auto_correct_settings(preview, raw_max, base_sl)
                entry["settings_list"] = sl
                self._append_history_to_entry(entry, "批量自动校正")
                try:
                    entry["edited"] = json.dumps(sl, sort_keys=True, ensure_ascii=False) != json.dumps(
                        doc.settings_list, sort_keys=True, ensure_ascii=False)
                except Exception:  # noqa: BLE001
                    entry["edited"] = True
                info = doc.info()
                entry.update({"width": info.get("width", entry.get("width")),
                              "height": info.get("height", entry.get("height")),
                              "dpi": info.get("dpi", entry.get("dpi")),
                              "file_size": info.get("file_size", entry.get("file_size"))})
                thumb = self._thumb_from_raw_preview(preview, raw_max, sl)
                if thumb:
                    self._write_thumb(entry, thumb)
                results.append({"id": entry["id"], "name": name, "ok": True})
                ok_count += 1
            except Exception as exc:  # noqa: BLE001
                results.append({"id": entry["id"], "name": name, "ok": False,
                                "error": str(exc) if isinstance(exc, FcrError) else f"{type(exc).__name__}: {exc}"})
                fail_count += 1
            finally:
                if doc is not None:
                    try:
                        doc.close()
                    except Exception:  # noqa: BLE001
                        pass
        self._save_library(force=True)
        # 重新载入当前照片（若它也在批处理中，预览需要刷新）
        self._clear_active_fields()
        restore = self._find_entry(original_id) or (self.library[0] if self.library else None)
        if restore is not None and Path(restore["path"]).is_file():
            try:
                # 必须带 library_id 恢复：当前条目可能是虚拟副本，否则 open_path 会按路径
                # 落到根条目并把副本设置覆盖进根条目，同时丢失副本选中状态。
                self.open_path(restore["path"], settings_override=restore.get("settings_list"),
                               library_id=restore["id"])
            except Exception:  # noqa: BLE001
                traceback.print_exc()
        elapsed = round((time.time() - t0) * 1000.0, 1)
        self._progress(running=False, kind="auto", total=total, done=total, current="",
                       ok=ok_count, failed=fail_count, started_at=t0, finished_at=time.time(),
                       message="批量自动校正完成")
        summary = {"kind": "auto", "total": total, "succeeded": ok_count, "failed": fail_count,
                   "results": results, "elapsed_ms": elapsed}
        st = self.state()
        st["batch_result"] = summary
        return st

    def batch_export(self, fmt: str = "jpg", bits: int = 8, quality: int = 98,
                     out_dir: str | None = None, ids: Any = None) -> dict[str, Any]:
        """把图库中全部（或指定）照片按各自设置整批导出到同一目录。"""
        targets = list(self.library)
        if isinstance(ids, list) and ids:
            wanted = {str(x) for x in ids}
            targets = [e for e in targets if e["id"] in wanted]
        if not targets:
            raise ApiError("图库为空，请先导入照片", 409)
        fmt = (fmt or "jpg").lower().strip()
        fmt = {"tiff": "tif", "jpeg": "jpg"}.get(fmt, fmt)
        if fmt not in ("tif", "jpg", "png"):
            raise ApiError(f"不支持的导出格式：{fmt}", 400)
        try:
            bits = int(bits)
        except Exception:
            raise ApiError("位深必须是 8 或 16", 400)
        if bits not in (8, 16):
            raise ApiError("位深必须是 8 或 16", 400)
        try:
            quality = max(1, min(100, int(quality if quality is not None else 98)))
        except Exception:
            quality = 98
        if out_dir and str(out_dir).strip():
            d = Path(str(out_dir).strip().strip('"').strip("'")).expanduser()
            if not d.is_absolute():
                d = self.root / d
            if d.exists() and not d.is_dir():
                raise ApiError(f"输出位置不是文件夹：{d}", 400)
            d.mkdir(parents=True, exist_ok=True)
            dest = d
        else:
            dest = self._unique_path(self.out_dir / ("batch_" + time.strftime("%Y%m%d_%H%M%S")))
            dest.mkdir(parents=True, exist_ok=True)
        self._sync_active_entry(save=False)
        original_id = self.active_id
        self._clear_active_fields()
        t0 = time.time()
        total = len(targets)
        results: list[dict[str, Any]] = []
        ok_count = 0
        fail_count = 0
        self._progress(running=True, kind="export", total=total, done=0, current=targets[0].get("name", ""),
                       ok=0, failed=0, started_at=t0, message="正在批量导出")
        for i, entry in enumerate(targets):
            name = entry.get("name") or Path(entry.get("path", "")).name
            self._progress(running=True, kind="export", total=total, done=i, current=name,
                           ok=ok_count, failed=fail_count, started_at=t0, message="正在批量导出")
            p = Path(entry.get("path", ""))
            if not p.is_file():
                results.append({"id": entry["id"], "name": name, "ok": False, "error": "源文件不存在或已移动"})
                fail_count += 1
                continue
            is_tiff = p.suffix.lower() in (".tif", ".tiff")
            doc: ScanFile | TiffDocument | None = None
            try:
                doc = TiffDocument.open(p) if is_tiff else ScanFile.open(p)
                raw_max = 65535 if is_tiff else 16383
                info = doc.info()
                if "kind" not in info:
                    info["kind"] = "3f"
                    info["can_save_3f"] = True
                sl = entry.get("settings_list") or copy.deepcopy(doc.settings_list)
                try:
                    sl = S.normalize_settings_list(copy.deepcopy(sl))
                except Exception:  # noqa: BLE001
                    sl = copy.deepcopy(doc.settings_list)
                self.doc = doc
                self.path = p
                self.raw_full = None
                self.raw_max = raw_max
                self.file_info = info
                self.settings_list = sl
                r = self.export_image(fmt=fmt, bits=bits, quality=quality, path=str(dest), overwrite=False)
                entry["exported"] = True
                results.append({"id": entry["id"], "name": name, "ok": True, "result": r})
                ok_count += 1
            except Exception as exc:  # noqa: BLE001
                results.append({"id": entry["id"], "name": name, "ok": False,
                                "error": exc.message if isinstance(exc, ApiError) else (
                                    str(exc) if isinstance(exc, FcrError) else f"{type(exc).__name__}: {exc}")})
                fail_count += 1
            finally:
                self.doc = None
                self.path = None
                self.raw_full = None
                self.file_info = None
                self.settings_list = None
                if doc is not None:
                    try:
                        doc.close()
                    except Exception:  # noqa: BLE001
                        pass
        self._save_library(force=True)
        restore = self._find_entry(original_id) or (self.library[0] if self.library else None)
        if restore is not None and Path(restore["path"]).is_file():
            try:
                self.open_path(restore["path"], settings_override=restore.get("settings_list"),
                               library_id=restore["id"])
            except Exception:  # noqa: BLE001
                traceback.print_exc()
        elapsed = round((time.time() - t0) * 1000.0, 1)
        self._progress(running=False, kind="export", total=total, done=total, current="",
                       ok=ok_count, failed=fail_count, started_at=t0, finished_at=time.time(),
                       message="批量导出完成")
        summary = {"kind": "export", "total": total, "succeeded": ok_count, "failed": fail_count,
                   "results": results, "format": fmt, "bits": 8 if fmt == "jpg" else bits,
                   "quality": quality,
                   "out_dir": str(dest), "elapsed_ms": elapsed}
        self.last_export = summary if ok_count else self.last_export
        st = self.state()
        st["batch_result"] = summary
        return st

    def reveal_path(self, raw_path: str | None, select_file: bool = False) -> dict[str, Any]:
        """在系统文件管理器中打开导出目录 / 定位文件（select_file=True 时选中目标文件）。"""
        selected = False
        if raw_path and str(raw_path).strip():
            p = Path(str(raw_path).strip().strip('"').strip("'")).expanduser()
            if not p.is_absolute():
                p = self.root / p
        else:
            p = self.out_dir
        target_file = p if (p.is_file() and select_file) else None
        if p.is_file() and not select_file:
            p = p.parent
        if not p.exists():
            raise ApiError(f"路径不存在：{p}", 404)
        try:
            if target_file is not None:
                selected = True
                if os.name == "nt":
                    try:
                        subprocess.Popen(["explorer.exe", "/select,", str(target_file)])
                    except Exception:  # noqa: BLE001
                        os.startfile(str(target_file.parent))  # type: ignore[attr-defined]
                elif sys.platform == "darwin":
                    subprocess.Popen(["open", "-R", str(target_file)])
                else:
                    subprocess.Popen(["xdg-open", str(target_file.parent)])
            elif os.name == "nt":
                os.startfile(str(p))  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(p)])
            else:
                subprocess.Popen(["xdg-open", str(p)])
        except Exception as exc:  # noqa: BLE001
            raise ApiError(f"无法打开文件管理器：{exc}", 500)
        return {"ok": True, "path": str(target_file or p), "selected": selected}

    # ------------------------------------------------------------------
    # 打开文件
    # ------------------------------------------------------------------
    def _resolve_input(self, raw_path: str, *, allow_dir: bool = False) -> Path:
        if not raw_path or not str(raw_path).strip():
            raise ApiError("请提供 3F 文件路径", 400)
        s = str(raw_path).strip().strip('"').strip("'")
        p = Path(s).expanduser()
        if not p.is_absolute():
            p = self.root / p
        if not p.exists():
            raise ApiError(f"文件不存在：{p}", 404)
        if p.is_dir():
            if not allow_dir:
                raise ApiError(f"不是文件：{p}", 400)
            return p.resolve()
        if not p.is_file():
            raise ApiError(f"不是文件：{p}", 400)
        return p.resolve()

    def open_path(self, raw_path: str | Path, *, preserve_scan_log: bool = False,
                  settings_override: dict[str, Any] | None = None,
                  library_id: str | None = None) -> dict[str, Any]:
        p = self._resolve_input(str(raw_path)) if isinstance(raw_path, (str, Path)) else Path(raw_path)
        t0 = time.time()
        if self.active_id and self.doc is not None and self.path is not None and \
                (self.path != p or (library_id is not None and self.active_id != library_id)):
            self._sync_active_entry(save=False)
        is_tiff = p.suffix.lower() in (".tif", ".tiff")
        if is_tiff:
            try:
                doc: ScanFile | TiffDocument = TiffDocument.open(p)
            except FcrError as exc:
                raise ApiError(f"无法打开 TIFF：{exc}", 400)
            except Exception as exc:
                raise ApiError(f"无法打开 TIFF：{type(exc).__name__}: {exc}", 400)
            raw_max = 65535
        else:
            try:
                doc = ScanFile.open(p)
            except FcrError as exc:
                raise ApiError(f"无法打开 3F：{exc}", 400)
            except Exception as exc:
                raise ApiError(f"无法打开 3F：{type(exc).__name__}: {exc}", 400)
            raw_max = 16383
        # 交互阶段只取轻量预览（IFD2 或安全跨步抽样），不再把整幅 1 GB 级 raw 读进内存；
        # 真正全分辨率像素仅在导出 / 另存 3F 时按需懒加载。
        try:
            if hasattr(doc, "preview_raw"):
                raw_preview = doc.preview_raw(PREVIEW_MAX_SIDE)
            else:
                raw_preview = pipeline.downscale_max_side(doc.load_raw(), PREVIEW_MAX_SIDE,
                                                          max_value=raw_max)
        except Exception as exc:
            try:
                doc.close()
            except Exception:
                pass
            raise ApiError(f"生成预览失败：{type(exc).__name__}: {exc}", 400)
        if self.doc is not None:
            try:
                self.doc.close()
            except Exception:
                pass
        self.doc = doc
        self.path = p
        self.raw_full = None
        self.raw_max = raw_max
        info = doc.info()
        if "kind" not in info:
            info["kind"] = "3f"
            info["can_save_3f"] = True
        self.file_info = info
        self.settings_list = copy.deepcopy(doc.settings_list)
        if isinstance(settings_override, dict) and isinstance(settings_override.get("ImageSettings"), list) \
                and settings_override.get("ImageSettings"):
            try:
                self.settings_list = S.normalize_settings_list(copy.deepcopy(settings_override))
            except Exception:  # noqa: BLE001 — 旧版/损坏的图库设置回退为文件内设置
                self.settings_list = copy.deepcopy(doc.settings_list)
        self.base_raw_preview = np.ascontiguousarray(raw_preview)
        if max(self.base_raw_preview.shape[:2]) > 900:
            self.live_raw_preview = np.ascontiguousarray(self.base_raw_preview[::2, ::2])
        else:
            self.live_raw_preview = self.base_raw_preview
        self.preview_size = (int(self.base_raw_preview.shape[1]), int(self.base_raw_preview.shape[0]))
        gamma_encoded = raw_max == 16383
        raw_display_u8 = _raw_display_rgb(self.base_raw_preview, raw_max, gamma_encoded=gamma_encoded)
        if raw_display_u8.ndim == 2:
            raw_display_u8 = np.repeat(raw_display_u8[..., None], 3, axis=2)
        self.raw_preview_base_u8 = np.ascontiguousarray(raw_display_u8)
        self.raw_preview_jpeg = encode_jpeg(raw_display_u8, 88)
        self.raw_preview_geom_jpeg = self.raw_preview_jpeg
        self._raw_geom_key = ""
        # 登记/更新图库条目，再渲染预览（_render_preview 会同步缩略图与设置）
        entry = self._upsert_entry(p, info, self.settings_list, select=True, entry_id=library_id)
        self._ensure_entry_history(entry)
        self._render_preview()
        self._add_recent(p, info)
        self._save_library(force=True)
        if not preserve_scan_log:
            self.scan_log = None
            self.last_scan_summary = None
        info["open_ms"] = round((time.time() - t0) * 1000.0, 1)
        return self.state()

    def ensure_raw_full(self) -> np.ndarray:
        """懒加载全分辨率 14-bit 工作域 raw（导出 / 另存 3F 时调用一次并缓存）。"""
        if self.doc is None:
            raise ApiError("尚未打开任何照片", 409)
        if self.raw_full is None:
            try:
                self.raw_full = self.doc.load_raw()
            except Exception as exc:
                raise ApiError(f"读取全分辨率原始像素失败：{type(exc).__name__}: {exc}", 400)
        return self.raw_full

    def import_stream(self, filename: str, stream: Any, length: int) -> dict[str, Any]:
        """把浏览器上传/拖放的 3F/TIFF 流式落盘到 out/imports 并打开。"""
        safe = Path(str(filename or "upload.fff")).name
        suffix = Path(safe).suffix.lower()
        if suffix not in (".fff", ".3f", ".tif", ".tiff"):
            raise ApiError("仅支持导入 .fff / .3f 3F 文件或 .tif / .tiff 16-bit TIFF", 400)
        try:
            length = int(length)
        except (TypeError, ValueError):
            length = 0
        if length <= 0:
            raise ApiError("上传文件为空或缺少 Content-Length", 400)
        if length > 4 * 1024 ** 3:
            raise ApiError("单个文件超过 4 GiB，无法导入", 413)
        target_dir = self.out_dir / "imports"
        target_dir.mkdir(parents=True, exist_ok=True)
        dest = self._unique_path(target_dir / safe)
        tmp = dest.with_name(dest.name + ".part")
        total = 0
        try:
            with open(tmp, "wb") as f:
                while total < length:
                    chunk = stream.read(min(1 << 20, length - total))
                    if not chunk:
                        break
                    f.write(chunk)
                    total += len(chunk)
            if total != length:
                raise ApiError(f"上传中断：收到 {total:,} / {length:,} 字节", 400)
            os.replace(tmp, dest)
        except Exception:
            try:
                tmp.unlink(missing_ok=True)
            except Exception:
                pass
            raise
        return self.open_path(dest)

    # ------------------------------------------------------------------
    # 预览渲染
    # ------------------------------------------------------------------
    def _current(self) -> tuple[dict[str, Any], dict[str, Any]]:
        if self.settings_list is None:
            raise ApiError("尚未打开任何照片", 409)
        setting = S.current_setting(self.settings_list)
        return setting["ImageCorrection"], setting.get("ImageDescription") or {}

    # ------------------------------------------------------------------
    # AI 强力除尘（可选组件：PURE Neg + film-dust + OpenRevelare 模型运行时）
    # ------------------------------------------------------------------
    def _ai_set_job(self, *, kind: str, running: bool, percent: float, stage: str,
                    message: str, error: str = "") -> None:
        job = {
            "kind": kind, "running": bool(running),
            "percent": round(max(0.0, min(100.0, float(percent))), 1),
            "stage": stage, "message": message, "error": error,
        }
        with self._ai_job_lock:
            self._ai_job = job

    def _ai_job_snapshot(self) -> dict[str, Any]:
        with self._ai_job_lock:
            return dict(self._ai_job)

    def ai_dust_status(self) -> dict[str, Any]:
        info = ai_dust.status(self.root)
        info["job"] = self._ai_job_snapshot()
        return info

    def _load_ai_delta(self, ai: dict[str, Any],
                       settings_list: dict[str, Any] | None) -> dict[str, Any] | None:
        mid = str((ai or {}).get("id") or "")
        if not ai_dust.MASK_ID_RE.fullmatch(mid):
            return None
        with self._ai_cache_lock:
            entry = self._ai_delta_cache.pop(mid, None)
            if entry is None:
                loaded = ai_dust.load_delta(self.root, mid)
                if loaded is None:
                    return None
                entry = {"data": loaded}
                self._ai_delta_cache[mid] = entry
                while len(self._ai_delta_cache) > 6:
                    self._ai_delta_cache.popitem(last=False)
            else:
                self._ai_delta_cache[mid] = entry
        flip = False
        if settings_list is not None:
            try:
                desc = S.current_setting(settings_list).get("ImageDescription") or {}
                flip = bool(desc.get("Mirror", False)) != bool(ai.get("mirror", False))
            except Exception:  # noqa: BLE001
                flip = False
        out = dict(entry["data"])
        out["flip"] = flip
        return out

    def _build_ai_base_full_rgb16(self, corr: dict[str, Any],
                                  desc: dict[str, Any]) -> np.ndarray:
        """与预览/导出坐标一致的全分辨率 16-bit 底图（显影 + 去色罩 + 镜像）。"""
        raw_full = self.ensure_raw_full()
        mirror = bool(desc.get("Mirror", False))
        if density.is_enabled(corr):
            base = density.pack_density(raw_full, corr, 16, self.raw_max)
            if mirror:
                base = base[:, ::-1] if base.ndim == 2 else base[:, ::-1, :]
        else:
            dev = pipeline.develop(self._legacy_raw(raw_full), corr, mirror=mirror)
            base = pipeline.pack_output(dev, corr, 16)
        if base.ndim == 2:
            base = np.repeat(base[..., None], 3, axis=2)
        return np.ascontiguousarray(base, dtype=np.uint16)

    def _start_ai_auto_update(self) -> None:
        if os.environ.get("FCR_PURENEG_AUTO_UPDATE", "1").strip().lower() in ("0", "false", "off", "no"):
            return
        if not ai_dust.platform_info()["supported"]:
            return
        with self._ai_install_lock:
            if self._ai_auto_started:
                return
            self._ai_auto_started = True
        threading.Thread(target=self._ai_auto_update_loop, daemon=True,
                         name="fcr-ai-auto-update").start()

    def _ai_auto_update_loop(self) -> None:
        delay = 1.5
        while not self._ai_auto_stop.wait(delay):
            delay = ai_dust.AUTO_UPDATE_INTERVAL
            try:
                if not ai_dust.is_installed(self.root):
                    continue
                info = ai_dust.check_update(self.root, force=False)
                if not info.get("update_available"):
                    continue
                if not self._ai_install_lock.acquire(blocking=False):
                    continue
                try:
                    again = ai_dust.check_update(self.root, force=False)
                    if again.get("update_available"):
                        self._ai_run_install_locked(kind="update", force=False, auto=True)
                finally:
                    self._ai_install_lock.release()
            except Exception:  # noqa: BLE001
                continue

    def _ai_run_install_locked(self, *, kind: str, force: bool, auto: bool = False) -> dict[str, Any]:
        is_update = kind == "update"
        start_msg = "正在检查上游更新" if is_update else "准备安装 AI 强力除尘组件"
        if auto:
            start_msg = "发现上游新版本，准备自动更新"
        self._ai_set_job(kind=kind, running=True, percent=0.0, stage="download",
                         message=start_msg)

        def _cb(stage: str, pct: float, msg: str) -> None:
            self._ai_set_job(kind=kind, running=True, percent=pct, stage=stage, message=msg)

        try:
            res = ai_dust.install(self.root, _cb, force=force)
        except Exception as exc:  # noqa: BLE001
            detail = str(exc)
            self._ai_set_job(kind=kind, running=False, percent=0.0, stage="error",
                             message="更新失败" if is_update else "安装失败", error=detail)
            raise
        unchanged = bool(res.get("unchanged"))
        if is_update and not unchanged:
            msg = f"AI 强力除尘组件已{'自动' if auto else ''}更新至 {res.get('installed_release') or '最新版本'}"
        elif is_update:
            msg = "AI 强力除尘组件已是最新版本"
        else:
            msg = "AI 强力除尘组件已就绪"
        self._ai_set_job(kind=kind, running=False, percent=100.0, stage="done", message=msg)
        return res

    def dust_ai_install(self, force: bool = False) -> dict[str, Any]:
        info = ai_dust.platform_info()
        if not info["supported"]:
            raise ApiError(f"当前平台（{info['platform']}）暂不支持 AI 强力除尘", 400)
        if not force and ai_dust.is_installed(self.root):
            return self.dust_ai_update()
        with self._ai_install_lock:
            if not force and ai_dust.is_installed(self.root):
                run_install = False
            else:
                run_install = True
                try:
                    res = self._ai_run_install_locked(kind="install", force=bool(force))
                except Exception as exc:  # noqa: BLE001
                    detail = str(exc)
                    raise ApiError(f"AI 强力除尘组件安装失败：{detail}", 500) from exc
        if not run_install:
            return self.dust_ai_update()
        st = self.state()
        if force:
            st["toast"] = "AI 强力除尘组件已重新安装并通过模型自检"
        elif res.get("unchanged"):
            st["toast"] = "AI 强力除尘组件已是最新版本"
        else:
            st["toast"] = "AI 强力除尘组件已安装并通过模型自检"
        return st

    def dust_ai_update(self) -> dict[str, Any]:
        info = ai_dust.platform_info()
        if not info["supported"]:
            raise ApiError(f"当前平台（{info['platform']}）暂不支持 AI 强力除尘", 400)
        if not ai_dust.is_installed(self.root):
            raise ApiError("AI 强力除尘组件尚未安装，请先安装", 409)
        with self._ai_install_lock:
            if not ai_dust.is_installed(self.root):
                raise ApiError("AI 强力除尘组件尚未安装，请先安装", 409)
            try:
                res = self._ai_run_install_locked(kind="update", force=False)
            except Exception as exc:  # noqa: BLE001
                detail = str(exc)
                raise ApiError(f"AI 强力除尘组件更新失败：{detail}", 500) from exc
        st = self.state()
        if res.get("unchanged"):
            st["toast"] = "AI 强力除尘组件已是最新版本"
        else:
            st["toast"] = f"AI 强力除尘组件已更新至 {res.get('installed_release') or '最新版本'}"
        return st

    def dust_ai_check_update(self, force: bool = True) -> dict[str, Any]:
        info = ai_dust.platform_info()
        if not info["supported"]:
            raise ApiError(f"当前平台（{info['platform']}）暂不支持 AI 强力除尘", 400)
        res = ai_dust.check_update(self.root, force=bool(force))
        st = self.state()
        if res.get("error"):
            st["toast"] = f"检查更新失败：{res['error']}"
        elif res.get("update_available"):
            st["toast"] = f"发现新版本：{res.get('latest_tag') or ''}"
        else:
            st["toast"] = "AI 强力除尘组件已是最新版本"
        return st

    def dust_ai_detect(self, sensitivity: Any = 1.0, mode: Any = "auto",
                       categories: Any = None) -> dict[str, Any]:
        if self.settings_list is None:
            raise ApiError("尚未打开任何照片", 409)
        info = ai_dust.platform_info()
        if not info["supported"]:
            raise ApiError(f"当前平台（{info['platform']}）暂不支持 AI 强力除尘", 400)
        job = self._ai_job_snapshot()
        if job.get("running") and job.get("kind") in ("install", "update"):
            raise ApiError("AI 强力除尘组件正在更新，请稍候再检测", 409)
        if not ai_dust.is_installed(self.root):
            raise ApiError("AI 强力除尘组件尚未安装，请先运行安装", 409)
        if self.base_raw_preview is None:
            raise ApiError("当前照片尚未准备好，请稍后再试", 409)
        try:
            sens = float(sensitivity)
        except (TypeError, ValueError):
            sens = 1.0
        sens = max(0.5, min(2.0, sens))
        mode_s = str(mode or "auto").strip().lower()
        if mode_s not in effects.AI_DUST_MODES:
            raise ApiError("AI 除尘模式无效（应为 auto / bright / dark）", 400)
        cats = [c for c in effects.AI_DUST_CATEGORIES
                if isinstance(categories, list) and c in categories]
        if not cats:
            raise ApiError("请至少选择一种 AI 除尘识别类型", 400)
        self._ai_set_job(kind="detect", running=True, percent=1.0, stage="prepare",
                         message="准备 AI 强力除尘（全分辨率分析）")
        try:
            corr, desc = self._current()
            mirror = bool(desc.get("Mirror", False))
            base = self._build_ai_base_full_rgb16(corr, desc)
            ph, pw = int(self.base_raw_preview.shape[0]), int(self.base_raw_preview.shape[1])

            def _cb(stage: str, pct: float, msg: str) -> None:
                self._ai_set_job(kind="detect", running=True, percent=pct,
                                 stage=stage, message=msg)

            res = ai_dust.detect(
                self.root, base, preview_shape=(pw, ph), polarity=mode_s,
                sensitivity=sens, detect_types=cats, progress=_cb)
            del base
            mid = ai_dust.save_delta(self.root, res.pop("idx"), res.pop("delta"),
                                     res.pop("preview"))
            meta = {
                "enabled": bool(res["pixels"] > 0),
                "id": mid,
                "width": res["width"],
                "height": res["height"],
                "preview_width": res["preview_width"],
                "preview_height": res["preview_height"],
                "mirror": mirror,
                "count": res["regions"],
                "pixels": res["pixels"],
                "sensitivity": round(sens, 3),
                "mode": mode_s,
                "categories": cats,
                "runtime": info["model_format"],
                "provider": res.get("provider") or "",
                "engine": "PURE Neg + film-dust + FibreNet",
                "by_kind": res.get("by_kind") or {},
                "stats": res.get("stats") or {},
            }
            flex = edits.get_flexedit(self.settings_list)
            fx = effects.normalize_effects(flex.get("effects"))
            fx["dust"]["enabled"] = True
            fx["dust"]["ai"] = meta
            flex["effects"] = fx
            self.settings_list = edits.set_flexedit(self.settings_list, flex)
            self._record_history("AI 强力除尘" if res["pixels"] else "AI 强力除尘（未发现瑕疵）")
            self._render_preview()
            self._ai_set_job(kind="detect", running=False, percent=100.0, stage="done",
                             message="AI 强力除尘完成")
            st = self.state()
            if res["pixels"]:
                st["toast"] = f"AI 强力除尘：检测并修复 {res['regions']} 处 / {res['pixels']} 像素"
            else:
                st["toast"] = "AI 未检测到明显灰尘、纤维或划痕"
            return st
        except Exception as exc:  # noqa: BLE001
            detail = str(exc)
            self._ai_set_job(kind="detect", running=False, percent=0.0, stage="error",
                             message="AI 强力除尘失败", error=detail)
            if isinstance(exc, ApiError):
                raise
            if isinstance(exc, ai_dust.AiDustError):
                raise ApiError(detail, 500) from exc
            raise

    def dust_ai_clear(self) -> dict[str, Any]:
        if self.settings_list is None:
            raise ApiError("尚未打开任何照片", 409)
        flex = edits.get_flexedit(self.settings_list)
        fx = effects.normalize_effects(flex.get("effects"))
        if not fx["dust"]["ai"]["id"] and not fx["dust"]["ai"]["enabled"]:
            st = self.state()
            st["toast"] = "当前没有 AI 除尘结果"
            return st
        fx["dust"]["ai"] = effects.default_ai_dust()
        flex["effects"] = fx
        self.settings_list = edits.set_flexedit(self.settings_list, flex)
        self._record_history("清除 AI 强力除尘")
        self._render_preview()
        st = self.state()
        st["toast"] = "已清除 AI 强力除尘结果（修复像素增量仍保留，可撤销恢复）"
        return st

    def _refresh_raw_preview_geometry(self) -> None:
        """原片对比预览同步裁剪 / 拉直 / 透视：保留原始色调，仅套用几何变换以对齐成片画幅。"""
        base = self.raw_preview_base_u8
        if base is None or self.settings_list is None:
            return
        flex = edits.get_flexedit(self.settings_list)
        geom = flex.get("geometry") or {}
        try:
            _corr, desc = self._current()
            mirror = bool(desc.get("Mirror", False))
        except Exception:  # noqa: BLE001
            mirror = False
        key = json.dumps({"geom": geom, "mirror": mirror}, sort_keys=True, ensure_ascii=False)
        if key == self._raw_geom_key:
            return
        self._raw_geom_key = key
        if mirror:
            base = base[:, ::-1] if base.ndim == 2 else base[:, ::-1, :]
        if geometry.is_identity(geom):
            self.raw_preview_geom_jpeg = self.raw_preview_jpeg if not mirror else encode_jpeg(np.ascontiguousarray(base), 88)
            return
        try:
            out = geometry.apply_geometry(base, geom)
            if out.ndim == 2:
                out = np.repeat(out[..., None], 3, axis=2)
            self.raw_preview_geom_jpeg = encode_jpeg(np.ascontiguousarray(out), 88)
        except Exception:  # noqa: BLE001 — 几何预览失败时退回未变换原片预览
            self.raw_preview_geom_jpeg = self.raw_preview_jpeg

    def _legacy_raw(self, raw: np.ndarray) -> np.ndarray:
        """把 16-bit TIFF 输入降到 14-bit 供旧管线使用；3F 保持不变。"""
        if self.raw_max == 16383:
            return raw
        return (raw.astype(np.uint32) >> 2).astype(np.uint16)

    def _render_preview(self) -> None:
        t0 = time.time()
        corr, desc = self._current()
        assert self.base_raw_preview is not None
        if density.is_enabled(corr):
            density.recalc_density_from_samples(self.base_raw_preview, corr, self.raw_max)
            out8 = density.pack_density(self.base_raw_preview, corr, 8, self.raw_max)
            if bool(desc.get("Mirror", False)):
                out8 = out8[:, ::-1] if out8.ndim == 2 else out8[:, ::-1, :]
            out8 = edits.apply_all(out8, self.settings_list, mask_loader=self._load_ai_delta)
            if out8.ndim == 2:
                out8 = np.repeat(out8[..., None], 3, axis=2)
            self._analysis_u8 = out8
            self.preview_jpeg = encode_jpeg(out8, 90)
            self.last_hist = _hist_from_u8(out8)
            self.last_stats = _stats_from_u8(out8)
            self.last_density = density.analyze(self.base_raw_preview, corr, self.raw_max)
        else:
            legacy_preview = self._legacy_raw(self.base_raw_preview)
            dev = pipeline.develop(legacy_preview, corr, mirror=bool(desc.get("Mirror", False)))
            out8 = pipeline.pack_output(dev, corr, 8)
            out8 = edits.apply_all(out8, self.settings_list, mask_loader=self._load_ai_delta)
            if out8.ndim == 2:
                out8 = np.repeat(out8[..., None], 3, axis=2)
            self._analysis_u8 = out8
            self.preview_jpeg = encode_jpeg(out8, 90)
            self.last_hist = _hist_from_u8(out8)
            self.last_stats = _stats_from_u8(out8)
            self.last_density = {"enabled": False}
        self.preview_size = (int(out8.shape[1]), int(out8.shape[0]))
        self._refresh_raw_preview_geometry()
        self.preview_rev += 1
        self.last_develop_ms = round((time.time() - t0) * 1000.0, 1)
        # 同步图库条目的独立设置与缩略图（限制落盘频率，避免拖动滑块时频繁写 JSON）
        entry = self._find_entry(self.active_id)
        if entry is not None and self.settings_list is not None:
            entry["settings_list"] = copy.deepcopy(self.settings_list)
            entry["edited"] = self._compute_edited()
            thumb = self._thumb_from_preview(self.preview_jpeg)
            if thumb:
                self._write_thumb(entry, thumb)
            self._save_library(force=False)

    def _render_preview_live(self) -> None:
        """灰点拖动过程中的快速预览：用半分辨率显影与编码，不写图库/缩略图。

        灰点取样值仍由全分辨率 ``density_sample`` 计算，锚点也在全分辨率上
        重算；这里只跳过高分辨率 RGB 打包、直方图与磁盘同步，把单次刷新压到
        约 60–90 ms，供快速拖动时连续预览。松开后调用 ``_render_preview``
        回全分辨率并落盘。
        """
        t0 = time.time()
        corr, desc = self._current()
        assert self.base_raw_preview is not None
        if not density.is_enabled(corr):
            self._render_preview()
            return
        raw_live = self.live_raw_preview if self.live_raw_preview is not None else self.base_raw_preview
        out8 = density.pack_density(raw_live, corr, 8, self.raw_max)
        if bool(desc.get("Mirror", False)):
            out8 = out8[:, ::-1] if out8.ndim == 2 else out8[:, ::-1, :]
        out8 = edits.apply_all(out8, self.settings_list, mask_loader=self._load_ai_delta)
        if out8.ndim == 2:
            out8 = np.repeat(out8[..., None], 3, axis=2)
        self.preview_jpeg = encode_jpeg(out8, 82)
        self.last_density = density.analyze(raw_live, corr, self.raw_max)
        self.preview_rev += 1
        self.last_develop_ms = round((time.time() - t0) * 1000.0, 1)

    def develop(self, settings: Any | None, label: str | None = None) -> dict[str, Any]:
        if self.settings_list is None:
            raise ApiError("尚未打开任何照片", 409)
        if settings is not None:
            if not isinstance(settings, dict) or not isinstance(settings.get("ImageSettings"), list) \
                    or not settings.get("ImageSettings"):
                raise ApiError("设置数据无效：缺少 ImageSettings 列表", 400)
            for item in settings["ImageSettings"]:
                if not isinstance(item, dict):
                    raise ApiError("设置数据无效：ImageSettings 项必须是对象", 400)
                ic = item.get("ImageCorrection")
                if ic is not None and not isinstance(ic, dict):
                    raise ApiError("设置数据无效：ImageCorrection 必须是对象", 400)
            try:
                self.settings_list = S.normalize_settings_list(settings)
            except Exception as exc:
                raise ApiError(f"设置数据无效：{exc}", 400)
        self._record_history(str(label or "调整参数")[:40], coalesce=True)
        self._render_preview()
        return self.state()

    def apply_preset(self, preset_id: str) -> dict[str, Any]:
        if self.settings_list is None:
            raise ApiError("尚未打开任何照片", 409)
        if preset_id not in S.PRESET_INDEX:
            raise ApiError(f"未知预设：{preset_id}", 400)
        corr = S.preset_correction(preset_id)
        name = S.PRESET_INDEX[preset_id]["name"]
        self.settings_list = S.set_current_correction(self.settings_list, corr, name=name)
        self._record_history(f"应用预设：{name}")
        self._render_preview()
        return self.state()

    def reset_settings(self) -> dict[str, Any]:
        if self.doc is None:
            raise ApiError("尚未打开任何照片", 409)
        self.settings_list = copy.deepcopy(self.doc.settings_list)
        self._record_history("重置为文件原始设置")
        self._render_preview()
        return self.state()

    def auto_levels(self, low_pct: float = 0.5, high_pct: float = 99.5) -> dict[str, Any]:
        corr, _desc = self._current()
        assert self.base_raw_preview is not None
        if density.is_enabled(corr):
            new_corr = copy.deepcopy(corr)
            density.auto_align(self.base_raw_preview, new_corr, self.raw_max)
            self.settings_list = S.set_current_correction(self.settings_list, new_corr)
            self._record_history("自动色阶")
            self._render_preview()
            return self.state()
        try:
            new_corr = pipeline.auto_levels(self._legacy_raw(self.base_raw_preview), corr,
                                            low_pct=float(low_pct), high_pct=float(high_pct))
        except Exception as exc:
            raise ApiError(f"自动色阶失败：{exc}", 400)
        self.settings_list = S.set_current_correction(self.settings_list, new_corr)
        self._record_history("自动色阶")
        self._render_preview()
        return self.state()

    # ------------------------------------------------------------------
    # 密度域 / Cineon 去色罩（独立引擎）
    # ------------------------------------------------------------------
    def _with_corr(self, corr: dict[str, Any]) -> None:
        self.settings_list = S.set_current_correction(self.settings_list, corr)

    def density_enable(self, enabled: bool = True) -> dict[str, Any]:
        corr, _desc = self._current()
        cfg = density.density_from_corr(corr, create=True)
        cfg["Enabled"] = bool(enabled)
        if enabled and not cfg.get("Dmin") and self.file_info and self.file_info.get("kind") == "tiff":
            cfg["InputSpace"] = "AdobeRGB" if cfg.get("InputSpace") == "direct" else cfg.get("InputSpace")
        if enabled and not cfg.get("OutputSpace"):
            cfg["OutputSpace"] = "sRGB"
        corr["DensityCorrection"] = density.safe_density(cfg)
        self._with_corr(corr)
        self._record_history("启用去色罩引擎" if enabled else "关闭去色罩引擎")
        self._render_preview()
        return self.state()

    def density_auto(self) -> dict[str, Any]:
        corr, _desc = self._current()
        cfg = density.density_from_corr(corr, create=True)
        cfg["Enabled"] = True
        corr["DensityCorrection"] = cfg
        density.auto_align(self.base_raw_preview, corr, self.raw_max)
        self._with_corr(corr)
        self._record_history("去色罩自动对齐")
        self._render_preview()
        return self.state()

    def density_reset(self) -> dict[str, Any]:
        corr, _desc = self._current()
        cfg = density.default_density(True)
        if self.file_info and self.file_info.get("kind") == "tiff":
            cfg["InputSpace"] = "AdobeRGB"
        corr["DensityCorrection"] = cfg
        density.recalc_density_from_samples(self.base_raw_preview, corr, self.raw_max)
        self._with_corr(corr)
        self._record_history("重置去色罩参数")
        self._render_preview()
        return self.state()

    def density_sample(self, kind: str, x: float, y: float, live: bool = False) -> dict[str, Any]:
        corr, desc = self._current()
        corr = copy.deepcopy(corr)
        if not density.is_enabled(corr):
            cfg = density.default_density(True)
            if self.file_info and self.file_info.get("kind") == "tiff":
                cfg["InputSpace"] = "AdobeRGB"
            corr["DensityCorrection"] = cfg
        x_disp, y_disp = float(x), float(y)
        mirror = bool(desc.get("Mirror", False))
        if mirror:
            x = 1.0 - x_disp
        try:
            cfg = density.sample_patch(self.base_raw_preview, corr, self.raw_max,
                                       x, y, kind)
        except ValueError as exc:
            raise ApiError(str(exc), 400)
        if kind == "gray" and mirror:
            # 灰点坐标按显示方向保存，供界面在预览图上绘制标记。
            cfg["GrayPointXY"] = [float(x_disp), float(y_disp)]
        corr["DensityCorrection"] = cfg
        self._with_corr(corr)
        if live and kind == "gray":
            self._render_preview_live()
        else:
            self._record_history({"gray": "灰点校正", "base": "片基取样", "white": "白场取样"}.get(kind, "去色罩取样"))
            self._render_preview()
        return self.state()

    def density_clear_gray(self) -> dict[str, Any]:
        corr, _desc = self._current()
        corr = copy.deepcopy(corr)
        density.clear_gray_point(corr)
        self._with_corr(corr)
        self._record_history("清除灰点校准")
        self._render_preview()
        st = self.state()
        st["toast"] = "已清除灰点校准"
        return st

    def density_save_roll(self, name: str) -> dict[str, Any]:
        corr, _desc = self._current()
        cfg = density.density_from_corr(corr, create=True)
        try:
            entry, _rolls = density.save_roll(self.root, name, cfg)
        except ValueError as exc:
            raise ApiError(str(exc), 400)
        st = self.state()
        st["toast"] = f"已保存同卷设置：{entry['name']}"
        return st

    def density_apply_roll(self, roll_id: str) -> dict[str, Any]:
        corr, _desc = self._current()
        corr = copy.deepcopy(corr)
        try:
            density.apply_roll(self.root, str(roll_id), corr)
        except KeyError as exc:
            raise ApiError(str(exc), 404)
        self._with_corr(corr)
        self._record_history("应用同卷去色罩参数")
        self._render_preview()
        return self.state()

    def density_delete_roll(self, roll_id: str) -> dict[str, Any]:
        density.delete_roll(self.root, str(roll_id))
        return self.state()

    # ------------------------------------------------------------------
    # 历史记录 / 命名快照 / 裁剪拉直透视 / 修复画笔 / 同卷参数
    # ------------------------------------------------------------------
    def history_jump(self, index: Any) -> dict[str, Any]:
        entry = self._find_entry(self.active_id)
        if entry is None or self.settings_list is None:
            raise ApiError("尚未打开任何照片", 409)
        hist, idx = self._ensure_entry_history(entry)
        try:
            target = int(index)
        except (TypeError, ValueError):
            raise ApiError("历史记录索引无效", 400)
        if target < 0 or target >= len(hist):
            raise ApiError("历史记录索引超出范围", 400)
        if target == idx:
            return self.state()
        try:
            self.settings_list = S.normalize_settings_list(copy.deepcopy(hist[target]["settings"]))
        except Exception:
            self.settings_list = copy.deepcopy(hist[target]["settings"])
        entry["history_index"] = target
        self._render_preview()
        st = self.state()
        st["toast"] = f"已回到历史步骤：{hist[target].get('label') or target + 1}"
        return st

    def history_undo(self) -> dict[str, Any]:
        entry = self._find_entry(self.active_id)
        if entry is None:
            raise ApiError("尚未打开任何照片", 409)
        _hist, idx = self._ensure_entry_history(entry)
        if idx <= 0:
            st = self.state()
            st["toast"] = "已经是最早的历史步骤"
            return st
        return self.history_jump(idx - 1)

    def history_redo(self) -> dict[str, Any]:
        entry = self._find_entry(self.active_id)
        if entry is None:
            raise ApiError("尚未打开任何照片", 409)
        hist, idx = self._ensure_entry_history(entry)
        if idx >= len(hist) - 1:
            st = self.state()
            st["toast"] = "没有可重做的步骤"
            return st
        return self.history_jump(idx + 1)

    def snapshot_save(self, name: Any) -> dict[str, Any]:
        entry = self._find_entry(self.active_id)
        if entry is None or self.settings_list is None:
            raise ApiError("尚未打开任何照片", 409)
        clean = re.sub(r"\s+", " ", str(name or "").strip())[:60]
        if not clean:
            raise ApiError("请填写快照名称", 400)
        snaps = entry.get("snapshots") if isinstance(entry.get("snapshots"), list) else []
        used = {str(s.get("id") or "") for s in snaps if isinstance(s, dict)}
        base = f"snap_{int(time.time() * 1000)}"
        sid = base
        n = 1
        while sid in used:
            sid = f"{base}_{n}"
            n += 1
        snap = {"id": sid, "name": clean, "created": time.strftime("%Y-%m-%d %H:%M:%S"),
                "settings": copy.deepcopy(self.settings_list)}
        snaps = [s for s in snaps if isinstance(s, dict)][:29]  # 最多保留 30 个
        snaps.insert(0, snap)
        entry["snapshots"] = snaps
        self._save_library(force=True)
        st = self.state()
        st["toast"] = f"已保存命名快照：{clean}"
        return st

    def snapshot_apply(self, snap_id: Any) -> dict[str, Any]:
        entry = self._find_entry(self.active_id)
        if entry is None or self.settings_list is None:
            raise ApiError("尚未打开任何照片", 409)
        snaps = entry.get("snapshots") if isinstance(entry.get("snapshots"), list) else []
        snap = next((s for s in snaps if str(s.get("id")) == str(snap_id)), None)
        if snap is None:
            raise ApiError("找不到该快照", 404)
        try:
            self.settings_list = S.normalize_settings_list(copy.deepcopy(snap.get("settings")))
        except Exception:
            self.settings_list = copy.deepcopy(snap.get("settings"))
        self._record_history(f"载入快照：{snap.get('name')}")
        self._render_preview()
        st = self.state()
        st["toast"] = f"已载入快照：{snap.get('name')}"
        return st

    def snapshot_delete(self, snap_id: Any) -> dict[str, Any]:
        entry = self._find_entry(self.active_id)
        if entry is None:
            raise ApiError("尚未打开任何照片", 409)
        snaps = entry.get("snapshots") if isinstance(entry.get("snapshots"), list) else []
        new_snaps = [s for s in snaps if str(s.get("id")) != str(snap_id)]
        if len(new_snaps) == len(snaps):
            raise ApiError("找不到该快照", 404)
        entry["snapshots"] = new_snaps
        self._save_library(force=True)
        st = self.state()
        st["toast"] = "已删除快照"
        return st

    def crop_apply(self, updates: Any) -> dict[str, Any]:
        if self.settings_list is None:
            raise ApiError("尚未打开任何照片", 409)
        if not isinstance(updates, dict):
            raise ApiError("裁剪参数必须是对象", 400)
        flex = edits.get_flexedit(self.settings_list)
        cur = copy.deepcopy(flex["geometry"])
        if isinstance(updates.get("geometry"), dict):
            updates = updates["geometry"]
        if isinstance(updates.get("crop"), dict):
            cur["crop"].update(updates["crop"])
        for key in ("angle", "perspective_v", "perspective_h"):
            if key in updates and updates[key] is not None:
                cur[key] = updates[key]
        flex["geometry"] = geometry.normalize_geometry(cur)
        self.settings_list = edits.set_flexedit(self.settings_list, flex)
        self._record_history("裁剪 / 拉直 / 透视", coalesce=True)
        self._render_preview()
        return self.state()

    def crop_reset(self) -> dict[str, Any]:
        if self.settings_list is None:
            raise ApiError("尚未打开任何照片", 409)
        flex = edits.get_flexedit(self.settings_list)
        flex["geometry"] = geometry.normalize_geometry({})
        self.settings_list = edits.set_flexedit(self.settings_list, flex)
        self._record_history("重置裁剪与透视")
        self._render_preview()
        st = self.state()
        st["toast"] = "已重置裁剪、拉直与透视"
        return st

    def retouch_add(self, stroke: Any) -> dict[str, Any]:
        if self.settings_list is None:
            raise ApiError("尚未打开任何照片", 409)
        ns = retouch.normalize_stroke(stroke)
        if ns is None:
            raise ApiError("修复笔画无效：需要 mode、r、points；仿制图章还需要取样点 src", 400)
        flex = edits.get_flexedit(self.settings_list)
        heal = flex["heal"]
        if len(heal.get("strokes") or []) >= retouch.MAX_STROKES:
            raise ApiError(f"修复笔画已达上限（{retouch.MAX_STROKES} 笔），请先移除部分修复", 400)
        heal.setdefault("strokes", []).append(ns)
        heal["enabled"] = True
        self.settings_list = edits.set_flexedit(self.settings_list, flex)
        self._record_history("仿制图章" if ns["mode"] == "clone" else "修复画笔")
        self._render_preview()
        return self.state()

    def retouch_clear(self, mode: str = "last") -> dict[str, Any]:
        if self.settings_list is None:
            raise ApiError("尚未打开任何照片", 409)
        flex = edits.get_flexedit(self.settings_list)
        strokes = flex["heal"].get("strokes") or []
        if not strokes:
            st = self.state()
            st["toast"] = "当前没有修复笔画"
            return st
        if mode == "all":
            removed = len(strokes)
            flex["heal"]["strokes"] = []
            label = "清空全部修复"
        else:
            removed = 1
            flex["heal"]["strokes"] = strokes[:-1]
            label = "移除最后一笔修复"
        self.settings_list = edits.set_flexedit(self.settings_list, flex)
        self._record_history(label)
        self._render_preview()
        st = self.state()
        st["toast"] = f"已移除 {removed} 笔修复" if mode != "all" else "已清空全部修复"
        return st

    def retouch_toggle(self, enabled: bool = True) -> dict[str, Any]:
        if self.settings_list is None:
            raise ApiError("尚未打开任何照片", 409)
        flex = edits.get_flexedit(self.settings_list)
        flex["heal"]["enabled"] = bool(enabled)
        self.settings_list = edits.set_flexedit(self.settings_list, flex)
        self._record_history("启用修复" if enabled else "暂停修复")
        self._render_preview()
        return self.state()

    def fx_update(self, updates: Any, label: str = "调整效果") -> dict[str, Any]:
        if self.settings_list is None:
            raise ApiError("尚未打开任何照片", 409)
        if not isinstance(updates, dict):
            raise ApiError("效果参数必须是对象", 400)
        flex = edits.get_flexedit(self.settings_list)
        flex["effects"] = effects.merge_effects(flex.get("effects"), updates)
        self.settings_list = edits.set_flexedit(self.settings_list, flex)
        self._record_history(str(label or "调整效果")[:40], coalesce=True)
        self._render_preview()
        return self.state()

    def fx_reset(self) -> dict[str, Any]:
        if self.settings_list is None:
            raise ApiError("尚未打开任何照片", 409)
        flex = edits.get_flexedit(self.settings_list)
        flex["effects"] = effects.default_effects()
        self.settings_list = edits.set_flexedit(self.settings_list, flex)
        self._record_history("重置全部效果")
        self._render_preview()
        st = self.state()
        st["toast"] = "已重置 HSL、胶片与镜头效果"
        return st

    def crop_auto(self) -> dict[str, Any]:
        if self.settings_list is None:
            raise ApiError("尚未打开任何照片", 409)
        if self._analysis_u8 is None:
            self._render_preview()
        det = effects.detect_borders(self._analysis_u8) if self._analysis_u8 is not None else None
        st = self.state()
        if det is None:
            st["toast"] = "未检测到明显黑边或白边"
            return st
        flex = edits.get_flexedit(self.settings_list)
        old = flex["geometry"]["crop"]
        ow = old["right"] - old["left"]
        oh = old["bottom"] - old["top"]
        new_crop = {
            "left": old["left"] + det["left"] * ow,
            "top": old["top"] + det["top"] * oh,
            "right": old["left"] + det["right"] * ow,
            "bottom": old["top"] + det["bottom"] * oh,
        }
        cur = copy.deepcopy(flex["geometry"])
        cur["crop"] = new_crop
        flex["geometry"] = geometry.normalize_geometry(cur)
        self.settings_list = edits.set_flexedit(self.settings_list, flex)
        self._record_history("自动裁黑边 / 画幅边缘")
        self._render_preview()
        st = self.state()
        st["toast"] = "已自动裁去检测到的黑边 / 白边"
        return st

    def dust_detect(self, sensitivity: Any = 50, mode: str = "both") -> dict[str, Any]:
        if self.settings_list is None:
            raise ApiError("尚未打开任何照片", 409)
        flex = edits.get_flexedit(self.settings_list)
        orig = effects.normalize_effects(flex.get("effects"))
        work = copy.deepcopy(orig)
        work["dust"] = {"enabled": True, "spots": [], "ai": effects.default_ai_dust()}
        work["grain"]["enabled"] = False
        flex["effects"] = work
        self.settings_list = edits.set_flexedit(self.settings_list, flex)
        self._render_preview()
        spots = effects.detect_dust(self._analysis_u8, sensitivity, mode) if self._analysis_u8 is not None else []
        flex = edits.get_flexedit(self.settings_list)
        restored = copy.deepcopy(orig)
        restored["dust"] = {"enabled": True, "spots": spots,
                            "ai": copy.deepcopy(orig["dust"]["ai"])}
        flex["effects"] = restored
        self.settings_list = edits.set_flexedit(self.settings_list, flex)
        self._record_history("智能除尘" if spots else "智能除尘（未发现灰尘）")
        self._render_preview()
        st = self.state()
        st["dust_found"] = len(spots)
        st["toast"] = f"智能除尘：检测并修复 {len(spots)} 处斑点" if spots else "未检测到明显灰尘斑点"
        return st

    def dust_clear(self) -> dict[str, Any]:
        if self.settings_list is None:
            raise ApiError("尚未打开任何照片", 409)
        flex = edits.get_flexedit(self.settings_list)
        fx = effects.normalize_effects(flex.get("effects"))
        ai = fx["dust"]["ai"]
        if not fx["dust"]["spots"] and not ai["id"] and not ai["enabled"]:
            st = self.state()
            st["toast"] = "当前没有除尘结果"
            return st
        fx["dust"] = {"enabled": True, "spots": [], "ai": effects.default_ai_dust()}
        flex["effects"] = fx
        self.settings_list = edits.set_flexedit(self.settings_list, flex)
        self._record_history("清除智能除尘")
        self._render_preview()
        st = self.state()
        st["toast"] = "已清除智能除尘结果（含 AI 强力除尘）"
        return st

    def rolls_save_current(self, name: Any) -> dict[str, Any]:
        if self.settings_list is None:
            raise ApiError("尚未打开任何照片", 409)
        corr, desc = self._current()
        flex = edits.get_flexedit(self.settings_list)
        fx_copy = copy.deepcopy(flex.get("effects") or effects.default_effects())
        fx_copy["dust"] = {"enabled": True, "spots": [], "ai": effects.default_ai_dust()}
        try:
            entry, _rolls = rollmods.save_roll_preset(
                self.root, str(name or ""), copy.deepcopy(corr), copy.deepcopy(desc),
                source_name=str(self.path.name if self.path else ""), effects=fx_copy)
        except ValueError as exc:
            raise ApiError(str(exc), 400)
        st = self.state()
        st["toast"] = f"已保存同卷参数：{entry['name']}"
        return st

    def rolls_apply(self, roll_id: Any, scope: str = "current", ids: Any = None) -> dict[str, Any]:
        if self.settings_list is None:
            raise ApiError("尚未打开任何照片", 409)
        all_rolls = rollmods.load_roll_presets(self.root)
        roll = next((r for r in all_rolls if str(r.get("id")) == str(roll_id)), None)
        if roll is None:
            raise ApiError("找不到该同卷参数", 404)
        self._sync_active_entry(save=False)
        active = self._find_entry(self.active_id)
        if not active:
            raise ApiError("尚未打开任何照片", 409)
        if isinstance(ids, list) and ids:
            wanted = {str(x) for x in ids}
            targets = [e for e in self.library if e["id"] in wanted]
            if active not in targets and active["id"] in wanted:
                targets.append(active)
        elif scope == "folder":
            parent = os.path.normcase(str(Path(active.get("path", "")).parent))
            targets = [e for e in self.library
                       if os.path.normcase(str(Path(e.get("path", "")).parent)) == parent]
        elif scope == "all":
            targets = list(self.library)
        else:
            targets = [active]
        if not targets:
            raise ApiError("没有可应用的同卷照片", 400)
        ok_count = 0
        skipped = 0
        for entry in targets:
            is_active = entry["id"] == self.active_id
            p = Path(entry.get("path", ""))
            base_sl = entry.get("settings_list") if isinstance(entry.get("settings_list"), dict) else None
            doc: ScanFile | TiffDocument | None = None
            try:
                if base_sl is None and not is_active:
                    is_tiff = p.suffix.lower() in (".tif", ".tiff")
                    doc = TiffDocument.open(p) if is_tiff else ScanFile.open(p)
                    base_sl = copy.deepcopy(doc.settings_list)
                if base_sl is None:
                    base_sl = copy.deepcopy(self.settings_list)
                new_sl = rollmods.apply_roll_preset(base_sl, roll)
                if is_active:
                    self.settings_list = new_sl
                    self._record_history(f"应用同卷参数：{roll.get('name')}")
                    self._render_preview()
                else:
                    entry["settings_list"] = new_sl
                    entry["edited"] = True
                    self._append_history_to_entry(entry, f"应用同卷参数：{roll.get('name')}")
                    if p.is_file():
                        try:
                            if doc is None:
                                is_tiff = p.suffix.lower() in (".tif", ".tiff")
                                doc = TiffDocument.open(p) if is_tiff else ScanFile.open(p)
                            raw_max = 65535 if p.suffix.lower() in (".tif", ".tiff") else 16383
                            preview = doc.preview_raw(420)
                            thumb = self._thumb_from_raw_preview(preview, raw_max, new_sl)
                            if thumb:
                                self._write_thumb(entry, thumb)
                        except Exception:  # noqa: BLE001
                            traceback.print_exc()
                ok_count += 1
            except Exception:  # noqa: BLE001
                skipped += 1
                traceback.print_exc()
            finally:
                if doc is not None:
                    try:
                        doc.close()
                    except Exception:  # noqa: BLE001
                        pass
        self._save_library(force=True)
        st = self.state()
        st["toast"] = f"已应用同卷参数「{roll.get('name')}」到 {ok_count} 张照片" + (f"（{skipped} 张失败）" if skipped else "")
        return st

    def rolls_delete(self, roll_id: Any) -> dict[str, Any]:
        rollmods.delete_roll_preset(self.root, str(roll_id))
        st = self.state()
        st["toast"] = "已删除同卷参数"
        return st

    # ------------------------------------------------------------------
    # 导出 / 保存 3F
    # ------------------------------------------------------------------
    def _unique_path(self, p: Path) -> Path:
        p.parent.mkdir(parents=True, exist_ok=True)
        if not p.exists():
            return p
        stem, suffix = p.stem, p.suffix
        for i in range(2, 1000):
            cand = p.with_name(f"{stem}_{i}{suffix}")
            if not cand.exists():
                return cand
        raise ApiError("无法生成不重复的文件名", 500)

    def _output_path(self, raw_path: str | None, default_name: str, suffix: str,
                     allowed_suffixes: tuple[str, ...], overwrite: bool) -> Path:
        if raw_path and str(raw_path).strip():
            s = str(raw_path).strip().strip('"').strip("'")
            p = Path(s).expanduser()
            if not p.is_absolute():
                p = self.root / p
            if p.is_dir():
                p = p / default_name
            if p.suffix.lower() not in allowed_suffixes:
                p = p.with_name(p.name + suffix)
            if p.exists() and not overwrite:
                return self._unique_path(p)
            p.parent.mkdir(parents=True, exist_ok=True)
            return p
        return self._unique_path(self.out_dir / default_name)

    @staticmethod
    def _norm_export_opts(fmt: Any, bits: Any, quality: Any) -> tuple[str, int, int, int]:
        f = str(fmt or "tif").lower().strip()
        f = {"tiff": "tif", "jpeg": "jpg"}.get(f, f)
        if f not in ("tif", "jpg", "png"):
            raise ApiError(f"不支持的导出格式：{fmt}", 400)
        try:
            b = int(bits)
        except (TypeError, ValueError):
            raise ApiError("位深必须是 8 或 16", 400)
        if b not in (8, 16):
            raise ApiError("位深必须是 8 或 16", 400)
        try:
            q = max(1, min(100, int(quality if quality is not None else 98)))
        except (TypeError, ValueError):
            q = 98
        actual_bits = 16 if (f in ("tif", "png") and b == 16) else 8
        return f, b, actual_bits, q

    def _entry_output_dims(self, entry: dict[str, Any]) -> tuple[int, int, bool]:
        sl = entry.get("settings_list") if isinstance(entry.get("settings_list"), dict) else {}
        w = int(entry.get("width") or 0)
        h = int(entry.get("height") or 0)
        if w <= 0 or h <= 0:
            w, h = (self.preview_size[0] or 1, self.preview_size[1] or 1)
        ow, oh = edits.effective_size(w, h, sl)
        gray = False
        if sl.get("ImageSettings"):
            try:
                cur = S.current_setting(sl)
                gray = S.mode(cur.get("ImageCorrection") or {}) in (2, 3, 5)
            except Exception:  # noqa: BLE001
                gray = False
        return max(1, ow), max(1, oh), gray

    def _preview_bpp(self, fmt: str, bits: int, quality: int, gray: bool) -> float:
        """用当前预览试编码，得到每像素压缩字节数，用于估算全尺寸文件体积。"""
        from PIL import Image
        try:
            if not self.preview_jpeg:
                raise ValueError("no preview")
            im = Image.open(io.BytesIO(self.preview_jpeg))
            im = im.convert("L") if gray else im.convert("RGB")
            px = max(1, im.width * im.height)
            buf = io.BytesIO()
            if fmt == "jpg":
                subsampling = 0 if quality >= 95 else (1 if quality >= 90 else 2)
                im.save(buf, format="JPEG", quality=quality, optimize=True, subsampling=subsampling)
                return len(buf.getvalue()) / px
            im.save(buf, format="PNG", compress_level=6)
            return len(buf.getvalue()) / px
        except Exception:  # noqa: BLE001
            if fmt == "jpg":
                return (0.16 if gray else 0.24) * (1.0 if quality >= 95 else 0.72)
            return 0.92 if gray else 1.25

    def export_preview(self, fmt: str = "jpg", bits: int = 8, quality: int = 98) -> dict[str, Any]:
        """Export As 预览：返回成品尺寸、缩略预览 URL 与预计文件大小。"""
        if self.doc is None or self.settings_list is None:
            raise ApiError("尚未打开任何照片", 409)
        f, b, actual_bits, q = self._norm_export_opts(fmt, bits, quality)
        corr, _desc = self._current()
        gray = S.mode(corr) in (2, 3, 5)
        fw = int((self.file_info or {}).get("width") or self.preview_size[0] or 1)
        fh = int((self.file_info or {}).get("height") or self.preview_size[1] or 1)
        ow, oh = edits.effective_size(fw, fh, self.settings_list)
        ow, oh = max(1, ow), max(1, oh)
        channels = 1 if gray else 3
        if f == "tif":
            est = ow * oh * channels * (actual_bits // 8) + 8 + 4096 + (0 if gray else 3144)
            method = "uncompressed-exact"
        else:
            bpp = self._preview_bpp(f, actual_bits, q, gray)
            if f == "jpg":
                est = bpp * ow * oh * 1.08 + 2048
                method = "preview-trial-encode"
            else:
                bit_factor = 1.92 if actual_bits == 16 else 1.0
                est = bpp * ow * oh * bit_factor + 1024
                method = "preview-trial-encode"
        return {
            "ok": True, "format": f, "bits": actual_bits, "requested_bits": b,
            "quality": q if f == "jpg" else None,
            "width": int(ow), "height": int(oh), "pixels": "gray" if gray else "rgb",
            "estimated_bytes": int(max(1, round(est))), "method": method,
            "preview_url": f"/api/preview.jpg?rev={self.preview_rev}&t={int(time.time() * 1000)}",
            "note": "预计大小由当前预览试编码并按像素数推算，实际以写出文件为准",
        }

    def export_estimate(self, fmt: str = "jpg", bits: int = 8, quality: int = 98,
                        ids: Any = None) -> dict[str, Any]:
        """批量导出前的预计大小与当前预览。"""
        f, b, actual_bits, q = self._norm_export_opts(fmt, bits, quality)
        targets = list(self.library)
        if isinstance(ids, list) and ids:
            wanted = {str(x) for x in ids}
            targets = [e for e in targets if e["id"] in wanted]
        if not targets:
            if self.doc is not None and self.settings_list is not None:
                targets = []
                preview = self.export_preview(f, b, q)
                return {"ok": True, "count": 1, "format": f, "bits": actual_bits, "quality": q if f == "jpg" else None,
                        "estimated_bytes": preview["estimated_bytes"], "preview_url": preview["preview_url"],
                        "width": preview["width"], "height": preview["height"]}
            raise ApiError("图库为空，无法估算导出大小", 409)
        active_entry = self._find_entry(self.active_id)
        corr = S.current_setting(self.settings_list).get("ImageCorrection") if self.settings_list else {}
        active_gray = S.mode(corr or {}) in (2, 3, 5)
        total = 0.0
        bpp_cache: dict[bool, float] = {}
        for entry in targets:
            ow, oh, gray = self._entry_output_dims(entry)
            channels = 1 if gray else 3
            if f == "tif":
                total += ow * oh * channels * (actual_bits // 8) + 8 + 4096 + (0 if gray else 3144)
            else:
                # 预览试编码只做一次（按灰度/彩色），批量很大时避免每张重复编码
                if gray not in bpp_cache:
                    bpp_cache[gray] = self._preview_bpp(f, actual_bits, q, gray)
                bpp = bpp_cache[gray]
                if f == "jpg":
                    total += bpp * ow * oh * 1.08 + 2048
                else:
                    total += bpp * ow * oh * (1.92 if actual_bits == 16 else 1.0) + 1024
        aw = int((active_entry or {}).get("width") or (self.file_info or {}).get("width") or self.preview_size[0] or 1)
        ah = int((active_entry or {}).get("height") or (self.file_info or {}).get("height") or self.preview_size[1] or 1)
        if active_entry is not None:
            aw, ah, _ = self._entry_output_dims(active_entry)
        elif self.settings_list is not None:
            aw, ah = edits.effective_size(aw, ah, self.settings_list)
        return {
            "ok": True, "count": len(targets), "format": f, "bits": actual_bits,
            "quality": q if f == "jpg" else None,
            "estimated_bytes": int(max(1, round(total))),
            "preview_url": f"/api/preview.jpg?rev={self.preview_rev}&t={int(time.time() * 1000)}" if self.preview_jpeg else "",
            "width": int(aw), "height": int(ah),
            "note": "预计总大小按当前照片预览试编码外推到各张像素数，实际以写出文件为准",
        }

    def export_image(self, fmt: str = "tif", bits: int = 8, quality: int = 98,
                     path: str | None = None, overwrite: bool = False) -> dict[str, Any]:
        if self.doc is None or self.path is None:
            raise ApiError("尚未打开任何照片", 409)
        fmt = (fmt or "tif").lower().strip()
        aliases = {"tiff": "tif", "jpeg": "jpg"}
        fmt = aliases.get(fmt, fmt)
        if fmt not in ("tif", "jpg", "png"):
            raise ApiError(f"不支持的导出格式：{fmt}", 400)
        try:
            bits = int(bits)
        except Exception:
            raise ApiError("位深必须是 8 或 16", 400)
        if bits not in (8, 16):
            raise ApiError("位深必须是 8 或 16", 400)
        try:
            quality = max(1, min(100, int(quality if quality is not None else 98)))
        except Exception:
            quality = 98
        actual_bits = 16 if (fmt in ("tif", "png") and bits == 16) else 8
        note = None
        if fmt == "jpg" and bits == 16:
            note = "JPEG 导出始终为 8-bit（16-bit 请选择 TIFF 或 PNG）"
        elif fmt == "png" and bits == 16:
            note = "PNG 16-bit 为每通道 16-bit 无损输出（sRGB ICC，文件较大）"
        t0 = time.time()
        corr, desc = self._current()
        desc = copy.deepcopy(desc)
        desc["Resolution"] = int(round(self.file_info.get("dpi") or 300))
        mirror = bool(desc.get("Mirror", False))
        raw_full = self.ensure_raw_full()
        density_used = density.is_enabled(corr)
        if density_used:
            cfg_out = density.safe_density(corr.get("DensityCorrection"))
            out_space = str(cfg_out.get("OutputSpace") or "sRGB")
            packed = density.pack_density(raw_full, corr, actual_bits, self.raw_max)
            if mirror:
                packed = packed[:, ::-1] if packed.ndim == 2 else packed[:, ::-1, :]
            packed = edits.apply_all(packed, self.settings_list, mask_loader=self._load_ai_delta)
            gray = packed.ndim == 2
            icc = srgb_icc() if (out_space == "sRGB" and not gray) else b""
            if out_space == "sRGB":
                pass
            elif out_space == "Rec709":
                extra = "输出空间：Rec.709 Gamma 2.4（未嵌入 ICC，按 Rec.709 显示）"
                note = f"{note}；{extra}" if note else extra
            else:
                extra = f"输出空间：{density.OUTPUT_SPACE_NAMES.get(out_space, out_space)}；这是 Log/Cineon 中间片，未嵌入显示 ICC，请在后期软件套 LUT / 转换"
                note = f"{note}；{extra}" if note else extra
        else:
            out_space = "legacy"
            dev = pipeline.develop(self._legacy_raw(raw_full), corr, mirror=mirror)
            packed = pipeline.pack_output(dev, corr, actual_bits)
            packed = edits.apply_all(packed, self.settings_list, mask_loader=self._load_ai_delta)
            icc = srgb_icc()
            gray = packed.ndim == 2
        suffix = "." + ("tif" if fmt == "tif" else fmt)
        default_name = f"{self.path.stem}_developed{suffix}"
        out_path = self._output_path(path, default_name, suffix,
                                     (".tif", ".tiff", ".jpg", ".jpeg", ".png"), bool(overwrite))
        dpi = float(self.file_info.get("dpi") or 300.0)
        h, w = packed.shape[:2]
        if fmt == "tif":
            size = tiffio.write_tiff(out_path, packed, bits=actual_bits, software=SOFTWARE,
                                     dpi=dpi, icc_profile=(None if gray else icc))
        elif fmt == "png" and actual_bits == 16:
            size = pngio.write_png16(out_path, packed, dpi=dpi,
                                     icc_profile=(None if gray else icc))
        else:
            from PIL import Image

            if gray:
                im = Image.fromarray(np.clip(packed, 0, 255).astype(np.uint8), "L")
            else:
                im = Image.fromarray(np.clip(packed, 0, 255).astype(np.uint8), "RGB")
            save_kw: dict[str, Any] = {"dpi": (max(1.0, dpi), max(1.0, dpi))}
            if not gray and icc:
                save_kw["icc_profile"] = icc
            subsampling = 0 if quality >= 95 else (1 if quality >= 90 else 2)
            if fmt == "jpg":
                save_kw.update({"quality": quality, "optimize": True, "subsampling": subsampling})
                im.save(out_path, format="JPEG", **save_kw)
            else:
                save_kw.update({"compress_level": 6})
                im.save(out_path, format="PNG", **save_kw)
            size = out_path.stat().st_size
        result = {
            "ok": True, "path": str(out_path), "name": out_path.name, "format": fmt,
            "bits": actual_bits, "requested_bits": bits, "width": int(w), "height": int(h),
            "size": int(size), "pixels": "gray" if gray else "rgb", "dpi": round(dpi, 2),
            "elapsed_ms": round((time.time() - t0) * 1000.0, 1), "note": note,
            "icc": bool(icc) and not gray, "quality": quality if fmt == "jpg" else None,
            "subsampling": ("4:4:4" if quality >= 95 else ("4:2:2" if quality >= 90 else "4:2:0"))
            if fmt == "jpg" else None,
            "pipeline": "density" if density_used else "legacy",
            "output_space": out_space,
        }
        self.last_export = result
        if self.active_id:
            entry = self._find_entry(self.active_id)
            if entry is not None and not entry.get("exported"):
                entry["exported"] = True
                self._save_library(force=True)
        return result

    def save_3f(self, path: str | None = None, overwrite: bool = False) -> dict[str, Any]:
        if self.doc is None or self.path is None or self.settings_list is None:
            raise ApiError("尚未打开任何照片", 409)
        if getattr(self.doc, "is_external_tiff", False):
            raise ApiError("TIFF 输入不能另存为 3F；请使用“导出”生成 TIFF/JPEG/PNG", 400)
        raw_full = self.ensure_raw_full()
        sl = copy.deepcopy(self.settings_list)
        ix = int(sl.get("CurrentIx", 0) or 0)
        setting = S.current_setting(sl)
        setting["Modified"] = S.date_dict()
        desc = setting.setdefault("ImageDescription", S.default_description())
        desc["Resolution"] = int(round(self.file_info.get("dpi") or desc.get("Resolution") or 300))
        meta = dict(sl.get("FCReborn") or {})
        old_meta = (self.file_info or {}).get("metadata") or {}
        merged = dict(old_meta)
        merged.update(meta)
        merged.update({"EditedBy": SOFTWARE, "SavedAt": time.strftime("%Y-%m-%d %H:%M:%S"),
                       "Software": SOFTWARE})
        sl["FCReborn"] = merged
        default_name = f"{self.path.stem}_edit.fff"
        out_path = self._output_path(path, default_name, ".fff", (".fff", ".3f", ".tif"), bool(overwrite))
        # 保留 .fff 扩展名（3F 扩展名约定）
        if out_path.suffix.lower() not in (".fff",):
            out_path = out_path.with_suffix(".fff")
            if out_path.exists() and not overwrite:
                out_path = self._unique_path(out_path)
        t0 = time.time()
        try:
            info = write_3f(out_path, raw_full, sl, source=self.doc.source, iptc=self.doc.iptc,
                            order=self.doc.order, metadata=merged, thumbnail_side=300)
        except Exception as exc:
            raise ApiError(f"保存 3F 失败：{type(exc).__name__}: {exc}", 500)
        elapsed = round((time.time() - t0) * 1000.0, 1)
        saved = {"ok": True, "path": str(out_path), "name": out_path.name, "size": info["size"],
                 "width": info["width"], "height": info["height"], "elapsed_ms": elapsed,
                 "xml_len": info["xml_len"], "binary_len": info["binary_len"]}
        self.open_path(out_path)
        st = self.state()
        st["saved"] = saved
        return st

    # ------------------------------------------------------------------
    # 模拟扫描 / 固件 / 实机
    # ------------------------------------------------------------------
    def scan_simulate(self, frame_code: Any, subframe: Any = 1, dpi: Any = 950,
                      scene: str = "demo") -> dict[str, Any]:
        try:
            code = int(str(frame_code), 0) if isinstance(frame_code, str) else int(frame_code)
            sub = int(subframe or 1)
            dpi_i = int(round(float(dpi or 950)))
        except Exception:
            raise ApiError("扫描参数无效（frame_code / subframe / dpi）", 400)
        frame = H.get_frame(code, sub)
        if frame is None:
            raise ApiError(f"未知片夹代码/画幅：0x{code:04x} sub {sub}", 400)
        if not (300 <= dpi_i <= 8000):
            raise ApiError("模拟扫描 DPI 需在 300–8000 之间", 400)
        scene_key = (scene or "demo").strip().lower()
        scene_path: Path | None = None
        scene_array = None
        if scene_key in ("demo", "sample", "photo"):
            p = self.assets_dir / DEMO.DEMO_SCENE
            scene_path = p if p.exists() else None
        elif scene_key in ("procedural", "dusk", "fallback"):
            scene_array = SC.procedural_scene(1280, 960)
        elif scene_key in ("chart", "test"):
            scene_array = _test_chart_scene()
        else:
            cand = Path(scene).expanduser()
            if not cand.is_absolute():
                cand = self.root / cand
            if cand.exists() and cand.is_file():
                scene_path = cand
            else:
                raise ApiError(f"未知场景：{scene}（可选 demo / procedural / chart 或本地图片路径）", 400)
        key = f"{frame.code:04x}:{frame.sub}"
        out_name = f"sim_{frame.key.replace(':', '_')}_{dpi_i}.fff"
        out_path = self._unique_path(self.out_dir / out_name)
        try:
            result = SC.simulate_scan(scene_path, key, dpi_i, out_path,
                                      firmware_dir=None, scene_array=scene_array, seed=None)
        except Exception as exc:
            raise ApiError(f"模拟扫描失败：{type(exc).__name__}: {exc}", 500)
        self.scan_log = result.get("log", [])
        self.last_scan_summary = {k: v for k, v in result.items() if k not in ("log", "write")}
        self.firmware_report = self.firmware_report or self._load_firmware(None)
        self.open_path(out_path, preserve_scan_log=True)
        st = self.state()
        st["scan"] = result
        return st

    def firmware_scan(self, directory: str | None = None) -> dict[str, Any]:
        rep = self._load_firmware(directory if directory else None)
        return rep

    def hardware_probe(self) -> dict[str, Any]:
        layout = WS.struct_layout()
        base = {"supported": WS.platform_supported(), "layout": layout,
                "ioctl": f"0x{WS.IOCTL_SCSISCAN_CMD:08X}"}
        if not WS.platform_supported():
            return {**base, "ok": False, "scanners": [],
                    "message": "scsiscan 实机传输仅支持 Windows"}
        try:
            scanners = WS.enumerate_scanners(8)
        except Exception as exc:
            return {**base, "ok": False, "scanners": [], "message": f"{type(exc).__name__}: {exc}"}
        return {**base, "ok": True, "scanners": scanners, "searched": r"\\.\Scanner0 … Scanner7",
                "message": ("发现扫描仪" if scanners else
                            "未发现 SCSI 扫描仪驱动设备（未安装 scsiscan.sys 或未连接 848）")}

    # ------------------------------------------------------------------
    # 状态
    # ------------------------------------------------------------------
    def state(self) -> dict[str, Any]:
        corr = None
        active = None
        if self.settings_list is not None:
            corr = S.current_setting(self.settings_list).get("ImageCorrection") or {}
            active = S.preset_for_correction(corr)
        hist_pub = self._history_public()
        active_entry = self._find_entry(self.active_id)
        snaps_pub = [{"id": s.get("id"), "name": s.get("name"), "created": s.get("created")}
                     for s in ((active_entry or {}).get("snapshots") or []) if isinstance(s, dict)]
        flex_pub = edits.summary(self.settings_list) if self.settings_list is not None else {
            "geometry": geometry.normalize_geometry({}),
            "heal": {"enabled": True, "count": 0}, "has_geometry": False}
        fw = int((self.file_info or {}).get("width") or self.preview_size[0] or 0)
        fh = int((self.file_info or {}).get("height") or self.preview_size[1] or 0)
        eff = list(edits.effective_size(fw, fh, self.settings_list)) if (fw > 0 and fh > 0 and self.settings_list is not None) else list(self.preview_size)
        active_virtual = bool((active_entry or {}).get("virtual_copy"))
        active_root = str((active_entry or {}).get("root_id") or self.active_id or "")
        return {
            "app": {
                "name": APP_NAME, "version": __version__, "title": APP_TITLE,
                "python": platform.python_version(), "platform": platform.platform(),
                "software": SOFTWARE,
            },
            "file": self.file_info,
            "has_file": self.doc is not None,
            "library": self._library_public(),
            "active_id": self.active_id,
            "theme_mode": self.theme_mode,
            "ui_language": self.ui_language,
            "system_dark": system_prefers_dark(),
            "library_count": len(self.library),
            "library_dir": str(self.library_dir),
            "settings": self.settings_list,
            "presets": [{"id": p["id"], "name": p["name"], "subtitle": p["subtitle"],
                         "key": p["key"]} for p in S.PRESETS],
            "active_preset": active,
            "preview_rev": self.preview_rev,
            "has_raw_preview": bool(self.raw_preview_jpeg),
            "preview_size": list(self.preview_size),
            "histogram": self.last_hist,
            "stats": self.last_stats,
            "density": self.last_density or {"enabled": False},
            "density_rolls": density.load_rolls(self.root),
            "density_constants": {"black": 95, "grey18": 470, "white": 685, "max": 1023},
            "history_entries": hist_pub["entries"],
            "history_index": hist_pub["index"],
            "can_undo": hist_pub["can_undo"],
            "can_redo": hist_pub["can_redo"],
            "snapshots": snaps_pub,
            "roll_presets": [rollmods.roll_public(r) for r in rollmods.load_roll_presets(self.root)],
            "flex_edit": flex_pub,
            "effective_size": eff,
            "active_virtual": active_virtual,
            "active_root_id": active_root,
            "develop_ms": self.last_develop_ms,
            "recent": self.recent,
            "firmware": self.firmware_report,
            "frames": H.sim_frames(),
            "out_dir": str(self.out_dir),
            "examples": self._examples_list(),
            "scan_log": self.scan_log,
            "scan_summary": self.last_scan_summary,
            "last_export": self.last_export,
            "startup_error": self.startup_error,
            "project_root": str(self.root),
            "ai_dust": self.ai_dust_status(),
        }


def _test_chart_scene(width: int = 1280, height: int = 960) -> np.ndarray:
    """测试色卡：灰阶 + 色块，用于观察显影/自动色阶。"""
    img = np.full((height, width, 3), 0.12, dtype=np.float32)
    blocks = [
        (0.85, 0.10, 0.10), (0.10, 0.75, 0.15), (0.10, 0.20, 0.85), (0.90, 0.80, 0.10),
        (0.85, 0.20, 0.75), (0.10, 0.75, 0.80), (0.85, 0.45, 0.10), (0.55, 0.35, 0.22),
    ]
    n = len(blocks)
    bw = width // (n + 1)
    y0, y1 = int(height * 0.12), int(height * 0.55)
    for i, col in enumerate(blocks):
        img[y0:y1, bw // 2 + i * bw: bw // 2 + (i + 1) * bw - 8] = np.array(col, dtype=np.float32)
    steps = 11
    sy0, sy1 = int(height * 0.62), int(height * 0.86)
    for i in range(steps):
        v = i / (steps - 1)
        v = v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
        x0 = bw // 2 + i * (width - bw) // steps
        x1 = bw // 2 + (i + 1) * (width - bw) // steps - 6
        img[sy0:sy1, x0:x1] = np.array([v, v, v], dtype=np.float32)
    return img


# ---------------------------------------------------------------------------
# HTTP 处理器
# ---------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    server_version = f"FlexColorReborn/{__version__}"
    protocol_version = "HTTP/1.1"

    @property
    def state(self) -> AppState:
        return self.server.state  # type: ignore[attr-defined]

    def log_message(self, fmt: str, *args: Any) -> None:
        if getattr(self.server, "verbose", False):
            sys.stderr.write("[%s] %s\n" % (self.log_date_time_string(), fmt % args))

    # -- 响应工具 ---------------------------------------------------------
    def _send(self, status: int, body: bytes, ctype: str, extra: dict[str, str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if extra:
            for k, v in extra.items():
                self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, obj: Any, status: int = 200) -> None:
        body = json.dumps(obj, ensure_ascii=False, default=_json_default).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8")

    def _error(self, status: int, message: str, detail: Any = None) -> None:
        payload: dict[str, Any] = {"error": message}
        if detail is not None:
            payload["detail"] = detail
        self._json(payload, status)

    def _read_json(self) -> dict[str, Any]:
        try:
            length = int(self.headers.get("Content-Length", "0") or "0")
        except ValueError:
            length = 0
        if length > MAX_BODY:
            raise ApiError("请求体过大", 413)
        raw = self.rfile.read(length) if length > 0 else b""
        if not raw:
            return {}
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception as exc:
            raise ApiError(f"JSON 解析失败：{exc}", 400)
        if not isinstance(data, dict):
            raise ApiError("请求体必须是 JSON 对象", 400)
        return data

    # -- 路由 -------------------------------------------------------------
    def do_HEAD(self) -> None:
        self.do_GET()

    def do_GET(self) -> None:
        try:
            parsed = urllib.parse.urlparse(self.path)
            path = urllib.parse.unquote(parsed.path)
            # 进度快照读取不加锁：批量任务执行期间仍可被前端轮询
            if path == "/api/progress":
                self._json(self.state.batch_progress or {"running": False})
                return
            with self.state.lock:
                self._route_get(path, parsed)
        except ApiError as exc:
            self._error(exc.status, exc.message, exc.detail)
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            self._error(500, f"服务器内部错误：{type(exc).__name__}: {exc}")

    def _route_get(self, path: str, parsed: Any) -> None:
        st = self.state
        if path in ("/", "/index.html"):
            self._serve_static("index.html")
        elif path.startswith("/static/"):
            rel = path[len("/static/"):]
            self._serve_static(rel)
        elif path == "/api/state":
            self._json(st.state())
        elif path == "/api/dust/ai/status":
            self._json(st.ai_dust_status())
        elif path == "/api/system-theme":
            self._json({"system_dark": system_prefers_dark()})
        elif path == "/api/preview.jpg":
            if not st.preview_jpeg:
                raise ApiError("没有预览图", 404)
            self._send(200, st.preview_jpeg, "image/jpeg")
        elif path == "/api/raw_preview.jpg":
            payload = st.raw_preview_geom_jpeg or st.raw_preview_jpeg
            if not payload:
                raise ApiError("没有原片预览", 404)
            self._send(200, payload, "image/jpeg")
        elif path.startswith("/api/library/thumb/"):
            item_id = path[len("/api/library/thumb/"):].strip("/")
            data = st.library_thumb_bytes(item_id)
            if not data:
                raise ApiError("该照片暂无缩略图", 404)
            self._send(200, data, "image/jpeg")
        elif path == "/api/holders":
            self._json(H.holder_table() | {"sim_frames": H.sim_frames()})
        elif path == "/api/presets":
            self._json({"presets": [{"id": p["id"], "name": p["name"], "subtitle": p["subtitle"]}
                                    for p in S.PRESETS]})
        elif path == "/favicon.ico":
            ico = WEB_DIR / "favicon.ico"
            if ico.is_file():
                self._send(200, ico.read_bytes(), "image/x-icon")
            else:
                self._send(204, b"", "image/x-icon")
        else:
            raise ApiError(f"未找到：{path}", 404)

    def _serve_static(self, rel: str) -> None:
        rel = rel.replace("\\", "/").lstrip("/")
        if ".." in rel.split("/") or rel.startswith("."):
            raise ApiError("非法路径", 400)
        base = WEB_DIR.resolve()
        target = (base / rel).resolve()
        try:
            target.relative_to(base)
        except ValueError:
            raise ApiError("非法路径", 400)
        if not target.is_file():
            raise ApiError(f"静态资源不存在：{rel}", 404)
        ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if target.suffix == ".js":
            ctype = "application/javascript; charset=utf-8"
        elif target.suffix == ".css":
            ctype = "text/css; charset=utf-8"
        elif target.suffix == ".html":
            ctype = "text/html; charset=utf-8"
        elif target.suffix == ".svg":
            ctype = "image/svg+xml"
        elif target.suffix in (".woff2", ".woff", ".ttf"):
            ctype = "font/" + target.suffix[1:]
        data = target.read_bytes()
        if rel == "index.html":
            data = data.decode("utf-8").replace("{{APP_VERSION}}", __version__).encode("utf-8")
        self._send(200, data, ctype)

    def do_POST(self) -> None:
        try:
            parsed = urllib.parse.urlparse(self.path)
            path = urllib.parse.unquote(parsed.path)
            # 原生文件对话框：不在持锁期间阻塞
            if path in ("/api/pick-file", "/api/pick-files"):
                body = self._read_json()
                st = self.state
                initial = str(st.path.parent) if st.path else None
                try:
                    picked = dialogs.pick_open_files(
                        title=str(body.get("title") or "导入照片（可多选）"),
                        initial_dir=body.get("initial_dir") or initial,
                        multiple=bool(body.get("multiple", True)))
                except Exception as exc:  # noqa: BLE001
                    raise ApiError(f"无法打开系统文件对话框：{type(exc).__name__}: {exc}", 500)
                if path == "/api/pick-file":
                    first = picked[0] if picked else None
                    self._json({"path": first, "paths": picked, "cancelled": first is None})
                else:
                    self._json({"paths": picked, "cancelled": not picked})
                return
            if path == "/api/pick-folder":
                body = self._read_json()
                st = self.state
                initial = body.get("initial_dir") or (str(st.out_dir) if st.out_dir.is_dir() else None)
                try:
                    picked = dialogs.pick_directory(
                        title=str(body.get("title") or "选择文件夹"), initial_dir=initial)
                except Exception as exc:  # noqa: BLE001
                    raise ApiError(f"无法打开系统文件夹对话框：{type(exc).__name__}: {exc}", 500)
                self._json({"path": picked, "cancelled": picked is None})
                return
            # 浏览器上传 / 拖放：流式落盘，不读入 JSON/内存
            if path == "/api/upload":
                self._handle_upload(parsed)
                return
            body = self._read_json()
            with self.state.lock:
                self._route_post(path, body)
        except ApiError as exc:
            self._error(exc.status, exc.message, exc.detail)
        except FcrError as exc:
            self._error(400, str(exc))
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            self._error(500, f"服务器内部错误：{type(exc).__name__}: {exc}")

    def _handle_upload(self, parsed: Any) -> None:
        qs = urllib.parse.parse_qs(parsed.query)
        name = (qs.get("name") or ["upload.fff"])[0]
        try:
            length = int(self.headers.get("Content-Length", "0") or "0")
        except ValueError:
            length = 0
        if length <= 0:
            raise ApiError("上传请求缺少有效的 Content-Length", 400)
        with self.state.lock:
            st = self.state.import_stream(name, self.rfile, length)
        self._json(st)

    def _route_post(self, path: str, body: dict[str, Any]) -> None:
        st = self.state
        if path == "/api/theme":
            self._json(st.set_theme_mode(str(body.get("mode", ""))))
        elif path == "/api/language":
            self._json(st.set_ui_language(str(body.get("language") or body.get("lang") or body.get("ui_language") or "")))
        elif path == "/api/open":
            target = body.get("path") or ""
            self._json(st.open_path(target))
        elif path == "/api/develop":
            if "settings" not in body:
                raise ApiError("缺少 settings", 400)
            self._json(st.develop(body.get("settings"), body.get("label")))
        elif path == "/api/fx/update":
            self._json(st.fx_update(body.get("effects"), str(body.get("label") or "调整效果")))
        elif path == "/api/fx/reset":
            self._json(st.fx_reset())
        elif path == "/api/crop/auto":
            self._json(st.crop_auto())
        elif path == "/api/dust/detect":
            self._json(st.dust_detect(body.get("sensitivity", 50), str(body.get("mode") or "both")))
        elif path == "/api/dust/clear":
            self._json(st.dust_clear())
        elif path == "/api/dust/ai/install":
            self._json(st.dust_ai_install(force=bool(body.get("force", False))))
        elif path == "/api/dust/ai/update":
            self._json(st.dust_ai_update())
        elif path == "/api/dust/ai/check-update":
            self._json(st.dust_ai_check_update(force=bool(body.get("force", True))))
        elif path == "/api/dust/ai/detect":
            self._json(st.dust_ai_detect(body.get("sensitivity", 1.0),
                                         body.get("mode", "auto"),
                                         body.get("categories")))
        elif path == "/api/dust/ai/clear":
            self._json(st.dust_ai_clear())
        elif path == "/api/preset":
            self._json(st.apply_preset(str(body.get("id", ""))))
        elif path == "/api/auto-levels":
            self._json(st.auto_levels(_arg_float(body.get("low_pct"), "low_pct", 0.5),
                                      _arg_float(body.get("high_pct"), "high_pct", 99.5)))
        elif path == "/api/density/enable":
            self._json(st.density_enable(bool(body.get("enabled", True))))
        elif path == "/api/density/auto":
            self._json(st.density_auto())
        elif path == "/api/density/reset":
            self._json(st.density_reset())
        elif path == "/api/density/sample":
            self._json(st.density_sample(str(body.get("kind", "base")),
                                         _arg_float(body.get("x"), "x", 0.5),
                                         _arg_float(body.get("y"), "y", 0.5),
                                         live=bool(body.get("live", False))))
        elif path == "/api/density/gray/clear":
            self._json(st.density_clear_gray())
        elif path == "/api/density/roll/save":
            self._json(st.density_save_roll(str(body.get("name", ""))))
        elif path == "/api/density/roll/apply":
            self._json(st.density_apply_roll(str(body.get("id", ""))))
        elif path == "/api/density/roll/delete":
            self._json(st.density_delete_roll(str(body.get("id", ""))))
        elif path == "/api/history/undo":
            self._json(st.history_undo())
        elif path == "/api/history/redo":
            self._json(st.history_redo())
        elif path == "/api/history/jump":
            self._json(st.history_jump(body.get("index")))
        elif path == "/api/snapshots/save":
            self._json(st.snapshot_save(body.get("name")))
        elif path == "/api/snapshots/apply":
            self._json(st.snapshot_apply(body.get("id")))
        elif path == "/api/snapshots/delete":
            self._json(st.snapshot_delete(body.get("id")))
        elif path == "/api/crop/apply":
            self._json(st.crop_apply(body))
        elif path == "/api/crop/reset":
            self._json(st.crop_reset())
        elif path == "/api/retouch/add":
            self._json(st.retouch_add(body.get("stroke")))
        elif path == "/api/retouch/clear":
            self._json(st.retouch_clear(str(body.get("mode") or "last")))
        elif path == "/api/retouch/toggle":
            self._json(st.retouch_toggle(bool(body.get("enabled", True))))
        elif path == "/api/rolls/save":
            self._json(st.rolls_save_current(body.get("name")))
        elif path == "/api/rolls/apply":
            self._json(st.rolls_apply(body.get("id"), str(body.get("scope") or "current"), body.get("ids")))
        elif path == "/api/rolls/delete":
            self._json(st.rolls_delete(body.get("id")))
        elif path == "/api/export/preview":
            self._json(st.export_preview(fmt=str(body.get("format", "jpg")),
                                         bits=body.get("bits", 8),
                                         quality=body.get("quality", 98)))
        elif path == "/api/export/estimate":
            self._json(st.export_estimate(fmt=str(body.get("format", "jpg")),
                                          bits=body.get("bits", 8),
                                          quality=body.get("quality", 98),
                                          ids=body.get("ids")))
        elif path == "/api/reset":
            self._json(st.reset_settings())
        elif path == "/api/export":
            with self.state.lock:
                res = st.export_image(fmt=str(body.get("format", "tif")),
                                      bits=_arg_int(body.get("bits") or 8, "bits", 8),
                                      quality=_arg_int(body.get("quality") if body.get("quality") is not None else 98,
                                                       "quality", 98),
                                      path=body.get("path"),
                                      overwrite=bool(body.get("overwrite", False)))
            self._json({"ok": True, "result": res})
        elif path == "/api/reveal":
            self._json(st.reveal_path(body.get("path"), select_file=bool(body.get("select_file", False))))
        elif path == "/api/library/add":
            paths = body.get("paths")
            if paths is None:
                paths = [body.get("path") or body.get("folder") or ""]
            self._json(st.add_paths(paths, select_first=bool(body.get("select_first", True))))
        elif path == "/api/library/switch":
            self._json(st.switch_library_item(str(body.get("id", ""))))
        elif path == "/api/library/virtual-copy":
            self._json(st.create_virtual_copy(body.get("id") or None))
        elif path == "/api/library/remove":
            self._json(st.remove_library_item(str(body.get("id", ""))))
        elif path == "/api/library/clear":
            self._json(st.clear_library())
        elif path == "/api/library/move":
            self._json(st.move_library_item(str(body.get("id", "")),
                                            _arg_int(body.get("direction") or 0, "direction", 0)))
        elif path == "/api/library/mark":
            self._json(st.mark_library_item(
                str(body.get("id", "")),
                rating=body.get("rating") if "rating" in body else None,
                flag=body.get("flag") if "flag" in body else None,
                color_label=(body.get("color_label") if "color_label" in body else None)))
        elif path == "/api/library/auto":
            self._json(st.batch_auto(body.get("ids")))
        elif path == "/api/library/export":
            self._json(st.batch_export(fmt=str(body.get("format", "jpg")),
                                       bits=_arg_int(body.get("bits") or 8, "bits", 8),
                                       quality=body.get("quality", 98),
                                       out_dir=body.get("dir") or body.get("out_dir"),
                                       ids=body.get("ids")))
        elif path == "/api/save3f":
            self._json(st.save_3f(path=body.get("path"), overwrite=bool(body.get("overwrite", False))))
        elif path == "/api/scan/simulate":
            self._json(st.scan_simulate(body.get("frame_code", 0x760A), body.get("subframe", 2),
                                        body.get("dpi", 950), str(body.get("scene", "demo"))))
        elif path == "/api/firmware/scan":
            self._json(st.firmware_scan(body.get("dir")))
        elif path == "/api/hardware/probe":
            self._json(st.hardware_probe())
        else:
            raise ApiError(f"未找到接口：{path}", 404)


class RebornHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, addr: tuple[str, int], state: AppState, verbose: bool = False):
        super().__init__(addr, Handler)
        self.state = state
        self.verbose = verbose


def create_server(host: str = "127.0.0.1", port: int = 8765,
                  project_root: str | Path | None = None, open_demo: bool = True,
                  verbose: bool = False) -> RebornHTTPServer:
    state = AppState(project_root)
    if open_demo:
        state.open_startup()
    httpd = RebornHTTPServer((host, int(port)), state, verbose=verbose)
    return httpd


def server_url(httpd: RebornHTTPServer, host: str | None = None) -> str:
    h, p = httpd.server_address[0], httpd.server_address[1]
    if host:
        h = host
    if h in ("0.0.0.0", "::", ""):
        h = "127.0.0.1"
    return f"http://{h}:{p}/"


def serve(host: str = "127.0.0.1", port: int = 8765, open_browser: bool = True,
          project_root: str | Path | None = None, verbose: bool = False) -> None:
    """启动本地工作台并阻塞，直到 Ctrl+C。"""
    httpd = None
    last_err: Exception | None = None
    chosen_port = int(port)
    for attempt in range(20):
        try:
            httpd = create_server(host, chosen_port, project_root=project_root,
                                  open_demo=True, verbose=verbose)
            break
        except OSError as exc:
            last_err = exc
            if chosen_port == 0:
                raise
            chosen_port += 1
    if httpd is None:
        raise RuntimeError(f"无法绑定端口：{last_err}")
    url = server_url(httpd)
    print("=" * 64)
    print(f"  FlexColor Reborn {__version__} · 本地工作台")
    print(f"  界面：{url}")
    print(f"  固件：{(httpd.state.firmware_report or {}).get('dir') or '未找到（模拟扫描仍可用）'}")
    print(f"  退出：Ctrl+C（或关闭本窗口）")
    print("=" * 64, flush=True)
    if open_browser:
        def _open() -> None:
            time.sleep(0.5)
            try:
                webbrowser.open(url)
            except Exception:
                pass
        threading.Thread(target=_open, daemon=True).start()
    try:
        httpd.serve_forever(poll_interval=0.3)
    except KeyboardInterrupt:
        print("\n已停止。")
    finally:
        st = httpd.state
        if st.doc is not None:
            try:
                st.doc.close()
            except Exception:
                pass
        httpd.server_close()
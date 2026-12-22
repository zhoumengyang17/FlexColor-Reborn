"""AI 强力除尘（可选组件：PURE Neg + film-dust + OpenRevelare 跨平台运行时）。

设计要点
--------
* 组件按需下载到 ``<project_root>/components/pureneg-...``，不随主程序打包；
  首次安装约 86 MB（Windows ONNX / macOS CoreML / Linux ONNX + Node 24）。
* 检测阶段使用 PURE Neg 的 MIT 引擎（内含 film-dust 检测与修补器）以及
  FibreNet 纤维概率图；Windows/Linux 通过 OpenRevelare 的 ``pureneg-model-host``
  （ONNX / DirectML，失败时自动 CPU）推理，macOS 通过 ``image-codec``（CoreML）。
* 结果不存整张修好的图，而是保存稀疏像素修补增量 + 预览分辨率增量，
  实时刻度调整、裁剪、导出都可以在同一非破坏管线上复用，预览与导出一致。
"""
from __future__ import annotations

import atexit
import hashlib
import json
import os
import platform
import queue
import re
import secrets
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import zipfile
from collections import deque
from pathlib import Path
from typing import Any, Callable

import numpy as np

RELEASE = "pureneg-cbcc9fc825ba-v1"
REVISION = "cbcc9fc825ba9aaf12304c7e9524643995faf4dd"
NODE_VERSION = "v24.14.1"
MANIFEST_SIZE = 939
MANIFEST_SHA = "5f5e95295a0f8a6c5b45a6bba5b8bdf6e2fcd295144dba8ff5ab2d561ed9e47e"

GH_REPO = "Toshihiko-Lin/openrevelare-models"
GH_API_RELEASES = f"https://api.github.com/repos/{GH_REPO}/releases"
GITEE_API_RELEASES = f"https://gitee.com/api/v5/repos/{GH_REPO}/releases"
GH_BASE = f"https://github.com/{GH_REPO}/releases/download/{RELEASE}/"
GITEE_BASE = f"https://gitee.com/{GH_REPO}/releases/download/{RELEASE}/"
RELEASE_TAG_RE = re.compile(r"^pureneg-([0-9a-fA-F]{7,40})-v(\d+)$")
UPDATE_CHECK_TTL = 6 * 3600
AUTO_UPDATE_INTERVAL = 6 * 3600
UPDATE_CACHE_FILE = "update-check.json"

ENGINE_FILE = "engine-sources.zip"
ENGINE_SIZE = 2_499_591
ENGINE_SHA = "d98b36439a111089b12d6ac311b9d730df1469ced800d996e3582485fa0d57da"

PLATFORMS: dict[str, dict[str, Any]] = {
    "win-x64": {
        "runtime_key": "win-x64",
        "model_format": "onnx",
        "node_file": "node-v24.14.1-win-x64.zip",
        "node_size": 36_358_527,
        "node_sha": "6e50ce5498c0cebc20fd39ab3ff5df836ed2f8a31aa093cecad8497cff126d70",
        "node_kind": "zip",
        "node_exe": "node.exe",
        "host": "runtime/pureneg-model-host.exe",
    },
    "darwin-arm64": {
        "runtime_key": "osx-arm64",
        "model_format": "coreml",
        "node_file": "node-v24.14.1-darwin-arm64.tar.gz",
        "node_size": 51_193_489,
        "node_sha": "25495ff85bd89e2d8a24d88566d7e2f827c6b0d3d872b2cebf75371f93fcb1fe",
        "node_kind": "tar.gz",
        "node_exe": "node",
        "host": "runtime/image-codec",
    },
    "darwin-x64": {
        "runtime_key": "osx-x64",
        "model_format": "coreml",
        "node_file": "node-v24.14.1-darwin-x64.tar.gz",
        "node_size": 52_370_789,
        "node_sha": "2526230ad7d922be82d4fdb1e7ee1e84303e133e3b4b0ec4c2897ab31de0253d",
        "node_kind": "tar.gz",
        "node_exe": "node",
        "host": "runtime/image-codec",
    },
    "linux-x64": {
        "runtime_key": "linux-x64",
        "model_format": "onnx",
        "node_file": "node-v24.14.1-linux-x64.tar.gz",
        "node_size": 56_320_534,
        "node_sha": "ace9fa104992ed0829642629c46ca7bd7fd6e76278cb96c958c4b387d29658ea",
        "node_kind": "tar.gz",
        "node_exe": "node",
        "host": "runtime/pureneg-model-host",
    },
}

ProgressFn = Callable[[str, float, str], None]


class AiDustError(RuntimeError):
    """AI 除尘组件安装或推理失败。"""


def platform_key() -> str:
    machine = platform.machine().lower()
    arch = "arm64" if machine in ("arm64", "aarch64") else (
        "x64" if machine in ("amd64", "x86_64", "x64") else machine)
    if sys.platform.startswith("win"):
        return f"win-{arch}"
    if sys.platform == "darwin":
        return f"darwin-{arch}"
    if sys.platform.startswith("linux"):
        return f"linux-{arch}"
    return f"{sys.platform}-{arch}"


def platform_info() -> dict[str, Any]:
    pk = platform_key()
    spec = PLATFORMS.get(pk)
    return {
        "platform": pk,
        "supported": spec is not None,
        "model_format": (spec or {}).get("model_format", ""),
        "runtime": (spec or {}).get("model_format", ""),
        "release": RELEASE,
        "engine": "PURE Neg + film-dust",
        "model": "FibreNet",
    }


def _valid_component_name(name: str) -> bool:
    return bool(name) and name not in (".", "..") and re.fullmatch(r"[A-Za-z0-9._-]+", name) is not None


def _active_pointer(root: str | Path) -> Path:
    return Path(root) / "components" / f"pureneg-active-{platform_key()}.json"


def component_dir(root: str | Path) -> Path:
    base = Path(root) / "components"
    pointer = _active_pointer(root)
    if pointer.is_file():
        try:
            data = json.loads(pointer.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            data = {}
        name = str((data or {}).get("dir") or "")
        if _valid_component_name(name):
            comp = base / name
            if comp.is_dir():
                return comp
    # 兼容 4.8.9.1.13 及更早版本：没有 active 指针时按旧目录名或最新完整目录发现。
    legacy = base / f"pureneg-{REVISION[:12]}-{NODE_VERSION}-{platform_key()}"
    if legacy.is_dir():
        return legacy
    dirs = [d for d in base.glob(f"pureneg-*-{platform_key()}")
            if d.is_dir() and (d / "runtime-ready").is_file()]
    if dirs:
        dirs.sort(key=lambda d: d.stat().st_mtime, reverse=True)
        return dirs[0]
    return legacy


def _runtime_paths(comp: Path, spec: dict[str, Any]) -> list[Path]:
    paths = [
        comp / "installed",
        comp / "runtime-ready",
        comp / spec["node_exe"],
        comp / "src" / "cli.cjs",
        comp / "src" / "processor.cjs",
        comp / spec["host"],
        comp / "vendor" / "film-dust" / "native" / "build" / "filmdust.node",
    ]
    if spec["model_format"] == "coreml":
        paths.append(comp / "runtime" / "FibreNet.mlmodelc")
    else:
        paths.append(comp / "runtime" / "FibreNet.onnx")
    return paths


def is_installed(root: str | Path) -> bool:
    pk = platform_key()
    spec = PLATFORMS.get(pk)
    if spec is None:
        return False
    comp = component_dir(root)
    return all(p.exists() for p in _runtime_paths(comp, spec))


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _component_meta(comp: Path) -> dict[str, Any]:
    try:
        data = json.loads((comp / "component-meta.json").read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def read_provider(root: str | Path) -> str:
    return _read_text(component_dir(root) / "provider.txt")


def installed_release(root: str | Path) -> str:
    if not is_installed(root):
        return ""
    comp = component_dir(root)
    meta = _component_meta(comp)
    return str(meta.get("release") or _read_text(comp / "runtime-ready") or "")


def installed_revision(root: str | Path) -> str:
    if not is_installed(root):
        return ""
    comp = component_dir(root)
    meta = _component_meta(comp)
    return str(meta.get("revision") or _read_text(comp / "installed") or "")


def _update_cache_path(root: str | Path) -> Path:
    return Path(root) / "components" / UPDATE_CACHE_FILE


def _read_update_cache(root: str | Path) -> dict[str, Any]:
    try:
        data = json.loads(_update_cache_path(root).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _write_update_cache(root: str | Path, data: dict[str, Any]) -> None:
    folder = _update_cache_path(root).parent
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / f".{UPDATE_CACHE_FILE}.{os.getpid()}.{threading.get_ident()}.tmp"
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, _update_cache_path(root))


def _release_order(tag: str) -> tuple[int, str]:
    m = RELEASE_TAG_RE.match(str(tag or "").strip())
    if m:
        return (int(m.group(2)), m.group(1).lower())
    return (0, str(tag or ""))


def _is_newer_release(candidate: str, current: str) -> bool:
    if not candidate or not current or candidate == current:
        return False
    return _release_order(candidate) > _release_order(current)


def status(root: str | Path) -> dict[str, Any]:
    info = platform_info()
    installed = is_installed(root)
    comp = component_dir(root)
    current = installed_release(root) if installed else ""
    cache = _read_update_cache(root)
    latest_tag = str(cache.get("latest_tag") or "")
    info["installed"] = installed
    info["provider"] = read_provider(root) if installed else ""
    info["installed_release"] = current
    info["revision"] = installed_revision(root) if installed else ""
    info["node"] = str(_component_meta(comp).get("node") or "") if installed else ""
    info["latest_release"] = latest_tag
    info["update_available"] = bool(installed and latest_tag and _is_newer_release(latest_tag, current))
    info["update_checked_at"] = str(cache.get("checked_at") or "")
    info["last_check_error"] = str(cache.get("error") or "")
    info["update_source"] = str(cache.get("source") or "")
    return info


def _release_sources(tag: str) -> list[str]:
    override = os.environ.get("FCR_PURENEG_SOURCE_URL", "").strip()
    if override:
        return [override.rstrip("/") + "/"]
    return [
        f"https://gitee.com/{GH_REPO}/releases/download/{tag}/",
        f"https://github.com/{GH_REPO}/releases/download/{tag}/",
    ]


def _sources() -> list[str]:
    return _release_sources(RELEASE)


def _source_label(base: str) -> str:
    low = base.lower()
    if "gitee" in low:
        return "Gitee"
    if "github" in low:
        return "GitHub"
    if low.startswith("file:"):
        return "离线源"
    return base


def _head_size(url: str) -> int | None:
    try:
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "FlexColorReborn"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            cl = resp.headers.get("Content-Length")
            return int(cl) if cl and cl.strip().isdigit() else None
    except Exception:  # noqa: BLE001
        return None


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _fetch(
    filename: str,
    dest: Path,
    *,
    expected_size: int | None,
    expected_sha: str | None,
    progress: ProgressFn,
    pct_lo: float,
    pct_hi: float,
    label: str,
    bases: list[str] | None = None,
) -> None:
    errors: list[str] = []
    for base in (bases or _sources()):
        url = base + filename
        if expected_size is not None:
            head = _head_size(url)
            if head is not None and head != expected_size:
                errors.append(f"{base}: 文件大小不符（{head} != {expected_size}）")
                continue
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "FlexColorReborn"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                try:
                    total = int(resp.headers.get("Content-Length") or 0)
                except ValueError:
                    total = 0
                if expected_size is not None and total and total != expected_size:
                    raise AiDustError(f"文件大小不符（{total} != {expected_size}）")
                total = total or expected_size or 0
                done = 0
                last_report = 0.0
                tmp = dest.with_suffix(dest.suffix + ".part")
                with open(tmp, "wb") as fh:
                    while True:
                        chunk = resp.read(1 << 17)
                        if not chunk:
                            break
                        fh.write(chunk)
                        done += len(chunk)
                        if expected_size is not None and done > expected_size:
                            raise AiDustError("下载内容超出预期大小")
                        now = time.monotonic()
                        if now - last_report > 0.2:
                            last_report = now
                            frac = (done / total) if total else 0.0
                            pct = pct_lo + max(0.0, min(1.0, frac)) * (pct_hi - pct_lo)
                            progress("download", pct,
                                     f"正在下载 {label} {done / 1048576:.1f}/{max(total, done) / 1048576:.1f} MB")
                os.replace(tmp, dest)
            size = dest.stat().st_size
            if expected_size is not None and size != expected_size:
                raise AiDustError(f"文件大小不符（{size} != {expected_size}）")
            if expected_sha:
                got = _sha256(dest)
                if got.lower() != expected_sha.lower():
                    raise AiDustError(f"SHA-256 校验失败（{got[:12]}…）")
            progress("download", pct_hi, f"{label} 下载完成")
            return
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{_source_label(base)}: {exc}")
            try:
                if dest.exists():
                    dest.unlink()
            except OSError:
                pass
    raise AiDustError(f"{label} 下载失败：{'；'.join(errors[-3:])}")


def _safe_extract_zip(
    archive: Path,
    dest: Path,
    *,
    prefixes: tuple[str, ...] | None = None,
    exact: set[str] | None = None,
    max_total: int = 2 * 1024 * 1024 * 1024,
) -> None:
    root = dest.resolve()
    total = 0
    with zipfile.ZipFile(archive) as zf:
        for info in zf.infolist():
            name = info.filename.replace("\\", "/")
            if name.endswith("/"):
                continue
            parts = name.split("/")
            if name.startswith("/") or any(p in ("", ".", "..") for p in parts):
                raise AiDustError(f"压缩包含非法路径：{name}")
            if (info.external_attr >> 16) & 0o170000 == 0o120000:
                raise AiDustError(f"压缩包含符号链接：{name}")
            allowed = False
            if exact and name in exact:
                allowed = True
            if prefixes and any(name.startswith(p) for p in prefixes):
                allowed = True
            if (prefixes is not None or exact is not None) and not allowed:
                raise AiDustError(f"压缩包含未预期的文件：{name}")
            total += info.file_size
            if total > max_total:
                raise AiDustError("压缩包展开后体积超出限制")
            target = (dest / name).resolve()
            try:
                target.relative_to(root)
            except ValueError as exc:
                raise AiDustError(f"压缩包路径越界：{name}") from exc
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, open(target, "wb") as out:
                shutil.copyfileobj(src, out, 1 << 20)


def _parse_digest(value: Any) -> str:
    text = str(value or "").strip().lower()
    if text.startswith("sha256:"):
        text = text.split(":", 1)[1]
    return text if re.fullmatch(r"[0-9a-f]{64}", text) else ""


def _http_json(url: str, timeout: float = 20.0) -> Any:
    req = urllib.request.Request(url, headers={
        "User-Agent": "FlexColorReborn",
        "Accept": "application/vnd.github+json, application/json",
    })
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read(4 * 1024 * 1024 + 1)
    if len(raw) > 4 * 1024 * 1024:
        raise AiDustError("上游发行信息超过大小限制")
    return json.loads(raw.decode("utf-8"))


def _parse_release_obj(obj: Any) -> dict[str, Any] | None:
    if not isinstance(obj, dict) or obj.get("draft") or obj.get("prerelease"):
        return None
    tag = str(obj.get("tag_name") or "").strip()
    m = RELEASE_TAG_RE.match(tag)
    if not m:
        return None
    assets: dict[str, dict[str, Any]] = {}
    for item in obj.get("assets") or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "")
        if not _valid_component_name(name):
            continue
        try:
            size = int(item.get("size") or 0)
        except (TypeError, ValueError):
            size = 0
        assets[name] = {"size": max(0, size), "sha256": _parse_digest(item.get("digest"))}
    published = str(obj.get("published_at") or obj.get("created_at") or "")
    return {
        "tag": tag,
        "seq": int(m.group(2)),
        "revision_prefix": m.group(1).lower(),
        "published_at": published,
        "assets": assets,
        "source": "github",
    }


def _github_release_list(timeout: float = 20.0) -> list[dict[str, Any]]:
    data = _http_json(f"{GH_API_RELEASES}?per_page=50", timeout=timeout)
    if not isinstance(data, list):
        raise AiDustError("GitHub 发行列表格式无效")
    rels = [rel for rel in (_parse_release_obj(x) for x in data) if rel is not None]
    if not rels:
        raise AiDustError("上游仓库暂无 PURE Neg 组件发行版")
    rels.sort(key=lambda r: (r["seq"], r["published_at"]), reverse=True)
    return rels


def _github_release_by_tag(tag: str, timeout: float = 20.0) -> dict[str, Any]:
    if not RELEASE_TAG_RE.match(str(tag or "")):
        raise AiDustError("上游发行版标签格式无效")
    url = f"{GH_API_RELEASES}/tags/{urllib.parse.quote(tag, safe='')}"
    rel = _parse_release_obj(_http_json(url, timeout=timeout))
    if rel is None or rel["tag"] != tag:
        raise AiDustError("上游发行版不存在或不可用")
    return rel


def _gitee_latest_release(timeout: float = 20.0) -> dict[str, Any]:
    data = _http_json(f"{GITEE_API_RELEASES}?per_page=50", timeout=timeout)
    if not isinstance(data, list):
        raise AiDustError("Gitee 发行列表格式无效")
    rels: list[dict[str, Any]] = []
    for obj in data:
        if not isinstance(obj, dict) or obj.get("prerelease"):
            continue
        tag = str(obj.get("tag_name") or "").strip()
        m = RELEASE_TAG_RE.match(tag)
        if not m:
            continue
        rels.append({
            "tag": tag, "seq": int(m.group(2)), "revision_prefix": m.group(1).lower(),
            "published_at": str(obj.get("created_at") or obj.get("published_at") or ""),
            "source": "gitee",
        })
    if not rels:
        raise AiDustError("Gitee 镜像暂无 PURE Neg 组件发行版")
    rels.sort(key=lambda r: (r["seq"], r["published_at"]), reverse=True)
    return rels[0]


def _offline_override() -> bool:
    return bool(os.environ.get("FCR_PURENEG_SOURCE_URL", "").strip())


def _baseline_release() -> dict[str, Any]:
    spec = PLATFORMS[platform_key()]
    assets = {
        "components.json": {"size": MANIFEST_SIZE, "sha256": MANIFEST_SHA},
        ENGINE_FILE: {"size": ENGINE_SIZE, "sha256": ENGINE_SHA},
        spec["node_file"]: {"size": spec["node_size"], "sha256": spec["node_sha"]},
    }
    return {
        "tag": RELEASE, "seq": 1, "revision_prefix": REVISION[:12],
        "published_at": "", "assets": assets, "baseline": True,
        "source": "offline" if _offline_override() else "pinned",
    }


def _discover_latest_release(timeout: float = 20.0) -> dict[str, Any]:
    if _offline_override():
        return {"tag": RELEASE, "seq": 1, "revision_prefix": REVISION[:12],
                "published_at": "", "source": "offline"}
    gh_error: Exception | None = None
    try:
        return _github_release_list(timeout)[0]
    except Exception as exc:  # noqa: BLE001
        gh_error = exc
    try:
        gitee = _gitee_latest_release(timeout)
        return gitee
    except Exception as exc:  # noqa: BLE001
        raise AiDustError(f"检查上游更新失败（GitHub: {gh_error}；Gitee: {exc}）") from exc


def _resolve_install_release(timeout: float = 20.0) -> dict[str, Any]:
    """解析可安全校验并安装的最新发行版；API 不可用时首次安装回退到固定版本。"""
    if _offline_override():
        return _baseline_release()
    gh_error: Exception | None = None
    try:
        rel = _github_release_list(timeout)[0]
        if not (rel.get("assets") or {}).get("components.json", {}).get("sha256"):
            rel = _github_release_by_tag(rel["tag"], timeout)
        return rel
    except Exception as exc:  # noqa: BLE001
        gh_error = exc
    try:
        tag = _gitee_latest_release(timeout)["tag"]
        rel = _github_release_by_tag(tag, timeout)
        return rel
    except Exception as exc:  # noqa: BLE001
        raise AiDustError(
            f"无法安全获取上游最新发行版（GitHub API: {gh_error}；Gitee/GitHub 校验信息: {exc}）"
        ) from exc


def _validate_release(
    release: dict[str, Any], manifest: dict[str, Any], spec: dict[str, Any],
) -> dict[str, Any]:
    revision = str(manifest.get("revision") or "").strip().lower()
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise AiDustError("组件清单缺少有效的 revision")
    prefix = str(release.get("revision_prefix") or "").lower()
    if prefix and not revision.startswith(prefix):
        raise AiDustError("组件清单修订号与上游发行版标签不一致")
    pk = platform_key()
    pkg = (manifest.get("platforms") or {}).get(spec["runtime_key"])
    if not isinstance(pkg, dict):
        raise AiDustError(f"发布页缺少当前平台包：{spec['runtime_key']}")
    rt_file = str(pkg.get("file") or "")
    if not rt_file or Path(rt_file).name != rt_file or not rt_file.endswith(".zip"):
        raise AiDustError("组件清单中的运行时文件名无效")
    try:
        rt_size = int(pkg.get("size") or 0)
    except (TypeError, ValueError):
        rt_size = 0
    rt_sha = _parse_digest(pkg.get("sha256"))
    if rt_size <= 0 or rt_size > 512 * 1024 * 1024 or not rt_sha:
        raise AiDustError("组件清单中的运行时校验信息无效")
    if str(pkg.get("modelFormat") or "") != spec["model_format"]:
        raise AiDustError("组件模型格式与当前平台不匹配")

    dynamic = not bool(release.get("baseline"))
    assets = release.get("assets") or {}
    if dynamic:
        def _asset(name: str, label: str) -> tuple[int, str]:
            meta = assets.get(name) if isinstance(assets, dict) else None
            if not isinstance(meta, dict):
                raise AiDustError(f"上游发行版缺少{label}附件：{name}")
            try:
                size = int(meta.get("size") or 0)
            except (TypeError, ValueError):
                size = 0
            sha = _parse_digest(meta.get("sha256"))
            if size <= 0 or not sha:
                raise AiDustError(f"上游发行版缺少{label}的 SHA-256 摘要，无法安全更新")
            return size, sha

        manifest_size, manifest_sha = _asset("components.json", "组件清单")
        engine_size, engine_sha = _asset(ENGINE_FILE, "引擎源码")
        node_suffix = spec["runtime_key"].replace("osx-", "darwin-")
        node_ext = "zip" if spec["node_kind"] == "zip" else "tar.gz"
        node_re = re.compile(rf"^node-(v[0-9][0-9A-Za-z.-]*)-{re.escape(node_suffix)}\.{re.escape(node_ext)}$")
        matches = []
        for name, meta in assets.items():
            m = node_re.match(str(name))
            if m and isinstance(meta, dict):
                matches.append((str(name), m.group(1), meta))
        if len(matches) != 1:
            raise AiDustError(f"上游发行版缺少唯一的当前平台 Node 运行时（{node_suffix}）")
        node_file, node_version, node_meta = matches[0]
        try:
            node_size = int(node_meta.get("size") or 0)
        except (TypeError, ValueError):
            node_size = 0
        node_sha = _parse_digest(node_meta.get("sha256"))
        if node_size <= 0 or not node_sha:
            raise AiDustError("上游发行版缺少 Node 运行时的 SHA-256 摘要，无法安全更新")
        rt_meta = assets.get(rt_file)
        if not isinstance(rt_meta, dict) or int(rt_meta.get("size") or 0) != rt_size \
                or _parse_digest(rt_meta.get("sha256")) != rt_sha:
            raise AiDustError("上游运行时附件摘要与组件清单不一致")
    else:
        manifest_size = MANIFEST_SIZE
        manifest_sha = MANIFEST_SHA
        engine_size, engine_sha = ENGINE_SIZE, ENGINE_SHA
        node_file = spec["node_file"]
        node_version = NODE_VERSION
        node_size, node_sha = spec["node_size"], spec["node_sha"]
    return {
        "tag": str(release["tag"]),
        "revision": revision,
        "platform": pk,
        "node_version": node_version,
        "node_file": node_file,
        "node_kind": "zip" if node_file.endswith(".zip") else "tar.gz",
        "node_size": node_size,
        "node_sha": node_sha,
        "engine_size": engine_size,
        "engine_sha": engine_sha,
        "manifest_size": manifest_size,
        "manifest_sha": manifest_sha,
        "runtime_file": rt_file,
        "runtime_size": rt_size,
        "runtime_sha": rt_sha,
        "bases": _release_sources(str(release["tag"])),
    }


def _update_summary(root: str | Path, cache: dict[str, Any]) -> dict[str, Any]:
    installed = is_installed(root)
    current = installed_release(root) if installed else ""
    latest = str(cache.get("latest_tag") or "")
    return {
        "checked": bool(cache.get("checked_at")),
        "checked_at": str(cache.get("checked_at") or ""),
        "source": str(cache.get("source") or ""),
        "error": str(cache.get("error") or ""),
        "current": current,
        "latest_tag": latest,
        "latest_seq": int(cache.get("latest_seq") or 0),
        "update_available": bool(installed and latest and _is_newer_release(latest, current)),
    }


def check_update(root: str | Path, *, force: bool = False, timeout: float = 20.0) -> dict[str, Any]:
    """查询 OpenRevelare Models 最新 PURE Neg 组件发行版；缓存 6 小时。"""
    cache = _read_update_cache(root)
    now = time.time()
    fresh = False
    if not force and cache:
        try:
            fresh = (now - float(cache.get("checked_ts") or 0)) < UPDATE_CHECK_TTL
        except (TypeError, ValueError):
            fresh = False
    if fresh:
        return _update_summary(root, cache)
    if _offline_override():
        data = {
            "checked_ts": now, "checked_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "latest_tag": RELEASE, "latest_seq": 1, "source": "offline", "error": "",
        }
        _write_update_cache(root, data)
        return _update_summary(root, data)
    try:
        latest = _discover_latest_release(timeout=timeout)
        data = {
            "checked_ts": now, "checked_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "latest_tag": str(latest["tag"]), "latest_seq": int(latest.get("seq") or 0),
            "source": str(latest.get("source") or ""), "error": "",
        }
    except Exception as exc:  # noqa: BLE001
        data = dict(cache)
        data["checked_ts"] = now - UPDATE_CHECK_TTL + 3600
        data["checked_at"] = str(cache.get("checked_at") or "")
        data["error"] = str(exc)[:300]
    _write_update_cache(root, data)
    return _update_summary(root, data)


def _extract_node(archive: Path, comp: Path, spec: dict[str, Any]) -> None:
    node_path = comp / spec["node_exe"]
    license_path = comp / "Node-LICENSE"
    name = spec["node_file"]
    prefix = name.rsplit(".tar.gz", 1)[0].rsplit(".zip", 1)[0]
    if spec["node_kind"] == "zip":
        wanted = {f"{prefix}/node.exe": node_path, f"{prefix}/LICENSE": license_path}
        with zipfile.ZipFile(archive) as zf:
            for src_name, target in wanted.items():
                try:
                    info = zf.getinfo(src_name)
                except KeyError as exc:
                    raise AiDustError(f"Node 压缩包缺少 {src_name}") from exc
                with zf.open(info) as src, open(target, "wb") as out:
                    shutil.copyfileobj(src, out, 1 << 20)
    else:
        with tarfile.open(archive, "r|gz") as tf:
            need = {f"{prefix}/bin/node": node_path, f"{prefix}/LICENSE": license_path}
            for member in tf:
                target = need.get(member.name)
                if target is None or not member.isfile():
                    continue
                src = tf.extractfile(member)
                if src is None:
                    continue
                with src, open(target, "wb") as out:
                    shutil.copyfileobj(src, out, 1 << 20)
                need.pop(member.name, None)
                if not need:
                    break
            if need:
                raise AiDustError(f"Node 压缩包缺少：{', '.join(sorted(need))}")
        try:
            os.chmod(node_path, 0o755)
        except OSError:
            pass
    if not node_path.is_file() or not license_path.is_file():
        raise AiDustError("Node 运行时解压不完整")


def _run_capture(cmd: list[str], *, cwd: Path | None = None, timeout: float = 180.0,
                 input_text: str | None = None) -> subprocess.CompletedProcess[str]:
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    return subprocess.run(
        cmd, cwd=str(cwd) if cwd else None, input=input_text, capture_output=True,
        text=True, encoding="utf-8", errors="replace", timeout=timeout,
        creationflags=flags,
    )


NODE_PROBE_JS = r"""
const path = require('node:path'), fs = require('node:fs');
(async () => {
  const root = process.argv[1];
  const native = require(path.join(root, 'vendor/film-dust/engine/native'));
  await native.ready();
  if (!native.available()) throw new Error('film-dust native accelerator could not load');
  for (const rel of ['src/processor.cjs', 'runtime/component.json',
    process.platform === 'darwin' ? 'runtime/FibreNet.mlmodelc' : 'runtime/FibreNet.onnx']) {
    if (!fs.existsSync(path.join(root, rel))) throw new Error('missing ' + rel);
  }
  process.stdout.write(JSON.stringify({ type: 'result', nativeReady: true }) + '\n');
})().catch((e) => { process.stderr.write(String(e && e.message || e) + '\n'); process.exitCode = 1; });
"""


def _probe_adapter(comp: Path, spec: dict[str, Any]) -> None:
    """用 64×64 合成 16-bit RGB 图实际跑一遍适配器，验证 processScan 接口兼容。"""
    work = Path(tempfile.mkdtemp(prefix="_probe_adapter_", dir=str(comp)))
    try:
        from . import tiffio
        arr = np.zeros((64, 64, 3), dtype=np.uint16)
        ramp = np.linspace(18000, 52000, 64, dtype=np.uint16)
        arr[..., 0] = ramp[None, :]
        arr[..., 1] = ramp[:, None]
        arr[..., 2] = np.uint16(26000)
        tif = work / "probe.tiff"
        tiffio.write_tiff(tif, arr, bits=16, software="FlexColor Reborn AI Dust Probe")
        adapter = work / "adapter.cjs"
        adapter.write_text(ADAPTER_JS, encoding="utf-8")
        options = {
            "polarity": "auto", "sensitivity": 1.0,
            "detect": ["dust", "fibers", "scratches"],
            "fibreMapPath": "", "eyesPath": "",
            "previewWidth": 32, "previewHeight": 32,
        }
        proc = _run_capture(
            [str(comp / spec["node_exe"]), str(adapter), str(comp), str(tif),
             str(work), json.dumps(options)],
            cwd=work, timeout=120,
        )
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "").strip()[-500:]
            raise AiDustError(f"PURE Neg 适配接口自检失败：{detail}")
        result: dict[str, Any] | None = None
        for line in reversed(proc.stdout.splitlines()):
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except Exception:  # noqa: BLE001
                continue
            if obj.get("type") == "result":
                result = obj
                break
            if obj.get("type") == "error":
                raise AiDustError(f"PURE Neg 适配接口自检失败：{obj.get('message') or '未知错误'}")
        if not result or int(result.get("width") or 0) != 64 or int(result.get("height") or 0) != 64:
            raise AiDustError("PURE Neg 适配接口自检未返回预期结果")
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _probe_component(comp: Path, spec: dict[str, Any], progress: ProgressFn) -> str:
    """实际跑一次 Node 原生模块 + 模型推理，确保组件真的可用。"""
    node_path = comp / spec["node_exe"]
    host = comp / spec["host"]
    progress("probe", 92, "正在自检 Node 与 film-dust 原生加速器")
    proc = _run_capture([str(node_path), "--eval", NODE_PROBE_JS, "--", str(comp)],
                        cwd=comp, timeout=120)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()[-500:]
        raise AiDustError(f"PURE Neg 引擎自检失败：{detail}")
    progress("probe", 95, "正在自检 FibreNet 模型推理")
    provider = "coreml" if spec["model_format"] == "coreml" else ""
    if spec["model_format"] == "coreml":
        from . import tiffio
        tmp = comp / "_probe"
        tmp.mkdir(exist_ok=True)
        try:
            tif, out = tmp / "probe.tiff", tmp / "probe.u8"
            tiffio.write_tiff(tif, np.full((1, 1, 3), 32768, dtype=np.uint16), bits=16)
            proc = _run_capture([str(host), "fibremap", str(tif), str(out)], cwd=comp, timeout=180)
            if proc.returncode != 0 or not out.is_file() or out.stat().st_size != 1:
                detail = (proc.stderr or proc.stdout or "").strip()[-500:]
                raise AiDustError(f"CoreML 推理自检失败：{detail}")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    else:
        proc = _run_capture([str(host), "--probe"], cwd=comp, timeout=180)
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "").strip()[-500:]
            raise AiDustError(f"ONNX 推理自检失败：{detail}")
        line = next((ln for ln in reversed(proc.stdout.splitlines()) if ln.strip()), "")
        try:
            obj = json.loads(line)
        except Exception as exc:  # noqa: BLE001
            raise AiDustError(f"ONNX 自检返回异常：{line[:200]}") from exc
        if obj.get("type") != "model-ready":
            raise AiDustError(f"ONNX 自检未就绪：{line[:200]}")
        provider = str(obj.get("provider") or "cpu")
    progress("probe", 97, "正在自检 PURE Neg 适配接口")
    _probe_adapter(comp, spec)
    progress("probe", 99, "组件自检通过")
    return provider


def _component_dir_name(tag: str, pk: str) -> str:
    suffix = tag[len("pureneg-"):] if tag.startswith("pureneg-") else tag
    name = re.sub(r"[^A-Za-z0-9._-]", "-", f"pureneg-{suffix}-{pk}")
    return name[:180]


def _write_active_pointer(root: str | Path, dirname: str, meta: dict[str, Any]) -> None:
    base = Path(root) / "components"
    pointer = _active_pointer(root)
    data = {
        "dir": dirname,
        "release": str(meta.get("release") or ""),
        "revision": str(meta.get("revision") or ""),
        "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    tmp = base / f".{pointer.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, pointer)


def _cleanup_old_components(root: str | Path, keep_name: str) -> None:
    base = Path(root) / "components"
    try:
        entries = list(base.iterdir())
    except OSError:
        return
    for entry in entries:
        if not entry.is_dir() or entry.name == keep_name:
            continue
        if not (entry.name.startswith("pureneg-") or entry.name.startswith(".old-")):
            continue
        if entry.name.startswith("pureneg-") and not (entry / "runtime-ready").is_file():
            continue
        try:
            shutil.rmtree(entry)
        except OSError:
            pass


def install(root: str | Path, progress: ProgressFn | None = None, *,
            force: bool = False, release: dict[str, Any] | None = None) -> dict[str, Any]:
    """下载、校验、安装并自检最新 PURE Neg + film-dust + OpenRevelare 组件。

    已安装时默认只在新上游发行版可用时更新；暂存安装 + 完整自检通过后才原子切换
    目录指针，失败时保留旧版本继续可用。``force=True`` 强制重新下载当前最新版。
    """
    cb: ProgressFn = progress or (lambda *_: None)
    pk = platform_key()
    spec = PLATFORMS.get(pk)
    if spec is None:
        raise AiDustError(f"当前平台（{pk}）暂无 PURE Neg 预编译运行时")
    base = Path(root) / "components"
    base.mkdir(parents=True, exist_ok=True)
    already = is_installed(root)
    prev_release = installed_release(root) if already else ""

    target: dict[str, Any]
    if release is not None:
        target = release
    elif already and not force:
        cb("download", 0.0, "正在检查上游组件更新")
        target = _resolve_install_release()
    else:
        try:
            target = _resolve_install_release()
        except AiDustError:
            if already:
                raise
            cb("download", 0.0, "上游接口暂不可用，回退固定发行版")
            target = _baseline_release()

    if already and not force and not _is_newer_release(str(target.get("tag") or ""), prev_release):
        res = status(root)
        res["unchanged"] = True
        res["updated"] = False
        res["previous_release"] = prev_release
        cb("done", 100.0, "AI 强力除尘组件已是最新版本")
        return res

    stage = Path(tempfile.mkdtemp(prefix=".install-", dir=str(base)))
    try:
        cb("download", 0.0, "读取组件清单")
        target_assets = target.get("assets") or {}
        manifest_meta = target_assets.get("components.json") if isinstance(target_assets, dict) else None
        if not target.get("baseline") and isinstance(manifest_meta, dict) \
                and (manifest_meta.get("sha256") or manifest_meta.get("size")):
            manifest_size = int(manifest_meta.get("size") or 0) or None
            manifest_sha = _parse_digest(manifest_meta.get("sha256")) or None
            if not manifest_sha:
                raise AiDustError("上游发行版缺少组件清单的 SHA-256 摘要，无法安全更新")
        else:
            manifest_size, manifest_sha = MANIFEST_SIZE, MANIFEST_SHA
        manifest_path = stage / "components.json"
        _fetch("components.json", manifest_path, expected_size=manifest_size, expected_sha=manifest_sha,
               progress=cb, pct_lo=0.0, pct_hi=1.0, label="组件清单",
               bases=_release_sources(str(target["tag"])))
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            raise AiDustError("组件清单格式无效") from exc
        if not isinstance(manifest, dict):
            raise AiDustError("组件清单格式无效")
        run = _validate_release(target, manifest, spec)
        run_spec = dict(spec)
        run_spec.update({
            "node_file": run["node_file"], "node_size": run["node_size"],
            "node_sha": run["node_sha"], "node_kind": run["node_kind"],
        })
        bases = run["bases"]

        node_archive = stage / run["node_file"]
        _fetch(run["node_file"], node_archive, expected_size=run["node_size"],
               expected_sha=run["node_sha"], progress=cb, pct_lo=1.0, pct_hi=30.0,
               label="Node.js 运行时", bases=bases)
        engine_archive = stage / ENGINE_FILE
        _fetch(ENGINE_FILE, engine_archive, expected_size=run["engine_size"],
               expected_sha=run["engine_sha"], progress=cb, pct_lo=30.0, pct_hi=36.0,
               label="PURE Neg / film-dust 引擎", bases=bases)
        runtime_archive = stage / "runtime.zip"
        _fetch(run["runtime_file"], runtime_archive, expected_size=run["runtime_size"],
               expected_sha=run["runtime_sha"], progress=cb, pct_lo=36.0, pct_hi=84.0,
               label="FibreNet 跨平台运行时", bases=bases)

        cb("extract", 85.0, "解压 Node.js 运行时")
        _extract_node(node_archive, stage, run_spec)
        node_archive.unlink(missing_ok=True)
        cb("extract", 88.0, "解压 PURE Neg 与 film-dust 引擎")
        _safe_extract_zip(
            engine_archive, stage,
            prefixes=("src/", "vendor/", "licenses/"),
            exact={"LICENSE", "THIRD_PARTY_NOTICES.md"},
            max_total=512 * 1024 * 1024,
        )
        engine_archive.unlink(missing_ok=True)
        cb("extract", 90.0, "解压 FibreNet 模型运行时")
        _safe_extract_zip(
            runtime_archive, stage,
            prefixes=("runtime/",),
            exact={"vendor/film-dust/native/build/filmdust.node"},
            max_total=1024 * 1024 * 1024,
        )
        runtime_archive.unlink(missing_ok=True)
        if not (stage / spec["host"]).is_file():
            raise AiDustError("运行时包缺少推理程序")
        if os.name != "nt":
            for rel in (spec["host"], spec["node_exe"],
                        "vendor/film-dust/native/build/filmdust.node"):
                p = stage / rel
                if p.exists():
                    try:
                        os.chmod(p, 0o755)
                    except OSError:
                        pass

        provider = _probe_component(stage, run_spec, cb)
        (stage / "provider.txt").write_text(provider + "\n", encoding="utf-8")
        (stage / "runtime-ready").write_text(run["tag"] + "\n", encoding="utf-8")
        (stage / "installed").write_text(run["revision"] + "\n", encoding="utf-8")
        meta = {
            "release": run["tag"], "revision": run["revision"], "node": run["node_version"],
            "nodeFile": run["node_file"], "platform": pk, "provider": provider,
            "modelFormat": spec["model_format"],
            "installedAt": time.strftime("%Y-%m-%d %H:%M:%S"),
            "updatedFrom": prev_release,
            "upstream": f"https://github.com/{GH_REPO}/releases/tag/{run['tag']}",
            "sources": [
                "https://github.com/easonzhangbin/PURENeg",
                "https://github.com/magholmes/film-dust",
                f"https://github.com/{GH_REPO}/releases/tag/{run['tag']}",
            ],
            "license": "PURE Neg / film-dust: MIT; OpenRevelare model host: GPL-3.0 (separate optional component)",
        }
        (stage / "component-meta.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

        dest = base / _component_dir_name(run["tag"], pk)
        backup: Path | None = None
        if dest.exists():
            backup = base / f".old-{dest.name}-{secrets.token_hex(4)}"
            try:
                os.replace(dest, backup)
            except OSError:
                dest = base / f"{dest.name}-{secrets.token_hex(4)}"
                backup = None
        try:
            os.replace(stage, dest)
        except Exception:
            if backup is not None and backup.exists() and not dest.exists():
                try:
                    os.replace(backup, dest)
                except OSError:
                    pass
            raise
        _write_active_pointer(root, dest.name, meta)
        if backup is not None:
            shutil.rmtree(backup, ignore_errors=True)
        _cleanup_old_components(root, dest.name)
        # 更新缓存：若刚安装的就是最新发行版，立即反映为最新，避免重复提示更新。
        cache = _read_update_cache(root)
        cache["checked_ts"] = time.time()
        cache["checked_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
        cache["latest_tag"] = run["tag"]
        cache["latest_seq"] = int(RELEASE_TAG_RE.match(run["tag"]).group(2)) \
            if RELEASE_TAG_RE.match(run["tag"]) else 0
        cache["source"] = str(target.get("source") or cache.get("source") or "")
        cache["error"] = ""
        _write_update_cache(root, cache)
        res = status(root)
        res["unchanged"] = False
        res["updated"] = bool(prev_release)
        res["previous_release"] = prev_release
        cb("done", 100.0, "AI 强力除尘组件已就绪")
        return res
    except Exception as exc:
        if isinstance(exc, AiDustError):
            raise
        raise AiDustError(f"{type(exc).__name__}: {exc}") from exc
    finally:
        if stage.exists():
            shutil.rmtree(stage, ignore_errors=True)


# ---------------------------------------------------------------------------
# 模型推理会话（Windows/Linux 常驻 ONNX host；macOS 用 image-codec）
# ---------------------------------------------------------------------------
class _ModelHost:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None
        self._comp: str = ""
        self._lines: queue.Queue[str | None] = queue.Queue()
        self._stderr: deque[str] = deque(maxlen=30)

    def _drain_stdout(self, proc: subprocess.Popen[str], q: queue.Queue[str | None]) -> None:
        try:
            for line in proc.stdout or []:
                q.put(line)
        finally:
            q.put(None)

    def _drain_stderr(self, proc: subprocess.Popen[str]) -> None:
        try:
            for line in proc.stderr or []:
                self._stderr.append(line.rstrip())
        except Exception:  # noqa: BLE001
            pass

    def _readline(self, timeout: float) -> str:
        try:
            line = self._lines.get(timeout=timeout)
        except queue.Empty as exc:
            raise AiDustError("PURE Neg 推理进程响应超时") from exc
        if line is None:
            raise AiDustError("PURE Neg 推理进程意外退出")
        return line

    def _stop_locked(self) -> None:
        proc = self._proc
        self._proc = None
        self._comp = ""
        if proc is None:
            return
        try:
            if proc.poll() is None and proc.stdin:
                proc.stdin.close()
        except Exception:  # noqa: BLE001
            pass
        try:
            proc.wait(timeout=1.5)
        except Exception:  # noqa: BLE001
            try:
                proc.kill()
            except Exception:  # noqa: BLE001
                pass
        try:
            proc.wait(timeout=2.0)
        except Exception:  # noqa: BLE001
            pass

    def _start_locked(self, comp: Path, host: Path) -> None:
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        self._stderr.clear()
        self._lines = queue.Queue()
        try:
            proc = subprocess.Popen(
                [str(host), "--server"],
                cwd=str(host.parent),
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, encoding="utf-8", errors="replace", bufsize=1,
                creationflags=flags,
            )
        except Exception as exc:  # noqa: BLE001
            raise AiDustError(f"无法启动 PURE Neg 推理运行时：{exc}") from exc
        self._proc = proc
        self._comp = str(comp)
        threading.Thread(target=self._drain_stdout, args=(proc, self._lines), daemon=True).start()
        threading.Thread(target=self._drain_stderr, args=(proc,), daemon=True).start()
        line = self._readline(timeout=90.0)
        try:
            obj = json.loads(line)
        except Exception as exc:  # noqa: BLE001
            self._stop_locked()
            raise AiDustError(f"推理运行时启动信息无效：{line[:160]}") from exc
        if obj.get("type") != "ready":
            self._stop_locked()
            raise AiDustError(f"推理运行时未就绪：{line[:200]}")

    def infer(self, comp: Path, host: Path, input_tiff: Path, out_path: Path) -> str:
        with self._lock:
            try:
                if (self._proc is None or self._proc.poll() is not None
                        or self._comp != str(comp)):
                    self._stop_locked()
                    self._start_locked(comp, host)
                assert self._proc is not None and self._proc.stdin is not None
                self._proc.stdin.write(json.dumps([str(input_tiff), str(out_path)]) + "\n")
                self._proc.stdin.flush()
                line = self._readline(timeout=240.0)
                try:
                    obj = json.loads(line)
                except Exception as exc:  # noqa: BLE001
                    raise AiDustError(f"模型推理返回无效：{line[:160]}") from exc
                if obj.get("type") != "model-ready":
                    raise AiDustError(str(obj.get("message") or f"模型推理失败：{line[:200]}"))
                return str(obj.get("provider") or "onnx")
            except Exception as exc:
                tail = " | ".join(list(self._stderr)[-3:])
                self._stop_locked()
                if isinstance(exc, AiDustError):
                    if tail and tail not in str(exc):
                        raise AiDustError(f"{exc}（{tail[:300]}）") from exc
                    raise
                raise AiDustError(f"FibreNet 模型推理失败：{exc}") from exc

    def shutdown(self) -> None:
        with self._lock:
            self._stop_locked()


_HOST = _ModelHost()
atexit.register(_HOST.shutdown)


def shutdown_runtime() -> None:
    _HOST.shutdown()


# 与 fcr/ai_dust.py 同许可证（MIT）；由 Python 写入临时工作目录后交给组件内 Node 执行。
ADAPTER_JS = r"""
'use strict';
const fs = require('node:fs/promises');
const path = require('node:path');
async function main() {
  const [root, inputPath, workDir, optionsJson] = process.argv.slice(2);
  if (!root || !inputPath || !workDir || !optionsJson) throw new Error('invalid adapter arguments');
  const opts = JSON.parse(optionsJson);
  const emit = (obj) => process.stdout.write(JSON.stringify(obj) + '\n');
  const native = require(path.join(root, 'vendor/film-dust/engine/native'));
  await native.ready();
  if (!native.available()) throw new Error('film-dust native accelerator could not load');
  const { decodeTiff } = require(path.join(root, 'src/tiff.cjs'));
  const { processScan } = require(path.join(root, 'src/processor.cjs'));
  const image = decodeTiff(await fs.readFile(inputPath));
  const W = image.width, H = image.height;
  const C = image.colorChannels ?? (image.alpha ? image.channels - 1 : image.channels);
  if (C !== 3) throw new Error('AI 除尘仅支持 RGB 图像');
  let fibreMap;
  if (opts.fibreMapPath) {
    const raw = await fs.readFile(opts.fibreMapPath);
    if (raw.length !== W * H) throw new Error('FibreNet map size mismatch');
    fibreMap = new Uint8Array(raw.buffer, raw.byteOffset, raw.byteLength);
  }
  let eyes = [];
  if (opts.eyesPath) {
    try {
      const parsed = JSON.parse(await fs.readFile(opts.eyesPath, 'utf8'));
      if (Array.isArray(parsed)) eyes = parsed.filter((e) => e && [e.x, e.y, e.r].every(Number.isFinite));
    } catch (_) { eyes = []; }
  }
  emit({ type: 'progress', fraction: 0.04, message: '分析胶片颗粒与场景结构' });
  const result = await processScan(image, {
    polarity: opts.polarity || 'auto',
    sensitivity: Number(opts.sensitivity) || 1,
    detect: Array.isArray(opts.detect) && opts.detect.length ? opts.detect : ['dust', 'fibers', 'scratches'],
    fibreMap, eyes,
    onProgress: (ev) => {
      if (ev && Number.isFinite(ev.fraction)) {
        emit({ type: 'progress', fraction: Math.max(0, Math.min(1, ev.fraction)), message: ev.message || '' });
      }
    },
  }, { reuseInput: false });
  const maskData = result.mask.data;
  const orig = image.data;
  const cleaned = result.cleaned.data;
  const idx = [];
  const delta = [];
  for (let i = 0; i < maskData.length; i += 1) {
    if (!maskData[i]) continue;
    idx.push(i);
    const o = i * 3;
    delta.push((cleaned[o] - orig[o]) / 65535,
      (cleaned[o + 1] - orig[o + 1]) / 65535,
      (cleaned[o + 2] - orig[o + 2]) / 65535);
  }
  const idxArr = Int32Array.from(idx);
  const deltaArr = Float32Array.from(delta);
  await fs.writeFile(path.join(workDir, 'idx.bin'), Buffer.from(idxArr.buffer));
  await fs.writeFile(path.join(workDir, 'delta.bin'), Buffer.from(deltaArr.buffer));

  const tw = Math.max(1, Math.min(W, Number(opts.previewWidth) || Math.min(W, 1400)));
  const th = Math.max(1, Math.min(H, Number(opts.previewHeight) || Math.round(tw * H / W)));
  const acc = new Float64Array(tw * th * 3);
  const cnt = new Uint32Array(tw * th);
  for (let y = 0; y < H; y += 1) {
    const ty = Math.min(th - 1, Math.floor(y * th / H));
    const rowBase = ty * tw;
    for (let x = 0; x < W; x += 1) {
      const tx = Math.min(tw - 1, Math.floor(x * tw / W));
      const cell = rowBase + tx;
      const si = (y * W + x) * 3;
      cnt[cell] += 1;
      const ai = cell * 3;
      acc[ai] += cleaned[si] - orig[si];
      acc[ai + 1] += cleaned[si + 1] - orig[si + 1];
      acc[ai + 2] += cleaned[si + 2] - orig[si + 2];
    }
  }
  const preview = new Float32Array(tw * th * 3);
  for (let cell = 0; cell < tw * th; cell += 1) {
    const n = cnt[cell] || 1;
    const ai = cell * 3;
    preview[ai] = acc[ai] / (n * 65535);
    preview[ai + 1] = acc[ai + 1] / (n * 65535);
    preview[ai + 2] = acc[ai + 2] / (n * 65535);
  }
  await fs.writeFile(path.join(workDir, 'preview.bin'), Buffer.from(preview.buffer));

  const accepted = (result.marks || []).filter((m) => m.verdict === 'defect');
  const byKind = {};
  for (const mark of accepted) byKind[mark.kind || 'dust'] = (byKind[mark.kind || 'dust'] || 0) + 1;
  const st = result.stats || {};
  emit({
    type: 'result', width: W, height: H, previewWidth: tw, previewHeight: th,
    pixels: idx.length, regions: accepted.length, byKind,
    stats: {
      polarity: st.polarity, working_factor: st.working_factor,
      learned_fibre_map: !!st.learned_fibre_map, healed: st.healed, healed_pixels: st.healed_pixels,
      protected_scene_pixels: st.protected_scene_pixels,
      protected_frame_pixels: st.protected_frame_pixels,
      protected_twin_rail_pixels: st.protected_twin_rail_pixels,
      eyes_found: st.eyes_found || 0, total_seconds: st.total_seconds,
    },
  });
}
main().catch((err) => {
  process.stdout.write(JSON.stringify({ type: 'error', message: String((err && err.message) || err) }) + '\n');
  process.stderr.write(String((err && err.stack) || err) + '\n');
  process.exitCode = 1;
});
"""


def detect(
    root: str | Path,
    base_rgb: np.ndarray,
    *,
    preview_shape: tuple[int, int],
    polarity: str = "auto",
    sensitivity: float = 1.0,
    detect_types: list[str] | tuple[str, ...] = ("dust", "fibers", "scratches"),
    progress: ProgressFn | None = None,
) -> dict[str, Any]:
    """对全分辨率底图运行 PURE Neg + film-dust + FibreNet 检测并返回增量。"""
    cb: ProgressFn = progress or (lambda *_: None)
    if not is_installed(root):
        raise AiDustError("AI 强力除尘组件尚未安装")
    pk = platform_key()
    spec = PLATFORMS[pk]
    comp = component_dir(root)
    node_path = comp / spec["node_exe"]
    host = comp / spec["host"]
    arr = np.asarray(base_rgb)
    if arr.ndim != 3 or arr.shape[2] != 3:
        raise AiDustError("AI 除尘需要 RGB 图像")
    h, w = arr.shape[:2]
    if arr.dtype != np.uint16:
        arr16 = np.clip(arr.astype(np.float32), 0, 255).astype(np.uint16) * 257
    else:
        arr16 = np.ascontiguousarray(arr)
    pw, ph = int(preview_shape[0]), int(preview_shape[1])
    pw = max(1, min(w, pw))
    ph = max(1, min(h, ph))
    temp_root = Path(root) / "temp"
    temp_root.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="pureneg-", dir=str(temp_root)))
    input_tiff = work / "input.tiff"
    adapter = work / "adapter.cjs"
    try:
        cb("prepare", 3.0, "准备全分辨率分析图像")
        from . import tiffio
        tiffio.write_tiff(input_tiff, arr16, bits=16, software="FlexColor Reborn AI Dust")
        cb("prepare", 7.0, "分析图像已就绪")

        fibre_map = ""
        eyes_path = ""
        provider = ""
        if spec["model_format"] == "coreml":
            cb("model", 10.0, "正在定位眼部高光与生成纤维概率图")
            eyes_json = work / "eyes.json"
            proc = _run_capture([str(host), "eyes", str(input_tiff), str(eyes_json)],
                                cwd=comp, timeout=60)
            if proc.returncode == 0 and eyes_json.is_file():
                eyes_path = str(eyes_json)
            map_path = work / "inference-map.u8"
            proc = _run_capture([str(host), "fibremap", str(input_tiff), str(map_path)],
                                cwd=comp, timeout=240)
            if proc.returncode != 0 or not map_path.is_file() or map_path.stat().st_size != w * h:
                detail = (proc.stderr or proc.stdout or "").strip()[-400:]
                raise AiDustError(f"FibreNet CoreML 推理失败：{detail}")
            fibre_map = str(map_path)
            provider = "coreml"
            cb("model", 28.0, "纤维概率图已生成")
        else:
            cb("model", 12.0, "正在加载 FibreNet 模型（ONNX）")
            map_path = work / "inference-map.u8"
            provider = _HOST.infer(comp, host, input_tiff, map_path)
            if not map_path.is_file() or map_path.stat().st_size != w * h:
                raise AiDustError("FibreNet 输出的概率图尺寸不正确")
            fibre_map = str(map_path)
            cb("model", 28.0, "纤维概率图已生成")

        adapter.write_text(ADAPTER_JS, encoding="utf-8")
        options = {
            "polarity": polarity if polarity in ("auto", "bright", "dark") else "auto",
            "sensitivity": max(0.5, min(2.0, float(sensitivity))),
            "detect": list(detect_types),
            "fibreMapPath": fibre_map,
            "eyesPath": eyes_path,
            "previewWidth": pw,
            "previewHeight": ph,
        }
        env = {k: v for k, v in os.environ.items()
               if not k.upper().startswith(("NODE_", "PURENEG_", "FILMDUST_"))}
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        proc = subprocess.Popen(
            [str(node_path), str(adapter), str(comp), str(input_tiff), str(work), json.dumps(options)],
            cwd=str(work), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace", bufsize=1, env=env,
            creationflags=flags,
        )
        stderr_tail: deque[str] = deque(maxlen=30)

        def _drain_err() -> None:
            try:
                for line in proc.stderr or []:
                    stderr_tail.append(line.rstrip())
            except Exception:  # noqa: BLE001
                pass

        threading.Thread(target=_drain_err, daemon=True).start()
        result_obj: dict[str, Any] | None = None
        err_msg = ""
        for line in proc.stdout or []:
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except Exception:  # noqa: BLE001
                continue
            kind = ev.get("type")
            if kind == "progress":
                frac = max(0.0, min(1.0, float(ev.get("fraction") or 0.0)))
                cb("detect", 30.0 + frac * 62.0, str(ev.get("message") or "AI 除尘检测中"))
            elif kind == "result":
                result_obj = ev
            elif kind == "error":
                err_msg = str(ev.get("message") or "检测失败")
        rc = proc.wait()
        if rc != 0 or result_obj is None:
            tail = " | ".join(list(stderr_tail)[-3:])
            raise AiDustError(err_msg or tail or "PURE Neg 检测进程未返回结果")
        cb("detect", 94.0, "保存 AI 除尘增量结果")
        n = int(result_obj.get("pixels") or 0)
        idx = np.fromfile(work / "idx.bin", dtype=np.int32)
        delta = np.fromfile(work / "delta.bin", dtype=np.float32)
        preview = np.fromfile(work / "preview.bin", dtype=np.float32)
        tw = int(result_obj.get("previewWidth") or pw)
        th = int(result_obj.get("previewHeight") or ph)
        if len(idx) != n or delta.size != n * 3 or preview.size != tw * th * 3:
            raise AiDustError("检测结果尺寸与预期不一致")
        delta = np.nan_to_num(delta.reshape(-1, 3), nan=0.0, posinf=0.0, neginf=0.0)
        preview = np.nan_to_num(preview.reshape(th, tw, 3), nan=0.0, posinf=0.0, neginf=0.0)
        return {
            "width": int(result_obj.get("width") or w),
            "height": int(result_obj.get("height") or h),
            "preview_width": tw,
            "preview_height": th,
            "pixels": n,
            "regions": int(result_obj.get("regions") or 0),
            "by_kind": result_obj.get("byKind") or {},
            "stats": result_obj.get("stats") or {},
            "provider": provider,
            "idx": idx,
            "delta": np.clip(delta, -1.25, 1.25).astype(np.float16),
            "preview": np.clip(preview, -1.25, 1.25).astype(np.float16),
        }
    finally:
        shutil.rmtree(work, ignore_errors=True)


# ---------------------------------------------------------------------------
# 增量结果的存储与渲染应用
# ---------------------------------------------------------------------------
MASK_ID_RE = re.compile(r"^[0-9a-f]{24}$")


def save_delta(root: str | Path, idx: np.ndarray, delta: np.ndarray,
               preview: np.ndarray) -> str:
    mid = secrets.token_hex(12)
    folder = Path(root) / "dust_masks"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{mid}.npz"
    tmp = folder / f".{mid}.tmp"
    with open(tmp, "wb") as fh:
        np.savez_compressed(fh, idx=np.asarray(idx, dtype=np.int32),
                            delta=np.asarray(delta, dtype=np.float16),
                            preview=np.asarray(preview, dtype=np.float16))
    os.replace(tmp, target)
    return mid


def load_delta(root: str | Path, mid: str) -> dict[str, np.ndarray] | None:
    if not MASK_ID_RE.fullmatch(str(mid or "")):
        return None
    target = Path(root) / "dust_masks" / f"{mid}.npz"
    if not target.is_file():
        return None
    try:
        with np.load(target, allow_pickle=False) as data:
            return {
                "idx": data["idx"].astype(np.int32, copy=True),
                "delta": data["delta"].astype(np.float16, copy=True),
                "preview": data["preview"].astype(np.float16, copy=True),
            }
    except Exception:  # noqa: BLE001
        return None


def _scale_of(arr: np.ndarray) -> float:
    if arr.dtype == np.uint8:
        return 255.0
    return 65535.0


def _resize_rgb(arr: np.ndarray, w: int, h: int) -> np.ndarray:
    if arr.shape[0] == h and arr.shape[1] == w:
        return arr.astype(np.float32, copy=False)
    from PIL import Image
    try:
        resample = Image.Resampling.BILINEAR
    except AttributeError:  # pragma: no cover
        resample = Image.BILINEAR
    chans: list[np.ndarray] = []
    for c in range(arr.shape[2]):
        im = Image.fromarray(np.ascontiguousarray(arr[..., c], dtype=np.float32), mode="F")
        chans.append(np.asarray(im.resize((w, h), resample), dtype=np.float32))
    return np.stack(chans, axis=-1)


def apply_delta(arr: np.ndarray, data: dict[str, Any], ai: dict[str, Any],
                *, flip: bool = False) -> np.ndarray:
    """把 AI 除尘的像素修补增量应用到当前渲染底图（保持 dtype 与通道数）。"""
    if arr is None or not isinstance(data, dict):
        return arr
    a = arr
    if not a.flags.c_contiguous:
        a = np.ascontiguousarray(a)
    h, w = a.shape[:2]
    full_w = int(ai.get("width") or 0)
    full_h = int(ai.get("height") or 0)
    dtype = a.dtype
    is_float = dtype not in (np.uint8, np.uint16)
    maxv = (1.0 if (is_float and (a.size == 0 or float(a.max()) <= 1.5)) else 255.0) if is_float \
        else _scale_of(a)
    idx = data.get("idx")
    delta = data.get("delta")
    if (h == full_h and w == full_w and idx is not None and delta is not None
            and len(idx) > 0 and len(delta) == len(idx)):
        ids = np.asarray(idx, dtype=np.int64)
        if flip and full_w > 0:
            y = np.floor_divide(ids, full_w)
            x = ids - y * full_w
            ids = y * full_w + (full_w - 1 - x)
        d = np.asarray(delta, dtype=np.float32)
        if a.ndim == 2:
            dl = d[:, 0] * 0.299 + d[:, 1] * 0.587 + d[:, 2] * 0.114
            flat = a.reshape(-1)
            vals = flat[ids].astype(np.float32) + dl * maxv
            flat[ids] = _finish_values(vals, dtype, maxv, is_float)
        else:
            flat = a.reshape(-1, a.shape[2])
            d3 = d
            if a.shape[2] == 1:
                d3 = (d[:, 0] * 0.299 + d[:, 1] * 0.587 + d[:, 2] * 0.114)[:, None]
            elif a.shape[2] > 3:
                d3 = np.zeros((len(idx), a.shape[2]), dtype=np.float32)
                d3[:, :3] = d
            vals = flat[ids].astype(np.float32) + d3 * maxv
            flat[ids] = _finish_values(vals, dtype, maxv, is_float)
        return a
    preview = data.get("preview")
    if preview is None:
        return arr
    pv = np.asarray(preview, dtype=np.float32)
    if flip:
        pv = pv[:, ::-1, :]
    pv = _resize_rgb(pv, w, h) * maxv
    if a.ndim == 2:
        dl = pv[..., 0] * 0.299 + pv[..., 1] * 0.587 + pv[..., 2] * 0.114
        return _finish_values(a.astype(np.float32) + dl, dtype, maxv, is_float)
    out = a.astype(np.float32)
    if out.shape[2] == 1:
        dl = pv[..., 0] * 0.299 + pv[..., 1] * 0.587 + pv[..., 2] * 0.114
        out[..., 0] += dl
    else:
        out[..., :3] += pv[..., :3]
    return _finish_values(out, dtype, maxv, is_float)


def _finish_values(vals: np.ndarray, dtype: Any, maxv: float, is_float: bool) -> np.ndarray:
    if is_float:
        return np.clip(vals, 0.0, maxv).astype(dtype)
    return np.clip(np.rint(vals), 0.0, maxv).astype(dtype)


def remove_delta(root: str | Path, mid: str) -> None:
    if MASK_ID_RE.fullmatch(str(mid or "")):
        try:
            (Path(root) / "dust_masks" / f"{mid}.npz").unlink(missing_ok=True)
        except OSError:
            pass
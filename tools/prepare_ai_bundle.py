"""准备随安装包内置的 AI 强力除尘离线组件目录。

把 PURE Neg、film-dust 与 OpenRevelare Models 运行时按官方 ``pureneg-<rev>-vN``
资产完整校验、解压并跑一遍真实推理自检，生成可直接释放到用户数据目录的
``components/`` 目录；构建安装包 / 便携版时再复制到 PyInstaller 的
``seed/components``。

用法（项目根目录）：
    python tools/prepare_ai_bundle.py
    python tools/prepare_ai_bundle.py --refresh
    python tools/prepare_ai_bundle.py --source <离线镜像目录>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / ".build"
BUNDLE_ROOT = BUILD / "ai_bundles"
sys.path.insert(0, str(ROOT))

from fcr import ai_dust  # noqa: E402


def _dir_size(path: Path) -> int:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def default_offline_source() -> Path | None:
    env = os.environ.get("FCR_PURENEG_OFFLINE_SRC", "").strip()
    if env:
        p = Path(env).expanduser().resolve()
        return p if p.is_dir() else None
    # 本地开发仓库：publish_v48912/FlexColor_Reborn 的外层项目 .build 下保留离线资产
    candidates = [
        ROOT.parents[2] / ".build" / "research_pureneg" / "openrel_assets" / "offline_src"
        if len(ROOT.parents) > 2 else None,
        ROOT / ".build" / "research_pureneg" / "openrel_assets" / "offline_src",
    ]
    for cand in candidates:
        if cand is not None and (cand / "components.json").is_file():
            return cand
    return None


def _bundle_valid(bundle: Path) -> bool:
    pointer = bundle / "components" / f"pureneg-active-{ai_dust.platform_key()}.json"
    if not pointer.is_file():
        return False
    try:
        meta = json.loads(pointer.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return False
    if str(meta.get("release") or "") != ai_dust.RELEASE:
        return False
    return ai_dust.is_installed(bundle)


def prepare_bundle(source: Path | None = None, *, refresh: bool = False, verbose: bool = True) -> Path:
    """返回包含 ``components/`` 的 bundle 根目录（可直接作为 seed 内容来源）。"""
    pk = ai_dust.platform_key()
    bundle = BUNDLE_ROOT / pk
    if not refresh and _bundle_valid(bundle):
        if verbose:
            print(f"AI bundle cache: {bundle / 'components'} ({_dir_size(bundle):,} bytes)")
        return bundle

    if source is None:
        source = default_offline_source()
    if source is not None and not (source / "components.json").is_file():
        raise SystemExit(f"离线组件源缺少 components.json：{source}")

    staging = BUILD / f"ai_bundle_stage_{pk}"
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True, exist_ok=True)
    old_env = os.environ.get("FCR_PURENEG_SOURCE_URL")
    try:
        if source is not None:
            os.environ["FCR_PURENEG_SOURCE_URL"] = source.resolve().as_uri()
        elif old_env:
            os.environ.pop("FCR_PURENEG_SOURCE_URL", None)

        def progress(stage: str, pct: float, msg: str) -> None:
            if verbose:
                print(f"  [ai-bundle {pct:5.1f}%] {stage}: {msg}", flush=True)

        res = ai_dust.install(staging, progress=progress, force=True)
        if not res.get("installed") or not ai_dust.is_installed(staging):
            raise SystemExit("内置 AI 组件安装自检未通过")
    finally:
        if old_env is None:
            os.environ.pop("FCR_PURENEG_SOURCE_URL", None)
        else:
            os.environ["FCR_PURENEG_SOURCE_URL"] = old_env

    src_comp = staging / "components"
    pointer_src = src_comp / f"pureneg-active-{pk}.json"
    meta = json.loads(pointer_src.read_text(encoding="utf-8"))
    comp_dir = src_comp / str(meta.get("dir") or "")
    if not comp_dir.is_dir():
        raise SystemExit("内置 AI 组件目录缺失")

    if bundle.exists():
        shutil.rmtree(bundle)
    bundle.mkdir(parents=True, exist_ok=True)
    shutil.copytree(comp_dir, bundle / "components" / comp_dir.name)
    shutil.copy2(pointer_src, bundle / "components" / pointer_src.name)
    # 只携带组件本体与 active 指针，不带 update-check 缓存，首次启动会重新检查上游。
    manifest = {
        "release": ai_dust.RELEASE,
        "revision": ai_dust.REVISION,
        "platform": pk,
        "dir": comp_dir.name,
        "files": sum(1 for f in (bundle / "components" / comp_dir.name).rglob("*") if f.is_file()),
        "bytes": _dir_size(bundle / "components" / comp_dir.name),
    }
    (bundle / "bundle-meta.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    if verbose:
        print(f"AI bundle ready: {bundle / 'components'} ({manifest['files']} files, {manifest['bytes']:,} bytes)")
        print(f"AI bundle meta sha256: {_sha256(bundle / 'bundle-meta.json')}")
    return bundle


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="", help="离线镜像目录（含 components.json 与三个官方压缩包）")
    ap.add_argument("--refresh", action="store_true", help="忽略缓存重新构建")
    args = ap.parse_args()
    src = Path(args.source).expanduser().resolve() if args.source else None
    prepare_bundle(src, refresh=args.refresh)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
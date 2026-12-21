"""在 macOS 上构建 FlexColor Reborn 原生 .app / .zip / .dmg。

只能在 macOS 上运行（PyInstaller 不能从 Windows/Linux 交叉编译 macOS 可执行文件）。
GitHub Actions 工作流 `.github/workflows/build-macos.yml` 会在 Apple Silicon 与
Intel 两种 runner 上分别运行本脚本。

产物（dist/）：
  FlexColor Reborn.app                        本地可双击运行的应用包
  FlexColor_Reborn_v<version>_macOS_<arch>.zip  ditto 打包的 .app 压缩包（保留符号链接/权限）
  FlexColor_Reborn_v<version>_macOS_<arch>.dmg  UDZO 磁盘映像（含 Applications 快捷方式）
  SHA256SUMS_macOS_<arch>.txt                  上面两个产物的 SHA-256

说明：没有 Apple Developer ID 时采用 ad-hoc 签名（codesign --sign -）。
首次打开需在 Finder 中右键 →「打开」，或执行：
  xattr -dr com.apple.quarantine "/Applications/FlexColor Reborn.app"
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / ".build"
DIST = ROOT / "dist"
APP_NAME = "FlexColor Reborn"
BUNDLE_ID = "io.github.zhoumengyang17.flexcolor-reborn"
MIN_MACOS = "11.0"

sys.path.insert(0, str(ROOT))
from fcr import __version__  # noqa: E402


def run(cmd: list[str], *, timeout: int = 900, cwd: Path | None = None) -> None:
    print(">", " ".join(str(c) for c in cmd), flush=True)
    proc = subprocess.run([str(c) for c in cmd], cwd=str(cwd or ROOT), timeout=timeout)
    if proc.returncode != 0:
        raise SystemExit(f"命令失败（退出码 {proc.returncode}）：{cmd[0]}")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def detect_arch() -> str:
    env = os.environ.get("FCR_MAC_ARCH", "").strip().lower()
    if env in ("arm64", "x64"):
        return env
    mach = platform.machine().lower()
    if mach in ("arm64", "aarch64"):
        return "arm64"
    if mach in ("x86_64", "amd64"):
        return "x64"
    raise SystemExit(f"无法识别的 macOS 架构：{platform.machine()}")


def pyi_args(name: str, distpath: Path, workpath: Path, icon: Path | None) -> list[str]:
    data = [
        (ROOT / "fcr" / "web", "fcr/web"),
        (ROOT / "assets" / "demo_scene.jpg", "seed/assets"),
        (ROOT / "examples" / "demo_848.fff", "seed/examples"),
        (ROOT / "examples" / "demo_848.scan.json", "seed/examples"),
    ]
    for src, _ in data:
        if not src.exists():
            raise SystemExit(f"缺少打包资源：{src}")
    args = [
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
        "--windowed", "--noupx", "--name", name,
        "--distpath", str(distpath), "--workpath", str(workpath),
        "--specpath", str(BUILD),
    ]
    if icon and icon.is_file():
        args += ["--icon", str(icon)]
    for src, dest in data:
        args += ["--add-data", f"{src}{os.pathsep}{dest}"]
    args += ["--exclude-module", "tkinter", str(ROOT / "tools" / "desktop_entry.py")]
    return args


def update_info_plist(app: Path, arch: str, icns_name: str) -> None:
    plist_path = app / "Contents" / "Info.plist"
    info = plistlib.loads(plist_path.read_bytes())
    info.update({
        "CFBundleIdentifier": BUNDLE_ID,
        "CFBundleName": APP_NAME,
        "CFBundleDisplayName": APP_NAME,
        "CFBundleShortVersionString": __version__,
        "CFBundleVersion": __version__,
        "CFBundleIconFile": icns_name,
        "LSMinimumSystemVersion": MIN_MACOS,
        "LSApplicationCategoryType": "public.app-category.graphics-design",
        "NSHighResolutionCapable": True,
        "NSRequiresAquaSystemAppearance": False,
        "CFBundleDevelopmentRegion": "zh_CN",
        "FCRBuildArch": arch,
    })
    info.setdefault("LSEnvironment", {})
    plist_path.write_bytes(plistlib.dumps(info, fmt=plistlib.FMT_XML, sort_keys=False))


def copy_bundle_docs(app: Path) -> None:
    res = app / "Contents" / "Resources"
    res.mkdir(parents=True, exist_ok=True)
    for rel in ("README.md", "LICENSE", "CHANGELOG.md", "THIRD-PARTY-NOTICES.md",
                "docs/DENSITY_PRINCIPLES.md", "docs/COMPATIBILITY.md"):
        src = ROOT / rel
        if src.is_file():
            dst = res / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)


def sign_app(app: Path) -> None:
    # 先移除扩展属性，避免签名后被额外的 xattr 破坏
    run(["xattr", "-cr", str(app)])
    run(["codesign", "--force", "--deep", "--sign", "-", str(app)])
    run(["codesign", "--verify", "--deep", "--strict", "--verbose=2", str(app)])


def make_zip(app: Path, out_zip: Path) -> None:
    if out_zip.exists():
        out_zip.unlink()
    # 必须用 ditto 保留 .app 内的符号链接、框架结构与可执行权限
    run(["ditto", "-c", "-k", "--sequesterRsrc", "--keepParent", str(app), str(out_zip)])
    if not out_zip.is_file() or out_zip.stat().st_size < 1024:
        raise SystemExit("zip 生成失败")


def make_dmg(app: Path, out_dmg: Path, arch: str) -> None:
    staging = BUILD / f"dmg_staging_{arch}"
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    shutil.copytree(app, staging / app.name, symlinks=True)
    link = staging / "Applications"
    if not link.exists() and not link.is_symlink():
        link.symlink_to("/Applications")
    if out_dmg.exists():
        out_dmg.unlink()
    run([
        "hdiutil", "create", "-volname", f"{APP_NAME} {__version__}",
        "-srcfolder", str(staging), "-ov", "-format", "UDZO", str(out_dmg),
    ])
    if not out_dmg.is_file() or out_dmg.stat().st_size < 1024:
        raise SystemExit("dmg 生成失败")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--arch", choices=["arm64", "x64"], default=None,
                    help="产物命名用架构标签（默认按当前机器自动识别）")
    ap.add_argument("--skip-dmg", action="store_true")
    ap.add_argument("--skip-zip", action="store_true")
    ap.add_argument("--no-sign", action="store_true", help="跳过 ad-hoc 签名（仅调试）")
    ap.add_argument("--allow-non-macos", action="store_true", help=argparse.SUPPRESS)
    args = ap.parse_args()
    if sys.platform != "darwin" and not args.allow_non_macos:
        raise SystemExit("build_macos.py 只能在 macOS 上运行（macOS 产物必须由 macOS 构建）。")
    if __version__ != "4.8.13.1":
        raise SystemExit(f"macOS 版本号异常：{__version__!r}（应为 4.8.13.1）")

    arch = args.arch or detect_arch()
    DIST.mkdir(parents=True, exist_ok=True)

    # 重新生成图标（macOS 上有 iconutil，可产出 .icns）
    run([sys.executable, str(ROOT / "tools" / "make_icon.py")])
    icns = ROOT / "assets" / "flexcolor_reborn.icns"
    if not icns.is_file():
        print("警告：未生成 assets/flexcolor_reborn.icns，应用将使用 PyInstaller 默认图标")

    distpath = BUILD / "pyi_macos_dist"
    workpath = BUILD / "pyi_macos_build"
    for p in (distpath, workpath):
        if p.exists():
            shutil.rmtree(p)
    run(pyi_args(APP_NAME, distpath, workpath, icns))

    app = distpath / f"{APP_NAME}.app"
    if not app.is_dir():
        raise SystemExit(f"未找到 PyInstaller 产物目录：{app}")

    icns_name = "flexcolor_reborn.icns" if icns.is_file() else "icon-windowed.icns"
    if icns.is_file():
        shutil.copy2(icns, app / "Contents" / "Resources" / icns_name)
    update_info_plist(app, arch, icns_name)
    copy_bundle_docs(app)
    if not args.no_sign:
        sign_app(app)

    exe = app / "Contents" / "MacOS" / APP_NAME
    if not exe.is_file():
        # 兜底：CFBundleExecutable 与预期不同时按 Info.plist 查找
        info = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())
        exe = app / "Contents" / "MacOS" / str(info.get("CFBundleExecutable", ""))
        if not exe.is_file():
            raise SystemExit("未找到 .app 可执行入口")

    # 把最终 .app 复制到 dist/ 供人工直接双击
    dist_app = DIST / app.name
    if dist_app.exists():
        shutil.rmtree(dist_app)
    shutil.copytree(app, dist_app, symlinks=True)

    artifacts: list[Path] = []
    if not args.skip_zip:
        out_zip = DIST / f"FlexColor_Reborn_v{__version__}_macOS_{arch}.zip"
        make_zip(dist_app, out_zip)
        artifacts.append(out_zip)
    if not args.skip_dmg:
        out_dmg = DIST / f"FlexColor_Reborn_v{__version__}_macOS_{arch}.dmg"
        make_dmg(dist_app, out_dmg, arch)
        artifacts.append(out_dmg)

    lines = [f"{sha256(p)}  {p.name}" for p in artifacts]
    sums = DIST / f"SHA256SUMS_macOS_{arch}.txt"
    sums.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("artifacts:")
    for p in [dist_app, *artifacts, sums]:
        print(f"  {p} ({p.stat().st_size if p.is_file() else 0:,} bytes)")
    print(json.dumps({"version": __version__, "arch": arch, "bundle_id": BUNDLE_ID}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
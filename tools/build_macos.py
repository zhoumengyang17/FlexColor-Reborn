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
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / ".build"
DIST = ROOT / "dist"
APP_NAME = "FlexColor Reborn"
BUNDLE_ID = "io.github.zhoumengyang17.flexcolor-reborn"
# 与 .github/workflows/build-macos.yml 中 NumPy wheel 的最低平台标签保持一致：
# arm64 使用 macosx_11_0_arm64，x64 使用 macosx_10_13_x86_64（整体声明 11.0）。
MIN_MACOS = "11.0"
# 可选内置 AI 除尘组件含官方 Node.js 24 与原生模块；实测上游 image-codec 与 filmdust.node 最低要求 macOS 14.0。
# 主程序仍支持 macOS 11.0，仅内置 AI 运行时部分允许到 14.0；未内置（在线安装）时无此限制。
AI_COMPONENTS_MIN_MACOS = "14.0"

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


def _ver_tuple(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split(".") if part.isdigit())


def _ver_cmp(a: tuple[int, ...], b: tuple[int, ...]) -> int:
    n = max(len(a), len(b))
    aa = a + (0,) * (n - len(a))
    bb = b + (0,) * (n - len(b))
    return (aa > bb) - (aa < bb)


def parse_otool_min_versions(output: str) -> list[str]:
    """从 `otool -l` 文本中提取 LC_BUILD_VERSION.minos / LC_VERSION_MIN_MACOSX.version。

    忽略 LC_SOURCE_VERSION 等同名 `version` 字段，避免把源码版本误当成最低系统版本。
    """
    versions: list[str] = []
    current_cmd: str | None = None
    for raw in output.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("cmd "):
            current_cmd = line.split(None, 1)[1].strip()
            continue
        if current_cmd == "LC_BUILD_VERSION":
            m = re.fullmatch(r"minos\s+(\d+(?:\.\d+)*)", line)
            if m:
                versions.append(m.group(1))
                current_cmd = None
        elif current_cmd == "LC_VERSION_MIN_MACOSX":
            m = re.fullmatch(r"version\s+(\d+(?:\.\d+)*)", line)
            if m:
                versions.append(m.group(1))
                current_cmd = None
    return versions


def _is_macho(path: Path) -> bool:
    try:
        with path.open("rb") as fh:
            magic = fh.read(4)
    except OSError:
        return False
    return magic in {
        b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe", b"\xfe\xed\xfa\xcf", b"\xfe\xed\xfa\xce",
        b"\xca\xfe\xba\xbe", b"\xbe\xba\xfe\xca", b"\xca\xfe\xba\xbf", b"\xbf\xba\xfe\xca",
    }


def verify_bundle_min_macos(app: Path) -> None:
    """确保 `.app` 内所有 Mach-O 的最低系统版本都不高于 Info.plist 声明值。"""
    info = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())
    declared = str(info.get("LSMinimumSystemVersion", ""))
    if declared != MIN_MACOS:
        raise SystemExit(f"Info.plist 最低系统版本异常：{declared!r}（应为 {MIN_MACOS}）")
    ceiling = _ver_tuple(MIN_MACOS)
    ai_ceiling = _ver_tuple(AI_COMPONENTS_MIN_MACOS)
    checked = 0
    ai_checked = 0
    missing: list[str] = []
    bad: list[tuple[str, list[str]]] = []
    bad_ai: list[tuple[str, list[str]]] = []
    for path in sorted(app.rglob("*")):
        if path.is_symlink() or not path.is_file() or not _is_macho(path):
            continue
        rel = str(path.relative_to(app)).replace("\\", "/")
        in_ai_runtime = "/seed/components/" in f"/{rel}/"
        if in_ai_runtime:
            ai_checked += 1
        else:
            checked += 1
        out = subprocess.run(
            ["otool", "-l", str(path)], capture_output=True, text=True, check=True,
        ).stdout
        versions = parse_otool_min_versions(out)
        if not versions:
            missing.append(rel)
            continue
        if in_ai_runtime:
            if any(_ver_cmp(_ver_tuple(v), ai_ceiling) > 0 for v in versions):
                bad_ai.append((rel, versions))
        elif any(_ver_cmp(_ver_tuple(v), ceiling) > 0 for v in versions):
            bad.append((rel, versions))
    if missing:
        raise SystemExit("无法读取以下 Mach-O 的最低 macOS 版本：\n  " + "\n  ".join(missing[:20]))
    if bad:
        details = "\n".join(f"  {rel}: {', '.join(vs)}" for rel, vs in bad[:20])
        raise SystemExit(
            f"以下 Mach-O 的最低 macOS 版本高于 Info.plist 声明值 {MIN_MACOS}：\n{details}\n"
            "请检查 NumPy 是否安装了面向更低部署目标的 macOS wheel。"
        )
    if bad_ai:
        details = "\n".join(f"  {rel}: {', '.join(vs)}" for rel, vs in bad_ai[:20])
        raise SystemExit(
            f"以下内置 AI 组件 Mach-O 的最低 macOS 版本高于 {AI_COMPONENTS_MIN_MACOS}：\n{details}"
        )
    print(
        f"最低系统版本检查通过：{checked} 个主程序 Mach-O 均 <= macOS {MIN_MACOS}；"
        f"{ai_checked} 个内置 AI 运行时 Mach-O 均 <= macOS {AI_COMPONENTS_MIN_MACOS}"
    )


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


def pyi_args(name: str, distpath: Path, workpath: Path, icon: Path | None,
             bundle_components: Path | None = None) -> list[str]:
    data = [
        (ROOT / "fcr" / "web", "fcr/web"),
        (ROOT / "assets" / "demo_scene.jpg", "seed/assets"),
        (ROOT / "examples" / "demo_848.fff", "seed/examples"),
        (ROOT / "examples" / "demo_848.scan.json", "seed/examples"),
    ]
    if bundle_components is not None:
        data.append((bundle_components, "seed/components"))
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
    ap.add_argument("--bundle-ai", action="store_true", help="把当前架构的 AI 除尘三件套离线组件打进 .app")
    ap.add_argument("--allow-non-macos", action="store_true", help=argparse.SUPPRESS)
    args = ap.parse_args()
    if sys.platform != "darwin" and not args.allow_non_macos:
        raise SystemExit("build_macos.py 只能在 macOS 上运行（macOS 产物必须由 macOS 构建）。")
    if __version__ != "4.8.13.14":
        raise SystemExit(f"macOS 版本号异常：{__version__!r}（应为 4.8.13.14）")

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
    bundle_components: Path | None = None
    if args.bundle_ai:
        sys.path.insert(0, str(ROOT / "tools"))
        from prepare_ai_bundle import prepare_bundle  # noqa: PLC0415
        bundle_components = prepare_bundle(verbose=True) / "components"
    run(pyi_args(APP_NAME, distpath, workpath, icns, bundle_components))

    app = distpath / f"{APP_NAME}.app"
    if not app.is_dir():
        raise SystemExit(f"未找到 PyInstaller 产物目录：{app}")

    icns_name = "flexcolor_reborn.icns" if icns.is_file() else "icon-windowed.icns"
    if icns.is_file():
        shutil.copy2(icns, app / "Contents" / "Resources" / icns_name)
    update_info_plist(app, arch, icns_name)
    copy_bundle_docs(app)
    verify_bundle_min_macos(app)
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
    sums.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print("artifacts:")
    for p in [dist_app, *artifacts, sums]:
        print(f"  {p} ({p.stat().st_size if p.is_file() else 0:,} bytes)")
    print(json.dumps({"version": __version__, "arch": arch, "bundle_id": BUNDLE_ID}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
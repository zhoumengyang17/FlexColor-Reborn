"""构建 FlexColor Reborn 绿色便携版（无需安装，双击即用）。

产物：
  dist/FlexColor_Reborn_Portable_v<version>.exe       单文件便携版（推荐，双击即开）
  dist/FlexColor_Reborn_Portable_v<version>/          文件夹便携版（启动更快）
  dist/FlexColor_Reborn_Portable_v<version>.zip       文件夹便携版压缩包

便携版通过 portable.flag 标记启用：数据目录为 exe 同级的 FlexColor_Reborn_Data，
不写注册表、不创建快捷方式、不读取不存在的安装目录。
"""
from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / ".build"
DIST = ROOT / "dist"

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fcr import __version__  # noqa: E402
from prepare_ai_bundle import prepare_bundle  # noqa: E402


def run(cmd: list[str], *, timeout: int = 900) -> None:
    print(">", " ".join(str(c) for c in cmd))
    proc = subprocess.run(cmd, cwd=str(ROOT), timeout=timeout)
    if proc.returncode != 0:
        raise SystemExit(f"命令失败（退出码 {proc.returncode}）")


def pyi_python() -> str:
    cand = BUILD / "venv" / "Scripts" / "python.exe"
    return str(cand) if cand.is_file() else sys.executable


def common_args(name: str, distpath: Path, workpath: Path,
                bundle_components: Path | None = None) -> list[str]:
    root = str(ROOT)
    icon = ROOT / "assets" / "flexcolor_reborn.ico"
    if not icon.is_file():
        run([sys.executable, str(ROOT / "tools" / "make_icon.py")])
    args = [
        pyi_python(), "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed", "--noupx",
        "--name", name,
        "--icon", str(icon),
        "--version-file", str(ROOT / "tools" / "version_info.txt"),
        "--distpath", str(distpath),
        "--workpath", str(workpath),
        "--specpath", str(BUILD),
        "--add-data", f"{root}\\fcr\\web;fcr/web",
        "--add-data", f"{root}\\assets\\demo_scene.jpg;seed/assets",
        "--add-data", f"{root}\\examples\\demo_848.fff;seed/examples",
        "--add-data", f"{root}\\examples\\demo_848.scan.json;seed/examples",
    ]
    if bundle_components is not None:
        args += ["--add-data", f"{bundle_components};seed/components"]
    args += ["--exclude-module", "tkinter"]
    return args


def build_onedir_folder(bundle_components: Path | None = None) -> Path:
    distpath = BUILD / "pyi_portable_dist"
    workpath = BUILD / "pyi_portable_build"
    if distpath.exists():
        shutil.rmtree(distpath)
    run(common_args("FlexColorReborn", distpath, workpath, bundle_components)
        + [str(ROOT / "tools" / "desktop_entry.py")])

    name = f"FlexColor_Reborn_Portable_v{__version__}"
    out_dir = DIST / name
    if out_dir.exists():
        shutil.rmtree(out_dir)
    shutil.copytree(distpath / "FlexColorReborn", out_dir)
    (out_dir / "portable.flag").write_text(
        f"FlexColor Reborn Portable {__version__}\n", encoding="utf-8"
    )
    (out_dir / "使用说明.txt").write_text(
        f"""FlexColor Reborn {__version__} · 绿色便携版

1. 直接双击本文件夹里的 FlexColorReborn.exe 即可打开，无需安装。
2. 首次运行会自动在本文件夹内创建 FlexColor_Reborn_Data\\data，
   用于保存示例、导出文件、同卷设置与浏览器配置；整个文件夹可拷走。
3. 不写注册表、不创建快捷方式、不占用系统 Python。
4. 关闭应用窗口后本地服务自动退出。
5. 需要继续调色/看原理说明时，查看同目录 docs\\DENSITY_PRINCIPLES.md 或应用内“帮助 → 去色罩原理与依据”。

注意：若把本文件夹放到只读目录（如光盘），请先复制到可写磁盘再运行。
""",
        encoding="utf-8-sig",
    )
    for rel in ("README.md", "LICENSE", "CHANGELOG.md", "docs/DENSITY_PRINCIPLES.md"):
        src = ROOT / rel
        if src.is_file():
            dst = out_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)

    out_zip = DIST / f"{name}.zip"
    if out_zip.exists():
        out_zip.unlink()
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in sorted(out_dir.rglob("*")):
            if f.is_file():
                z.write(f, f"{name}/" + f.relative_to(out_dir).as_posix())
    with zipfile.ZipFile(out_zip) as z:
        bad = z.testzip()
        if bad:
            raise SystemExit(f"便携版 zip 校验失败：{bad}")
    print(f"portable folder: {out_dir}")
    print(f"portable zip: {out_zip} ({out_zip.stat().st_size:,} bytes)")
    return out_dir


def build_onefile(bundle_components: Path | None = None) -> Path:
    distpath = BUILD / "pyi_onefile_dist"
    workpath = BUILD / "pyi_onefile_build"
    if distpath.exists():
        shutil.rmtree(distpath)
    marker = BUILD / "portable.flag"
    marker.write_text(f"FlexColor Reborn Portable {__version__}\n", encoding="utf-8")
    args = common_args("FlexColorRebornOne", distpath, workpath, bundle_components)
    args = args[:args.index("--name")] + ["--onefile"] + args[args.index("--name"):]
    args += ["--add-data", f"{marker};.", str(ROOT / "tools" / "desktop_entry.py")]
    run(args)

    out_exe = DIST / f"FlexColor_Reborn_Portable_v{__version__}.exe"
    shutil.copy2(distpath / "FlexColorRebornOne.exe", out_exe)
    print(f"portable onefile exe: {out_exe} ({out_exe.stat().st_size:,} bytes)")
    return out_exe


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-onedir", action="store_true", help="只构建单文件便携版")
    ap.add_argument("--skip-onefile", action="store_true", help="只构建文件夹/压缩包便携版")
    ap.add_argument("--no-bundle-ai", action="store_true", help="不把 AI 除尘三件套离线组件打进便携版")
    args = ap.parse_args()
    DIST.mkdir(parents=True, exist_ok=True)
    bundle_components: Path | None = None
    if not args.no_bundle_ai:
        bundle_components = prepare_bundle(verbose=True) / "components"
    if not args.skip_onedir:
        build_onedir_folder(bundle_components)
    if not args.skip_onefile:
        exe = build_onefile(bundle_components)
        print("sha256", exe.name, sha256(exe))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
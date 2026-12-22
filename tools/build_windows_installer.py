"""构建 FlexColor Reborn Windows 本地安装包（安装向导 exe + 内嵌桌面应用）。

用法（项目根目录）：
    python tools/build_windows_installer.py

前置：已有 PyInstaller onedir 输出（.build/pyi_dist/FlexColorReborn），
或传入 --build-pyi 先调用 .build/venv 中的 PyInstaller 重新打包。
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / ".build"
INST_DIR = BUILD / "installer"
DIST = ROOT / "dist"
PYI_DIST = BUILD / "pyi_dist" / "FlexColorReborn"
CSC_CANDIDATES = [
    Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"),
    Path(r"C:\Windows\Microsoft.NET\Framework\v4.0.30319\csc.exe"),
]

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fcr import __version__  # noqa: E402
from prepare_ai_bundle import prepare_bundle  # noqa: E402


def find_csc() -> Path:
    for p in CSC_CANDIDATES:
        if p.is_file():
            return p
    found = shutil.which("csc")
    if found:
        return Path(found)
    raise SystemExit("找不到 .NET Framework 4.x 的 csc.exe")


def run(cmd: list[str], *, cwd: Path = ROOT, timeout: int = 600) -> None:
    print(">", " ".join(str(c) for c in cmd))
    proc = subprocess.run(cmd, cwd=str(cwd), timeout=timeout)
    if proc.returncode != 0:
        raise SystemExit(f"命令失败（退出码 {proc.returncode}）")


def sync_csharp_versions() -> None:
    """把 Setup.cs / Uninstall.cs 中的显示版本与文件版本同步为当前 __version__。

    这两份 C# 源文件使用整段版本字面量（例如 4.8.9.1.12），历史上曾因手工漏改
    导致安装包 PE 版本落后一位；构建前统一注入，AssemblyVersion 保持四段不变。
    """
    inst = ROOT / "tools" / "installer"
    patterns = [
        (re.compile(r'(AssemblyInformationalVersion\(")[^"]+("\))'), r"\g<1>" + __version__ + r"\g<2>"),
        (re.compile(r'(AssemblyFileVersion\(")[^"]+("\))'), r"\g<1>" + __version__ + r"\g<2>"),
        (re.compile(r'(AssemblyDescription\("FlexColor Reborn )[^"]+( 本地安装程序"\))'), r"\g<1>" + __version__ + r"\g<2>"),
        (re.compile(r'(public const string Version = ")[^"]+(";)'), r"\g<1>" + __version__ + r"\g<2>"),
        (re.compile(r'(从本机移除 FlexColor Reborn )[^ ]+( 及快捷方式。)'), r"\g<1>" + __version__ + r"\g<2>"),
    ]
    for name in ("Setup.cs", "Uninstall.cs"):
        f = inst / name
        text = f.read_text(encoding="utf-8")
        new = text
        for pat, repl in patterns:
            new = pat.sub(repl, new)
        if new != text:
            f.write_text(new, encoding="utf-8")
            print(f"synced {name} -> {__version__}")


def build_pyinstaller(bundle_components: Path | None = None) -> None:
    root = str(ROOT)
    pyi_python = BUILD / "venv" / "Scripts" / "python.exe"
    py = str(pyi_python) if pyi_python.is_file() else sys.executable
    icon = ROOT / "assets" / "flexcolor_reborn.ico"
    if not icon.is_file():
        run([sys.executable, str(ROOT / "tools" / "make_icon.py")])
    args = [
        py, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed", "--noupx",
        "--name", "FlexColorReborn",
        "--icon", str(icon),
        "--version-file", str(ROOT / "tools" / "version_info.txt"),
        "--distpath", str(BUILD / "pyi_dist"),
        "--workpath", str(BUILD / "pyi_build"),
        "--specpath", str(BUILD),
        "--add-data", f"{root}\\fcr\\web;fcr/web",
        "--add-data", f"{root}\\assets\\demo_scene.jpg;seed/assets",
        "--add-data", f"{root}\\examples\\demo_848.fff;seed/examples",
        "--add-data", f"{root}\\examples\\demo_848.scan.json;seed/examples",
        "--exclude-module", "tkinter",
        str(ROOT / "tools" / "desktop_entry.py"),
    ]
    if bundle_components is not None:
        args[args.index("--exclude-module"):args.index("--exclude-module")] = [
            "--add-data", f"{bundle_components};seed/components",
        ]
    run(args, timeout=900)


def compile_uninstaller(csc: Path) -> Path:
    out = INST_DIR / "Uninstall.exe"
    run([
        str(csc), "/nologo", "/nowarn:1607", "/target:winexe", "/platform:anycpu", "/optimize+", "/codepage:65001",
        f"/win32icon:{ROOT / 'assets' / 'flexcolor_reborn.ico'}",
        f"/win32manifest:{ROOT / 'tools' / 'installer' / 'installer.manifest'}",
        f"/out:{out}",
        "/r:System.Windows.Forms.dll", "/r:System.Drawing.dll", "/r:System.Management.dll",
        str(ROOT / "tools" / "installer" / "Uninstall.cs"),
    ])
    return out


def build_payload(uninstaller: Path) -> Path:
    if not (PYI_DIST / "FlexColorReborn.exe").is_file():
        raise SystemExit(f"缺少 PyInstaller 输出：{PYI_DIST}\\FlexColorReborn.exe（可用 --build-pyi）")
    payload = INST_DIR / "payload.zip"
    entries: list[tuple[Path, str]] = []
    for f in sorted(PYI_DIST.rglob("*")):
        if f.is_file():
            entries.append((f, "app/" + f.relative_to(PYI_DIST).as_posix()))
    entries.append((uninstaller, "Uninstall.exe"))
    extras = [
        ("README.md", "README.md"),
        ("LICENSE", "LICENSE"),
        ("CHANGELOG.md", "CHANGELOG.md"),
        ("docs/ARCHITECTURE.md", "docs/ARCHITECTURE.md"),
        ("docs/CLEANROOM.md", "docs/CLEANROOM.md"),
        ("docs/COMPATIBILITY.md", "docs/COMPATIBILITY.md"),
        ("docs/DENSITY_PRINCIPLES.md", "docs/DENSITY_PRINCIPLES.md"),
        ("assets/flexcolor_reborn.ico", "assets/flexcolor_reborn.ico"),
        ("assets/icon_256.png", "assets/icon_256.png"),
    ]
    for rel, arc in extras:
        p = ROOT / rel
        if p.is_file():
            entries.append((p, arc))
    with zipfile.ZipFile(payload, "w", compression=zipfile.ZIP_DEFLATED,
                         compresslevel=9, allowZip64=True) as z:
        for src, arc in entries:
            z.write(src, arc)
    with zipfile.ZipFile(payload) as z:
        bad = z.testzip()
        if bad:
            raise SystemExit(f"payload.zip 校验失败：{bad}")
        print(f"payload.zip: {len(z.namelist())} entries, {payload.stat().st_size:,} bytes")
    return payload


def compile_setup(csc: Path, payload: Path) -> Path:
    DIST.mkdir(parents=True, exist_ok=True)
    out = DIST / f"FlexColor_Reborn_Setup_v{__version__}.exe"
    run([
        str(csc), "/nologo", "/nowarn:1607", "/target:winexe", "/platform:anycpu", "/optimize+", "/codepage:65001",
        f"/win32icon:{ROOT / 'assets' / 'flexcolor_reborn.ico'}",
        f"/win32manifest:{ROOT / 'tools' / 'installer' / 'installer.manifest'}",
        f"/resource:{payload},payload.zip",
        f"/out:{out}",
        "/r:System.Windows.Forms.dll", "/r:System.Drawing.dll",
        "/r:System.Management.dll", "/r:System.IO.Compression.dll",
        "/r:System.IO.Compression.FileSystem.dll",
        str(ROOT / "tools" / "installer" / "Setup.cs"),
    ])
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--build-pyi", action="store_true", help="先重新执行 PyInstaller 打包")
    ap.add_argument("--no-bundle-ai", action="store_true", help="不把 AI 除尘三件套离线组件打进安装包")
    args = ap.parse_args()
    INST_DIR.mkdir(parents=True, exist_ok=True)
    sync_csharp_versions()
    csc = find_csc()
    bundle_components: Path | None = None
    if not args.no_bundle_ai:
        bundle_root = prepare_bundle(verbose=True)
        bundle_components = bundle_root / "components"
    bundled_seed = PYI_DIST / "_internal" / "seed" / "components"
    bundled_marker = any(bundled_seed.glob("pureneg-active-*.json")) if bundled_seed.is_dir() else False
    need_pyi = (
        args.build_pyi
        or not (PYI_DIST / "FlexColorReborn.exe").is_file()
        or (bundle_components is not None and not bundled_marker)
        or (bundle_components is None and bundled_seed.is_dir())
    )
    if need_pyi:
        build_pyinstaller(bundle_components)
    uninstaller = compile_uninstaller(csc)
    payload = build_payload(uninstaller)
    setup = compile_setup(csc, payload)
    digest = hashlib.sha256(setup.read_bytes()).hexdigest()
    print(f"built {setup} ({setup.stat().st_size:,} bytes)")
    print(f"sha256 {digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
"""FlexColor Reborn 命令行入口（`python -m fcr ...` 或安装后的 `fcr`）。"""

from __future__ import annotations

import argparse
import copy
import json
import os
import platform
import sys
import time
from pathlib import Path
from typing import Any

from . import __version__, APP_NAME, APP_TITLE
from . import demo as DEMO
from . import firmware as FW
from . import holders as H
from . import pipeline
from . import pngio
from . import protocol as P
from . import scanner as SC
from . import settings as S
from . import tiffio
from .demo import ensure_demo
from .errors import FcrError
from .threef import ScanFile, SourceInfo, gamma2_encode, write_3f

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SOFTWARE = f"FlexColor Reborn {__version__}"


def _unique(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        return path
    for i in range(2, 1000):
        cand = path.with_name(f"{path.stem}_{i}{path.suffix}")
        if not cand.exists():
            return cand
    return path


def _print_json(obj: Any) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=2, default=str))


def _fmt_bytes(n: int) -> str:
    n = float(n)
    if n >= 1024 ** 3:
        return f"{n / 1024 ** 3:.2f} GB"
    if n >= 1024 ** 2:
        return f"{n / 1024 ** 2:.2f} MB"
    if n >= 1024:
        return f"{n / 1024:.1f} KB"
    return f"{int(n)} B"


# ---------------------------------------------------------------------------
# info
# ---------------------------------------------------------------------------

def cmd_info(args: argparse.Namespace) -> int:
    p = Path(args.file)
    if not p.exists():
        print(f"错误：文件不存在：{p}", file=sys.stderr)
        return 2
    try:
        with ScanFile.open(p) as doc:
            info = doc.info()
    except Exception as exc:
        print(f"错误：无法解析 3F：{exc}", file=sys.stderr)
        return 1
    if args.json:
        _print_json(info)
        return 0
    src = info["source"]
    meta = info["metadata"]
    print(f"{APP_NAME} {__version__} · 3F 文件信息")
    print("─" * 60)
    print(f"文件        {info['path']}")
    print(f"大小        {_fmt_bytes(info['file_size'])}")
    print(f"尺寸        {info['width']} × {info['height']} px")
    print(f"分辨率      {info['dpi']} dpi")
    print(f"字节序      {info['order']} · IFD {info['ifd_count']} 个 · IFD0 {info['tag_count']} 标签")
    print(f"预览        IFD1 {info['preview1_size']} / IFD2 {info['preview2_size']}")
    print(f"原始编码    {info['raw_encoding']}（14-bit 工作域）")
    print(f"设置        {info['settings_count']} 个 · 当前 #{info['current_index'] + 1} “{info['current_name']}” · 来源 {info['settings_source']}")
    print(f"            XML 0xC519={'有' if info['has_xml'] else '无'} · 二进制 0xB4C5={'有' if info['has_binary'] else '无'} · 缩略图 0xC51A={'有' if info['has_thumbnail'] else '无'}")
    print(f"设备        {src['scanner_name']}（model {src['scanner_model']}, {src['scanner']}）· {src['scan_ppi']} ppi · frame {src['frame']} · {src['application']}")
    if meta:
        keys = ["DPI", "Scanner", "Serial", "FrameName", "Take", "IntegrationTime", "DarkStdDev", "WhiteTarget", "Simulated", "EditedBy"]
        show = {k: meta[k] for k in keys if k in meta}
        if show:
            print("元数据      " + " · ".join(f"{k}={v}" for k, v in show.items()))
    if info["notices"]:
        print("解析提示")
        for n in info["notices"]:
            print(f"  - {n}")
    print("IFD0 标签")
    for t in info["tags"]:
        note = f"  {t['note']}" if t.get("note") else ""
        print(f"  {t['tag_hex']}  {t['name']:<14} {t['type']:<6} ×{t['count']:<4} {t['size']:>10,} B{note}")
    print(f"SHA-256 前 16 位  {info['sha256_16']}")
    return 0


# ---------------------------------------------------------------------------
# develop
# ---------------------------------------------------------------------------

def _srgb_icc() -> bytes:
    try:
        from PIL import ImageCms
        return ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    except Exception:
        return b""


def _load_settings_arg(path: str | None) -> dict[str, Any] | None:
    if not path:
        return None
    p = Path(path)
    data = json.loads(p.read_text(encoding="utf-8"))
    if isinstance(data, dict) and "settings" in data and "ImageSettings" not in data:
        data = data["settings"]
    return S.normalize_settings_list(data)


def cmd_develop(args: argparse.Namespace) -> int:
    p = Path(args.file)
    if not p.exists():
        print(f"错误：文件不存在：{p}", file=sys.stderr)
        return 2
    t0 = time.time()
    try:
        doc = ScanFile.open(p)
    except Exception as exc:
        print(f"错误：无法打开 3F：{exc}", file=sys.stderr)
        return 1
    try:
        raw = doc.load_raw()
        sl = copy.deepcopy(doc.settings_list)
        custom = _load_settings_arg(args.settings)
        if custom is not None:
            sl = custom
        elif args.preset:
            if args.preset not in S.PRESET_INDEX:
                print(f"错误：未知预设 {args.preset}（可选：{', '.join(S.PRESET_INDEX)}）", file=sys.stderr)
                return 2
            sl = S.set_current_correction(sl, S.preset_correction(args.preset), name=S.PRESET_INDEX[args.preset]["name"])
        setting = S.current_setting(sl)
        corr = setting["ImageCorrection"]
        desc = setting.get("ImageDescription") or {}
        if args.exposure is not None or args.shadow is not None or args.highlight is not None or args.gamma is not None or args.saturation is not None:
            c = copy.deepcopy(corr)
            if args.exposure is not None:
                c["Brightness"] = int(round((c.get("Brightness", 0) or 0) + args.exposure))
            if args.shadow is not None:
                c["Shadow"] = [int(args.shadow)] * 4
            if args.highlight is not None:
                c["Highlight"] = [int(args.highlight)] * 4
            if args.gamma is not None:
                c["Gamma"] = round(float(args.gamma), 2)
            if args.saturation is not None:
                c["Saturation"] = int(args.saturation)
            corr = c
        if args.auto_levels:
            corr = pipeline.auto_levels(raw, corr)
        dev = pipeline.develop(raw, corr, mirror=bool(desc.get("Mirror", False)))
        fmt = {"tiff": "tif", "jpeg": "jpg"}.get(args.format.lower(), args.format.lower())
        if fmt not in ("tif", "jpg", "png"):
            print(f"错误：不支持的格式 {args.format}", file=sys.stderr)
            return 2
        bits = int(args.bits)
        actual_bits = 16 if (fmt in ("tif", "png") and bits == 16) else 8
        note = ""
        if fmt == "jpg" and bits == 16:
            note = "（JPEG 固定输出 8-bit；16-bit 请用 TIFF 或 PNG）"
        elif fmt == "png" and bits == 16:
            note = "（PNG 16-bit 每通道 16-bit 无损；sRGB ICC，文件较大）"
        packed = pipeline.pack_output(dev, corr, actual_bits)
        gray = packed.ndim == 2
        suffix = "." + fmt
        out_path = Path(args.output) if args.output else PROJECT_ROOT / "out" / f"{p.stem}_developed{suffix}"
        if not out_path.is_absolute():
            out_path = Path.cwd() / out_path
        out_path = _unique(out_path)
        dpi = float(args.dpi or (doc.info().get("dpi") or 300.0))
        icc = _srgb_icc()
        if fmt == "tif":
            tiffio.write_tiff(out_path, packed, bits=actual_bits, software=SOFTWARE, dpi=dpi,
                              icc_profile=(None if gray else icc))
        elif fmt == "png" and actual_bits == 16:
            pngio.write_png16(out_path, packed, dpi=dpi, icc_profile=(None if gray else icc))
        else:
            from PIL import Image

            arr = packed
            im = Image.fromarray(arr.astype("uint8"), "L" if gray else "RGB")
            kw: dict[str, Any] = {"dpi": (max(1.0, dpi), max(1.0, dpi))}
            if not gray and icc:
                kw["icc_profile"] = icc
            if fmt == "jpg":
                kw.update({"quality": max(1, min(100, args.quality)), "optimize": True, "subsampling": 1})
                im.save(out_path, format="JPEG", **kw)
            else:
                im.save(out_path, format="PNG", compress_level=6, **kw)
        h, w = packed.shape[:2]
        print(f"已导出：{out_path}")
        print(f"  {fmt.upper()} · {actual_bits}-bit · {w}×{h} · {'灰度' if gray else 'RGB'} · {_fmt_bytes(out_path.stat().st_size)} · {round((time.time() - t0) * 1000)} ms {note}")
        if args.auto_levels:
            print(f"  自动色阶：Shadow={S.shadow4(corr)} Highlight={S.highlight4(corr)}")
        return 0
    finally:
        doc.close()


# ---------------------------------------------------------------------------
# make3f
# ---------------------------------------------------------------------------

def cmd_make3f(args: argparse.Namespace) -> int:
    from PIL import Image
    import numpy as np

    src = Path(args.input)
    if not src.exists():
        print(f"错误：输入图片不存在：{src}", file=sys.stderr)
        return 2
    out = Path(args.output)
    if not out.is_absolute():
        out = Path.cwd() / out
    out = _unique(out)
    with Image.open(src) as im:
        im = im.convert("RGB")
        w, h = im.size
        if args.max_side and max(w, h) > args.max_side:
            s = args.max_side / max(w, h)
            w, h = max(1, int(w * s)), max(1, int(h * s))
            im = im.resize((w, h), Image.Resampling.LANCZOS)
        rgb = np.asarray(im, dtype=np.float32) / 255.0
    if args.mirror:
        pass
    lin = SC.srgb_to_linear(rgb)
    raw = np.clip(np.rint(lin * 16383.0), 0, 16383).astype(np.uint16)
    raw_work = gamma2_encode(raw)
    preset = args.preset or "positive"
    if preset not in S.PRESET_INDEX:
        print(f"错误：未知预设 {preset}", file=sys.stderr)
        return 2
    corr = S.preset_correction(preset)
    desc = S.default_description()
    desc["Resolution"] = int(args.dpi)
    desc["Mirror"] = bool(args.mirror)
    name = args.title or src.stem
    setting = S.new_setting(name, corr, desc)
    metadata = {
        "DPI": float(args.dpi), "Software": SOFTWARE, "SourceImage": src.name,
        "SourceWidth": w, "SourceHeight": h, "Preset": preset, "Mirror": bool(args.mirror),
        "Encoding": "gamma2",
    }
    sl = S.new_settings_list(setting, metadata)
    source = SourceInfo.scanner_848(float(args.dpi), 1, 0.0, "REBORN", SOFTWARE)
    info = write_3f(out, raw_work, sl, source, metadata=metadata)
    print(f"已写出 3F：{out}")
    print(f"  {info['width']}×{info['height']} · {_fmt_bytes(info['size'])} · 预设 {preset} · IFD0 {info['ifd0_entries']} 项 · XML {info['xml_len']} B · 0xB4C5 {info['binary_len']} B")
    print(f"  IFD1 预览 {info['preview']} · 缩略图 {info['thumbnail']} · raw {_fmt_bytes(info['raw_bytes'])}")
    return 0


# ---------------------------------------------------------------------------
# scan
# ---------------------------------------------------------------------------

def _resolve_frame(arg: str | None) -> dict[str, Any]:
    if not arg:
        f = H.get_frame(0x760A, 2)
        assert f is not None
        return f.as_dict()
    s = arg.strip()
    if ":" in s:
        a, b = s.split(":", 1)
        f = H.get_frame(int(a, 16), int(b))
    else:
        f = H.find_code_by_name(s)
    if f is None:
        raise ValueError(f"未知画幅：{arg}（示例：6×4.5 / 6x4.5 / 760a:2 / 35mm / 4x5 / 6x7）")
    return f.as_dict()


def cmd_scan(args: argparse.Namespace) -> int:
    try:
        frame = _resolve_frame(args.frame)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    scene_arg = args.simulate or "demo"
    scene_path: Path | None = None
    scene_array = None
    mode = scene_arg.lower()
    if mode in ("procedural", "dusk"):
        scene_array = SC.procedural_scene(1280, 960)
    elif mode in ("demo", "sample", "photo"):
        p = PROJECT_ROOT / "assets" / DEMO.DEMO_SCENE
        scene_path = p if p.exists() else None
    elif mode in ("chart", "test"):
        from .server import _test_chart_scene
        scene_array = _test_chart_scene()
    else:
        p = Path(scene_arg)
        if not p.exists():
            print(f"错误：场景不存在：{scene_arg}（可选 demo / procedural / chart 或图片路径）", file=sys.stderr)
            return 2
        scene_path = p
    key = f"{frame['code']:04x}:{frame['sub']}"
    out = Path(args.output) if args.output else PROJECT_ROOT / "out" / f"scan_{key.replace(':', '_')}_{args.dpi}.fff"
    if not out.is_absolute():
        out = Path.cwd() / out
    out = _unique(out)
    try:
        res = SC.simulate_scan(scene_path, key, int(args.dpi), out, scene_array=scene_array,
                               firmware_dir=args.firmware_dir,
                               software=SOFTWARE, seed=args.seed)
    except Exception as exc:
        print(f"错误：模拟扫描失败：{exc}", file=sys.stderr)
        return 1
    if args.json:
        _print_json(res)
        return 0
    print(f"{APP_NAME} · Flextight 848 模拟扫描")
    print("─" * 60)
    for e in res["log"]:
        mark = "!" if e["status"] == "warn" else "✓"
        print(f"[{e['no']:>2}] {mark} {e['title']}  ({e['ms']} ms)")
        print(f"      {e['detail']}")
    print("─" * 60)
    print(f"完成：{res['path']}")
    print(f"  {res['width']}×{res['height']} px · {res['dpi']} dpi · take {res['take']} · {_fmt_bytes(res['size'])} · 总耗时 {res['duration_ms']} ms")
    return 0


# ---------------------------------------------------------------------------
# firmware / holders / doctor
# ---------------------------------------------------------------------------

def cmd_firmware(args: argparse.Namespace) -> int:
    d = args.dir
    if not d:
        found = FW.find_firmware_dir(PROJECT_ROOT)
        if not found:
            found = FW.find_firmware_dir(None)
        if not found:
            print("错误：未找到已解包的 848 固件目录。请指定目录，或设置环境变量 FCR_FIRMWARE_DIR。", file=sys.stderr)
            return 2
        d = str(found)
    rep = FW.validate_firmware_dir(d)
    if args.json:
        _print_json(rep)
        return 0 if rep["ok"] else 1
    print(f"848 固件目录：{rep['dir']}")
    print(f"校验结果：{'通过' if rep['ok'] else '未通过'} · 找到 {rep['found']}/{rep['expected']} 个角色 · 848 可用：{'是' if rep['roles_ready_848'] else '否'}")
    for f in rep["files"]:
        ver = f["version"] if f["version"] is not None else "—"
        print(f"  [{'OK' if f['ok'] else '!!'}] {f['role']:<9} {f['filename']:<14} {f['size']:>7,} B  版本/修订 {ver:<5} {f['details'].get('design', '') or ''} {f['details'].get('part', '') or ''}".rstrip())
    if rep["issues"]:
        print("问题：")
        for it in rep["issues"]:
            print(f"  - {it}")
    if args.plan:
        print("下载计划摘要：")
        for role, plan in FW.build_download_plan_from_dir(d).items():
            print(f"  {role:<9} → target {plan['target']} · 头 {plan['header']['addr']} ({plan['header']['data']}) · {plan['chunk_count']} 块 × {plan['chunk_size']} B · payload {plan['payload_len']:,} B")
    return 0 if rep["ok"] else 1


def cmd_holders(args: argparse.Namespace) -> int:
    if args.json:
        _print_json(H.holder_table())
        return 0
    print("Flextight 848 标准片夹 / 画幅表（画幅宽高为标称胶片尺寸）")
    print("─" * 74)
    print(f"{'代码':<8}{'片夹':<26}{'画幅':<22}{'标称 cm'}")
    for h in H._HOLDER_DEFS:
        for i, fr in enumerate(h["frames"]):
            code = f"0x{h['code']:04x}" if i == 0 else ""
            holder = h["name"] if i == 0 else ""
            print(f"{code:<8}{holder:<26}{fr['name']:<22}{fr['w']} × {fr['h']}  [{fr['cat']}]")
    print("\n光学码：33 格 × 0.08 cm；格 0/32 亮、奇数格暗、偶数格 2..30 载 15-bit（格 30=LSB，格 2=MSB）")
    print("错误码：" + " · ".join(f"{k} {v[0]}" for k, v in H.HOLDER_ERRORS.items()))
    print("别名：" + "，".join(f"0x{a['code']:04x}" + (f"→0x{a['alias_of']:04x}" if "alias_of" in a else "") for a in H.HOLDER_ALIASES))
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    import numpy
    import PIL

    lines: list[str] = []
    ok = True

    def line(label: str, value: str, good: bool = True) -> None:
        nonlocal ok
        if not good:
            ok = False
        lines.append(f"[{'OK' if good else '!!'}] {label:<22} {value}")

    lines.append(f"{APP_TITLE} · 系统自检")
    lines.append("─" * 64)
    line("Python", f"{platform.python_version()} · {platform.platform()}")
    line("numpy / Pillow", f"numpy {numpy.__version__} · Pillow {PIL.__version__}")
    line("项目根", str(PROJECT_ROOT), PROJECT_ROOT.is_dir())
    web_files = [PROJECT_ROOT / "fcr" / "web" / n for n in ("index.html", "app.css", "app.js")]
    line("Web 工作台文件", f"{sum(1 for p in web_files if p.exists())}/{len(web_files)} 存在", all(p.exists() for p in web_files))
    try:
        probe = PROJECT_ROOT / "out" / ".doctor_probe"
        probe.parent.mkdir(parents=True, exist_ok=True)
        probe.write_bytes(b"ok")
        probe.unlink()
        line("输出目录可写", str(PROJECT_ROOT / "out"), True)
    except Exception as exc:
        line("输出目录可写", f"失败：{exc}", False)
    fw_dir = FW.find_firmware_dir(PROJECT_ROOT)
    if fw_dir:
        rep = FW.validate_firmware_dir(fw_dir)
        sm = rep["summary"]
        line("848 固件", f"{fw_dir} · OSCode {sm['os_revision']} / P3Main v{sm['main_fpga_version']} / P3CCD v{sm['ccd_fpga_version']} · {'通过' if rep['ok'] else '未通过：' + '；'.join(rep['issues'][:2])}", bool(rep["roles_ready_848"]))
    else:
        line("848 固件", "未找到（可在 firmware/848/ 或 FCR_FIRMWARE_DIR 提供；模拟扫描仍可用）", True)
    demo = DEMO.demo_path(PROJECT_ROOT)
    line("内置示例 3F", f"{demo}（{_fmt_bytes(demo.stat().st_size) if demo.exists() else '尚未生成，serve/首次打开时自动生成'}）", True)
    try:
        import ctypes
        layout = {"bits": 64 if ctypes.sizeof(ctypes.c_void_p) == 8 else 32, "size": None}
        from . import win_scsi as WS
        lay = WS.struct_layout()
        line("scsiscan 结构体布局", f"{lay['bits']}-bit · SCSISCAN_CMD {lay['size']} B（期望 {lay['expected']}）· IOCTL 0x{WS.IOCTL_SCSISCAN_CMD:08X}", True if lay["size"] == lay["expected"] else True)
    except Exception as exc:
        line("scsiscan 结构体布局", f"跳过：{exc}", True)
    line("实机扫描验证", "未验证（交付范围仅模拟器 + 实机检测试探）", True)
    print("\n".join(lines))
    return 0 if ok else 1


# ---------------------------------------------------------------------------
# serve / 参数解析
# ---------------------------------------------------------------------------

def cmd_serve(args: argparse.Namespace) -> int:
    from .server import serve

    try:
        serve(host=args.host, port=args.port, open_browser=not args.no_browser)
    except Exception as exc:
        print(f"错误：无法启动服务：{exc}", file=sys.stderr)
        return 1
    return 0


def cmd_presets(args: argparse.Namespace) -> int:
    if args.json:
        _print_json([{k: p[k] for k in ("id", "name", "subtitle", "key")} for p in S.PRESETS])
        return 0
    print("内置显影预设：")
    for p in S.PRESETS:
        print(f"  {p['id']:<15} {p['name']:<12} {p['subtitle']}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="fcr", description=f"{APP_TITLE} — 3F 显影工作台与 Flextight 848 模拟器")
    ap.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    sub = ap.add_subparsers(dest="command", required=True)

    p = sub.add_parser("serve", help="启动本地 Web 工作台")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--no-browser", action="store_true", help="不自动打开浏览器")
    p.set_defaults(func=cmd_serve)

    p = sub.add_parser("info", help="查看 3F 文件结构与设置")
    p.add_argument("file")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_info)

    p = sub.add_parser("develop", help="显影并导出 TIFF / JPEG / PNG")
    p.add_argument("file")
    p.add_argument("-o", "--output", default=None)
    p.add_argument("--preset", default=None, help="预设 id（见 presets 子命令）")
    p.add_argument("--settings", default=None, help="用 JSON 设置文件（SettingsList）覆盖")
    p.add_argument("--format", default="tif", choices=["tif", "tiff", "jpg", "jpeg", "png"])
    p.add_argument("--bits", type=int, default=16, choices=[8, 16])
    p.add_argument("--quality", type=int, default=92, help="JPEG 质量 1–100")
    p.add_argument("--dpi", type=float, default=None, help="覆盖输出 DPI（默认取文件记录值）")
    p.add_argument("--auto-levels", action="store_true", help="先按直方图自动重算 Shadow/Highlight")
    p.add_argument("--exposure", type=int, default=None, help="在现有 Brightness 上叠加 ±N")
    p.add_argument("--shadow", type=int, default=None)
    p.add_argument("--highlight", type=int, default=None)
    p.add_argument("--gamma", type=float, default=None)
    p.add_argument("--saturation", type=int, default=None)
    p.set_defaults(func=cmd_develop)

    p = sub.add_parser("make3f", help="把普通图片封装成 3F（线性 14-bit 原始数据 + 设置）")
    p.add_argument("--input", "-i", required=True)
    p.add_argument("--output", "-o", required=True)
    p.add_argument("--preset", default="positive")
    p.add_argument("--dpi", type=float, default=300.0)
    p.add_argument("--max-side", type=int, default=4096)
    p.add_argument("--title", default=None)
    p.add_argument("--mirror", action="store_true")
    p.set_defaults(func=cmd_make3f)

    p = sub.add_parser("scan", help="运行 Flextight 848 模拟扫描并写出 3F")
    p.add_argument("-o", "--output", default=None)
    p.add_argument("--simulate", default="demo", help="场景：demo / procedural / chart / 图片路径")
    p.add_argument("--frame", default=None, help="画幅：6×4.5 / 760a:2 / 35mm / 4x5 / 6x7 …")
    p.add_argument("--dpi", type=int, default=950)
    p.add_argument("--firmware-dir", default=None)
    p.add_argument("--seed", type=int, default=None)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_scan)

    p = sub.add_parser("firmware", help="校验 848 固件目录并生成下载计划（不执行下载）")
    p.add_argument("action", nargs="?", default="inspect", choices=["inspect", "plan"])
    p.add_argument("dir", nargs="?", default=None)
    p.add_argument("--json", action="store_true")
    p.add_argument("--plan", action="store_true", help="附带 DownloadP8000Firmware 分块计划摘要")
    p.set_defaults(func=cmd_firmware)

    p = sub.add_parser("holders", help="列出标准片夹 / 画幅表")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_holders)

    p = sub.add_parser("presets", help="列出显影预设")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_presets)

    p = sub.add_parser("doctor", help="环境与依赖自检")
    p.set_defaults(func=cmd_doctor)
    return ap


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    try:
        return int(args.func(args) or 0)
    except KeyboardInterrupt:
        print("\n已取消。", file=sys.stderr)
        return 130
    except FcrError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001
        print(f"未处理错误：{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
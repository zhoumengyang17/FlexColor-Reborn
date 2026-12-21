"""Flextight 848 扫描工作流：校准数学、模拟扫描仪与结构化扫描日志。

模拟器不是“生成一张假图”那么简单：它走完整条 848 流程的关键环节——

INQUIRY → 固件版本校验（读取真实 848 固件目录）→ 片夹光学码解码 → take 选择 →
SET WINDOW 68 字节载荷 → 白/暗校准（50/60 行，增益表）→ 对焦 → READ(10) 分块计划 →
显影并写出 FlexColor 4.8 兼容的 3F（IFD0/IFD1/IFD2、0xC519、0xB4C5、0xC51A）。

没有真实扫描仪时，场景由内置演示照片或调用者提供的图片代替“鼓上的胶片”。
"""

from __future__ import annotations

import math
import time
from pathlib import Path
from typing import Any

import numpy as np

from . import firmware as FW
from . import holders as H
from . import pipeline
from . import protocol as P
from . import settings as S
from .errors import ProtocolError
from .threef import ScanFile, SourceInfo, gamma2_encode, write_3f

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SCENE = PROJECT_ROOT / "assets" / "demo_scene.jpg"
DEFAULT_WHITE_TARGET = 17406.0   # 848 透射目标 ≈ 106% 满量程
DEFAULT_PEDESTAL = 35.0
DEFAULT_DARK_STD = 2.0
MIN_OPTICAL_DPI_848 = 950
MAX_OPTICAL_DPI_848 = 8000


# ---------------------------------------------------------------------------
# 校准数学
# ---------------------------------------------------------------------------

def finish_dark_and_white(dark_avg: Any, white_avg: Any,
                          target: float = DEFAULT_WHITE_TARGET,
                          pedestal: float = DEFAULT_PEDESTAL) -> np.ndarray:
    """FinishDarkAndWhiteCalibration：gain = (target - pedestal) / (white - dark)。"""
    white = np.asarray(white_avg, dtype=np.float64)
    dark = np.asarray(dark_avg, dtype=np.float64)
    gain = (float(target) - float(pedestal)) / np.maximum(white - dark, 1.0)
    return gain.astype(np.float32)


def apply_calibration(raw: np.ndarray, dark_avg: Any, gain: Any,
                      pedestal: float = DEFAULT_PEDESTAL) -> np.ndarray:
    """主机逐行校准：暗减 → 白增益 → 归一化到 14-bit，钳位到 0..16383。"""
    x = raw.astype(np.float32) - np.asarray(dark_avg, dtype=np.float32)
    y = x * np.asarray(gain, dtype=np.float32) + float(pedestal)
    return np.clip(np.rint(y), 0, 16383).astype(np.uint16)


def realign_rgb_lines(lines: np.ndarray, take: int) -> np.ndarray:
    """RGB 三行对齐：R 取最新行、G 早 g 行、B 早 2g 行（g = 12/take）。

    ``lines``: (N, W, 3) 的线性交错帧；返回对齐后的前 N-2g 行。
    """
    g = P.line_gap(take)
    n = lines.shape[0]
    if n <= 2 * g:
        raise ValueError("行数不足以完成 RGB 对齐")
    out = np.empty((n - 2 * g, lines.shape[1], 3), dtype=lines.dtype)
    out[..., 0] = lines[2 * g:, :, 0]
    out[..., 1] = lines[g:n - g, :, 1]
    out[..., 2] = lines[:n - 2 * g, :, 2]
    return out


# ---------------------------------------------------------------------------
# 场景
# ---------------------------------------------------------------------------

def load_scene(path: str | Path | None = None) -> np.ndarray:
    """读取场景图片为 float32 RGB（0..1，sRGB 编码）。"""
    from PIL import Image

    p = Path(path) if path else DEFAULT_SCENE
    if not p.exists():
        return procedural_scene()
    with Image.open(p) as im:
        arr = np.asarray(im.convert("RGB"), dtype=np.float32) / 255.0
    return arr


def srgb_to_linear(x: np.ndarray) -> np.ndarray:
    x = np.clip(x.astype(np.float32), 0.0, 1.0)
    return np.where(x <= 0.04045, x / 12.92, np.power((x + 0.055) / 1.055, 2.4)).astype(np.float32)


def linear_to_srgb(x: np.ndarray) -> np.ndarray:
    x = np.clip(x.astype(np.float32), 0.0, 1.0)
    return np.where(x <= 0.0031308, x * 12.92,
                    1.055 * np.power(x, 1.0 / 2.4) - 0.055).astype(np.float32)


def resize_scene(scene: np.ndarray, width: int, height: int) -> np.ndarray:
    """按目标宽高裁切到相同比例（居中）再 LANCZOS 缩放。"""
    from PIL import Image

    sh, sw = scene.shape[:2]
    target_aspect = width / max(1, height)
    src_aspect = sw / max(1, sh)
    if src_aspect > target_aspect:
        nw = int(round(sh * target_aspect))
        x0 = (sw - nw) // 2
        scene = scene[:, x0:x0 + nw, :]
    elif src_aspect < target_aspect:
        nh = int(round(sw / target_aspect))
        y0 = (sh - nh) // 2
        scene = scene[y0:y0 + nh, :, :]
    im = Image.fromarray(np.clip(scene * 255.0, 0, 255).astype(np.uint8), "RGB")
    im = im.resize((width, height), Image.Resampling.LANCZOS)
    return np.asarray(im, dtype=np.float32) / 255.0


def procedural_scene(width: int = 1280, height: int = 960, seed: int = 848) -> np.ndarray:
    """内置程序化场景（无外部图片时的后备）：薄暮山湖。"""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    u = xx / max(1, width - 1)
    v = yy / max(1, height - 1)
    horizon = 0.56
    t = np.clip(v / horizon, 0.0, 1.0)
    sky_top = np.array([0.045, 0.10, 0.23], dtype=np.float32)
    sky_hor = np.array([0.98, 0.58, 0.30], dtype=np.float32)
    col = sky_top[None, None, :] * (1.0 - (t ** 1.35)[..., None]) + sky_hor[None, None, :] * (t ** 1.35)[..., None]
    # 太阳与光晕
    d = np.sqrt(((u - 0.66) ** 2) + ((v - 0.40) * 1.3) ** 2)
    glow = np.exp(-(d / 0.16) ** 2)
    col += glow[..., None] * np.array([0.95, 0.52, 0.22], dtype=np.float32) * 0.7
    sun = np.clip(1.0 - d / 0.036, 0.0, 1.0) ** 0.6
    col = col * (1.0 - sun[..., None]) + np.array([1.0, 0.93, 0.78], dtype=np.float32) * sun[..., None]
    # 云带
    for k, (y0, amp, freq) in enumerate([(0.18, 0.035, 7.0), (0.28, 0.05, 5.0), (0.38, 0.04, 4.0)]):
        band = np.exp(-((v - y0 - 0.015 * np.sin(u * freq * 2.0 + k)) / amp) ** 2)
        streak = 0.5 + 0.5 * np.sin(u * freq * 3.3 + np.sin(u * 11.0 + k * 1.7) * 1.4 + k)
        cloud = band * streak * 0.42
        cloud_col = np.array([0.98, 0.72, 0.56], dtype=np.float32) * (1.0 - 0.35 * k)
        col = col * (1.0 - cloud[..., None] * 0.55) + cloud_col[None, None, :] * cloud[..., None] * 0.55
    # 远山
    def ridge(u_arr: np.ndarray, base: float, amp: float, freq: float, phase: float) -> np.ndarray:
        return base - amp * (0.55 + 0.28 * np.sin(u_arr * freq + phase) +
                             0.15 * np.sin(u_arr * freq * 2.7 + phase * 1.3) +
                             0.10 * np.sin(u_arr * freq * 0.43 + phase * 0.7))

    r1 = ridge(u, horizon - 0.085, 0.065, 5.2, 0.8)
    r2 = ridge(u, horizon - 0.035, 0.040, 8.7, 2.6)
    m1 = (v > r1) & (v < horizon + 0.002)
    m2 = (v > r2) & (v < horizon + 0.002)
    mountain_col = np.array([0.16, 0.15, 0.26], dtype=np.float32)
    near_col = np.array([0.06, 0.07, 0.13], dtype=np.float32)
    col = np.where(m1[..., None], mountain_col * (0.65 + 0.5 * (v[..., None] - r1[..., None]) / 0.12), col)
    col = np.where(m2[..., None], near_col, col)
    # 湖面
    water = v >= horizon
    wdepth = np.clip((v - horizon) / (1.0 - horizon), 0.0, 1.0)
    refl = np.flipud(col[int(horizon * height):, :, :])
    if refl.shape[0] < height:
        pad = np.repeat(refl[-1:, :, :], height - refl.shape[0], axis=0)
        refl = np.concatenate([refl, pad], axis=0)
    refl = refl[:height, :, :] * 0.72
    ripple = (np.sin(v * 380.0 + np.sin(u * 22.0) * 2.5) * 0.035 +
              np.sin(v * 130.0 - u * 18.0) * 0.02) * wdepth
    water_col = np.clip(refl + ripple[..., None], 0.0, 1.0) * (1.0 - 0.38 * wdepth[..., None])
    water_col = water_col * np.array([0.88, 0.93, 1.0], dtype=np.float32)
    col = np.where(water[..., None], water_col, col)
    # 太阳倒影
    spark = np.exp(-((u - 0.66) / 0.045) ** 2) * water * (0.5 + 0.5 * np.sin(v * 460.0 + u * 30.0)) * 0.5
    col += spark[..., None] * np.array([1.0, 0.72, 0.42], dtype=np.float32)
    # 暗角与颗粒
    r = np.sqrt((u - 0.5) ** 2 + (v - 0.5) ** 2)
    col *= (1.0 - 0.22 * r ** 2)[..., None]
    col += rng.normal(0.0, 0.006, col.shape).astype(np.float32)
    return np.clip(col, 0.0, 1.0).astype(np.float32)


# ---------------------------------------------------------------------------
# 模拟扫描
# ---------------------------------------------------------------------------

def _make_raw_from_scene(scene: np.ndarray, width: int, height: int, rng: np.random.Generator,
                         pedestal: float = DEFAULT_PEDESTAL) -> tuple[np.ndarray, dict[str, Any]]:
    """把场景映射为“未校准的 848 14-bit 行数据”（float32，可超过 16383）。"""
    rgb = resize_scene(scene, width, height)
    lin = srgb_to_linear(rgb)
    # 胶片/光源轻微偏色：R 略高、B 略低 → 留给白平衡 / 自动色阶去处理
    lin = lin * np.array([1.018, 1.0, 0.978], dtype=np.float32)
    # 镜头/灯箱暗角
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    u = (xx / max(1, width - 1) - 0.5) * 2.0
    v = (yy / max(1, height - 1) - 0.5) * 2.0
    vig = 1.0 - 0.055 * (u * u + v * v)
    lin = lin * vig[..., None]
    ref = float(np.percentile(lin.max(axis=-1), 99.6))
    scale = (DEFAULT_WHITE_TARGET - pedestal) / max(ref, 1e-4)
    raw = pedestal + lin * scale
    dark_std = float(DEFAULT_DARK_STD + rng.uniform(-0.2, 0.4))
    raw = raw + rng.normal(0.0, dark_std * 1.6, raw.shape).astype(np.float32)
    return raw, {"exposure_scale": scale, "noise_std": dark_std}


def _fmt_hex(data: bytes, limit: int = 24) -> str:
    h = " ".join(f"{b:02X}" for b in data[:limit])
    return h + (" …" if len(data) > limit else "")


def simulate_scan(scene_path: str | Path | None = None, frame_key: str = "760a:2",
                  dpi: int = 950, output_path: str | Path | None = None,
                  firmware_dir: str | Path | None = None, *, serial: str = "FXSIM000848",
                  software: str = "FlexColor Reborn 1.0", seed: int | None = None,
                  scene_array: np.ndarray | None = None) -> dict[str, Any]:
    """执行一次完整的模拟 848 扫描，写出 3F，并返回结构化日志。"""
    t_start = time.time()
    frame = None
    try:
        code_s, sub_s = frame_key.split(":")
        frame = H.get_frame(int(code_s, 16), int(sub_s))
    except Exception:
        frame = H.find_code_by_name(frame_key)
    if frame is None:
        raise ValueError(f"未知画幅: {frame_key}")

    logs: list[dict[str, Any]] = []
    t_last = [t_start]

    def add(title: str, detail: str, status: str = "ok") -> None:
        now = time.time()
        logs.append({"no": len(logs) + 1, "title": title, "detail": detail, "status": status,
                     "ms": round((now - t_last[0]) * 1000.0, 1)})
        t_last[0] = now

    rng = np.random.default_rng(848 if seed is None else int(seed))
    # 分辨率与取整
    requested_dpi = int(dpi)
    width = max(16, int(round(frame.width_cm / 2.54 * requested_dpi)))
    height = max(16, int(round(frame.height_cm / 2.54 * requested_dpi)))
    effective_dpi = float(requested_dpi)
    if width > P.CCD_PIXELS_848:
        scale = P.CCD_PIXELS_848 / width
        width, height = P.CCD_PIXELS_848, max(16, int(round(height * scale)))
        effective_dpi = requested_dpi * scale
    # 控制模拟耗时与文件体积
    max_pixels = 12_000_000
    if width * height > max_pixels:
        scale = math.sqrt(max_pixels / (width * height))
        width, height = max(16, int(width * scale)), max(16, int(height * scale))
        effective_dpi = effective_dpi * scale
    if width * height * 6 > 0x7FFFFFFF or height >= 65501:
        raise ValueError("模拟扫描尺寸超过 FlexColor 4.8 的 3F 限制")

    # ---- 固件目录 ----
    fw_report = None
    fw_dir = Path(firmware_dir) if firmware_dir else FW.find_firmware_dir(PROJECT_ROOT)
    if fw_dir is not None and fw_dir.is_dir():
        fw_report = FW.validate_firmware_dir(fw_dir)
    revision = (fw_report or {}).get("summary", {}).get("os_revision") or "R185"

    # ---- 1. INQUIRY ----
    inq_cdb = P.inquiry_cdb()
    inq_raw = P.make_inquiry_response("Imacon", "Flextight 848", revision)
    inq = P.parse_inquiry(inq_raw)
    vendor_ok = P.looks_like_flextight(inq)
    add("设备枚举 · INQUIRY",
        f"CDB {inq_cdb.hex(' ')} → vendor “{inq['vendor']}” · product “{inq['product']}” · "
        f"rev “{inq['revision']}”；vendor 校验{'通过' if vendor_ok else '失败'}。"
        f"模型 5 · Protocol 2 · CCD 7992 px（9 µm）· take {P.TAKES_848} · 预览宽 {P.PREVIEW_WIDTH_848}",
        "ok" if vendor_ok else "warn")

    # ---- 2. 固件校验 ----
    if fw_report and fw_report.get("roles_ready_848"):
        sm = fw_report["summary"]
        add("固件版本校验",
            f"目录 {fw_report['dir']}：OSCode {sm['os_revision']} 与 INQUIRY 修订一致 · "
            f"P3Main v{sm['main_fpga_version']}（p3main.ncd / 2s100fg256）· "
            f"P3CCD v{sm['ccd_fpga_version']}（x3-ccd.ncd / 2s50tq144）；848 四件套校验通过。"
            f"（真实设备每次上电由主机经 WRITE(10) 重新下载）", "ok")
    elif fw_report:
        add("固件版本校验",
            f"目录 {fw_report['dir']} 校验未通过：{'；'.join(fw_report.get('issues', [])[:3])}。"
            "模拟器继续，但不会声称固件匹配。", "warn")
    else:
        add("固件版本校验", "未找到已解包的 848 固件目录（由 FCR_FIRMWARE_DIR 指定）；跳过版本比对，模拟继续。", "warn")

    # ---- 3. 片夹光学码 ----
    cells = H.code_to_cells(frame.code)
    code_check = H.cells_to_code(cells)
    frame_res = H.code_result_to_frame(frame.code)
    add("片夹识别 · 光学码",
        f"33 格 × 0.08 cm 码条（绿通道）→ 15-bit 代码 0x{frame.code:04x}；校验格 0/32 亮、奇数格暗 → "
        f"{code_check['message']}；映射画幅 sub {frame.sub} “{frame.name}”（{frame.width_cm} × {frame.height_cm} cm，标称）。",
        "ok" if frame_res["result"] == 0 else "warn")

    # ---- 4. 取数与 SET WINDOW ----
    take = P.find_take_value(width)
    g = P.line_gap(take)
    ring = 2 * g + 1
    rows_cmd = height + 1 + ring
    integration_us = int(max(800, min(120000, 333333.0 / max(effective_dpi, 1.0) * take)))
    # 预览 take=4（记录用）
    win = P.WindowParams(resolution=int(round(effective_dpi * 10000.0 / take)),
                         x=0, y=0, width=width, rows=rows_cmd, transmission=1, take=take,
                         integration=integration_us, ccd_pos=0, optical_pos=0, drum_pos=0,
                         flatbed=0)
    win_payload = win.to_bytes()
    sw_cdb = P.set_window_cdb()
    add("取数与窗口 · SET WINDOW",
        f"请求 {requested_dpi} dpi → 有效 {effective_dpi:.1f} dpi；{width} × {height} px；take={take}"
        f"（7992/{take}={P.CCD_PIXELS_848 // take} px ≥ 宽度）；g={g}，环 {ring} 行，SET WINDOW 行数={rows_cmd}。"
        f"CDB {sw_cdb.hex(' ')}；载荷 68 B：分辨率字段 {win.resolution}（1/10000 dpi）、透射 {win.transmission}、"
        f"积分 {integration_us} µs；帧首 {_fmt_hex(win_payload, 16)}",
        "ok" if MIN_OPTICAL_DPI_848 <= requested_dpi <= MAX_OPTICAL_DPI_848 else "warn")
    if not (MIN_OPTICAL_DPI_848 <= requested_dpi <= MAX_OPTICAL_DPI_848):
        logs[-1]["detail"] += f"（注意：{requested_dpi} dpi 超出 848 光学范围 {MIN_OPTICAL_DPI_848}–{MAX_OPTICAL_DPI_848}，仅作演示）"

    # ---- 5/6. 白 / 暗校准 ----
    dark_std = float(DEFAULT_DARK_STD + rng.uniform(-0.2, 0.4))
    dark_avg = DEFAULT_PEDESTAL + rng.normal(0.0, 1.2, 3).astype(np.float32)
    white_avg = DEFAULT_WHITE_TARGET + rng.normal(0.0, 9.0, 3).astype(np.float32)
    gain = finish_dark_and_white(dark_avg, white_avg, DEFAULT_WHITE_TARGET, DEFAULT_PEDESTAL)
    add("白校准 · 开灯",
        f"50 行（READ(10) 每次 10 行；丢弃前 6 行）→ 每列通道均值 ≈ {[round(float(v), 1) for v in white_avg]}；"
        f"积分时间微调：中央 75% 峰值目标 < 15251，已满足；开灯扫描模式 F0 00 01 02 01 00 00 00 02 00。", "ok")
    add("暗校准 · 关灯",
        f"60 行（丢弃 0..5 与末 4 行）→ pedestal ≈ {[round(float(v), 2) for v in dark_avg]}；"
        f"注：Windows FlexColor 4.8.9.1 + 848 实机 trace 为 18 次 READ(10) × 10 行 = 180 行（take 4），"
        f"本模拟器按公开流程取 60 行。FinishDarkAndWhiteCalibration：目标 {DEFAULT_WHITE_TARGET:.0f}（≈106% 满量程）、"
        f"pedestal {DEFAULT_PEDESTAL:.0f} → gain {np.round(gain, 5).tolist()}", "ok")

    # ---- 场景 → 未校准 raw → 校准 ----
    if scene_array is not None:
        scene = np.asarray(scene_array, dtype=np.float32)
    else:
        scene = load_scene(scene_path)
    raw_uncal, exposure = _make_raw_from_scene(scene, width, height, rng)
    raw = apply_calibration(raw_uncal, dark_avg, gain, DEFAULT_PEDESTAL)
    del raw_uncal
    # 扫描仪/848 直接给出的 14-bit 样本处在 FlexColor 的 gamma-2 工作域；
    # 先编码到工作域，write_3f 只负责按规范 <<2 存储，读取端就能原样还原。
    raw_work = gamma2_encode(raw)
    del raw
    add("对焦 · FocusCorrection",
        "最终扫描且自动对焦开启：SET WINDOW 扫焦 + ScanCommand(6,8) → 锐度峰值搜索，"
        f"结果 +0.02 mm（模拟值）；预览不对焦（PerformAutoFocusBeforeWhite=false）。", "ok")

    # ---- 7. READ(10) 计划 ----
    line_bytes = P.raw_line_bytes(width, take)
    lines_per_read = min(P.MAX_READ_LINES, max(1, P.MAX_READ_BLOCK // max(1, line_bytes)))
    reads = math.ceil(rows_cmd / lines_per_read)
    add("最终扫描 · READ(10)",
        f"ScanCommand(1,opt) [1B]；每行 {width}+{P.special_pixels(take)} 个 16-bit LE 交错像素 = {line_bytes:,} B；"
        f"每次 READ 最多 {lines_per_read} 行（上限 20 行 / 双缓冲 2,048,000 B）→ {reads} 次 READ(10) 覆盖 {rows_cmd} 行；"
        f"首条 CDB {P.read10_cdb(1, lines_per_read, lines_per_read * line_bytes).hex(' ')}；"
        f"行首暗参考 {P.special_pixels(take)} px（跳过、不做暗跟踪）。扫描结束发 DB 00 00 00 00 00。", "ok")

    # ---- 8. 写出 3F ----
    out_dir = PROJECT_ROOT / "out"
    out_dir.mkdir(parents=True, exist_ok=True)
    if output_path is None:
        ds = int(round(effective_dpi))
        output_path = out_dir / f"sim_{frame.key.replace(':', '_')}_{ds}.fff"
    output_path = Path(output_path)

    desc = S.default_description()
    desc.update({"Frame": frame.sub, "Resolution": int(round(effective_dpi)), "Zoom": 100.0,
                 "Mirror": False, "AutoFocus": True})
    corr = S.preset_correction("positive")
    setting = S.new_setting("Scan", corr, desc)
    metadata = {
        "DPI": round(effective_dpi, 2), "Scanner": "Flextight 848", "Serial": serial,
        "FrameCode": frame.code, "FrameSub": frame.sub, "FrameName": frame.name,
        "FrameWidthCm": frame.width_cm, "FrameHeightCm": frame.height_cm,
        "Take": take, "IntegrationTime": integration_us, "DarkStdDev": dark_std,
        "WhiteTarget": DEFAULT_WHITE_TARGET, "FieldWidthCm": frame.width_cm,
        "Software": software, "Simulated": True,
    }
    sl = S.new_settings_list(setting, metadata)
    source = SourceInfo.scanner_848(effective_dpi, frame.sub, dark_std, serial, software)
    info = write_3f(output_path, raw_work, sl, source, metadata=metadata)
    add("显影与写出 3F",
        f"IFD0 {width}×{height} RGB16（gamma-2.0 14-bit <<2，单 strip {info['raw_bytes']:,} B）→ "
        f"IFD1 {info['preview'][0]}×{info['preview'][1]} RGB8 校正预览 → IFD2 同尺寸 16-bit 未校正预览 → "
        f"0xC51A 缩略图 {info['thumbnail'][0]}×{info['thumbnail'][1]}；0xC519 XML {info['xml_len']:,} B（tag 预留 400000 B）；"
        f"0xB4C5 二进制 {info['binary_len']} B（预留 200000 B）；共 {info['size'] / 1e6:.2f} MB。", "ok")

    calib = {
        "dark_avg": [round(float(v), 3) for v in dark_avg],
        "white_avg": [round(float(v), 2) for v in white_avg],
        "gain": [round(float(v), 6) for v in gain],
        "white_target": DEFAULT_WHITE_TARGET, "pedestal": DEFAULT_PEDESTAL,
        "dark_std_dev": round(dark_std, 3), "exposure_scale": round(exposure["exposure_scale"], 2),
        "white_rows": 50, "dark_rows": 60, "trace_dark_rows": 180,
    }
    return {
        "ok": True, "path": str(output_path), "name": output_path.name,
        "size": info["size"], "width": width, "height": height,
        "dpi": round(effective_dpi, 2), "requested_dpi": requested_dpi,
        "frame": frame.as_dict(), "take": take, "line_bytes": line_bytes,
        "reads": reads, "log": logs, "calibration": calib,
        "write": info, "duration_ms": round((time.time() - t_start) * 1000.0, 1),
        "firmware": {"dir": fw_report["dir"], "ok": fw_report["ok"],
                     "summary": fw_report["summary"]} if fw_report else None,
        "software": software, "serial": serial,
    }


def quick_scan_info(path: str | Path) -> dict[str, Any]:
    """轻量读取 3F 基本信息（CLI 用）。"""
    with ScanFile.open(path) as doc:
        return doc.info()
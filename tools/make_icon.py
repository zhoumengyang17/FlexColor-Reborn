"""生成 FlexColor Reborn 原创应用图标（2×2 色块 + 中心灰点，全部自绘）。"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
S = 4
N = 256 * S


def rounded_mask(size: int, box: tuple[int, int, int, int], radius: int) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle(box, radius=radius, fill=255)
    return mask


def _render_icon() -> Image.Image:
    img = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    # 外框与渐变浅色底板
    outer = (14 * S, 14 * S, 242 * S, 242 * S)
    d.rounded_rectangle(outer, radius=34 * S, fill=(46, 84, 122, 255))
    inner = (22 * S, 22 * S, 234 * S, 234 * S)
    mask = rounded_mask(N, inner, 27 * S)
    grad = Image.new("RGBA", (N, N))
    gd = ImageDraw.Draw(grad)
    for y in range(N):
        t = y / max(1, N - 1)
        r = int(250 - 28 * t)
        g = int(252 - 20 * t)
        b = int(255 - 10 * t)
        gd.line([(0, y), (N, y)], fill=(r, g, b, 255))
    img.paste(grad, (0, 0), mask)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle(inner, radius=27 * S, outline=(255, 255, 255, 190), width=2 * S)

    # 2×2 色块（红 / 绿 / 蓝 / 琥珀）
    tile = 88 * S
    gap = 12 * S
    x0, y0 = 34 * S, 34 * S
    colors = [
        ((214, 58, 46), (178, 38, 30)),
        ((46, 158, 79), (28, 122, 58)),
        ((47, 111, 190), (30, 82, 154)),
        ((224, 176, 42), (190, 140, 22)),
    ]
    for idx, (fill, shade) in enumerate(colors):
        cx = x0 + (idx % 2) * (tile + gap)
        cy = y0 + (idx // 2) * (tile + gap)
        box = (cx, cy, cx + tile, cy + tile)
        d.rounded_rectangle((cx, cy + 3 * S, cx + tile, cy + tile + 3 * S), radius=15 * S,
                            fill=(20, 40, 60, 55))
        d.rounded_rectangle(box, radius=15 * S, fill=fill)
        d.rounded_rectangle((cx + 5 * S, cy + 5 * S, cx + tile - 5 * S, cy + 30 * S),
                            radius=10 * S, fill=(255, 255, 255, 46))
        d.line([(cx + 10 * S, cy + tile - 4 * S), (cx + tile - 10 * S, cy + tile - 4 * S)],
               fill=shade, width=5 * S)

    # 中心白色圆点（对标界面里的 i-app 自绘符号）
    cx = cy = 128 * S
    d.ellipse((cx - 33 * S, cy - 33 * S, cx + 33 * S, cy + 33 * S), fill=(255, 255, 255, 255),
              outline=(44, 44, 44, 255), width=4 * S)
    d.ellipse((cx - 21 * S, cy - 21 * S, cx + 21 * S, cy + 21 * S), fill=(233, 240, 247, 255),
              outline=(150, 166, 182, 255), width=2 * S)

    return img


def build_icon() -> Image.Image:
    return _render_icon().resize((256, 256), Image.LANCZOS)


def build_icon_1024() -> Image.Image:
    return _render_icon().resize((1024, 1024), Image.LANCZOS)


def build_icns(icon1024: Image.Image, out: Path) -> bool:
    """macOS：用 iconutil 生成 .icns；非 macOS 或缺少 iconutil 时跳过并返回 False。"""
    tool = shutil.which("iconutil")
    if not tool:
        return False
    specs = [
        ("icon_16x16.png", 16), ("icon_16x16@2x.png", 32),
        ("icon_32x32.png", 32), ("icon_32x32@2x.png", 64),
        ("icon_128x128.png", 128), ("icon_128x128@2x.png", 256),
        ("icon_256x256.png", 256), ("icon_256x256@2x.png", 512),
        ("icon_512x512.png", 512), ("icon_512x512@2x.png", 1024),
    ]
    with tempfile.TemporaryDirectory(prefix="fcr_iconset_") as tmp:
        iconset = Path(tmp) / "flexcolor_reborn.iconset"
        iconset.mkdir()
        for name, px in specs:
            icon1024.resize((px, px), Image.LANCZOS).save(iconset / name)
        proc = subprocess.run([tool, "-c", "icns", str(iconset), "-o", str(out)],
                              capture_output=True, text=True)
        ok = proc.returncode == 0 and out.is_file()
        if not ok:
            print(f"iconutil failed: {proc.stderr.strip()}")
        return ok


def main() -> None:
    icon = build_icon()
    assets = ROOT / "assets"
    assets.mkdir(exist_ok=True)
    png = assets / "icon_256.png"
    ico = assets / "flexcolor_reborn.ico"
    web_ico = ROOT / "fcr" / "web" / "favicon.ico"
    icon.save(png)
    icon.save(ico, format="ICO", sizes=[(256, 256), (128, 128), (64, 64), (48, 48),
                                        (32, 32), (24, 24), (16, 16)])
    web_ico.write_bytes(ico.read_bytes())
    icon1024 = build_icon_1024()
    png1024 = assets / "icon_1024.png"
    icon1024.save(png1024)
    outputs = [str(png), str(png1024), str(ico), str(web_ico)]
    icns = assets / "flexcolor_reborn.icns"
    if build_icns(icon1024, icns):
        outputs.append(str(icns))
    elif sys.platform != "darwin":
        print("note: .icns is generated on macOS (iconutil); Windows build skips it")
    print("wrote " + ", ".join(outputs))


if __name__ == "__main__":
    main()
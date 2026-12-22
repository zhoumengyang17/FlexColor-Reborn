# FlexColor Reborn

[![Release](https://img.shields.io/github/v/release/zhoumengyang17/FlexColor-Reborn?color=brightgreen)](https://github.com/zhoumengyang17/FlexColor-Reborn/releases/latest)
[![Tests](https://img.shields.io/badge/tests-160%20tests-brightgreen)](tests/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)

[简体中文](README.md) | **English**

**A clean-room reimplementation of FlexColor 4.8.x** (current release: Windows 4.8.9.1.15 / macOS 4.8.13.14) — a 3F (`.fff`) rendering
workbench, 14-bit image pipeline, Cineon density-domain orange-mask removal for
3F / 16-bit linear TIFF, and a Flextight 848 scanner simulator.

It is pure Python (≥3.11) + NumPy + Pillow, with a standard-library threaded
HTTP server and a framework-free, CDN-free local web UI. The interface ships in
**8 languages** — Simplified Chinese, Traditional Chinese, English, Japanese,
Arabic, French, Russian, and Spanish — and keeps the classic FlexColor / Windows 7 desktop look.
**No Hasselblad/Imacon binaries, firmware, ICC profiles, icons, or installers
are included, linked, or redistributed.**

> **Platform-specific versioning:** the desktop application (UI / CLI / API),
> Windows build, macOS build, docs and Release assets follow each platform's
> Hasselblad FlexColor base plus one appended segment. The **current release
> (2026-12-23)** is **Windows `4.8.9.1.15`** and **macOS `4.8.13.14`**, with
> all three AI Deep Dust Removal implementations bundled into the installers
> for offline use while keeping upstream auto-updates; all download links
> below target **Release `v4.8.13.14`**. Earlier Releases (`v4.8.13.11`, plus
> archived milestone records for `v1.0.0` and `v1.2.0`) remain available and
> are never deleted.

![FlexColor Reborn workbench](assets/screenshots/01_workbench.png)

## Downloads (current release: Windows 4.8.9.1.15 / macOS 4.8.13.14)

> All packages below are published on [Release v4.8.13.14](https://github.com/zhoumengyang17/FlexColor-Reborn/releases/tag/v4.8.13.14); `/releases/latest/download/...` links resolve to the latest stable GitHub release. Previous Releases (`v4.8.13.11`, `v1.2.0`, `v1.0.0`) and their assets remain available.

- **Windows x64**: `FlexColor_Reborn_Setup_v4.8.9.1.15.exe` (installer, bundled Python runtime), `FlexColor_Reborn_Portable_v4.8.9.1.15.exe` / `.zip`.
- **macOS Apple Silicon**: `FlexColor_Reborn_v4.8.13.14_macOS_arm64.dmg` / `.zip`.
- **macOS Intel**: `FlexColor_Reborn_v4.8.13.14_macOS_x64.dmg` / `.zip`.
- **Source**: `FlexColor-Reborn-v4.8.13.14-Source.zip`; all SHA-256 checksums are in `SHA256SUMS.txt` on the Release page.

The macOS build is the same clean-room workbench with the same classic Hasselblad FlexColor / Windows 7 look and full feature set (3F/TIFF import, 14-bit pipeline, Cineon orange-mask removal, gray-point picker, HSL colour mixer, on-canvas target adjustments, auto border crop, lens/film effects, smart dust removal, repair/crop/history, developed-vs-original comparison, Camera Raw–style context menus, PixCake-style filmstrip cards, light/dark/auto theme, 8-language UI, library marks and batch export, Flextight 848 simulator). It ships as a native `.app` with Apple Silicon (arm64) and Intel (x64) builds, uses `~/Library/Application Support/FlexColor Reborn` for data, `osascript` native file/folder pickers, POSIX single-instance locking, `defaults read -g AppleInterfaceStyle` for the auto theme, and ⌘O / ⌘S / ⌘E shortcuts. The app is ad-hoc signed (no Developer ID): on first launch right-click → Open, or run `xattr -dr com.apple.quarantine "/Applications/FlexColor Reborn.app"`. Real Flextight 848 SCSI hardware transfer remains Windows-only. Both release architectures bundle the offline AI Deep Dust Removal components alongside the Python runtime; macOS 11 Big Sur+ runs the full core app, while the bundled Node.js 24 AI runtime and its native modules (`image-codec`, `filmdust.node`) require macOS 14 Sonoma or newer. Build with `python tools/build_macos.py --arch arm64|x64 --bundle-ai` on macOS (see `.github/workflows/build-macos.yml`).

## What it is

The original FlexColor 4.8.9.1 ships as a legacy nested Windows installer. This
project uses public reverse-engineering notes
([narrowstacks/flexdrum](https://github.com/narrowstacks/flexdrum) `docs/re`) and
read-only behavior observations as specification sources, then implements the
core workflow from scratch:

- Read and write FlexColor 4.8-compatible **3F scan containers**.
- Reconstruct the **14-bit rendering pipeline** following the published stage
  order and formulas.
- Simulate the **Flextight 848** flow from INQUIRY to a written 3F file.
- Provide a local **web workbench** and a full-featured **CLI**.

## Highlights

- **Modern library workflow** (v1.4.0, retained through v1.4.2)
  - Multi-file and recursive folder import through native system dialogs
    (`GetOpenFileNameW` / `SHBrowseForFolderW` on Windows), drag-and-drop, upload
    to workspace, plus a path-import fallback. v1.4.2 fixes dialog ownership and
    z-order (`hwndOwner`, top-most + foreground activation) and removes duplicate
    taskbar entries via `WS_EX_TOOLWINDOW`.
  - Persistent bottom filmstrip library (`out/library/library.json` and
    thumbnails) with per-photo settings, 3F/TIFF badges, edited markers, and
    ←/→ navigation. Removing or clearing entries never deletes source files.
  - Batch auto-levels for the whole library and batch export with live progress,
    per-file results, collision-safe `_2`/`_3` naming, and an "open output
    folder" action.
  - JPEG defaults to **Q98 + 4:4:4 (no chroma subsampling) + full resolution +
    embedded sRGB ICC**. On 37 16-bit TIFFs (~30 MP), average output size was
    **6.96 MB** (range 3.32–9.69 MB).
- **Eight UI languages (v4.8.9.1.4 / v4.8.13.3)**: Simplified Chinese (`zh-CN`),
  Traditional Chinese (`zh-TW`), English (`en`), Japanese (`ja`), Arabic (`ar`),
  French (`fr`), Russian (`ru`), and Spanish (`es`). Switch from the menu-bar
  language selector; changes apply instantly without reload and persist in
  `localStorage` and `library.json` (`ui_language`, synced through
  `POST /api/language`). Arabic switches to an RTL mirrored layout. All static
  text, dynamic toasts/status/dialogs, canvas hints, and all 13 help blocks are
  localized by a zero-dependency offline engine (`i18n.js` + `i18n-data.js`).
- **Live gray-point dragging (v4.8.9.1.5 / v4.8.13.4)**: in the Density panel's
  **Pick Gray Point** mode, click or press-drag on the image to move the gray
  point continuously while previewing orange-mask removal live; releasing keeps
  the picker active so you can keep testing other spots, and the yellow
  crosshair marker can also be dragged directly. Live previews render at half
  resolution (~85–90 ms per update, latest-wins serial queue) and skip
  histogram/library persistence; release commits the final full-resolution gray
  point. Invalid (too dark/clipped) positions keep the previous valid point;
  `Esc` cancels the drag and restores the previous point.
- **16-bit PNG export (v4.8.9.1.6 / v4.8.13.5)**: PNG supports 8 or 16 bits
  per channel (there is no native 10-bit PNG); this release adds genuine
  16-bit RGB/gray lossless PNG output (`fcr/pngio.py`: big-endian 16-bit
  samples, embedded sRGB ICC, pHYs DPI, streaming zlib IDAT) without relying on
  Pillow's unsupported 16-bit RGB writer. Both single and batch export offer
  8 / 16-bit PNG; 16-bit matches TIFF 16-bit precision (14-bit shifted left by
  2 with top two bits replicated) and produces noticeably larger files. JPEG
  remains 8-bit and the UI points users to TIFF or PNG.
- **Direct box zoom, pointer-anchored wheel zoom, pan & double-click (v4.8.9.1.8 / v4.8.13.7)**:
  drag a left-button marquee on the photo to zoom into that region, with a live target
  percentage label; release to fit and center the selection. Mouse wheel zooms around
  the pointer, hold Space + drag (or middle-button drag) to pan, and double-click toggles
  Fit / 100%. Esc cancels an active marquee. All gesture handlers yield to gray-point
  picking/dragging, the split handle, compare-bar buttons and context menus.
- **HSL mixer, target adjustments, auto crop, lens & film effects, smart dust removal (v4.8.9.1.12 / v4.8.13.11)**:
  - **HSL colour mixer**: a new HSL tab with 8 bands (red / orange / yellow / green /
    aqua / blue / purple / magenta) plus master hue, saturation and luminance, with
    a saturation gate so neutral grays are not polluted by band edits.
  - **Target adjustment tool**: drag a crosshair directly on the canvas — in the HSL
    tab it samples the band and edits it; in Curves it adds / moves a curve point;
    Esc exits.
  - **Auto border crop**: detects and trims scan-edge black / white borders without
    trimming clean images (the early 2 px false-crop bug was fixed).
  - **Lens and film effects**: lens distortion and lateral chromatic aberration,
    B&W film filters, Structure / Glow, film grain and vignette, all stored in the
    non-destructive `FlexEdit.effects` stack and applied to previews, thumbnails,
    auto-correct, exports and same-roll hand-off.
  - **Smart dust removal**: separate bright / dark spot detection with sensitivity
    0–100 and bright / dark / both modes, one-click detect and clear.
- **AI Deep Dust Removal bundled offline (v4.8.9.1.15 / v4.8.13.14)**:
  bundles all three open-source film dust-removal implementations into the
  Windows installer and portable builds — `film-dust` (MIT, detection and real
  pixel repair), `PURE Neg` (MIT, fibre/hair tracking, scratch/soft-dust review,
  structure protection, FibreNet model) and the official `OpenRevelare Models`
  `pureneg-<revision>-vN` runtime (`pureneg-cbcc9fc825ba-v1`; model host
  GPL-3.0; ONNX + DirectML/CPU on Windows/Linux, CoreML on macOS).
  `tools/prepare_ai_bundle.py` verifies and self-tests the official assets, then
  pre-extracts 269 files (~210 MB) into `seed/components`; on first launch
  `fcr/desktop.py` atomically releases them into the writable data directory
  `components/`, so detection and repair work fully offline even if the upstream
  project disappears. **Automatic updates remain enabled**: every start, every
  6 hours while running and manual checks query the latest stable upstream
  release; an update must carry GitHub Releases API SHA-256 asset digests, is
  staged under `components/.install-*`, passes Node / FibreNet / PURE Neg
  adapter self-tests, and only then atomically switches
  `pureneg-active-<platform>.json`; missing digests or any failure keep the
  current version. `FCR_PURENEG_AUTO_UPDATE=0` disables background checks.
- **Five Photoshop-style workflow features (v4.8.9.1.9 / v4.8.13.8)**:
  - **Dust/scratch retouching**: a new Repair tab with a content-aware healing brush
    (ring matching, feathered patch blend) and a fixed-offset clone stamp with a
    movable sample point, brush size/opacity, undo-last-stroke and clear, persisted
    per photo.
  - **History, named snapshots and virtual copies**: up to 30 undo/redo/jump steps
    and 30 named snapshots per photo in a new History tab; filmstrip context menu
    creates virtual copies (`root_id~vcN`) sharing the source file with independent
    edits and history.
  - **True crop, straighten and perspective**: a new Crop tab with rotation
    straighten (auto-scaled to avoid black corners), vertical/horizontal perspective,
    on-canvas crop box, reset, and live output pixel dimensions.
  - **Export As preview and estimated size**: the Output tab previews the rendered
    result and estimates file size for the current format/bits/quality; batch export
    shows a total size estimate. JPEG remains 8-bit; choose TIFF or PNG for 16-bit.
  - **Non-destructive edit stack and roll hand-off**: a single `FlexEdit` record
    stores crop/straighten/perspective/retouch strokes in `settings_list["FlexEdit"]`
    and flows through preview, live preview, thumbnails, auto-correct and export via
    `edits.apply_all`; save/apply/delete roll presets to hand settings to other
    photos on the same roll without overwriting their crop/retouch or resolution.
- **Developed vs. original comparison (v4.8.9.1.7 / v4.8.13.6)**: a
  three-state compare bar (Original / Split / Developed) at the top of the
  canvas, a left-column **View Original** toggle and a **Split Compare** command,
  plus hold `\` to peek at the untouched original and release to return. The
  original is rendered without corrections and is cached per photo.
- **Camera Raw–style context menus (v4.8.9.1.7 / v4.8.13.6)**: right-click the
  canvas for fit / 100% / zoom in / zoom out, original / split / developed,
  auto-levels, reset, export, save 3F, 0–5 star rating, pick / reject flags,
  color labels, Reveal in Explorer/Finder and Copy path. Right-clicking a
  filmstrip thumbnail adds open, batch export and remove-from-library.
- **PixCake-style filmstrip cards (v4.8.9.1.7 / v4.8.13.6)**: thumbnail cards
  now carry star ratings (click to set), pick/reject flags, color-label dots,
  edited and exported badges, All / Edited / Picked / Exported filter buttons,
  sort modes (library / filename / rating / edited), and previous / next scroll
  buttons. Shortcuts: `P` pick, `X` reject, `U` unflag, `0–5` rating, `6–9`
  color label.
- **Three themes** (v1.4.2): Light (classic), Dark, and Auto (follows Windows
  `AppsUseLightTheme`). Switch from **View → Appearance Theme** or the title-bar
  button; persisted in `library.json` and `localStorage`.
- **3F container compatibility**: big-endian TIFF layout; 14-bit scan data
  stored gamma-2.0 shifted left by 2; IFD0 / IFD1 8-bit preview / IFD2 16-bit
  preview / `0xC51A` thumbnail; `0xB4C7` SourceInfo; dual XML (`0xC519`) and
  binary (`0xB4C5`) settings; reader handles XML, binary, legacy `0xB4C0`,
  endianness, multi-strip, single-IFD Photoshop re-saves, and rejects camera
  `.3fr` with an explanatory error. Large files use lightweight previews with
  lazy full-resolution raw loading.
- **Cineon density-domain orange-mask removal** (v1.2.0): input from 3F linear
  14-bit raw or uncompressed 16-bit RGB/RGBA linear TIFF; `D = -log10(T)`
  per-channel density; base/film-white pickers, 0.5%/99.5% percentile alignment,
  gain/shift/blackpoint, Cineon anchors 95–685 (or 0–1023), input color-space
  matrices, and sRGB / Rec.709 / ARRI LogC3 (EI 800) / Cineon 10-bit outputs.
  Includes Cineon waveform, absolute density curves, roll settings, and a
  built-in help dialog (localized into all 8 languages) explaining the theory, formulas, references, and
  boundaries.
- **14-bit rendering pipeline**: published LUT order, negative toe/shoulder
  curve, 7-channel point curves, Contrast/Brightness, neutral gray curve,
  shadow/highlight/dot-color levels, selective color, Saturation, Lightness,
  mirror, USM, RGB-to-gray weights, and bit-depth packing. On a real Flextight X5
  3F regression, `with_usm=True` differs from the embedded IFD1 by 0.00785 gray
  levels on average (p95 = 0).
- **Flextight 848 protocol model**: CDB encoding/decoding, Sense data, firmware
  quartet validation (OSCode R185 / P3Main v10 / P3CCD v3 / OSLoader), Xilinx
  header parsing, and download block planning (plan only, never writes devices).
- **Holder optical codes**: 15-bit encoding/decoding over 33 cells × 0.08 cm,
  error classes, alias resolution, and 20+ standard holder/frame presets.
- **Simulated scanning**: demo / procedural / color-chart / arbitrary image
  input, frame and dpi-based geometry, realistic noise, dark/white calibration,
  interleaved row gaps, RGB alignment, and a 9-step scan log.
- **Classic desktop UI with modern logic**: Aero-style title bar, seven-item menu
  bar, left parameter column, central preview canvas (fit / 100% / zoom / crop
  guide / draggable split compare), right-side tool tabs (Histogram, Curves,
  Color, HSL, Density, Detail, FX, Repair, History, Crop, Output), top command bar, and bottom filmstrip.

### Screenshots

| Classic light workbench | Dark theme |
| --- | --- |
| ![Workbench](assets/screenshots/01_workbench.png) | ![Dark theme](assets/screenshots/19_theme_dark.png) |

| Density / orange-mask tool | Built-in density principles help |
| --- | --- |
| ![Density tool](assets/screenshots/13_density.png) | ![Density principles help](assets/screenshots/14_density_help.png) |

| Canvas box zoom (v4.8.9.1.9) | Zoomed result (v4.8.9.1.9) |
| --- | --- |
| ![Box zoom marquee](assets/screenshots/23_zoom_marquee.png) | ![Box zoom result](assets/screenshots/24_zoom_box_result.png) |

| Crop / straighten / perspective (4.8.9.1.9) | Repair brush (4.8.9.1.9) |
| --- | --- |
| ![Crop and perspective](assets/screenshots/25_crop_angle.png) | ![Heal brush](assets/screenshots/27_repair_heal.png) |

| History / snapshots (4.8.9.1.9) | Virtual copy (4.8.9.1.9) |
| --- | --- |
| ![History panel](assets/screenshots/29_history_panel.png) | ![Virtual copy](assets/screenshots/31_virtual_copy.png) |

| Export As preview (4.8.9.1.9) | Batch size estimate (4.8.9.1.9) |
| --- | --- |
| ![Export As preview](assets/screenshots/32_export_as_preview.png) | ![Batch estimate](assets/screenshots/33_batch_estimate.png) |

| HSL mixer (4.8.9.1.12) | Lens / film effects (4.8.9.1.12) |
| --- | --- |
| ![HSL mixer](assets/screenshots/35_hsl_panel.png) | ![FX panel](assets/screenshots/39_fx_panel.png) |

| Target adjustment (4.8.9.1.12) | Smart dust removal (4.8.9.1.12) |
| --- | --- |
| ![HSL target adjustment](assets/screenshots/36_hsl_target_drag.png) | ![Dust detection](assets/screenshots/40_dust_detected.png) |

| Before / after comparison (v4.8.9.1.12) | Camera Raw–style context menu (v4.8.9.1.12) |
| --- | --- |
| ![Compare original](assets/screenshots/17_compare_original.png) | ![Canvas context menu](assets/screenshots/17_context_menu_canvas.png) |

| PixCake-style filmstrip cards (v4.8.9.1.12) | Windows installer |
| --- | --- |
| ![Filmstrip marks](assets/screenshots/17_filmstrip_marks.png) | ![Installer](assets/screenshots/10_installer_welcome.png) |

| Import dialog |
| --- |
| ![Import dialog](assets/screenshots/15_open_dialog.png) |

`assets/screenshots/` now holds **52 PNGs**: 49 current `4.8.9.1.12` UI/feature/i18n screenshots plus 3 Windows installer / finish / uninstaller screenshots. More screenshots are available in [`assets/screenshots/`](assets/screenshots/).

## Download and install (Windows and macOS)

Get the latest files from [GitHub Releases](https://github.com/zhoumengyang17/FlexColor-Reborn/releases/latest)
(release **v4.8.13.14**: Windows build **4.8.9.1.15**, macOS build **4.8.13.14**). No Python installation is
required.

| Asset | Platform |
| --- | --- |
| [`FlexColor_Reborn_Setup_v4.8.9.1.15.exe`](https://github.com/zhoumengyang17/FlexColor-Reborn/releases/latest/download/FlexColor_Reborn_Setup_v4.8.9.1.15.exe) | Windows x64 installer |
| [`FlexColor_Reborn_Portable_v4.8.9.1.15.exe`](https://github.com/zhoumengyang17/FlexColor-Reborn/releases/latest/download/FlexColor_Reborn_Portable_v4.8.9.1.15.exe) | Windows x64 single-file portable |
| [`FlexColor_Reborn_Portable_v4.8.9.1.15.zip`](https://github.com/zhoumengyang17/FlexColor-Reborn/releases/latest/download/FlexColor_Reborn_Portable_v4.8.9.1.15.zip) | Windows x64 folder portable |
| [`FlexColor_Reborn_v4.8.13.14_macOS_arm64.dmg`](https://github.com/zhoumengyang17/FlexColor-Reborn/releases/latest/download/FlexColor_Reborn_v4.8.13.14_macOS_arm64.dmg) | macOS Apple Silicon |
| [`FlexColor_Reborn_v4.8.13.14_macOS_arm64.zip`](https://github.com/zhoumengyang17/FlexColor-Reborn/releases/latest/download/FlexColor_Reborn_v4.8.13.14_macOS_arm64.zip) | macOS Apple Silicon |
| [`FlexColor_Reborn_v4.8.13.14_macOS_x64.dmg`](https://github.com/zhoumengyang17/FlexColor-Reborn/releases/latest/download/FlexColor_Reborn_v4.8.13.14_macOS_x64.dmg) | macOS Intel |
| [`FlexColor_Reborn_v4.8.13.14_macOS_x64.zip`](https://github.com/zhoumengyang17/FlexColor-Reborn/releases/latest/download/FlexColor_Reborn_v4.8.13.14_macOS_x64.zip) | macOS Intel |
| [`FlexColor-Reborn-v4.8.13.14-Source.zip`](https://github.com/zhoumengyang17/FlexColor-Reborn/releases/latest/download/FlexColor-Reborn-v4.8.13.14-Source.zip) | Source |

Sizes and SHA-256 checksums for every asset are listed in `SHA256SUMS.txt` on the Release page.

Also published on the Release: `README.md`, `README.en.md`, `LICENSE`,
`THIRD-PARTY-NOTICES.md`, `requirements.txt`, and `SHA256SUMS.txt` (all SHA-256 checksums).

### Installer (Windows)

1. Run `FlexColor_Reborn_Setup_v4.8.9.1.15.exe` (Simplified Chinese, classic Windows
   wizard). Choose installation folder, shortcuts, and whether to launch.
2. Default install location is `%LOCALAPPDATA%\Programs\FlexColor Reborn`;
   **no administrator rights and no Python required**. Program files are
   ~396 MB including the ~210 MB bundled AI dust-removal components; first
   launch releases the bundled components and sample data into user data in a
   few seconds.
3. The app opens in a standalone Edge/Chrome `--app` window using its own browser
   profile. Closing the window stops the local server; relaunch from the
   shortcut next time.
4. User data (samples, exports, library index/thumbnails, logs, browser profile,
   and the offline AI components released on first launch under `components/`)
   is stored in `%LOCALAPPDATA%\FlexColor Reborn`, not in the program directory.

Silent options:

```powershell
FlexColor_Reborn_Setup_v4.8.9.1.15.exe /S /DIR="D:\Apps\FlexColor Reborn" /NODESKTOP /NOSTARTMENU /NOLAUNCH
Uninstall.exe /S
Uninstall.exe /S /PURGE
```

Uninstall from Start Menu, Windows Settings → Apps, or `Uninstall.exe`. By
default user data is kept; `/PURGE` or the uninstaller checkbox removes it.

> **SmartScreen:** the installer and executables are local builds without a
> commercial code-signing certificate. Windows may show "Windows protected your
> PC"; choose **More info → Run anyway** and verify `SHA256SUMS.txt`.

### Portable editions

- **Single-file portable:** `FlexColor_Reborn_Portable_v4.8.9.1.15.exe` — copy
  anywhere and double-click; extracts to a temp directory on first launch.
- **Folder portable ZIP:** `FlexColor_Reborn_Portable_v4.8.9.1.15.zip` — extract and
  run `FlexColorReborn.exe`.
- Both create `FlexColor_Reborn_Data` beside the executable for samples, exports,
  and logs, and do not write the registry.

### macOS (Apple Silicon and Intel)

1. Open `FlexColor_Reborn_v4.8.13.14_macOS_arm64.dmg` (M-series) or
   `FlexColor_Reborn_v4.8.13.14_macOS_x64.dmg` (Intel), drag **FlexColor Reborn** to
   **Applications**, and eject the disk image. The `.zip` builds contain the same
   `FlexColor Reborn.app`.
2. The app is ad-hoc signed (no Apple Developer ID), so on first launch use
   right-click → **Open**, or run:
   `xattr -dr com.apple.quarantine "/Applications/FlexColor Reborn.app"`.
3. The app opens in a standalone Chrome / Edge / Brave / Chromium / Vivaldi
   `--app` window when one is installed under `/Applications`; otherwise it opens
   the default browser and shows a dialog reminding you to close it when done.
4. User data lives in `~/Library/Application Support/FlexColor Reborn`.
5. Real Flextight 848 SCSI hardware transfer remains Windows-only; macOS
   supports the same 3F/TIFF processing, rendering, density work, library, batch
   export, and scanner simulator.

To build the macOS app locally on macOS (Python 3.13 + PyInstaller 6.22.3):

```bash
python tools/build_macos.py --arch arm64 --bundle-ai   # or --arch x64 --bundle-ai
python tools/macos_smoke.py "dist/FlexColor Reborn.app"
```

For macOS 11.0 compatibility, the `Build macOS` workflow installs a NumPy 2.5.5
wheel built for the lowest deployment target of each architecture
(`macosx_11_0_arm64` for arm64, `macosx_10_13_x86_64` for x64). `build_macos.py`
checks every bundled Mach-O and aborts if any main-program binary requires a
macOS version higher than `LSMinimumSystemVersion=11.0`; the optional bundled AI
runtime under `seed/components` (Node.js 24 plus native `image-codec` / `filmdust.node`)
is checked separately against macOS 14.0, the minimum reported by those upstream Mach-O binaries. Combined `SHA256SUMS.txt` files can
be generated with `python tools/make_checksums.py --out SHA256SUMS.txt ...`,
which always writes LF line endings.

## Quick start (source)

Requirements: Windows / macOS / Linux, Python ≥ 3.11, `numpy>=1.26`,
`Pillow>=10`.

```bash
git clone https://github.com/zhoumengyang17/FlexColor-Reborn.git
cd FlexColor-Reborn
python -m pip install -r requirements.txt
python -m fcr serve
```

Open <http://127.0.0.1:8765> (the default command opens the browser
automatically). On Windows you can also run `run_flexcolor.cmd`
(`FCR_PORT` changes the port). Optional editable install:

```bash
python -m pip install -e .
fcr serve
```

If `examples/demo_848.fff` is missing, the first launch generates it from
`assets/demo_scene.jpg` in about two seconds (24.97 MB).

### Importing photos

Use the top command bar: **Import Photos** (multi-select `.fff/.3f/.tif/.tiff`),
**Import Folder** (recursive), or drag files/folders onto the window. Imported
photos join the bottom filmstrip and open automatically; settings and the active
photo persist across restarts.

## CLI

```text
python -m fcr serve   [--host 127.0.0.1] [--port 8765] [--no-browser]
python -m fcr info    <file.fff> [--json]
python -m fcr develop <file.fff> -o out.tif [--preset positive] [--format tif|jpg|png]
                      [--bits 8|16] [--quality 92] [--dpi 950] [--auto-levels]
                      [--exposure ±N] [--shadow N] [--highlight N] [--gamma G] [--saturation S]
                      [--settings settings.json]
python -m fcr make3f  -i photo.jpg -o out.fff [--preset positive] [--dpi 300] [--max-side 4096] [--title ...] [--mirror]
python -m fcr scan    [-o out.fff] [--simulate demo|procedural|chart|路径] [--frame 6×4.5|760a:2|35mm|4x5|6x7]
                      [--dpi 950] [--firmware-dir DIR] [--seed N] [--json]
python -m fcr firmware [inspect|plan] [dir] [--plan] [--json]
python -m fcr holders [--json]
python -m fcr presets [--json]
python -m fcr doctor
```

Examples:

```powershell
python -m fcr info examples\demo_848.fff
python -m fcr develop examples\demo_848.fff -o out\demo.tif --preset film_look
python -m fcr develop examples\demo_848.fff -o out\demo.jpg --format jpg --bits 8 --quality 98
python -m fcr make3f -i assets\demo_scene.jpg -o out\my.fff --dpi 300
python -m fcr scan --simulate chart --frame 6×6 --dpi 950 -o out\scan_6x6.fff --json
```

`firmware` only validates user-provided firmware files and generates a download
plan; it never connects to or writes a device, and no firmware is distributed.

## Tests and verification

```powershell
python -m unittest discover -s tests -v
python tools\selftest_core.py
python tools\selftest_more.py
python -m fcr doctor
```

Current release Windows 4.8.9.1.15 / macOS 4.8.13.14 verification summary (2026-12-23):

- **Bundled offline AI components**: `tools/prepare_ai_bundle.py` validates and self-tests the official `pureneg-cbcc9fc825ba-v1` assets and pre-extracts them into `seed/components` (269 files, 210,038,197 B); the Windows installer and both portable builds embed them by default (`--no-bundle-ai` opts out; `build_macos.py --bundle-ai` does the same on macOS, and the `Build macOS` workflow builds both architectures with `--bundle-ai`). `fcr/desktop.py::prepare_data_root` releases them atomically into the writable data directory `components/` on first launch, upgrades an older active pointer, preserves a higher user-updated version and falls back to the bundled copy if the pointer target is missing or unsafe. Upstream auto-updates remain enabled and failures keep the current bundled/updated version. The AI panel license note and all eight languages were updated to state that components are bundled and work offline.
- **Checks**: `pytest tests -q` **160 passed, 2 skipped, 26 subtests passed** (17 tests in `tests/test_ai_dust_v481313.py`, adding bundled-seed release/upgrade/preserve/fallback/unsafe-pointer coverage); `tools/ui_smoke.py` **87 / 87 passed** with no uncaught JS exceptions; `node --check` and `compileall` passed.
- **Real offline E2E**: after silent install, fresh-data-directory runs of the installed app, single-file portable and folder portable all released 269 bundled files, reported `pureneg-cbcc9fc825ba-v1` / DirectML / ONNX installed, and with `FCR_PURENEG_AUTO_UPDATE=0` succeeded in `/api/dust/ai/detect` on the demo 3F, repairing **51 regions / 32,386 pixels**; uninstall removed the application directory and HKCU uninstall entry.
- **Release assets**: Windows installer / single-file portable / folder portable ZIP, macOS arm64 / x64 `.dmg` and `.zip`, source archive `FlexColor-Reborn-v4.8.13.14-Source.zip`, plus `SHA256SUMS.txt`, `SHA256SUMS_macOS_arm64.txt` and `SHA256SUMS_macOS_x64.txt` on GitHub Release `v4.8.13.14`.

Previous release Windows 4.8.9.1.12 / macOS 4.8.13.11 verification summary:

- **Bug-fix release**: fixed develop/crop debounce races when switching photos, importing, batch-editing, exporting, and using history/snapshots/roll preset/repair tools; restored virtual-copy `library_id` after batch operations; truncated stale redo branches; queued rapid density actions; unified grayscale image shape contract in effects; invalid numeric API parameters now return 400; batch JPEG summary always reports 8 bits; TIFF input cannot be saved as 3F; fixed 14-bit Highlight overflow.
- **Checks**: `pytest tests -q` **143 passed, 2 skipped, 26 subtests passed** on Windows 11; `tools/ui_smoke.py` **86 / 86 passed** with no uncaught JS exceptions; `node --check fcr/web/app.js` and `python -m compileall -q fcr tests` passed. About dialog, CLI/API and PE resources report **Windows `4.8.9.1.12`** and **macOS `4.8.13.11`**.
- **Windows build**: installer, single-file portable and folder portable are rebuilt from the tagged commit; checksums are in `SHA256SUMS.txt` on the Release page.
- **macOS build**: built and smoke-tested by the `Build macOS` workflow on both arm64 and x64 runners (unit tests, ad-hoc signing, zip verification, headless smoke, Info.plist version 4.8.13.11, minimum macOS 11.0); checksums are in `SHA256SUMS_macOS_arm64.txt` / `SHA256SUMS_macOS_x64.txt`.

Historical Windows 4.8.9.1.9 / macOS 4.8.13.8 verification summary:

- **124 passed, 2 skipped, 18 subtests passed** with `pytest tests` on
  Windows 11; `tests/test_features_v48919.py` adds seven tests covering
  retouch/crop/history/snapshots/virtual copies/roll presets/Export As preview
  estimation and persistence. Version strings, About dialog, CLI/API and PE
  resources report **Windows `4.8.9.1.9`** and **macOS `4.8.13.8`**.
- **Five Photoshop-style features (v4.8.9.1.9 / v4.8.13.8)**: content-aware
  healing brush and fixed-offset clone stamp with per-photo persistence; 30-step
  history, 30 named snapshots per photo and virtual copies; true crop,
  straighten (auto-scaled to avoid black corners) and perspective with live
  output size; Export As preview and estimated file size for single and batch
  export; non-destructive `FlexEdit` stack plus same-roll parameter
  save/apply/delete without overwriting target crop/retouch or resolution.
- **Real browser checks**: `tools/ui_smoke.py` **83 / 83 passed**; five-feature
  browser check **31 passed, 0 failed**; eight-language new-panel check **0
  untranslated strings**; `node --check app.js / i18n.js` passed.
  `i18n-data.js` carries 1211 strings × 7 target languages + 13 help blocks.
- **Screenshots**: 37 PNGs in `assets/screenshots/` — 34 current `4.8.9.1.9`
  UI/feature screenshots (new 25–34: crop, heal, clone, history, snapshots,
  virtual copy, Export As preview, batch estimate, dark crop) plus 3 installer
  wizard shots; personal paths redacted.
- **Windows installer / portable (4.8.9.1.9)**: rebuilt `FlexColor_Reborn_Setup_v4.8.9.1.9.exe` (52,392,448 B, SHA-256 `206dea2220f45ba6dd1745ab88594c8e047155b3276fe9390116ce6eff4c4ad4`), `FlexColor_Reborn_Portable_v4.8.9.1.9.exe` (52,220,008 B, SHA-256 `853ec9b7ed6f753c82b8570aef7439a260ebe0e220ecfc3c79d91bb005e3055c`) and `FlexColor_Reborn_Portable_v4.8.9.1.9.zip` (52,155,788 B, SHA-256 `650d2c9a6b52b2e805c6e62581e10238f6443f900c1fe2cae989443e0ab36a8a`, 125 entries, ZIP integrity and top-level directory verified); PE resources report 4.8.9.1.9. Silent installed, single-file portable and folder portable E2E all passed (version, crop/perspective, retouch, history/snapshots, roll presets, virtual copy, Export As preview/estimate, single and batch export, raw preview); silent uninstall removed the install directory and registry entry.
- **macOS (4.8.13.8)**: metadata synced in source, docs and build scripts;
  no CI run or push this round as requested, macOS packages will be built on
  the next release.

Historical Windows 4.8.9.1.8 / macOS 4.8.13.7 verification summary:

- **110 passed, 2 skipped (112 tests)** on Windows 11; version strings, About
  dialog, CLI/API, PE resources and docs report **Windows `4.8.9.1.8`** and
  **macOS `4.8.13.7`**. This round was kept local as requested: no GitHub push,
  Release or macOS CI run; macOS build metadata is updated for the next release.
- **Canvas zoom & pan (v4.8.9.1.8 / v4.8.13.7)**: left-button marquee zooms to the
  selected region and centers it, wheel zooms around the pointer, Space + drag or
  middle-button drag pans, double-click toggles Fit / 100%; Esc cancels. Gesture
  state clears on pointer cancel and window blur. `tools/ui_smoke.py` gained four
  real CDP checks (83 / 83 passed, 24 current screenshots; 27 PNGs including 3
  installer wizard shots).
- **Eight-language localization**: headless Edge E2E passed (`E2E OK`);
  `i18n-data.js` now carries 1005 strings × 7 target languages + 13 help blocks;
  the new gesture tooltip was checked in all seven translations.
- **Windows installer / portable (4.8.9.1.8)**: rebuilt
  `FlexColor_Reborn_Setup_v4.8.9.1.8.exe` (52,285,952 B, SHA-256
  `aad74a56e65cc28769aa0bcc53538a7000e5db6bf53eb1cb8b000e4ef28b6b07`),
  `FlexColor_Reborn_Portable_v4.8.9.1.8.exe` (52,119,499 B, SHA-256
  `5ee5c7b9d2ef2b0c2d33fe39b9affe5a7ae25bce1fdba2bb81dadabc202928a7`) and
  `FlexColor_Reborn_Portable_v4.8.9.1.8.zip` (52,050,714 B, SHA-256
  `ebbd1e969192c027cc817767feb3f12d336b81ca6954e13670a3e30cbea3d664`).
  Silent installed, single-file portable and folder portable E2E all passed
  (version, zoom assets, i18n, marks, single/batch export, raw preview); silent
  uninstall removed the install directory and registry entry.

Historical Windows 4.8.9.1.7 / macOS 4.8.13.6 verification summary:

- **110 passed, 2 skipped (112 tests)** on Windows 11 (the skipped cases are the
  opt-in real firmware directory test and the POSIX file-lock test, which runs on
  macOS/Linux). Version strings, About dialog, CLI/API, installer metadata, docs
  and asset filenames report **Windows `4.8.9.1.7`** and **macOS `4.8.13.6`**,
  matching Release tag **`v4.8.13.6`**.
- **Three workflow features (v4.8.9.1.7 / v4.8.13.6)**: before/after comparison
  (Original / Split / Developed bar, View Original toggle, hold `\` peek);
  Camera Raw–style canvas and thumbnail context menus (fit / zoom, compare,
  auto-levels, reset, export, save 3F, 0–5 stars, pick/reject flags, five color
  labels, Reveal in Explorer/Finder, copy path; thumbnails also open / batch
  export / remove); PixCake-style filmstrip cards (clickable stars, flags,
  color dots, edited / exported badges, All / Edited / Picked / Exported filter,
  library / filename / rating / edited sort, scroll buttons, `P` / `X` / `U`,
  `0–5`, `6–9` shortcuts). `library.json` persists `rating`, `flag`,
  `color_label` and `exported`; `POST /api/library/mark` validates and stores
  marks (HTTP 400 for 6 / -1 / 2.5 / `true` / unknown flag or color, 404 for
  unknown id); single and batch export mark entries `exported=true`;
  `/api/reveal` with `select_file=true` invokes `explorer.exe /select` on
  Windows and `open -R` on macOS. `tests/test_library_modern.py` covers static
  contract tokens plus `test_07_library_marks_exported_and_reveal_select`
  (8 tests in that module).
- **79 / 79 real-browser UI smoke checks passed** with no uncaught JS exceptions
  and 22 current `4.8.9.1.7` screenshots (About dialog/footer `v4.8.9.1.7`;
  `assets/screenshots/` has 25 PNGs including 3 installer/uninstaller shots),
  including before/after comparison, canvas context menu, filmstrip marks and
  filter, and the exported badge appearing after batch export.
- **Eight-language localization verified**: headless Edge E2E cycled all 8
  languages and verified `html lang/dir`, Arabic RTL, translated help blocks and
  dynamic toasts, `localStorage` + server sync, reload persistence, and zero
  `[[n]]` residue. The rebuilt catalog carries 1004 strings × 7 target languages
  plus 13 help blocks, including the new comparison / menu / filmstrip strings;
  layout checks at 1600 px and 1360 px in Russian, Arabic and French found no
  filmstrip header or context-menu overflow or truncated mark rows.
- **Windows installer / uninstaller / portable (4.8.9.1.7)** were rebuilt; both
  installed and single-file portable builds reported `/api/state` version
  `4.8.9.1.7`, exercised the new marks / reveal / export flow, and silent
  uninstall removed the install directory. **macOS arm64 / x64 rebuilds
  (4.8.13.6)** are built and smoke-checked by `Build macOS`; see
  `SHA256SUMS.txt` (LF line endings, directly usable with `sha256sum -c`).

Historical Windows 4.8.9.1.5 / macOS 4.8.13.4 verification summary:

- **106 passed, 2 skipped (108 tests)** on Windows 11 (the skipped
  cases are the opt-in real firmware directory test and the POSIX file-lock test,
  which runs on macOS/Linux). Version strings, About dialog, CLI/API, installer
  metadata, docs and asset filenames report **Windows `4.8.9.1.5`** and
  **macOS `4.8.13.4`**, matching Release tag **`v4.8.13.4`**.
- **68 / 68 real-browser UI smoke checks passed** with no uncaught JS exceptions
  and 19 current `4.8.9.1.5` screenshots (About dialog/footer `v4.8.9.1.5`),
  including three new gray-point drag checks: live half-resolution preview while
  dragging, full-resolution commit on release while keeping picker mode, and
  dragging the yellow crosshair directly after leaving picker mode.
- **Gray-point drag E2E verified with real mouse events**: live preview updates
  while dragging, `Esc` cancels and restores the previous gray point, dark/clipped
  positions show an inline warning without corrupting state and restore the
  marker on release, with zero uncaught JS errors. The new gray-point strings
  were added to all eight UI language catalogs (930 strings × 7 languages).
- **Eight-language localization verified**: headless Edge E2E cycled all 8
  languages and verified `html lang/dir`, Arabic RTL, translated help blocks and
  dynamic toasts, `localStorage` + server sync, reload persistence, and zero
  `[[n]]` residue.
- **Windows installer / uninstaller / portable (4.8.9.1.5)** were rebuilt and
  verified; **macOS arm64 / x64 rebuilds (4.8.13.4)** are built and smoke-checked
  by `Build macOS`; see `SHA256SUMS.txt` (LF line endings, directly usable with
  `sha256sum -c`).

Historical Windows 4.8.9.1.3 / macOS 4.8.13.2 verification summary:

- **105 unit tests: 103 passed, 2 skipped**; 65 / 65 real-browser UI smoke checks;
  Windows installer / portable 4.8.9.1.3 and macOS arm64 / x64 4.8.13.2 builds
  for Release `v4.8.13.2`.

Historical v4.8.13.1 verification summary: macOS builds of `v4.8.13.1` were
rebuilt and checked, but third-party static review found a minimum-OS mismatch
(`Info.plist` declared macOS 11.0 while the selected NumPy 2.5.5 extensions
required macOS 14.0) and a CRLF `SHA256SUMS.txt`. Both are fixed in
**macOS 4.8.13.2 / Release `v4.8.13.2`**; the `v4.8.13.1` Release remains unchanged.

Historical v4.8.9.1.3 verification summary (unified version number):

- **103 unit and API tests: 101 passed, 2 skipped** on Windows 11 (the skipped
  cases are the opt-in real firmware directory test and the POSIX file-lock test,
  which runs on macOS/Linux). Version strings, About dialog, CLI/API, installer
  metadata, docs and asset filenames all report `4.8.9.1.3` / `v4.8.9.1.3`.
- **65 / 65 real-browser UI smoke checks passed** with no uncaught JS exceptions,
  19 screenshots, and the About dialog/footer reporting `v4.8.9.1.3`.
- **Windows installer / uninstaller / portable and macOS arm64 / x64 builds**
  are rebuilt for `4.8.9.1.3`; see `SHA256SUMS.txt` on the `v4.8.9.1.3` Release.

Historical v1.4.2 verification summary:

- **83 unit and API tests** (settings, 3F container, pipeline, density / TIFF
  input, protocol and firmware, scanner, web API, static UI contracts, themes,
  library persistence, batch export, JPEG sampling). On a machine with a local
  firmware directory all 83 pass; a clean public clone reports 82 passed + 1
  skipped (firmware-specific test auto-skips, other firmware assertions cover the
  documented degraded path).
- **63 / 63 real-browser UI smoke checks passed** with no uncaught JS exceptions
  and 18 UI screenshots (plus 3 installer/uninstaller screenshots).
- **Windows installer / uninstaller / portable E2E passed**: silent install and
  uninstall (rc=0), registry metadata `FlexColor Reborn 1.4.2` / `1.4.2`,
  native dialog ownership/top-most/taskbar dedupe, theme persistence, batch
  import/auto-levels/export, and single-file portable smoke test.
- **37-image 16-bit TIFF workflow** (v1.4.0 kernel, unchanged in v1.4.2):
  37/37 import, 37/37 auto-levels, 37/37 JPEG Q98 4:4:4 export, average 6.96 MB,
  all output validated.

CI runs the full test suite and CLI smoke test on Windows with Python 3.11 and
3.13 (see `.github/workflows/ci.yml`).

## Project layout

```text
FlexColor-Reborn/
├─ fcr/                  Python package (backend, CLI, web UI assets)
│  ├─ settings.py         Settings model, defaults, 7 built-in presets
│  ├─ settings_binary.py  0xB4C5 binary settings and XML payload
│  ├─ tiffio.py          TIFF / IFD reader and writer
│  ├─ tiffsource.py      Uncompressed 16-bit linear TIFF input adapter
│  ├─ threef.py          3F container, gamma-2 encoding, previews/thumbnails
│  ├─ pipeline.py        14-bit rendering pipeline, LUTs, histogram, packing
│  ├─ density.py         Cineon density-domain engine and diagnostics
│  ├─ protocol.py        848 CDB / Sense / firmware header models
│  ├─ firmware.py        848 firmware validation and block plan
│  ├─ holders.py         Holder optical-code codec and frame table
│  ├─ scanner.py         Simulated scanning pipeline
│  ├─ win_scsi.py        Windows read-only SCSI probe and struct layout
│  ├─ dialogs.py         Native file/folder dialogs (Win32 + fallback)
│  ├─ server.py          Local HTTP API and static file serving
│  ├─ desktop.py         Desktop launcher (single instance, app window)
│  ├─ cli.py             CLI
│  └─ web/               index.html, app.css, app.js, favicon.ico
├─ assets/               Demo image, self-drawn icon, screenshots
├─ examples/             demo_848.fff and its simulated scan log
├─ tests/                103 unittest cases
├─ tools/                Self-tests, UI smoke, icon builder, installer build
├─ docs/                 Architecture, density principles, compatibility, clean-room
├─ .github/              CI, issue forms, PR template
├─ reports/              Dated release-readiness audit reports
├─ CHANGELOG.md
├─ CONTRIBUTING.md · CODE_OF_CONDUCT.md · SECURITY.md
├─ THIRD-PARTY-NOTICES.md
├─ requirements.txt · pyproject.toml · run_flexcolor.cmd
└─ LICENSE (MIT)
```

## Documentation

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — modules, data flow, 3F layout,
  pipeline order, density engine, 848 workflow, web API and frontend.
- [docs/DENSITY_PRINCIPLES.md](docs/DENSITY_PRINCIPLES.md) — orange-mask theory,
  Cineon anchors, formulas, workflow mapping, discussion-derived boundaries,
  parameter reference, sources and clean-room statement.
- [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md) — implemented, approximated,
  unimplemented features and known limits.
- [docs/CLEANROOM.md](docs/CLEANROOM.md) — clean-room sources and boundaries.
- [CHANGELOG.md](CHANGELOG.md) — version history.
- [CONTRIBUTING.md](CONTRIBUTING.md) · [SECURITY.md](SECURITY.md) ·
  [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md)

## Scope and limitations

This is an independent clean-room implementation and is not affiliated with
Hasselblad / Imacon. Explicitly out of scope:

- Tethered capture, Photoshop 3F plug-in, Windows Shell extension, FCRP service;
- the original `ApplyDust` field (no-op / not written back here; this software instead provides heuristic smart dust removal plus an optional AI Deep Dust Removal component stored in the non-destructive `FlexEdit` stack), complete SCSI
  transport for real scanners (layout and read-only probing only);
- BigTIFF, 16-bit JPEG, HEIC; TIFF input is limited to uncompressed baseline
  16-bit RGB/RGBA (not 8-bit, compressed, `PlanarConfig=2`, or BMP), and TIFF
  input cannot be saved back as 3F;
- automatic loading of external 3D LUTs (LogC3 / Cineon10 intermediates can be
  exported for external grading);
- real Flextight 848 hardware scanning is **not validated**: the simulator is
  based on public protocol material and download plans are never executed.

The local HTTP server has no authentication and binds `127.0.0.1` by default;
do not expose it to untrusted networks. Rendered output is not guaranteed to be
pixel-identical to other implementations.

## Acknowledgements and license

- Format and protocol details come mainly from the public
  [narrowstacks/flexdrum](https://github.com/narrowstacks/flexdrum) `docs/re`
  notes and read-only static observation; density-domain theory follows public
  Cineon material and community discussion. No third-party GPL code or proprietary
  assets are included. See [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
- AI Deep Dust Removal: `film-dust` and `PURE Neg` are MIT-licensed; the
  `OpenRevelare Models` model host is GPL-3.0. The Windows installer and portable
  builds bundle all three implementations (`seed/components`, ~210 MB extracted;
  released on first launch into the user data `components/` directory for offline
  use). The source repository and Git history do not contain these binaries;
  licence texts and third-party notices ship with the components and installer
  documentation; see [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
- Source code is released under the [MIT License](LICENSE). `FlexColor`,
  `Hasselblad`, `Imacon`, and `Flextight` are trademarks of their respective
  owners, used only to describe compatibility.

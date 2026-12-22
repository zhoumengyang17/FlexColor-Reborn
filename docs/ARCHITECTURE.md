# 架构说明

本文描述 FlexColor Reborn 的模块划分、关键数据流、3F 容器布局、显影管线顺序、Cineon 密度域去色罩、Flextight 848 模拟流程、Web API 与前端结构。所有描述以本仓库当前代码为准（v1.4.3）。

## 1. 总览

```text
┌──────────────────────────── fcr/web（无框架单页） ────────────────────────────┐
│ index.html · app.css · app.js                                                │
│ 经典 FlexColor/Win7 工作台 / 命令栏 / 左参数栏 / 中央画布 / 底部胶片图库 / 右工具窗 │
└───────────────▲──────────────────────────────────────────────┬───────────────┘
                │ JSON / JPEG / 缩略图 / 静态资源               │ POST JSON
┌───────────────┴──────────────────────────────────────────────▼───────────────┐
│ fcr/server.py    AppState（RLock 保护）+ 图库/批处理 + Handler（Threading）   │
└───────┬───────────────────┬───────────────────┬───────────────────┬──────────┘
        │                   │                   │                   │
┌───────▼───────┐ ┌─────────▼────────┐ ┌────────▼────────┐ ┌────────▼─────────┐
│ threef.py     │ │ pipeline.py      │ │ scanner.py      │ │ firmware.py      │
│ 3F 容器读写   │ │ 14-bit 显影管线  │ │ 848 模拟扫描    │ │ 固件校验 / 计划  │
│ tiffio.py     │ │ density.py       │ │ + 校准 / 对齐   │ │ protocol.py      │
│ settings*.py  │ │ tiffsource.py    │ │ holders.py      │ │ win_scsi.py      │
└───────────────┘ └──────────────────┘ └─────────────────┘ └──────────────────┘
        │                                                          │
        └──────────────────── fcr/cli.py（统一命令行入口）──────────┘
```

- **依赖**：Python ≥3.11 标准库 + `numpy`（数组运算）+ `Pillow`（JPEG/8-bit PNG/TIFF 编码与 sRGB ICC 生成）；16-bit PNG 由 `fcr/pngio.py` 用标准库 `zlib`/`struct` 写出。没有 Web 框架、没有前端构建链、没有 CDN。
- **线程模型**：`RebornHTTPServer` 继承 `ThreadingHTTPServer`，`AppState` 用 `threading.RLock` 串行化状态读写，因此同一时刻只会有一个显影/导出/扫描操作修改状态；批量任务期间通过无锁 `/api/progress` 轮询进度快照 `batch_progress`。前端对滑块输入做 110 ms 防抖，并用 `AbortController` 取消过期请求，避免请求乱序覆盖新状态。
- **图库模型（v1.4.0）**：`out/library/library.json` 保存条目列表、`active_id` 与排序；每项含 `id`=`sha1(normcase resolved path)[:12]`、`path`、`name`、`width/height/dpi`、`kind`（3f/tiff）、`file_size`、`added_at`、`thumb_rev`、`edited`、`settings_list`、`active`、`missing`；`out/library/thumbs/<id>_<rev>.jpg` 为缩略图。启动 `_load_library()` 恢复并过滤缺失源文件，`open_startup()` 优先恢复图库活动照片，失败再回退内置示例。任何 `open_path()`（含示例、扫描结果、上传、原生对话框与 CLI 导入）都会 `_upsert_entry()` 自动登记图库。
- **错误模型**：领域异常继承 `fcr/errors.py` 的 `FcrError`（`FormatError`、`UnsupportedError` 等）；HTTP 层 `ApiError(status, message)` 直接映射为 `{"error": ...}` JSON。

## 2. 模块职责

| 模块 | 职责 |
| --- | --- |
| `fcr/settings.py` | `SettingsList` / `ImageSetting` / `ImageCorrection` / `ImageDescription` 的内存模型与访问器（`highlight4`、`shadow4`、`gray4`、`color_corr`、`gradation_points`…）、默认值、归一化（`normalize_settings_list`）、7 个内置预设（`PRESETS`、`preset_correction`、`preset_for_correction`）、XML plist 序列化（含 `DensityCorrection`）。 |
| `fcr/settings_binary.py` | `0xB4C5` 二进制设置编解码（列表结构 + `CImageSetting` v1 + 版本化的 correction/description）；`0xC519` XML 标签载荷（4 字节大端长度 + XML，补齐到 400000 B）与 `0xB4C5` 载荷（补齐到 200000 B）。 |
| `fcr/tiffio.py` | 最小但完整的 TIFF/IFD 读写：大/小端、SHORT/LONG/RATIONAL/ASCII/BYTE/UNDEFINED、内联与偏移值、多 strip、按需读取标签；新增 `image_info()` / `validate_image()`（只校验 IFD/strip、不复制整幅像素）、`read_rows_raw()`（按行块读取）。 |
| `fcr/threef.py` | 3F 容器：`write_3f()`、`ScanFile.open()`、`load_raw()`、`load_preview1()`、`load_preview2()`、`preview_raw()`、`sample_raw_preview()`、`read_raw_rows()`、`info()`；缩略图解析到 `ScanFile.thumbnail`（`_parse_thumbnail`）；gamma-2.0 存储编解码；`SourceInfo`（`0xB4C7`）、IPTC/Photoshop IRB、缩略图 v3（`0xC51A`）；读取端依次尝试 XML → 二进制 → 旧版 `0xB4C0` 设置。v1.3.0 兼容 Photoshop 等重存的单 IFD RGB16 3F（`resaved=True`，缺失私有设置/预览时按默认正片设置打开并给出提示），拒绝相机 `.3fr`；经典 3F 像素 `sample >> 2` 直接进入 gamma-2 工作域，不再二次平方；大文件预览从 IFD0 mmap 跨步抽样，不把整幅 1 GB 级 raw 读入内存；`_sha256_16` 对 >32 MB 文件抽取头/中/尾指纹。 |
| `fcr/pipeline.py` | 14-bit 显影：LUT 构建（带 LRU 缓存）、`apply_tone`、`apply_color_map`、`apply_lightness`、`mirror_image`、`apply_usm`、`develop`、`pack_output`、`histogram_from_dev`、`stats_from_dev`、`auto_levels`、`downscale_max_side`（支持 16-bit `max_value`）。 |
| `fcr/density.py` | Cineon 密度域去色罩：`default_density` / `safe_density`（含 `GrayPoint` / `GrayPointXY` / `HasGrayPoint`）、RGB→XYZ D65→线性 Rec.2020 输入矩阵、`raw_to_density`（\(D=-\log_{10}T\)）、`sample_patch`（片基/白场/灰点小片区域中位数；灰点拒绝太暗与高光溢出）、`clear_gray_point`、`auto_align`（0.5%/99.5% 密度百分位）、`recalc_density_from_samples`、`map_density_to_codes`（95–685 或 0–1023 + Blackpoint）、`gray_point_state` / `gray_point_info`（显示线性域亮度守恒三通道增益，Cineon10 等效码值平移）、`render_density`（应用灰点增益后编码 sRGB / Rec.709 / ARRI LogC3 EI800 / Cineon10 + Exposure/Contrast/Saturation/Temperature/Tint）、`pack_density`、`analyze`（3×256 波形、96 点绝对密度曲线、码值/斜率/钳位统计、`gray` 摘要）、同卷 JSON `save_roll` / `load_rolls` / `apply_roll` / `delete_roll`。 |
| `fcr/geometry.py` | **v4.8.9.1.10**：真实裁剪、拉直与透视几何；`rotate_scale`（约 3 px 安全边距，避免旋转 / 透视双三次核采到黑角）、梯形垂直 / 水平透视、归一化裁剪坐标与输出尺寸计算。 |
| `fcr/retouch.py` | **v4.8.9.1.10**：灰尘 / 划痕修复；修复画笔环带匹配 + 羽化内容感知补丁（`_apply_one` heal），固定偏移 donor 的仿制图章（clone + valid 掩码），笔划增删 / 清空 / 开关。 |
| `fcr/effects.py` | **v4.8.9.1.12**：胶片 / 3F 特效与辅助算法 — 8 色段 HSL + 总控（带饱和度门限）、黑白胶片滤镜、Structure / Glow、镜头畸变 / 横向色差、胶片颗粒、暗角、智能除尘（亮 / 暗斑拆分检测 `_detect_dust_sign` + 紧实度 / 圆环约束）、自动裁黑边 `detect_borders`（只在内缩方向裁切）、`apply_finish` 与 `summary`。纯 numpy 自研，无外部依赖。 |
| `fcr/edits.py` | **v4.8.9.1.12**：非破坏调整栈 `FlexEdit`（裁剪 / 拉直 / 透视 / 修复笔划 / `effects` 特效）与统一 `apply_all`；预览、实时预览、缩略图、批量自动校正、导出统一调用。 |
| `fcr/rolls.py` | **v4.8.9.1.12**：同卷参数 `out/roll_presets.json` 保存 / 应用 / 删除；应用时继承 `effects`（不继承逐张除尘点），不覆盖目标的 `FlexEdit` 与 `Resolution`。 |
| `fcr/ai_dust.py` | **v4.8.9.1.15**：AI 强力除尘组件（PURE Neg + film-dust + FibreNet）。Windows 安装包 / 便携版与 macOS Release `.app` 默认内置离线预打包组件（`seed/components`，Windows x64 为 269 文件约 210 MB，由 `tools/prepare_ai_bundle.py` 校验自检生成；macOS 按当前架构准备 CoreML 运行时），首次启动由 `fcr/desktop.py::_seed_bundled_components` 原子释放到数据目录 `components/`；仍保留上游自动更新。按平台选择 `win-x64` / `darwin-arm64` / `darwin-x64` / `linux-x64` 运行时；动态发现 `Toshihiko-Lin/openrevelare-models` 官方 `pureneg-<revision>-vN` 发行版（GitHub Releases API 提供资产大小与 SHA-256，Gitee 作为发现/下载镜像但必须由 GitHub 摘要校验），首次离线可回退固定基线 `pureneg-cbcc9fc825ba-v1`。下载校验 Node.js、`engine-sources.zip` 与平台 runtime（HEAD/落盘大小与 SHA-256、防路径穿越/符号链接安全解压），在 `components/.install-*` 暂存目录完成 Node、FibreNet 模型与 PURE Neg 适配器自检后原子切换 `pureneg-active-<平台>.json` 指针，失败自动保留旧版；`update-check.json` 缓存 6 小时并支持强制检查。`_ModelHost` 常驻进程协议（Windows/Linux ONNX/DirectML，macOS `image-codec` CoreML）生成 FibreNet 概率图；Node 适配器调用 PURE Neg `processScan`，返回全分辨率稀疏增量 `idx(int32)+delta(float16 RGB)` 与下采样 `preview(float16 H×W×3)`；`save_delta` / `load_delta` 以 `dust_masks/<24位hex>.npz` 存取；`apply_delta` 支持全分辨率稀疏、预览双线性缩放、灰度/浮点/RGBA 与 `Mirror` 水平翻转。 |
| `fcr/tiffsource.py` | `TiffDocument`：`TiffFile` 读取未压缩 baseline 16-bit RGB/RGBA TIFF（拒绝 8-bit、压缩、PlanarConfig=2、非 RGB、BigTIFF）；`info()` 返回 `kind="tiff"`、`can_save_3f=false`；默认密度启用、`InputSpace=AdobeRGB`、`OutputSpace=sRGB`；旧 14-bit 管线使用时可右移 2 位。 |
| `fcr/protocol.py` | Flextight 848 协议模型：`read10_cdb`、`set_window_cdb`（68 B）、`reboot_cdb`、`stop_cdb`、INQUIRY 页、Mainboard 页（`0x19`）编解码、`parse_sense`、SRAM 等。 |
| `fcr/firmware.py` | 848 固件四件套（`oscode.bin`、`p3main.bit`、`p3ccd.bit`、`osloader.bin`）的识别、版本/修订提取、Xilinx 同步头剥离、`validate_firmware_dir` 与 `build_download_plan_from_dir`（分块计划，不执行下载）。 |
| `fcr/holders.py` | 33 格光学码（15-bit）编解码、错误码、别名表、20+ 标准片夹/画幅定义与查询（`find_code_by_name` 支持 `6x6`、`4x5`、`6×4.5` 等写法）。 |
| `fcr/scanner.py` | 模拟 Flextight 848 扫描：`simulate_scan()`、`apply_calibration()`、`finish_dark_and_white()`、`realign_rgb_lines()`、`procedural_scene()`；按画幅/dpi 生成原始 14-bit 扫描，写出 3F 并返回 9 步日志与摘要。 |
| `fcr/win_scsi.py` | Windows 下 `SCSISCAN_CMD`（56 B）/ `SCSISCAN_IOCTL`（`0x00190012`）结构体布局与只读探测试探；非 Windows 或设备不存在时安全返回。 |
| `fcr/demo.py` | `ensure_demo()`：首次运行或 `force=True` 时由 `assets/demo_scene.jpg` 模拟扫描生成 `examples/demo_848.fff` 及 `.scan.json`。 |
| `fcr/dialogs.py` | 本机原生对话框：`pick_open_files(multiple=True)`（Win32 `GetOpenFileNameW` + `OFN_ALLOWMULTISELECT` 多选，保留 `pick_open_file` 单文件兼容）、`pick_directory`（Win32 `SHBrowseForFolderW` 选择文件夹）；非 Windows 退回 tkinter。供 `/api/pick-file`、`/api/pick-files`、`/api/pick-folder` 调用。**v1.4.2**：`_find_owner_window()` 查找可见 `Chrome_WidgetWin_1`（标题含 `FlexColor Reborn`，优先前台）作为 `hwndOwner`（回退 `GetForegroundWindow()`）；`_DialogActivation` 初始化 COM 并启动看门线程 `_watch_and_raise_dialog`：对调用线程的可见顶层对话框临时置顶 + `SetForegroundWindow` / `SwitchToThisWindow` 激活，0.45 s 后降为 `HWND_NOTOPMOST`；将扩展样式改为 `WS_EX_TOOLWINDOW` 并移除 `WS_EX_APPWINDOW`，避免落到主窗口下方与重复任务栏图标。 |
| `fcr/server.py` | `AppState`、`Handler`、`create_server()`、`serve()`；`/api/*` 路由、静态资源服务（带路径穿越防护）；**v4.8.9.1.12** 新增 `/api/fx/update`、`/api/fx/reset`、`/api/crop/auto`、`/api/dust/detect`、`/api/dust/clear` 与 `develop` label；**v4.8.9.1.15** 新增 `/api/dust/ai/status`、`/api/dust/ai/install`、`/api/dust/ai/update`、`/api/dust/ai/check-update`、`/api/dust/ai/detect`、`/api/dust/ai/clear`，并增加启动自动检查 / 每 6 小时后台更新线程（`FCR_PURENEG_AUTO_UPDATE=0` 可关闭）、安装锁与 `job.kind=install/update` 进度；全部预览 / 实时预览 / 导出 / 清除路径均传入 `_load_ai_delta`（最多 6 个增量的 LRU 缓存，按 `ImageDescription.Mirror` 计算水平翻转），`state()` 增加 `ai_dust` 组件状态与后台任务进度；**v4.8.9.1.10** 新增历史撤销 / 重做 / 跳转、命名快照、裁剪 / 透视、修复笔划、同卷参数、Export As 预览与预计大小、虚拟副本与图库节流持久化；图库（`add_paths`/`library_switch`/`library_remove`/`library_clear`/`library_move`/缩略图/JSON 持久化）、批量自动校正 `batch_auto`、批量导出 `batch_export` 与无锁进度 `batch_progress`；`open_path` 交互阶段只取轻量预览（IFD2 或 IFD0 抽样），全分辨率 raw 推迟到导出/另存 3F 时经 `ensure_raw_full()` 懒加载；`_resolve_input(raw, allow_dir=...)` 只对导入/文件夹接口放行目录；`export_image` 默认 JPEG Q98 并按质量选 4:4:4/4:2:2/4:2:0；流式 `/api/upload` 落盘 `out/imports`。 |
| `fcr/cli.py` | 子命令 `serve` / `info` / `develop` / `make3f` / `scan` / `firmware` / `holders` / `presets` / `doctor`。 |
| `fcr/web/*` | 工作台单页：`index.html` 结构、`app.css` 视觉、`app.js` 全部交互与渲染逻辑。 |

## 3. 3F 容器布局

写出端（`threef.write_3f`）生成大端 `MM` TIFF：

```text
偏移 0        8 字节 TIFF 头（MM 00 2A 00 00 00 08）
偏移 8        0xB4C7 SourceInfo：u32 长度 + body（相机/扫描仪型号、dpi、制造信息等）
             0xC519 XML 设置：u32 长度 + plist XML，预留 400000 B
             0xB4C5 二进制设置：u32 长度 + 二进制 body，预留 200000 B
             全分辨率原始像素：单 strip，16-bit RGB，gamma-2.0 编码的 14-bit 左移 2 位
             IFD0（20 项标签）：ImageWidth/Length、BitsPerSample(3×16)、Compression=1、
                  Photometric=2、StripOffsets、SamplesPerPixel=3、RowsPerStrip、
                  StripByteCounts、X/YResolution（Rational，dpi）、ResolutionUnit=2、
                  IPTC(0x83BB)、IPTC-Kodak(0x8568)、Photoshop(0x8649)、
                  0xC51A 缩略图、Maker 私有标签等
IFD1         校正后的 8-bit RGB 预览（NewSubfileType=1）
IFD2         未校正的 16-bit 预览（值 = v14*4 + (v14>>12)）
IFD3         缩略图 IFD（0xC51A v3：u16 version=3, u16 w, u16 h, RGB8）
```

要点：

- **原始编码**：像素不是线性 14-bit，而是 gamma-2.0 编码后左移 2 位存储。`gamma2_encode` / `gamma2_decode` 是一对近似逆变换（往返误差 ≤2 LSB，有损）。
- **预览尺寸**：`flexcolor_preview_size(w, h)` 复刻 `CalcPreviewResize` 的偶数取整规律。对小图（如 64×48），预览与缩略图都会落在 32×24。
- **读取兼容**：`ScanFile.open()` 支持大/小端、多 strip、仅含二进制设置或 XML 设置的文件；XML 解析失败时回退到 `0xB4C5` 二进制设置，再失败回退 `0xB4C0` 旧版；`settings_source` 记录 `xml` / `binary` / `legacy` / `default`。
- **附加标签**：FlexColor 4.8.11+ 的附加标签（如 `0xC51A` 以外的私有标签）在 `info` 中只展示、不解释。

## 4. 显影管线（`pipeline.develop`）

v1.3.0 按公开逆向资料（`flexdrum` 的 `docs/re/image-pipeline.md`、`3f-format.md`）重写为原版逐行顺序；工作域为 0..16383。对每个通道（master、R、G、B）各构建一条 16384 项 LUT：

\[
\mathrm{LUT}_c(x)=A_c\bigl(HS_c(\mathrm{GammaNeg}_c(x))\bigr)
\]

1. **GammaNeg**（仅负片）：`CGammaNegCurve`，`y=trunc((1-(x/D)^2)^5*16383)`，`EnhancedShadow` 时 `D=17700`，否则 `16383`；先于色阶执行。
2. **Shadow / Highlight / Gray 色阶（`HS_c`）**：在 GammaNeg 之后、`A_c` 之前；用 `ApplyHistogram` 门控，支持每通道 `Shadow / Highlight / Gray` 与 DotColor。
3. **Gamma**：`CGammaCurve`（`Gamma` 在 `ApplyHistogram` 时进入），`d=Gamma-1`，`d<1` 时 `d=1-0.8*(1-d)`，`y=trunc((x/16383)^(1/d)*16383)`。
4. **Gradations[master]**：`CPointCurve` 点曲线（仅 `ApplyCurves` 时生效）。
5. **负片曲线**（仅彩色负片）：`CNegativeCurve` 与 master/RGB 控制点为**两段在控制点相切、斜率为 1 的抛物线**（`NEG_MASTER`、`NEG_RGB`），不再是旧的 5 次幂负片曲线。
6. **通道曲线叠加**：`t + Grad[c](t) - Grad[c+3](t)`，`ApplyCurves` 门控。
7. **Contrast / Brightness**：`ApplySliders` 门控，采用逆向原式 `c=2*Contrast/50, b=Brightness/50` 的线性/分段映射（不再使用 smoothstep 近似）。
8. **中性灰点曲线**：`CSinglePointCurve`，把该通道灰点拉回 8192（`ApplyHistogram` 门控）。
9. **斜率限制**：`LUT[i] ≤ LUT[i-1] + 64`，避免孤立尖峰。

色调 LUT 之后：

10. **ColorMap14bit**（`ApplyCC` 门控）：六色区域权重 + 6×6 `ColorCorr` 选择性色彩 + `Saturation` 原式，分块控制大图内存。
11. **Lightness**（仅正值且 `ApplySliders`）：`(0,0),(2,2+trunc(L*250/100)),(50,50),(255,255)` 点曲线与 `Y=(333R+333G+333B)/1000` 亮度权重。
12. **Mirror**：按 `ImageDescription.Mirror` 水平翻转。
13. **USM**：逆向原式——高斯核 `exp(-(x/sigma)^2)`（`sigma=radius/10`，`x=-4..4`，tap>1000，不足 3 抽头退化为 -1..1）、`CalcAmountTab` 两段二次曲线、`NoiseTab`、CCIR601 亮度；分块卷积带 halo 避免横纹；彩色降噪按 `ColorNoiseRadius`。
14. **输出**：`pack_output(dev, corr, bits)` 按 `Mode` 判定灰度（Mode 2/3/5）或 RGB；8-bit / 16-bit（14-bit 左移 2 位并复制高 2 位）。

缓存：`_gamma_lut`、`gamma_neg_lut`、`_neg_curve_lut`、`_point_curve_table`、`_gradation_lut14`、`_build_lut_triplet` 等均带 `lru_cache`，滑块连续拖动时只重算变化的 LUT。

> 修订记录（v1.3.0）：v1.0–v1.2 的近似公式（先色阶后 GammaNeg、5 次幂负片曲线、smoothstep Contrast、简化 ColorMap、近似 USM、`RGBToGray` 系数 0.299/0.587/0.114）已全部替换为逆向原式；真实 Flextight X5 3F 样本（IFD2 预览 → 显影）与文件内 IFD1 的回归差异降到 `with_usm=True` 时平均 0.00785 灰阶、p95=0。

### 4.1 密度域去色罩引擎（v1.2.0，与 14-bit 管线并行）

`DensityCorrection.Enabled` 为真时，预览与导出走密度分支，否则仍走上面的 14-bit 管线。完整原理、原笔记映射与评论区依据见 [DENSITY_PRINCIPLES.md](DENSITY_PRINCIPLES.md)。

- **输入**：`base_raw_preview` 保留原始最大值（3F 为 14-bit `16383`，TIFF 为 `65535`）；`TiffDocument` 默认密度启用，`InputSpace=AdobeRGB`。
- **数据流**：`raw_preview → raw_to_density`（可选输入色域矩阵 + InputGain + \(-\log_{10}\)）→ `recalc_density_from_samples`（有 `HasBase/HasWhite` 用取样 Dmin/Dmax，否则 0.5%/99.5% 百分位）→ `map_density_to_codes` → 显示/中间片编码（sRGB/Rec.709/LogC3 前应用灰点增益；Cineon10 加灰点码值平移）→ 个性化调整 → `pack_density` 生成 8/16-bit RGB 或灰度/线稿 → 预览 JPEG / 导出。
- **灰点吸管（v1.4.3，可选）**：点击画面记录 `GrayPoint`（归一化 raw 中位数）、`GrayPointXY` 与 `HasGrayPoint`。渲染时 `gray_point_state()` 将样本按当前密度、输入色域与个性化设置重新推导显示线性值 \(p\)，目标亮度 \(Y=0.2126p_R+0.7152p_G+0.0722p_B\)，增益 \(g_c=\mathrm{clip}(Y/p_c,0.20,5.00)\)，整幅图在编码前乘增益（Cineon10 为码值平移 \(300\log_{10}g_c\)）；`clear_gray_point()` 仅清除灰点，不改 Dmin/Dmax 与手动增益；`auto_align()` 不清灰点，`density_reset()` 回默认清空。`analyze()` 返回 `gray` 摘要（`enabled,x,y,sample_raw,gains,before_rgb,after_rgb,residual,balanced,clamped`）。
- **码值**：`FitToCineonBase` 开：`code = 95 + v*590 + Blackpoint`；关：`code = v*1023 + Blackpoint`；`v=(D-Dmin)/(Dmax-Dmin)*(1+MasterGain+ChannelGain_c)+MasterShift+ChannelShift_c`。
- **诊断**：`density.analyze()` 返回 `base_codes` / `white_codes` / `slopes` / `clip_low` / `clip_high` / `clip_black` / `clip_max` / `curves[3][96]` / `waveform[3][256]` / `anchors`。
- **导出**：sRGB 嵌入 ICC 并完成显示 OETF；Rec.709 完整显示编码但不嵌 ICC；ARRI LogC3 / Cineon10 为中间片，不嵌 ICC 并返回提示；`export_image` 结果附带 `pipeline="density"` 与 `output_space`。Cineon10 直接输出码值/1023，不叠显示调色。
- **持久化**：`DensityCorrection` 存入 3F 设置 XML，可随另存 3F 读回；同卷设置独立存于项目根 `out/density_rolls.json`；`save_3f` 对 TIFF 输入抛出 400/409 提示，界面禁用另存 3F。

## 5. Web 工作台数据流

1. `GET /` 返回 `fcr/web/index.html`；`/static/app.css`、`/static/app.js` 由 `_serve_static` 提供（禁止 `..` 与隐藏文件，校验 `resolve()` 后仍在 `WEB_DIR` 内）。
2. 页面加载后 `GET /api/state`：一次拿到文件信息、设置列表、当前预设、直方图/统计、`density` 分析、`density_rolls`、`density_constants`、画幅表、固件报告、最近文件、示例列表、输出目录等。
3. 预览图：`GET /api/preview.jpg?rev=<preview_rev>` 拉取成片；`GET /api/raw_preview.jpg` 拉取原片（`_raw_display_rgb` 做显示用 gamma 提升，支持 14/16-bit `raw_max`）。
4. 拖动滑块 → 前端立即更新数值与曲线，110 ms 防抖后 `POST /api/develop {settings}`；服务端 `normalize_settings_list` 校验并重算预览（`_render_preview` 按 `DensityCorrection.Enabled` 走密度分支或 14-bit 分支，返回新的 state，`preview_rev` 自增）。
5. 导出：`POST /api/export {format, bits, quality, path?, overwrite?}` → 服务端对 `raw_full` 全分辨率显影（密度启用时走 `pack_density`）并编码，写入 `out/` 或指定路径；返回 `{ok, result:{...}}`。
6. 另存 3F：`POST /api/save3f {path?, overwrite?}` → 复用原原始像素与来源信息，写入当前设置列表；TIFF 输入拒绝另存 3F。
7. 模拟扫描：`POST /api/scan/simulate {frame_code, subframe, dpi, scene}` → `scanner.simulate_scan()` 写出 `out/sim_<code>_<sub>_<dpi>.fff`，返回新 state + 扫描日志；前端 `applyServerState` 逐行动画播放日志，扫描结果自动登记图库。
8. 图库导入（v1.4.0）：`POST /api/library/add {paths:[...]}`（或 `/api/pick-files` 返回路径后调用）逐个校验、跳过不支持类型/损坏项、生成 420 px 缩略图并落盘 `library.json`，重复路径直接切换已有条目；文件夹导入递归枚举（上限 5000）。`POST /api/library/switch {id}` 恢复该条目设置并渲染预览；`POST /api/library/remove/clear/move` 仅改图库索引，不删源文件。
9. 批量自动校正：`POST /api/library/auto {ids?}` → `batch_auto()` 逐张执行 `density.auto_align`（密度启用）或 `pipeline.auto_levels(0.5, 99.5)`，更新条目 `settings_list/edited/thumb_rev` 并保存；期间写入 `batch_progress`，完成后恢复原活动照片，返回 `batch_result`。
10. 批量导出：`POST /api/library/export {format, bits, quality, dir?, ids?}` → `batch_export()` 逐张以其自身设置加载源图并走同一 `export_image` 全分辨率显影（密度启用时走 `pack_density`）写出到统一目录（默认 `out/batch_<时间戳>`），重名自动 `_2`、`_3`；进度经 `batch_progress` 轮询，完成后恢复原活动照片并返回逐张结果 `batch_result`。`POST /api/reveal {path}` 在资源管理器打开输出目录。

### HTTP API 一览

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/` | 工作台页面 |
| GET | `/static/<file>` | `index.html` 引用的 CSS/JS |
| GET | `/api/state` | 完整应用状态 JSON（含 `library`、`batch_progress`、`theme_mode`、`system_dark`） |
| GET | `/api/system-theme` | 读取当前 Windows 系统主题偏好，返回 `{system_dark: bool\|null}` |
| POST | `/api/theme` | `{mode: "light"\|"dark"\|"auto"}` 切换并持久化外观主题到 `library.json`；非法模式返回 400 |
| GET | `/api/preview.jpg?rev=` | 当前设置下的成片预览（JPEG，最大边 1400） |
| GET | `/api/raw_preview.jpg` | 未校正原片显示预览 |
| GET | `/api/progress` | 批量自动校正/导出进度快照（无锁） |
| GET | `/api/library/thumb/<id>?v=` | 图库条目 420 px JPEG 缩略图（v=thumb_rev 缓存键） |
| GET | `/api/holders` | 片夹表 + 模拟画幅列表 |
| GET | `/api/presets` | 预设摘要 |
| POST | `/api/open` | `{path}` 打开 3F 或未压缩 16-bit TIFF（登记入图库） |
| POST | `/api/pick-file` | 弹出系统原生文件选择框，返回 `{path, paths, cancelled}`（不持状态锁） |
| POST | `/api/pick-files` | 弹出系统原生**多选**文件框，返回 `{paths, cancelled}`（不持状态锁；前端再用 `/api/library/add` 导入图库） |
| POST | `/api/pick-folder` | 弹出系统原生文件夹选择框，返回 `{path, cancelled}`（前端再用 `/api/library/add` 递归导入） |
| POST | `/api/library/add` | `{paths:[...]}` 多文件/文件夹递归导入（上限 5000，逐项报错不阻塞） |
| POST | `/api/library/switch` | `{id}` 切换活动照片并恢复其独立设置 |
| POST | `/api/library/remove` | `{id}` 从图库移除（不删源文件；活动项切到相邻照片） |
| POST | `/api/library/clear` | 清空图库索引与缩略图（不删源文件，保留最近打开） |
| POST | `/api/library/move` | `{id, direction}`（-1 上移 / +1 下移）调整图库顺序 |
| POST | `/api/library/auto` | `{ids?}` 批量自动校正（密度启用走自动对齐，否则自动色阶 0.5/99.5） |
| POST | `/api/library/export` | `{format, bits, quality, dir?, ids?}` 逐张按各自设置批量导出到同一目录 |
| POST | `/api/reveal` | `{path}` 在系统资源管理器中打开导出目录 |
| POST | `/api/upload?name=<文件名>` | 浏览器上传/拖放：原始字节流式写入 `out/imports` 后打开，返回 state；仅接受 `.fff/.3f/.tif/.tiff`，上限 4 GiB |
| POST | `/api/develop` | `{settings}` 应用设置并重算预览；非法设置返回 400 |
| POST | `/api/preset` | `{id}` 套用预设（含 `density_negative`） |
| POST | `/api/auto-levels` | `{low_pct?, high_pct?}` 自动色阶；密度启用时转自动对齐 |
| POST | `/api/reset` | 恢复为文件内原始设置 |
| POST | `/api/density/enable` | `{enabled}` 开关密度引擎 |
| POST | `/api/density/auto` | 自动对齐片基/白场（清空手动 Gain/Shift/Blackpoint） |
| POST | `/api/density/reset` | 重置密度参数并重算 |
| POST | `/api/density/sample` | `{kind:"base"\|"white"\|"gray", x, y}` 画面吸管取样（Mirror 时灰点坐标翻转回显示方向；灰点拒绝太暗/高光溢出并返回 400 中文说明） |
| POST | `/api/density/gray/clear` | 清除灰点校准，保留片基/白场与其它密度设置 |
| POST | `/api/density/roll/save` | `{name}` 保存当前密度配置为同卷设置 |
| POST | `/api/density/roll/apply` | `{id}` 套用同卷设置 |
| POST | `/api/density/roll/delete` | `{id}` 删除同卷设置 |
| POST | `/api/export` | `{format: tif\|jpg\|png, bits, quality?, path?, overwrite?}`；JPEG 默认 Q98，≥95 为 4:4:4、≥90 为 4:2:2、其余 4:2:0，返回含 `quality`/`subsampling` |
| POST | `/api/save3f` | `{path?, overwrite?}` 另存 3F（TIFF 输入返回 400） |
| POST | `/api/scan/simulate` | `{frame_code, subframe?, dpi?, scene?}` |
| POST | `/api/firmware/scan` | `{dir?}` 重新定位并校验固件目录 |
| POST | `/api/hardware/probe` | 只读实机探测（Windows SCSI 枚举 / INQUIRY；失败安全返回） |

| POST | `/api/history/undo` / `redo` / `jump` | `{index?}` 每张最多 30 步历史撤销 / 重做 / 跳转 |
| POST | `/api/snapshots/save` / `apply` / `delete` | `{name}` / `{id}` 每张最多 30 个命名快照 |
| POST | `/api/crop/apply` / `reset` | 拉直 / 透视 / 归一化裁剪坐标，实时返回输出尺寸 |
| POST | `/api/retouch/add` / `clear` / `toggle` | 添加修复 / 仿制笔划、清空全部、开关修复层 |
| POST | `/api/rolls/save` / `apply` / `delete` | 同卷参数保存 / 应用 / 删除（不覆盖目标 `FlexEdit` 与分辨率） |
| POST | `/api/export/preview` / `estimate` | 成片导出预览与单张 / 批量预计文件大小 |
| POST | `/api/library/virtual-copy` | 创建虚拟副本 `<root_id>~vcN` |

错误统一为 `{"error": "中文说明"}`，状态码 400（参数/格式）、404、409（尚未打开文件、空图库 / 无照片）、413、500。

## 6. Flextight 848 模拟扫描流程

`scanner.simulate_scan(scene, frame_key, dpi, output_path, ...)` 依次执行并在日志中记录 9 步：

| # | 步骤 | 做什么 |
| --- | --- | --- |
| 1 | 设备枚举 · INQUIRY | 组装 INQUIRY CDB 与返回的设备页（Flextight 848，model 5，序列号 `FXSIM000848`）。 |
| 2 | 固件版本校验 | 找到 848 固件目录时校验 OSCode R185 / P3Main v10 / P3CCD v3；未找到则记录 warn 并继续模拟。 |
| 3 | 片夹识别 · 光学码 | 用 `holders.render_code_line` / `decode_code_line` 模拟 33 格光学码的读取与解码，得到画幅 `(code, sub)`。 |
| 4 | 取数与窗口 · SET WINDOW | 由片夹尺寸 × dpi 计算像素宽高（受 848 CCD 与 12 MP 上限约束），决定 `take`（4/3/2/1）与每行字节数、分块大小、SET WINDOW 68 B 命令。 |
| 5 | 白校准 · 开灯 | 生成白场参考（含 `WhiteTarget≈17406`）。 |
| 6 | 暗校准 · 关灯 | 生成暗场统计（`DarkStdDev`、pedestal、增益），`finish_dark_and_white` 完成校准参数。 |
| 7 | 对焦 · FocusCorrection | 模拟对焦偏移与对焦窗口，记录耗时（示意）。 |
| 8 | 最终扫描 · READ(10) | 由场景（demo / procedural / chart / 图片）生成线性 14-bit RGB 场景 → 加噪 → take 倍宽行交错 → `realign_rgb_lines` 去掉行间隙 → 逐行交错读取；日志给出每行字节、READ(10) 次数、扫描结束 CDB。 |
| 9 | 显影与写出 3F | 校准 → 转 gamma2 编码 → `write_3f` 写 IFD0/IFD1/IFD2/缩略图/XML/二进制设置；日志列出各段字节数与最终路径。 |

行间隙：`line_gap(take) = 12 // take`，`realign_rgb_lines` 从 `(N, W*take, 3)` 中按 RGB 通道错位取 `lines[2g:] / lines[g:-g] / lines[:-2g]` 并对齐，宽度不变、高度减少 `2g`。

固件校验细节（`firmware.py`）：`strip_xilinx_header` 从 `FF FF FF FF` 同步字开始截取 payload；`validate_firmware_dir` 返回 `dir/found/expected/ok/roles_ready_848/issues/files/summary`；`build_download_plan_from_dir` 输出每个角色的 target、头部地址/字节、分块数（4096 B）与 payload 长度。**只生成计划，不执行下载。**

## 7. 前端结构（`fcr/web`）

- **无框架**：全部逻辑在 `app.js` 的 IIFE 中；`state` 持有服务端 state、当前标签、当前通道、曲线编辑态、分屏位置、缩放（`fit` / `actual` + `zoomFactor`）、显示网格、扫描对话框状态、导出设置、图库选择、批量导出表单与进度等。
- **经典 FlexColor / Windows 7 桌面外观（v1.4.1 确立，v1.4.2 三态主题）**：`body.classic-ui` 沿用原版布局骨架与老式 Windows 桌面配色——`.app-window` 标题栏、七项菜单栏（文件 / 编辑 / 图像 / 查看 / 维护保养 / 窗口 / 帮助）、顶部命令栏、左 248 px 浅灰参数栏 · 中央 `#viewport` 黑色画布 + 底部胶片图库 · 右 316 px 六工具窗 + 底部状态栏；浅灰 `#f0f0f0` 面板、白色凹陷输入框、经典凸起按钮、蓝滑块、宋体/Tahoma 12 px、Aero 蓝标题栏弹窗。v1.4.0 的深色 `.modern-ui` 主题已移除；全部 24 个图标为自绘 inline SVG。
- **三态外观主题（v1.4.2）**：`html[data-theme="light|dark"]` + `html[data-theme-mode="light|dark|auto"]`；默认 `light`（经典）。`THEME_MODES=("light","dark","auto")`，`system_prefers_dark()` 读取注册表 `HKCU\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize\AppsUseLightTheme`（0 为深色）；`AppState.theme_mode` 持久化在 `out/library/library.json`。前端 `localStorage['fcr.themeMode']` 供 `<head>` 内联脚本在样式加载前防闪屏恢复；`initThemeSystem` / `setThemeMode` / `cycleThemeMode` / `refreshSystemTheme` / `applyThemeVisual` 负责菜单三项 `[data-theme-cmd]`、循环按钮 `#btn-theme-cycle` / `#btn-theme-label`、`matchMedia` 变化 / `visibilitychange` / `focus` 监听与 auto 模式 20 s 轮询 `/api/system-theme`。深色只在 `html[data-theme="dark"]` 下覆盖经典皮肤 CSS 变量与组件配色、`color-scheme: dark`，并重绘直方图（深底 `#181818`）/ 曲线画布；布局与控件造型保持不变；`prefers-color-scheme` 的 auto 解析优先采用服务端 `system_dark`，非 Windows 时退回 `matchMedia`。
- **顶部命令栏 `#commandbar`**：`#btn-import`（导入照片）/ `#btn-import-folder`（导入文件夹）/ `#btn-import-more`（更多导入方式…）、`#btn-prev-photo` / `#btn-next-photo`、当前文件 `#cb-file-name` / `#cb-file-meta`、`#btn-batch-auto`（全部自动校正）、`#btn-batch-export`（批量导出）、`#btn-export-top`（导出）；左栏旧 `.top-actions` / `.mini-toolbar` 保留 DOM 兼容旧测试与快捷键但 CSS 隐藏。
- **底部胶片图库 `section.filmstrip`**：中央列 `.center-col` 包裹画布与图库；`#fs-count`、`#fs-progress/#fs-progress-text/#fs-progress-fill/#fs-progress-pct`、`#fs-import-more`、`#fs-batch-export`、`#fs-clear`、`#filmstrip-track`、`#filmstrip-empty`；缩略图带 3F/TIFF 角标、已调整圆点、缺失占位、移除按钮 `data-remove`；`renderFilmstrip()` 以 `/api/library/thumb/<id>?v=<thumb_rev>` 懒加载，`librarySwitch()` 切换、`navigateLibrary(±1)` 键盘/按钮前后导航，`CSS.escape` 安全拼选择器。
- **导入流程**：`pickAndImportFiles()` → `/api/pick-files` 原生多选 → `/api/library/add`；`pickAndImportFolder()` → `/api/pick-folder` → `/api/library/add`；上传 `<input>` 与全局拖放走 `/api/upload`（拖入文件夹用 `webkitGetAsEntry` 递归收集后逐个上传到 `out/imports`）；`openFromPath()` 支持换行 / `;` / `|` 分隔多路径，走 `importPaths()` 入图库；空图库显示 `.empty-icon`「导入照片，开始显影」与 `#empty-open` / `#empty-scan`。
- **批量校正与导出**：`runBatchAuto()` → `/api/library/auto`；`openBatchExportModal()` → `#modal-batch-export`（格式分段、`#batch-quality` 默认 98、`#batch-bits`、`#batch-out-dir` + `#batch-browse-dir`、进度、结果、`#batch-open-dir` 初始 `hidden`、`#batch-start-export`）；`runBatchExport()` → `/api/library/export`；`startProgressPolling()` 每 280 ms 轮询 `/api/progress` 更新 `setProgressUi()`；`renderBatchResult()` 逐张显示格式/尺寸/质量/采样/大小/耗时；只有成功后才显示「打开输出文件夹」（`revealPath()` → `/api/reveal`）。`showConfirm()` / `resolveConfirm()` 提供 `#modal-confirm` 二次确认（清空图库保留最近打开、不删源文件）。
- **DOM 绑定**：`index.html` 中用 `data-bind`（滑块）与 `data-toggle`（开关）声明式绑定；`BINDINGS` 表定义每项的 `get/set/fmt`；`syncControls()` 从服务端设置回填（含 `#mode-select`、`#preset-select`、12 个 `.lv-input` 8-bit 色阶框），`scheduleDevelop(110)` 防抖提交。
- **菜单命令**：`runCommand(cmd)` 统一处理打开 / 另存 3F / 导出 / 重置 / 自动色阶 / 白平衡重置 / 胶片类型 / 模式 / 分屏 / 缩放 / 裁切虚线 / 工具窗切换 / 模拟扫描 / 848 固件校验 / 硬件探测 / 去掉色罩帮助 / 外观主题（`theme-light` / `theme-dark` / `theme-auto`）/ 关于；带 `data-need-file` 的菜单项在未打开文件时禁用；支持 Ctrl+O / Ctrl+S / Ctrl+E、←/→ 切换图库照片、Esc 关闭弹窗（扫描/批量导出运行中不关闭）。
- **工具窗标签**：右栏 `tone`（直方图）/ `curves`（渐变曲线）/ `color`（色彩校正）/ `density`（去色罩）/ `detail`（细节）/ `output`（输出）六页，`switchTab()` 同步右栏标签与左栏校正快捷图标。
- **直方图**：四个独立画布 `#histogram`（复合）/ `#hist-r` / `#hist-g` / `#hist-b`，`sqrt` 归一化；每块下方有 3 个 8-bit 数值框（0..255，与 14-bit 之间按 ×64 映射），写回 `Shadow / Gray / Highlight` 数组并保持 highlight ≥ shadow + 64；`drawOneHistogram()` 以白底、浅灰网格与经典通道色绘制。
- **点曲线画布**：`#curve-canvas` 以白底、浅灰网格与通道颜色（RGB 主色、红、绿、蓝）绘制；与后端 `_point_curve_table` 使用相同的「<3 点或全 X==Y 用分段线性，否则 Bernstein Bezier」规则；支持添加 / 拖动 / 双击删除控制点、4 个通道切换、重置本通道。
- **画布与分屏**：`#canvas-wrap` 叠放成片与原片两个 `<img>`，`#split-handle` 可拖动（鼠标 / 触摸 / 键盘左右键）；`#btn-split` 开关；`#btn-grid` 切换白色虚线裁切框；画布尺寸按 `previewSize × scale` 计算，外层 `#viewport-scroll` 提供滚动条。
- **缩放**：`#zoom-seg` 提供「适应 / 100%」，`#btn-zoom-in` / `#btn-zoom-out` 以 1.25 / 0.8 步进；`ResizeObserver` 在窗口或容器变化时重算；缩放百分比同步到左栏 `#zoom-value` 与状态栏 `#status-zoom`。
- **左栏参数区**：`#btn-scan` / `#btn-save3f` / `#btn-export` / `#btn-open`、最近文件前后导航、`#preset-select`、`#frame-select`、`#mode-select`、校正图标行、输出尺寸（cm / 缩放 / MB / dpi）与查看控件。
- **去色罩工具窗（v1.2.0，v1.4.3 灰点）**：`#density-enabled` 开关、`#density-auto` / `#density-reset`、片基/白场/灰点吸管（`data-density-pick`，点击 `#canvas-wrap` 捕获后坐标归一化提交；Esc 取消）、`#density-pick-gray` / `#density-pick-clear-gray`、灰点状态 `#density-gray-status` 与画面标记 `#gray-marker`、`#density-waveform`（Cineon 3×256 波形，标 95/470/685）、`#density-curves`（3×96 绝对密度响应曲线）、`#density-fit`（`data-density-bind="FitToCineonBase"`）、`[data-density-bind]` 滑条/数字框/下拉（Master/Channel Gain·Shift、Blackpoint、输入/输出色域、InputGain、Exposure/Contrast/Saturation/Temperature/Tint）、同卷保存/套用/删除、诊断摘要 `#density-diag`；`syncDensityControls()` 回填并重绘，`runDensityAction()` 提交 `/api/density/*`。`#density-help-btn` / 菜单命令 `density-help` / 关于按钮打开 `#modal-density-help`。
- **模态框**：打开/导入弹窗 `#modal-open`（整行主按钮「浏览并导入照片…（可多选）」`#open-browse-btn`、次行「导入文件夹…」`#open-folder-btn` 与「上传到工作区…」`label[for=open-upload-input]`、拖放提示 `.import-drop-hint`、折叠高级项 `details.import-advanced` 路径输入、示例与最近打开）、批量导出 `#modal-batch-export`、二次确认 `#modal-confirm`、模拟扫描（画幅下拉、dpi / 场景分段、估算、固件状态、终端日志）、关于（版本、洁净室声明、已实现 / 范围边界与运行时事实）、去色罩原理与依据（十二节完整文档、公式表、来源、灰点吸管与洁净室声明）。支持遮罩点击、`data-close` 与 Esc 关闭；扫描或批量导出运行时禁止关闭对应框。全局 `[hidden]{display:none!important}` 防止组件的 `display` 规则覆盖隐藏态。
- **导出面板**：格式（TIFF / JPEG / PNG）、位深（8 / 16，TIFF / PNG 支持 16-bit，JPEG 自动提示并降为 8-bit）、JPEG 质量（默认 98，按质量提示/后端返回 `subsampling` 如 `4:4:4`）、输出路径、当前文件技术摘要、结果卡片（尺寸、字节数、质量、采样、耗时、ICC、打开所在文件夹）。16-bit PNG 由 `fcr/pngio.py` 直接按 PNG 规范写出（RGB / 灰度、大端 16-bit 样本、iCCP、pHYs、流式 IDAT）。
- **错误处理**：`apiPost` 统一解析 `{error}` 并 `toast` 提示；`flashError` 状态栏红闪；`beforeunload` 外不拦截。

## 8. 测试策略

- `tests/test_settings.py`：默认设置形状、归一化部分字段、预设、XML 往返、二进制设置往返（字段门控、NeutralPoint 不入二进制、DotColor 映射）。
- `tests/test_3f.py`：大端/小端读写往返、raw gamma2 容差 ≤2 LSB、预览/缩略图尺寸、XML 被破坏时回退二进制设置、`SourceInfo`/元数据。
- `tests/test_import_export.py`（v1.3.0 新增，4 项）：Photoshop 单 IFD 重存 3F 打开与工作域像素、`.3fr` 拒绝并说明原因、浏览器上传 demo 3F 自动落盘 `out/imports` 并打开、8-bit JPEG 导出字段与坏扩展名/坏文件拒绝。
- `tests/test_png16.py`：16-bit PNG 写出器的 RGB / 灰度字节级回读、ICC/DPI 块、CRC 与无效形状拒绝；`tests/test_web.py` 覆盖 PNG 16-bit API、位深/ICC/文件头与灰度 16-bit 输出。
- `tests/test_pipeline.py`：恒等直通（关曲线 + 无色阶；none 预设 gamma2.0 恒等）、`gradation_lut14` 身份与提亮曲线、ColorCorr 符号、饱和度、中性点、色阶、负片、Lightness、USM、`_slope_limit`、打包位深/灰度、直方图、自动色阶、镜像。
- `tests/test_protocol.py`：READ(10)/SET WINDOW/STOP/REBOOT 字节布局、Sense 解析、Mainboard 页编解码、固件头部剥离、848 四件套校验与下载计划。
- `tests/test_scanner.py`：校准数学与类型、`realign_rgb_lines` 形状、模拟扫描端到端（3F 可被 `ScanFile` 打开、尺寸/dpi/frame/take/日志正确）。
- `tests/test_web.py`：起真实 HTTP 服务（临时项目根 + 指向真实固件目录）跑完整 API 流程（state/open/develop/preset/auto-levels/reset/export/save3f/scan/firmware/错误分支、路径穿越防护），并静态校验 `app.js` 使用的 DOM id / `data-bind` / `data-toggle` / 分段按钮与 `index.html` 一致，以及经典桌面布局骨架契约（标题栏 / 七项菜单 / 三栏 / 四直方图 / 12 个 8-bit 数值框 / 六工具窗 / 去色罩帮助）。
- `tests/test_density.py`（v1.2.0 新增，v1.4.3 扩展为 13 项）：密度公式与橙罩逐通道中和、Fit 开关 / Gain / Shift / Blackpoint、片基/白场/灰点取样与自动对齐、灰点中性/清除/拒绝太暗与过曝、诊断数据形状、四种输出空间、8/16-bit 与灰度/线稿打包、输入色域矩阵与 InputGain、个性化调整、同卷存储、16-bit TIFF 读写/拒绝 8-bit、AppState 密度流程/导出/另存 3F/禁用回退、TIFF 无法另存 3F。
- `tests/test_library_modern.py`（v1.4.0 新增、v1.4.1 更新契约、v1.4.2 7 项、v1.4.3 更新契约）：版本 1.4.3 与前端静态契约（经典 FlexColor/Win7 主题、无 `.modern-ui`、命令栏/图库/批量导出弹窗/`[hidden]` 修复、深色变量与主题入口 token、灰点吸管 DOM/JS/CSS/帮助 token）、三态主题 API / 非法模式 400 / `library.json` 与重启持久化、多文件/文件夹导入（含损坏项不阻塞）与缩略图生成及重复导入去重、每张独立设置与 `library.json` 持久化 / 重启 `AppState.open_startup` 恢复、批量自动校正 + 批量导出 JPEG Q98 4:4:4 / 重名 `_2` Q92 4:2:2 / 16-bit TIFF、移除/清空/排序/参数校验/空图库与无照片 409、`AppState.export_image` 默认 Q98 与采样规则（Q92→4:2:2、Q85→4:2:0、Q100→4:4:4、越界 clamp）。
- `tools/selftest_core.py`、`tools/selftest_more.py`：不依赖 unittest 的快速自测脚本。
- `tools/ui_smoke.py`：Edge headless + 原生 CDP（纯标准库 WebSocket 客户端）驱动真实页面，断言 **65 项**（v1.4.3）并输出 **19 张**截图（v1.4.3 新增灰点吸管取样/标记/清除断言与 `22_density_gray_point.png`，关于 1.4.3，以及原有经典主题、图库、批量导出、三态主题、六工具窗、密度、缩放、裁切、扫描、固件校验等）。

> 注：`win_scsi.py` 的实机探测不在自动化测试内；`doctor` 会明确报告「实机扫描验证：未验证」。

## 9. 桌面启动器与本地安装包

### 9.1 桌面启动器（`fcr/desktop.py`）

- **用户数据根**：Windows 默认 `%LOCALAPPDATA%\FlexColor Reborn`，macOS 为 `~/Library/Application Support/FlexColor Reborn`，Linux 为 `$XDG_DATA_HOME/FlexColor Reborn` 或 `~/.local/share/FlexColor Reborn`（`FCR_DESKTOP_HOME` 可覆盖），下含 `data\assets`、`data\examples`、`data\out`、`browser-profile\`、`app.log` 与 `server.port`。
- **首次运行**：从 PyInstaller 包内的 `seed\`（源码运行时为项目 `assets` / `examples`）复制 `demo_scene.jpg`、`demo_848.fff` 与 `demo_848.scan.json` 到用户数据目录，随后以 `data\examples\demo_848.fff` 作为项目根启动 `fcr.server.create_server(..., open_demo=True)`。
- **单实例与端口**：Windows 使用命名互斥量 `Local\FlexColorRebornDesktopApp`（便携版为 `…-Portable`）；macOS/Linux 使用 POSIX `fcntl.flock` 锁定 `<home>/instance[-后缀].lock`（写入 PID，退出时关闭释放）。已有实例时读取 `server.port` 并只打开应用窗口后退出。自动化测试可用环境变量 `FCR_MUTEX_SUFFIX`（仅保留字母数字、`-`、`_`，附加到互斥量名末尾）与正在运行的旧实例隔离。端口在 8765–8788 内选空闲，必要时回退系统临时端口；服务就绪后写入 `server.port`，退出时删除。
- **应用窗口**：Windows 按 `FCR_BROWSER_EXE` → Edge → Chrome 在本地 AppData / Program Files 中探测；macOS 按 `FCR_BROWSER_EXE` → `/Applications` 与 `~/Applications` 下的 Chrome / Edge / Brave / Chromium / Vivaldi（`Contents/MacOS/<binary>`，`FCR_BROWSER_EXE` 可指向 `.app` 并读取 `Info.plist` 的 `CFBundleExecutable`）；Linux 用 `shutil.which` 探测。统一使用 `--app=http://127.0.0.1:<port>/?desktop=1 --user-data-dir=<home>/browser-profile --window-size=1600,1000 --no-first-run --disable-background-mode …` 打开独立窗口；macOS 额外加 `--use-mock-keychain --password-store=basic` 防止钥匙串弹窗。关闭窗口后启动器线程 `wait()` 返回，停止 HTTP 服务。macOS 找不到 Chromium 系浏览器时 `open` 打开默认浏览器并用 `osascript` 弹出「好」提示框；其他平台退回 `webbrowser` 并打印提示。
- **桌面模式 Web 适配**：`app.js` 检测 `desktop=1` 给 `<body>` 添加 `desktop-app`；`app.css` 隐藏网页内模拟 Aero `.titlebar` 并把 `#app.app-window` 行模板改为 `24px 32px minmax(0,1fr) 24px`（菜单栏 / 命令栏 / 工作区 / 状态栏），由 Edge 原生标题栏提供最小化 / 最大化 / 关闭，避免双层标题栏。
- **macOS 原生对话框**：`fcr/dialogs.py` 在 `sys.platform == "darwin"` 时用 `osascript` 从 stdin 读取 AppleScript，`choose file`（`with multiple selections allowed`）与 `choose folder` 经 argv 传入提示语与初始目录，按行返回 POSIX 路径；退出码 128/非 0（用户取消）或缺少 `osascript` 时返回空。打包时排除 tkinter，因此 macOS 不依赖 tkinter。
- **诊断参数**：`--no-browser` 只启动服务并保持运行（自动化测试 / 排障用）；日志追加写入 `app.log`。
- **PyInstaller 打包**：`tools/desktop_entry.py` 调用 `fcr.desktop.main()`；onedir 包 `FlexColorReborn.exe` 位于 `.build\pyi_dist\FlexColorReborn\`，`_internal\` 包含 Python 运行时、numpy / Pillow、`fcr\web` 与 `seed\`；图标来自 `tools/make_icon.py` 自绘的多尺寸 ICO，版本资源由 `tools/version_info.txt` 提供。

### 9.2 安装向导（`tools/installer/Setup.cs`）

- 单文件 WinForms 向导（C# 5 / .NET Framework 4.x，`asInvoker` 清单），内嵌 `payload.zip` 资源；`tools/build_windows_installer.py` 负责编译 `Uninstall.exe`、打包 `payload.zip` 并带 `/resource` 编译 `Setup.exe`。
- `payload.zip` 内容：`app\FlexColorReborn.exe`、`app\_internal\**`、`Uninstall.exe`、README / CHANGELOG / docs（含 `DENSITY_PRINCIPLES.md`）、自绘图标。压缩包内路径在解压前用 `StartsWith(installDir + separator)` 校验，防止路径穿越。
- **界面**：顶部白色标题区 + 自绘图标 + 标题 / 副标题；三页（选项页 / 进度页 / 完成页）叠放在主体区；底部按钮区。向导声明为非 DPI 感知，由 Windows 对窗口整体做 DPI 虚拟化缩放，保证不同缩放下布局不溢出。
- **安装流程**：校验路径 → 若检测到 `FlexColorReborn.exe` 或使用 `FlexColor Reborn\browser-profile` 的 Edge / Chrome 窗口则询问关闭（静默模式直接关闭）→ 把资源流解到 `%TEMP%` 后逐个 entry 解压并汇报进度 → 创建桌面快捷方式（`FlexColor Reborn.lnk`）与开始菜单文件夹（`FlexColor Reborn.lnk` + `卸载 FlexColor Reborn.lnk`）→ 写 `HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\FlexColorReborn`（DisplayName、DisplayVersion、InstallLocation、UninstallString、QuietUninstallString、DisplayIcon、EstimatedSize 等）与 `HKCU\...\App Paths\FlexColorReborn.exe` → 写 `install.log`。
- **静默参数**：`/S`（或 `/SILENT`）、`/DIR=<路径>`、`/NODESKTOP`、`/NOSTARTMENU`、`/NOLAUNCH`、`/LAUNCH`；静默默认不自动启动。错误写入 `%TEMP%\FlexColorReborn_setup_error.log` 并返回非 0。

### 9.3 卸载程序（`tools/installer/Uninstall.cs`）

- 交互模式显示确认窗体，可选「同时删除用户数据与导出文件（`%LOCALAPPDATA%\FlexColor Reborn`）」，默认不勾选；静默模式 `Uninstall.exe /S [/PURGE]`。
- 原进程把自身复制到 `%TEMP%\FlexColorReborn_uninstall_<guid>.exe`，以 `/CLEANUP "<安装目录>"`（可选 `/PURGE`）启动后退出；临时副本等待 700 ms，关闭运行中的 `FlexColorReborn` 及本程序专用浏览器窗口，删除快捷方式与注册表，按需删除数据根，随后重试删除安装目录（最多 40 次 × 400 ms）并延迟删除自身。
- 失败详情追加到 `%TEMP%\FlexColorReborn_uninstall.log`（若无法完全删除目录）。

### 9.4 macOS 打包（`tools/build_macos.py`，macOS 4.8.13.9）

- 只能在 macOS 上运行（PyInstaller 不支持交叉编译）。`.github/workflows/build-macos.yml` 在 `macos-latest`（arm64）与 `macos-15-intel`（x64）上分别执行。
- 兼容 macOS 11.0：工作流在安装依赖前通过 `pip download --platform` 强制取回最低部署目标的 NumPy 2.5.5 wheel（arm64：`macosx_11_0_arm64`；x64：`macosx_10_13_x86_64`），再 `pip install --force-reinstall --no-deps` 安装，避免较新 runner 自动选择要求 macOS 14.0 的 `macosx_14_0_*` wheel；`tools/build_macos.py` 的 `verify_bundle_min_macos()` 用 `otool -l` 遍历 `.app` 内全部 Mach-O，解析 `LC_BUILD_VERSION.minos` / `LC_VERSION_MIN_MACOSX.version`，任何高于 `MIN_MACOS=11.0` 的二进制都会中止构建，`tools/macos_smoke.py` 另校验 `Info.plist` 的 `LSMinimumSystemVersion=11.0`。
- 校验和生成：`tools/build_macos.py` 写每架构 `SHA256SUMS_macOS_<arch>.txt` 时显式 `newline="\n"`；合并 `SHA256SUMS.txt` 使用 `tools/make_checksums.py`（UTF-8 + LF 字节写入，Windows 上也不会产生 CRLF）。
- `tools/make_icon.py` 在 macOS 调用 `iconutil -c icns` 生成 `assets/flexcolor_reborn.icns`；PyInstaller 以 `--windowed --name "FlexColor Reborn" --icon assets/flexcolor_reborn.icns` 生成 `.app`，`--add-data` 使用 `:` 分隔，`fcr/web` 映射到 `fcr/web`，示例映射到 `seed/assets` 与 `seed/examples`；`fcr/desktop.py` 的 `_resource_dirs()` 会依次检查 `_MEIPASS`、`Contents/MacOS`、`Contents/Resources`、`Contents/Frameworks`。
- 构建脚本修改 `Contents/Info.plist`：`CFBundleIdentifier=io.github.zhoumengyang17.flexcolor-reborn`、`CFBundleName/CFBundleDisplayName=FlexColor Reborn`、`CFBundleShortVersionString=4.8.13.9`、`CFBundleVersion=4.8.13.9`、`CFBundleIconFile=flexcolor_reborn.icns`、`LSMinimumSystemVersion=11.0`、`LSApplicationCategoryType=public.app-category.graphics-design`、`NSHighResolutionCapable=True`、`NSRequiresAquaSystemAppearance=False`，并复制 README / LICENSE / CHANGELOG / THIRD-PARTY-NOTICES / docs 到 `Contents/Resources`。
- 无 Apple Developer ID：`xattr -cr` 后 `codesign --force --deep --sign -` ad-hoc 签名，`codesign --verify --deep --strict` 校验；因此首次打开需右键 →「打开」或 `xattr -dr com.apple.quarantine "/Applications/FlexColor Reborn.app"`。
- 产物：`dist/FlexColor Reborn.app`；`ditto -c -k --sequesterRsrc --keepParent` 打包 `FlexColor_Reborn_v4.8.13.9_macOS_<arch>.zip`（保留符号链接/权限）；`hdiutil create -format UDZO` 生成含 `Applications` 软链接的 `FlexColor_Reborn_v4.8.13.9_macOS_<arch>.dmg`；`SHA256SUMS_macOS_<arch>.txt` 记录两者 SHA-256。
- `tools/macos_smoke.py` 在 runner 上直接执行 `.app/Contents/MacOS/FlexColor Reborn --no-browser`，用临时 `FCR_DESKTOP_HOME` 验证示例释放、`/`、`/static/app.js`、`/api/state`（版本 4.8.13.9、`system_dark` 为布尔值）与 `/api/system-theme`。

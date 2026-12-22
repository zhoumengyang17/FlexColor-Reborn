# Changelog

本文件仅保留三个里程碑版本：最初逆向完成后的 **1.0.0**、初次读完去色罩理论资料并实现 Cineon 密度域引擎后的 **1.2.0**、以及当前发布版（AI 强力除尘三件套内置离线包）**macOS 4.8.13.14 / Windows 4.8.9.1.15**。其余中间版本的更新条目已按 2026-12-22 的要求清理；`1.0.0` 与 `1.2.0` 的原始构建包在此前清理本地旧版本时已删除，GitHub 上仅保留历史里程碑归档说明与原始校验记录，不冒充原安装包。本次已推送至 GitHub `main` 并发布 Release `v4.8.13.14`；旧 Release `v4.8.13.11` 及历史归档条目均保留，不删除既有内容。所有日期为本地日期（UTC+8）。

## [macOS 4.8.13.14 / Windows 4.8.9.1.15] — 2026-12-23

**AI 强力除尘三件套 · 安装包内置离线版**：为防止上游开源项目消失或不可抗力导致无法再次下载，将 `film-dust`、`PURE Neg`（FibreNet）与 `OpenRevelare Models` 运行时**完整写入安装包与便携版**，安装后无需联网即可直接检测与修复，同时保留原有的上游官方发行版自动更新能力。Windows 版递增至 **`4.8.9.1.15`**，macOS 版递增至 **`4.8.13.14`**；Windows 与 macOS 双架构安装包均由最新提交构建并随 GitHub Release **`v4.8.13.14`** 发布。

### 新增

- **内置离线组件预打包（`tools/prepare_ai_bundle.py`）**
  - 按官方 `pureneg-<revision>-vN` 发行版（当前基线 `pureneg-cbcc9fc825ba-v1`，PURE Neg 修订 `cbcc9fc825ba9aaf12304c7e9524643995faf4dd`）读取 `components.json`、`engine-sources.zip`、Node.js 运行时与平台 runtime，逐个校验大小与 SHA-256，在独立暂存目录解压后真实运行 Node 原生模块、FibreNet 模型与 PURE Neg 适配器自检。
  - 自检通过后输出只含组件本体与 `pureneg-active-<平台>.json` 指针的 `components/` 预打包目录（Windows x64：269 个文件、210,038,197 B，不含 `update-check.json` 缓存）；离线源可用 `--source` / `FCR_PURENEG_OFFLINE_SRC` 指定，缓存位于 `.build/ai_bundles/<平台>/`，`--refresh` 可强制重建。
- **构建脚本接入（`tools/build_windows_installer.py` / `tools/build_portable.py` / `tools/build_macos.py`）**
  - Windows 安装包、单文件便携版、文件夹便携版默认把预打包组件作为 `seed/components` 注入 PyInstaller（`--add-data ...;seed/components`），`--no-bundle-ai` 可显式关闭；若已有旧 PyInstaller 产物缺少 `seed/components` 会自动重建。macOS 构建新增 `--bundle-ai` 开关（按当前架构在线或离线准备同平台组件）。
  - Windows 安装包仍使用经典安装向导；载荷 `payload.zip` 由 125 条增至 404 条，安装包体积由约 52.7 MB 增至约 173 MB。程序目录约 396 MB（其中内置组件 210 MB）。
- **首次启动释放（`fcr/desktop.py`）**
  - `prepare_data_root` 新增 `_seed_bundled_components`：首次启动把 `seed/components` 下的组件目录原子复制到用户数据目录 `components/`（先复制到临时目录再 `os.replace`），并在无指针、指针指向目录缺失或内置发行版高于现有版本时原子更新 `pureneg-active-<平台>.json`；不覆盖用户已更新到更高版本的组件，拒绝 `../` 等越界指针目录。
  - 安装版 / 便携版均复用同一逻辑；即使上游仓库不可用，重装或清空数据目录后仍可从安装包恢复内置三件套。保留后台自动更新（启动后 1.5 s、每 6 小时、手动检查）与 `FCR_PURENEG_AUTO_UPDATE=0` 关闭开关；更新失败或缺少摘要继续保留当前版本。`pureneg-active-<平台>.json` 指针切换保持原子性，更新成功后的旧目录清理逻辑不变。
- **界面与八语言**
  - AI 面板许可声明与安装提示更新为「安装包已内置约 210 MB 离线组件（PURE Neg + film-dust + OpenRevelare），首次启动自动释放，离线可用；仍支持上游官方发行版自动更新」；同步替换 7 个目标语言对应词条，八语言仍各 1409 条。
- **保留既有 AI 强力除尘能力**
  - `fcr/ai_dust.py` 组件安装器、PURE Neg + film-dust + FibreNet 推理桥、全分辨率稀疏增量 `idx(int32)+delta(float16 RGB)` / 预览增量 `preview(float16 H×W×3)`、`dust_masks/<24位hex>.npz`、`apply_delta` 全分辨率 / 预览 / 镜像 / 灰度 / 浮点 / RGBA、6 处预览 / 导出路径与 LRU 缓存、灵敏度 50–200%、自动/亮色/暗色极性、四类瑕疵筛选、开关 / 清除 / 撤销 / 重做 / 快照 / 同卷恢复；上游发行版动态发现、GitHub Releases 资产 SHA-256 摘要校验、暂存目录探测与原子指针切换均保持。
  - 许可：`film-dust` 与 `PURE Neg` 为 MIT，`OpenRevelare Models` 模型宿主为 GPL-3.0；组件二进制只进入安装包 / 便携版载荷，不进入源码仓库与 Git 历史，许可文本与第三方声明随组件与安装包文档分发。

### 测试与验证

- `tests/test_ai_dust_v481313.py` 扩至 **17 tests**：新增内置组件首次释放到数据目录、旧指针升级、保留用户更高版本、指针目录缺失 / 越界时回退或拒绝，以及原有 15 项 schema / 增量 / 安全解压 / 动态发行版 / digest 校验 / 缓存与失败回滚 / 服务端 check-update & update & 自动更新用例。
- `pytest tests -q`：**160 passed, 2 skipped, 26 subtests passed**；`python -m compileall -q fcr tests tools` 与 `node --check fcr/web/app.js / i18n.js / i18n-data.js` 通过。
- `tools/ui_smoke.py`：**87 / 87 通过**，界面版本 `v4.8.9.1.15`、AI 面板显示已安装 `pureneg-cbcc9fc825ba-v1`、DirectML · ONNX、新许可声明与零横向溢出，无未捕获 JS 异常。
- **真实离线 E2E（4.8.9.1.15）**：静默安装 → 以全新数据目录分别启动安装版、单文件便携版、文件夹便携版；三者均自动释放 269 个内置文件并报告已安装 `pureneg-cbcc9fc825ba-v1` / `directml` / `onnx`；在 `FCR_PURENEG_AUTO_UPDATE=0`（不访问上游）条件下调用 `POST /api/dust/ai/detect`，三路均成功检出并修复演示 3F **51 处 / 32,386 像素**、生成 `dust_masks/*.npz`；PE 版本资源为 `4.8.9.1.15`；静默卸载后应用目录、注册表卸载项清理干净。
- **Windows 本地产物（4.8.9.1.15）**：
  - `FlexColor_Reborn_Setup_v4.8.9.1.15.exe`（约 173 MB）、`FlexColor_Reborn_Portable_v4.8.9.1.15.exe`（约 173 MB）、`FlexColor_Reborn_Portable_v4.8.9.1.15.zip`（约 173 MB）；精确字节数与 SHA-256 由构建完成后写入 `dist\SHA256SUMS.txt`，避免文档嵌入自身哈希造成循环引用
  - macOS 4.8.13.14 arm64 / x64 `.dmg` 与 `.zip` 由 `Build macOS` 工作流以 `--bundle-ai` 构建、ad-hoc 签名并通过内置组件释放与无头冒烟测试；校验值分别见 Release 附件 `SHA256SUMS_macOS_arm64.txt` / `SHA256SUMS_macOS_x64.txt`。
  - 全部发布附件（Windows、macOS、源码包、文档与合并校验和 `SHA256SUMS.txt`）随 GitHub Release `v4.8.13.14` 提供；既有 `v4.8.13.11` 与 `v1.0.0` / `v1.2.0` 归档保持不动。

## [1.2.0] — 2026-12-21

新增 Cineon 密度域去色罩引擎、16-bit 线性 TIFF 输入与完整内置原理帮助；界面继续沿用经典 FlexColor 桌面风格，右侧工具窗扩展为六个标签。

### 新增 / 变更

- **Cineon 密度域去色罩（`fcr/density.py`）**
  - 按 \(D=-\log_{10}(T)\) 将 scene-linear 数据逐通道转入密度域；3F 14-bit 原片 `raw_max=16383`、16-bit TIFF `raw_max=65535`。
  - 锚点：片基 Dmin → 95/1023、白场 Dmax → 685/1023，18% 中灰参考 470/1023；未取样时以预览密度 0.5% / 99.5% 百分位自动估计。
  - 主控 Gain/Shift、三通道 Gain/Shift、三通道 Blackpoint（±32 码）、InputGain、`FitToCineonBase`（开启 95–685 / 关闭 0–1023）。
  - 片基/白场吸管（画面点选，按小片区域中位数记录 `RawBase` / `RawWhite`）；自动对齐 / 重置；诊断返回 Cineon 码值、末端响应斜率、区间外统计与三通道绝对密度曲线。
  - 输入色域矩阵：direct / AdobeRGB / ProPhoto / Rec709 / Rec2020 → 线性 Rec.2020；输出空间：sRGB / Rec709 / ARRI LogC3 (EI 800) / Cineon10；后接 Exposure / Contrast / Saturation / Temperature / Tint 个性化调整。
  - sRGB 输出执行 Cineon → 线性 → sRGB 显示 OETF 并嵌入 sRGB ICC，解决评论中“最后节点 sRGB 仍导出发灰”的缺失显示转换问题；Rec.709 完整显示编码但不嵌 ICC；Log/Cineon 作为中间片导出并提示需外部还原 LUT / 转换。
  - 同卷设置 JSON 持久化（`out/density_rolls.json`）：保存 / 套用 / 删除，支持同名覆盖；`DensityCorrection` 随 3F 设置 XML 保存与读回。
- **未压缩 16-bit 线性 TIFF 输入（`fcr/tiffsource.py`）**
  - 接受未压缩 baseline 16-bit RGB/RGBA TIFF；拒绝 8-bit、压缩 TIFF、PlanarConfig=2、非 RGB 与损坏文件；暂不支持 BigTIFF。
  - 默认 `InputSpace=AdobeRGB`、`OutputSpace=sRGB`、密度引擎启用；可导出 TIFF/JPEG/PNG，不能另存为 3F（API 与界面均提示）。
- **经典界面接入**
  - 内置预设新增第 7 项「彩色负片 · Cineon 去色罩」（`density_negative`）；`preset_for_correction` 优先识别 `DensityCorrection.Enabled`。
  - 右栏新增第 6 个工具窗「去色罩」：启用开关、片基/白场吸管、自动对齐/重置、诊断摘要、Cineon 波形（标 95/470/685）、三通道绝对密度曲线、`FitToCineonBase`、主控与 R/G/B Gain/Shift、Blackpoint、输入/输出色域、个性化滑块、同卷设置、原理按钮；菜单「图像 → 胶片类型」与「查看/窗口 → 去色罩工具窗」同步接入。
  - 新增内置模态帮助《去色罩原理与依据 · Cineon 密度域完整说明》（帮助菜单 / 去色罩面板 / 关于对话框均可打开），覆盖色罩成因、Cineon 理论、完整公式、原笔记 7 步映射、对齐判据、输入边界、输出色彩管理与发灰、NLP 对比、评论区工程坑、参数速查、参考来源与洁净室声明。
  - 关于对话框与底部版本统一到 1.2.0；关于对话框列明密度引擎、TIFF 边界与不自动载入外部 3D LUT。
- **文档**
  - 新增 `docs/DENSITY_PRINCIPLES.md`（与软件内完整帮助一致，随安装包分发）；更新 `README.md`、`docs/ARCHITECTURE.md`、`docs/CLEANROOM.md`、`docs/COMPATIBILITY.md`。
  - 更新界面截图 `13_density.png`、`14_density_help.png` 并重拍 01–09；更新 10–12 安装向导 / 卸载对话框截图至 1.2.0；历史 v1.0.0 / v1.1.0 发布包与源码包保留不动。
- **来源与洁净室**
  - 依据：Mo0OLi 小红书笔记《很多朋友对去色罩还是很头疼》（含正文、8 张配图与全部 104 条评论）、HaoskyHuang《浅谈柯达 Cineon》、NamiColor 公开 README/源码注释中的公式与工程提醒。
  - 密度引擎按公开数学公式独立实现，未复制 NamiColor（GPL-3.0）或其他项目源码；未打包任何 Hasselblad / Imacon 二进制、固件、ICC、字体或界面资源。

### 测试与验证

- `python -m unittest discover -s tests`：**71 / 71 通过**（新增 `tests/test_density.py` 11 项：公式/锚点/Fit 开关/增益偏移/黑位/取样/自动对齐/诊断/输出空间/打包/调整/同卷/TIFF/AppState 集成）。
- `tools/ui_smoke.py`：**45 / 45 通过**，无未捕获 JS 异常，11 张截图；新增密度预设启用、开关关闭/重开、Fit 往返、片基/白场吸管、自动对齐、主控滑条、ARRI LogC3 提示、同卷保存/套用/删除、原理帮助完整性、重置回 14-bit 管线等真实浏览器断言。
- 发现并修复：`#density-fit` 初始缺少 `data-density-bind` 导致界面无法切换 `FitToCineonBase`；`density.sample_patch()` 未把更新后的配置写回 `corr` 导致吸管取样未生效（均由新增自动化测试捕获）。
- Windows 安装包 `dist\FlexColor_Reborn_Setup_v1.2.0.exe`（51,814,912 B，SHA-256 `2c6cf7a4cd68f9477dedf866c6b3f984b56a98f40430d8516a697a80ba4bbc50`）已重新打包 PyInstaller onedir 并构建：静默安装、已安装应用启动（`FlexColor Reborn 1.2.0`、内置示例自动打开）、密度预设对齐 95/685、16-bit 密度域 TIFF 导出（嵌 sRGB ICC）、卸载清理均实测通过；安装界面与卸载对话框截图已更新至 1.2.0。历史 `dist\FlexColor_Reborn_Setup_v1.1.0.exe`、`FlexColor_Reborn_v1.1.0.zip`、`FlexColor_Reborn_v1.0.0.zip` 原样保留。

## [1.0.0] — 2026-12-21

首个可用版本：洁净室重写 FlexColor 4.8.x 的核心工作流，并完成全量测试、真实浏览器 UI 冒烟与文档。

### 新增

- **3F 容器**（`fcr/threef.py` + `fcr/tiffio.py`）
  - 大端 `MM` TIFF 写出：IFD0 20 项标签、IFD1 8-bit 校正预览、IFD2 16-bit 未校正预览、`0xC51A` v3 缩略图。
  - 原始像素 gamma-2.0 14-bit 存储编码 / 解码（往返 ≤2 LSB）。
  - `0xB4C7` SourceInfo、`0x83BB`/`0x8568` IPTC、`0x8649` Photoshop IRB。
  - `0xC519` XML 设置（400000 B 预留）与 `0xB4C5` 二进制设置（200000 B 预留）双写；读取端按 XML → 二进制 → 旧版 `0xB4C0` → 默认依次回退；支持大/小端与多 strip。
- **设置模型**（`fcr/settings.py`、`fcr/settings_binary.py`）
  - `SettingsList` / `ImageSetting` / `ImageCorrection` / `ImageDescription` 字段与默认值；归一化容错读取。
  - 版本化二进制 `CImageCorrection` / `CImageDescription`（v11）、`CImageSetting` v1、日期结构；`DotColor` 7→3 映射；`NeutralPoint` 仅存在于 XML。
  - 6 个内置预设：`positive`、`film_look`、`highkey`、`color_negative`、`bw_negative`、`none`。
- **14-bit 显影管线**（`fcr/pipeline.py`）
  - Gamma、胶片负片相切抛物线、7 通道点曲线（分段线性 / Bernstein Bezier）、Contrast/Brightness、中性点、Shadow/Highlight/Gray 色阶、负片 GammaNeg 反转、斜率限制 ≤64。
  - ColorMap14bit 6×6 `ColorCorr`、Saturation、Lightness、Mirror、USM（含暗部/噪声限制与彩色降噪）。
  - 8/16-bit 打包、灰度/线稿模式、`sqrt` 直方图与统计、自动色阶、盒式下采样。
- **Flextight 848 协议与固件**（`fcr/protocol.py`、`fcr/firmware.py`）
  - READ(10)、SET WINDOW（68 B）、STOP、REBOOT、INQUIRY、Mainboard 页、Sense 解析。
  - 848 固件四件套校验（OSCode R185 / P3Main v10 / P3CCD v3 / OSLoader）、Xilinx 头剥离、下载分块计划（不执行）。
- **片夹光学码**（`fcr/holders.py`）
  - 33 格 × 0.08 cm、15-bit 光学码编码/解码、错误分类、别名与 20+ 标准片夹表；`6x6` / `4x5` / `6×4.5` 等名称解析。
- **模拟扫描**（`fcr/scanner.py`）
  - `simulate_scan()`：INQUIRY → 固件校验 → 片夹 → SET WINDOW → 白/暗校准 → 对焦 → READ(10) → 写出 3F；9 步日志；`demo` / `procedural` / `chart` / 任意图片场景。
  - 行间隙交错与 RGB 对齐（`realign_rgb_lines`）、校准数学（`apply_calibration`、`finish_dark_and_white`）。
- **本地 Web 工作台**（`fcr/server.py`、`fcr/web/*`）
  - `ThreadingHTTPServer` + `RLock` 的 JSON API 与静态资源服务（路径穿越防护）。
  - 简体中文暗色界面：分屏对比、直方图、点曲线画布、预设芯片、滑块、自动色阶、重置、导出（TIFF/JPEG/PNG + sRGB ICC）、另存 3F、打开/模拟扫描/关于对话框、扫描日志逐行播放、toast、防抖 + `AbortController`。
- **CLI**（`fcr/cli.py`）
  - `serve` / `info` / `develop` / `make3f` / `scan` / `firmware` / `holders` / `presets` / `doctor`。
- **示例与素材**
  - `assets/demo_scene.jpg`（生成并随项目分发的演示照片）。
  - `examples/demo_848.fff`（2244×1683 · 950 dpi · 6×4.5 · take 3 · 24.97 MB）与 `demo_848.scan.json`。
- **测试与工具**
  - 515 项 `unittest`（settings / 3F / pipeline / protocol / scanner / web + 前端静态一致性）。
  - `tools/selftest_core.py`、`tools/selftest_more.py`、`tools/ui_smoke.py`（Edge headless + 纯标准库 CDP WebSocket 客户端；20 项断言、5 张截图）。
- **文档**
  - `README.md`、`docs/ARCHITECTURE.md`、`docs/COMPATIBILITY.md`、`docs/CLEANROOM.md`、`CHANGELOG.md`、`LICENSE`（MIT）。

### 修复

- **`pipeline._gradation_lut14` 量纲错误**：此前将 14-bit 输入（0..16383）直接作为 8-bit 横坐标查 256 项点曲线表，大于 255 的像素全部落到曲线末端，导致成片整体发白。现改为 `x8 = x14 * 255 / 16383` 查表后再放大回 14-bit，并新增恒等曲线、提亮曲线与 `none` 预设恒等测试。
- **`/api/develop` 参数校验**：`settings` 缺失 `ImageSettings` 列表、列表为空或项不是对象时返回 400，而不是静默重置为默认设置。
- **扫描对话框画幅下拉**：选项标签精简为 `画幅（0x代码 · 宽×高 cm）`，避免长片盘名在原生下拉中被截断；完整片盘名保留在 `title`。
- **单元测试对齐**：修正测试对实现细节的错误假设（`streamableVersion` 键名、二进制设置不含 `NeutralPoint`、64×48 小图的预览/缩略图为 32×24、`realign_rgb_lines` 保持列宽、滑块 step=64 的取值对齐、`none` 预设与恒等测试的区分），并加强 XML 破坏方式以真正触发二进制回退。

### 已知限制

- 真实 Flextight 848 实机未验证；仅提供只读探测与模拟器。
- Contrast/Brightness、Lightness、`ColorCorr` 缩放、USM 映射、自动色阶为合理近似；未实现 `ApplyDust` 灰尘修复。
- 未纳入相机联机、Photoshop 3F 插件、Shell 扩展、FCRP、BigTIFF、16-bit JPEG/PNG。
- Web 服务无鉴权（默认仅绑定 127.0.0.1）；最近文件仅保存在内存。
- 大型 3F 需整体读入内存。

### 备注

- 原始 FlexColor 4.8.9.1 安装包的三层解包与静态分析报告属于历史记录，未在本版本中修改；报告位于项目上一级目录。

# Changelog

本文件仅保留三个里程碑版本：最初逆向完成后的 **1.0.0**、初次读完去色罩理论资料并实现 Cineon 密度域引擎后的 **1.2.0**、以及当前发布版 **macOS 4.8.13.11 / Windows 4.8.9.1.12**。其余中间版本的更新条目已按 2026-12-22 的要求清理；`1.0.0` 与 `1.2.0` 的原始构建包在此前清理本地旧版本时已删除，GitHub 上仅保留历史里程碑归档说明与原始校验记录，不冒充原安装包。所有日期为本地日期（UTC+8）。

## [macOS 4.8.13.11 / Windows 4.8.9.1.12] — 2026-12-22

**全面 Bug 修复版**：在保留经典 FlexColor / Windows 7 老电脑界面与既有 8 语言、3F 去色罩、密度域引擎、HSL / 特效 / 修复 / 史册 / 裁剪等全部功能的前提下，集中修复后端与前端交互竞态、参数校验与导出边界问题。Windows 版递增至 **`4.8.9.1.12`**，macOS 版递增至 **`4.8.13.11`**；GitHub Release 标签为 **`v4.8.13.11`**。

### 修复

- **灰度图 + 非中性胶片特效崩溃**：`fcr/effects.py` 统一灰度图像契约为二维数组，修复 `(H,W,1)` 单通道尾维在镜头、颗粒、暗角等特效中被误判为 RGB 导致的维度错误；灰度输入经过 lens 后不再重复扩维。
- **虚拟副本批量操作丢失**：批量自动校正 / 批量导出结束后恢复活动照片时保留 `library_id`，不再误回根条目、覆盖根条目设置或丢失虚拟副本选中状态。
- **历史记录重做分支未截断**：在已撤销到较早步骤的条目上追加新状态时先截断旧 redo 分支，避免撤销跳回陈旧状态。
- **显影 / 裁剪防抖竞态**：新增 `flushDevelop` / `flushCrop` 等统一结算路径；切换照片、导入、批量自动校正、批量导出、单张导出、历史 / 快照 / 同卷 / 修复操作前先提交在途的显影与裁剪参数，离开裁剪面板或按 `Esc` 也不再丢参数；显影请求序号立即推进并中止旧请求，防止旧响应覆盖新输入。
- **密度操作快速连点**：新增 `densityActionEpoch` 与 `densityActionChain` 串行队列，连续点击自动对齐 / 重置 / 灰点等操作不再乱序或丢失。
- **API 数值校验**：`/api/export`、`/api/auto-levels`、`/api/density/sample`、`/api/library/move`、`/api/library/export` 等接口收到非数字 / 非有限数值时返回 400 与明确错误，而不是 500。
- **导出边界**：批量导出 JPEG 时汇总一律记录 `bits=8`；TIFF 输入在界面与 API 均禁止另存 3F；修复 14-bit Highlight 数值越界问题。

### 测试与验证

- 新增 `tests/test_bugfix_v481310.py`（7 tests + 8 subtests），覆盖上述后端边界与回归路径。
- `pytest tests -q`：**143 passed, 2 skipped, 26 subtests passed**；`tools/ui_smoke.py`：**86 / 86 通过**，无未捕获 JS 异常；`node --check fcr/web/app.js` 与 `python -m compileall -q fcr tests` 通过。
- Windows 安装包 / 单文件便携版 / 文件夹便携版 / 源码包，以及 macOS arm64 / x64 `.dmg` / `.zip` 均由当前提交重新构建；校验值见 GitHub Release `v4.8.13.11` 的 `SHA256SUMS.txt` 与分架构校验文件。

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
  - 59 项 `unittest`（settings / 3F / pipeline / protocol / scanner / web + 前端静态一致性）。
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

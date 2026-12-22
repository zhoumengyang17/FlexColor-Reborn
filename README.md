# FlexColor Reborn

[![Release](https://img.shields.io/github/v/release/zhoumengyang17/FlexColor-Reborn?color=brightgreen)](https://github.com/zhoumengyang17/FlexColor-Reborn/releases/latest)
[![Tests](https://img.shields.io/badge/tests-160%20tests-brightgreen)](tests/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)

**简体中文** | [English](README.en.md)

**洁净室重写的 FlexColor 4.8.x** —— 3F（`.fff`）显影工作台、14-bit 显影管线、Cineon 密度域去色罩（3F / 16-bit 线性 TIFF）与 Flextight 848 模拟扫描器。

纯 Python（≥3.11）+ numpy + Pillow，后端只用标准库 `ThreadingHTTPServer`，前端是无框架、无 CDN 的本地单页工作台（8 种界面语言：简体中文 / 繁體中文 / English / 日本語 / العربية / Français / Русский / Español；沿用原版 FlexColor 桌面布局与经典 Windows 7 老电脑外观，现代功能用法，Windows 4.8.9.1.15 / macOS 4.8.13.14 当前发布版；Windows 与 macOS 均可安装）。**不包含、不链接、不分发任何 Hasselblad / Imacon 的二进制代码、固件、ICC 或安装器。**

Windows 与 macOS 用户可从 [Releases](https://github.com/zhoumengyang17/FlexColor-Reborn/releases/latest) 下载当前发布版 **[v4.8.13.14](https://github.com/zhoumengyang17/FlexColor-Reborn/releases/tag/v4.8.13.14)**（Windows `4.8.9.1.15` / macOS `4.8.13.14`）。**v4.8.13.14 为 AI 强力除尘三件套内置离线版（2026-12-23）**：`film-dust`、`PURE Neg` / `FibreNet` 与 `OpenRevelare Models` 运行时完整内置进安装包与便携版，可离线使用并保留上游官方自动更新；原有 Release 与附件继续保留：

> 下方下载链接与说明对应 GitHub 当前最新正式版 `v4.8.13.14`；历史版本记录保留在「发布记录」中，旧 Release 与附件不删除、仍可下载。

- **Windows**：`FlexColor_Reborn_Setup_v4.8.9.1.15.exe` —— 安装向导释放自带 Python 运行时的桌面应用，创建桌面 / 开始菜单快捷方式并注册「应用和功能」卸载入口，目标机器**无需预装 Python**；
- **macOS（Apple Silicon）**：`FlexColor_Reborn_v4.8.13.14_macOS_arm64.dmg`（或 `..._macOS_arm64.zip`）；
- **macOS（Intel）**：`FlexColor_Reborn_v4.8.13.14_macOS_x64.dmg`（或 `..._macOS_x64.zip`）。

> **分平台版本号**：Windows 版沿用哈苏官方 Windows 最终版 FlexColor 4.8.9.1，追加一位为 **`4.8.9.1.15`**（Windows 安装包、便携版、PE 版本资源与 Windows 运行时界面、CLI、API 全部一致）；macOS 版沿用哈苏官方 macOS 最终版 FlexColor 4.8.13，追加一位为 **`4.8.13.14`**（macOS `.app` 的 `Info.plist`、DMG / ZIP 文件名与 macOS 运行时界面、CLI、API 全部一致）。GitHub 最新 Release 标签为 **`v4.8.13.14`**，同一 Release 同时提供 Windows `4.8.9.1.15` 与 macOS `4.8.13.14` 产物；历史 Release `v4.8.13.11` 与里程碑归档 `v1.0.0`、`v1.2.0` 继续保留，不删除既有附件。

![FlexColor Reborn 工作台](assets/screenshots/01_workbench.png)

> 上图：经典外观工作台打开内置示例 `examples/demo_848.fff`（截图采集于 4.8.9.1.12）。视觉沿用原版 FlexColor 4.8 / Windows 7 老电脑风格——Aero 蓝标题栏与七项菜单、浅灰参数栏、白色凹陷输入框、凸起按钮、蓝滑块、中央黑色预览画布（虚线裁切框）、右侧白底直方图与工具窗；现代化只用于使用逻辑：顶部命令栏 + 底部胶片图库，支持多选/文件夹导入、上一张/下一张、全部自动校正、批量导出与 Q98 4:4:4 高质量 JPEG。v1.4.2 在保持经典控件造型不变的前提下新增浅色（经典）/ 深色 / 自适应（跟随系统）三种外观；v4.8.9.1.4 新增简体中文 / 繁體中文 / English / 日本語 / العربية / Français / Русский / Español 8 种界面语言（菜单栏右侧语言选择器，阿拉伯语 RTL 镜像）；v4.8.9.1.5 将「吸取灰点」升级为可连续拖动实时预览去色罩效果；v4.8.9.1.6 新增 16-bit PNG 无损导出（PNG 支持 8 / 16-bit）；v4.8.9.1.7 新增调色前后对比（原片 / 分屏 / 成片 + 按住 \ 临时查看原片）、Camera Raw 风格右键菜单与像素蛋糕式胶片条（星级 / 旗标 / 色标 / 导出徽标 / 筛选 / 排序）；v4.8.9.1.8 新增画布直接框选放大、指针锚点滚轮缩放、空格拖动平移与双击切换适应/100%；v4.8.9.1.9 新增修复画笔 / 仿制图章、史册历史与命名快照、真实裁剪拉直透视、Export As 预览与预计大小、虚拟副本与同卷参数；v4.8.9.1.10 调整放大后的画布拖动逻辑：放大后左键直接平移、Shift+拖动框选放大。**v4.8.9.1.12 新功能**：新增 HSL 颜色混合器（8 色段 + 总控，带饱和度门限）、画布目标调整工具（拖动改 HSL / 曲线）、自动裁黑边、镜头畸变与色差、黑白胶片滤镜、Structure / Glow、胶片颗粒、暗角、智能除尘（亮 / 暗斑、灵敏度可调、一键清除）；修复缩小体验并新增缩放条 `40%–150%`；借鉴本机 DxO Nik Collection 6 的模块化胶片处理思路（仅查看安装目录与公开资料，未做二进制逆向、未复制代码或素材）。全部图标为本项目自绘 SVG，未使用原版位图或图标文件。**v4.8.9.1.15 新功能**：特效面板的「AI 强力除尘」（PURE Neg + film-dust + FibreNet）三件套已完整内置进安装包（解压约 210 MB，首次启动自动释放到数据目录，无需联网即可使用），同时保留上游官方发行版自动更新；Windows/Linux 走 ONNX/DirectML、macOS 走 CoreML；可调灵敏度 50–200%、自动/亮色/暗色极性、灰尘点·纤维毛发·划痕·亮色斑块四类识别，检测结果以稀疏像素增量进入非破坏 `FlexEdit` 栈，可随时开关、清除、撤销 / 重做，并自动用于预览、16-bit 导出与镜像坐标；八语言界面同步。

---

## 它是什么

原始 FlexColor 4.8.9.1 是三层嵌套的老式 Windows 安装包（WinZip SFX → InstallShield 引导器 → OLE2/CAB）。本项目以公开逆向笔记（[narrowstacks/flexdrum](https://github.com/narrowstacks/flexdrum) 的 `docs/re`）和对安装包只读静态分析得到的行为说明为**规格来源**，用全新的代码重新实现了它最核心的工作流：

- 读出并写出与 FlexColor 4.8 兼容的 **3F 扫描文件容器**；
- 按公开的逐行处理顺序重建 **14-bit 显影管线**；
- 模拟 **Flextight 848** 从 INQUIRY 到写出 3F 的整条扫描流程；
- 提供一个**可直接使用的本地 Web 工作台**和一个覆盖全部能力的 **CLI**。

## 功能亮点

- **现代图库工作流（v1.4.0 新增，v1.4.1 保留）**：
  - **导入入口清晰**：顶部命令栏固定「导入照片」「导入文件夹」「更多导入方式…」；点击原生系统对话框可一次多选（Windows `GetOpenFileNameW` + `OFN_ALLOWMULTISELECT` / `SHBrowseForFolderW`），也支持整个文件夹递归导入、多文件拖放、上传到工作区；旧版隐藏的路径输入保留在「按路径导入（高级）」。**v1.4.2 修复**：原生文件 / 文件夹对话框设置主窗口 `hwndOwner`，弹出后自动置顶并激活，同时改为 `WS_EX_TOOLWINDOW`（移除 `WS_EX_APPWINDOW`）——不再被主窗口压在下面需要再点一次，也不在任务栏出现第二个程序图标。
  - **胶片图库与独立设置**：底部胶片条显示 3F / TIFF 徽标、缩略图、尺寸、已调整标记；图库持久化在 `out/library/library.json`（缩略图 `out/library/thumbs/`），重启自动恢复上次活动照片与每张照片各自的调整；支持键盘 ←/→ 切换、从图库移除（不删源文件）、清空（二次确认，不删源文件）。
  - **批量自动校正**：顶部「全部自动校正」对图库全部照片逐张执行——启用密度域时走去色罩自动对齐，否则走 0.5%–99.5% 自动色阶；逐张更新缩略图，失败照片单独列出，原活动照片保持不变。
  - **批量导出**：独立弹窗选择 JPEG / TIFF / PNG、位深（TIFF / PNG 支持 8 / 16-bit，JPEG 固定 8-bit）、JPEG 质量 Q1–100、输出文件夹；逐张按各自设置显影导出到同一目录（重名自动加 `_2`、`_3`，绝不覆盖，源文件只读），底部/对话框内实时进度，结束后逐张列出格式·尺寸·质量·采样·体积，并可一键「打开输出文件夹」。
  - **JPEG 默认质量升级**：默认 `Q98 + 4:4:4 无色度抽样 + 保持原分辨率 + sRGB ICC`（旧版默认 Q92 + 4:2:2 平均仅约 2 MB）；质量 ≥95 用 4:4:4、≥90 用 4:2:2、其余 4:2:0，导出结果与界面均显示 `subsampling` 与质量。37 张 3000 万像素级 16-bit TIFF 实测输出平均 **6.96 MB**（3.32–9.69 MB）。
- **八语言界面（v4.8.9.1.4 / v4.8.13.3 新增）**：支持联合国六种官方语言（简体中文、English、العربية、Français、Русский、Español）加繁體中文与日本語共 8 种界面语言；菜单栏右侧语言选择器切换立即生效，持久化到 `localStorage` 与 `library.json`（`ui_language`，服务端 `POST /api/language` 同步），重启恢复。阿拉伯语自动切换 `dir="rtl"` 镜像布局；全部静态文案、动态 toast/状态/弹窗、画布提示与 13 个帮助文档整块本地化（零外部依赖 `i18n.js` + `i18n-data.js`）。
- **灰点连续拖动实时预览（v4.8.9.1.5 / v4.8.13.4 新增）**：在「去色罩 → 吸取灰点」模式下，点击或按住画面拖动灰点即可连续改变取样位置，松开后仍停留在取样模式，可继续点击或拖动其他位置反复测试去色罩效果，按 `Esc` 或再次点击「吸取灰点」才退出；黄色十字灰点标记本身也可直接按住拖动。拖动时后端采用半分辨率实时渲染 + 跳过直方图/图库落盘，前端 latest-wins 串行队列只保留最新坐标，约 85–90 ms 出图；松开后自动回全分辨率并保存最终灰点。拖到过暗/高光溢出区域时原位灰点不被污染，松开后恢复上一个有效位置；按 `Esc` 取消拖动并恢复拖动前灰点。
- **16-bit PNG 导出（v4.8.9.1.6 / v4.8.13.5 新增）**：PNG 规范支持每通道 8 或 16-bit（没有原生 10-bit）；本版本补上真正的 16-bit RGB / 灰度 PNG 无损写出（`fcr/pngio.py`，单通道大端 16-bit 样本、嵌入 sRGB ICC 与 DPI、zlib 流式分块 IDAT），无需依赖 Pillow 不支持的 16-bit RGB 写入路径。单张与批量导出都可在 PNG 下选择 8 / 16-bit；16-bit 与 TIFF 16-bit 一样由 14-bit 成片左移 2 位并复制高 2 位，文件明显大于 8-bit。JPEG 仍固定 8-bit，界面会提示改选 TIFF 或 PNG。
- **三种外观主题（v1.4.2 新增）**：保持原版 FlexColor / Windows 7 老电脑布局与控件造型不变，新增 **浅色（经典）/ 深色 / 自适应（跟随系统）** 三种皮肤；从「查看」菜单末尾的「外观主题」三项或菜单栏右侧主题按钮循环切换，立即生效、写入 `out/library/library.json` 与 `localStorage` 跨会话持久化；「自适应」读取系统深浅色（Windows `AppsUseLightTheme`，macOS `AppleInterfaceStyle`），系统切换、窗口重新聚焦或每 20 秒自动核对；深色仅替换经典皮肤的配色变量与画布底色，不改变任何布局或控件造型。
- **3F 容器**：大端 TIFF 结构；原始扫描以 gamma-2.0 14-bit 左移 2 位存储；IFD0 20 项标签；IFD1 8-bit 校正预览；IFD2 16-bit 未校正预览；`0xC51A` v3 缩略图；`0xB4C7` SourceInfo；`0xC519` XML 设置（预留 400000 B）与 `0xB4C5` 二进制设置（预留 200000 B）双写；读取端兼容 XML / 二进制 / 旧版 `0xB4C0` 设置与大小端、多 strip。**v1.3.0 修复**：兼容 Photoshop 等重存的单 IFD RGB16 3F（缺失私有设置/预览时按默认正片设置打开并提示）、拒绝相机 `.3fr` 并解释原因；经典 3F 读取直接 `sample >> 2` 进入 gamma-2 工作域，不再二次平方解码；打开大 3F 时只取轻量预览（IFD2 / IFD0 mmap 抽样），全分辨率 raw 仅在导出/另存 3F 时懒加载（实测 1.24 GB 原生 X5 3F 打开约 0.16 s、714 MB 重存 3F 约 0.21 s）。
- **14-bit 显影管线**（0..16383 工作域，v1.3.0 按逆向原式重写）：严格按 `LUT_c(x)=A_c(HS_c(GammaNeg_c(x)))` 顺序；Gamma、负片曲线（相切抛物线）、7 通道点曲线（分段线性 / Bernstein Bezier）、Contrast / Brightness（`c=2*Contrast/50` 原式）、中性灰点曲线（`CSinglePointCurve`）、Shadow / Highlight / DotColor 色阶、`ColorCorr` 六色区域权重 + 6×6 选择性色彩、Saturation、Lightness（原式点曲线 + `333/333/333` 亮度权重）、Mirror、USM（原式高斯核 `exp(-(x/sigma)^2)` + `CalcAmountTab` / `NoiseTab` + CCIR601 亮度，分块带 halo）、`RGBToGray=0.2125/0.7154/0.0721`、位深打包 / 灰度输出。真实 Flextight X5 3F 原片显影与文件内 IFD1 对比，`with_usm=True` 时平均差异 0.00785 灰阶、p95=0。
- **Cineon 密度域去色罩（v1.2.0 新增）**：
  - 输入支持 3F 线性 14-bit 原片与未压缩 16-bit RGB/RGBA 线性 TIFF（拒绝 8-bit、压缩 TIFF、PlanarConfig=2 与非 RGB；BigTIFF 不支持）；TIFF 默认输入色域 Adobe RGB (1998)，3F 默认直通。
  - 按 \(D=-\log_{10}(T)\) 逐通道转密度；片基/白场吸管、0.5%/99.5% 百分位自动对齐；逐通道 Gain / Shift / Blackpoint；`FitToCineonBase` 开启时锚定 95（片基）–685（白场），关闭时 0–1023；支持输入色域矩阵（direct / AdobeRGB / ProPhoto / Rec.709 / Rec.2020）与输入增益。
  - 输出 sRGB / Rec.709 / ARRI LogC3 (EI 800) / Cineon 10-bit；sRGB 导出嵌 sRGB ICC 并完成显示 OETF，避免“导出发灰”；Log/Cineon 作为中间片导出并给出提示；真实输出后接 Exposure / Contrast / Saturation / Temperature / Tint 个性化调整。
  - 界面提供 Cineon 波形、三通道绝对密度响应曲线、片基/白场诊断、末端斜率与区间外统计、同卷设置保存/套用/删除（`out/density_rolls.json`），以及可写回 3F 的 `DensityCorrection` 字段。
  - 新增预设「彩色负片 · Cineon 去色罩」（内置预设共 7 个）；右侧工具窗扩展到六个标签（新增「去色罩」）。
  - 内置《去色罩原理与依据》完整帮助（帮助菜单 / 去色罩面板 / 关于对话框均可打开），底层文档见 [docs/DENSITY_PRINCIPLES.md](docs/DENSITY_PRINCIPLES.md)。
- **Flextight 848 协议模型**：CDB 构造与解码（READ(10)、SET WINDOW 68 B、STOP/REBOOT、INQUIRY、Mainboard 页等）、Sense 数据解析、848 固件四件套校验（OSCode R185 / P3Main v10 / P3CCD v3 / OSLoader）与 Xilinx 头解析、固件下载分块计划（只生成计划，不执行）。
- **片夹光学码**：33 格 × 0.08 cm 的 15-bit 光学码编码 / 解码、暗/亮/校验错误分类、别名解析，以及 20+ 种标准片夹 / 画幅表。
- **模拟扫描**：`demo`（演示照片）/ `procedural`（薄暮）/ `chart`（色卡）或任意图片；按所选画幅与 dpi 计算像素尺寸与 take，生成带真实噪点、暗场/白场校准、行间隙交错与 RGB 对齐的线性 14-bit 场景，写出完整 3F 并带 9 步扫描日志。
- **本地 Web 工作台（v4.8.9.1.15：原版 FlexColor / Windows 7 经典外观 + 现代工作流 + 三态外观主题 + 八语言界面）**：沿用原版 FlexColor 桌面布局骨架与操作分区——Aero 风格标题栏、可展开的「文件 / 编辑 / 图像 / 查看 / 维护保养 / 窗口 / 帮助」菜单栏、左侧参数栏（预设 / 画夹 / 模式 / 校正快捷图标 / 尺寸 / 查看）、中央预览画布（适应 / 100% / ± 缩放、裁切虚线开关、可拖动的原片 / 成片分屏）、右侧十一个属性标签页（直方图 / 曲线 / 色彩 / HSL / 去色罩 / 细节 / 特效 / 修复 / 史册 / 裁剪 / 输出）；v1.4.1 按用户澄清把 UI 视觉回退并统一为老电脑经典风格（浅灰 `#f0f0f0` 面板、白色凹陷输入框、经典凸起按钮、蓝滑块、宋体/Tahoma 12 px、Aero 蓝标题栏弹窗），现代工作流入口全部保留并改用同一套经典控件皮肤：顶部命令栏（导入照片 / 导入文件夹 / 更多 / 上一张·下一张 / 当前文件与尺寸·图库位置 / 全部自动校正 / 批量导出 / 导出）、画布下方胶片图库（经典选中框缩略图、3F/TIFF 徽标、已调整标记、Win7 绿色进度条、添加照片 / 批量导出 / 清空）、无照片时的空状态引导、白底经典四联直方图与白底浅网格曲线、经典去色罩仪表盘；导入弹窗（一次性多选、导入文件夹、上传到工作区、拖放提示、按路径导入高级项、内置示例与最近打开）、批量导出弹窗（格式/位深/质量/目录/实时进度/逐张结果/打开输出文件夹）与二次确认弹窗均为经典 Win7 对话框样式。**v1.3.0 起的导入兼容继续保留**：3F 兼容 Photoshop 重存单 IFD 与原生多 IFD，原生文件选择框、流式上传 `out/imports` 与拖放导入；修复导出提示 `bitsTxt` 未定义等历史 JS 异常。**v1.4.0 交互细节**：键盘 ←/→ 切换照片、`Esc` 关闭弹窗、`Ctrl+O` 打开导入弹窗、拖动整文件夹进窗口自动递归上传导入。**v1.4.2 外观**：在经典皮肤内增加浅色（经典，默认）/ 深色 / 自适应（读取 Windows 系统主题）三种外观，菜单栏右侧主题按钮与「查看 → 外观主题」切换并持久化。**v4.8.9.1.4 语言**：菜单栏右侧语言选择器支持 8 种语言，阿拉伯语 RTL 镜像，非简体中文下标签页自动换行、标签宽度自适应，简体中文原布局不变。**v4.8.9.1.5 灰点拖动**：灰点取样模式保持连续拖动实时预览，黄色十字标记可直接拖动，`Esc` 取消并恢复原灰点。**v4.8.9.1.7 新功能**：画布顶部三段对比条（原片 / 分屏 / 成片）、左栏「查看原片」与按住 `\` 临时查看、画布与缩略图右键菜单（缩放 / 对比 / 自动色阶 / 导出 / 另存 3F / 星级 / 旗标 / 色标 / 资源管理器定位 / 复制路径）、像素蛋糕式胶片条（卡片星级、留用/排除旗标、色标描边、已导出徽标、筛选 / 排序 / 滚动、右侧菜单与快捷键 P/X/U、0–5、6–9）。**v4.8.9.1.8 新功能**：画布直接左键框选放大并居中（实时显示目标倍率）、滚轮以指针为锚点缩放、按住空格或中键拖动平移、双击切换适应/100%，八语言提示同步。**v4.8.9.1.9 新功能**：新增修复 / 史册 / 裁剪标签页与输出页 Export As 预览，支持仿制图章、历史撤销重做、命名快照、虚拟副本、同卷参数继承与真实裁剪拉直透视。**v4.8.9.1.10 手势调整**：放大到超出视口后左键直接拖动平移（光标为抓取手形），`Shift+拖动` 仍可框选放大；适应窗口时左键拖动仍框选放大，空格 / 中键平移保留。
- **五大 Photoshop 风格新功能（v4.8.9.1.9 / v4.8.13.8）**：
  - **灰尘 / 划痕修复**：新增「修复」标签页。修复画笔用环带匹配 + 内容感知补丁 + 羽化融合修补灰尘和划痕；仿制图章用可设置取样点的固定偏移仿制，两种笔刷都支持实时叠加层、笔刷大小与不透明度、撤销最后一笔 / 清空全部，并随图库持久化（`fcr/retouch.py`）。
  - **历史面板、命名快照与虚拟副本**：新增「史册」标签页，每张照片最多 30 步可撤销 / 重做 / 跳转历史；最多 30 个命名快照可保存 / 应用 / 删除；右键胶片条可创建虚拟副本（`root_id~vcN`，共享源文件、独立调整与历史）。
  - **真实裁剪、拉直与透视校正**：新增「裁剪」标签页，支持旋转拉直（自动缩放裁边不露黑角）、梯形垂直 / 水平透视、画面拖动裁剪框、重置；裁剪坐标相对拉直与透视后的完整画幅归一化记录，并实时计算输出像素尺寸（`fcr/geometry.py`）。
  - **Export As 预览与预计文件大小**：新增「输出」标签页提供导出预览、按当前格式 / 位深 / 质量 / 尺寸预计文件大小；批量导出弹窗增加整批总大小估算。JPEG 固定 8-bit，16-bit 请选择 TIFF 或 PNG。
  - **非破坏调整栈与同卷参数继承**：`FlexEdit` 统一封装裁剪 / 拉直 / 透视 / 修复笔划并存入 `settings_list["FlexEdit"]`，预览、实时预览、缩略图、自动校正、导出全链路经 `fcr/edits.py::apply_all`；可将当前调整保存为「同卷参数」并应用到同卷其他照片，不覆盖目标自身的 `FlexEdit` 与分辨率（`fcr/rolls.py`）。
- **macOS 本地版（macOS 4.8.13.14 当前发布版；功能自 v4.8.9.1.2 引入）**：同一套源码在 macOS 上打包为原生 `FlexColor Reborn.app`，分别提供 **Apple Silicon（arm64）** 与 **Intel（x64）** 构建（`.dmg` 拖入「应用程序」安装，或使用 `.zip`）。界面、3F/TIFF 导入、14-bit 显影、Cineon 去色罩、灰点吸管、图库、批量导出与模拟扫描与 Windows 版完全一致；保留原版哈苏 FlexColor 的经典桌面外观与使用逻辑。macOS 适配包括：本地数据目录 `~/Library/Application Support/FlexColor Reborn`、POSIX 文件锁单实例、`osascript` 原生多选文件 / 文件夹对话框、`open` 打开输出目录、自适应主题读取 `defaults read -g AppleInterfaceStyle`、快捷键 ⌘O / ⌘S / ⌘E 与菜单中的 `⌘` 标签、Chromium 系浏览器（Chrome / Edge / Brave / Chromium / Vivaldi）`--app` 独立窗口（`--use-mock-keychain` 避免钥匙串弹窗；未安装时回退默认浏览器并提示关闭方式）。**限制**：没有 Apple Developer ID，安装包为 ad-hoc 签名，首次打开需右键 →「打开」或执行 `xattr -dr com.apple.quarantine "/Applications/FlexColor Reborn.app"`；原厂 Flextight 848 实机 SCSI 传输仅支持 Windows（macOS 上仍可使用 3F/TIFF 处理、显影与模拟扫描）。
- **AI 强力除尘内置离线版（v4.8.9.1.15 / v4.8.13.14）**：三套开源胶片除尘实现已完整写入 Windows 安装包与便携版——`film-dust`（MIT，检测与真实像素修补）、`PURE Neg`（MIT，纤维/毛发追踪、划痕/软尘复审、结构保护与 FibreNet 模型）以及 `OpenRevelare Models` 的 `pureneg-<revision>-vN` 官方组件运行时（当前基线 `pureneg-cbcc9fc825ba-v1`；模型宿主 GPL-3.0；Windows/Linux ONNX + DirectML/CPU，macOS CoreML）。三件套由 `tools/prepare_ai_bundle.py` 校验并自检后预解包为 `seed/components` （269 个文件，约 210 MB）打进安装包 / 便携版；首次启动由 `fcr/desktop.py` 原子释放到用户数据目录 `components/`，**离线即可直接检测与修复**，即使上游仓库不可用也不影响已安装版本。**上游自动更新仍保留**：每次启动、运行期间每 6 小时以及手动点击「检查更新」都会查询上游正式发行版，更新必须取得 GitHub Releases API 的资产 SHA-256 摘要，在 `components/.install-*` 独立暂存目录解压并通过 Node / FibreNet / PURE Neg 适配器自检后，才通过 `pureneg-active-<平台>.json` 原子切换，任一环节失败或缺少摘要都会保留当前版本；`FCR_PURENEG_AUTO_UPDATE=0` 可关闭后台自动检查。检测输出全分辨率稀疏增量（`idx int32` + `delta float16 RGB`）与预览增量，存于 `dust_masks/<24位hex>.npz`，不覆盖源文件；界面显示已装版本、更新状态，并提供「更新到最新版 / 检查更新 / 修复重装」按钮。详情与许可见 [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md)。
- **CLI**：`serve` / `info` / `develop` / `make3f` / `scan` / `firmware` / `holders` / `presets` / `doctor`。

## 本地安装版（当前发布：Windows 4.8.9.1.15 / macOS 4.8.13.14）

> 以下安装包、便携版、macOS 双架构产物与源码包均随 GitHub 当前最新正式版 **v4.8.13.14** Release 发布；`/releases/latest/download/...` 链接指向当前最新正式版。历史版本 `v4.8.13.11` 与 `v1.0.0` / `v1.2.0` 归档仍保留在 Releases 页面。

### Windows 安装版（推荐）

**安装包（GitHub Release）：[`FlexColor_Reborn_Setup_v4.8.9.1.15.exe`](https://github.com/zhoumengyang17/FlexColor-Reborn/releases/latest/download/FlexColor_Reborn_Setup_v4.8.9.1.15.exe)**（内嵌完整自包含运行时与应用载荷；体积与 SHA-256 见 Release 资产表与 `SHA256SUMS.txt`）。

![FlexColor Reborn 安装向导](assets/screenshots/10_installer_welcome.png)

### 安装与使用

1. 双击 `FlexColor_Reborn_Setup_v4.8.9.1.15.exe` 启动向导（简体中文，经典 Windows 安装界面）。
2. 选择安装位置、快捷方式与是否安装后启动。默认安装到当前用户目录 `%LOCALAPPDATA%\Programs\FlexColor Reborn`，**无需管理员权限，也无需预装 Python**；程序目录约 396 MB（其中内置 AI 除尘三件套解压约 210 MB），首次启动约数秒把内置组件与示例释放到用户数据目录。
3. 点击「安装(I)」，完成后点击「完成(F)」即可启动。程序以 Edge / Chrome 的独立应用窗口（`--app` 模式）打开经典 FlexColor 风格工作台，使用独立浏览器配置目录，不干扰日常浏览器；**关闭窗口即停止本地服务**，再次从快捷方式启动即可。
4. **导入照片（v1.4.0 起）**：点击顶部命令栏蓝色「导入照片」按钮一次选择多张 `.fff / .3f / .tif / .tiff`，或点「导入文件夹」选中整个文件夹递归导入；也可以直接把多张照片或文件夹拖进窗口任意位置。导入后照片进入底部胶片图库并自动打开第一张，重启后图库与每张照片的调整自动恢复。旧的「按路径导入（高级）」、内置示例与最近打开仍保留在「更多导入方式…」弹窗中。
5. 应用运行时数据（示例、导出、图库索引与缩略图、日志、浏览器配置，以及首次启动从安装包释放的离线 AI 组件 `components/`）保存在 `%LOCALAPPDATA%\FlexColor Reborn`，不写入程序目录；安装包本身不附带 848 固件目录，`doctor` / 固件校验会按源码版相同规则查找用户指定的固件目录。

安装后的目录结构：

```text
%LOCALAPPDATA%\Programs\FlexColor Reborn\
├─ app\FlexColorReborn.exe        桌面启动器（PyInstaller onedir，自带 Python 运行时）
├─ app\_internal\                 运行时、Web 资源与种子示例
├─ Uninstall.exe                  卸载程序
├─ install.log                    安装记录
├─ README.md / CHANGELOG.md / docs\
└─ assets\
```

安装向导与卸载界面：

| 安装完成 | 卸载确认 |
| --- | --- |
| ![安装完成](assets/screenshots/11_installer_finish.png) | ![卸载确认](assets/screenshots/12_uninstaller.png) |

### 卸载

任选其一：

- 开始菜单 → `FlexColor Reborn` → `卸载 FlexColor Reborn`；
- Windows「设置 → 应用 → 已安装的应用」搜索 `FlexColor Reborn` 卸载；
- 运行安装目录下的 `Uninstall.exe`。

卸载会关闭正在运行的应用（含本程序启动的独立 Edge 窗口），删除程序文件、桌面与开始菜单快捷方式，并移除 `HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\FlexColorReborn` 注册项。默认**保留** `%LOCALAPPDATA%\FlexColor Reborn` 下的示例、输出与浏览器配置；勾选「同时删除用户数据与导出文件」或在静默卸载时加 `/PURGE` 才会一并删除。

### 静默安装 / 卸载参数

```powershell
# 安装到指定目录，不创建桌面 / 开始菜单快捷方式，不自动启动
FlexColor_Reborn_Setup_v4.8.9.1.15.exe /S /DIR="D:\Apps\FlexColor Reborn" /NODESKTOP /NOSTARTMENU /NOLAUNCH

# 静默卸载（保留用户数据） / 同时删除用户数据
Uninstall.exe /S
Uninstall.exe /S /PURGE
```

其他安装参数：`/LAUNCH`（静默安装后启动；默认静默不启动）。安装向导为自包含 .NET Framework 4.x WinForms 程序（Windows 10/11 自带），不需要单独安装 .NET 运行时。

> **关于 SmartScreen**：安装包与桌面可执行文件均为本地构建，未使用商业代码签名证书。首次运行时 Windows 可能提示「已保护你的电脑」，请点击「更多信息 → 仍要运行」。这与原版老式安装包未签名的情况类似；如需分发给他人的正式签版，可自行用代码签名证书签名。

### 便携版（免安装）

除安装包外，Release 还提供两种绿色便携形式（启动后在 exe 同目录下创建 `FlexColor_Reborn_Data` 保存示例、导出与日志，不写注册表）：

- **单文件版**：[`FlexColor_Reborn_Portable_v4.8.9.1.15.exe`](https://github.com/zhoumengyang17/FlexColor-Reborn/releases/latest/download/FlexColor_Reborn_Portable_v4.8.9.1.15.exe)，复制到任意目录双击即可运行；每次启动会先解压到系统临时目录，首次启动稍慢。
- **文件夹版 / ZIP**：[`FlexColor_Reborn_Portable_v4.8.9.1.15.zip`](https://github.com/zhoumengyang17/FlexColor-Reborn/releases/latest/download/FlexColor_Reborn_Portable_v4.8.9.1.15.zip)，解压后直接运行 `FlexColorReborn.exe`。
- **源码包**：[`FlexColor-Reborn-v4.8.13.14-Source.zip`](https://github.com/zhoumengyang17/FlexColor-Reborn/releases/latest/download/FlexColor-Reborn-v4.8.13.14-Source.zip)（由 git 跟踪文件打包；SHA-256 见 `SHA256SUMS.txt`）。

便携版与安装版共用同一份运行时源码与内置示例；同一时刻只允许一个同类型实例运行（便携版使用独立于安装版的单实例互斥量）。自动化测试若需与正在运行的旧便携版并存，可为进程设置环境变量 `FCR_MUTEX_SUFFIX`（仅字母数字、`-`、`_`）来隔离互斥量命名空间；普通使用无需设置。

### macOS 安装版（Apple Silicon / Intel）

macOS 版与 Windows 版是**同一个程序**的 macOS 原生打包（macOS 应用版本 **4.8.13.14**），界面保持原版哈苏 FlexColor 4.8 / Windows 7 老电脑风格与既有操作逻辑，只是把本地桌面外壳换成 macOS 原生方式。

| 下载 | 适用机器 | 安装方式 |
| --- | --- | --- |
| [`FlexColor_Reborn_v4.8.13.14_macOS_arm64.dmg`](https://github.com/zhoumengyang17/FlexColor-Reborn/releases/latest/download/FlexColor_Reborn_v4.8.13.14_macOS_arm64.dmg) | Apple Silicon（M1 / M2 / M3 / M4 等） | 打开 `.dmg`，把 `FlexColor Reborn` 拖到 `Applications` |
| [`FlexColor_Reborn_v4.8.13.14_macOS_x64.dmg`](https://github.com/zhoumengyang17/FlexColor-Reborn/releases/latest/download/FlexColor_Reborn_v4.8.13.14_macOS_x64.dmg) | Intel Mac | 同上 |
| [`FlexColor_Reborn_v4.8.13.14_macOS_arm64.zip`](https://github.com/zhoumengyang17/FlexColor-Reborn/releases/latest/download/FlexColor_Reborn_v4.8.13.14_macOS_arm64.zip) / [`..._x64.zip`](https://github.com/zhoumengyang17/FlexColor-Reborn/releases/latest/download/FlexColor_Reborn_v4.8.13.14_macOS_x64.zip) | 对应架构 | 解压得到 `FlexColor Reborn.app`，拖入「应用程序」 |

系统要求：macOS 11 Big Sur 或更新版本（arm64 包需要 Apple Silicon；Intel 包为 x86_64 原生）。应用自带 Python 运行时、Web 资源与示例，**无需安装 Python、Homebrew 或任何依赖**。Release 的 macOS 安装包同时内置 AI 强力除尘三件套离线组件（上游 Node.js 24 与原生模块 `image-codec` / `filmdust.node` 要求 macOS 14 Sonoma 或更新版本；macOS 11–13 仍可运行主程序与全部常规功能，AI 除尘在旧系统上不可用）。

1. **首次打开（Gatekeeper）**：本项目没有 Apple Developer ID 付费签名证书，`.app` 使用 ad-hoc 签名。首次打开时在 Finder 中**右键点击 `FlexColor Reborn.app` →「打开」→ 再点「打开」**；或者在终端执行一次：
   ```bash
   xattr -dr com.apple.quarantine "/Applications/FlexColor Reborn.app"
   ```
2. **启动**：双击应用。程序会在 `127.0.0.1` 的空闲端口（默认从 8765 起查找）启动本地服务工作台，并用已安装的 Chrome / Edge / Brave / Chromium / Vivaldi 以 `--app` 独立应用窗口打开经典界面；**关闭应用窗口即退出本地服务**。如果 Mac 上没有上述 Chromium 系浏览器，会改用系统默认浏览器打开并弹出提示框，点击「好」后退出。
3. **导入照片**：顶部「导入照片」/「导入文件夹」按钮通过 macOS 原生 `osascript` 对话框（`choose file` / `choose folder`，支持多选与中文路径）；也可以直接把 `.fff / .3f / .tif / .tiff` 或文件夹拖进窗口。快捷键使用 ⌘ 键：`⌘O` 导入、`⌘S` 另存 3F、`⌘E` 导出（菜单与按钮提示同步显示 `⌘` 标签）。
4. **外观主题**：浅色（经典）/ 深色 / 自适应 三种；自适应模式读取 `defaults read -g AppleInterfaceStyle`，并在系统切换深浅色、切回窗口或每 20 秒自动核对。
5. **用户数据**：示例、导出、图库索引、缩略图、日志与独立浏览器配置保存在 `~/Library/Application Support/FlexColor Reborn`，不写入应用包内部。
6. **模拟扫描与能力边界**：模拟 Flextight 848 扫描、3F/TIFF 输入输出、14-bit 显影、Cineon 去色罩、灰点吸管、图库与批量导出均可在 macOS 使用；原厂 Flextight 848 的实机 SCSI 传输层（`win_scsi.py`）只支持 Windows，macOS 界面的硬件探测会如实提示这一点。

在 macOS 上从源码自行构建（需要 Xcode Command Line Tools，或至少可用的 `codesign` / `hdiutil` / `ditto` / `iconutil`；CI 使用 GitHub Actions 的 `macos-latest` arm64 与 `macos-15-intel` x64 runner）：

```bash
python3 -m venv .build/venv
source .build/venv/bin/activate
# 兼容 macOS 11.0：强制使用最低部署目标 NumPy wheel（arm64 用 macosx_11_0_arm64；x64 用 macosx_10_13_x86_64）
pip download --only-binary=:all: --no-deps --platform macosx_11_0_arm64 \
  --python-version 3.13 --implementation cp --abi cp313 "numpy==2.5.5" -d /tmp/fcr_numpy_wheel
pip install --force-reinstall --no-deps /tmp/fcr_numpy_wheel/numpy-*.whl
pip install -r requirements.txt "pyinstaller==6.22.3"
python tools/make_icon.py               # 生成 assets/flexcolor_reborn.icns（iconutil）
python tools/build_macos.py --arch arm64 --bundle-ai   # 或 --arch x64 --bundle-ai
python tools/macos_smoke.py "dist/FlexColor Reborn.app"
# 产物：dist/FlexColor Reborn.app、dist/FlexColor_Reborn_v4.8.13.14_macOS_<arch>.zip/.dmg
```

> 说明：macOS 产物必须由 macOS 上的 PyInstaller 构建，Windows 开发机无法交叉编译 `.app`；仓库的 `.github/workflows/build-macos.yml` 会在两种架构的 runner 上自动执行单元测试、构建、ad-hoc 签名与无浏览器冒烟测试并上传产物。为兼容 macOS 11.0，工作流按架构强制安装最低部署目标的 NumPy 2.5.5 wheel（arm64 使用 `macosx_11_0_arm64`，x64 使用 `macosx_10_13_x86_64`）；`tools/build_macos.py` 会逐个检查 `.app` 内全部 Mach-O 的最低系统版本：主程序二进制不得高于 `Info.plist` 中 `LSMinimumSystemVersion=11.0`，内置 AI 组件（`seed/components`，含 Node.js 24 与原生模块 `image-codec` / `filmdust.node`）单独按 macOS 14.0 上限校验。

### macOS 4.8.13.14 / Windows 4.8.9.1.15 当前发布记录（2026-12-23）

日期 2026-12-23（UTC+8）。**AI 强力除尘三件套内置离线包版**：为防止上游开源项目消失或不可抗力导致无法再次下载，把 `film-dust` + `PURE Neg`（FibreNet）+ `OpenRevelare Models` 运行时完整写入安装包与便携版。`tools/prepare_ai_bundle.py` 先按官方 `pureneg-cbcc9fc825ba-v1` 资产校验（SHA-256 / 大小）并解压，运行 Node 原生模块、FibreNet 模型与 PURE Neg 适配器自检，得到 269 个文件、210,038,197 B 的 `components/` 预打包目录；`build_windows_installer.py` / `build_portable.py` 默认以 `--add-data ...;seed/components` 打进 `FlexColorReborn`（可用 `--no-bundle-ai` 显式关闭），`tools/build_macos.py` 提供 `--bundle-ai` 同等开关。`fcr/desktop.py::prepare_data_root` 首次启动将内置组件与 active 指针原子释放到数据目录 `components/`（不覆盖用户已更新的更高版本；指针损坏或目录缺失时回退内置版本）。安装包保留原有自动更新线程与手动检查，更新失败继续保留当前（内置）版本；界面许可说明与八语言词条同步更新为「随安装包内置、可离线使用」。保持经典 FlexColor / Windows 7 老电脑界面、八语言界面与既有 3F 去色罩、Cineon 密度域、HSL / 特效 / 修复 / 史册 / 裁剪能力不变。Windows 版本 **`4.8.9.1.15`**，macOS 版本 **`4.8.13.14`**；Windows 与 macOS 双架构产物均由最新提交构建并随 GitHub Release **`v4.8.13.14`** 发布。

验证：`pytest tests -q` **160 passed, 2 skipped, 26 subtests passed**（`tests/test_ai_dust_v481313.py` 共 17 tests，新增内置组件首次释放 / 旧指针升级 / 保留更高版本 / 损坏回退 / 拒绝越界指针目录用例）；`tools/ui_smoke.py` **87 / 87 通过**、无未捕获 JS 异常，AI 面板许可文案与版本 `4.8.9.1.15` 同步；`node --check` 与 `compileall` 通过。真实离线 E2E：静默安装后以全新数据目录启动**安装版、单文件便携版、文件夹便携版**三种形态，均自动释放内置组件（269 个文件）并报告已安装 `pureneg-cbcc9fc825ba-v1` / DirectML / ONNX，在 `FCR_PURENEG_AUTO_UPDATE=0` 离线条件下调用 `/api/dust/ai/detect` 均成功修复演示 3F **51 处 / 32,386 像素**；卸载后安装目录与 HKCU 卸载项清理干净。发布产物：Windows 安装包 / 单文件便携版 / 文件夹便携版 ZIP、macOS arm64 / x64 `.dmg` 与 `.zip`、源码包 `FlexColor-Reborn-v4.8.13.14-Source.zip`，以及 `SHA256SUMS.txt`、`SHA256SUMS_macOS_arm64.txt`、`SHA256SUMS_macOS_x64.txt`（均位于 GitHub Release `v4.8.13.14`）。

### macOS 4.8.13.11 / Windows 4.8.9.1.12 发布记录（历史）

日期 2026-12-22（UTC+8）。**全面 Bug 修复版**：保持经典 FlexColor / Windows 7 老电脑界面、8 语言界面与既有 3F 去色罩、密度域引擎、HSL / 特效 / 修复 / 史册 / 裁剪能力不变，集中修复显影与裁剪防抖竞态、虚拟副本批量操作恢复、历史重做分支、灰度图特效维度、API 数值校验、JPEG 批量位深汇总、TIFF 禁止另存 3F、14-bit Highlight 越界与密度操作连点队列等问题；Windows 版 **`4.8.9.1.12`** / macOS 版 **`4.8.13.11`**，GitHub Release **`v4.8.13.11`**。

验证：`pytest tests -q` **143 passed, 2 skipped, 26 subtests passed**；`tools/ui_smoke.py` **86 / 86 通过**、无未捕获 JS 异常；`node --check fcr/web/app.js` 与 `python -m compileall -q fcr tests` 通过；Windows 安装版、单文件便携版、文件夹便携版均验证版本、接口、导出与静默安装卸载；macOS arm64 / x64 由 `Build macOS` 工作流完成单测、构建、ad-hoc 签名、无头冒烟与 Info.plist 版本校验后随同一 Release 发布。

构建产物：

| 产物 | 平台 / 架构 | 说明 |
| --- | --- | --- |
| `FlexColor_Reborn_Setup_v4.8.9.1.12.exe` | Windows x64 | 本地安装向导（自带 Python 运行时）；校验值见 Release `SHA256SUMS.txt` |
| `FlexColor_Reborn_Portable_v4.8.9.1.12.exe` / `.zip` | Windows x64 | 绿色便携版（单文件 / 文件夹）；校验值见 Release `SHA256SUMS.txt` |
| `FlexColor_Reborn_v4.8.13.11_macOS_arm64.dmg` / `.zip` | macOS Apple Silicon | Build macOS 构建，ad-hoc 签名，最低 macOS 11.0；校验值见 `SHA256SUMS_macOS_arm64.txt` |
| `FlexColor_Reborn_v4.8.13.11_macOS_x64.dmg` / `.zip` | macOS Intel | Build macOS 构建，ad-hoc 签名，最低 macOS 11.0；校验值见 `SHA256SUMS_macOS_x64.txt` |
| `FlexColor-Reborn-v4.8.13.11-Source.zip` | 源码 | 由 tag `v4.8.13.11` 对应提交归档；校验值见 Release `SHA256SUMS.txt` |

### macOS 4.8.13.9 / Windows 4.8.9.1.10 发布记录（历史）

日期 2026-12-22（UTC+8）。**放大后直接拖动平移 · 3F 能力路线调研**：按「保留原版哈苏 FlexColor 4.8 / Windows 7 经典老电脑外观，只现代化使用逻辑」的约定，调整画布缩放 / 平移手势；同时围绕 3F 去色罩与调整主线，参考 Adobe Camera Raw / Photoshop、像素蛋糕公开文档与 GitHub darktable / RawTherapee / ART / NegPy 公开资料，整理下一阶段能力清单。Windows 版递增至 **`4.8.9.1.10`**、macOS 版递增至 **`4.8.13.9`**。

- **放大后直接拖动平移**：适应窗口时左键拖动仍是框选放大；放大到超出视口后左键直接拖动平移画面（不需要按空格或中键），光标在可平移时显示抓取手形、拖动中显示握住手形。
- **Shift + 拖动框选放大**：可平移状态下按住 `Shift` 拖动仍显示选区并继续放大；空格 / 中键平移、滚轮以指针为锚点缩放、双击切换适应 / 100%、`Esc` 取消全部保留。修复 / 裁剪工具、灰点吸管与灰点标记、分屏手柄、对比条和控件不被抢占。
- **多语言**：缩放 tooltip 更新为新手势说明并同步 zh-TW / en / ja / ar / fr / ru / es；`i18n-data.js` 为 7 个目标语言 × 1212 条 strings + 13 blocks，无结构警告。
- **3F 能力路线调研**：新增 [`docs/3F_CAPABILITY_ROADMAP.md`](docs/3F_CAPABILITY_ROADMAP.md)，建议优先加入溢出 / 阴影预警与片基自动采样、局部蒙版调整、密度域印相曲线、完整调整栈选择性复制 / 粘贴 / 同卷同步；后续评估 HSL、目标调整与自动裁黑边。

验证：Windows 11 本机 `pytest tests` **124 passed, 2 skipped, 18 subtests passed**；真实浏览器 UI 冒烟 **85 / 85 通过**；五大功能浏览器检查 **31 passed, 0 failed**；八语言漏译检查 **0 处**；`node --check app.js / i18n.js / i18n-data.js` 通过。`assets/screenshots/` 共 **37 张**：34 张 `4.8.9.1.10` 当前界面 / 功能截图（已遮盖个人路径） + 3 张安装 / 卸载向导截图。

构建产物：

| 产物 | 平台 / 架构 | 说明 |
| --- | --- | --- |
| `FlexColor_Reborn_Setup_v4.8.9.1.10.exe` | Windows x64 | 本地安装向导（自带 Python 运行时），52,399,104 B，SHA-256 `3c39dd6f956a882366a80c601b662c4be93d437abf1a2602cd70ea5a35294a23` |
| `FlexColor_Reborn_Portable_v4.8.9.1.10.exe` / `.zip` | Windows x64 | 绿色便携版（单文件 52,221,313 B，SHA-256 `30ec3b14d2d4d7837678042770f4697582e1ecaae235a5f26e50d1fec7a87e49` / ZIP 52,158,580 B，SHA-256 `9bda92618a8324afe9a0f68a67fc99ae76db56d58f78bb0fd84eea7af48344a4`，125 条目） |
| `FlexColor_Reborn_v4.8.13.9_macOS_arm64.dmg` / `.zip` | macOS Apple Silicon | 本地未构建，ad-hoc 签名，最低 macOS 11.0 |
| `FlexColor_Reborn_v4.8.13.9_macOS_x64.dmg` / `.zip` | macOS Intel | 本地未构建，ad-hoc 签名，最低 macOS 11.0 |
| `FlexColor-Reborn-v4.8.13.9-Source.zip` | 源码 | 本地未打包 |

### macOS 4.8.13.8 / Windows 4.8.9.1.9 发布记录（历史）

日期 2026-12-22（UTC+8）。**Photoshop 风格五大功能 · i18n 收口 · 稳定性修复**：按「保留原版哈苏 FlexColor 4.8 / Windows 7 经典老电脑外观，只现代化使用逻辑」的约定，在本地完成五项新功能与收尾；Windows 版递增至 **`4.8.9.1.9`**、macOS 版递增至 **`4.8.13.8`**。本轮按要求不推送 GitHub、不创建 Release；Windows 安装包 / 便携版已在本地重新构建并验收，macOS 产物待下次发布时由 `Build macOS` 工作流构建。

- **修复画笔 / 仿制图章**：新增 `fcr/retouch.py`，支持内容感知环带匹配 + 羽化融合修复、固定偏移仿制图章、笔刷大小 / 不透明度、撤销最后一笔与清空；前端「修复」标签页在画布提供笔刷圆环与取样点叠加层，修复笔划随 `FlexEdit` 持久化。
- **History 历史面板与命名快照**：新增每张最多 30 步历史（撤销 / 重做 / 跳转）、每张最多 30 个命名快照（保存 / 应用 / 删除）与虚拟副本（`root_id~vcN`，共享源文件、独立设置与历史）；胶片条显示「副本 N」角标。
- **真实裁剪、拉直与透视校正**：新增 `fcr/geometry.py`，支持旋转拉直（自动缩边不露黑角 + 约 3 px 安全边距）、梯形垂直 / 水平透视、画布内拖动裁剪框与重置，实时计算输出像素尺寸。
- **Export As 预览与预计文件大小**：新增 `/api/export/preview`、`/api/export/estimate`，输出页显示成片预览和按格式 / 位深 / 质量 / 尺寸估算的大小；批量导出弹窗显示总大小估算。
- **非破坏调整栈 / 同卷参数继承**：新增 `fcr/edits.py`（`FlexEdit` 元数据与统一 `apply_all`）和 `fcr/rolls.py`（`out/roll_presets.json` 同卷参数）；预览、实时预览、缩略图、批量自动校正与导出主路径全部接入统一调整栈；图库持久化保留历史 / 快照 / 虚拟副本，保存节流并做定时尾写。
- **多语言收口**：「修复 / 史册 / 裁剪 / 输出」新面板与动态 toast 全部同步 8 语言（`i18n-data.js` 7 个目标语言 × 1211 条 strings + 13 blocks）；修复模板占位符递归翻译空白裁剪、相邻占位符歧义、空列表中文残留与法语导出按钮截断；八语言面板漏译检查 0 处。
- **稳定性修复**：旋转 / 透视双三次核采样防边缘过冲；仿制图章逐像素固定偏移 donor 与 valid 掩码，取消整块夹取漂移；镜像 + 裁剪时原片对比错位（cache key 纳入 Mirror 并先镜像再套几何）；修复 / 裁剪工具与框选放大误触互斥；虚拟副本重开按 `library_id` 恢复。

验证：Windows 11 本机 `pytest tests` **124 passed, 2 skipped, 18 subtests passed**；真实浏览器 UI 冒烟 **83 / 83 通过**；五大功能浏览器检查 **31 passed, 0 failed**；八语言新功能面板检查 **0 处漏译**；`node --check app.js / i18n.js` 通过。`assets/screenshots/` 共 **37 张**：34 张 `4.8.9.1.9` 当前界面 / 新功能截图（新增 `25_crop_angle.png` 至 `34_crop_dark.png`） + 3 张安装 / 卸载向导截图。Windows 4.8.9.1.9 安装包 / 便携版已重新构建并验收，详见下方产物表。macOS `4.8.13.8` 仅同步源码版本元数据，本轮未触发构建、未推送。

构建产物：

| 产物 | 平台 / 架构 | 说明 |
| --- | --- | --- |
| `FlexColor_Reborn_Setup_v4.8.9.1.9.exe` | Windows x64 | 本地安装向导（自带 Python 运行时），52,392,448 B，SHA-256 `206dea2220f45ba6dd1745ab88594c8e047155b3276fe9390116ce6eff4c4ad4` |
| `FlexColor_Reborn_Portable_v4.8.9.1.9.exe` / `.zip` | Windows x64 | 绿色便携版（单文件 52,220,008 B，SHA-256 `853ec9b7ed6f753c82b8570aef7439a260ebe0e220ecfc3c79d91bb005e3055c` / ZIP 52,155,788 B，SHA-256 `650d2c9a6b52b2e805c6e62581e10238f6443f900c1fe2cae989443e0ab36a8a`） |
| `FlexColor_Reborn_v4.8.13.8_macOS_arm64.dmg` / `.zip` | macOS Apple Silicon | 本地未构建，ad-hoc 签名，最低 macOS 11.0 |
| `FlexColor_Reborn_v4.8.13.8_macOS_x64.dmg` / `.zip` | macOS Intel | 本地未构建，ad-hoc 签名，最低 macOS 11.0 |
| `FlexColor-Reborn-v4.8.13.8-Source.zip` | 源码 | 本地未打包 |

### macOS 4.8.13.7 / Windows 4.8.9.1.8 发布记录（历史）

日期 2026-12-22（UTC+8）。**画布直接框选缩放版**：按「保留原版哈苏 FlexColor 4.8 / Windows 7 经典老电脑外观，只现代化使用逻辑」的约定，把缩放从右键菜单 / 按钮升级为直接画布手势。Windows 版递增至 **`4.8.9.1.8`**、macOS 版递增至 **`4.8.13.7`**；本轮按要求不推送 GitHub、不创建 Release，Windows 安装包 / 便携版已在本地重新构建并验证，macOS 产物待下次发布时由 `Build macOS` 工作流构建。

- **画布左键框选放大**：在照片上按住左键拖出选区，实时显示选区框与目标倍率；松开后自动放大到该区域并尽量使其居中；小于 6 px 的误触忽略，`Esc` 可取消。不会抢占灰点取样 / 灰点标记拖动、分屏分割线、对比条按钮与右键菜单。
- **滚轮以指针为锚点缩放**：预览区滚轮缩放，保持指针下的画面点不漂移，范围 5%–600%；从适应窗口缩小方向保持适应，放大后反向滚轮回到适应窗口。
- **空格 / 中键平移与双击**：放大后按住空格拖动（或鼠标中键拖动）平移画面，松开恢复十字光标；画布双击在适应窗口与 100% 之间切换。
- **测试与多语言**：`tools/ui_smoke.py` 由 715 项增至 **83 项**（框选选区与倍率、松开放大居中、空格拖动平移、滚轮锚点缩放并回到适应、双击切换），`tests/test_library_modern.py` 扩展静态契约；八语言词典同步新增缩放提示（7 个目标语言 × 1005 条 strings + 13 blocks）。
- **截图**：`assets/screenshots/` 新增 `23_zoom_marquee.png`、`24_zoom_box_result.png`。

验证：Windows 11 本机 `pytest tests` **110 passed, 2 skipped**（112 项）；真实浏览器 UI 冒烟 **83 / 83 通过**（24 张当前 `4.8.9.1.8` 界面截图；连同 3 张安装 / 卸载向导截图共 27 张）；`node --check` 通过前端脚本；无头 Edge 八语言 E2E 输出 `E2E OK`。Windows 安装版、单文件便携版、文件夹便携版 E2E 均返回版本 `4.8.9.1.8`，验证缩放资源、图库标记、单张 / 批量导出与原始预览，静默卸载清理目录与注册表。macOS `4.8.13.7` 仅同步源码版本元数据，本轮未触发构建、未推送。

构建产物：

| 产物 | 平台 / 架构 | 说明 |
| --- | --- | --- |
| `FlexColor_Reborn_Setup_v4.8.9.1.8.exe` | Windows x64 | 本地安装向导（自带 Python 运行时），52,285,952 B |
| `FlexColor_Reborn_Portable_v4.8.9.1.8.exe` / `.zip` | Windows x64 | 绿色便携版（单文件 52,119,499 B / ZIP 52,050,714 B） |
| `FlexColor_Reborn_v4.8.13.7_macOS_arm64.dmg` / `.zip` | macOS Apple Silicon | 待下次发布构建，ad-hoc 签名，最低 macOS 11.0 |
| `FlexColor_Reborn_v4.8.13.7_macOS_x64.dmg` / `.zip` | macOS Intel | 待下次发布构建，ad-hoc 签名，最低 macOS 11.0 |
| `FlexColor-Reborn-v4.8.13.7-Source.zip` | 源码 | 待下次发布打包 |

### macOS 4.8.13.6 / Windows 4.8.9.1.7 发布记录（历史）

日期 2026-12-22（UTC+8）。**前后对比 · Camera Raw 风格右键菜单 · 像素蛋糕式胶片条版**：在保持原版哈苏 FlexColor 4.8 / Windows 7 经典老电脑外观与既有操作逻辑不变的前提下，补齐三项现代化工作流功能。调研参考了 GitHub `sneas/img-comparison-slider`（885 stars）的前后对比交互、Adobe Camera Raw 预览区与 Filmstrip 右键菜单、像素蛋糕帮助中心底部缩略图区以及 Lightroom Classic Filmstrip 的工作流；本项目未引入上述项目的代码或素材，全部以零依赖原生 JS / CSS 按经典 Win7 控件样式自行实现。Windows 版递增至 **`4.8.9.1.7`**、macOS 版递增至 **`4.8.13.6`**，GitHub Release 标签 **`v4.8.13.6`**。

- **调色前后对比**：画布顶部新增三段对比条「原片 / 分屏 / 成片」，左栏在既有「查看原片 / 分屏对比」之间即时切换；「查看」菜单同步新增「查看原片」「分屏对比」。原片由 `/api/raw_preview.jpg` 提供未经过任何校正的预览，分屏视图左原片右成片；按住 `\` 临时切到原片全幅、松开恢复此前模式。对比只改变预览，不改动任何调色参数或图库数据。
- **Camera Raw 风格右键菜单**：画布右键弹出经典 Win7 菜单——适应窗口、实际像素 100%、放大 / 缩小；查看原片、分屏对比、查看成片；自动色阶 / 自动去色罩、重置为原设置；导出当前照片、另存为 3F；0–5 星、留用 / 排除旗标、五色色标与清除；在资源管理器中显示、复制文件路径。缩略图右键提供打开、批量导出、同样的一套星级 / 旗标 / 色标、定位文件、复制路径与从图库移除（不删除源文件）。菜单自动贴合窗口边界，关闭/缩放/滚动/失焦自动收起。
- **像素蛋糕式胶片条**：底部缩略图升级为卡片——五星星级（可直接点击设置）、留用 / 排除旗标、五色色标圆点、已调整徽标与已导出徽标；工具栏新增「全部 / 已调整 / 留用 / 已导出」筛选、「图库顺序 / 文件名 / 星级优先 / 已调整优先」排序与左右滚动按钮；快捷键 `P` 留用、`X` 排除、`U` 清除旗标、`0–5` 星级、`6–9` 色标（`6` 清除）、`\` 按住看原片。
- **图库标记与导出联动**：`library.json` 条目新增并持久化 `rating`、`flag`、`color_label`、`exported`（schema 仍为 1，旧图库无缝读取）；新增 `POST /api/library/mark` 写入标记并做严格校验（星级必须是 0–5 整数，旗标/色标限定枚举，非法值返回 400，未知条目 404）；单张导出与批量导出成功后自动把对应条目置为 `exported=true`。
- **八语言与 RTL 同步**：`build_catalog.py` 新增约 75 条菜单、对比、胶片条与快捷键文案的 zh-TW / en / ja / ar / fr / ru / es 人工翻译并重建 `i18n-data.js`；阿拉伯语 RTL 下菜单位置、胶片条与对比控件镜像适配；右键菜单固定宽度并增加 `title`、长标签省略与 `∅` 清除按钮，修复法语/阿语长文案溢出与控件重叠。
- **测试**：`tests/test_library_modern.py` 扩展静态契约 token 并新增 `test_07_library_marks_exported_and_reveal_select`（初始字段、标记写入/持久化/清除归一化、6/-1/2.5/True 等非法值 400、未知 id 404、导出后 `exported=True`、`/api/reveal` `select_file=true` 调系统资源管理器定位）；`tools/ui_smoke.py` 新增前后对比、右键菜单、胶片条筛选/排序/标记与批量导出已导出徽标等检查。

GitHub Release 标签 **`v4.8.13.6`**，同一 Release 提供 Windows `4.8.9.1.7` 与 macOS `4.8.13.6` 产物；`fcr.__version__` 按运行平台返回对应版本，界面页脚 / 关于框、CLI、API、`pyproject.toml`（动态版本）、安装向导版本资源与 macOS `Info.plist`、产物文件名全部一致。

构建产物：

| 产物 | 平台 / 架构 | 说明 |
| --- | --- | --- |
| `FlexColor_Reborn_Setup_v4.8.9.1.7.exe` | Windows x64 | 本地安装向导（自带 Python 运行时） |
| `FlexColor_Reborn_Portable_v4.8.9.1.7.exe` / `.zip` | Windows x64 | 绿色便携版（单文件 / 文件夹） |
| `FlexColor_Reborn_v4.8.13.6_macOS_arm64.dmg` / `.zip` | macOS Apple Silicon | `FlexColor Reborn.app`，ad-hoc 签名，最低 macOS 11.0 |
| `FlexColor_Reborn_v4.8.13.6_macOS_x64.dmg` / `.zip` | macOS Intel | `FlexColor Reborn.app`，ad-hoc 签名，最低 macOS 11.0 |
| `FlexColor-Reborn-v4.8.13.6-Source.zip` | 源码 | git 跟踪文件打包 |
| `SHA256SUMS.txt` | — | 全部 Release 附件的 SHA-256（LF 行尾） |

验证：Windows 11 本机 `pytest tests` **110 passed, 2 skipped**（112 项，含新增图库标记/已导出/资源管理器定位测试）；真实浏览器 UI 冒烟 `tools/ui_smoke.py` **79 / 79 通过**（22 张 `4.8.9.1.7` 当前界面截图，覆盖前后对比、画布右键菜单、胶片条标记/筛选与批量导出已导出徽标；另保留 3 张安装/卸载向导截图，共 25 张）；`node --check` 通过三个前端脚本；无头 Edge 八语言 E2E 输出 `E2E OK`，1600 / 1360 宽度下俄语/阿语/法语胶片栏与右键菜单布局检查无溢出。Windows 安装版与单文件便携版实测版本 `4.8.9.1.7`、新功能与静默卸载，macOS arm64 / x64 由 `Build macOS` 工作流构建、签名与冒烟，Release 全部附件实际下载校验 SHA-256、ZIP 结构与下载链接。

### macOS 4.8.13.5 / Windows 4.8.9.1.6 发布记录（历史）

日期 2026-12-22（UTC+8）。**16-bit PNG 无损导出补全版**：指出 PNG 导出此前也只支持 8-bit 后，补上真正的 16-bit PNG 写出路径。PNG 规范只定义 8 / 16-bit 每通道（没有原生 10-bit）；Pillow 又不能直接写 16-bit RGB PNG，因此新增零依赖 `fcr/pngio.py`，按 PNG 规范写出大端 16-bit RGB / 灰度样本（IHDR `bit_depth=16`、`color_type=2/0`）、sRGB ICC（iCCP）、DPI（pHYs）与流式分块 IDAT。单张、批量与 CLI 导出均可在 PNG 下选择 8 / 16-bit；16-bit 与 TIFF 16-bit 一样由 14-bit 成片左移 2 位并复制高 2 位，文件明显大于 8-bit。JPEG 仍固定 8-bit，界面提示改选 TIFF 或 PNG；PNG 16-bit 实测 2244×1683 演示片约 17.90 MB（8-bit 约 4.75 MB）。八语言词典同步新增导出文案（941 条 × 7 语言），帮助第八节同步说明 TIFF / PNG 16-bit。

GitHub Release 标签 **`v4.8.13.5`**，同一 Release 提供 Windows `4.8.9.1.6` 与 macOS `4.8.13.5` 产物；`fcr.__version__` 按运行平台返回对应版本，界面页脚 / 关于框、CLI、API、`pyproject.toml`（动态版本）、安装向导版本资源与 macOS `Info.plist`、产物文件名全部一致。

构建产物：

| 产物 | 平台 / 架构 | 说明 |
| --- | --- | --- |
| `FlexColor_Reborn_Setup_v4.8.9.1.6.exe` | Windows x64 | 本地安装向导（自带 Python 运行时） |
| `FlexColor_Reborn_Portable_v4.8.9.1.6.exe` / `.zip` | Windows x64 | 绿色便携版（单文件 / 文件夹） |
| `FlexColor_Reborn_v4.8.13.5_macOS_arm64.dmg` / `.zip` | macOS Apple Silicon | `FlexColor Reborn.app`，ad-hoc 签名，最低 macOS 11.0 |
| `FlexColor_Reborn_v4.8.13.5_macOS_x64.dmg` / `.zip` | macOS Intel | `FlexColor Reborn.app`，ad-hoc 签名，最低 macOS 11.0 |
| `FlexColor-Reborn-v4.8.13.5-Source.zip` | 源码 | git 跟踪文件打包 |
| `SHA256SUMS.txt` | — | 全部 Release 附件的 SHA-256（LF 行尾） |

验证：Windows 11 本机 `pytest tests` **109 passed, 2 skipped**（新增 `tests/test_png16.py` 字节级回读、ICC/DPI、CRC、无效形状测试与 `test_web.py` PNG 16-bit RGB / 灰度 API 测试）；真实浏览器 UI 冒烟 `tools/ui_smoke.py` **69 / 69 通过**（19 张 `4.8.9.1.6` 当前截图，新增「批量导出 PNG 支持 16-bit，切回 JPEG 自动回到 8-bit」检查）；CLI 实测 8-bit 4.75 MB → 16-bit 17.90 MB 且 IHDR 位深 16；`node --check` 通过三个前端脚本；无头 Edge 八语言 E2E 输出 `E2E OK`。Windows 安装版与单文件便携版实测版本 `4.8.9.1.6`、导出 PNG 16-bit 校验 `bit_depth=16 / color_type=2`、静默卸载干净；macOS arm64 / x64 由 `Build macOS` 工作流构建、签名、冒烟，Release 全部附件实际下载校验 SHA-256、ZIP 结构与下载链接。

### macOS 4.8.13.4 / Windows 4.8.9.1.5 发布记录（历史）

日期 2026-12-22（UTC+8）。**灰点连续拖动实时预览去色罩版**：在保留原版 FlexColor / Windows 7 经典外观、8 种界面语言与既有操作逻辑的前提下，改进「去色罩 → 吸取灰点」交互：点击或按住画面拖动灰点即可连续移动取样位置，松开后仍保持灰点取样模式，可继续点击或拖动其他位置反复测试去色罩效果，按 `Esc` 或再次点击「吸取灰点」才退出；黄色十字灰点标记本身也可直接按住拖动。拖动时采用半分辨率实时预览（约 85–90 ms/次，前端 latest-wins 串行队列只保留最新坐标），跳过直方图/图库落盘；松开后自动回到全分辨率并保存最终灰点。拖到过暗/高光溢出区域时原位灰点不被污染并在原位恢复；按 `Esc` 取消拖动并恢复拖动前灰点。同步补充 8 语言界面词典（930 条 × 7 语言）与帮助文案。

GitHub Release 标签 **`v4.8.13.4`**，同一 Release 提供 Windows `4.8.9.1.5` 与 macOS `4.8.13.4` 产物；`fcr.__version__` 按运行平台返回对应版本，界面页脚 / 关于框、CLI、API、`pyproject.toml`（动态版本）、安装向导版本资源与 macOS `Info.plist`、产物文件名全部一致。

构建产物：

| 产物 | 平台 / 架构 | 说明 |
| --- | --- | --- |
| `FlexColor_Reborn_Setup_v4.8.9.1.6.exe` | Windows x64 | 本地安装向导（自带 Python 运行时） |
| `FlexColor_Reborn_Portable_v4.8.9.1.5.exe` / `.zip` | Windows x64 | 绿色便携版（单文件 / 文件夹） |
| `FlexColor_Reborn_v4.8.13.4_macOS_arm64.dmg` / `.zip` | macOS Apple Silicon | `FlexColor Reborn.app`，ad-hoc 签名，最低 macOS 11.0 |
| `FlexColor_Reborn_v4.8.13.4_macOS_x64.dmg` / `.zip` | macOS Intel | `FlexColor Reborn.app`，ad-hoc 签名，最低 macOS 11.0 |
| `FlexColor-Reborn-v4.8.13.4-Source.zip` | 源码 | git 跟踪文件打包 |
| `SHA256SUMS.txt` | — | 全部 Release 附件的 SHA-256（LF 行尾） |

验证：Windows 11 本机 `pytest tests` **106 passed, 2 skipped**（含灰点半分辨率实时预览用例）；真实浏览器 UI 冒烟 `tools/ui_smoke.py` **68 / 68 通过**（19 张 `4.8.9.1.5` 当前截图，含按住拖动灰点半分辨率预览、松开回全分辨率并保持取样模式、退出取样模式后直接拖动十字标记三项检查）；真实鼠标 CDP 拖动 E2E 验证 `Esc` 取消恢复、过暗区域原位保护与无未捕获 JS 异常；`node --check` 通过三个前端脚本；无头 Edge 八语言 E2E 输出 `E2E OK`；新增灰点拖动中文文案已同步 8 语言词典。Windows 安装版、便携单文件实测版本 `4.8.9.1.5` 与灰点交互、静默卸载干净；macOS arm64 / x64 由 `Build macOS` 工作流构建、签名、冒烟，Release 全部附件实际下载校验 SHA-256、ZIP 结构与下载链接。

### macOS 4.8.13.2 / Windows 4.8.9.1.3 发布记录（历史）

日期 2026-12-21（UTC+8）。**macOS 兼容性与发布校验修复版**：macOS 版本号递增至 **4.8.13.2**（仍为哈苏官方 macOS 最终版 4.8.13 + 追加一位），Windows 版保持 **4.8.9.1.3**。本版修复第三方复审发现的两个问题：

- **最低系统版本冲突（P1）**：v4.8.13.1 的 `Info.plist` 声明 macOS 11.0，但 CI 在较新 macOS runner 上默认选到了 `macosx_14_0_*` 的 NumPy 2.5.5 wheel（13 个扩展最低要求 macOS 14.0）。现工作流按架构强制安装 `macosx_11_0_arm64` / `macosx_10_13_x86_64` wheel，并在 `tools/build_macos.py` 中加入全包 Mach-O 最低系统版本校验，构建时若发现任何二进制高于 `MIN_MACOS=11.0` 即失败。
- **`SHA256SUMS.txt` 行尾（P2）**：新增 `tools/make_checksums.py`，显式写入 UTF-8 + LF，确保 Linux / macOS 可直接 `sha256sum -c`；macOS 构建脚本的每架构校验和文件同样显式使用 LF。

GitHub Release 标签 **`v4.8.13.2`**，同一 Release 继续提供 Windows `4.8.9.1.3`（沿用已验收产物）与 macOS `4.8.13.2` 产物；`fcr.__version__` 按运行平台返回对应版本，界面页脚 / 关于框、CLI、API、`pyproject.toml`（动态版本）与 macOS `Info.plist`、安装包文件名全部一致。

构建产物：

| 产物 | 平台 / 架构 | 说明 |
| --- | --- | --- |
| `FlexColor_Reborn_Setup_v4.8.9.1.3.exe` | Windows x64 | 本地安装向导（自带 Python 运行时，沿用 v4.8.13.1 验收产物） |
| `FlexColor_Reborn_Portable_v4.8.9.1.3.exe` / `.zip` | Windows x64 | 绿色便携版（单文件 / 文件夹，沿用 v4.8.13.1 验收产物） |
| `FlexColor_Reborn_v4.8.13.2_macOS_arm64.dmg` / `.zip` | macOS Apple Silicon | `FlexColor Reborn.app`，ad-hoc 签名，最低 macOS 11.0 |
| `FlexColor_Reborn_v4.8.13.2_macOS_x64.dmg` / `.zip` | macOS Intel | `FlexColor Reborn.app`，ad-hoc 签名，最低 macOS 11.0 |
| `FlexColor-Reborn-v4.8.13.2-Source.zip` | 源码 | git 跟踪文件打包 |
| `SHA256SUMS.txt` | — | 全部 Release 附件的 SHA-256（LF 行尾） |

验证：Windows 11 本机单元测试与静态契约检查通过；macOS arm64 / x64 由 `Build macOS` 工作流构建、签名、冒烟（`/api/state` 与 `Info.plist` 版本 `4.8.13.2`，并断言全包 Mach-O 最低版本 ≤ 11.0）；Release 全部附件实际下载校验 SHA-256、ZIP 结构与下载链接。完整校验和见 Release 的 `SHA256SUMS.txt`。

### macOS 4.8.13.1 / Windows 4.8.9.1.3 发布记录（历史）

日期 2026-12-21（UTC+8）。**分平台版本号同步**：Windows 沿用哈苏官方 Windows 最终版 FlexColor 4.8.9.1 追加一位为 `4.8.9.1.3`；macOS 沿用哈苏官方 macOS 最终版 FlexColor 4.8.13 追加一位为 `4.8.13.1`。GitHub Release 标签 `v4.8.13.1`。该版本的 macOS 包存在最低系统版本声明冲突（`Info.plist` 写 11.0，实际 NumPy 扩展要求 14.0）以及合并校验和 CRLF 行尾问题，已由 **macOS 4.8.13.2 / Release v4.8.13.2** 修复并取代；历史附件保持原样。

### v4.8.9.1.3 发布记录（历史）

> 历史记录：该 Release 的 macOS 产物当时跟随 Windows 使用 `4.8.9.1.3`，现已由 macOS `4.8.13.1` / `4.8.13.2` 取代。

应用版本 **4.8.9.1.3**，公开 Release 标签 **`v4.8.9.1.3`**，日期 2026-12-21（UTC+8）。**统一版本号发布**：本地应用（界面 / CLI / API）、Windows 安装包与便携版、macOS 应用包、文档及 Release 标签全部统一为 `4.8.9.1.3` / `v4.8.9.1.3`，不再使用独立的 `1.4.x` 内部版本号。功能与 v4.8.9.1.2（原应用号 1.4.4）一致：包含 macOS（Apple Silicon + Intel）本地安装版、跨平台桌面壳、原生对话框、系统主题读取、⌘ 快捷键、灰点吸管，以及同毫秒保存多卷 ID 冲突修复；显影、密度域、图库与导出算法未改动。Windows PE / .NET 的 4 段定长数值字段（`filevers` / `prodvers` / `AssemblyVersion`）固定为 `4.8.9.1`，字符串版本（`FileVersion` / `ProductVersion` / `InformationalVersion` / `DisplayVersion`）与界面均显示完整 `4.8.9.1.3`。

构建产物：

| 产物 | 平台 / 架构 | 说明 |
| --- | --- | --- |
| `FlexColor_Reborn_Setup_v4.8.9.1.3.exe` | Windows x64 | 本地安装向导（自带 Python 运行时） |
| `FlexColor_Reborn_Portable_v4.8.9.1.3.exe` / `.zip` | Windows x64 | 绿色便携版（单文件 / 文件夹） |
| `FlexColor_Reborn_v4.8.9.1.3_macOS_arm64.dmg` / `.zip` | macOS Apple Silicon | `FlexColor Reborn.app`，ad-hoc 签名 |
| `FlexColor_Reborn_v4.8.9.1.3_macOS_x64.dmg` / `.zip` | macOS Intel | `FlexColor Reborn.app`，ad-hoc 签名 |
| `FlexColor-Reborn-v4.8.9.1.3-Source.zip` | 源码 | git 跟踪文件打包 |
| `SHA256SUMS.txt` | — | 全部 Release 附件的 SHA-256 |

验证：Windows 11 本机单元测试运行 **103 项：101 通过、2 跳过**（其中 POSIX 文件锁 1 项在 macOS/Linux 上会执行；含 `tests/test_macos.py` 115 项：macOS 数据目录、浏览器探测与 `.app` 解析、`--app` 启动参数与回退默认浏览器、示例释放不覆盖、POSIX 文件锁（macOS/Linux 上执行）、`osascript` 多选文件/文件夹/取消、`defaults read -g AppleInterfaceStyle` 深浅色与超时、前端 ⌘ 快捷键静态契约、构建脚本/CI 静态检查）；Windows 安装 / 卸载 / 便携版实际验收与 macOS arm64 / x64 的构建、签名、冒烟及产物校验均由本地与 `Build macOS` GitHub Actions 工作流执行，完整校验和见 Release 的 `SHA256SUMS.txt`。

### v1.4.2 发布记录

| 产物 | 大小（字节） | SHA-256 |
| --- | ---: | --- |
| `FlexColor_Reborn_Setup_v1.4.2.exe` | 51,916,800 | `c979d9346510b867350fbd89790cdc2be24cfc8b520fe0673d76629244af5fa3` |
| `FlexColor_Reborn_Portable_v1.4.2.exe` | 51,784,687 | `708e829f7da70ec75ec2db044546d20e9edb7cf781f7204256a6426f6430c38b` |
| `FlexColor_Reborn_Portable_v1.4.2.zip` | 51,688,495 | `e82a8d53c21a2889ce53480d6357d9d7ee5920095237829744251ecdf7d6c1ee` |
| `FlexColor-Reborn-v4.8.9.1.1-Source.zip` | 见 Release 资产表 | 见 `SHA256SUMS.txt` |

v1.4.x 时期的旧构建与旧 Release 已按“GitHub 仅保留三个版本、CHANGELOG 仅保留三个版本”的要求清理；v1.4.2 的主题、原生导入对话框层级修复等能力均已并入当前版本，完整变更见 `CHANGELOG.md`。

验证记录（2026-12-21，v1.4.2 最终产物）：全量单元测试 **83 / 83 通过**（新增三态主题 API / 非法模式拒绝 / 重启持久化测试，经典主题静态契约与深色变量/主题入口契约同步）；真实浏览器界面冒烟 **63 / 63 通过**（**18 张**界面截图，新增深色工作台、深色查看菜单、深色导入弹窗，并覆盖经典浅色默认、三态循环切换、深色计算样式与画布底色、自适应解析、菜单切回浅色、版本 `v1.4.2`、无未捕获 JS 异常）；E2E 安装/卸载/便携版验收 静默安装 rc=0、注册表 DisplayName=`FlexColor Reborn 1.4.2` / DisplayVersion=`1.4.2`；真实 Edge `--app` 主窗口（`FlexColor Reborn · 3F 显影工作台`）下原生多选文件对话框（`导入照片（可多选）`）与文件夹对话框（`浏览文件夹`）均验证：`GW_OWNER` 为主窗口、扩展样式 `0x10181`（`WS_EX_TOOLWINDOW=True`、`WS_EX_APPWINDOW=False`）、临时置顶后恢复非置顶且保持前台、窗口可见，取消返回 `cancelled:true`；三态主题 API 验证 `light/dark/auto` 切换、非法 `blue` 返回 400、`library.json` 持久化与重启恢复 `theme=dark`、恢复浅色；清空演示图库后文件夹导入 2 张 16-bit TIFF 2/2 → 批量自动校正 2/2（157.9 ms）→ 批量导出 JPEG Q98 2/2（141.5 ms，`4:4:4` sampling=0、588 B sRGB ICC、尺寸与源一致）→ 重启后图库 2 项/活动照片/`edited`/主题 `dark` 恢复；静默卸载 rc=0，目录与 HKCU 卸载注册项清理干净；单文件便携版 `v1.4.2` 自测示例预览 1400×1050、主题持久化 API 通过；37 张 16-bit TIFF 现代工作流验证（v1.4.0 执行，显影/批处理/导出内核在 v1.4.1–v1.4.2 未改动）：文件夹一次导入 37/37、批量自动校正 37/37、批量导出 JPEG Q98 4:4:4 共 37/37（平均 6.96 MB），技术核验 37/37 OK，验证记录未随仓库分发。详细变更与修复见 [CHANGELOG.md](CHANGELOG.md)。

### 自行构建安装包

```powershell
# 1) 准备 PyInstaller 构建环境（已有 .build\venv 可跳过）
python -m venv .build\venv
.\.build\venv\Scripts\python.exe -m pip install pyinstaller

# 2) 重新打 PyInstaller onedir，再编译卸载器与安装向导，输出 dist\FlexColor_Reborn_Setup_v4.8.9.1.8.exe
python tools\build_windows_installer.py --build-pyi

# 仅重编安装器（复用已有 .build\pyi_dist\FlexColorReborn）
python tools\build_windows_installer.py
```

构建脚本使用系统自带的 `C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe` 编译 `tools\installer\Setup.cs` 与 `Uninstall.cs`，把 PyInstaller onedir 结果、卸载器与文档压缩进 `payload.zip` 后作为资源嵌入安装向导。图标（`assets\flexcolor_reborn.ico`、`assets\icon_256.png`、`fcr\web\favicon.ico`）由 `tools\make_icon.py` 自绘生成，未使用任何原版图标资源。

## 快速开始（源码 / 开发）

环境：Windows / macOS / Linux，Python ≥ 3.11，依赖只有 `numpy>=1.26` 与 `Pillow>=10`（本项目在 Windows 11 · Python 3.13.16 · numpy 2.5.5 · Pillow 13.0.0 上实测）。

```powershell
# 1. 克隆并进入项目目录
git clone https://github.com/zhoumengyang17/FlexColor-Reborn.git
cd FlexColor-Reborn

# 2. 安装依赖（若环境里还没有）
python -m pip install numpy Pillow

# 3. 启动工作台（自动打开浏览器 http://127.0.0.1:8765）
python -m fcr serve
```

Windows 下也可以直接双击 **`run_flexcolor.cmd`**（默认端口 8765，可用环境变量 `FCR_PORT` 改端口）。

也可以把项目装成命令行工具（得到 `fcr` 命令）：

```powershell
python -m pip install -e .
fcr serve
```

首次启动时若 `examples/demo_848.fff` 不存在，会自动由 `assets/demo_scene.jpg` 模拟扫描生成（约 2 秒，24.97 MB）。

## 界面速览

所有界面均为简体中文。当前界面沿用原版 Hasselblad FlexColor 4.8.x 的桌面布局骨架与 Windows 7 老电脑外观（Aero 标题栏 + 七项菜单、浅灰左参数栏、中央黑色画布、右侧白底直方图与工具窗、经典凸起按钮和蓝滑块）；只把使用逻辑现代化：顶部命令栏固定导入/切换/批处理入口，底部胶片图库常驻；并新增浅色（经典）/ 深色 / 自适应（跟随系统）三种外观。v4.8.9.1.7 在不改变经典外观的前提下加入前后对比、Camera Raw 风格右键菜单与像素蛋糕式卡片胶片条；v4.8.9.1.8 新增画布直接框选放大、滚轮指针锚点缩放、空格拖动平移与双击切换适应/100%。仓库 `assets/screenshots/` 现含 27 张截图：24 张 `4.8.9.1.8` 主界面与功能截图 + 3 张 Windows 安装 / 完成 / 卸载向导截图。

v4.8.9.1.8 主工作台：经典 FlexColor / Win7 外观，顶部命令栏（导入照片 / 导入文件夹 / 更多、上一张/下一张、当前文件与图库位置、全部自动校正、批量导出、导出），画布顶部为「原片 / 分屏 / 成片」三段对比条，底部为卡片式胶片条（星级、旗标、色标、已调整 / 已导出徽标与筛选、排序、滚动控件）。

![经典主工作台](assets/screenshots/01_workbench.png)

导入照片弹窗（v1.4.2 经典对话框样式）：主按钮「浏览并导入照片…（可多选）」、次行「导入文件夹… / 上传到工作区…」，并提示可直接把多张照片或整个文件夹拖进窗口；按路径导入收进「高级」折叠项，保留内置示例与最近打开。

![打开对话框](assets/screenshots/15_open_dialog.png)

胶片图库（基础视图）：导入 / 扫描后的照片进入底部图库，可点击缩略图或 ←/→ 切换，每张照片保持独立调整；工具栏随时添加照片、批量导出或清空图库（不删源文件）。

![胶片图库](assets/screenshots/16_library.png)

像素蛋糕式胶片条（v4.8.9.1.8 新增）：卡片式缩略图带五星星级、留用 / 排除旗标、五色色标圆点与已调整 / 已导出徽标；顶部为「全部 / 已调整 / 留用 / 已导出」筛选、「图库顺序 / 文件名 / 星级优先 / 已调整优先」排序与左右滚动按钮。截图为筛选「留用」后的视图。

![像素蛋糕式胶片条](assets/screenshots/17_filmstrip_marks.png)

调色前后对比（v4.8.9.1.8 新增）：画布顶部三段对比条可切「原片 / 分屏 / 成片」，左栏同步显示「查看成片 / 查看原片」与「分屏对比」；按住 `\` 可随时临时看未调整原片，松开恢复此前模式，不改动任何调色参数。

![调色前后对比](assets/screenshots/17_compare_original.png)

Camera Raw 风格右键菜单（v4.8.9.1.8 新增）：画布右键提供适应窗口 / 100% / 放大缩小、原片 / 分屏 / 成片、自动色阶与重置、导出当前照片、另存 3F、0–5 星、留用 / 排除旗标、五色色标、在资源管理器中显示与复制路径；缩略图右键另有打开、批量导出与从图库移除。

![画布右键菜单](assets/screenshots/17_context_menu_canvas.png)

画布直接框选放大（v4.8.9.1.8 新增）：在照片上按住左键拖出选区，实时显示虚线框与目标倍率；松开即放大到选区并居中。滚轮以鼠标位置为锚点缩放，按住空格或鼠标中键拖动平移，双击切换适应窗口与 100%。

![画布框选放大](assets/screenshots/23_zoom_marquee.png)

![框选放大结果](assets/screenshots/24_zoom_box_result.png)

批量导出弹窗（经典对话框样式）：一次导出图库全部照片；JPEG 默认 **Q98 · 4:4:4 无色度抽样**（TIFF / PNG 可选 16-bit），可指定输出文件夹；重名自动加序号、不覆盖已有文件、源照片只读。

![批量导出弹窗](assets/screenshots/17_batch_export_modal.png)

批量导出结果：逐张列出格式、尺寸、质量、采样与实际体积，并提供「打开输出文件夹」入口。

![批量导出结果](assets/screenshots/18_batch_export_result.png)

切换预设「正片 · 胶片感」：左栏预设、右栏四个白底直方图、8-bit 数值框与成片同步更新（按通道经典着色绘制）。

![预设切换](assets/screenshots/02_preset_filmlook.png)

「渐变曲线」工具窗：白底浅网格、通道切换（RGB / 红 / 绿 / 蓝）与可拖拽控制点。

![曲线工具窗](assets/screenshots/06_curves.png)

「色彩校正」工具窗：预设列表、胶片类型分段按钮、饱和度 / 选择性色彩 / 白平衡滑块。

![色彩工具窗](assets/screenshots/07_color.png)

「去色罩」工具窗：密度域片基/白场吸管、Cineon 波形、三通道绝对密度曲线、逐通道 Gain / Shift / Blackpoint、输出空间与同卷设置。

![去色罩工具窗](assets/screenshots/13_density.png)

内置《去色罩原理与依据》完整帮助：色罩成因、Cineon 理论、公式、原笔记步骤映射、评论区方法与工程边界、参数速查与参考来源。

![去色罩原理与依据](assets/screenshots/14_density_help.png)

「细节 / 纹理」工具窗：USM 锐化与彩色降噪。

![细节工具窗](assets/screenshots/08_detail.png)

「输出」工具窗：当前文件技术摘要、TIFF / JPEG / PNG 导出、8 / 16-bit 位深与另存 3F。

![输出工具窗](assets/screenshots/09_output.png)

「模拟 Flextight 848 扫描」对话框：选择画幅、分辨率（950 / 1200 / 1600 dpi）与场景。

![扫描对话框](assets/screenshots/03_scan_modal.png)

一次 6×6 · 950 dpi · 色卡场景的模拟扫描结果，终端逐行回放 848 流程与耗时，扫描结果自动进入图库。

![扫描结果](assets/screenshots/04_scan_result.png)

「关于」对话框：版本 v4.8.9.1.8（Windows）/ v4.8.13.7（macOS）、洁净室声明、已实现 / 范围边界与运行时事实。

![关于对话框](assets/screenshots/05_about.png)

深色主题（v1.4.2 新增）：仍为同一套经典 FlexColor / Win7 布局与控件造型，只切换深色经典皮肤；面板、菜单、输入框、直方图/曲线画布与底部图库同步换色。

![深色主题工作台](assets/screenshots/19_theme_dark.png)

「查看 → 外观主题」提供浅色（经典）/ 深色 / 自适应（跟随系统）三项与当前勾选；菜单栏右侧主题按钮也可快速循环切换。

![深色查看菜单](assets/screenshots/20_theme_dark_view_menu.png)

深色主题下的导入弹窗：弹窗、标题栏、输入框与按钮保持经典控件造型与可读对比度。

![深色导入弹窗](assets/screenshots/21_theme_dark_import.png)

## 命令行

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

几个常用例子：

```powershell
# 查看 3F 结构
python -m fcr info examples\demo_848.fff

# 按预设导出 16-bit TIFF / JPEG
python -m fcr develop examples\demo_848.fff -o out\demo.tif --preset film_look
python -m fcr develop examples\demo_848.fff -o out\demo.jpg --format jpg --bits 8 --quality 92

# 把一张照片封装成 3F，再读出来显影
python -m fcr make3f -i assets\demo_scene.jpg -o out\my.fff --dpi 300
python -m fcr info out\my.fff

# 模拟一次 6×6 色卡扫描并输出 JSON 摘要
python -m fcr scan --simulate chart --frame 6×6 --dpi 950 -o out\scan_6x6.fff --json

# 自检
python -m fcr doctor
```

`firmware` 子命令会查找 848 固件目录（`FCR_FIRMWARE_DIR` 环境变量、`firmware/848`、`firmware`、`assets/firmware`，或用户指定的本地解包目录），只做**校验与下载计划**，不会连接或写入任何设备。校验通过时固件版本为 OSCode R185 / P3Main v10 / P3CCD v3。

## 测试与验证

```powershell
# 单元测试 + Web API 集成测试（103 项）
python -m unittest discover -s tests -v

# 核心 / 扩展自测脚本
python tools\selftest_core.py
python tools\selftest_more.py

# 真实浏览器 UI 冒烟（Edge headless + CDP，纯标准库；需先启动 serve）
python tools\ui_smoke.py --server http://127.0.0.1:8765 --out assets\screenshots

# 环境自检
python -m fcr doctor
```

> 公开仓库不附带任何原厂固件。没有 `FCR_FIRMWARE_DIR` / 本地固件目录时，固件校验按降级路径运行，`test_real_dir_if_available` 自动跳过，CI 仍会执行其余全部测试。

当前实测结果：

| 检查项 | 结果 |
| --- | --- |
| `unittest discover -s tests` | **103 项运行：101 通过、2 跳过**（公开仓库不附带原厂固件时固件相关用例显式跳过；另有 1 项 POSIX 文件锁用例在 macOS/Linux 上执行；覆盖 settings、3F 容器、显影管线、密度域 / TIFF 输入、协议与固件、扫描器、macOS 适配、Web API 与前端静态一致性、经典工作台与三态主题契约、图库/批量校正/导出 Q98 4:4:4 等） |
| `tools\ui_smoke.py` | **65 / 65 通过**，无未捕获 JS 异常，输出 **19 张** Windows 4.8.9.1.3 界面截图（经典 FlexColor / Win7 浅灰主工作台、白底直方图/曲线、去色罩与原理帮助、导入弹窗多选/文件夹/上传/拖放提示、胶片图库与缩略图切换、批量自动校正、批量导出弹窗默认 JPEG/Q98/4:4:4 与真实落盘结果卡、清空确认框、关于框 v4.8.9.1.3（Windows）、深色工作台/查看菜单/导入弹窗、三态切换与自适应解析、菜单切回浅色） |
| 真实 3F 回归 | 本机真实 Flextight X5 3F 样本：714 MB Photoshop 重存单 IFD（5754×20681）打开 0.21 s、预览 384×1379、全分辨率 JPEG 导出 3.9 s；1.24 GB 原生 X5 3F（7593×27169）打开约 0.16 s、预览 380×1358；新管线显影与文件内 IFD1 差异平均 0.00785 灰阶、p95=0（`with_usm=True`） |
| 37 张 16-bit TIFF 现代工作流（v1.4.0 验证记录，v1.4.1–v1.4.2 内核未变） | 源目录 37 张 14.3–40.3 MB TIFF（合计 1.4 GB）：一次文件夹导入 37/37（5.8 s，各生成 420 px 缩略图）→ 全部自动校正 37/37（14.0 s，全部标记已调整）→ 逐张预览 → 批量导出 JPEG 8-bit Q98 37/37（43.3 s，输出合计 257.5 MB，平均 **6.96 MB**，范围 3.32–9.69 MB）；37/37 合法 RGB JPEG、尺寸与源完全一致、37/37 `4:4:4`（Pillow `sampling=0`）、37/37 嵌入 sRGB ICC、`pipeline=density`、Q98；无全黑/全白/损坏，预览与成片亮度均值最大差 0.25；总耗时约 99.5 s，37/37 OK |
| `python -m fcr doctor` | Python / numpy / Pillow / Web 3 文件 / 输出目录 / 848 固件 / 演示 3F / scsiscan 结构体 全部 OK；「实机扫描验证」一项明确标注为未验证 |
| CLI 冒烟 | `info` / `develop`（TIF16、JPG、PNG）/ `make3f` / `scan` / `firmware --plan` 均通过 |
| 桌面启动器与安装包 | `FlexColorReborn.exe --no-browser` 与 Edge `--app` 窗口均实测通过；v1.4.2 安装向导静默安装、注册表版本、冻结版真实 Edge 应用窗口下的原生对话框归属/置前/任务栏去重、三态主题持久化、冻结版启动/API/图库批量、重启恢复、静默卸载与单文件便携版均经 E2E 实测通过；v1.4.1、v1.4.0 及更早版本记录保留 |

## 项目结构

```text
FlexColor_Reborn/
├─ fcr/                     Python 包（后端 + CLI）
│  ├─ settings.py           设置模型、默认值、7 个内置预设
│  ├─ settings_binary.py    0xB4C5 二进制设置编解码、XML 标签载荷
│  ├─ tiffio.py             TIFF / IFD 读写器
│  ├─ tiffsource.py         未压缩 16-bit 线性 TIFF 输入适配器
│  ├─ threef.py             3F 容器读写、gamma2 编码、预览/缩略图
│  ├─ pipeline.py           14-bit 显影管线、LUT、直方图、打包
│  ├─ density.py            Cineon 密度域去色罩引擎、诊断与同卷设置
│  ├─ protocol.py           848 CDB / Sense / 固件头部模型
│  ├─ firmware.py           848 固件校验与下载分块计划
│  ├─ holders.py            片夹光学码编解码、画幅表
│  ├─ scanner.py            模拟扫描（校准、行对齐、写 3F）
│  ├─ win_scsi.py           SCSISCAN_CMD 布局与只读实机探测（Windows）
│  ├─ demo.py               内置示例 3F 的生成/定位
│  ├─ dialogs.py            原生多选文件 / 文件夹选择框（Win32 GetOpenFileNameW / SHBrowseForFolderW，hwndOwner 归属主窗口 + 临时置前 + 任务栏去重；其他平台 tkinter 兜底）
│  ├─ server.py             本地 HTTP 服务与 API（图库 / 缩略图 / 批处理 / 流式上传 / 懒加载全幅 raw / JPEG 质量采样）
│  ├─ desktop.py            本地桌面启动器（单实例、端口选择、Edge/Chrome --app、用户数据目录）
│  ├─ cli.py / __main__.py  CLI
│  └─ web/                  index.html · app.css · app.js · favicon.ico（无框架）
├─ assets/
│  ├─ demo_scene.jpg        演示照片
│  ├─ flexcolor_reborn.ico  自绘应用 / 安装向导 / 卸载器图标（多尺寸 ICO）
│  ├─ icon_256.png          自绘图标 256 px 预览
│  └─ screenshots/          UI 冒烟测试与安装向导截图
├─ examples/
│  ├─ demo_848.fff          内置示例 3F（6×4.5 · 950 dpi · 24.97 MB）
│  └─ demo_848.scan.json    生成该示例时的模拟扫描日志
├─ tests/                   103 项 unittest（含 test_density.py、test_import_export.py、test_library_modern.py、test_macos.py）
├─ tools/
│  ├─ selftest_core.py · selftest_more.py · ui_smoke.py
│  ├─ make_icon.py          自绘图标生成（PNG / ICO / favicon）
│  ├─ desktop_entry.py      PyInstaller 桌面入口
│  ├─ version_info.txt      Windows 版本资源（PE 定长字段 4.8.9.1；字符串版本 4.8.9.1.8）
│  ├─ build_windows_installer.py  安装包构建脚本
│  ├─ build_macos.py       macOS 打包脚本（arm64 / x64，应用版本 4.8.13.7）
│  ├─ macos_smoke.py       macOS .app 无浏览器冒烟测试
│  └─ installer/
│     ├─ Setup.cs           WinForms 安装向导（内嵌 payload.zip 资源）
│     ├─ Uninstall.cs       卸载程序（临时副本 + /CLEANUP 自清理）
│     └─ installer.manifest asInvoker + Common Controls 清单
├─ docs/
│  ├─ ARCHITECTURE.md       架构、数据流、容器布局、显影顺序、密度引擎、API、图库与批处理
│  ├─ DENSITY_PRINCIPLES.md 去色罩原理、公式、原笔记/评论区依据与边界
│  ├─ COMPATIBILITY.md      已实现 / 近似重建 / 未实现 / 已知限制
│  └─ CLEANROOM.md          洁净室来源、边界与声明
├─ out/                     运行时输出目录（默认被 .gitignore 忽略；图库位于 out/library/）
├─ .github/                 CI 工作流、Issue 表单与 PR 模板
├─ reports/                 发布准备度审计报告（按日期另存）
├─ requirements.txt         运行依赖（numpy、Pillow）
├─ THIRD-PARTY-NOTICES.md   第三方来源与许可声明
├─ CONTRIBUTING.md · CODE_OF_CONDUCT.md · SECURITY.md
├─ pyproject.toml
├─ run_flexcolor.cmd        Windows 一键启动
├─ CHANGELOG.md
└─ LICENSE                  MIT
```

## 文档

- **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)** — 模块职责、3F 布局、显影管线顺序、密度域引擎、848 扫描流程、Web API 与前端结构。
- **[docs/DENSITY_PRINCIPLES.md](docs/DENSITY_PRINCIPLES.md)** — 去色罩原理与依据：色罩成因、Cineon 锚点、公式、原笔记步骤映射、评论区方法与工程边界、参数速查、参考来源与洁净室声明（与软件内完整帮助一致）。
- **[docs/COMPATIBILITY.md](docs/COMPATIBILITY.md)** — 兼容性矩阵：哪些有逆向资料依据、哪些是合理近似、哪些明确没做，以及已知限制。
- **[docs/CLEANROOM.md](docs/CLEANROOM.md)** — 洁净室来源与规则、商标声明、与原始安装包的关系。
- **[CHANGELOG.md](CHANGELOG.md)** — 版本记录。

本项目的规格来源与分析过程仅作为本地研究资料保存，不随软件分发；公开仓库只包含独立编写的源码、文档与自生成素材。

## 边界（请先读）

这是一次**洁净室重写**，不是哈苏官方软件，与 Hasselblad / Imacon 权利人无关。它实现了 FlexColor 4.8 最核心的「3F 读写 → 显影 → 导出」与「Flextight 848 模拟扫描」，但以下内容**明确不在范围内**：

- 相机联机拍摄（哈苏 H 系列等）、Photoshop 3F 插件、Windows Shell 扩展、FCRP 服务；
- 原软件 `ApplyDust` 字段不写回 / 不生效（本软件另提供本地启发式智能除尘与可选的 AI 强力除尘组件，结果保存在 `FlexEdit` 非破坏栈）、真实扫描仪的完整 SCSI 传输层（只提供结构体布局与只读检测试探）；
- BigTIFF、16-bit JPEG（JPEG 固定 8-bit）、HEIC 等；TIFF 输入仅支持未压缩 baseline 16-bit RGB/RGBA（不接受 8-bit、压缩、PlanarConfig=2、BMP 等），且 TIFF 输入不能另存为 3F；
- 外部 3D LUT（`.cube` 等）自动载入：密度引擎可导出 ARRI LogC3 / Cineon10 中间片供外部套用还原 LUT，但不在本软件内自动加载外部 LUT；
- **真实 Flextight 848 实机扫描未验证**：模拟器按公开协议资料实现，下载计划只生成不执行；`win_scsi.py` 仅做只读的枚举与 INQUIRY，不发送任何写命令。

v1.3.0 起 14-bit 显影管线（色调 LUT 顺序、负片相切抛物线、Contrast/Brightness、ColorMap、Lightness、USM、灰阶系数）已按公开逆向资料（flexdrum `docs/re/image-pipeline.md`）的公式重建，真实 Flextight X5 3F 显影结果与文件内 IFD1 的回归差异降到平均 0.00785 灰阶（`with_usm=True`，p95=0）；自动色阶阈值、部分 ICC/输出细节仍属独立实现或近似，不保证所有文件逐像素一致。密度域去色罩引擎按公开数学公式（Cineon 理论 + 公开讨论的流程）独立实现，属于同一数学框架下的独立实现，不保证与 NamiColor / DaVinci Resolve 逐像素一致。v1.4.0 引入、v1.4.1 保留、v1.4.2 继续保留的图库、批量自动校正与导出均复用同一显影/密度内核，仅新增工作流、界面层与外观主题；v1.4.1 只做 UI 风格回退（经典 FlexColor / Win7 老电脑外观），v1.4.2 只做原生对话框归属/置前修复与浅色/深色/自适应主题，不改显影/密度/导出算法；图库索引与缩略图只写入用户数据目录 `out/library`，不会改动源文件。详见 [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md) 与 [docs/DENSITY_PRINCIPLES.md](docs/DENSITY_PRINCIPLES.md)。

## 致谢与许可

- 规格与协议细节主要来自 [narrowstacks/flexdrum](https://github.com/narrowstacks/flexdrum) 仓库的 `docs/re` 逆向笔记，以及对本机 FlexColor 4.8.9.1 安装包的只读静态分析。
- 本项目源码以 [MIT License](LICENSE) 发布；`FlexColor`、`Hasselblad`、`Flextight` 为其各自权利人的商标，仅用于说明兼容对象。
- AI 强力除尘三件套：`film-dust` 与 `PURE Neg` 采用 MIT 许可，`OpenRevelare Models` 的模型宿主采用 GPL-3.0 许可；Windows 安装包与便携版已完整内置（`seed/components`，解压约 210 MB，首次启动释放到用户数据目录 `components/`，可离线使用），源码仓库与 Git 历史不包含这些二进制，许可文本与第三方声明随组件及安装包文档分发，详见 [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md)。
# Changelog

历史条目保留当时的 `1.4.x` 内部版本号；自 `4.8.9.1.3` 起，版本号开始使用哈苏原版 FlexColor 追加一位的版本线；Windows 沿用哈苏官方 Windows 最终版 4.8.9.1，macOS 沿用哈苏官方 macOS 最终版 4.8.13。当前版本为 Windows **`4.8.9.1.11`** / macOS **`4.8.13.10`**（已发布 GitHub Release `v4.8.13.10`）。所有日期为本地日期（UTC+8）。

## [macOS 4.8.13.10 / Windows 4.8.9.1.11] — 2026-12-22

**HSL / 目标调整 · 自动裁黑边 · 镜头与胶片特效 · 智能除尘 · 缩小体验 · Nik 借鉴**：按「保留原版哈苏 FlexColor 4.8 / Windows 7 经典老电脑外观，只现代化使用逻辑」的约定，本轮把工作重点放回 **3F 去色罩与胶片调整**主线，补齐此前列为“后续可加 / 暂缓”的能力，并修复缩小体验。Windows 版递增至 **`4.8.9.1.11`**、macOS 版递增至 **`4.8.13.10`**；本轮已推送 GitHub 并发布 Release `v4.8.13.10`：Windows 安装包 / 便携版随 Release 上传，macOS 双架构产物由 `Build macOS` 工作流构建后上传同一 Release。

### 新增与改进

- **HSL 颜色混合器（`fcr/effects.py`、新 `HSL` 标签页）**：8 个色段（红 / 橙 / 黄 / 绿 / 青 / 蓝 / 紫 / 洋红）+ 总控色相 / 饱和度 / 明亮度；带饱和度门限，中性灰与低饱和区域不会被色段误调（修正初版灰点污染）；参数进入非破坏 `FlexEdit.effects`，预览 / 缩略图 / 自动校正 / 导出 / 同卷继承统一生效。
- **目标调整工具**：画布上的十字准星可直接在画面上拖动采样颜色或亮度 — 在 HSL 面板拖动即定位到对应色段并修改参数，在曲线面板拖动即新增 / 移动曲线控制点；`Esc` 退出；支持历史记录与状态同步。
- **自动裁黑边 / 画幅边缘校正**：新增 `detect_borders` 与 `/api/crop/auto`，自动检测扫描边缘的黑边 / 白边并裁掉；修正初版对干净画面误裁 2 px 的 bug（只在检测到边框的方向内缩）；无黑边时给出 toast 且不写历史。
- **镜头与胶片特效（新 `特效` 标签页）**：镜头畸变（桶形 / 枕形）与横向色差（RGB 通道径向缩放）；Structure 与 Glow；黑白胶片滤镜（全色 / 红 / 橙 / 黄 / 绿 / 蓝 / 红外近似）；胶片颗粒（单色 / 彩色，强度与大小）；暗角（数量 / 中点 / 羽化）。修正灰度二维图走镜头模块时维度坍缩的问题。
- **智能除尘**：`_detect_dust_sign` 拆分亮 / 暗斑检测，高通正光晕不再与暗斑连成一片；灵敏度 0–100 可调、模式可选亮斑 / 暗斑 / 两者；按紧实度、长宽比、圆环能量、圆环亮度标准差与等效半径约束候选，按图像尺寸缩放半径 / 面积上限；支持一键清除（`/api/dust/detect`、`/api/dust/clear`）；逐张除尘点随同卷继承 effects 但不会被同卷复制覆盖。
- **缩小体验修复**：画布缩放条 `#zoom-slider` 可直接设定 40%–150%（含刻度提示），`−` 按钮连续缩小可低于适应窗口并保持居中，滚轮以指针为锚点缩小不再跳动；实测 100% → 83% → 69% → 58%（低于 fit 64%）并居中，40% / 150% 与滚轮 40→37% 正常。
- **DxO Nik Collection 6 借鉴**：仅查看本机安装目录 / 附带的公开说明与公开资料，确认本机装有 Nik 6 Analog Efex / Color Efex / Silver Efex / Dfine / Viveza / Perspective；将其“胶片颗粒 / 暗角 / 镜头光学修正 / 胶片黑白风格 / 结构对比 / 智能去尘”的模块化思路转化为本项目自研、无外部依赖的纯 Python / numpy 实现。未对 Nik、Photoshop 或像素蛋糕二进制做逆向，未复制任何第三方代码、素材或资源。
- **经典外观与多语言**：沿用经典 FlexColor / Win7 皮肤、浅色 / 深色 / 自适应主题；新增 UI 与说明同步 8 种界面语言（含阿拉伯语 RTL），`i18n-data.js` 为 7 个目标语言 × 1327 条 strings + 13 blocks；新增 `.build/i18n_work/new_overrides_v489111.py` 人工校订 118 条（色段名、特效标签、长说明与 toast）。
- **同卷与历史**：同卷保存 / 应用继承 `effects`（不继承逐张除尘点）；`HSL 目标调整` / `曲线目标调整` / `智能除尘` / `清除智能除尘` 等写入历史与撤销栈。

### 测试与验证

- **构建脚本修复**：`tools/build_windows_installer.py` 在编译前自动把 `Setup.cs` / `Uninstall.cs` 的显示版本与文件版本同步为当前 `__version__`（`AssemblyVersion` 保持四段），修复首次重建时安装包 PE 版本仍显示 `4.8.9.1.10` 的漏改问题。
- **后端回归**：新增 `tests/test_effects_v489111.py`（15 项：normalize / merge / HSL 选择性 / 黑白 / Structure / Glow / 镜头 / 颗粒 / 暗角 / 合成亮暗斑检测与修补 / 黑边检测 / 16-bit 全流程 / HTTP fx、dust、crop、rolls）；全量 `pytest tests` → **136 passed, 2 skipped, 18 subtests passed**；按 CI 口径 `python -m unittest discover -s tests` → **138 tests OK（skipped=2）**。
- **真实浏览器 UI**：`tools/ui_smoke.py` 缩小断言修正为 4 次点击（原为测试循环次数少 1 次，非产品 bug），最终 **86 / 86 通过**；`.build/ui_feat6_check.py` 新功能 UI 检查 **32 / 32 通过**（HSL 拖动采样、曲线目标新增点、缩小与居中、滑块、滚轮、深色主题、空边框 toast、智能除尘、自动裁边）；8 语言（含 RTL）实测新面板无漏译、无 JS 异常；`node --check app.js / i18n.js / i18n-data.js` 通过。
- **版本与文档**：`fcr/__init__.py`（Windows `4.8.9.1.11` / macOS `4.8.13.10`）、`tools/version_info.txt`、`tools/build_macos.py`、`tools/macos_smoke.py`、`tests/test_library_modern.py`、`README.md` / `README.en.md`、`docs/ARCHITECTURE.md`、`docs/COMPATIBILITY.md`、`docs/3F_CAPABILITY_ROADMAP.md`、`SECURITY.md` 同步；历史条目保持原版本号。
- **Windows 本地产物（4.8.9.1.11）**：重新构建 `FlexColor_Reborn_Setup_v4.8.9.1.11.exe`（52,465,664 B，SHA-256 `f91201b060232c8915bb427c645bc1cdf4fdd0ead0c9a74447a10dc9dd68ba37`）、`FlexColor_Reborn_Portable_v4.8.9.1.11.exe`（52,284,095 B，SHA-256 `bec3b6cb8dacb21f7a3065825a7645f8956182cd68eb6ba70dd469c60906c4c8`）、`FlexColor_Reborn_Portable_v4.8.9.1.11.zip`（52,225,701 B，SHA-256 `23cb22414f39d74a3c689b1519cc570eb5759ff18a0f15c24074c8d781892f39`，125 条目）。静默安装版、单文件便携版、文件夹便携版 E2E 全部通过（版本、新 HSL / FX / 自动裁边 / 除尘接口、裁剪 / 透视、修复、史册 / 快照、同卷参数、虚拟副本、Export As 预览与批量估算、真实单张 / 批量导出、原始预览、静默卸载清理）；PE 版本资源与 `/api/state` 均为 `4.8.9.1.11`。

## [macOS 4.8.13.9 / Windows 4.8.9.1.10] — 2026-12-22

**放大后直接拖动平移 · 3F 能力路线调研**：按「保留原版哈苏 FlexColor 4.8 / Windows 7 经典老电脑外观，只现代化使用逻辑」的约定，调整画布缩放 / 平移手势；同时围绕「3F 去色罩与调整」主线，参考 Adobe Camera Raw / Photoshop、像素蛋糕公开文档与 GitHub darktable / RawTherapee / ART / NegPy 公开资料，整理下一阶段能力清单。Windows 版递增至 **`4.8.9.1.10`**、macOS 版递增至 **`4.8.13.9`**；本轮按要求不推送 GitHub、不创建 Release，Windows 安装包 / 便携版在本地重新构建并验收，macOS 产物待下次发布时由 `Build macOS` 工作流构建。

### 新增与改进

- **放大后左键直接拖动平移**：`layoutStage` 通过 `#viewport-scroll` 是否出现滚动溢出判断画面是否可平移（`state.canPan` + `body.canvas-pannable`）。适应窗口、无溢出时左键拖动仍是框选放大；放大到超出视口后，左键直接拖动平移画面（无需按空格或中键），光标显示抓取手形，拖动中显示握住手形。
- **Shift + 拖动保留框选放大**：可平移状态下按住 `Shift` 拖动仍显示选区并继续放大，不会误触发平移；空格 / 中键平移、滚轮以指针为锚点缩放、双击切换适应 / 100%、`Esc` 取消框选全部保留。
- **不抢占专用交互**：修复画笔、仿制图章、裁剪、灰点吸管 / 灰点标记拖动、分屏手柄、对比条按钮与表单控件仍优先响应，不被新的拖动手势覆盖。
- **多语言同步**：缩放 tooltip 更新为新手势说明，并同步 zh-TW / en / ja / ar / fr / ru / es 七种目标语言；`i18n-data.js` 重建为 7 个目标语言 × 1212 条 strings + 13 blocks，无结构警告。
- **3F 能力路线调研**：新增 [`docs/3F_CAPABILITY_ROADMAP.md`](docs/3F_CAPABILITY_ROADMAP.md)，基于公开文档与 GitHub 开源实现整理，优先建议：溢出 / 阴影预警 + 片基自动采样、局部蒙版调整、密度域印相曲线、调整栈选择性复制 / 粘贴 / 同卷同步；后续为 HSL、目标调整、自动裁黑边。本轮只做调研清单，未堆叠实现未确认的新功能。

### 测试与验证

- **真实浏览器 UI 冒烟**：`tools/ui_smoke.py` 由 83 项增至 **85 项**，新增「放大后左键直接拖动平移（无需空格，滚动位移与光标状态）」与「放大后 Shift + 拖动框选放大」两项真实 CDP 手势断言；Windows 11 + Edge headless **85 / 85 通过**，无未捕获 JS 异常。
- **语法与回归**：`node --check app.js / i18n.js / i18n-data.js` 通过；`tools/ui_smoke.py` `py_compile` 通过；后端 `pytest tests` 及五大功能 / 八语言浏览器检查结果见本轮验证记录与 `docs/COMPATIBILITY.md` 5.2 节。
- **文档与版本**：`fcr/__init__.py`、Windows PE 版本资源、安装 / 卸载脚本、macOS 构建与冒烟脚本、测试、`README.md` / `README.en.md`、`CHANGELOG.md`、`docs/COMPATIBILITY.md`、`docs/ARCHITECTURE.md`、`SECURITY.md` 版本同步；4.8.9.1.9 发布记录与历史报告保持为历史条目。
- **Windows 本地产物（4.8.9.1.10）**：重新构建 `FlexColor_Reborn_Setup_v4.8.9.1.10.exe`（52,399,104 B，SHA-256 `3c39dd6f956a882366a80c601b662c4be93d437abf1a2602cd70ea5a35294a23`）、`FlexColor_Reborn_Portable_v4.8.9.1.10.exe`（52,221,313 B，SHA-256 `30ec3b14d2d4d7837678042770f4697582e1ecaae235a5f26e50d1fec7a87e49`）、`FlexColor_Reborn_Portable_v4.8.9.1.10.zip`（52,158,580 B，SHA-256 `9bda92618a8324afe9a0f68a67fc99ae76db56d58f78bb0fd84eea7af48344a4`，125 条目）。静默安装版、单文件便携版、文件夹便携版 E2E 全部通过（版本、新平移资源 token、裁剪 / 透视、修复、史册 / 快照、同卷参数、虚拟副本、Export As 预览与批量估算、真实单张 / 批量导出、原始预览、静默卸载清理）；PE 版本资源与 `/api/state` 均为 `4.8.9.1.10`。
- **截图隐私**：34 张当前界面 / 功能截图重拍并遮盖底部状态栏与关于对话框中的个人路径；安装 / 卸载向导 3 张保留。

## [macOS 4.8.13.8 / Windows 4.8.9.1.9] — 2026-12-22

**Photoshop 风格五大功能 · 修复画笔 / 史册 / 真实裁剪 / Export As / 非破坏调整栈**：按「保留原版哈苏 FlexColor 4.8 / Windows 7 经典老电脑外观，只现代化使用逻辑」的约定，本地完成五项新功能及收尾。Windows 版递增至 **`4.8.9.1.9`**、macOS 版递增至 **`4.8.13.8`**；本轮按要求不推送 GitHub、不创建 Release，Windows 安装包 / 便携版已在本地重新构建并验收，macOS 产物待下次发布时由 `Build macOS` 工作流构建。

### 新增与改进

- **灰尘 / 划痕修复**：新增 `fcr/retouch.py` 与「修复」标签页。修复画笔采用环带匹配 + 内容感知补丁 + 羽化融合；仿制图章采用可移动取样点的固定偏移 donor；支持笔刷大小 / 不透明度、撤销最后一笔、清空全部，画布显示笔刷圆环与取样点叠加层，笔划随 `FlexEdit` 持久化。
- **History 历史面板与命名快照**：新增 `/api/history/undo|redo|jump`、`/api/snapshots/save|apply|delete`、`/api/library/virtual-copy`；每张照片最多 30 步历史与 30 个命名快照，虚拟副本 id 形如 `<hash>~vcN`，共享源文件且拥有独立调整 / 历史；胶片条显示「副本 N」徽标。
- **真实裁剪、拉直与透视校正**：新增 `fcr/geometry.py` 与 `/api/crop/apply|reset`；旋转拉直自动缩放裁边不露黑角（约 3 px 安全边距），垂直 / 水平梯形透视，画布内拖动裁剪框、重置与实时输出像素尺寸；裁剪范围以拉直 + 透视后画幅的 0..1 归一化坐标记录。
- **Export As 预览与预计文件大小**：新增 `/api/export/preview|estimate`；输出页展示导出预览与当前格式 / 位深 / 质量 / 尺寸的预计大小；批量导出弹窗显示整批总大小估算；JPEG 固定 8-bit 并提示 16-bit 请选择 TIFF 或 PNG。
- **非破坏调整栈 / 同卷参数继承**：新增 `fcr/edits.py`（`FlexEdit` 与统一 `apply_all`）与 `fcr/rolls.py`（`out/roll_presets.json`）；预览、实时预览、缩略图、批量自动校正与导出主路径全部接入 `apply_all`；`FlexEdit` 随图库 / 3F 持久化；同卷参数继承不覆盖目标自身的 `FlexEdit` 与分辨率，支持保存 / 应用 / 删除。
- **多语言收口**：`new_overrides_v48919.py` 收录 204 条人工八语覆盖，`i18n-data.js` 重建为 7 个目标语言 × 1211 条 strings + 13 blocks；修复模板占位符递归翻译、空列表中文残留、相邻占位符歧义、法语导出按钮文字截断。

### 修复

- 旋转 / 透视双三次核采样到黑角导致边缘过冲：`geometry.rotate_scale` 增加约 3 px 安全边距。
- 仿制图章整块夹取导致 donor 漂移：`retouch._apply_one` 改为逐像素固定偏移 donor + valid 掩码。
- 镜像 + 裁剪时原片对比错位：`_refresh_raw_preview_geometry` cache key 纳入 Mirror，并先镜像原片再套几何。
- 修复 / 裁剪模式误触画布框选放大：`onCanvasZoomPointerDown` 对 `state.tool` / `state.densityPicker` 早退。
- 图库重建丢失虚拟副本 / 历史 / 快照：`_load_library` 保留并从 `library_id` 恢复，增加上限清洗与节流保存定时尾写。
- 模板占位符前导空白导致漏译：`i18n.js` 的 `translateCore` 递归翻译前剥离首尾空白。

### 测试与验证

- **单元测试**：Windows 11 本机 `pytest tests` → **124 passed, 2 skipped, 18 subtests passed**（`tests/test_features_v48919.py` 7 项及 `test_library_modern.py`、`test_web.py` 扩展）。
- **真实浏览器**：`tools/ui_smoke.py` **83 / 83 通过**；五大功能检查 `.build/ui_feat5_check.py` **31 passed, 0 failed**；八语言新功能面板漏译检查 **0 处**；`node --check app.js / i18n.js` 通过。
- **截图**：`assets/screenshots/` 共 **37 张**：34 张 `4.8.9.1.9` 当前界面与功能截图（新增 `25_crop_angle.png`、`26_crop_result.png`、`27_repair_heal.png`、`28_repair_clone.png`、`29_history_panel.png`、`30_history_snapshots.png`、`31_virtual_copy.png`、`32_export_as_preview.png`、`33_batch_estimate.png`、`34_crop_dark.png`）+ 3 张安装 / 卸载向导截图；个人路径已遮盖。
- **Windows 产物（4.8.9.1.9）**：重新构建 `FlexColor_Reborn_Setup_v4.8.9.1.9.exe`（52,392,448 B，SHA-256 `206dea2220f45ba6dd1745ab88594c8e047155b3276fe9390116ce6eff4c4ad4`）、`FlexColor_Reborn_Portable_v4.8.9.1.9.exe`（52,220,008 B，SHA-256 `853ec9b7ed6f753c82b8570aef7439a260ebe0e220ecfc3c79d91bb005e3055c`）、`FlexColor_Reborn_Portable_v4.8.9.1.9.zip`（52,155,788 B，SHA-256 `650d2c9a6b52b2e805c6e62581e10238f6443f900c1fe2cae989443e0ab36a8a`，125 条目 ZIP 完整性与顶层目录校验通过）；PE 版本资源均为 `4.8.9.1.9`。静默安装版、单文件便携版、文件夹便携版 E2E 均通过，验证版本、裁剪 / 透视、修复笔刷、历史 / 快照、同卷参数、虚拟副本、Export As 预览与批量估算、真实单张 / 批量导出与原始预览；静默卸载后目录与卸载注册表项清理干净。
- **macOS（4.8.13.8）**：按要求本轮不推送、不触发 CI；已同步 `fcr/__init__.py`、`tools/build_macos.py`、`tools/macos_smoke.py` 与文档中的版本号，macOS 双架构安装包待下次明确发布时构建并验收。

## [macOS 4.8.13.7 / Windows 4.8.9.1.8] — 2026-12-22

**画布直接框选缩放 · 指针锚点滚轮缩放 · 空格拖动平移**：按「保留原版哈苏 FlexColor 4.8 / Windows 7 经典老电脑外观，只现代化使用逻辑」的约定，把缩放从右键菜单 / 按钮升级为直接画布手势。Windows 版递增至 **`4.8.9.1.8`**、macOS 版递增至 **`4.8.13.7`**；本轮按要求不推送 GitHub、不创建 Release，Windows 安装包 / 便携版已在本地重新构建并验收，macOS 产物待下次发布时由 `Build macOS` 工作流构建。

### 新增与改进

- **画布左键框选放大**：在照片上按住左键拖出选区，实时显示选区框与目标倍率标签（`#zoom-marquee` / `#zoom-marquee-label`）；松开后按选区尺寸计算目标倍率并自动把选区中心滚动到视口中心（上限 600%，下限适应窗口）。小于 6 px 的误触忽略，`Esc` 取消框选；取样灰点、拖动灰点标记、分屏分割线、对比条按钮、右键菜单与空格平移均不被抢占。
- **滚轮以指针为锚点缩放**：预览区滚轮缩放（`onCanvasWheel`），通过缩放前记录指针下的归一化画面坐标、布局后回滚滚动条实现锚点稳定；从适应窗口缩小方向滚轮保持适应，放大后反向滚轮回到适应窗口。指针缩放、按钮缩放（`setZoom` / `zoomBy`）与右键菜单缩放均保持视口中心锚点。
- **空格 / 中键拖动平移与双击切换**：放大后按住空格拖动（`spacePan` + `beginPanDrag` / `endPanDrag`）或按住鼠标中键拖动平移画面，松手恢复十字光标；画布双击在适应窗口与 100% 之间切换（`onCanvasDblClick`，从适应进入 100% 时以双击位置为锚点）。`Esc`、窗口失焦与指针取消均会清理拖动状态。
- **八语言与经典外观**：`index.html` 预览缩放 tooltip 更新为手势说明并同步 zh-TW / en / ja / ar / fr / ru / es 七种目标语言（`i18n-data.js` 7 × 1005 条 strings + 13 blocks）；新增 `.zoom-marquee` / `.zoom-marquee-label` 与 `body.canvas-panning` 抓取光标，沿用经典 Win7 虚线框与浅灰标签样式，不改整体 UI 结构。
- **测试**：`tools/ui_smoke.py` 新增 4 项真实 CDP 鼠标 / 键盘检查（框选选区与倍率标签、松开放大并居中、空格拖动平移、滚轮锚点缩放并回到适应窗口、双击切换适应 / 100%），由 79 项增至 **83 项**；`tests/test_library_modern.py` 扩展静态契约 token；`assets/screenshots/` 新增 `23_zoom_marquee.png`、`24_zoom_box_result.png`（共 27 张：24 张当前界面 + 3 张安装 / 卸载向导截图）。

### 测试与验证

- **单元测试**：Windows 11 本机 `pytest tests` → **110 passed, 2 skipped**（112 项）；`tests/test_library_modern.py` 8 项全部通过；`node --check` 通过 `app.js`、`i18n.js`、`i18n-data.js`。
- **真实浏览器 UI 冒烟**：`tools/ui_smoke.py` → **83 / 83 通过**，无未捕获 JS 异常，24 张当前 `4.8.9.1.8` 界面截图；框选选区宽 225 × 高 169 px、目标倍率 259%，松开后选区中心与视口中心偏差 < 1 px，空格拖动滚动量 +70 / +45 px，滚轮缩放锚点偏差 ≤ 1 px，双击 100% ↔ 适应均通过。
- **多语言**：无头 Edge 八语言 E2E 输出 `E2E OK`；`i18n-data.js` 为 7 个目标语言 × 1005 条 strings + 13 个 blocks；新缩放提示七种语言逐条核对。
- **Windows 产物（4.8.9.1.8）**：重新构建 `FlexColor_Reborn_Setup_v4.8.9.1.8.exe`（52,285,952 B，SHA-256 `aad74a56e65cc28769aa0bcc53538a7000e5db6bf53eb1cb8b000e4ef28b6b07`）、`FlexColor_Reborn_Portable_v4.8.9.1.8.exe`（52,119,499 B，SHA-256 `5ee5c7b9d2ef2b0c2d33fe39b9affe5a7ae25bce1fdba2bb81dadabc202928a7`）、`FlexColor_Reborn_Portable_v4.8.9.1.8.zip`（52,050,714 B，SHA-256 `ebbd1e969192c027cc817767feb3f12d336b81ca6954e13670a3e30cbea3d664`，125 条目 ZIP 完整性与顶层目录校验通过）；PE 版本资源均为 `4.8.9.1.8`。静默安装版、单文件便携版、文件夹便携版 E2E 均通过，验证版本、缩放静态资源、i18n、图库标记、单张 / 批量导出与原始预览；静默卸载后目录与卸载注册表项清理干净。
- **macOS（4.8.13.7）**：按要求本轮不推送、不触发 CI；已同步 `fcr/__init__.py`、`tools/build_macos.py`、`tools/macos_smoke.py` 与文档中的版本号，macOS 双架构安装包待下次明确发布时构建并验收。

## [macOS 4.8.13.6 / Windows 4.8.9.1.7] — 2026-12-22

**前后对比 · Camera Raw 风格右键菜单 · 像素蛋糕式胶片条**：按「保留原版哈苏 FlexColor 4.8 / Windows 7 经典老电脑外观，只现代化使用逻辑」的约定，新增三项工作流功能。调研阶段参考了 GitHub `sneas/img-comparison-slider`（885 stars）的前后对比交互、Adobe Camera Raw 预览区与 Filmstrip 右键菜单、像素蛋糕帮助中心底部缩略图区以及 Lightroom Classic Filmstrip 的工作流；未引入外部代码或素材，全部以零依赖原生 JS / CSS 按经典 Win7 控件样式实现。Windows 版递增至 **`4.8.9.1.7`**、macOS 版递增至 **`4.8.13.6`**，GitHub Release 标签 **`v4.8.13.6`**。

### 新增与改进

- **调色前后对比**：`fcr/web/index.html` 画布顶部新增 `#compare-bar` 三段对比条「原片 / 分屏 / 成片」，左栏保留并强化「查看原片 / 分屏对比」切换；「查看」菜单新增 `before` / `split` 命令。`fcr/web/app.js` 新增 `setCompareMode` 与 `beginCompareHold` / `endCompareHold`：原片使用 `/api/raw_preview.jpg` 未校正预览，分屏视图左原片右成片；按住 `\` 临时看原片全幅、松开恢复此前模式。对比仅改变预览，不写回调色参数或图库数据。
- **Camera Raw 风格右键菜单**：新增 `#ctx-menu` 经典 Win7 弹出菜单，画布右键提供适应窗口 / 实际像素 100% / 放大 / 缩小、查看原片 / 分屏对比 / 查看成片、自动色阶 / 自动去色罩、重置为原设置、导出当前照片、另存为 3F、0–5 星、留用 / 排除旗标、五色色标与清除、在资源管理器中显示、复制文件路径；缩略图右键提供打开、批量导出、同一套星级 / 旗标 / 色标、定位文件、复制路径与从图库移除（不删源文件）。菜单使用 `openContextMenu` / `closeContextMenu` / `handleCtxAction`，打开时夹紧到视口内，关闭 / 缩放 / 滚动 / 失焦自动收起；点击菜单项前先关闭菜单，避免快捷键改标记后旧菜单残留。
- **像素蛋糕式胶片条**：`renderFilmstrip` 升级为卡片式缩略图，显示可点击五星星级、留用 / 排除旗标、五色色标圆点、已调整徽标与已导出徽标；头部新增「全部 / 已调整 / 留用 / 已导出」筛选（`fsVisibleLibrary` / `setFsFilter`）、「图库顺序 / 文件名 / 星级优先 / 已调整优先」排序（`setFsSort`）与左右滚动按钮（`scrollFilmstrip`）。快捷键新增 `P` 留用、`X` 排除、`U` 清除旗标、`0–5` 星级、`6–9` 色标（`6` 清除）、按住 `\` 看原片；窗口尺寸变化、失焦、滚动时自动收起右键菜单。
- **图库标记持久化与导出联动**：`fcr/server.py` 图库条目新增 `rating`（0–5）、`flag`（`"" / pick / reject`）、`color_label`（`"" / red / yellow / green / blue / purple`）、`exported`（bool），`_load_library` / `_upsert_entry` / `_library_public` 读写这些字段并保持 schema 1；新增 `mark_library_item` 与 `POST /api/library/mark`，严格校验星级为 0–5 整数（2.5、6、-1、`true` 均返回 400）、旗标 / 色标限定枚举，未知条目返回 404，清除归一化为空串；单张导出与批量导出成功后自动将对应条目标记为 `exported=true` 并落盘。`reveal_path` 增加 `select_file` 参数，`/api/reveal` 传 `select_file=true` 时 Windows 使用 `explorer.exe /select, <file>`、macOS 使用 `open -R`。
- **八语言与 RTL 同步**：`build_catalog.py` 新增约 75 条对比、右键菜单、胶片条与快捷键文案的 zh-TW / en / ja / ar / fr / ru / es 人工翻译并重建 `i18n-data.js`（7 个目标语言 × 1004 条 strings + 13 个 blocks）；阿拉伯语 RTL 下胶片条、对比控件与右键菜单镜像适配。修复多语言长文案溢出：`.ctx-menu` 固定 `width: 272px` 并限制 `max-width: calc(100vw - 8px)`，菜单项加 `title` 防截断丢失；标记行标签 `flex:1 1 auto; min-width:0` 省略，清除旗标 / 色标按钮改用通用符号 `∅`（保留翻译后的 `title` 与 `aria-label`），解决法语 / 阿语标记行溢出与控件重叠；胶片栏头部响应式断点调整为 1500px。
- **测试**：`tests/test_library_modern.py` 扩展静态契约 token（对比控件、胶片条筛选 / 排序 / 滚动、右键菜单、新 API 与快捷键）并新增 `test_07_library_marks_exported_and_reveal_select`，覆盖初始字段、标记写入与持久化、清除归一化、非法值 400、未知 id 404、导出自动 `exported=true` 落盘、`/api/reveal` `select_file=true` 调用系统命令；`tools/ui_smoke.py` 新增 10 项检查与「批量导出后两张缩略图均出现 `.fs-exported` 徽标且服务端 `exported=True`」断言。

### 测试与验证

- **单元测试**：Windows 11 本机 `pytest tests` → **110 passed, 2 skipped**（112 项）；`tests/test_library_modern.py` 8 项全部通过；`node --check` 通过 `app.js`、`i18n.js`、`i18n-data.js`。
- **真实浏览器 UI 冒烟**：`tools/ui_smoke.py` → **79 / 79 通过**，无未捕获 JS 异常，22 张当前 `4.8.9.1.7` 界面截图（含 `17_compare_original.png`、`17_context_menu_canvas.png`、`17_filmstrip_marks.png`）；`assets/screenshots/` 共 25 张（另 3 张为更新后的安装 / 完成 / 卸载向导截图）。
- **多语言与布局**：无头 Edge 八语言 E2E 输出 `E2E OK`；1600 / 1360 px 宽度下俄语、阿拉伯语、法语界面检查胶片栏头部无溢出、右键菜单位于视口内（272×407 px）且标记行不截断、不重叠，阿拉伯语 RTL 镜像正常。
- **Windows 产物**：重新构建 `FlexColor_Reborn_Setup_v4.8.9.1.7.exe`、`FlexColor_Reborn_Portable_v4.8.9.1.7.exe`、`FlexColor_Reborn_Portable_v4.8.9.1.7.zip`；静默安装版与单文件便携版实测 `/api/state` 版本 `4.8.9.1.7`、新标记接口和三项新功能资源正常，静默卸载清理干净。macOS arm64 / x64 由 `Build macOS` 工作流构建、签名与冒烟；Release 全部附件实际下载校验 SHA-256、ZIP 结构与下载链接。
- **版本号同步**：`fcr/__init__.py`、`tools/version_info.txt`、`tools/installer/Setup.cs`、`Uninstall.cs`、`tools/build_macos.py`、`tools/macos_smoke.py`、`tests/test_library_modern.py`、Issue 模板、README（中英）、`SECURITY.md`、`docs/ARCHITECTURE.md`、`docs/COMPATIBILITY.md` 与当前版本条目同步更新；历史 Release 条目保持原样。

## [macOS 4.8.13.5 / Windows 4.8.9.1.6] — 2026-12-22

**16-bit PNG 无损导出补全版**：用户指出 PNG 导出也只支持 8-bit 后，解除 PNG 16-bit 限制。PNG 规范只定义每通道 8 / 16-bit（没有原生 10-bit），而 Pillow 不能直接写出 16-bit RGB PNG；本版新增零依赖 `fcr/pngio.py` 按 PNG 规范写出大端 16-bit RGB / 灰度样本（IHDR `bit_depth=16`、`color_type=2/0`）、sRGB ICC（iCCP）、DPI（pHYs）与流式分块 IDAT。Windows 版递增至 **`4.8.9.1.6`**、macOS 版递增至 **`4.8.13.5`**，GitHub Release 标签 **`v4.8.13.5`**。

### 新增与改进

- **16-bit PNG 写出器**：新增 `fcr/pngio.py`（`write_png16()` 与 `png_header()` 诊断工具）。支持 H×W 灰度或 H×W×3 RGB、uint16 / 浮点输入裁剪取整、大端 16-bit 样本、每行 None filter、CRC、iCCP、pHYs、zlib 流式多 IDAT 写出；文件先写临时文件再原子替换，异常自动清理。
- **单张、批量与 CLI 导出**：`fcr/server.py` 的 `export_image()` 与 `fcr/cli.py` 的 `develop` 在 `format=png, bits=16` 时走 `pngio.write_png16()`，`bits` 返回 16、`note` 提示每通道 16-bit 无损与体积；`batch_export()` 直接复用同一路径。JPEG 仍固定 8-bit，提示改为「16-bit 请选择 TIFF 或 PNG」；PNG 8-bit 继续走 Pillow。
- **界面与交互**：`fcr/web/app.js` 的单张输出面板与批量导出弹窗中，16-bit 只在 JPEG 下禁用，PNG 可选 8 / 16-bit；从 PNG 16-bit 切回 JPEG 自动回落 8-bit 并禁用 16-bit；提示与按钮摘要同步显示 PNG 16-bit。`fcr/web/index.html` 的静态提示、关于对话框能力/边界说明与帮助第八节同步改为 TIFF / PNG 8 / 16-bit。
- **八语言同步**：`build_catalog.py` 新增 11 条导出文案人工翻译（zh-TW / en / ja / ar / fr / ru / es），并更新帮助 `help-s8` 16-bit 条目；重建后的 `i18n-data.js` 为 7 目标语言 × 941 条 strings + 13 blocks，无结构警告。
- **测试**：新增 `tests/test_png16.py`（RGB / 灰度字节级回读、ICC / DPI 块、CRC、浮点裁剪、无效形状拒绝）；`tests/test_web.py` 扩展 PNG 16-bit RGB 与灰度 API 检查（`bits=16`、`icc`、IHDR 位深/颜色类型、体积大于 8-bit）；`tools/ui_smoke.py` 新增批量导出 PNG 16-bit 可选与切回 JPEG 自动 8-bit 检查。

### 测试与验证

- **单元测试**：Windows 11 本机 `pytest tests` → **109 passed, 2 skipped**；`node --check` 通过 `app.js`、`i18n.js`、`i18n-data.js`。
- **CLI**：`python -m fcr develop examples/demo_848.fff --format png --bits 8` → 4.75 MB；`--bits 16` → 17.90 MB，IHDR `bit_depth=16 / color_type=2 / channels=3`。
- **真实浏览器 UI 冒烟**：`tools/ui_smoke.py` → **69 / 69 通过**，无未捕获 JS 异常，19 张当前 `4.8.9.1.6` 截图（含 PNG 16-bit 可选与 JPEG 16-bit 禁用检查）。
- **多语言 E2E**：无头 Edge 八语言切换输出 `E2E OK`；新增 11 条导出文案与帮助 `help-s8` 在 7 个目标语言中全部存在且无占位符缺失。
- **Windows 产物**：重新构建 `FlexColor_Reborn_Setup_v4.8.9.1.6.exe`、`FlexColor_Reborn_Portable_v4.8.9.1.6.exe`、`FlexColor_Reborn_Portable_v4.8.9.1.6.zip`；静默安装版与单文件便携版实测 `/api/state` 版本 `4.8.9.1.6`，通过 `/api/export` 导出 16-bit PNG 校验 IHDR 位深 16 / RGB，静默卸载清理干净。macOS arm64 / x64 由 `Build macOS` 工作流构建、签名与冒烟；Release 全部附件实际下载校验 SHA-256、ZIP 结构与下载链接。
- **版本号同步**：`fcr/__init__.py`、`tools/version_info.txt`、`tools/installer/Setup.cs`、`Uninstall.cs`、`tools/build_macos.py`、`tools/macos_smoke.py`、`tests/test_library_modern.py`、Issue 模板、README（中英）、`SECURITY.md`、`docs/ARCHITECTURE.md`、`docs/COMPATIBILITY.md` 与当前版本条目同步更新；历史 Release 条目保持原样。

## [macOS 4.8.13.4 / Windows 4.8.9.1.5] — 2026-12-22

**灰点连续拖动实时预览版**：改进「去色罩 → 吸取灰点」交互——点击或按住画面拖动灰点即可连续改变取样位置，松开后仍保持取样模式，可继续点击或拖动其他位置反复测试去色罩效果，按 `Esc` 或再次点击「吸取灰点」才退出；黄色十字灰点标记本身也可直接按住拖动实时预览。Windows 版递增至 **`4.8.9.1.5`**、macOS 版递增至 **`4.8.13.4`**，GitHub Release 标签 **`v4.8.13.4`**。

### 新增与改进

- **灰点连续拖动取样**：`densityPicker === 'gray'` 取样后不再自动退出；画面上点击/拖动可实时移动黄色十字灰点；即使未开启取样模式，直接按住黄色十字标记也可拖动。按 `Esc` 取消拖动并恢复拖动前灰点（无原灰点时清除），按 `Esc` 或再次点击「吸取灰点」退出取样模式。
- **半分辨率实时预览**：`fcr/server.py` 为 `AppState` 新增 `live_raw_preview` 缓存与 `_render_preview_live()`；`POST /api/density/sample` 支持 `live=true`（仅灰点）——仍用全分辨率 `base_raw_preview` 计算灰点取样值，但渲染/JPEG 编码（质量 82）在半分辨率预览上完成，并跳过直方图、统计、缩略图与图库落盘，`preview_size` 仍上报全尺寸保持布局稳定；松开后自动请求全分辨率并保存最终灰点。
- **前端 latest-wins 队列与状态保护**：`fcr/web/app.js` 拖动期间通过串行队列只保留最新坐标（实测约 85–90 ms/次），等待在途 live 请求完成后再发最终全分辨率请求，避免旧预览覆盖最终灰点；无效区域返回 400 时在按钮下方显示行内警告 `.warn`，不弹 toast 污染状态；松开仍无效则恢复上一个有效灰点位置。`fcr/web/app.css` 新增灰点标记可拖动/悬停/拖动高亮与警告色。
- **文案与八语言同步**：`fcr/web/index.html`、`app.js` 更新去色罩提示与按钮 title；`i18n-data.js` 由 `build_catalog.py` 重建，新增 14 条灰点拖动相关文案的 zh-TW / en / ja / ar / fr / ru / es 翻译（7 语言 × 930 条 strings）。
- **测试**：`tests/test_density.py` 新增 `test_appstate_gray_live_preview_uses_half_res_and_keeps_full_sample`（live 返回全尺寸 `preview_size` 但实际 JPEG 700×525，最终请求后灰点一致且 JPEG 回 1400×1050）；`tools/ui_smoke.py` 新增 3 项灰点拖动检查。

### 测试与验证

- **单元测试**：Windows 11 本机 `pytest tests` → **106 passed, 2 skipped**；`node --check` 通过 `app.js`、`i18n.js`、`i18n-data.js`。
- **真实浏览器 UI 冒烟**：`tools/ui_smoke.py` → **68 / 68 通过**，无未捕获 JS 异常，19 张当前 `4.8.9.1.5` 截图。
- **真实鼠标 E2E**：CDP `Input.dispatchMouseEvent` 验证按住拖动时 live 半分辨率预览、松开回全分辨率并保持 `density-picking`、退出模式后直接拖黄色标记、拖动中 `Esc` 恢复前灰点、拖至过暗区域显示行内警告且状态不被污染，全程无 JS 错误。
- **多语言 E2E**：无头 Edge 八语言切换输出 `E2E OK`；新增灰点文案键在 7 个目标语言词典中全部存在。
- **Windows 产物**：重新构建 `FlexColor_Reborn_Setup_v4.8.9.1.5.exe`、`FlexColor_Reborn_Portable_v4.8.9.1.5.exe`、`FlexColor_Reborn_Portable_v4.8.9.1.5.zip`，安装版/便携版实测版本 `4.8.9.1.5` 并验收灰点拖动接口；macOS arm64 / x64 由 `Build macOS` 工作流构建、签名与冒烟，Release 全部附件实际下载校验 SHA-256、ZIP 结构与下载链接。
- **版本号同步**：`fcr/__init__.py`、`tools/version_info.txt`、`tools/installer/Setup.cs`、`Uninstall.cs`、`tools/build_macos.py`、`tools/macos_smoke.py`、`tests/test_library_modern.py`、Issue 模板、README（中英）、`SECURITY.md`、`docs/ARCHITECTURE.md`、`docs/COMPATIBILITY.md` 与当前版本条目同步更新；历史 Release 条目保持原样。

## [macOS 4.8.13.3 / Windows 4.8.9.1.4] — 2026-12-21

**八语言界面本地化版**：在保留原版 FlexColor / Windows 7 经典老电脑外观与既有操作逻辑的前提下，界面新增 **联合国六种官方语言 + 繁体中文 + 日语** 共 8 种语言切换：简体中文 `zh-CN`（默认源语言）、繁體中文 `zh-TW`、English `en`、日本語 `ja`、العربية `ar`、Français `fr`、Русский `ru`、Español `es`。Windows 版递增至 **`4.8.9.1.4`**、macOS 版递增至 **`4.8.13.3`**，GitHub Release 标签 **`v4.8.13.3`**。

### 新增

- **界面语言切换与持久化**：菜单栏右侧新增语言选择器（各语言原生名称）；切换立即生效、无需刷新，写入 `localStorage['fcr.lang']` 与服务端 `library.json` 的 `ui_language` 字段，重启自动恢复。
- **服务端语言状态**：`fcr/server.py` 新增 `UI_LANGUAGES` 白名单、`StateStore.ui_language` 与 `POST /api/language`（兼容 `language` / `lang` / `ui_language` 字段与 `zh`、`zh-Hant`、`en-US` 等别名），`/api/state` 返回 `ui_language`；不支持的语言返回 HTTP 400 且不改状态。
- **零依赖本地化引擎**：新增 `fcr/web/i18n.js` 与 `fcr/web/i18n-data.js`；覆盖 910+ 条界面文案与 13 个帮助文档整块（`data-i18n-block`），通过 `MutationObserver` 自动翻译动态 toast、状态与弹窗文案；画布提示文本接入 `FCRI18N.t()`；版本页脚「洁净室重写」拆分为独立可翻译节点，修复版本号注入后整串匹配失败残留中文的问题。
- **阿拉伯语 RTL 与多语言布局适配**：`<html lang dir data-lang>` 随语言更新，阿拉伯语切换为 `rtl` 镜像布局（菜单、面板、表格右对齐，数字/滑块/URL/代码保持 LTR）；非简体中文下标签页自动换行、参数栏标签自适应宽度、俄语顶部按钮与 RTL 下拉箭头单独适配，简体中文原布局不变。
- **翻译词典**：核心界面术语（菜单、主题、去色罩/密度引擎、同卷设置、显影/成片、图库计数、常用按钮）采用人工覆盖，长帮助正文由机器翻译 + 术语保护与后处理生成；构建阶段校验全部帮助块标签序列一致、无占位符残留。

### 修复

- **批量导出进度条竞态**：`setProgressUi()` 在导出完成后仍会收到已停止轮询返回的过期 `/api/progress` 响应并重新显示 `#batch-progress`，导致结果卡被遮住 / 自动化等待超时。现为进度轮询增加序列号，停止后丢弃过期响应，且仅在 `p.running` 时显示导出进度条；`tools/ui_smoke.py` 批量导出检查恢复通过。

### 测试与验证

- **单元测试**：Windows 11 本机 `pytest tests` → **105 passed, 2 skipped**；`tests/test_web.py` 新增静态资源/8 语言选择器契约测试与 `/api/language` 切换、别名归一、非法值 400、`library.json` 持久化测试。
- **语法检查**：`node --check` 通过 `i18n.js`、`i18n-data.js`、`app.js`；`server.py` `ast.parse` 通过。
- **无头 Edge E2E**：循环切换 8 种语言，验证 `html lang/dir`、首个菜单译文、阿拉伯语 RTL、帮助块与词典无 `[[n]]` 残留、`localStorage` 与服务端状态同步、法语刷新后保持、动态 toast 经 `MutationObserver` 翻译为法语、阿拉伯语帮助表头/toast 模板/画布文案；输出 `E2E OK`。
- **真实浏览器 UI 冒烟**：`tools/ui_smoke.py` → **65 / 65 通过**，无未捕获 JS 异常，19 张当前 `4.8.9.1.4` 界面截图（关于框/页脚显示 `v4.8.9.1.4`，批量导出结果卡正常）。
- **多语言界面截图**：`zh-CN / en / ru / ar / ja` 五种语言 1360×900 无头 Edge 截图与横向溢出检查 `bad: []`；英文/俄文/阿拉伯语右侧标签换行不截断，俄语顶部按钮不再截断，阿拉伯语 RTL 镜像正常，版本页脚全部译文正常、无中文残留。
- **Windows 产物**：重新构建 `FlexColor_Reborn_Setup_v4.8.9.1.4.exe`、`FlexColor_Reborn_Portable_v4.8.9.1.4.exe`、`FlexColor_Reborn_Portable_v4.8.9.1.4.zip`；单文件便携版与静默安装后的安装版均实测 `/api/state` 版本 `4.8.9.1.4`、含 `i18n.js`/`i18n-data.js`、`POST /api/language fr` 生效并写入 `library.json`，静默卸载清理干净。
- **版本号同步**：`fcr/__init__.py`、`tools/version_info.txt`、`tools/installer/Setup.cs`、`Uninstall.cs`、`tools/build_macos.py`、`tools/macos_smoke.py`、`tests/test_library_modern.py`、Issue 模板、README（中英）、`SECURITY.md`、`docs/ARCHITECTURE.md`、`docs/COMPATIBILITY.md` 与当前版本条目同步更新；历史 Release 条目保持原样。

## [macOS 4.8.13.2 / Windows 4.8.9.1.3] — 2026-12-21

**macOS 第三方工具复审修复版**：修复 v4.8.13.1 静态复审发现的两个问题；Windows 版仍为 `4.8.9.1.3`（沿用已验收产物），macOS 版递增为 **`4.8.13.2`**（哈苏官方 macOS 最终版 4.8.13 加一位），GitHub Release 标签 **`v4.8.13.2`**。

### 修复

- **P1 — macOS 最低系统版本冲突**：v4.8.13.1 的 `Info.plist` 声明 macOS 11.0，但 CI 在较新 macOS runner 上默认选中了 `numpy-2.5.5` 的 `macosx_14_0_arm64` / `macosx_14_0_x86_64` wheel，13 个扩展（含核心 `numpy._core._multiarray_umath`）实际要求 macOS 14.0。`.github/workflows/build-macos.yml` 现按架构通过 `pip download --platform` 强制安装最低部署目标 wheel（arm64：`macosx_11_0_arm64`；x64：`macosx_10_13_x86_64`，两个 wheel 内各 19 个 `.so` 实测最低版本分别为 11.0 / 10.13）。`tools/build_macos.py` 新增 `verify_bundle_min_macos()`：用 `otool -l` 遍历 `.app` 内全部 Mach-O 并解析 `LC_BUILD_VERSION.minos` / `LC_VERSION_MIN_MACOSX.version`，任何二进制高于 `MIN_MACOS=11.0` 即中止构建；`tools/macos_smoke.py` 同时断言 `Info.plist` 的 `LSMinimumSystemVersion=11.0`。
- **P2 — `SHA256SUMS.txt` CRLF 行尾**：新增 `tools/make_checksums.py`，以 UTF-8 + LF 字节写合并校验和，Linux / macOS 可直接 `sha256sum -c`；`tools/build_macos.py` 的每架构 `SHA256SUMS_macOS_<arch>.txt` 也显式使用 `newline="\n"`。
- **测试与文档同步**：`tests/test_macos.py` 新增 `otool -l` 解析测试（确认忽略 `LC_SOURCE_VERSION` 的 `version` 字段）与 `make_checksums.py` LF 输出测试；`tests/test_library_modern.py`、`tools/build_macos.py`、`tools/macos_smoke.py`、`fcr/__init__.py`、README（中英）、`SECURITY.md`、`docs/ARCHITECTURE.md`、`docs/COMPATIBILITY.md`、Issue 模板统一更新为 macOS `4.8.13.2`。

### 验证

- Windows 11 本机：`python -m unittest discover -s tests` → **105 项运行：103 通过、2 跳过**；`tests/test_macos.py` 20 项通过（1 项 POSIX flock 跳过）；本地验证两条 `pip download --platform` 命令均可取到目标 NumPy 2.5.5 wheel。
- macOS arm64 / x64：由 `Build macOS` 工作流重新构建、ad-hoc 签名、无浏览器冒烟，`Info.plist` / `/api/state` 版本 `4.8.13.2`，全包 Mach-O 最低版本检查 ≤ 11.0。
- Release `v4.8.13.2` 全部附件实际下载核对 SHA-256、ZIP 结构、下载链接与 `SHA256SUMS.txt`（LF）校验；历史 Release `v4.8.13.1` 及更早条目保持原样。

## [macOS 4.8.13.1 / Windows 4.8.9.1.3] — 2026-12-21

**分平台版本号同步**：依据哈苏官网 FlexColor 下载目录，Windows 官方最终版为 `4.8.9.1`，macOS 官方最终版为 `4.8.13`。本版按平台分别沿用官方版本线并追加一位：Windows 版 **`4.8.9.1.3`**、macOS 版 **`4.8.13.1`**；GitHub Release 标签 **`v4.8.13.1`**，同一 Release 同时提供 Windows 4.8.9.1.3 与 macOS 4.8.13.1 产物。历史 Release `v4.8.9.1.1`、`v4.8.9.1.2`、`v4.8.9.1.3` 与历史条目保持原样。

### 变更

- `fcr/__init__.py` 新增 `WINDOWS_VERSION` / `MACOS_VERSION` 与 `version_for_platform()`；`__version__` 按运行平台返回对应版本号，界面页脚 / 关于框、CLI、API、桌面日志与窗口标题自动同步。
- `fcr/server.py` 对首页注入 `{{APP_VERSION}}`；`fcr/web/index.html` 使用平台版本占位符，`app.js` 不再硬编码旧的 `1.4.0` 回退版本。
- `pyproject.toml` 改为 `dynamic = ["version"]` 并从 `fcr.__version__` 读取；Windows 安装包 / 便携版与 PE 资源保持 `4.8.9.1.3`；macOS 构建脚本、`Info.plist`、DMG / ZIP 文件名使用 `4.8.13.1`。
- `tests/test_library_modern.py`、`tools/ui_smoke.py`、`tools/macos_smoke.py` 按平台核对版本号；README、英文 README、`docs/ARCHITECTURE.md`、`docs/COMPATIBILITY.md`、`SECURITY.md`、Issue 模板同步双平台版本说明。

### 验证

- Windows 11 本机单元测试 **103 项：101 通过、2 跳过**；真实浏览器 UI 冒烟 **65 / 65 通过**（关于框与页脚显示 `v4.8.9.1.3`，19 张截图）；Windows 安装 / 卸载 / 便携版 E2E 验收通过。
- macOS arm64 / x64 由 `Build macOS` 工作流构建、ad-hoc 签名与无浏览器冒烟，`Info.plist` 与 `/api/state` 版本均为 `4.8.13.1`。
- Release 全部附件实际下载核对 SHA-256、ZIP 结构与下载链接。

## [4.8.9.1.3] — 2026-12-21

**统一版本号发布**：本地应用（`fcr.__version__`、界面页脚与关于对话框、CLI/API、`pyproject.toml`）、Windows 安装包 / 便携版文件名与 PE 版本资源、安装与卸载向导（注册表 `DisplayName` / `DisplayVersion`）、macOS `Info.plist`、文档以及 GitHub Release 标签全部统一为 **`4.8.9.1.3` / `v4.8.9.1.3`**，不再使用独立的 `1.4.x` 内部版本号。功能与 1.4.4（Release `v4.8.9.1.2`）一致，差异仅为版本号统一与重新构建。

### 变更

- `fcr/__init__.py`、`pyproject.toml`、`fcr/web/index.html`、`tests/test_library_modern.py`、`tools/ui_smoke.py` 统一为 `4.8.9.1.3` / `v4.8.9.1.3`。
- Windows 版本资源（`tools/version_info.txt`、`tools/installer/Setup.cs`、`Uninstall.cs`）：PE / .NET 的 4 段定长数值字段（`filevers` / `prodvers` / `AssemblyVersion`）固定为 `4.8.9.1`；`FileVersion` / `ProductVersion` 字符串、`AssemblyFileVersion`、`AssemblyInformationalVersion`、安装界面与 `DisplayVersion` 均为完整 `4.8.9.1.3`。
- 文档（`README.md`、`README.en.md`、`docs/ARCHITECTURE.md`、`docs/COMPATIBILITY.md`、`SECURITY.md`）同步统一版本号与产物文件名；英文 README 下载表改为文件名 / 平台并指向 Release 的 `SHA256SUMS.txt`，避免在源码中固化产物大小与哈希。
- 历史 Release `v4.8.9.1.1`、`v4.8.9.1.2` 与历史条目保持原样，不覆盖、不删除。

### 验证

- Windows 11 本机全量单元测试 **103 项：101 通过、2 跳过**；Windows 安装 / 卸载 / 便携版实际构建并验收；macOS arm64 / x64 由 `Build macOS` 工作流重新构建、签名、冒烟并校验产物；全部 Release 附件实际下载核对 SHA-256。

## [1.4.4] — 2026-12-21

新增 macOS 本地安装版（Apple Silicon arm64 + Intel x64），Windows 版同步重建为 1.4.4；公开 Release 标签 **v4.8.9.1.2**。界面、经典 FlexColor / Win7 风格与使用逻辑保持不变，显影 / 密度域 / 图库 / 导出算法与 1.4.3 相同。

### 新增：macOS 本地版

- **跨平台桌面壳（`fcr/desktop.py` 重写）**：`app_home()` 按平台选择数据目录（macOS `~/Library/Application Support/FlexColor Reborn`、Linux `XDG_DATA_HOME` 或 `~/.local/share`、Windows 保持 `%LOCALAPPDATA%`，便携版仍写 `FlexColor_Reborn_Data`）；资源探测兼容 PyInstaller macOS `.app` 的 `Contents/Resources` 与 `Contents/Frameworks`（`_MEIPASS`），`seed_root() / prepare_data_root()` 首次运行释放示例且不覆盖用户文件；Windows 保持命名互斥量单实例，macOS/Linux 改用 `fcntl.flock` 文件锁 `instance[-后缀].lock` 并写入 PID。
- **浏览器应用窗口**：macOS 依次探测 `/Applications` 与 `~/Applications` 下的 Google Chrome、Microsoft Edge、Brave Browser、Chromium、Vivaldi，使用 Chromium `--app=` 独立窗口并附加 `--use-mock-keychain --password-store=basic` 避免钥匙串弹窗；`FCR_BROWSER_EXE` 支持直接指定 `.app`（读取 `Info.plist` 的 `CFBundleExecutable`）。未找到 Chromium 系浏览器时 macOS 用 `open` 打开默认浏览器并弹出 `osascript` 提示框「使用完毕后点击「好」即可退出本地服务」；Linux 用 `shutil.which` 探测常见浏览器。
- **macOS 原生对话框（`fcr/dialogs.py`）**：新增 `_pick_macos` / `_pick_macos_dir`，通过 `osascript` 的 `choose file`（支持 `multiple selections allowed`，按行返回 POSIX 路径）与 `choose folder` 选择文件/文件夹；用户取消（退出码非 0）返回空，不依赖被打包排除的 tkinter，也不需要辅助功能权限。Windows 原生对话框逻辑保持不变。
- **系统主题（`fcr/server.py`）**：`system_prefers_dark()` 在 macOS 执行 `defaults read -g AppleInterfaceStyle`（返回 `Dark` 为深色，键不存在/非 0 退出视为浅色，2 秒超时，异常返回 None）；Windows 仍读取 `AppsUseLightTheme`。`/api/system-theme` 与 `/api/state.system_dark` 在 macOS 返回真实系统偏好。
- **macOS 快捷键与界面（`fcr/web/app.js`、`index.html`）**：新增 `IS_MAC` 检测，macOS 使用 ⌘（`metaKey`）触发 `⌘O` 导入、`⌘S` 另存 3F、`⌘E` 导出；`localizeShortcutLabels()` 在 Mac 上把菜单项 `.mi-key` 与按钮 `title` 中的 `Ctrl+` 动态显示为 `⌘`；Windows/Linux 仍为 Ctrl。帮助 FAQ 更新 macOS 说明并如实写明原厂 848 实机 SCSI 仅 Windows。
- **图标（`tools/make_icon.py`）**：拆分 `_render_icon()` / `build_icon_1024()`；保存 `assets/icon_1024.png`，macOS 上调用 `iconutil -c icns` 从 iconset（16–1024 @1x/@2x）生成 `assets/flexcolor_reborn.icns`；Windows 上跳过 `.icns` 但重新生成 256 PNG / ICO / favicon。
- **macOS 打包脚本（`tools/build_macos.py`，新增）**：PyInstaller onedir `--windowed --name "FlexColor Reborn"` 生成 `FlexColor Reborn.app`；写入 `Info.plist`（`CFBundleIdentifier=io.github.zhoumengyang17.flexcolor-reborn`、显示名、版本 1.4.4、`LSMinimumSystemVersion=11.0`、`CFBundleIconFile=flexcolor_reborn.icns`、`NSHighResolutionCapable`、`NSRequiresAquaSystemAppearance=False`），把 README / LICENSE / CHANGELOG / 文档复制到 `Contents/Resources`；`xattr -cr` 后 `codesign --force --deep --sign -` ad-hoc 签名并 `codesign --verify --deep --strict`；用 `ditto -c -k --sequesterRsrc --keepParent` 生成 `.zip`（保留符号链接与权限），用 `hdiutil create -format UDZO` 生成含 `Applications` 软链接的 `.dmg`，输出 `SHA256SUMS_macOS_<arch>.txt`；支持 `--arch arm64|x64`，非 macOS 默认拒绝运行。
- **macOS 无浏览器冒烟（`tools/macos_smoke.py`，新增）**：校验 `.app` 的 `Info.plist` / 图标 / 可执行文件，带 `--no-browser` 与临时 `FCR_DESKTOP_HOME` 启动，确认释放示例、`GET /`、`/static/app.js`、`/api/state`（版本、`system_dark` 为布尔值）、`/api/system-theme` 正常，并验证进程可正常终止。
- **CI（`.github/workflows/build-macos.yml`，新增）**：矩阵 `macos-latest`（arm64）与 `macos-15-intel`（x64）；安装依赖与 `pyinstaller==6.22.3`，运行全量单元测试，调用 `tools/build_macos.py --arch <arch>`，运行 `tools/macos_smoke.py`，检查 `file` / `lipo -archs` / `codesign --verify`、用 `ditto -x -k` 解压 zip 再次验签、`hdiutil imageinfo` 检查 dmg，并用 `actions/upload-artifact@v4` 上传 `.zip` / `.dmg` / `SHA256SUMS_macOS_*.txt`。`ci.yml` 单元测试矩阵增加 `macos-latest`。
- **文档**：README 新增 macOS 安装、Gatekeeper（ad-hoc 签名首次右键打开或 `xattr -dr com.apple.quarantine`）、快捷键、数据目录、构建命令与限制说明；`docs/COMPATIBILITY.md` 更新平台矩阵与 v1.4.4 验证记录；应用内帮助同步。

### 修复

- **同卷设置 ID 碰撞（`fcr/density.py`）**：`save_roll()` 的 ID 为毫秒时间戳，在极快连续保存（尤其 macOS 上同名覆盖）时同一毫秒会产生重复 ID，导致测试偶发失败或引用错乱；现在检测已有 ID 并自动追加 `_1`、`_2` 等后缀，保证每次保存都是唯一 ID。

### 测试与验证

- 新增 `tests/test_macos.py` 19 项（macOS 数据目录 / Linux XDG / 覆盖变量、macOS 浏览器候选、`.app` 覆盖解析、`--app` 参数与 `--use-mock-keychain`、默认浏览器回退与提示、示例释放不覆盖、POSIX 文件锁、`osascript` 多选/文件夹/取消/缺失、`defaults` 深浅色与超时、⌘ 快捷键与帮助/构建脚本/CI 静态契约）。
- `tests/test_web.py`、`tests/test_scanner.py` 的固件断言仅在提供 `FCR_FIRMWARE_DIR`（本机固件目录）时断言 R185；公开仓库不分发原厂固件时改为显式降级断言，保证 CI 在无固件环境可运行。
- Windows 11 本机全量单元测试运行 **103 项：101 通过、2 跳过**（其中 POSIX 文件锁 1 项在 macOS/Linux 上执行，因此 macOS 上为 102 通过、1 跳过）。macOS `.app` 构建、签名、冒烟与 zip/dmg 检查由真实 macOS runner 完成。
- Windows 版 1.4.4 安装包 / 便携版重新构建并与 macOS 产物一起发布到 `v4.8.9.1.2`；v4.8.9.1.1 与本地 1.4.3 历史产物不覆盖、不删除。

## [1.4.3] — 2026-12-21

去色罩灰点吸管（对应 Photoshop 色阶/曲线灰点流程）+ 画面标记 / 清除 + 原理帮助同步。继续保留原版 Hasselblad FlexColor / Windows 7 老电脑经典 UI 造型、三态主题与既有显影/图库/导出内核。

### 新增

- `fcr/density.py`：`DensityCorrection` 新增 `GrayPoint`、`GrayPointXY`、`HasGrayPoint`；`sample_patch(kind="gray")` 取预览小片三通道中位数并拒绝过暗/高光溢出（中文错误 → API 400）；`clear_gray_point()` 只清除灰点；`gray_point_state()` 按 Rec.709 亮度守恒推导三通道增益 \(g_c=\mathrm{clip}(Y/p_c,0.20,5.00)\)，Cineon10 用等效率值平移；`render_density()` 应用增益，`analyze()` 返回 `gray` 摘要。
- `fcr/server.py`：`density_sample` 支持 `kind="gray"` 与 Mirror 坐标翻转；新增 `density_clear_gray()` 与 `POST /api/density/gray/clear`。
- 界面：去色罩面板新增「吸取灰点」「清除灰点」、状态行 `#density-gray-status` 与画面黄色十字圆圈标记 `#gray-marker`；浅色/深色主题样式同步；内置帮助新增《可选补充：灰点吸管（对应 Photoshop 色阶/曲线流程）》，`docs/DENSITY_PRINCIPLES.md` 同步为十二节。
- 验证：Windows 本机单元测试 **85 项通过**；Edge headless + CDP 界面冒烟 **65 项通过**（19 张截图，新增 `22_density_gray_point.png`）；v1.4.3 Windows 安装/便携/E2E 验收通过（历史产物原样保留）。

## [1.4.2] — 2026-12-21

原生导入对话框修复 + 浅色 / 深色 / 自适应（跟随系统）三态外观主题。继续保留原版 Hasselblad FlexColor / Windows 7 老电脑经典 UI 造型与布局，显影、密度域、图库与导出内核未改动。

### 修复的 bug

- **原生导入对话框落到主窗口下面、需要再点一次置前**：`fcr/dialogs.py` 的 `GetOpenFileNameW` / `SHBrowseForFolderW` 原先 `hwndOwner=None`，在 Edge `--app` 桌面壳下会退到主窗口背后，并且任务栏出现第二个独立图标。v1.4.2 通过 `_find_owner_window()` 查找可见的 `Chrome_WidgetWin_1`（标题含 `FlexColor Reborn`，优先当前前台窗口）作为 `hwndOwner`；`_DialogActivation` 在调用线程初始化 COM 并启动看门线程，发现对话框后临时置顶（`HWND_TOPMOST`）+ `SetForegroundWindow` / `SwitchToThisWindow` 激活，约 0.45 s 后降回 `HWND_NOTOPMOST`（有 owner 仍保持主窗口之上）；同时把扩展样式改为 `WS_EX_TOOLWINDOW` 并移除 `WS_EX_APPWINDOW`，消除重复任务栏按钮。文件多选与文件夹选择框均适用。
- **测试残留状态污染**：`tools/ui_smoke.py` 启动前清理同名测试密度卷，避免中断的测试运行留下的「UI 自动验收卷」使保存/套用断言提前命中旧卷。

### 新增：三种外观主题

- 服务端（`fcr/server.py`）：`THEME_MODES=("light","dark","auto")`、`system_prefers_dark()`（读取 `HKCU\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize\AppsUseLightTheme`）；`AppState.theme_mode` 默认 `light`，随 `out/library/library.json` 持久化；新增 `GET /api/system-theme` 与 `POST /api/theme`（非法模式返回 400）；`/api/state` 增加 `theme_mode`、`system_dark`。
- 前端（`fcr/web/index.html`、`app.js`、`app.css`）：
  - 「查看」菜单末尾新增「外观主题」三项：浅色（经典）/ 深色 / 自适应（跟随系统），菜单栏右侧新增主题循环按钮 `#btn-theme-cycle`（自适应时标签显示 `自适应·浅` / `自适应·深`）；`<head>` 启动脚本在样式加载前恢复 `localStorage['fcr.themeMode']` 防止闪屏。
  - 主题模块 `initThemeSystem` / `setThemeMode` / `cycleThemeMode` / `refreshSystemTheme` / `applyThemeVisual`：写入 `html[data-theme]` 与 `html[data-theme-mode]`，立即生效并持久化；自适应模式在切换到 auto 时立即查询系统值、监听 `matchMedia` 变化 / `visibilitychange` / 窗口 `focus`，并每 20 秒核对 `/api/system-theme`。
  - 深色皮肤仅在经典皮肤内覆盖 CSS 变量与组件配色（面板 `#2b2b2b`、输入框、按钮、菜单、滚动条、弹窗、状态栏、图库、扫描/关于/帮助/密度域等），不引入圆角卡片、玻璃模糊或布局改动；直方图与曲线画布随主题切换底色/网格/通道色（深色底色 `#181818`），深色 `color-scheme: dark`。
  - 默认保持浅色（经典），符合原版 FlexColor / Win7 视觉；浅色经典规则原样保留。

### 验证与构建

- 全量单元测试 **83 / 83 通过**（`tests/test_library_modern.py` 7 项：新增主题 API / 非法模式 400 / `library.json` 与重启持久化测试、静态契约更新为 v1.4.2 与深色变量/主题入口 token）。
- 真实 Edge headless + CDP 界面冒烟 **63 / 63 通过**，无未捕获 JS 异常，输出 **18 张**界面截图（新增 `19_theme_dark.png`、`20_theme_dark_view_menu.png`、`21_theme_dark_import.png`，覆盖默认浅色、三态循环、深色计算样式与画布像素、自适应解析、菜单切回浅色）；另以 CDP 视觉检查深色下的曲线、帮助、空状态、关于框、主题菜单与自适应跟随系统（mock `system_dark`）。
- 端到端验收（`.build/e2e_v142.py`）：静默安装 rc=0、注册表 DisplayName=`FlexColor Reborn 1.4.2` / DisplayVersion=`1.4.2`；真实 Edge `--app` 主窗口（`FlexColor Reborn · 3F 显影工作台`）下原生多选文件对话框（`导入照片（可多选）`）与文件夹对话框（`浏览文件夹`）均验证：`GW_OWNER` 为主窗口、扩展样式 `0x10181`（`WS_EX_TOOLWINDOW=True`、`WS_EX_APPWINDOW=False`）、临时置顶后恢复非置顶且保持前台、窗口可见，取消返回 `cancelled:true`；三态主题 API 验证 `light/dark/auto` 切换、非法 `blue` 返回 400、`library.json` 持久化与重启恢复 `theme=dark`、恢复浅色；清空演示图库后文件夹导入 2 张 16-bit TIFF 2/2 → 批量自动校正 2/2（157.9 ms）→ 批量导出 JPEG Q98 2/2（141.5 ms，`4:4:4` sampling=0、588 B sRGB ICC、尺寸与源一致）→ 重启后图库 2 项/活动照片/`edited`/主题 `dark` 恢复；静默卸载 rc=0，目录与 HKCU 卸载注册项清理干净；单文件便携版 `v1.4.2` 自测示例预览 1400×1050、主题持久化 API 通过。详细日志 `.build/e2e_v142.log`。
  - `FlexColor_Reborn_v1.4.2.zip`：源码包自身，体积与 SHA-256 见发布目录记录。
- **历史保留**：v1.4.1（经典皮肤回退版）与 v1.4.0（深色主题试验版）的全部历史产物和验证记录原样保留，不覆盖、不删除。

## [1.4.1] — 2026-12-21

UI 风格回退修正版：按用户澄清「现代化改造的意思是有些功能和用法进行现代化改造，但是 UI 就是那种风格还是用过去的那种老电脑的风格」，保留 v1.4.0 的全部现代工作流能力，把界面视觉从深色 `.modern-ui` 主题改回原版 FlexColor 4.8 / Windows 7 老电脑风格。显影、密度域、图库与导出内核未改动。

### 变更

- **经典 FlexColor / Windows 7 皮肤（`fcr/web/index.html`、`app.css`、`app.js`）**
  - `<body>` 改为 `class="no-file classic-ui"`，移除 `modern-ui` 类、`--m-*` 深色变量、暗房玻璃质感覆盖与全部深色组件规则；恢复浅灰 `#f0f0f0` 面板、白色凹陷输入框、经典凸起按钮、蓝滑块、宋体/Tahoma 12 px、Aero 蓝标题栏弹窗。
  - 删除 `app.js` 中 `document.body.classList.contains('modern-ui')` 与 `modern ? ... : ...` 深色分支；直方图、渐变曲线画布固定使用白底、浅灰网格与经典通道色；去色罩波形/曲线沿用原版深色仪表盘样式。
  - 为 v1.4.0 新增组件补写经典皮肤：顶部命令栏 `.commandbar`（经典工具栏 + 凸起按钮）、底部胶片图库 `.filmstrip`（经典选中框、3F/TIFF 角标、已调整标记、移除按钮、Win7 绿色进度条）、空状态图标与提示、导入弹窗（整行蓝色主按钮 + 经典次按钮 + 凹陷提示框 + 折叠高级项）、批量导出弹窗（进度条、逐张结果卡）、二次确认框；不使用圆角卡片、玻璃模糊或暖金暗色强调。
- **布局与版本**
  - 经典主题下 `#app.app-window` 五行模板为 `30px 24px 32px minmax(0,1fr) 24px`（模拟标题栏 / 菜单 / 命令栏 / 工作区 / 状态栏）；桌面壳 `body.desktop-app.classic-ui` 为 `24px 32px minmax(0,1fr) 24px`（原生标题栏替代模拟标题栏）。
  - 版本号升至 **1.4.1**：`fcr/__init__.py`、`pyproject.toml`、`tools/installer/Setup.cs`、`tools/installer/Uninstall.cs`、`tools/version_info.txt`（1.4.1.0，文件/产品版本元组同步为 1.4.1.0）、前端页脚与关于对话框。
  - 重拍全部 01–09、13–18 共 15 张界面截图与 10–12 安装/卸载截图为 v1.4.1 经典风格；更新 `README.md`、`docs/ARCHITECTURE.md`、`docs/COMPATIBILITY.md`、`docs/CLEANROOM.md`。
- **测试契约同步**
  - `tests/test_library_modern.py` 的静态契约改为经典主题：`classic-ui`、无 `modern-ui`、`--face: #f0f0f0`、`body.classic-ui #app.app-window`、`body.desktop-app.classic-ui #app.app-window`、全局 `[hidden] { display: none !important; }`、经典组件类存在、旧深色 token 不存在；版本断言 1.4.1。
  - `tools/ui_smoke.py` 改为断言 `classic-ui=true` / `modern-ui=false`、命令栏高度 ≥28 px、左栏/弹窗/确认框背景 `rgb(240, 240, 240)`、关于框 `v1.4.1`；其余 57 项交互流程保持不变。

### 修复的 bug

- **空状态主按钮文字不可读**：经典主题下 `.empty-frame` 的浅色文字被 `.btn.accent` 继承，`#empty-open` 在浅蓝按钮上几乎不可见；`.btn.accent` 显式 `color:#111` 并增加 `.empty-state .btn` 深色文字约束（实测 `rgb(17,17,17)`）。
- **隐藏属性在经典主题失效风险**：v1.4.0 的 `body.modern-ui [hidden] { display:none!important }` 在移除 `modern-ui` 后会完全失效，导致 `.btn { display:inline-flex }` 再次盖住 `[hidden]`；改为全局 `[hidden] { display:none !important; }`。
- **桌面壳行模板错位**：v1.4.0 的经典布局基底没有为命令栏预留行，回退经典主题时 `body.desktop-app` 仍为三行（菜单/工作区/状态栏）却存在四个子元素；新增 `body.desktop-app.classic-ui #app.app-window { grid-template-rows: 24px 32px minmax(0,1fr) 24px; }`，实测 `24px 32px 920px 24px`（1600×1000）。
- **残留深色画布渲染**：移除直方图/曲线中的 `modern` 分支，避免白底经典界面下出现深色画布或错误配色。

### 验证与构建

- 全量单元测试 **82 / 82 通过**（`python -m unittest discover -s tests`）。
- 真实 Edge headless + CDP 界面冒烟 **57 / 57 通过**，无未捕获 JS 异常，输出 15 张 v1.4.1 经典截图；另以 CDP 验证桌面壳 `?desktop=1`、空图库空状态布局与按钮文字颜色。
- 端到端验收（`.build/e2e_v141.py`）：v1.4.1 安装包静默安装 rc=0、注册表 `FlexColor Reborn 1.4.1 / 1.4.1`；冻结版启动 `/api/state` 版本 1.4.1、示例 `demo_848.fff` 预览 1400×1050、静态页含 `class="no-file classic-ui"` 且无 `modern-ui`；2 张临时 16-bit TIFF 文件夹导入 2/2 → 批量自动校正 2/2（155.9 ms）→ 批量导出 JPEG Q98 4:4:4 2/2（135.1 ms、sampling=0、588 B sRGB ICC、尺寸与源一致）；原生文件/文件夹对话框取消返回 `cancelled:true`；重启后图库 2 项恢复；静默卸载 rc=0 且目录与注册表清理干净；单文件便携版自测版本 1.4.1、`demo_848.fff` 预览 1400×1050。
- v1.4.0 的 37 张 16-bit TIFF 现代工作流验证记录保留（显影/批处理/导出内核在 v1.4.1 未改，仍为 37/37 OK、平均 6.96 MB、全部 4:4:4 + sRGB ICC）。
- 产物：`dist\FlexColor_Reborn_Setup_v1.4.1.exe`（体积与 SHA-256 见 `README.md` 发布记录）、`FlexColor_Reborn_Portable_v1.4.1.exe`（51,768,473 B，SHA-256 `0799f7529a8a51a13bd49e778a05ec3f3b6e560c0810c53a8364dc0b79c0e58d`）、`FlexColor_Reborn_Portable_v1.4.1.zip`（51,668,126 B，SHA-256 `504cd2bc967f4e97f36aa08a4f1b8c28ba46708a20dfcaf8feb29179c8fbb061`）、`FlexColor_Reborn_v1.4.1.zip`（见 README 发布记录）。
- **历史保留**：v1.4.0 深色主题试验版及其全部历史产物（Setup / Portable / 源码包 / 验证目录）原样保留，不覆盖、不删除。

## [1.4.0] — 2026-12-21

整体现代化改造：沿用原版 FlexColor 4.8 桌面布局骨架，重塑为现代深色专业胶片工作台；把隐藏/单张/低质量默认导出改造成「清楚导入 → 胶片图库 → 全部自动校正 → 批量导出 Q98 4:4:4」的完整工作流，并全面盘点修复前后端 bug。界面保持简体中文。

### 新增 / 变更

- **现代化深色主题与布局（`fcr/web/index.html`、`app.css`、`app.js`）**
  - `.modern-ui` 深色专业胶片工作台主题：标题栏 + 七项菜单、左参数栏、中央画布、右六工具窗、底部状态栏骨架保持原版布局，配色换为深灰面板 + 暖金强调色；四联直方图、渐变曲线画布与去色罩密度图按深色主题重绘；下拉框、曲线端点标签、去色罩码值/状态条、帮助表格等对比度修正。
  - 顶部固定命令栏 `#commandbar`：导入照片 / 导入文件夹 / 更多导入方式…、上一张 / 下一张、当前文件名·尺寸·DPI·图库位置、全部自动校正、批量导出、导出。
  - 中央画布下方常驻胶片图库 `section.filmstrip`：缩略图（420 px 预览缓存，3F/TIFF 角标、已调整圆点、缺失占位）、每张标题/尺寸、移除按钮（不删源文件）、清空按钮（二次确认）、添加照片与批量导出入口、进度条、空图库提示；支持 ←/→ 切换、点击切换；`Ctrl+O` 打开导入弹窗、`Esc` 关闭弹窗。
  - 无照片空状态：大字「导入照片，开始显影」+ 主按钮。
  - 导入弹窗 `#modal-open` 重写：整行主按钮「浏览并导入照片…（可多选）」；次行等宽「导入文件夹…」与「上传到工作区…」；拖放提示；`<details>` 折叠的高级项保留路径输入（支持多行、`;`、`|` 分隔）、内置示例与最近打开；全局拖放支持多文件与文件夹递归（浏览器拖入走 `/api/upload` 保存到 `out/imports`）。
  - 新增批量导出弹窗 `#modal-batch-export`（JPEG/TIFF/PNG 分段、8/16-bit、JPEG 质量滑条默认 98、输出目录与浏览、进度条、逐张结果、导出完成后才显示「打开输出文件夹」）与二次确认弹窗 `#modal-confirm`。
  - 导出结果面板显示 `quality` 与 `subsampling`（如 `4:4:4`）及单张导出「打开所在文件夹」。
- **图库与批处理后端（`fcr/server.py`）**
  - 图库模型：条目 id=`sha1(normcase resolved path)[:12]`，记录 path/name/width/height/dpi/kind/file_size/added_at/thumb_rev/edited/settings_list/active/missing；`library.json` 与 `thumbs/` 存于用户数据目录 `out/library`，原子写入；启动 `_load_library` 恢复图库与上次活动照片并过滤缺失源文件。
  - `/api/library/add`：支持一次多文件与文件夹递归导入（上限 5000，跳过不支持类型，逐张生成缩略图，损坏项逐项报错不阻塞其余）；重复导入自动切换到已有条目。
  - `/api/library/switch` 恢复每张独立设置；`/api/library/remove` 只移出图库不删源文件；`/api/library/clear` 清空图库保留最近打开；`/api/library/move` 排序；`/api/library/thumb/<id>?v=` 缩略图；`/api/progress` 无锁轮询批量进度。
  - `/api/library/auto`（`batch_auto`）：对全部或指定图库项逐张自动校正——密度启用时 `density.auto_align`，否则 `pipeline.auto_levels(0.5/99.5)`；更新每张设置、`edited`、缩略图版本；失败逐条报告；完成后恢复原活动照片。
  - `/api/library/export`（`batch_export`）：按每张各自设置与统一导出参数（format/bits/quality/dir/ids）逐张导出到同一目录；默认 `out/batch_<时间戳>`；重名自动 `_2`、`_3` 不覆盖；结束后恢复原活动照片；返回逐张 `batch_result`；`/api/reveal` 打开目录。
  - 图库项随 `open_path` 自动登记（包括打开示例、模拟扫描、上传、CLI/原生对话框导入）；每张照片各自保存设置。
- **导出质量修复**
  - JPEG 默认质量由 92 提升到 **98**（参数范围 1–100 校验限制），并按质量自动选择色度采样：≥95 为 `4:4:4`（Pillow sampling=0）、≥90 为 `4:2:2`（1）、其余 `4:2:0`（2）；保留原始分辨率与 sRGB ICC，不缩图。
  - 导出结果返回 `quality` 与 `subsampling`（`"4:4:4"`/`"4:2:2"`/`"4:2:0"`），前端结果卡逐张显示。
- **原生对话框（`fcr/dialogs.py`）**
  - 重写为 Win32 原生多选文件 `pick_open_files(multiple=True)`（`GetOpenFileNameW` + `OFN_ALLOWMULTISELECT`，保留 `pick_open_file`）与原生文件夹选择 `pick_directory`（`SHBrowseForFolderW`；非 Windows 退回 tkinter）。
  - 新增接口 `/api/pick-files`（原生多选，返回 `{paths, cancelled}`）与 `/api/pick-folder`（返回 `{path, cancelled}`），前端拿到路径后调用 `/api/library/add` 导入图库；原 `/api/pick-file` 继续返回 `{path, paths, cancelled}`；取消时不会启动导入。
- **文档与版本**
  - 版本号升至 1.4.0：`fcr/__init__.py`、`pyproject.toml`、`tools/installer/Setup.cs`、`tools/installer/Uninstall.cs`、`tools/version_info.txt`（1.4.0.0）、前端页脚与关于对话框。
  - 更新 `README.md`、`CHANGELOG.md`、`docs/ARCHITECTURE.md`、`docs/COMPATIBILITY.md`、`docs/CLEANROOM.md`；重拍 01–09、13–18 共 15 张 v1.4.0 界面截图并更新安装向导/卸载截图。

### 修复的 bug

- **文件夹导入必然失败**：`AppState._resolve_input` 原先统一拒绝目录（报“不是文件”），导致「导入文件夹」不可用；新增 `allow_dir=False` 参数并在 `add_paths` 传 `allow_dir=True`，`open_path` 仍只接受文件。由新增测试 `test_02_import_folder_multi_and_thumbnails` 捕获后修复。
- **按钮 `[hidden]` 失效**：`.btn { display:inline-flex }` 覆盖浏览器默认 `[hidden]`，导致批量导出弹窗未导出时「打开输出文件夹」提前显示；新增 `body.modern-ui [hidden] { display:none !important; }`。
- **弹窗淡入瞬时半透明**：`.modal-backdrop` 的淡入动画导致打开瞬间背景/弹窗透出；移除动画（保留半透明背景与 `backdrop-filter: blur(7px)`）。
- **导入主按钮文字被裁切**：改为整行 44 px 主按钮 + 次行两个等宽次按钮。
- **死 DOM id 引用**：删除 `app.js` 中不存在的 `#fs-batch-auto`、`#fs-batch-auto-list` 引用与绑定，修复 `test_web.py` 静态契约失败。
- **深色主题可读性**：曲线端点标签 `#7e8693→#9aa2ae`；`#cb-file-name` 最大宽度 340→460 px（长文件名不再截到 `.ff`）；补齐 `.select`（含浅色箭头/禁用态）、`.param-head .val`、曲线画布、`.density-codes`、`.density-pill`、`.fw-note`、`.help-table`、帮助标题、`fcr-pop` 等深色样式；直方图/曲线按主题绘制网格与通道色；胶片缩略图错误占位与 `CSS.escape` 安全选择；已调整/缺失状态正确展示。
- **批量/状态边界**：空图库导出 409、无照片导出 409、未选文件取消 0 副作用、重复导入不产生重复项、批量后活动照片恢复、移除活动项切到相邻项。

### 测试与验证

- `python -m unittest discover -s tests`：**82 / 82 通过**（原 76 + 新增 `tests/test_library_modern.py` 6 项：版本与静态契约、文件夹/多文件导入与缩略图、每张独立设置与 `library.json` 持久化重启恢复、批量自动校正 + 批量导出 Q98 4:4:4 / 重复导出 `_2` Q92 4:2:2 / 16-bit TIFF、移除/清空/排序/参数校验/空图库 409、直接 `AppState` 导出默认 Q98 与采样 Q92→4:2:2 / Q85→4:2:0 / Q100→4:4:4 / 越界 clamp）。
- `tools/ui_smoke.py`：**57 / 57 通过**，无未捕获 JS 异常，**15 张** v1.4.0 截图（`.build/screenshots_modern` 并同步 `assets/screenshots` 01–09、13–18）：深色主题与命令栏、图库/胶片条导入与缩略图切换、批量自动校正 2 张 `edited=True` 与 toast、批量导出弹窗默认 Q98/4:4:4/16-bit 禁选且结果前按钮隐藏、真实导出两文件并显示结果行、清空确认取消保留、关于版本 1.4.0 等。
- 37 张 16-bit TIFF 现代化全流程真实验证（脚本 `.build/run_modern_workflow.py`，真实 HTTP API，独立用户数据目录，未改源 TIFF）：一次文件夹导入 37/37（5.8 s）；批量自动校正 37/37（14.0 s，全部 edited=True）；逐张切换/预览 37 张；批量导出 JPEG 8-bit Q98 37/37（43.3 s），输出 257.5 MB，平均 **6.96 MB**（3.32–9.69 MB）；37/37 合法 RGB JPEG、尺寸与源逐张一致、37/37 `4:4:4`（sampling=0）、37/37 嵌 sRGB ICC、`pipeline=density`、Q98；亮度均值 38.8–146.2，最大暗裁切 3.79%、最大亮部裁切 1.29%，预览与成片亮度均值最大差 0.25，无全黑/全白/损坏；37/37 OK。详细验证报告与输出样例未随仓库分发。
- 安装包 / 便携版 / 源码包（构建后回填）：
  - `FlexColor_Reborn_Setup_v1.4.0.exe`：51,900,416 字节，SHA-256 `263a031b75da1bd925a39c6b5d85102cacbb909cd1213c4bea8278daac88d2e8`。
  - `FlexColor_Reborn_Portable_v1.4.0.exe`：51,775,916 字节，SHA-256 `a97c58e25809c328146432aa376a75834351ad9635c0377c3ab4427349fb3538`。
  - `FlexColor_Reborn_Portable_v1.4.0.zip`：51,674,210 字节，SHA-256 `4c94447d1998627c7db668d4c95faea4a93e2c4db212e9dd1f0acae51aed7f0e`。
  - `FlexColor_Reborn_v1.4.0.zip`：35,877,423 字节，SHA-256 `6a2819046c138c74e23b2b2ba4e0151ca506280cfdebd793c0dd804bacf99cd6`。
  - 端到端实测（构建后回填）：静默安装到独立目录返回 0，注册表 DisplayName=`FlexColor Reborn 1.4.0` / DisplayVersion=`1.4.0`；已安装冻结版启动（`--no-browser`，端口 8765）后 `/api/state` 版本 1.4.0、示例 `demo_848.fff`、预览 1400×1050；2 张临时 16-bit TIFF 文件夹导入 2/2 并生成缩略图 → 批量自动校正 2/2（140.1 ms）→ 批量导出 JPEG Q98 2/2（120.7 ms，`4:4:4` sampling=0、588 B sRGB ICC、尺寸等于源）→ 原生多选文件 `/api/pick-files` 与文件夹 `/api/pick-folder` 取消均返回 `cancelled:true` → 重启后图库 2 项、活动照片与已调整标记恢复；静默卸载返回 0，安装目录与 HKCU 卸载注册项清理干净；单文件便携版自测版本 1.4.0、示例预览 1400×1050 通过。详细日志 `.build/e2e_v140.log`。

## [1.3.0] — 2026-12-21

修复 3F 照片导入/读取与显影管线问题、前端导出异常，并按 flexdrum 逆向文档将 14-bit 显影管线重写为原式；打开对话框补齐系统原生文件选择、浏览器上传与拖放导入。界面保持原版 FlexColor 经典桌面风格与简体中文。

### 修复 / 变更

- **3F 导入与读取（`fcr/threef.py`、`fcr/tiffio.py`、`fcr/server.py`）**
  - `ScanFile.open` 不再强制要求 FlexColor 私有标签（缩略图/XML/二进制设置），兼容 Photoshop 等重存的单 IFD RGB16 3F（`resaved=True`），缺失私有设置与预览时按默认正片设置打开并显示中文提示；继续接受原生多 IFD 3F。
  - 明确拒绝哈苏相机 `.3fr` RAW 并说明应使用扫描生成的 `.fff`。
  - 修正经典 3F 读取语义：`sample >> 2` 直接进入 gamma-2 工作域，去掉二次 `gamma2_decode` 平方；`SMinSampleValue=0x0154` 存在时钳到 0..16383；`sqrt16` 先解码再编码回工作域；写 3F 时工作域 `raw14 << 2`（扫描模拟与 CLI 写 3F 前先 `gamma2_encode`）。
  - 打开大 3F 不再整幅载入 raw：交互阶段取轻量预览（小图 ≤1200 万像素载入全幅缩到 1400 长边；大图优先分辨率足够的 IFD2，否则从 IFD0 mmap 安全跨步抽样），IFD1 不再当原片二次校正；全分辨率 raw 仅在导出 / 另存 3F 时通过 `ensure_raw_full()` 懒加载并缓存。
  - `tiffio` 新增只校验不复制像素的 `image_info()` / `validate_image()` 与按行块读取 `read_rows_raw()`；`threef` 新增 `read_raw_rows()` / `sample_raw_preview()`；>32 MB 文件 `_sha256_16` 改为头/中/尾各 4 MiB 抽样指纹。
- **显影管线（`fcr/pipeline.py` 按逆向原式整体重写）**
  - 逐通道 `LUT_c(x)=A_c(HS_c(GammaNeg_c(x)))`：GammaNeg → Shadow/Highlight/DotColor 色阶 → Gamma → Grad[master] → 负片曲线 → `t+Grad[c](t)-Grad[c+3](t)` → Contrast/Brightness → 中性灰点曲线；由 `ApplyHistogram` / `ApplyCurves` / `ApplySliders` 门控；斜率限制 +64。
  - 负片曲线与中性点曲线改为两段在控制点相切、斜率为 1 的抛物线（`CNegativeCurve` / `CSinglePointCurve`）；Contrast/Brightness 使用 `c=2*Contrast/50, b=Brightness/50` 原式。
  - ColorMap 改为六色区域权重 + 6×6 `ColorCorr` + Saturation 原式（分块控制内存）；Lightness 改为 `(0,0),(2,2+trunc(L*250/100)),(50,50),(255,255)` 点曲线与 `Y=(333R+333G+333B)/1000`；RGB→Gray 改为 `0.2125/0.7154/0.0721`。
  - USM 改为原式核 `exp(-(x/sigma)^2)`（`sigma=radius/10`，`x=-4..4`，tap>1000，不足 3 抽头退化为 -1..1）、`CalcAmountTab` 两段二次曲线、`NoiseTab`、CCIR601 亮度；分块卷积带 halo 避免横纹。
  - 修正彩色负片 3F 渲染成过曝青白片的问题；真实 Flextight X5 3F 原片显影与文件内 IFD1 回归差异：`with_usm=True` 时平均 0.00785 灰阶、p95=0，`with_usm=False` 时平均约 3.87、中位数 1（主要来自 ICC 差异）。
- **打开 / 导入 UI 与运行期 bug（`fcr/web`、`fcr/dialogs.py`、`fcr/server.py`）**
  - 打开对话框新增「浏览本地文件…」：Windows 调用 `comdlg32.GetOpenFileNameW` 原生文件选择框（新增 `fcr/dialogs.py`，不依赖 tkinter，非 Windows 退回 tkinter）；`/api/pick-file` 不持状态锁。
  - 新增「上传到工作区…」与全局拖放导入：`/api/upload?name=...` 原始字节流式落盘到 `out/imports` 后打开（上限 4 GiB，仅接受 `.fff/.3f/.tif/.tiff`），全屏拖放遮罩提示。
  - 修复 `showExportResult` 中未定义变量 `bitsTxt` 导致导出成功后抛 ReferenceError 的问题。
  - 保留路径输入、内置示例与最近打开。
- **测试与打包**
  - 新增 `tests/test_import_export.py` 4 项（Photoshop 重存单 IFD 3F、`.3fr` 拒绝、浏览器上传 demo 3F 落盘导入、8-bit JPEG 导出与坏文件拒绝）；调整 `tests/test_pipeline.py` / `tests/test_scanner.py` 以匹配逆向公式与工作域。全量单测 **75 / 75 通过**。
  - `tools/ui_smoke.py` 新增打开对话框导入控件、无 JS 异常、真实浏览器通过 file input 上传 3F 并落盘 `out/imports` 的断言；**49 / 49 通过**，无未捕获 JS 异常，输出 12 张截图（新增 `15_open_dialog.png`）。
  - 真实样本验证：714 MB Photoshop 重存 3F（5754×20681）打开 0.21 s、预览 384×1379、全分辨率 JPEG 导出 3.9 s（未预载全幅前 `raw_loaded=False`）；1.24 GB 原生 X5 3F（7593×27169）打开约 0.16 s、预览 380×1358。
  - 版本升级至 1.3.0；历史 v1.0.0 / v1.1.0 / v1.2.0 安装包、便携版与源码包原样保留。
  - 最终打包产物：`FlexColor_Reborn_Setup_v1.3.0.exe` 51,843,584 字节，SHA-256 `17549d57b1b84cec3aae0f11e1fc44a089f4b98d4427dcad6d8bbf360cda3954`；`FlexColor_Reborn_Portable_v1.3.0.exe` 51,734,025 字节，SHA-256 `6e7af1c74c27fc9a93f30551ca924b5d8f18916fdfc6a3f68091e06bff7562e9`；`FlexColor_Reborn_Portable_v1.3.0.zip` 51,621,969 字节，SHA-256 `1ca26f82ca5762c60cf62404900739b9c6aa69b68f2b783f59475bc54c42bea2`。`fcr/desktop.py` 的单实例互斥量支持可选环境变量 `FCR_MUTEX_SUFFIX`（仅用于自动化测试隔离正在运行的旧便携版）。最终重建产物复测：静默安装 / 启动 / 上传 / 原生对话框 / 卸载全部通过，单文件便携版自测通过（端口 8766、版本 1.3.0、预览 1400×1050），单元测试 75 / 75 通过。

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

## [1.1.0] — 2026-12-21

界面改版：按原版 Hasselblad FlexColor 4.8.x 的桌面软件外观重构整套 Web 工作台 UI，保留 1.0.0 的全部后端能力与简体中文界面。

### 新增 / 变更

- **经典 FlexColor 桌面外观**
  - Aero 玻璃风标题栏（含最小化 / 最大化 / 关闭装饰）与七项可展开菜单栏：文件 / 编辑 / 图像 / 查看 / 维护保养 / 窗口 / 帮助；菜单项接入真实命令（打开、另存 3F、导出、重置、自动色阶、白平衡重置、胶片类型、模式切换、分屏、缩放、裁切虚线、工具窗切换、模拟扫描、848 固件校验、硬件探测、关于），未打开文件时自动禁用需要文件的命令。
  - 三栏布局：左窄参数栏（扫描 / 保存 / 打开、最近文件前后导航、预设 / 画夹 / 模式下拉、校正快捷图标、输出尺寸与查看缩放）、中央黑色预览画布（白色虚线裁切框、可拖动分屏、滚动条）、右侧五标签工具窗与底部状态栏。
  - 全部图标重绘为本项目自绘 inline SVG（24 个 symbol），未使用原版图标或位图资源；配色为 Windows 7 浅灰 `#f0f0f0` 面板 + 白色凹陷输入框 + 经典凸起按钮 + 蓝滑块 + 宋体 / Tahoma 12 px。
- **右栏工具窗重构**
  - 「直方图」页：复合 / 红 / 绿 / 蓝四个白底直方图画布；每块下方 3 个 8-bit 数值框（0..255，与 14-bit 色阶按 ×64 映射，保持 highlight ≥ shadow + 64），可写回 `Shadow / Gray / Highlight` 通道数组。
  - 「曲线」页：「渐变曲线」白底黑网格画布，RGB（黑）/ 红 / 绿 / 蓝通道曲线与白底描边控制点。
  - 「色彩」页：预设列表、胶片类型分段按钮、饱和度 / 选择性色彩（6 通道）/ 白平衡（灰点）滑块。
  - 「细节」页：USM 锐化与彩色降噪开关、强度 / 半径 / 暗部限制 / 噪声限制 / 降噪半径。
  - 「输出」页：当前文件技术摘要、TIFF / JPEG / PNG 导出、8 / 16-bit、JPEG 质量、输出路径与另存 3F。
- **画布与查看**
  - 缩放扩展为「适应窗口 / 100%」+ 放大 / 缩小（1.25 / 0.8 步进），缩放百分比同步左栏与状态栏；`split` 默认关闭以展示完整成片，分屏仍可通过左栏或「图像」菜单开启并拖动分割线；裁切虚线可开关。
- **经典模态框**
  - 模拟扫描、打开 3F、关于对话框改为经典浅灰窗口 + 蓝色标题栏 + 底部按钮条；扫描对话框维持左表单 + 右黑色终端日志的布局。
- **测试与文档**
  - `tests/test_web.py` 新增经典桌面 UI 契约测试（60 项全部通过）；`tools/ui_smoke.py` 扩展至 30 项断言、9 张截图（新增菜单栏、五工具窗、缩放、裁切虚线、8-bit 数值框、模式切换、848 固件校验等真实浏览器断言）。
  - 同步更新 `README.md`、`docs/ARCHITECTURE.md`、`docs/COMPATIBILITY.md`、`docs/CLEANROOM.md` 与界面截图；发布包更新为 `FlexColor_Reborn_v1.1.0.zip`，v1.0.0 发布包保留不动。
- **洁净室说明**：界面只参考原版截图的布局、配色与控件风格；未复制、未打包任何 Hasselblad 图标、位图、字体文件、二进制或安装器资源。

### 本地桌面版与安装器（2026-12-21 补充）

- **桌面启动器（`fcr/desktop.py`）**
  - 单实例互斥量 `Local\FlexColorRebornDesktopApp`；从 8765 起自动选择空闲端口，写入用户数据目录的 `server.port`；启动内置 HTTP 服务后以 Edge / Chrome `--app=http://127.0.0.1:<port>/?desktop=1` 独立应用窗口打开，关闭窗口自动停止服务并清理 `server.port`。
  - 用户数据根默认 `%LOCALAPPDATA%\FlexColor Reborn`（`FCR_DESKTOP_HOME` 可覆盖），首次运行释放内置种子 `demo_scene.jpg`、`demo_848.fff`、`demo_848.scan.json`；支持 `--no-browser` 诊断/自动化模式与 `FCR_BROWSER_EXE` 指定浏览器。
  - 桌面模式下网页隐藏模拟 Aero 标题栏、改为三行网格，避免与 Edge 原生标题栏重复；新增 favicon 路由与 `fcr/web/favicon.ico`。
- **自包含可执行程序**
  - `tools/desktop_entry.py` 为 PyInstaller 入口；`tools/make_icon.py` 自绘 2×2 红/绿/蓝/琥珀色块 + 中心白点图标，生成 `assets/flexcolor_reborn.ico`、`assets/icon_256.png` 与 `fcr/web/favicon.ico`；`tools/version_info.txt` 提供 Windows 版本资源（1.1.0.0）。
  - PyInstaller 6.22.3 onedir 打包（`--windowed --noupx`，排除 tkinter），内置 Python 运行时、numpy、Pillow、Web 资源与种子示例，不依赖目标机 Python。
- **Windows 本地安装包（`dist\FlexColor_Reborn_Setup_v1.1.0.exe`）**
  - 新增 `tools/installer/Setup.cs`（C# WinForms 安装向导）、`Uninstall.cs`（卸载程序）、`installer.manifest`（`asInvoker`，无需管理员权限）与构建脚本 `tools/build_windows_installer.py`。
  - 安装向导把 PyInstaller onedir、卸载器、README / CHANGELOG / docs 压缩为 `payload.zip` 并以资源内嵌；默认安装到 `%LOCALAPPDATA%\Programs\FlexColor Reborn`（约 92 MB），创建桌面快捷方式与开始菜单文件夹（应用 + 卸载入口），写入 `HKCU\...\Uninstall\FlexColorReborn` 与 `App Paths` 注册项；完成页可直接启动。
  - 静默参数：`/S`、`/DIR=...`、`/NODESKTOP`、`/NOSTARTMENU`、`/NOLAUNCH`、`/LAUNCH`；卸载支持 `/S`、`/PURGE`（同时删除 `%LOCALAPPDATA%\FlexColor Reborn` 用户数据）。卸载程序复制自身到 `%TEMP%` 后以 `/CLEANUP` 清理文件、快捷方式与注册表，并延迟自删除。
  - 安装器与卸载器保持 DPI 非感知由 Windows 统一缩放，避免 150% 缩放下 WinForms 文字溢出；未使用任何原版安装器代码、图标或资源。
  - 实测：静默安装 / 启动 / 卸载、UI 向导三步截图、完成页启动桌面版、交互卸载与 `/PURGE` 均通过；`python -m unittest discover -s tests` 60/60 通过。`dist\FlexColor_Reborn_v1.1.0.zip` 与 `v1.0.0.zip` 保留为历史发布，不覆盖。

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
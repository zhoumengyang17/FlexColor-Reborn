# 兼容性矩阵与已知限制

本文件明确区分三类内容：

- **有依据的实现**：行为/字段/顺序有公开逆向资料（flexdrum `docs/re`）或对 4.8.9.1 安装包的只读静态分析作为依据；
- **合理重建（近似）**：功能存在且可用，但缺少公开的逐位细节，具体曲线/参数是独立设计的近似，**不保证与原软件逐像素一致**；
- **未实现 / 不在范围**：明确不做，或只提供了只读试探/计划生成。

## 1. 3F（`.fff`）容器

| 项目 | 状态 | 说明 |
| --- | --- | --- |
| 大端 `MM` TIFF 结构、IFD0 20 项标签 | ✅ 有依据 | 写出与读取均支持 |
| 小端 `II`、多 strip 读取 | ✅ 有依据 | 读取端兼容 |
| 原始像素 gamma-2.0 14-bit 存储（左移 2 位） | ✅ 有依据 | 写入时按工作域 `raw14 << 2`；读取经典 3F 时 `sample >> 2` 直接回到 gamma-2 工作域，不再二次平方解码（v1.3.0 修正） |
| 经典 3F 多 IFD（IFD0 原片 + IFD1 校正预览 + IFD2 未校正预览 + 缩略图） | ✅ 有依据 | 读取时兼容 IFD0/1/2 齐全的原生 FlexColor X5 3F；不会把 IFD1 当作原片二次校正 |
| Photoshop 等重存的单 IFD RGB16 `.fff` | ✅ 有依据（v1.3.0） | 接受仅含 IFD0 的 16-bit RGB 3F（`resaved=True`）；私有设置/预览缺失时按默认正片设置打开并给出中文提示；工作域像素与原扫描成比例显示 |
| 哈苏相机 `.3fr` RAW | ❌ 按设计拒绝 | 提示这是相机 RAW 而非 Flextight/Imacon 扫描 3F（`.fff`） |
| 大文件打开性能与内存（v1.3.0） | ✅ | 打开阶段不再载入整幅 raw：≤1200 万像素小图载入全幅后缩到 1400 长边；大图优先合理尺寸的 IFD2，否则从 IFD0 mmap 跨步抽样；全分辨率 raw 仅在导出/另存 3F 时按需懒加载并缓存；>32 MB 文件哈希采用头/中/尾抽样指纹 |
| IFD1 8-bit 校正预览、IFD2 16-bit 未校正预览 | ✅ 有依据 | 尺寸按 `CalcPreviewResize`（`d=max(w,h)//800+1` 向上取偶） |
| `0xC51A` 缩略图 v3（`u16 3, u16 w, u16 h, RGB8`） | ✅ 有依据 | 写出并读取；缩略图边长上限 300 |
| `0xC519` XML 设置（预留 400000 B） | ✅ 有依据 | plist XML；写入带 4 字节大端长度 |
| `0xB4C5` 二进制设置（预留 200000 B） | ✅ 有依据 | 列表 + `CImageSetting` v1；correction/description 版本 11，读取端按版本门控字段 |
| `0xB4C0` 旧版设置回退 | ✅ 有依据 | XML 失败 → 二进制 → 旧版 → 默认 |
| `0xB4C7` SourceInfo、`0x83BB`/`0x8568` IPTC、`0x8649` Photoshop IRB | ✅ 有依据 | 写出并展示 |
| `NeutralPoint` 写入二进制 | — | **二进制设置不存 NeutralPoint**（与格式一致）；XML 保留；画面上的中性点偏移在显影时由 `NeutralPoint` 或中点 8192 计算 |
| `DotColor` 二进制 7→3 项映射 | ✅ 有依据 | 每个色调只保留前 3 项（XML 索引 0..2 与 7..9） |
| FlexColor 4.8.11+ 附加私有标签 | ⚠️ 仅展示 | `info` 中列出，不解释、不参与显影 |
| 与 FlexColor 写出的 3F 逐字节相同 | ❌ | 结构、标签与编码规则对齐；但 XML 键顺序、元数据内容、预览像素、设置历史不同，字节必然不同 |
| BigTIFF / 大于 4 GB 的 3F | ❌ 未实现 | 32-bit 偏移 |

## 2. 14-bit 显影管线

| 环节 | 状态 | 备注 |
| --- | --- | --- |
| 逐行顺序 `LUT_c(x)=A_c(HS_c(GammaNeg_c(x)))` | ✅ 有依据（v1.3.0 修正） | GammaNeg → Shadow/Highlight/DotColor 色阶 → Gamma → Grad[master] → 负片曲线 → 通道曲线叠加 → Contrast/Brightness → 中性灰点曲线；受 `ApplyHistogram` / `ApplyCurves` / `ApplySliders` 门控 |
| Gamma（`CGammaCurve` 公式，含 `d<1` 修正） | ✅ 有依据 | Gamma=2.0 → `d=1` 恒等；由 `ApplyHistogram` 门控 |
| 负片曲线（`CNegativeCurve`，master + RGB 控制点） | ✅ 有依据 | `NEG_MASTER=(158.7,100.6)`，`NEG_RGB` 三组控制点；两段在控制点相切、斜率 1 的抛物线 |
| 7 通道点曲线（`CPointCurve`：<3 点或全 X==Y 分段线性，否则整条 Bernstein Bezier） | ✅ 有依据 | `t + Grad[c](t) - Grad[c+3](t)`；首尾强制 `(0,0)`/`(255,255)`；X 不单调时退化为分段线性 |
| 负片 GammaNeg 反转（`(1-(x/D)^2)^5`，EnhancedShadow D=17700） | ✅ 有依据 | 在色阶与 Gamma 之前执行（v1.3.0 修正顺序） |
| 斜率限制 `LUT[i] ≤ LUT[i-1]+64` | ✅ 有依据 | 逐通道 16384 项 |
| 中性灰点曲线 `CSinglePointCurve` | ✅ 有依据（v1.3.0） | 两段相切抛物线把该通道灰点拉回 8192；`ApplyHistogram` 门控 |
| Shadow / Highlight / Gray / DotColor 色阶 | ✅ 有依据 | 逐通道 `vi=0..3`；在 GammaNeg 之后、`A_c` 之前；`ApplyHistogram` 门控 |
| Contrast / Brightness | ✅ 有依据（v1.3.0 修正） | 逆向原式 `c=2*Contrast/50, b=Brightness/50`；`ApplySliders` 门控 |
| ColorMap14bit 6×6 选择性色彩 + Saturation | ✅ 有依据（v1.3.0 修正） | 六色区域权重 + 6×6 `ColorCorr` + Saturation 原式；分块控制大图内存；`ApplyCC` 门控 |
| Lightness（仅正值） | ✅ 有依据（v1.3.0 修正） | `(0,0),(2,2+trunc(L*250/100)),(50,50),(255,255)` 点曲线；亮度权重 `Y=(333R+333G+333B)/1000`；`ApplySliders` 门控 |
| Mirror | ✅ 有依据 | 按 `ImageDescription.Mirror` |
| USM（Amount / Radius / DarkLimit / NoiseLimit / ColorNoiseRadius） | ✅ 有依据（v1.3.0 修正） | 核 `exp(-(x/sigma)^2)`（`sigma=radius/10`，`x=-4..4`，tap>1000，不足 3 抽头退化为 -1..1）、`CalcAmountTab` 两段二次曲线、`NoiseTab`、CCIR601 亮度；分块卷积带 halo；彩色降噪按 `ColorNoiseRadius` |
| RGB→Gray | ✅ 有依据（v1.3.0） | `0.2125R + 0.7154G + 0.0721B` |
| 自动色阶 | ⚠️ 近似 | 默认 0.5% / 99.5% 百分位，64 的倍数；负片/黑白负片有对称处理；原软件策略未知 |
| 灰尘/划痕自动修复（`ApplyDust`） | ❌ 字段层不写回 | 原 3F 字段保留、不产生效果；本软件另提供启发式智能除尘与可选 AI 强力除尘（结果存于 `FlexEdit` 非破坏栈，不写回原字段） |
| 位深打包 8/16-bit（14-bit 左移 2 位并复制高 2 位） | ✅ 有依据 | 灰度 Mode 2/3/5 输出 2D；Mode 3 为阈值线稿 |
| 与 FlexColor 成片逐像素一致 | ⚠️ 接近但不保证 | 真实 Flextight X5 3F 回归：同一原片经新管线显影后与文件内 IFD1 比较，`with_usm=True` 时平均差异 0.00785 灰阶、p95=0；其他 ICC / 自动色阶 / 近似项仍可能带来差异 |

### 2.1 密度域去色罩与 16-bit TIFF 输入（v1.2.0）

| 环节 | 状态 | 备注 |
| --- | --- | --- |
| \(D=-\log_{10}(T)\) 密度换算 | ✅ 有依据 | Cineon 理论；3F 14-bit `raw_max=16383`、TIFF 16-bit `raw_max=65535`；下限 \(\varepsilon\) 防溢出 |
| Cineon 锚点 95 / 470 / 685（满码 1023） | ✅ 有依据 | 对应 0.002 D/码、约 2.048 D；本软件采用 95 为片基锚点，允许 ±32 码 Blackpoint 微调（NamiColor 3.1 `postLift` 为 93，差 2 码） |
| 逐通道归一化 / Gain / Shift / Blackpoint | ✅ 有依据（独立实现） | 公式按公开讨论实现；不保证与 NamiColor / Resolve 逐像素一致 |
| 片基/白场/灰点吸管（小片区域中位数） | ✅ 独立实现 | 记录 `RawBase` / `RawWhite` / `GrayPoint`；成片需裁掉片基；Mirror 时片基/白场坐标取反、灰点坐标翻转回显示方向；灰点拒绝太暗与高光溢出 |
| 灰点中性平衡（v1.4.3，可选） | ✅ 独立实现 | 对应 Photoshop 色阶/曲线灰点吸管概念：取中间调中性参考，在显示线性域按 Rec.709 亮度守恒推导三通道增益（0.20–5.00 钳位），使参考点 R=G=B；Cineon10 为码值平移；不改 Dmin/Dmax；可清除；与 Photoshop 逐像素一致不保证 |
| 自动对齐（0.5%/99.5% 密度百分位） | ⚠️ 独立策略 | 自动效率工具；未取样时使用，手动取样优先；不声称等同 NamiColor 自动逻辑 |
| `FitToCineonBase` 开/关 | ✅ 有依据 | 开：95 + v×590 + Blackpoint；关：v×1023 + Blackpoint（先对齐曲线再锚定） |
| 输入色域矩阵（direct / AdobeRGB / ProPhoto / Rec709 / Rec2020） | ⚠️ 近似 | 按标准 3×3 矩阵经 XYZ D65 转到线性 Rec.2020；原流程具体矩阵实现未知 |
| 输出 sRGB / Rec.709 | ✅ 独立实现 | 完整 Cineon→线性→显示 OETF；sRGB 嵌 sRGB ICC，Rec.709 不嵌 ICC 并提示 |
| 输出 ARRI LogC3 (EI 800) / Cineon10 | ⚠️ 近似 | 按公开 LogC3 EI800 公式与 Cineon 码值/1023 实现；作为中间片不嵌 ICC，需外部还原 LUT / 转换 |
| 个性化 Exposure / Contrast / Saturation / Temperature / Tint | ⚠️ 近似 | 独立设计的显示前调整，放在密度对齐之后；不保证等同 Resolve 节点 |
| 16-bit 未压缩 baseline RGB/RGBA TIFF 输入 | ✅ | `tiffsource.py` + 项目 `tiffio`；拒绝 8-bit、压缩、PlanarConfig=2、非 RGB、损坏文件；BigTIFF 不支持 |
| TIFF 另存 3F | ❌ 按设计拒绝 | API 报错、界面禁用；可导出 TIFF/JPEG/PNG |
| 同卷设置保存 / 套用 / 删除 | ✅ 独立实现 | 用户数据目录 `out/density_rolls.json`；同名覆盖 |
| 外部 3D LUT（`.cube` 等）自动载入 | ❌ 未实现 | 通过导出 ARRI LogC3 / Cineon10 中间片交给外部 Resolve/Premiere 套 LUT；软件内如实标注边界 |
| 自动除尘 / 去划痕 | ✅ 本地启发式 + 可选 AI 组件 | 特效面板内置本地启发式检测；另提供「AI 强力除尘」组件（PURE Neg + film-dust + FibreNet，安装包内置离线版，解压约 210 MB，首次启动释放后无需联网，Windows/Linux ONNX/DirectML，macOS CoreML，仍支持上游自动更新），检出灰尘、纤维/毛发、划痕与亮色斑块并写入非破坏增量栈，可开关 / 清除 / 撤销，预览与导出自动复用 |
| 与 NamiColor 3.0 / Resolve 成片逐像素一致 | ❌ 不保证 | 相同数学框架下的独立实现；输入色域、矩阵、自动策略与输出编码可能带来差异 |
| 与笔记操作流程对齐 | ✅ 有依据 | 片基露出、95/685、先对齐后 Fit、B 层黑位、电影卷饱和度后置、sRGB 发灰问题均在界面/帮助中体现 |

## 3. Flextight 848 协议、固件与片夹

| 项目 | 状态 | 说明 |
| --- | --- | --- |
| READ(10) CDB、SET WINDOW（68 B）、STOP、REBOOT、INQUIRY | ✅ 有依据 | `protocol.py` 构造/解码；单元测试锁定字节布局 |
| Sense 数据解析（0x72 与其他键） | ✅ 有依据 | `parse_sense` |
| Mainboard 页（0x19 B）编解码 | ✅ 有依据 | — |
| 848 固件四件套校验 | ✅ 有依据 | `oscode.bin` R185、`p3main.bit` v10（payload 97,652 B / 24 块）、`p3ccd.bit` v3（payload 69,900 B / 18 块）、`osloader.bin` 8192 B；Xilinx 头从 `FF FF FF FF` 同步字截取 |
| 固件下载分块计划 | ✅ 有依据（仅计划） | 4096 B 分块，输出 target/头部/payload；**不执行下载** |
| 片夹光学码 33 格 × 0.08 cm、15-bit | ✅ 有依据 | 格 0/32 亮、奇数格暗、偶数格 2..30 载数据（格 30=LSB，格 2=MSB）；错误码与别名表 |
| 标准片夹 / 画幅表（20+ 项） | ✅ 有依据 | 部分小画幅尺寸为推断（`dims_inferred` 标记） |
| 扫描流程（INQUIRY → 固件校验 → 片夹 → SET WINDOW → 白/暗校准 → 对焦 → READ(10) → 写 3F） | ⚠️ 模拟 | 步骤顺序与关键数据结构有依据；对焦/校准数值、耗时与噪声为模拟生成 |
| 行间隙交错与 RGB 对齐（`g = 12 // take`） | ✅ 有依据 | `realign_rgb_lines` 形状与切片方向有测试 |
| 扫描分辨率与像素上限 | ⚠️ 模拟约束 | 宽度上限 7992 像素（848 CCD）；像素数上限 12 MP，超出按比例缩小并折算 dpi |
| 固件缺失时 | ⚠️ 降级 | 记录 warn 并继续模拟，不阻塞 |
| 真实 SCSI 传输层（读行、校准数据、上传固件、对焦命令） | ❌ 未实现 | `win_scsi.py` 只有结构体布局、IOCTL 常量与只读探测（枚举设备 / INQUIRY） |
| 真实 Flextight 848 实机验证 | ❌ 未验证 | `doctor` 明确输出「实机扫描验证：未验证」 |
| 其他型号（X1/X5/949/2848/646/343/RF） | ⚠️ 仅名称表 | 3F 型号名映射；扫描器只实现 848 |

## 4. 工作台、导出与运维

| 项目 | 状态 | 说明 |
| --- | --- | --- |
| TIFF 8/16-bit 导出 | ✅ | 无压缩 RGB（灰度模式输出灰度）；16-bit 为 14-bit 左移 2 位并复制高 2 位；嵌入 sRGB ICC；DPI 取文件或 `--dpi` |
| JPEG 导出 | ✅ | 固定 8-bit；质量 1–100，默认 **98**；按质量自动选色度采样：≥95 为 4:4:4（Pillow sampling=0）、≥90 为 4:2:2（1）、其余 4:2:0（2）；嵌入 sRGB ICC，保持原分辨率不缩图；请求 16-bit 时自动降为 8-bit 并在结果中附 `note`；结果返回 `quality`/`subsampling` |
| PNG 导出 | ✅ | 8 / 16-bit 无损 RGB（灰度模式输出 16-bit 灰度）；16-bit 由自写 `fcr/pngio.py` 按 PNG 规范写出大端 16-bit 样本、sRGB ICC（iCCP）与 DPI（pHYs），无 Pillow 16-bit RGB 限制；8-bit 继续走 Pillow；文件明显大于 8-bit |
| TIFF/JPEG/PNG 的 EXIF 写入 | ❌ | 不写 EXIF；仅写分辨率与 ICC |
| 16-bit JPEG、BigTIFF、HEIC、AVIF | ❌ | 未支持（PNG 规范仅有 8 / 16-bit，10-bit 工作流可用 16-bit PNG / TIFF 保存） |
| 相机联机拍摄（H 系列等）、Photoshop 3F 插件、Shell 扩展、FCRP 服务 | ❌ | 不在范围 |
| Web 工作台（简体中文、经典 FlexColor / Windows 7 老电脑外观、无框架） | ✅ | 1400 px 预览；全分辨率只在导出/另存时计算。沿用原版 FlexColor 4.8 布局骨架（标题栏 / 七项菜单 / 左栏 / 画布 / 右六工具窗 / 底部状态栏）与经典浅灰 Win7 控件风格；v1.4.1 仅保留使用逻辑的现代化——顶部命令栏 + 底部胶片图库：多选/文件夹/拖放导入、每张独立设置与持久化图库、←/→ 切换、全部自动校正、批量导出弹窗（JPEG Q98 默认 4:4:4）与结果卡；v1.2.0 提供直方图 / 曲线 / 色彩 / 去色罩 / 细节 / 输出六工具窗与内置《去色罩原理与依据》帮助；v1.4.2 新增浅色（经典，默认）/ 深色 / 自适应（跟随 Windows 系统主题）三种外观；v1.4.3 去色罩面板新增可选灰点吸管、状态行与画面标记，并同步原理帮助第十二节；原生导入对话框设置主窗口 `hwndOwner`、自动置前且不生成重复任务栏按钮；洁净室自绘 SVG 图标，不含原版位图/图标 |
| 本地 HTTP 服务 | ✅ | 默认只绑定 `127.0.0.1:8765`；无登录鉴权，请勿暴露到不可信网络 |
| 最近打开列表 | ⚠️ 内存态 | 仅保存在当前服务进程内，重启后清空（v1.4.0 起图库索引、活动照片与每张照片设置另存于 `out/library/library.json`，重启恢复） |
| 图库与批量任务 | ✅ | 图库条目 id=`sha1(normcase resolved path)[:12]`；文件夹递归导入上限 5000；移除/清空只改索引不删源文件；批量导出重名自动加 `_2`、`_3` 不覆盖；批量任务串行执行，期间可经无锁 `/api/progress` 查询进度 |
| 并发 | ✅ | `ThreadingHTTPServer` + `RLock`，操作串行；没有多用户/多会话隔离 |
| 超大 3F（>1 亿像素）的内存占用 | ⚠️ | 交互打开只取轻量预览（IFD2 / IFD0 抽样），不载入整幅 raw；导出/另存 3F 时才懒加载整幅 raw 并缓存（uint16，2 字节/样本），1.2 亿像素约 0.7 GB，全分辨率显影/导出可能另占数 GB 内存 |
| Windows / macOS / Linux | ✅ | 模拟器、3F、显影、Web、CLI 全平台；macOS 提供 arm64 / x64 原生 `.app` / `.dmg` / `.zip` 安装包（macOS 4.8.13.14 / Windows 4.8.9.1.15 为当前 GitHub 最新 Release `v4.8.13.14` 对应版本，Windows 与 macOS 双架构均已构建发布；核心程序最低 macOS 11.0，内置 AI 组件（Node.js 24 与原生 `image-codec` / `filmdust.node`）要求 macOS 14.0+）：`fcr/desktop.py` 使用 `~/Library/Application Support/FlexColor Reborn` 与 POSIX 文件锁，`fcr/dialogs.py` 用 `osascript` 原生多选文件/文件夹，系统主题读取 `defaults read -g AppleInterfaceStyle`，快捷键 ⌘O/⌘S/⌘E；ad-hoc 签名，首次打开需右键打开或移除 quarantine；`win_scsi.py` 实机 SCSI 传输仅 Windows |
| 在 Windows 上以中文路径工作 | ✅ | 全链路 `pathlib` + UTF-8；实测中文与含空格路径正常 |

## 5. 已实测环境与结果

- **系统**：Windows 11（10.0.26300），Python 3.13.16，numpy 2.5.5，Pillow 13.0.0。
- **单元/集成测试（v1.4.3，Windows 本机）**：`python -m unittest discover -s tests` → **85** 项全部通过（含 `tests/test_density.py` 13 项密度/TIFF/AppState 集成测试与新增灰点中性/清除/拒绝太暗与过曝、`tests/test_import_export.py` 4 项重存 3F/3FR/上传/导出回归、`tests/test_library_modern.py` 7 项图库/批量/JPEG 质量采样/经典主题+三态主题+灰点吸管静态契约/主题 API 与重启持久化测试）。
- **浏览器 UI 冒烟（v1.4.3）**：Edge headless + CDP（`tools/ui_smoke.py`）→ **65** 项全部通过（新增灰点吸管取样/标记/清除断言、关于 1.4.3，以及经典 FlexColor 浅灰主题 `rgb(240,240,240)`、无 `.modern-ui`、命令栏、胶片图库导入与缩略图切换、批量自动校正、批量导出弹窗默认 Q98 4:4:4/16-bit 禁选、真实导出与结果行、清空确认取消、浅色/深色/自适应三态切换与持久化、深色计算样式与直方图/曲线画布底色、自适应解析、菜单切回浅色、六工具窗、密度、缩放、裁切、8-bit 数值框、模式切换、848 固件校验、上传、无 JS 异常），**19 张**界面截图见 `assets/screenshots/`（含新增 `22_density_gray_point.png`，另 3 张 10–12 为安装/卸载向导截图）。
- **37 张 16-bit TIFF 现代工作流真实验证（显影/批处理内核未变，v1.4.0 验证记录保留）**：文件夹导入 37/37 → 批量自动校正 37/37 → 批量导出 JPEG Q98 4:4:4 37/37，输出合计 257.5 MB、平均 **6.96 MB**（3.32–9.69 MB）、尺寸逐张一致、37/37 嵌 sRGB ICC，37/37 OK，无全黑/全白/损坏（详见交付目录 `FlexColorReborn_37张验证_v1.4.0\验证报告.md`）。
- **CLI 冒烟**：`info`、`develop`（16-bit TIFF、JPEG、PNG）、`make3f`、`scan --simulate chart`、`firmware --plan`、`doctor` 全部通过。
- **内置示例**：`examples/demo_848.fff` 为 2244×1683 · 950 dpi · 6×4.5 · take 3 · 24.97 MB（26,183,813 B），由 `assets/demo_scene.jpg` 模拟扫描生成。

### 5.4 macOS 4.8.13.14 / Windows 4.8.9.1.15 验证（当前）

- **平台版本号**：`version_for_platform("win32") == "4.8.9.1.15"`、`version_for_platform("darwin") == "4.8.13.14"`；`fcr.__version__`、界面页脚 / 关于框、CLI、API、Windows PE 资源与安装包一致。已随 GitHub Release `v4.8.13.14` 发布，旧 Release `v4.8.13.11` 与历史归档保留。
- **内置离线 AI 三件套**：`tools/prepare_ai_bundle.py` 将 `film-dust`（MIT）、`PURE Neg`（FibreNet，MIT）与 `OpenRevelare Models` 官方 `pureneg-cbcc9fc825ba-v1` 运行时（模型宿主 GPL-3.0）按官方清单大小与 SHA-256 校验、解压并运行真实适配器自检，生成 269 个文件 / 210,038,197 B 的 `components/` 预打包目录。`build_windows_installer.py` 与 `build_portable.py` 默认以 `seed/components` 打进 PyInstaller（`--no-bundle-ai` 可关闭；旧 pyi 产物缺组件时自动重建），`build_macos.py` 提供 `--bundle-ai` 开关。组件不进入源码仓库与 Git 历史。
- **首次启动释放**：`fcr/desktop.py::_seed_bundled_components` 在全新数据目录释放组件本体与 active 指针，采用临时目录 + `os.replace` 原子落盘；旧指针版本较低时升级到内置版本，用户已更新到更高版本时保持不动，指针目标缺失时回退内置版本，拒绝越界 `dir` 指针。安装版、单文件便携版与文件夹便携版均复用该路径。
- **自动更新与推理**：保留启动 1.5 s 后检查 / 运行中每 6 小时 / 手动 `POST /api/dust/ai/check-update` 与 `/api/dust/ai/update`；更新需 GitHub Releases API 的 SHA-256 摘要，在 `components/.install-*` 暂存并通过 64×64 合成 TIFF 的 Node / PURE Neg 适配器探测后原子切换 `pureneg-active-<平台>.json`，失败保留当前版本；`FCR_PURENEG_AUTO_UPDATE=0` 可关闭后台检查。检测输出全分辨率稀疏增量与预览增量，存于 `dust_masks/<24位hex>.npz`，供预览 / 实时预览 / 导出 / 16-bit 导出与镜像复用。
- **界面与 8 语言**：AI 面板显示组件状态、已装版本、更新状态、推理后端，提供修复重装 / 更新 / 检查更新 / 清除、灵敏度、极性、四类瑕疵、启用开关、检测并修复、进度条与结果分类；许可与安装提示更新为「安装包内置、离线可用、仍可自动更新」，7 个目标语言同步替换，八语言各 1409 条。
- **测试**：`pytest tests -q` → **160 passed, 2 skipped, 26 subtests passed**；`tests/test_ai_dust_v481313.py` 共 17 tests（新增内置组件首次释放 / 升级 / 保留更高版本 / 缺失回退 / 越界指针拒绝）；`tools/ui_smoke.py` → **87 / 87 通过**（AI 面板显示 `pureneg-cbcc9fc825ba-v1`、DirectML · ONNX、新许可文案、`overflowX=0`，截图 `08b_fx_ai.png`），无未捕获 JS 异常；`node --check`（app.js / i18n.js / i18n-data.js）与 `python -m compileall -q fcr tests tools` 通过。
- **真实离线 E2E**：静默安装 4.8.9.1.15 后，以全新数据目录分别运行安装版、单文件便携版、文件夹便携版：均自动释放 269 个文件、`/api/dust/ai/status` 返回 `installed=true` / `installed_release=pureneg-cbcc9fc825ba-v1` / `provider=directml` / `model_format=onnx`；在 `FCR_PURENEG_AUTO_UPDATE=0` 离线条件下 `POST /api/dust/ai/detect` 三路全部成功检出并修复 **51 处 / 32,386 像素**；卸载后应用目录与 HKCU 卸载项清理干净。
- **Windows 发布产物（4.8.9.1.15）**：
  - `FlexColor_Reborn_Setup_v4.8.9.1.15.exe`（约 173 MB）、`FlexColor_Reborn_Portable_v4.8.9.1.15.exe`（约 173 MB）、`FlexColor_Reborn_Portable_v4.8.9.1.15.zip`（约 173 MB）；SHA-256 见 Release 附件 `SHA256SUMS.txt`。
- **macOS 发布产物（4.8.13.14）**：`Build macOS` 工作流在 `macos-latest`（arm64）与 `macos-15-intel`（x64）上以 `--bundle-ai` 构建 `.dmg` / `.zip`，执行 ad-hoc 签名、无头冒烟与首次启动内置组件释放检查（`/api/dust/ai/status` 为 `installed=true` / `pureneg-cbcc9fc825ba-v1`）；校验值见 `SHA256SUMS_macOS_arm64.txt` / `SHA256SUMS_macOS_x64.txt`。主程序最低 macOS 11.0，内置 AI 运行时要求 macOS 14.0+。

### 5.3 macOS 4.8.13.11 / Windows 4.8.9.1.12 验证（历史）

- **平台版本号**：`version_for_platform("win32") == "4.8.9.1.12"`、`version_for_platform("darwin") == "4.8.13.11"`；`fcr.__version__`、界面页脚 / 关于框、CLI、API、Windows PE 资源与安装包一致。
- **Bug 修复回归**：灰度图 + 非中性胶片特效维度契约、虚拟副本批量恢复 `library_id`、非当前历史追加截断 redo、显影 / 裁剪防抖在切换 / 导入 / 批量 / 导出 / 历史操作前结算、显影请求序号中止旧响应、密度操作串行队列、非法数值参数返回 400、批量导出 JPEG bits 汇总为 8、TIFF 禁止另存 3F、14-bit Highlight 越界。
- **测试**：`pytest tests -q` → **143 passed, 2 skipped, 26 subtests passed**；新增 `tests/test_bugfix_v481310.py`（7 tests + 8 subtests）；`tools/ui_smoke.py` → **86 / 86 通过**，无未捕获 JS 异常；`node --check fcr/web/app.js`、`python -m compileall -q fcr tests` 通过。
- **8 语言与经典界面**：本版本未改动界面结构与语言包；保留原版 FlexColor / Windows 7 老电脑外观、浅色 / 深色 / 自适应主题和 8 种界面语言。
- **Windows 本地产物（4.8.9.1.12）**：由 tag 对应提交重新构建安装包、单文件便携版、文件夹便携版与源码包；校验值见 Release `v4.8.13.11` 的 `SHA256SUMS.txt`，不沿用上一版本数值。
- **macOS（4.8.13.11）**：`Build macOS` 在 arm64 / x64 双架构完成单测、构建、ad-hoc 签名、无头冒烟与 Info.plist 版本校验后上传同一 Release；分架构校验值见 `SHA256SUMS_macOS_arm64.txt` / `SHA256SUMS_macOS_x64.txt`。

### 5.2 macOS 4.8.13.9 / Windows 4.8.9.1.10 验证（历史）

- **平台版本号**：`version_for_platform("win32") == "4.8.9.1.10"`、`version_for_platform("darwin") == "4.8.13.9"`；`fcr.__version__`、界面页脚 / 关于框、CLI、API、Windows PE 资源与安装包一致。
- **放大后直接拖动平移**：适应窗口时左键拖动仍为框选放大；放大到超出视口后 `body.canvas-pannable` 生效，左键直接拖动平移画面（`grab` / `grabbing` 光标，不需要空格或中键），`Shift + 拖动` 仍框选放大；中央滚轮以指针为锚点缩放、双击切换适应 / 100%、`Esc` 取消；修复 / 裁剪工具、灰点吸管与灰点标记、分屏手柄、对比条与控件不被抢占；缩放 tooltip 同步 7 个目标语言。
- **3F 能力路线调研**：新增 `docs/3F_CAPABILITY_ROADMAP.md`（Camera Raw / Photoshop、像素蛋糕公开文档与 GitHub darktable / RawTherapee / ART / NegPy）；围绕 3F 去色罩建议优先加入溢出 / 阴影预警与片基自动采样、局部蒙版调整、密度域印相曲线、完整调整栈选择性复制 / 粘贴 / 同卷同步；本轮未实现未确认的新功能，也未对 Photoshop / 像素蛋糕二进制做逆向。
- **Windows 11 本机**：`pytest tests` → **124 passed, 2 skipped, 18 subtests passed**；`tools/ui_smoke.py` → **85 / 85 通过**（新增放大后左键直接拖动平移、放大后 Shift+拖动框选两项真实 CDP 手势断言）；五大功能浏览器检查 **31 passed, 0 failed**；八语言漏译检查 **0 处**；`node --check app.js / i18n.js / i18n-data.js` 通过；`i18n-data.js` 为 7 个目标语言 × 1212 条 strings + 13 blocks；37 张截图（34 张 `4.8.9.1.10` 当前界面 / 功能截图 + 3 张安装 / 卸载向导截图）。
- **Windows 产物（4.8.9.1.10）**：重新构建 `FlexColor_Reborn_Setup_v4.8.9.1.10.exe`（52,399,104 B，SHA-256 `3c39dd6f956a882366a80c601b662c4be93d437abf1a2602cd70ea5a35294a23`）、`FlexColor_Reborn_Portable_v4.8.9.1.10.exe`（52,221,313 B，SHA-256 `30ec3b14d2d4d7837678042770f4697582e1ecaae235a5f26e50d1fec7a87e49`）、`FlexColor_Reborn_Portable_v4.8.9.1.10.zip`（52,158,580 B，SHA-256 `9bda92618a8324afe9a0f68a67fc99ae76db56d58f78bb0fd84eea7af48344a4`，125 条目）；PE 版本资源均为 `4.8.9.1.10`。
- **macOS（4.8.13.9）**：按要求本轮不推送 GitHub、不触发 `Build macOS`；已同步 `fcr/__init__.py`、`tools/build_macos.py`、`tools/macos_smoke.py` 与文档版本号，macOS 双架构安装包待下次发布构建并验收。

### 5.1 macOS 4.8.13.8 / Windows 4.8.9.1.9 验证（历史）

- **平台版本号**：`version_for_platform("win32") == "4.8.9.1.9"`、`version_for_platform("darwin") == "4.8.13.8"`；`fcr.__version__`、界面页脚 / 关于框、CLI、API、Windows PE 资源与安装包一致。
- **五大功能**：修复画笔（环带匹配 + 内容感知 + 羽化）与仿制图章（固定偏移取样、移动取样点、撤销一笔 / 清空）；最多 30 步历史 / 30 个命名快照 / 虚拟副本；真实裁剪、拉直（自动缩边不露黑角）与垂直 / 水平透视校正；Export As 成片预览与单张 / 批量预计文件大小；`FlexEdit` 非破坏调整栈与同卷参数保存 / 应用 / 删除（不覆盖目标裁剪修复与分辨率）。
- **多语言收口**：`i18n-data.js` 为 7 个目标语言 × 1211 条 strings + 13 blocks；修复与新建的四个面板（修复 / 史册 / 裁剪 / 输出）在 en / ar / fr / ru / es 面板检查中 CJK 残留为 0，ja 仅汉字不判漏译；阿拉伯语 RTL 空列表显示阿语、法语导出按钮两行完整。
- **Windows 11 本机**：`pytest tests` → **124 passed, 2 skipped, 18 subtests passed**（含 `tests/test_features_v48919.py` 7 项）；`tools/ui_smoke.py` → **83 / 83 通过**；五大功能浏览器检查 **31 passed, 0 failed**；八语言漏译检查 **0 处**；`node --check app.js / i18n.js` 通过；37 张截图（34 张 `4.8.9.1.9` 当前界面 / 功能截图 + 3 张安装 / 卸载向导截图）。
- **Windows 产物（4.8.9.1.9）**：重新构建 `FlexColor_Reborn_Setup_v4.8.9.1.9.exe`（52,392,448 B，SHA-256 `206dea2220f45ba6dd1745ab88594c8e047155b3276fe9390116ce6eff4c4ad4`）、`FlexColor_Reborn_Portable_v4.8.9.1.9.exe`（52,220,008 B，SHA-256 `853ec9b7ed6f753c82b8570aef7439a260ebe0e220ecfc3c79d91bb005e3055c`）、`FlexColor_Reborn_Portable_v4.8.9.1.9.zip`（52,155,788 B，SHA-256 `650d2c9a6b52b2e805c6e62581e10238f6443f900c1fe2cae989443e0ab36a8a`，125 条目 ZIP 完整性与顶层目录校验通过）；PE 版本资源均为 `4.8.9.1.9`。静默安装版、单文件便携版、文件夹便携版 E2E 均通过，验证版本、裁剪 / 透视、修复笔刷、历史 / 快照、同卷参数、虚拟副本、Export As 预览与批量估算、真实单张 / 批量导出与原始预览；静默卸载后目录与卸载注册表项清理干净。
- **macOS（4.8.13.8）**：按要求本轮不推送 GitHub、不触发 `Build macOS`；已同步 `fcr/__init__.py`、`tools/build_macos.py`、`tools/macos_smoke.py` 与文档版本号，macOS 双架构安装包待下次发布构建并验收。

### 5.1 macOS 4.8.13.7 / Windows 4.8.9.1.8 验证（历史）


- **平台版本号**：`version_for_platform("win32") == "4.8.9.1.8"`、`version_for_platform("darwin") == "4.8.13.7"`；`fcr.__version__`、界面页脚 / 关于框、CLI、API、Windows PE 资源与安装包一致。
- **画布直接缩放与平移**：左键在照片上拖动框选放大并居中（实时显示目标倍率，上限 600%，最小 6 px 才生效，`Esc` 取消）；滚轮以指针为锚点缩放并在缩回适应后回到适应模式；按住空格或鼠标中键拖动平移；画布双击切换适应 / 100%。手势不会抢占灰点取样 / 灰点标记拖动、分屏分割线、对比条按钮与右键菜单；指针取消与窗口失焦会清理拖动状态。
- **Windows 11 本机**：`pytest tests` → **110 passed, 2 skipped**（112 项）；`tools/ui_smoke.py` → **83 / 83 通过**（4 项新增真实 CDP 手势检查；24 张当前 `4.8.9.1.8` 截图，含 `23_zoom_marquee.png`、`24_zoom_box_result.png`；连同 3 张安装 / 卸载向导截图共 27 张）；无未捕获 JS 异常；`node --check` 通过 `app.js` / `i18n.js` / `i18n-data.js`；无头 Edge 八语言 E2E 输出 `E2E OK`，`i18n-data.js` 为 7 个目标语言 × 1005 条 strings + 13 个 blocks。
- **Windows 产物（4.8.9.1.8）**：重新构建 `FlexColor_Reborn_Setup_v4.8.9.1.8.exe`、`FlexColor_Reborn_Portable_v4.8.9.1.8.exe` / `.zip`；PE 版本资源、静默安装版、单文件便携版、文件夹便携版 `/api/state` 均为 `4.8.9.1.8`；E2E 验证缩放资源、i18n、图库标记、单张 / 批量导出与原始预览；静默卸载后安装目录与卸载注册表项清理干净。
- **macOS（4.8.13.7）**：按要求本轮不推送 GitHub、不触发 `Build macOS`；已同步 `fcr/__init__.py`、`tools/build_macos.py`、`tools/macos_smoke.py` 与文档版本号，macOS 双架构安装包待下次发布构建并验收。

### 5.1 macOS 4.8.13.6 / Windows 4.8.9.1.7 验证（历史）

- **平台版本号**：`version_for_platform("win32") == "4.8.9.1.7"`、`version_for_platform("darwin") == "4.8.13.6"`；`fcr.__version__`、界面页脚 / 关于框、CLI、API 与各自平台安装包一致。
- **三项新功能**：调色前后对比（画布顶部「原片 / 分屏 / 成片」三段对比条、左栏「查看原片 / 分屏对比」、「查看」菜单、按住 `\` 临时看未调整原片、松开恢复）；Camera Raw 风格右键菜单（画布：适应窗口 / 100% / 放大缩小、查看原片 / 分屏 / 成片、自动色阶 / 自动去色罩、重置、导出当前照片、另存 3F、0–5 星、留用 / 排除旗标、五色色标与清除、在资源管理器中显示、复制文件路径；缩略图另含打开、批量导出、从图库移除）；像素蛋糕式胶片条（卡片五星星级 / 旗标 / 色标圆点 / 已调整 / 已导出徽标、全部 / 已调整 / 留用 / 已导出筛选、图库顺序 / 文件名 / 星级优先 / 已调整优先排序、左右滚动、快捷键 P/X/U/0–5/6–9/`\`）。界面保持经典 FlexColor / Windows 7 外观与深色 / 浅色 / 自适应主题。
- **后端与持久化**：`library.json` 条目新增 `rating`（0–5）、`flag`（`"" / pick / reject`）、`color_label`（`"" / red / yellow / green / blue / purple`）、`exported`（bool）；`POST /api/library/mark` 校验并持久化标记（2.5、6、-1、`true`、非法旗标 / 色标返回 400，未知 id 返回 404）；单张与批量导出成功后自动将对应条目置为 `exported=true`；`POST /api/reveal` 在 `select_file=true` 时 Windows 调用 `explorer.exe /select`、macOS 调用 `open -R`。
- **Windows 11 本机**：`pytest tests` → **110 passed, 2 skipped**（112 项；`tests/test_library_modern.py` 8 项，新增 `test_07_library_marks_exported_and_reveal_select` 覆盖标记持久化 / 清除归一化 / 非法值 / 导出联动 / 资源管理器定位）；真实浏览器 UI 冒烟 `tools/ui_smoke.py` **79 / 79 通过**，无未捕获 JS 异常，22 张当前 `4.8.9.1.7` 界面截图（含前后对比、画布右键菜单、胶片条标记与筛选、批量导出已导出徽标；连同 3 张安装 / 卸载向导截图共 25 张）；`node --check` 通过 `i18n.js`、`i18n-data.js`、`app.js`。
- **八语言与 RTL**：无头 Edge 八语言 E2E 输出 `E2E OK`；`i18n-data.js` 为 7 个目标语言 × 1004 条 strings + 13 个 blocks；1600 / 1360 px 宽度下俄语、阿拉伯语、法语界面检查胶片栏头部无溢出、画布右键菜单全部在视口内，阿拉伯语 RTL 镜像正常；右键菜单固定 272 px，长标签省略并以 `∅` 表示清除旗标 / 色标，法语、阿语标记行不溢出。
- **Windows 产物（4.8.9.1.7）**：重新构建 `FlexColor_Reborn_Setup_v4.8.9.1.7.exe`、`FlexColor_Reborn_Portable_v4.8.9.1.7.exe` / `.zip`；单文件便携版与静默安装后的安装版实测 `/api/state` 版本 `4.8.9.1.7`，验证新标记接口、前后对比 / 右键菜单 / 胶片条静态资源与静默卸载清理。
- **macOS 真实构建（4.8.13.6）**：由 GitHub Actions `Build macOS` 工作流在 `macos-latest`（arm64）与 `macos-15-intel`（x64）上构建、ad-hoc 签名、`tools/macos_smoke.py` 验证 `/api/state` 与 `Info.plist` 版本 `4.8.13.6`、`LSMinimumSystemVersion=11.0`；结论与 SHA-256 以 Release `v4.8.13.6` 的 `SHA256SUMS.txt` 与 CI 运行记录为准。

### 5.2 macOS 4.8.13.4 / Windows 4.8.9.1.5 验证（历史）

- **灰点连续拖动实时预览（当前）**：去色罩「吸取灰点」取样后保持取样模式，点击/按住拖动画面可连续移动灰点并实时预览去色罩；松开后仍可继续拖动测试，黄色十字标记也可直接拖动；`Esc` 取消拖动并恢复原灰点，无效区域（过暗/高光溢出）原位灰点不被污染。后端 `live=true` 使用 `live_raw_preview` 半分辨率渲染并跳过直方图/图库落盘，松开后自动回全分辨率保存最终灰点。
- **八语言界面（自 4.8.9.1.4 / 4.8.13.3 起）**：界面支持 `zh-CN`、`zh-TW`、`en`、`ja`、`ar`、`fr`、`ru`、`es` 共 8 种语言；菜单栏右侧语言选择器即时切换（无刷新），持久化到 `localStorage['fcr.lang']` 与 `library.json` 的 `ui_language`，并通过 `POST /api/language` 同步服务端；阿拉伯语 `dir="rtl"` 镜像布局；静态文案、动态 toast / 状态 / 弹窗、画布文案与 13 个帮助块完整本地化（无外部依赖 `i18n.js` + `i18n-data.js`）；灰点拖动新增文案已同步 7 个目标语言词典（930 条/语言）。
- **平台版本号**：`version_for_platform("win32") == "4.8.9.1.5"`、`version_for_platform("darwin") == "4.8.13.4"`；`fcr.__version__`、界面页脚 / 关于框、CLI、API 与各自平台安装包一致。
- **Windows 11 本机**：`pytest tests` → **106 passed, 2 skipped**（含 `test_appstate_gray_live_preview_uses_half_res_and_keeps_full_sample`）；真实浏览器 UI 冒烟 `tools/ui_smoke.py` **68 / 68 通过**（19 张当前 `4.8.9.1.5` 截图，含 3 项灰点拖动检查，无未捕获 JS 异常）；真实鼠标 CDP 拖动 E2E 通过（实时预览、松开保持模式、直接拖标记、`Esc` 取消恢复、过暗区域原位保护）；`node --check` 通过 `i18n.js`、`i18n-data.js`、`app.js`；无头 Edge 八语言 E2E 输出 `E2E OK`。
- **Windows 产物（4.8.9.1.5）**：重新构建 `FlexColor_Reborn_Setup_v4.8.9.1.5.exe`、`FlexColor_Reborn_Portable_v4.8.9.1.5.exe` / `.zip`；单文件便携版与静默安装后的安装版实测 `/api/state` 版本 `4.8.9.1.5`、含 `i18n.js` / `i18n-data.js`、灰点 `live=true` 实时取样接口正常，静默卸载清理干净。
- **macOS 真实构建（4.8.13.4）**：由 GitHub Actions `Build macOS` 工作流在 `macos-latest`（arm64）与 `macos-15-intel`（x64）上构建、ad-hoc 签名、`tools/macos_smoke.py` 验证 `/api/state` 与 `Info.plist` 版本 `4.8.13.4`、`LSMinimumSystemVersion=11.0`；结论与 SHA-256 以 Release `v4.8.13.4` 的 `SHA256SUMS.txt` 与 CI 运行记录为准。

### 5.2 macOS 4.8.13.2 / Windows 4.8.9.1.3 验证（历史）

- **平台版本号**：`version_for_platform("win32") == "4.8.9.1.3"`、`version_for_platform("darwin") == "4.8.13.2"`；`fcr.__version__`、界面页脚 / 关于框、CLI、API 与各自平台安装包一致。
- **Windows 11 本机**：`python -m unittest discover -s tests` → **105 项运行：103 通过、2 跳过**（macOS 上 POSIX 文件锁用例会执行，因此 104 通过、1 跳过）。`tests/test_macos.py` 20 项覆盖 `fcr/desktop.py` 的 macOS/Linux 路径与浏览器探测、`osascript` 对话框解析/取消、`defaults` 主题读取与超时、⌘ 快捷键/帮助/构建脚本与 CI 静态契约，以及 `otool -l` 最低版本解析（忽略 `LC_SOURCE_VERSION`）和 `make_checksums.py` 的 LF 输出测试。固件断言在无 `FCR_FIRMWARE_DIR` 时改为显式降级断言（公开仓库不附带原厂固件）。
- **浏览器 UI 冒烟（Windows 4.8.9.1.3，Windows 11）**：Edge headless + CDP（`tools/ui_smoke.py`）→ **65 / 65 通过**，无未捕获 JS 异常，输出 **19 张**界面截图；关于对话框与页脚均显示 `v4.8.9.1.3`（Windows 版资产沿用 v4.8.13.1 验收产物，未改动）。
- **macOS 真实构建（4.8.13.2）**：由 GitHub Actions `Build macOS` 工作流在 `macos-latest`（arm64）与 `macos-15-intel`（x64）上执行 `tools/build_macos.py` → ad-hoc `codesign --verify --deep --strict` → `tools/macos_smoke.py`（`--no-browser` 启动 `.app`，校验 `/api/state` 与 `Info.plist` 版本 4.8.13.2、`LSMinimumSystemVersion=11.0`、`system_dark` 为布尔值、示例释放、`/` 与 `/static/app.js`）→ `ditto` 解压 zip 二次验签 → `hdiutil imageinfo`；结论与 SHA-256 以 Release `v4.8.13.2` 的 `SHA256SUMS.txt` 与 CI 运行记录为准。
- **macOS 11.0 兼容与校验和修复（4.8.13.2）**：工作流通过 `pip download --platform` 强制使用 NumPy 2.5.5 的 `macosx_11_0_arm64`（arm64）/ `macosx_10_13_x86_64`（x64）wheel，两 wheel 实测 19 个 `.so` 的最低系统版本分别为 11.0 / 10.13；`build_macos.py` 对 `.app` 内全部 Mach-O 执行最低系统版本守卫（高于 11.0 即失败）；合并 `SHA256SUMS.txt` 使用 `tools/make_checksums.py` 写入 LF 行尾，可直接被 Linux / macOS 的 `sha256sum -c` 校验。
- **未在真实 Mac 人工验证的部分**：`osascript` 文件对话框的实际桌面交互、无 Chromium 浏览器时默认浏览器回退与 `osascript` 提示框、Gatekeeper 首次右键打开流程；这些逻辑有单元测试模拟覆盖，但最终体验建议在 Mac 上实测一次。
- **限制**：macOS 版不提供原厂 Flextight 848 实机 SCSI 传输（`win_scsi.py` 仅在 Windows 生效）；没有 Apple Developer ID，`.app` 为 ad-hoc 签名，不含公证（notarization）。

## 6. 交付前修复的一个真实缺陷（记录）

在单元测试对齐阶段发现并修复了 `pipeline._gradation_lut14` 的量纲错误：此前把 0..16383 的 14-bit 输入直接当作 8-bit 横坐标（0..255）去插值 256 项点曲线表，导致所有大于 255 的像素都被钳到曲线末端（画面整体发白）。修复方式是在查表前把输入换算到 8-bit 域（`x8 = x14 * 255 / 16383`），输出再放大回 14-bit，并补充了恒等曲线与提亮曲线测试。`examples/demo_848.fff` 与全部截图均在修复后重新生成。

v1.2.0 密度域交付前由新增测试捕获并修复：
- `#density-fit` 缺少 `data-density-bind="FitToCineonBase"`，界面无法切换 `FitToCineonBase`；
- `density.sample_patch()` 未把更新后的 `DensityCorrection` 写回 `corr`，导致吸管取样不生效。

两项均由 `tools/ui_smoke.py` 与 `tests/test_density.py` 回归覆盖。

v1.3.0 修复记录：
- 导入/读取：`ScanFile.open` 不再强制 FlexColor 私有标签，支持 Photoshop 重存单 IFD 3F；经典 3F `sample >> 2` 直接进入工作域，去掉二次 gamma2 平方；拒绝 `.3fr` 并说明；`open_path` 懒加载预览（1.24 GB 原生 X5 3F 打开约 0.16 s，714 MB 重存 3F 约 0.21 s，均不再载入整幅 raw）；
- 显影管线：按逆向原式重写 tone LUT / 负片曲线 / Contrast / Brightness / ColorMap / Lightness / USM / 灰阶，修复彩色负片 3F 渲染成过曝青白片的问题；
- 前端/运行期：`showExportResult` 的未定义变量 `bitsTxt` 导致导出成功后抛 ReferenceError；打开对话框缺少本地文件选择/浏览器上传/拖放；新增 `fcr/dialogs.py` 原生文件对话框与流式 `/api/upload`。

v1.4.0 修复记录：
- 文件夹导入：`AppState._resolve_input` 原统一拒绝目录，导致「导入文件夹」必报“不是文件”；新增 `allow_dir` 参数，`add_paths` 允许目录并递归枚举，`open_path` 仍仅接受文件；
- 弹窗与按钮：`.btn` 的 `display:inline-flex` 覆盖 `[hidden]` 导致批量导出弹窗未导出时提前显示「打开输出文件夹」；新增 `body.modern-ui [hidden]{display:none!important}`；移除 `.modal-backdrop` 淡入动画避免打开瞬时半透明；导入弹窗主按钮改整行避免文字裁切；
- 前端静态契约：删除 `app.js` 对不存在 DOM id `#fs-batch-auto` / `#fs-batch-auto-list` 的引用；
- 主题与布局：曲线端点标签对比度、`#cb-file-name` 宽度 340→460 px、`<select>`/曲线/去色罩/帮助表格/浮层等深色样式补齐、直方图/曲线按主题重绘、缩略图错误占位与 `CSS.escape` 安全选择；
- 导出体积：默认 JPEG 质量 92→98，并按质量自动选 4:4:4 / 4:2:2 / 4:2:0 色度采样，37 张 16-bit TIFF 实测平均 6.96 MB（旧版约 2.25 MB）。

v1.4.1 修复记录（UI 风格纠正，功能内核不变）：
- **视觉回退为原版老电脑风格**：按用户澄清「现代化只改功能和用法，UI 保持过去的老电脑风格 / 原版哈苏 FlexColor」移除 `body.modern-ui`、全部 `--m-*` 深色变量、暗房玻璃质感覆盖与 `app.js` 中动态深色直方图/曲线分支；`<body>` 改为 `class="no-file classic-ui"`，恢复浅灰 `#f0f0f0` 面板、白色凹陷输入框、经典凸起按钮、蓝滑块、宋体/Tahoma 12 px 与 Aero 蓝标题栏弹窗。
- **新增组件的经典皮肤**：命令栏、胶片图库（缩略图选中框、3F/TIFF 角标、已调整标记、移除按钮、Win7 绿色进度条）、空状态、导入弹窗、批量导出弹窗、进度/结果卡与确认框全部以经典 Win7/FlexColor 控件样式重写；桌面壳（`?desktop=1`）五行模板修正为 `24px 32px minmax(0,1fr) 24px`（菜单栏/命令栏/工作区/状态栏）。
- **空状态主按钮不可读**：`#empty-open` 继承 `.empty-frame` 的浅色文字，落在浅色经典按钮上几乎看不见；`.btn.accent` 显式设置 `color:#111` 并补充 `.empty-state .btn` 深色文字约束。
- **`[hidden]` 全局修复**：由 `body.modern-ui [hidden]` 改为 `[hidden]{display:none!important}`，在经典主题下继续防止 `.btn { display:inline-flex }` 覆盖隐藏态。
- **历史保留**：v1.4.0 深色主题版产物与验证记录原样保留于 `dist/` 与 `CHANGELOG.md`，不覆盖；v1.4.1 单测 82/82、UI 冒烟 57/57 与 E2E 全部重新执行。

v1.4.2 修复与新增记录：
- **原生导入对话框层级与任务栏**：`fcr/dialogs.py` 文件多选 / 文件夹对话框原 `hwndOwner=None`，在 Edge `--app` 桌面壳中会被主窗口遮挡并生成独立任务栏按钮；v1.4.2 设置可见主窗口为 owner、临时置顶并激活后恢复 `HWND_NOTOPMOST`，同时设置 `WS_EX_TOOLWINDOW`、移除 `WS_EX_APPWINDOW`。真实安装版的 Edge 应用窗口下经 E2E 验证（owner 归属、置前、无 `WS_EX_APPWINDOW`、任务栏去重）。
- **浅色 / 深色 / 自适应主题**：默认保持浅色经典皮肤；深色仅覆盖经典皮肤配色变量与组件样式，不改变布局；自适应读取 Windows `AppsUseLightTheme` 并在切换/聚焦/可见性变化/每 20 s 重新解析；`POST /api/theme` 校验三态并随 `library.json` 持久化，非法值返回 400。
- v1.4.2 单测 83/83、UI 冒烟 63/63（18 张界面截图）与 E2E（安装/卸载/便携版/真实窗口原生对话框/主题持久化）全部通过。

v1.4.3 新增记录（灰点吸管）：
- **后端**：`DensityCorrection` 新增 `GrayPoint` / `GrayPointXY` / `HasGrayPoint`；`sample_patch(kind="gray")` 取小片中位数并按 `raw/raw_max` 存储，拒绝太暗/高光溢出样本；`gray_point_state()` 在显示线性域按 Rec.709 亮度守恒推导三通道增益（0.20–5.00 钳位），Cineon10 改为等效码值平移；`render_density()` 应用灰点校准；`analyze()` 返回 `gray` 摘要；`clear_gray_point()` 与 `POST /api/density/gray/clear` 仅清除灰点。
- **界面与帮助**：去色罩面板新增「吸取灰点」「清除灰点」、灰点状态行和画面标记，点击画面取样，Esc 取消；深色主题同步适配；内置帮助新增《可选补充：灰点吸管（对应 Photoshop 色阶/曲线流程）》并收录 Adobe 官方帮助链接；`docs/DENSITY_PRINCIPLES.md` 同步为十二节完整说明。
- **边界**：灰点吸管是“假设该点为中性灰”的可选显示域校正，不能替代密度域片基/白场对齐，也不保证与 Photoshop 逐像素一致；选错有颜色区域或混合光场景会被带到错误偏色。
- **E2E 验收（`.build/e2e_v143.log`）**：Setup 静默安装 rc=0、注册表版本 1.4.3；真实 Edge 应用窗口下原生文件/文件夹对话框 owner/置前/任务栏去重保持通过；主题三态持久化与非法值 400 通过；2 张自造 16-bit 带色罩合成负片文件夹导入 2/2 → 批量自动校正 2/2 → 密度负片预设 + 自动对齐 → 中心灰点 `gains=[0.7218,1.0825,1.614]`、`[88,72,59]→[75,75,75]`、残差 0 → JPEG Q98 4:4:4 导出中心实测 `[74.85,74.97,74.62]`（最大差 0.34）、588 B ICC → 清除灰点保留 95/685 → 再取样并随重启恢复 → 批量导出 2/2 Q98 4:4:4；静默卸载 rc=0；单文件便携版 1.4.3 预览 1400×1050、主题 API 通过。

## 7. 如何自行验证兼容性

1. 用本软件 `python -m fcr info your.fff` 打开由 FlexColor 4.8 写出的 3F：检查尺寸、dpi、设置来源（`xml`/`binary`/`legacy`）、IFD 数量与预览尺寸。
2. 用 `python -m fcr develop your.fff -o out\check.tif --preset none` 导出 16-bit TIFF，与原软件在同设置下的导出对比（预期：`none` 是恒等 + gamma2 解码，差异应只来自 gamma2 有损编码 ±2 LSB 与缩放取整）。
3. 用 `python -m fcr make3f` 写出的 3F，可在原软件中尝试打开（未做原软件侧的兼容性承诺；如原软件拒绝，请保留文件与 `info` 输出以便定位）。
4. 实机：`python -m fcr doctor` 会标明实机未验证；`win_scsi.py` 的探测是只读的，不会向扫描仪发送写命令。
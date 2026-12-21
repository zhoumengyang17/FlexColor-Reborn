# 去色罩原理与依据 · Cineon 密度域完整说明

本文是 FlexColor Reborn v1.2.0 内置「去色罩」引擎的底层原理与依据文档，与软件内「帮助 → 去色罩原理与依据（完整说明）」内容对应。它整合了小红书笔记《很多朋友对去色罩还是很头疼》（作者 Mo0OLi，2025-06-24 发布、2025-09-03 最后更新）的正文、8 张配图、正文引用的 Cineon 理论，以及该笔记全部 104 条评论（33 条一级评论 + 71 条回复）中公开讨论的方法、修正与边界。所有算法为本项目按公开数学公式独立实现，不复制任何 GPL 源码。

## 一、色罩是什么，为什么普通白平衡不够

彩色负片的片基不是透明的，而是带橙黄色。扫描仪或相机翻拍时，光线穿过片基和染料层，蓝通道被片基吸收得最多、红通道最少，因此同一块未曝光片基在 RAW 里呈现明显偏橙的 `R > G > B`。这个由片基和染料层叠加产生的整体偏色就是“色罩”（orange mask）。

它不是一个固定的 RGB 偏移：不同通道的密度不同、反差也不同。直接在显示 RGB 里拉白平衡或找灰点，只能做近似校正，容易把高光和暗部一起带偏；在密度域按通道分别对齐黑白场，才能把“片基造成的色罩”和“场景本身的颜色”分开。

## 二、理论基础：密度域与 Cineon 对数编码

胶片扫描仪测到的是透射率 \(T\)，而胶片特性通常用密度 \(D\) 描述：

\[
D = \log_{10}(1 / T) = -\log_{10}(T)
\]

在 scene-linear 数据中，令 \(T = \text{raw} / \text{raw\_max}\)（3F 的 14-bit `raw_max = 16383`；16-bit TIFF 的 `raw_max = 65535`），即可得到每通道密度 \(D\)。Cineon 10-bit 对数编码每码约 **0.002 密度**，1023 码覆盖约 **2.048 D**；其关键锚点为：

| 锚点 | 10-bit 码值 | 含义 |
| --- | --- | --- |
| Dmin / 黑点 | 95 / 1023 | 未曝光片基的最低密度处；低于 95 属于“比片基更黑”的区域 |
| 18% 中灰 | 约 470 / 1023 | 中灰参考，约 18% 反射率 |
| 90% 漫射白 / 白点 | 685 / 1023 | 高光参考；高于 685 是比白更亮的高光 |

现代 ARRI LogC / Sony S-Log 等 Log 编码都受到 Cineon 思路影响。把负片显影成 Cineon 对数中间片，再通过标准色彩管理转到 Rec.709 / sRGB，或先转到 ARRI Wide Gamut + LogC3 再套还原 LUT，就是笔记后半段的工作流。

> **为什么必须在密度域**：NamiColor 的作者说明扫描仪测的是透射率，输入需先取 \(\log_{10}\) 转到密度域；线性/透射率域里各通道曲率不同，很难用统一 gain 对齐；常规 gamma 修正只是对数的近似。NamiColor 3.1 源码注释用 **93/1023** 做 `postLift`，与理论/笔记中的 **95/1023** 相差 2 码；本软件采用 95 作为片基锚点，并允许 ±32 码黑位偏移做微调。

## 三、本软件实现的完整公式

对每个通道 \(c \in \{R, G, B\}\)：

1. 归一化并应用输入增益：\(T = \mathrm{clip}(\mathrm{raw} / \mathrm{raw\_max} \times \mathrm{InputGain}, \varepsilon, 1)\)；如选择 Adobe RGB / ProPhoto / Rec.709 / Rec.2020 输入色域，先按矩阵转到线性 Rec.2020。
2. 取密度：\(D_c = -\log_{10}(T_c)\)。
3. 由片基取样得到 \(D_{\min,c}\)，由白场/高光取样得到 \(D_{\max,c}\)；未取样时用预览图密度 0.5% / 99.5% 百分位自动估计。
4. 逐通道归一化、增益与偏移：\(v_c = (D_c - D_{\min,c}) / (D_{\max,c} - D_{\min,c}) \times \mathrm{gain}_c + \mathrm{shift}_c\)，其中 \(\mathrm{gain}_c = 1 + \mathrm{MasterGain} + \mathrm{ChannelGain}_c\)，\(\mathrm{shift}_c = \mathrm{MasterShift} + \mathrm{ChannelShift}_c\)。
5. 映射到 Cineon：勾选“贴合 Cineon 片基”时 \(\mathrm{code}_c = 95 + v_c \times (685 - 95) + \mathrm{Blackpoint}_c\)；未勾选时 \(\mathrm{code}_c = v_c \times 1023 + \mathrm{Blackpoint}_c\)（用于先观察曲线对齐，再勾选锚定）。
6. 输出：sRGB / Rec.709 走 Cineon → 线性 → 显示 OETF；ARRI LogC3 走 LogC3 EI 800 编码；Cineon 10-bit 直接输出对数码值。

这一步的物理意义：片基在每个通道的密度不同，把每个通道“自己的片基”都映到同一个 95，橙色色罩就在密度域被逐通道抵消；白场同时映到 685，三通道反差也被拉到同一尺度。之后再做曝光、对比、饱和、色温等个性化调整，就不会破坏去色罩结果。

### 工程实现位置

- `fcr/density.py`：密度换算、输入矩阵、锚点取样、自动对齐、码值映射、输出/gamma、诊断与同卷设置持久化。
- `fcr/tiffsource.py`：未压缩 16-bit RGB/RGBA TIFF 适配器（拒绝 8-bit、压缩、PlanarConfig=2），默认 `InputSpace = AdobeRGB`。
- `fcr/server.py`：`DensityCorrection` 接入设置列表；预览/导出/另存 3F/TIFF 及 `/api/density/*` 路由。
- `fcr/web/app.js`、`index.html`、`app.css`：去色罩工具窗、Cineon 波形、绝对密度曲线、吸管、同卷设置与内置帮助。

## 四、笔记原始工作流与本软件的对应关系

| 笔记步骤（DaVinci + NamiColor 3.0） | 本软件对应功能 |
| --- | --- |
| 1. 准备 Resolve、NamiColor 3.0（GitHub Releases）、MakeTiff | 不需要外部 DCTL：内置“去色罩”页签直接实现同等数学 |
| 2. MakeTiff 把翻拍 RAW/扫描 TIFF 转成线性 TIFF，profile 设 Adobe RGB (1998) | 打开未压缩 16-bit 线性 TIFF，输入色域默认 Adobe RGB (1998)；3F 可直接用 14-bit 线性原片 |
| 3. 导入线性 TIFF、对齐底片；修正：片基需要一定露出作为 Dmin 参照 | “吸取片基”在画面上点未曝光片基，记录 `RawBase` 并把三通道 Dmin 锚定到 95 |
| 4. 新建 3 个串行节点（新版扩为 4 个） | 不需要节点图；面板按“锚点 → 对齐 → 输出 → 个性化”顺序排列 |
| 5. 节点 1 放 NamiColor DCTL（Negatives / Adobe RGB），节点 2 个性化，节点 3 色彩空间转换 | 输入/输出色域、逐通道对齐与个性化调整全部内置；输出可选 sRGB / Rec.709 / ARRI LogC3 / Cineon10 |
| 6. 用 R/G/B Gain/Shift/Blackpoint 对齐三通道曲线首尾（95 / 685），对齐时**不要勾** Fit to Cineon Base，对齐后再勾 | 主增益/偏移 + R/G/B 增益/偏移 + 黑位偏移；可先取消“贴合 Cineon 片基”观察曲线，再勾选；波形图标出 95 / 470 / 685 |
| 7. 抓取静帧 → 导出 TIFF → 外部软件除尘 | “输出与文件信息”导出 8/16-bit TIFF、JPEG、PNG；输出空间与 ICC 自动处理 |

笔记作者给出的示例滑块值（Master Gain −0.333、Master Shift −0.493、R Gain 0.183、R Shift −0.121、G Gain 0.000、G Shift 0.016、B Gain −0.083、B Shift −0.372）只是其某一帧的示例，不应写死为默认值；本软件默认自动对齐，再用手动增益/偏移微调。

> 新版流程备注：评论区中作者补充的新版节点为 `NamiColor → CST Rec.2020/Cineon → ARRI Wide Gamut 3/4 + LogC3/C4 → 个性化调色 → ARRI 还原 LUT`。本软件以输出空间 `ARRI LogC3` / `Cineon10` 直接产生中间片，等价于前两步 CST，便于在外部继续使用 ARRI 还原 LUT。

## 五、对齐判据与操作要点

- **片基必须露出**：评论区“模拟现象”指出第三步“不要将片基露出”不妥，片基是 Dmin 的参照，三通道 95 应落在片基处；作者回复“收到”，正文修正 5 也采纳。本软件的“吸取片基”即在未曝光片基上取样，成片阶段再裁掉边缘。
- **波形图绝对锚点**：黑点 95/1023、90% 白 685/1023；18% 中灰约 470/1023。高于 685 是比白更亮的高光，低于 95 是比片基更黑。
- **三通道曲线相对对齐**：作者在评论区回答“如何才算对齐”——三条曲线两头很容易找齐，可以根据末端曲率趋势判断，这也是他把曲线窗口开得很大的原因。本软件的“绝对密度响应曲线”把三通道画在同一密度横轴上，便于看首尾和斜率；诊断栏给出末端响应斜率。
- **B 层最陡、信噪比最差**：NamiColor README 建议必要时让 B Blackpoint 略低于 R/G；本软件提供三通道独立黑位偏移（码值，−32…+32）。
- **先对齐后锚定**：与笔记一致，可先取消“贴合 Cineon 片基”，用曲线视图和滑块把三通道首尾对齐，再勾选锚定到 95–685。
- **先密度、后风格**：个性化调色放在去色罩之后；作者建议电影卷（如 5207）可适当加一点饱和度，但不要混进密度对齐节点。

## 六、输入边界：什么能用、什么不能

- **可以**：3F 线性 14-bit 原片；相机翻拍 RAW 转出的 scene-linear 16-bit TIFF；扫描仪直出的线性 TIFF；FlexColor 导出的 16-bit TIFF。
- **不可以**：扫描后的 JPG（作者明确回复“很遗憾，是不行的”）；8-bit TIFF/JPG（位深不足，色罩与暗部信息已被压缩）；Lightroom / ACR 导出的 TIFF（不是 scene-linear，已有 tone curve 和色彩处理）；LOG 灰片视频（该流程专用于胶片翻拍去色罩）。
- **3F / FFF**：NamiColor 在 Resolve 工作流中不能直接改后缀，需先在 FlexColor 中导出 16-bit TIFF，否则仍在 Flextight 原始色域而非正式色彩空间。本软件可直接解码 3F 的线性 14-bit 原片进入密度引擎，也支持外部导出的 16-bit TIFF；若把 3F 交给其他软件，请先导出 TIFF。
- **输入色域**：笔记中 MakeTiff 的 profile 设为 Adobe RGB (1998)；NamiColor 支持 Adobe RGB / ProPhoto 并转到 Rec.2020。本软件对 TIFF 默认 Adobe RGB，3F 默认“不转换”（直接使用线性原片）；若来源是 ProPhoto / Rec.2020 / Rec.709 可在面板选择。
- **裁剪与底片方向**：保留片基用于取样；桶形/翻转/除尘仍建议在后期处理，本软件只做密度显影与输出，不做自动除尘。
- **TIFF 格式边界**：仅支持未压缩 baseline 16-bit RGB/RGBA（8-bit、压缩、PlanarConfig=2 与非 RGB 会被拒绝）；暂不支持 BigTIFF。TIFF 输入可导出，不能另存为 3F。

## 七、输出色彩管理与“导出发灰”

- **sRGB / Rec.709**：本软件完整执行 Cineon → 线性 → 显示 OETF；sRGB 导出会嵌入 sRGB ICC。评论区有人把最后节点设为 sRGB 仍发灰，作者建议参考另一篇说明或加节点转 sRGB——本质上都是要补全最后一步显示转换；本软件在预览和导出时都会执行，避免这条坑。
- **ARRI LogC3 / Cineon 10-bit**：这是中间片，画面看起来平/灰是正常的；导出不嵌入显示 ICC，需在 Resolve、Premiere 或其他后期软件中套用配套的还原 LUT / 色彩空间转换（如 ARRI LogC3 → Rec.709、Cineon → ARRI 流程）。
- **个性化调整**：曝光（EV）、对比度、饱和度、色温、色调都在密度对齐之后、输出编码之前生效；可对应原笔记“节点 2/3”的个性化调整。
- **16-bit 输出**：TIFF 16-bit 适合继续调色或归档；8-bit 适合快速预览和分享。灰度/线稿模式沿用原软件的输出模式。

## 八、与 NLP 等一键方案的对比及适用策略

- 作者在评论区说：相对于本方法，NLP “唯一的优点就是能一键”；另有用户说 NLP 适合批量处理。
- 评论者“亲爱的识字卡”的经验：NLP 相当于直出 + 调色，观感好但宽容度较低；手动方法更接近 RAW、适合继续调色；处理乐凯等难校色片时 NLP 较弱，还需要手动。
- 作者回复：NLP “也能处理出好照片，但是统一性比较差”，并说自己分享的胶片照片全是这套流程出来的，部分只做了些许影调和色温矫正。
- 因此本软件定位是**可复用、宽容度更高的手动/半自动胶片 IDT**，而不是一键滤镜：自动对齐负责效率，手动 Gain/Shift、片基/白场取样和同卷设置负责难片和批量统一。

## 九、评论区里的工程坑与边界

- **NamiColor 版本**：有用户下载到 `NamiColor_dev.c` 源码并改名成 `.dctl` 报错；作者提示搜索 “namicolor release” 下载发布版，DCTL 都放 DaVinci 的 LUT 文件夹，Windows / macOS 通用。本软件不需要安装 DCTL；这是使用外部 Resolve 工作流时的注意事项。
- **DaVinci 分辨率**：自定义 6000×4000 时间线会自动跳回 4K，作者认为可能是版本限制。本软件是本地原生处理，不受 Resolve 时间线分辨率限制，但大图全尺寸导出仍受本机内存与耗时影响。
- **macOS 版 FlexColor**：作者未在 macOS 26 装过 Mac 版 FlexColor，无法确认；本软件当前提供 Windows 本地安装包，未提供 macOS 构建。
- **BMP / 练习素材**：评论区有人询问 BMP 格式与翻拍 RAW 练习素材，作者未给出可用答复；本软件不接受 BMP，也不把未证实的格式当成支持范围。
- **作者置顶评论**：贴有“去色罩新流程视频”短链 <http://xhslink.com/o/25WtmB0bpd3> 与 5207 样片；本说明以正文、8 张配图和 104 条评论文字为依据，未把未观看视频中的细节算作依据。

## 十、参数速查

| 参数 | 作用 | 建议 |
| --- | --- | --- |
| 片基吸管 `RawBase` | 取三通道 Dmin，锚定到 95 | 必须点未曝光片基；片基要露出 |
| 白场吸管 `RawWhite` | 取三通道 Dmax，锚定到 685 | 点 90% 漫射白/高光参考，不要点高光溢出死白 |
| 主增益 / 主偏移 | 整体调整三通道密度斜率/偏移 | 自动对齐后通常接近 0，只在整体反差/密度偏高偏低时动 |
| R/G/B 增益 / 偏移 | 逐通道对齐曲线首尾与末端斜率 | 配合曲线与波形图微调；B 层最陡、最易噪声 |
| 黑位偏移（码值） | 在 10-bit 输出上加减小偏移 | B 层必要时可略低；范围 −32…+32 |
| 输入增益 | 线性域曝光缩放 | 默认 1.00；输入过暗或过亮时先调它 |
| 贴合 Cineon 片基 | 开启时 95–685，关闭时 0–1023 | 按笔记流程：对齐时关闭，对齐后勾选 |
| 输出空间 | 决定成片或中间片 | 直接看出片选 sRGB；继续调色/套 LUT 选 ARRI LogC3 或 Cineon10 |
| 同卷设置 | 保存当前全部密度参数 | 同一胶卷、光线、冲洗、曝光条件复用 |

## 十一、参考来源与洁净室说明

- 目标笔记：Mo0OLi《很多朋友对去色罩还是很头疼》，小红书，2025-06-24 发布，2025-09-03 最后更新，页面显示 579 赞 / 754 收藏 / 104 条评论。  
  <https://www.xiaohongshu.com/explore/685add080000000013011cd2>
- 正文引用的 Cineon 科普：HaoskyHuang（黄昊 Haosky）《浅谈柯达 Cineon》，知乎。  
  <https://zhuanlan.zhihu.com/p/1903230239481533918>
- NamiColor（Wavechaser/NamiColor，GPL-3.0）README 与公开源码注释，用于核对密度域对齐流程与公式边界。  
  <https://github.com/Wavechaser/NamiColor>  
  <https://github.com/Wavechaser/NamiColor/blob/main/NamiColor_dev/NamiColor_dev.c>
- 作者置顶评论中的新流程视频短链：<http://xhslink.com/o/25WtmB0bpd3>；评论区提到的导出发灰参考笔记短链：<http://xhslink.com/m/3IX6ICqagBE>。
- **洁净室声明**：本软件为独立重写（clean-room rewrite），密度引擎为按公开数学公式独立实现，未复制 NamiColor 或其他 GPL 项目的源码，也不包含任何 Hasselblad / Imacon 二进制、ICC、字体或固件。NamiColor 源码仅作公开资料研究，其 GPL-3.0 许可不适用于本项目的独立实现。
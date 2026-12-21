# 贡献指南

感谢你愿意改进 FlexColor Reborn。提交 Issue 或 Pull Request 前，请先阅读以下约定。

## 报告问题

- 使用仓库的 [Issue 表单](https://github.com/zhoumengyang17/FlexColor-Reborn/issues/new/choose)。
- 请提供：版本（应用内版本或 Release 标签）、操作系统 / Python 版本、复现步骤、期望结果与实际结果。
- 涉及 3F / TIFF 问题时，请尽量附上**可公开分享的最小样例**或命令行 JSON 摘要；不要上传无权公开的原始胶片扫描、个人路径截图或固件文件。
- 安全问题请勿公开提交 Issue，按 [SECURITY.md](SECURITY.md) 私下报告。

## 开发环境

```bash
git clone https://github.com/zhoumengyang17/FlexColor-Reborn.git
cd FlexColor-Reborn
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python -m fcr serve
```

需要 Python ≥ 3.11，运行时依赖仅 `numpy` 与 `Pillow`。Windows 安装包构建另需
PyInstaller 与 .NET Framework 4.x 的 `csc.exe`，详见 README 的「自行构建安装包」。

## 提交 Pull Request

1. 从 `main` 创建主题分支，保持改动聚焦，不混入无关格式化。
2. 新增或修复行为请附带回归测试，并运行全部单元测试。
3. 遵循洁净室规则：只参考公开资料、公开讨论与自写代码；**禁止**提交原版 FlexColor
   的二进制、反编译输出、固件、ICC、图标、位图或安装器资源，也不要粘贴 GPL 代码
   到本 MIT 仓库。
4. 若改动影响兼容性、公式或已知限制，请同步更新 `docs/COMPATIBILITY.md`、
   `docs/DENSITY_PRINCIPLES.md` 或 `CHANGELOG.md` 中对应的一节。
5. 截图与文档不得包含本地绝对路径、用户名、邮箱、密钥或其他隐私信息。
6. PR 描述中说明动机、实现方式、测试命令与结果，并关联相关 Issue。

提交即表示你同意按仓库的 [MIT License](LICENSE) 授权你的贡献。

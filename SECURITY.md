# 安全策略

## 支持的版本

| 版本 | 是否接受安全更新 |
| --- | --- |
| macOS 4.8.13.14（当前 GitHub 最新 Release `v4.8.13.14`） | ✅ |
| Windows 4.8.9.1.15（当前 GitHub 最新 Release `v4.8.13.14`） | ✅ |
| 更早的发布或本地构建 | ❌ |

## 报告漏洞

请**不要**通过公开 Issue 披露未修复的安全问题。请使用 GitHub 的私密渠道：

- [Private Vulnerability Reporting](https://github.com/zhoumengyang17/FlexColor-Reborn/security/advisories/new)

报告中请尽量包括：受影响版本与平台、漏洞类型、最小复现步骤或概念验证、影响范围、
以及可能的缓解方式。请避免附带敏感的个人照片、固件或未授权文件。

## 安全模型与范围

FlexColor Reborn 是本地桌面工作台：

- 本地 HTTP 服务默认只绑定 `127.0.0.1`，**没有登录鉴权**；不要把端口暴露到不可信
  网络，也不要通过反向代理公开。
- 软件会读取用户显式选择的 3F / TIFF 文件，并写出导出文件；恶意构造的文件属于
  安全报告范围。
- 安装包 / 便携版是未使用商业代码签名的本地构建；请从本仓库 Releases 下载并核对
  `SHA256SUMS.txt`。未签名导致的 SmartScreen 提示不是漏洞。
- 不附带真实扫描仪 SCSI 写操作；固件功能只读校验本地文件并生成计划，不联网下载，
  不执行或写入固件。
- 不包含、不链接、不分发任何 Hasselblad / Imacon 二进制、固件、ICC 或安装器资源。
- Windows 安装包与便携版内置 AI 强力除尘三件套（`seed/components`，首次启动释放到数据目录；源码仓库不跟踪这些二进制）。上游自动更新只接受 `Toshihiko-Lin/openrevelare-models`
  的官方 `pureneg-<revision>-vN` 非预发布发行版，必须取得 GitHub Releases API 提供的
  SHA-256 摘要并校验通过；缺少摘要、摘要不一致或适配器自检失败都会拒绝更新并保留当前可用版本，
  不会静默安装未校验的组件。`FCR_PURENEG_SOURCE_URL` 可指向本地/离线源用于受控部署，
  此时仍按固定基线大小与 SHA-256 校验。

## 处理流程

维护者会尽快确认收到报告，评估影响并在合理时间内修复、发布更新与致谢（如报告者
愿意）。请在修复发布前保持披露内容私密。

# 安装包校验

> 适用版本：1.0.8 ｜ 面向安装应用的用户

应用提供 Windows 与 Android 两个安装包。安装前比对校验值，可以确认下载到的文件与官方发布的文件一致。

---

## 1. 当前版本校验值

### 1.0.8（2026-12-07 发布）

| 平台 | 安装包 | 文件大小 | MD5 | SHA-256 |
|---|---|---|---|---|
| Windows x64 | `doc-reader_1.0.8_x64-setup.exe` | 9,306,268 字节 | `BA72F00F691029F65EE4D14F059F2760` | `828333DCDF44C513DDC9F7587A664D9050E0E1DC2A9590A88383068C1DF58198` |
| Android arm64 | `doc-reader_1.0.8_aarch64.apk` | 18,720,144 字节 | `88C9C3FB3186ACBBB72399C6C90BF89D` | `C1A99FA4ED15824017047C114863D1773F5D5D58175BDB671DDE234EDDCB6500` |

两个安装包的下载地址：

- <https://github.com/fstoer-a/zimin-reader-release/releases/download/v1.0.8/doc-reader_1.0.8_x64-setup.exe>
- <https://github.com/fstoer-a/zimin-reader-release/releases/download/v1.0.8/doc-reader_1.0.8_aarch64.apk>

---

## 2. 校验方法

### 2.1 Windows

在 PowerShell 中对下载的文件计算哈希：

```powershell
Get-FileHash -Algorithm MD5 -Path .\doc-reader_1.0.8_x64-setup.exe
Get-FileHash -Algorithm SHA256 -Path .\doc-reader_1.0.8_x64-setup.exe
```

输出中的 `Hash` 与上表逐位一致即为通过。命令行工具 `certutil` 等价：

```powershell
certutil -hashfile .\doc-reader_1.0.8_x64-setup.exe MD5
certutil -hashfile .\doc-reader_1.0.8_x64-setup.exe SHA256
```

### 2.2 Android

在电脑上对 APK 计算哈希，与上表比对：

```powershell
Get-FileHash -Algorithm SHA256 -Path .\doc-reader_1.0.8_aarch64.apk
```

也可以在文件管理器中查看 APK 的 MD5 与 SHA-256，或把文件传回电脑后计算。

### 2.3 结论判定

| 比对结果 | 含义 | 处理 |
|---|---|---|
| MD5 与 SHA-256 均一致 | 文件完整，与官方发布一致 | 可以安装 |
| 两者均不一致 | 文件在传输中被损坏，或被替换 | 删除后重新下载；仍不一致则不要安装 |
| 仅 MD5 一致、SHA-256 不一致 | 碰撞或篡改，后者的可信度更高 | 以 SHA-256 为准，不要安装 |

SHA-256 的强度高于 MD5。两者同时给出是为了兼容只提供 MD5 的校验工具与安全软件，判断时以 SHA-256 为准。

---

## 3. 病毒扫描

1. 安装前用本机安全软件对安装包做一次完整扫描；
2. 桌面端可将文件提交到 Microsoft Defender 或所用安全软件进行扫描；
3. 安卓端安装时系统会提示「扫描应用」，保持该项开启；
4. 扫描结果异常时不要安装，并将文件哈希与下载来源发到反馈邮箱。

---

## 4. 更新清单中的校验信息

应用内检查更新读取 `latest.json`。桌面更新使用 minisign 签名（`signature` 字段）；安卓段不携带签名，由用户确认安装。手动下载安装包时以本文表格的哈希为准。

其他版本可在 Releases 页面对应版本说明末尾的「校验」一节中找到。

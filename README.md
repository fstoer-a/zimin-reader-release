# 子皿文档阅读器 · Zimin Reader

本地 Markdown 文档阅读器。面向本地文件写作与阅读场景，文档以普通 `.md` 文件形式保存在磁盘上，
不依赖云端账户与专有格式。桌面端基于 Tauri 2 + Vue 3 + TypeScript 构建，移动端由同一份代码构建为 Android 应用。
界面内置简体中文、繁體中文、English 三种语言，日本語由语言包插件提供（1.0.8 起）。

本仓库是公开分发的发布仓库，存放安装包、更新清单、插件市场清单与对外文档。应用源码不在此仓库中。

---

## 下载与安装

安装包发布在 [Releases](https://github.com/fstoer-a/zimin-reader-release/releases) 页面。
当前版本号、安装包文件名与下载地址以更新清单 [`latest.json`](https://github.com/fstoer-a/zimin-reader-release/releases/latest/download/latest.json)
的 `version` 与 `platforms` 字段为准；本文件不写死版本号，避免发版时漏更新。

| 平台 | 安装包 | 说明 |
|---|---|---|
| Windows 10 / 11（x64） | `doc-reader_<version>_x64-setup.exe`（见 `latest.json` 的 `platforms["windows-x86_64"].url`） | 安装式分发包，支持应用内更新 |
| Android 8.0 及以上（arm64） | `doc-reader_<version>_aarch64.apk`（见 `latest.json` 的 `platforms["android-aarch64"].url`） | 侧载安装，支持应用内检查更新 |

### Windows

1. 下载 `doc-reader_x.y.z_x64-setup.exe` 并运行。
2. 按安装向导完成安装。安装过程会调用系统 WebView2 运行时，目标机器缺少时由安装包引导补装。
3. 安装向导可勾选将 `.md` 文件的默认打开方式设为本应用，此项默认勾选且可取消。
4. 后续版本由「设置 → 关于」检查并安装更新，更新过程保留用户数据。

### Android

1. 下载 `.apk` 文件到设备存储。
2. 允许文件管理器或浏览器「安装未知来源应用」的权限后安装。
3. 首次启动按引导授予「所有文件访问」权限（Android 11 及以上在系统设置中手动开启），
   应用据此读写设备存储中的 Markdown 文档。
4. 未授予权限时应用仍可启动，但无法扫描和打开存储中的文档。

### 安装包校验

当前版本的安装包 SHA-256 写在 `latest.json` 各平台的 `sha256` 字段；桌面端另带 minisign 签名
（`signature` 字段），应用内更新据此校验。历史版本的 MD5 与 SHA-256 记录在各 Release 说明末尾的
「校验」一节；校验方法见 [安装包校验](docs/INSTALL_VERIFY.md)。安装前比对哈希，并对安装包做病毒扫描。

---

## 当前版本

当前版本号以更新清单 [`latest.json`](https://github.com/fstoer-a/zimin-reader-release/releases/latest/download/latest.json)
的 `version` 字段为准，本文件不写死版本号。

| 渠道 | 地址 |
|---|---|
| 最新正式版 | [Releases](https://github.com/fstoer-a/zimin-reader-release/releases/latest) |
| 更新清单 | [`latest.json`](https://github.com/fstoer-a/zimin-reader-release/releases/latest/download/latest.json) |
| 安装包校验值 | `latest.json` 的 `platforms.*.sha256` |
| 历史版本与更新说明 | [全部 Releases](https://github.com/fstoer-a/zimin-reader-release/releases) |

`latest.json` 是应用内更新检查的唯一数据源，包含版本号、发布日期、更新说明（`notes`），
以及各平台的下载地址（`url`）、SHA-256（`sha256`）与签名（`signature`）。
应用启动后静默检查该文件，发现新版本时在「关于」处提示。

字段示例（实际值以 Releases 上发布的文件为准）：

```json
{
  "version": "x.y.z",
  "pub_date": "2026-01-01T00:00:00Z",
  "platforms": {
    "windows-x86_64": {
      "url": "https://github.com/fstoer-a/zimin-reader-release/releases/download/vx.y.z/doc-reader_x.y.z_x64-setup.exe",
      "sha256": "<64 位小写十六进制>",
      "signature": "<minisign 签名>"
    },
    "android-aarch64": {
      "url": "https://github.com/fstoer-a/zimin-reader-release/releases/download/vx.y.z/doc-reader_x.y.z_aarch64.apk",
      "sha256": "<64 位小写十六进制>",
      "signature": ""
    }
  }
}
```

查看当前版本号与校验值：

```powershell
$latest = Invoke-RestMethod 'https://github.com/fstoer-a/zimin-reader-release/releases/latest/download/latest.json'
$latest.version
$latest.platforms.'windows-x86_64'.sha256
$latest.platforms.'android-aarch64'.sha256
```

各版本完整更新说明见对应 Release 正文与 `latest.json` 的 `notes` 字段。

---

## 功能概览

### 阅读

- Markdown 渲染：标题、表格、代码块（带语言标签与复制按钮）、引用、图片、任务列表、脚注。
- 数学公式：KaTeX 支持的 `$行内$` 与 `$$块级$$` 公式。
- 图表：`mermaid` 代码块渲染为流程图、时序图、甘特图等。
- 代码高亮：内置常用语言，其余语言通过插件商店的语法高亮插件扩充。
- 目录树阅读：文档以树状结构组织，支持分组、导入与整理模式下的拖拽调整。
- 大纲导航、多标签、阅读位置记忆、大文件分块载入。

### 编辑

- 分屏实时预览，停止输入后自动保存，首次保存前自动备份。
- 历史版本：每次保存保留上一版，可与当前版本逐行对比并一键还原。
- 图片粘贴与拖拽入文，自动保存到文档目录并写入相对路径引用。
- 外部修改冲突检测，磁盘内容被改动时提示后由用户决定是否重载。

### 导出

| 格式 | 说明 |
|---|---|
| Word（`.docx`） | 由内置插件生成，支持标题、段落、表格、图片与常用行内样式 |
| PDF | A4 版式，页眉页脚可选，支持单篇与批量导出，批量可合并为一个文件 |
| HTML | 自包含单文件，样式与图片内嵌，便于分享 |

### 插件商店

- 插件类型：渲染插件、语法高亮语言包、阅读区配色主题、界面语言包。
- 安装前显示来源、审核状态与校验值；市场安装强制校验 SHA-256。
- 支持从本地文件导入插件包；插件可随时停用或卸载。
- 清单由定时任务自动同步并人工复核，见 [插件商店与投稿](#插件商店与投稿)。
- 插件开发见 [插件开发手册](docs/PLUGIN_API.md)，清单规则见 [插件商店清单规则](docs/PLUGIN_STORE.md)。

### 界面语言

简体中文、繁體中文、English 随包内置，可在「设置 → 语言」中切换，也可跟随系统。
日本語自 1.0.8 起由语言包插件提供；其它语言可通过插件语言包增加。

---

## 平台要求

| 项目 | 要求 |
|---|---|
| Windows | Windows 10 及以上（64 位）；需要 Microsoft Edge WebView2 运行时（Windows 11 与较新的 Windows 10 自带，安装包可引导补装） |
| Android | Android 8.0（API 24）及以上，arm64 架构；需在系统设置中授予「所有文件访问」权限 |
| 存储 | 文档与配置保存在用户指定的目录；桌面端默认使用固定数据目录，移动端默认使用设备存储下的应用目录 |
| 网络 | 阅读与编辑不需要网络；检查更新、插件商店需要访问 GitHub |

---

## 插件开发

插件作者可从以下文档开始：

| 文档 | 内容 |
|---|---|
| [插件开发手册](docs/PLUGIN_API.md) | 五分钟上手（可运行示例）、四种插件类型的写法与加载语义、`zimin` 宿主接口与白名单、L2 声明式热键、`plugin.json` 字段全表、权限与限制、调试与投稿 |
| [插件商店清单规则](docs/PLUGIN_STORE.md) | 清单结构、收录标准、拉取请求更新方式、版本号与下架规则、自动化现状、常见拒绝原因 |
| [插件审核标准](docs/PLUGIN_REVIEW.md) | 审核口径与首批审核结果 |
| [镜像配置](docs/PLUGIN_MIRROR.md) | 清单地址、镜像档位与自定义镜像规则 |
| [插件系统设计](docs/PLUGIN_DESIGN.md) | 插件分级（L1 / L2a / L2b）与实现落点 |

关于权限需要说明：当前插件系统采用**知情同意**机制，包括清单哈希校验、安装前风险提示、
发布前审核分级，但不提供运行期沙箱。插件代码与应用在同一执行上下文中运行，安装来源不明的插件存在风险。
1.0.8 起应用声明内容安全策略，`connect-src` 不含外部 `http(s)` 来源，插件不能通过网络获取远程资源。
技术依据与边界见 [插件开发手册 · 权限与限制](docs/PLUGIN_API.md#6-权限与限制)。

---

## 插件商店与投稿

### 投稿

1. 按 [插件开发手册](docs/PLUGIN_API.md) 编写插件并自检；
2. 按 [插件商店清单规则](docs/PLUGIN_STORE.md) 准备清单条目：`id`、`name`、`version`、`type`、`description`、
   `author`、`license`、`sha256`（完整 64 位小写十六进制）、`download`、`sizeKb` 等；
3. 在拉取请求中提交 `plugins/manifest.json` 的条目；自带包的插件同时把 zip 放入 `plugins/packs/`；
4. 维护方按 [插件审核标准](docs/PLUGIN_REVIEW.md) 复核后合并。

npm 上关键词为 `markdown-it-plugin` 且周下载量达到 5,000 的包会被自动收录为 `unreviewed` 条目
（收录时计算 SHA-256），无需作者手动提交条目；自动收录不替代人工审核。

### 自动更新机制

商店清单由 `.github/workflows/plugin-store-sync.yml` 定期同步：

| 项 | 说明 |
|---|---|
| 触发 | 每周日 03:00 UTC（`0 3 * * 0`）；也可在 Actions 页手动触发（`workflow_dispatch`，可勾选 `dry_run` 只读运行） |
| 权限 | `contents: write`、`pull-requests: write`，使用仓库内置 `GITHUB_TOKEN`，不需要额外 secrets |
| 步骤 | `scripts/store_sync.py` 依次调用 `scripts/scan_market.py`（社区收录）与 `scripts/pack_sync.py`（prism 语言包/主题包生成），再以 `pack_sync.py --verify` 校验清单哈希与磁盘 zip 一致 |
| 提交方式 | 通过校验后由 workflow 推送 `release-bot/plugin-store-<日期>-<run id>` 分支并创建拉取请求，**不直接推送 `main`**；每次运行使用独立分支，不覆盖已有拉取请求；人工复核合并后，应用下次拉取清单即生效 |
| 失败处理 | 任一步骤非 0 退出即失败且不提交；完整日志在 Actions 运行记录，摘要同时写入 Step Summary |
| 无实质变化 | 扫描脚本带 `--skip-no-change`：只有 `weeklyDownloads`、`updatedAt`、`scannedAt` 等易变字段变动时不写盘；工作区无变更则不创建拉取请求 |
| 下架名单 | 从清单删除条目后，把 id 写入 `plugins/denylist.json`；同步时跳过该 id 并从两份清单中移除，不会在下次扫描被并回 |
| 安全闸 | 存在 `hashPending` 或空 `sha256` 的条目拒绝提交；条目数不得无故减少（仅允许下架名单移除）；候选池为空或低于下限（默认 100）判失败，不按「无变化」处理 |

`plugins/denylist.json` 格式：

```json
{
  "version": 1,
  "entries": [
    { "id": "markdown-it-example", "reason": "包已不可用", "removedAt": "2026-01-01" }
  ]
}
```

### 脚本用法

`scripts/` 下的 `scan_market.py`、`pack_sync.py` 与源码仓库 `tools/` 的对应脚本功能一致（公开副本，
注释按公开仓口径整理），可直接在本仓库运行；`store_sync.py` 是同步编排脚本。运行环境为 Python 3.12，仅依赖标准库。

```bash
# 完整同步（扫描 + 生成包 + 校验 + 摘要；提交与开 PR 由 workflow 完成）
python scripts/store_sync.py

# 只读扫描与校验，不写任何文件
python scripts/store_sync.py --dry-run

# 单独执行某一步
python scripts/scan_market.py --apply --skip-no-change --denylist plugins/denylist.json
python scripts/pack_sync.py --manifest plugins/manifest.json --out-dir plugins/packs
python scripts/pack_sync.py --verify --manifest plugins/manifest.json --out-dir plugins/packs
```

`scripts/store_sync.py` 支持 `--summary-out <文件>` 输出摘要、`--min-candidates <N>` 调整候选池下限、
`--results <文件>` 使用离线结果集复现。修改脚本时需与源码仓库 `tools/` 同步。

---

## 仓库内容

| 路径 | 内容 |
|---|---|
| `plugins/manifest.json` | 插件市场清单，含每个插件的类型、版本、下载地址与 SHA-256 |
| `plugins/community_manifest.json` | 社区插件暂存清单，由收录脚本维护 |
| `plugins/packs/` | 插件打包产物（语法高亮语言包、配色主题、渲染插件、语言包） |
| `plugins/denylist.json` | 下架名单：自动收录跳过并移除其中的条目 |
| `scripts/` | 商店同步脚本：`store_sync.py`（编排）、`scan_market.py`（社区收录）、`pack_sync.py`（prism 包生成与校验） |
| `.github/workflows/plugin-store-sync.yml` | 定时同步插件清单并创建拉取请求 |
| `docs/` | 插件、镜像与安装包校验相关文档 |

清单由应用后端从本仓库 `main` 分支拉取，按 jsDelivr、ghproxy、GitHub raw 的顺序竞速，
也可在「设置 → 插件商店 → 镜像」中指定自定义镜像。

---

## 许可证与致谢

- 本应用以 **GNU General Public License v2.0 or later（GPL-2.0-or-later）** 发布。
- 内置 Word 导出插件 `markdown-to-docx` 为独立作品，同样以 GPL-2.0-or-later 发布，
  源码地址：<https://github.com/fstoer-a/markdown-to-docx>。
- 语法高亮语言包与配色主题包由 PrismJS（MIT）固定版本的组件生成，
  生成来源与版本记录在清单条目的 `generated` 字段中。
- 插件市场收纳的第三方插件各自保留其原有许可证，许可以插件包内的许可文件为准。
- 应用使用了以下第三方组件：Tauri、Vue 3、TypeScript、Vite、Element Plus、CodeMirror 6、
  markdown-it、KaTeX、Mermaid、PrismJS、vue-i18n。各组件版权归原作者所有。

本仓库中的文档与清单可被引用与镜像；再分发本软件或衍生作品须遵守 GPL-2.0-or-later 的条款。

---

## 反馈

问题反馈、功能建议与缺陷报告请发送至：**fstoer@foxmail.com**

反馈时请注明应用版本、操作系统版本与复现步骤；涉及文档内容异常时，可附最小复现示例（去掉个人信息的 Markdown 片段）。
插件相关问题请同时注明插件名称与版本。

---

## Summary (English)

Zimin Reader (子皿文档阅读器) is a local Markdown reader and editor for Windows and Android,
built with Tauri 2 and Vue 3. It renders Markdown with KaTeX math and Mermaid diagrams, provides
in-place editing with split preview, version history and conflict detection, and exports to
Word (`.docx`), PDF and self-contained HTML. The UI ships in Simplified Chinese, Traditional Chinese
and English; Japanese and other languages are installed as locale-pack plugins. A plugin store offers
renderer extensions, syntax-highlighting language packs, reading-area color themes and locale packs.

Requirements: Windows 10+ with WebView2, or Android 8.0+ (arm64) with the "All files access"
permission granted. Installers and the update manifest `latest.json` are published on the Releases
page. The current version, download URLs and SHA-256 checksums are read from `latest.json`
(`version`, `platforms.*.url`, `platforms.*.sha256`); this README does not hard-code them. Historical
MD5 and SHA-256 values are listed at the end of every release note, and verification steps are in
[docs/INSTALL_VERIFY.md](docs/INSTALL_VERIFY.md); verify the hash and scan for malware before
installing. Plugin authors should start from [docs/PLUGIN_API.md](docs/PLUGIN_API.md) and
[docs/PLUGIN_STORE.md](docs/PLUGIN_STORE.md); note that plugins are governed by informed consent,
not a runtime sandbox, and a Content Security Policy blocks plugin access to external networks.
The plugin store manifest is synchronized weekly by `.github/workflows/plugin-store-sync.yml`, which
opens a pull request for review and never pushes to `main`; entries removed by maintainers are
recorded in `plugins/denylist.json` and skipped by later scans.

The application is licensed under GPL-2.0-or-later. Contact: fstoer@foxmail.com.

# 插件 API（v1）

> 本文档是插件 API 的**变更日志与契约**。修改 `zimin.*` 或 `plugin.json` schema 前必须先改本文档。
>
> 阅读顺序：先读「plugin.json schema」与「插件类型」，再读所选类型的加载语义；
> 「权限说明」描述了当前唯一的保护机制，投稿前必须阅读；「开发与调试」「发布流程」给出落地步骤。

## apiVersion 1（0.9.9 起生效）

### plugin.json schema

| 字段 | 类型 | 必须 | 说明 |
|---|---|---|---|
| id | string | ✓ | 插件唯一标识（npm 包名） |
| name | string | ✓ | 显示名（商店清单元数据优先） |
| version | string | ✓ | 语义化版本 |
| main | string | ✓ | 入口文件（相对插件目录；运行期由后端补成绝对路径）。renderer/prism-lang 为 JS，css-theme 为 CSS |
| description | string |   | 描述（清单元数据优先） |
| badge | string |   | ai-reviewed / unreviewed / verified-pack（0.9.92 起自动收录条目统一判为 unreviewed，社区旧值见 `legacyBadge`）|
| minApiVersion | number |   | 要求的最低插件 API 版本（不满足拒绝加载并提示升级） |
| l2 | array |   | L2a 声明式扩展（见下） |
| type | string |   | **0.9.91 新增**：`renderer`（默认，缺省即此值）/ `prism-lang` / `css-theme`；**1.0.7 新增** `locale-pack`；未知值跳过加载并在商店标「不支持的类型」 |
| language | string | prism-lang ✓ | Prism 语言 id（如 `rust`） |
| aliases | string[] |   | 语言别名（如 `["rs"]`），加载后注册 `Prism.languages[alias]` |
| requires | string[] |   | 需要先加载的 Prism 组件 id（如 `["markup-templating"]`） |
| scheme | string |   | css-theme 建议值：`light` / `dark`（仅商店展示用） |
| generated | object |   | 我们生成的包带来源信息：`{ source: "prismjs", version: "1.29.0", path: "components/prism-rust.js" }`，用于溯源与重生成 |
| nameEn / nameJa / nameZhTW | string |   | **1.0.7 新增**：插件名的多语言版本（作者填）。商店按当前界面语言取；缺失时用构建期机翻缓存，再缺失回落到 `name` 原文 |
| descriptionEn / descriptionJa / descriptionZhTW | string |   | **1.0.7 新增**：同上，描述的多语言版本，回退顺序一致 |
| locale | string | locale-pack ✓ | **1.0.7 新增**：语言包提供的语言 id（`ko` / `pt-BR` …）。**不得占用内置四语** `zh-CN`/`zh-TW`/`en`/`ja` |
| localeName | string |   | 语言自称（`한국어` / `Français`），语言下拉框与商店类型标签用；缺失时显示 `locale` |

补充字段（实际生效但不在加载校验路径上）：

| 字段 | 类型 | 说明 |
|---|---|---|
| author | string | 作者署名，商店卡片展示 |
| homepage | string | 作者主页，商店详情展示 |
| license | string | 许可证标识（SPDX），商店详情展示 |
| repository | string | 源码地址；GPL 类许可证要求对外可见源码时必填 |
| usage | string | 用法说明，纯文本，可多行，商店详情弹窗展示 |
| example | string | 示例代码片段，纯文本，详情弹窗按 `<pre>` 原样展示，不解析、不执行 |
| css | string | 需要一并注入的 CSS 文件（相对插件目录） |
| category / conflicts | string / string[] | `renderer` 专用：商店分类与功能冲突标识，由维护方在清单中维护 |

是否需要填写多语言字段：`zh-CN` 界面直接使用 `name` / `description`；
`en` / `ja` / `zh-TW` 三语界面先取作者填写的对应字段，缺失时使用构建期生成的译文并标注「机翻」，
再缺失则回落到原文。插件语言包带来的第三方语言（`ko` 等）无对应字段，一律回落到英文。

### 插件类型（0.9.91 引入，1.0.7 补 `locale-pack`）

| type | 行为 | 代码落点 |
|---|---|---|
| `renderer`（默认） | markdown-it 插件：入口导出函数，收到 `md` 实例 | `src/core/pluginLoader.ts` → `applyActivePlugins` |
| `prism-lang` | Prism 语言包：入口是 prismjs 组件代码，注入宿主 Prism 实例 | `src/core/prismPacks.ts` |
| `css-theme` | CSS 主题包：`main` 指向 `.css`，注入 `<style data-pkg-theme>` | `src/core/themePacks.ts` |
| `locale-pack` | 界面语言包：`main` 导出 `{ "app.name": "…" }`，合并进 vue-i18n（**1.0.7**） | `src/core/localePacks.ts` |

各类型的适用面：

- `renderer`：扩展 Markdown 语法与渲染结果（缩写、容器、脚注、任务列表等），生态最大。
- `prism-lang`：只增加代码块高亮语言，不改渲染管线。
- `css-theme`：只替换阅读区配色，不改应用整体界面。
- `locale-pack`：只增加界面语言，不改应用自带文案与逻辑。

`type` 归一规则（`src/core/pluginLoader.ts` 的 `pluginKind`）：缺省或空串 → `renderer`；
大小写不敏感，前后空格忽略；除上述四值外的任何值 → `unsupported`，**跳过加载但正常运行**，
商店对该条目显示「不支持的类型」并给出原值，不弹错误。

**向后兼容**：缺 `type` 的旧插件一律按 `renderer` 处理，行为与 0.9.9 完全一致。

### prism-lang 加载语义

- 注入方式：`runPrismComponent(code, Prism)`（即把 Prism 作为**参数**传给包代码），
  **不把 Prism 挂到 window**。兼容 prismjs 1.29 的 `(function (Prism) { … }(Prism))` 与
  直接 `Prism.languages.x = {…}` 两种形态。
- 依赖顺序：`requires` 里的组件先加载（内置语言或本次安装的包满足）；缺依赖时该包单独失败并给出原因。
- 别名：加载成功后 `Prism.languages[alias] = Prism.languages[language]`。
- 停用：只删除**该插件新增的** `Prism.languages` key（记录加载前后的 key 差集），内置语言与其它包不受影响。
- 失败降级：单个包抛错 → `console.warn` + 商店里标「加载失败：原因」，其它包与主渲染继续。

### css-theme 加载语义

- 注入：`<style data-pkg-theme="<id>">` 追加到 `document.head`，卸载/切换即移除。
- 作用域前缀化（加载时执行一次）：
  - 顶层选择器统一加 `.markdown-body`；已以 `.markdown-body` 开头的原样保留；
  - `:root` / `html` / `body` → `.markdown-body`（不改写全局 CSS 变量、不影响顶栏/侧栏）；
  - `@media` / `@supports` / `@layer` / `@container` 内部递归前缀化；`@keyframes` / `@font-face` 内部不前缀。
- 互斥：同一时刻只启用 1 个主题包，启用新的自动停用旧的；启用状态存 `settings.json` 的 `activeThemePack`（空串=应用默认配色）。
- 生成包会在样式头部附带一段「页面级配色」（`--text` / `--code-bg` 等变量写在 `.markdown-body` 上），使主题真正换掉正文与代码块配色。

### locale-pack 加载语义（1.0.7）

```json
{ "type": "locale-pack", "locale": "ko", "localeName": "한국어", "main": "ko.js" }
```

- 入口导出 **扁平文案表**（也接受嵌套对象）：`module.exports = { "app.name": "지민 문서 리더", … }`，
  key 必须与 `src/locales/zh-CN.ts` 对齐；对齐不上的 key 丢弃（不写进死 key），一个都对不上则整体失败。
- 合并：`i18n.global.setLocaleMessage(locale, …)`；**先用 `en` 打底**，插件缺的 key 显示英文
  （不是掉回中文），商店里会记录缺 key 数。
- 停用/卸载：清掉该语言的消息；若当前界面正停在它上面，回落到 `en`。
- 语言下拉框：启用后该语言自动出现在 `设置 → 语言`（数据来自 `composables/useLocale.ts` 的 `pluginLocales`）。
- 语言 id 形状：`^[a-z]{2,3}(-[A-Za-z0-9]{2,8})?$`，即 `ko` / `pt-BR` / `zh-Hans` 这类；不匹配直接失败。
- 多个语言包提供同一语言时，先加载者生效；下拉框按加载顺序排列。
- 当前界面停在该语言上时停用或卸载该语言包，界面回落到 `en`。
- 权限：本批按现有 `zimin.invoke` 白名单方式加载（**不额外扩权**，不读文件、不联网、只往 i18n 里写消息），
  等 `design-plugin-perm` 落地后再接权限模型。

### L2a 声明式扩展（v1）

```json
{ "l2": [ { "type": "keymap", "title": "放大字号", "hotkey": "Mod-Alt-=", "action": "zoomIn" } ] }
```

- type 目前仅 `keymap`；`hotkey` 与 `action` 必须是字符串，否则该条被忽略（不影响插件加载）。
  `action` 必须是内置命令名，拼写错误时该热键不触发任何动作。
- 加载器转成 `plugin.<id>.<action>` 注册进命令注册表，`title` 缺省时为 `<id>: <action>`
- action 映射宿主内置命令 `app.<action>`（如 zoomIn → app.zoomIn）；找不到则按原 id 尝试
- 当前可映射的内置命令：`zoomIn` / `zoomOut` / `zoomReset` / `imageReport` / `toggleMultiSelect` /
  `saveAs` / `toggleEdit` / `printDoc` / `toggleSidebar` / `focusSearch` / `copyRich` / `find` / `replace`
- 热键支持 `Mod`/`Shift`/`Alt` 修饰，顺序固定为 `Mod-Shift-Alt-<键>`；`Mod--` 表示减号键
- 系统与编辑器保留键不可绑定：`Mod-C / V / X / A / Z / Y / S`、`Tab`、`Escape`、`F5`、`F11`、`F12`
- L2a 只适用于 `renderer` 类型插件；插件停用或卸载时其命令一并注销，热键不残留

### 宿主命名空间 zimin

插件入口以 `(module, exports, zimin)` 三个形参执行（CJS），或通过 `export default` 返回（ESM）。
`zimin` 是冻结对象（`Object.freeze`），**写入无效，且不会抛错**。

| 成员 | 类型 | 说明 |
|---|---|---|
| apiVersion | number | 当前 = 1。插件用 `minApiVersion` 声明所需最低版本，主程序更高时忽略 |
| invoke | function | `invoke(command, args?): Promise<unknown>`，**受白名单约束**，见下 |

#### `zimin.invoke` 白名单

当前白名单**只有一条**：

| 命令 | 参数 | 返回值 | 约束 |
|---|---|---|---|
| `plugin_write_export` | `{ filename: string, bytes: number[], abs_path?: string }` | 实际写入的绝对路径 | 单次上限 64 MB；`abs_path` 必须是绝对路径、不含 `..`、父目录须已存在；未给 `abs_path` 时写入宿主导出目录，安卓上同名文件自动加序号、不覆盖已有文件 |

未列在白名单内的命令一律立即 reject，错误信息中带完整白名单，便于自查。

`plugin_write_export` 的典型用途：把 Markdown 渲染结果转成其它格式（例如 Word）后落盘，
由插件自行生成字节内容，宿主只负责写文件。

#### 能力边界（务必如实理解）

- `zimin` **不是权限系统**，而是「命名空间收敛」：它把插件的调用入口收窄到一张短表，
  避免插件依赖内部命令名。
- 插件代码与主界面**同源同上下文**执行，可访问 `window` / `document`，可直接发起网络请求。
  `zimin.invoke` 的白名单只约束经它发出的调用，不构成隔离。
- 宿主当前**未提供**沙箱。详见 `docs/VERIFY_APP_COMMAND_ACL.md` 与 `docs/DESIGN_PLUGIN_PERMISSIONS.md`。

### 导出协议

- CJS：`module.exports` = 插件函数，或 `{ default / full / bare / light }`（markdown-it-emoji v3 形态取 full）
- ESM：`export default` 插件函数
- 均不是 → 拒绝加载并提示「入口未导出函数」

### 包来源与信任（0.9.91）

| 项 | 结论 |
|---|---|
| 语言包 / 主题包来源 | 只由 `tools/pack_sync.py` 从固定版本 `prismjs` 生成，**不开放第三方上传** |
| 审核 | 免人工审核，但要求：固定上游版本 + 哈希随清单（`badge: "verified-pack"`）+ 脚本可复现 |
| 执行面 | 语言包仍在**主 realm** 执行（只是把 Prism 当参数传入），不额外扩权；**这不是沙箱** |
| 主题包 | 强制作用域前缀化，不能改 `.markdown-body` 之外的样式 |
| 清单字段 | 生成条目额外带 `type` / `sha256` / `download` / `sizeKb` / `generated` / `language`+`aliases`+`requires` 或 `scheme` |

### 商店清单：审核分级（0.9.92）

`plugins/manifest.json` 每条插件（含社区层）新增/明确的字段：

| 字段 | 类型 | 说明 |
|---|---|---|
| reviewed | boolean | **0.9.92 新增**。`true` = 已审核（`ai-reviewed` / `verified-pack`）；`false` = 未审核（自动收录的社区包、本地导入）。商店「未审核」筛选、质量排序、安装确认框都以它为准 |
| badge | string | 展示徽标：`ai-reviewed`（AI/人工审核）/ `unreviewed`（未审核）/ `verified-pack`（官方向量生成包）。**0.9.92 起自动收录条目由 `community` 改判为 `unreviewed`** |
| legacyBadge | string | 保留原徽标语义，目前只会是 `community`；用来区分「自动收录」与「本地导入」——两者都算 `unreviewed` |
| weeklyDownloads | number | 周下载量（npm `downloads/point/last-week`）。缺失或 0 视为最低；商店卡片显示 `12k/周` |
| scannedAt | string | 自动收录时间（UTC ISO8601） |
| hashPending | boolean | 只在「跳过哈希的预览合并」（`--no-hash --apply`）时出现：条目缺 `sha256`，市场安装会被客户端拒绝，**正式收录不得带此字段** |

分级口径（D2 / D3）：

- **收录不筛**：达到下载量阈值即入库，未审核条目照常展示，只影响排序与安装提示；
- **排序权重**：已审核 > 官方生成包（`verified-pack`）> 未审核；同档按 `weeklyDownloads` 降序，再按名称，保证翻页稳定；
- **安装提示**：`reviewed: false` 的条目**每次**安装都弹确认框（来源、周下载量、未经审核、风险自担），取消即中止。

收录工具 `tools/scan_market.py`（0.9.92 修复 P5 / P6）：

- 无 `--apply`：**只读**，一个字节都不写盘（`plugins/*.json` 哈希保持不变）；
- 有 `--apply`：**并集合并**（union merge），只新增/刷新本次扫描到的条目，绝不删除、不重排、不整表重写；合并后条目数少于合并前时脚本直接拒绝写盘；
- 429 / 5xx：按 `Retry-After` 指数退避 + 抖动重试，重试耗尽记 `[fail]` 并计入汇总，**不再静默 `[skip]`**；
- 阈值默认 **5,000/周**（原 40,000 把 250 个候选压到 12 条）。

### 权限说明：当前是「知情同意」，不是沙箱

现行机制对插件作者与用户都只有**告知与同意**作用，不提供技术隔离。

| 层面 | 实际做法 | 边界 |
|---|---|---|
| 清单哈希 | 市场安装必须带 SHA-256，安装前校验，不匹配即拒绝 | 只保证「拿到的是清单里那一个包」，不判断包本身是否可信 |
| 安装提示 | `reviewed: false` 的条目每次安装都弹确认框（来源、周下载量、未经审核、风险自担） | 用户点击「继续」即视为知情 |
| 审核分级 | `ai-reviewed` / `verified-pack` / `unreviewed` 三档，影响排序与提示 | 审核是**发布前的人工与脚本检查**，运行期不再复验 |
| 本地导入 | 用户自选 zip / tgz，可无哈希，标记 `unreviewed` | 完全由用户自担 |
| 执行隔离 | **无** | 插件与主界面同源同 window 执行 |

技术依据（Tauri 2 未提供可区分「主应用调用」与「插件调用」的 ACL 维度，
而且 app ACL 一旦启用即为全局开关，漏授一条命令应用即不可用），见 `docs/VERIFY_APP_COMMAND_ACL.md`。
权限模型的后续演进（路径白名单、Worker 隔离等）见 `docs/DESIGN_PLUGIN_PERMISSIONS.md`。

因此：

- 插件作者**不得**在文档或商店描述中声称插件「被沙箱限制」「无法访问文件」；
- 用户在安装提示中看到的是真实风险，而非虚假的安全承诺；
- 「安装前确认」是这一机制的实际保护手段。

## 开发与调试

1. **建立插件目录**：以下文件放在同一目录，目录名即插件 id（npm scoped 名 `@scope/name`
   在磁盘上落为单层目录 `@scope__name`）。

   ```
   my-plugin/
     plugin.json   必需
     index.js      必需（main 指向它）
     LICENSE       建议
   ```

2. **最小可运行示例**

   ```json
   {
     "id": "my-plugin",
     "name": "我的插件",
     "version": "1.0.0",
     "type": "renderer",
     "main": "index.js",
     "description": "一句话说明作用",
     "minApiVersion": 1
   }
   ```

   ```js
   module.exports = function myPlugin(md) {
     // 使用 markdown-it 公开 API，不要直接改 md.render 之外内部的私有结构
     md.core.ruler.after('inline', 'my-rule', function (state) {
       // …
     })
   }
   ```

3. **本地调试**：插件商店 → 从本地导入，选择插件目录打成的 zip（或 npm `.tgz`）。
   导入即安装到插件目录，改完代码重新导入即可，无需重启。
   单个插件加载失败不影响其它插件，失败原因在商店对应条目上显示。

4. **安装目录**：桌面为数据目录下的 `plugins/<id>/`；安卓为应用私有目录
   `/data/data/com.ziminculture.docreader/files/plugins/<id>/`（不可通过文件管理器直接访问）。

5. **自检清单**：
   - `plugin.json` 能被 JSON 解析，`id` / `version` / `main` 齐全；
   - 入口能导出一个函数（renderer）或一个文案对象（locale-pack）；
   - `main` 为相对路径，不要写绝对路径；
   - 不依赖 Node.js 内置模块（`fs` / `path` / `process` 等），插件在 WebView 中执行；
   - `description` 与 `descriptionEn` 均填写，未填写的条目在英文界面显示中文原文。

## 发布流程

市场单由维护方发布，第三方插件通过下面两条通道进入：

| 通道 | 适用 | 做法 |
|---|---|---|
| npm 自动收录 | 已发布到 npm 的 markdown-it 生态包 | 周下载量达到阈值后由收录脚本并入清单，标记 `unreviewed` |
| 提交审核 | 作者自研插件、语言包、主题 | 随提审材料提交包与说明，通过后带 SHA-256 进入清单 |

两种通道的共同要求：

1. 包内必须含 `plugin.json`（或可合成该文件的 `package.json`），且 `main` 指向真实存在的入口；
2. 清单条目必须带 SHA-256，缺失的市场安装会被客户端拒绝；
3. 收录不删除既有条目；已下架的条目由维护方人工移除。

清单地址与镜像规则见 `docs/PLUGIN_MIRROR.md`，审核标准见 `docs/PLUGIN_REVIEW.md`。

### 变更日志

| 版本 | 变更 | 应用版本 |
|---|---|---|
| apiVersion 1 | 初版：L1 加载器 + L2a keymap + minApiVersion 校验 | 0.9.9 |
| apiVersion 1（修订） | L2a 真正执行 app.<action>；热键支持 Alt/Mod--；市场安装强制 SHA-256 | 0.9.9-r3 |
| apiVersion 1（修订） | `plugin.json` 增加 `type`（renderer/prism-lang/css-theme）与 `language`/`aliases`/`requires`/`scheme`/`generated`；新增两类由 `tools/pack_sync.py` 从 prismjs 1.29.0 生成的包；`badge` 增加 `verified-pack`；`settings.activeThemePack` 主题互斥 | 0.9.91 |
| apiVersion 1（修订） | 清单增加 `reviewed`（true/false）、`legacyBadge`、`weeklyDownloads`、`scannedAt`；自动收录条目 `badge` 由 `community` 改判 `unreviewed`；`tools/scan_market.py` 改为「默认只读 + `--apply` 并集合并 + 429 退避重试」，阈值 5,000/周 | 0.9.92 |
| apiVersion 1（修订） | 新增 `type: "locale-pack"`（`locale`/`localeName`）；`plugin.json` 与清单条目增加 `nameEn`/`nameJa`/`nameZhTW`/`descriptionEn`/`descriptionJa`/`descriptionZhTW`；机翻缓存由 `tools/gen_plugin_i18n.mjs` 构建期生成，界面标「机翻」 | 1.0.7 |
| apiVersion 1（修订） | 文档补充：四种类型的适用面与 `type` 归一规则；`zimin.invoke` 白名单表（仅 `plugin_write_export`，64 MB 上限）；`plugin.json` 补充字段表（`author`/`homepage`/`license`/`repository`/`usage`/`example`/`css`）；权限说明（知情同意，非沙箱）；开发调试与发布流程。**无接口变更** | 1.0.7 |

# 插件系统权限模型设计（Q1 · 受控应用扩展）

> **状态**：设计稿，不含实现。依据代码：源码仓库 @ v1.0.6（167 行加载器那一版）。
> **契约纪律**：改 `zimin.*` 或 `plugin.json` schema 前必须先改 `docs/PLUGIN_API.md`（PLUGIN_API.md:3）。本文就是那次改动的依据，落地时同步进它的变更日志。
> **一句话结论**：权限清单值得做，**但它只是「知情同意 + 防误用」，不是沙箱**。同 realm 执行下，一行 `window.__TAURI_INTERNALS__.invoke(...)` 就能绕过全部声明——所以本文把「真隔离」单列为 Wave 5，并把「开网络权限」写成它的触发条件。

## 1. 现状与问题

1. 加载器 167 行，`zimin` 上只有一道门：`PLUGIN_COMMANDS = Object.freeze(['plugin_write_export'])`（pluginLoader.ts:27），对外暴露 `{ apiVersion: 1, invoke: pluginInvoke }`（:40）。
2. 插件代码在**主 realm** 执行：CJS 走 `new Function('module','exports','zimin', code)`（:84），ESM 走 blob 动态 `import`（:94）。它能直接摸 `window / document / fetch`。
3. 页面没有 CSP（tauri.conf.json:27 `csp: null`），asset 协议作用域是 `**`（:28-33），插件入口就从这个协议 `fetch` 进来（pluginLoader.ts:130-134）。
4. 宿主命令不受能力表约束：capabilities 只授了 `core/shell/dialog`（capabilities/default.json:9-13），可前端照样 `invoke('read_file_content', …)` 通吃；`window.__TAURI_INTERNALS__.invoke` 就是原始 IPC 入口（@tauri-apps/api/core.js:341）。
5. **所以现状的问题是**：`PLUGIN_COMMANDS` 是「给老实插件指路的门」，不是锁。要扩能力（读文档、联网），先得有一份用户看得懂的清单和一条能落地的授权记录；同时必须诚实说明它拦不住恶意插件——`PLUGIN_DESIGN.md:23-26` 早就写下了这条纪律（“不要宣称插件无法越界”），本文延续它。

## 2. 权限清单

命名规则：`域.动作`，域名只用 `doc / tree / export / net / clipboard / ui / events / storage / theme`。「默认」= 用户没确认过时是否生效（老插件走隐式基线，见 §4）。

| 权限 id | 安装页人话 | 能做什么 | 最坏后果 | 默认 | 值得开？ | 波次 |
|---|---|---|---|---|---|---|
| `doc.read` | 读取你正在看的这篇文档 | 拿当前打开文档的正文（含 front-matter；**不含图片二进制**） | 正文外泄（配合 `net.fetch` 即不可逆） | 否 | ✅ 开（这是“受控应用扩展”的核心价值） | W2 |
| `doc.readPath` | 读取你指定的文件 | 读任意绝对路径 | 私钥 / 凭据 / 其它项目源码外泄 | 否 | ❌ **不设**。跨文件需求走「用户选文件」而非「插件报路径」 | — |
| `tree.read` | 查看你的目录结构 | 当前工作区的路径 / 文件名 / 层级（**不含内容**） | 文件名本身就是隐私（`离职协议.md`） | 否 | ⚠️ 谨慎开：只能读当前根，不能跨盘 | W4 |
| `export.write` | 把导出文件写到磁盘 | 经宿主通道落盘：64 MB 上限、basename 清洗、安卓重名不覆盖 | 写满磁盘；桌面走 `abs_path` 时可能覆盖同名文件 | **是**（已上线） | ✅ 开（唯一在线的系统能力，Rust 侧已有校验） | 已有 |
| `net.fetch` | 联网 | 经宿主 reqwest 代理发请求，仅限 manifest 声明的 host | **文档内容外泄，不可撤回、事后无法证明发了什么** | 否 | ⛔ 默认不开；且必须先有 §3 的「丙」 | W5 |
| `clipboard.read` | 读取你的剪贴板 | 读当前剪贴板文本 | 密码 / 验证码 / 私聊内容外泄 | 否 | ❌ 不开（收益极小、后果极重） | — |
| `clipboard.write` | 复制内容到剪贴板 | 把渲染结果 / 导出内容放进剪贴板 | 覆盖用户剪贴板（低危、用户可感知） | 否 | ✅ 开 | W4 |
| `ui.command` | 注册快捷键 | 往命令注册表加 `plugin.<id>.<action>`，**只能映射到已存在的内置命令** | 抢占热键、诱导误触 | **是**（L2a 现状） | ✅ 开（把已有能力纳入模型） | W1 |
| `ui.panel` | 添加侧栏 / 设置面板 | 在宿主预留区域挂一个 iframe 面板 | 钓鱼界面（仿冒宿主 UI 骗用户点） | 否 | ⚠️ 必须**先有 iframe 渲染**才开；否则等于直接给 DOM | W6 |
| `events.doc` | 知道你打开了哪个文档 | 打开 / 保存 / 切换的**元数据**（路径、事件名），不含正文 | 行为画像（谁在什么时候改了哪个文件） | 否 | ✅ 开（只给元数据） | W4 |
| `storage.own` | 保存自己的设置 | 按插件 id 隔离的 KV，上限 256 KB | 只污染自己 | 是 | ✅ 开（几乎零成本） | W4 |
| `theme.write` | 改正文配色 | 注入 CSS，强制前缀化到 `.markdown-body` | 视觉欺骗（伪造“已保存”样式） | **是**（css-theme 现状） | ✅ 开（前缀化已在 PLUGIN_API.md:49-52 定死） | 已有 |
| ~~`host.invoke`~~ | ——（**不存在这条权限**） | 任意宿主命令 | 全部 | — | ⛔ 永不开放。写进契约做**显式拒绝**，比留空更清楚 | — |

三条边界说明（写进 PLUGIN_API.md，避免作者误读）：

- **「渲染」不是权限**。renderer 拿到 `md` 实例是插件类型的定义（pluginLoader.ts:103-114），不是可申请的能力——否则 392 条存量条目全要重新确认。同理 `prism-lang` 的「改 Prism 语言表」也不是权限。
- **`net.fetch` 是单向阀**。文档一旦出网，撤销授权也追不回来；所以它的默认值是「不开」，并且它的开放被 §3 绑在真隔离上。
- **粒度故意粗**。每条权限都对应一句用户能复述的话；更细的（`doc.read:readonly` / `fs.write:any`）会让确认页退化成技术术语墙，反而降低知情质量。

## 3. 隔离强度：三方案对比与推荐

### 3.1 先回答那个前置问题：renderer 类插件需要 DOM 吗？

**不需要。** 本仓库四条证据：

1. 契约是 `function(md)`（pluginLoader.ts:103-114），`md` 是 markdown-it 实例，纯 JS，无 DOM 依赖；
2. 渲染核里的 KaTeX 用 `renderToString`（markdown.ts:160 / :185）——返回字符串，不挂 DOM；
3. Mermaid 是**占位插件**：只吐一个 `<div class="mermaid-block">`（markdown.ts:193-199），真正画图在渲染完成后由主线程做（mermaid.ts，68 行）；
4. Prism 纯 JS（prismPacks.ts 只操作 `Prism.languages`）。

**需要 DOM 的是宿主渲染管线**，不是插件：mermaid 真渲染、heading id、滚动同步、图片灯箱、代码块复制按钮全在主线程。

> 这条结论决定了「丙」可行，但代价不在插件，而在**把整条渲染管线搬进 Worker**。

### 3.2 对比

| | 甲：保持同源，只在 `zimin.invoke` 层做白名单 | 乙：iframe sandbox + postMessage | 丙：Worker 隔离 |
|---|---|---|---|
| 能防 | 误用（调了没声明的命令 → 明确报错）、作者手滑、静默越权 | 恶意（realm 边界，摸不到宿主 `window / __TAURI_INTERNALS__`） | 同乙（Worker 无 DOM、无宿主 window；IPC 只有 postMessage） |
| 防不了 | **恶意**（见 §7-1，一行绕过） | 插件与插件之间（同一 iframe 内仍可互相污染）；大文档跨边界序列化开销 | 同乙；另需自己实现事件桥与日志回传 |
| 改造面 | pluginLoader.ts 单文件（167 → ~210 行，上限 300+20） | 新建 iframe 宿主 + 在 iframe 里再养一份 markdown-it/katex/prism；跨边界传 1–2 MB HTML；自建事件桥 | markdown.ts（849 行）拆「纯渲染核 / 主线程壳」；`md.render` 同步变异步 |
| 破坏现有插件 | 无 | 大：`globalThis.ziminDocx`（useWorkspace.ts:223）这类全局通道失效 | 中：同上 + 凡用 `document / window` 的包会坏（**存量未统计**，§7-6） |
| 估时 | 6–8 人日（W1–W4 合计） | 25+ 人日 | 12–18 人日 |

### 3.3 推荐：现在做甲，把丙定成开网络的前置闸门；不做乙

1. **W1–W4 走甲。** 当前插件能碰的系统能力只有 export 一条，且 Rust 侧已有实质校验（plugin_export.rs:95 的 64 MB 上限、:61 文件名清洗、:78 `abs_path` 校验）。此时上真隔离，花的钱买不到对应收益，还要先付「存量插件破坏面未统计」的学费。
2. **丙 不是“以后再说”，而是 `net.fetch` / `doc.read` 对外开放的硬前置。** 一旦给了外泄通道，甲就从“防误用”变成“给人虚假安全感”——那比没有权限模型更糟：用户会因为看到清单而放心。所以闸门写成判据：**manifest 里出现 `net.fetch` 且 badge ≠ `verified-pack` → 必须先有丙**。
3. **不做乙。** 乙与丙防的东西几乎相同（都靠 realm 边界），但乙要在 iframe 里再养一份渲染栈、跨边界搬 HTML、自建事件桥；丙复用现有 Worker 机制，且本仓库已有「渲染核 DOM-free」的证据。**乙成本更高、收益不增。**

### 3.4 甲的真实代价（必须写在明面上）

甲**防不住恶意**。用户在确认页看到的清单是**告知**，不是强制。三条补救——注意它们都**不是机制**，只是降低误解概率：

1. 确认页常驻风险声明（§5 第三段，不可折叠、不可“不再提示”）；
2. 高危权限（`net.fetch` / `clipboard.read`）要求额外勾选；
3. 商店审核工具对「请求 0 权限但代码里出现 `__TAURI_INTERNALS__` / `document.cookie` / `fetch(`」的包静态标红（属审核侧，不是运行时约束）。

## 4. manifest 契约

### 4.1 字段

```jsonc
// 短写法（plugin.json 片段）：等价于 { "version": 1, "request": ["export.write"] }
{
  "id": "markdown-to-docx",
  "version": "0.2.0",
  "type": "renderer",
  "main": "main.js",
  "minApiVersion": 2,
  "permissions": ["export.write"]
}
```

```jsonc
// 长写法：需要网络 / 可选权限 / 作者说明时用（permissions 只能出现一次，两种写法择一）
{
  "permissions": {
    "version": 1,
    "request": ["doc.read", "export.write"],          // 必需：缺任一项 → 不加载
    "optional": ["clipboard.write"],                  // 可选：缺了降级运行，不拦加载
    "net": { "hosts": ["registry.npmjs.org", "*.githubusercontent.com"] },
    "reason": { "doc.read": "把当前文档转成 docx" }    // 展示用，每条 ≤ 60 字
  }
}
```

| 字段 | 类型 | 必须 | 说明 |
|---|---|---|---|
| `permissions` | `string[]` \| `object` | 否 | 缺省 → 走隐式基线（§4.2）。数组写法只表达 `request` |
| `permissions.version` | number | 长写法必填 | 权限 schema 版本，当前 `1`。宿主不认识的版本 → 拒绝安装（fail closed） |
| `permissions.request` | `string[]` | 长写法必填 | 必需权限，去重后按字典序规范化 |
| `permissions.optional` | `string[]` | 否 | 可选权限；用户拒了插件照常跑 |
| `permissions.net.hosts` | `string[]` | 含 `net.fetch` 时必填 | 最多 8 个；通配只允许 `*.` 前缀一层 |
| `permissions.reason` | `Record<string,string>` | 否 | 作者给每条权限的一句话；展示时**原样转义**，绝不 `v-html` |

校验规则（全部 fail closed，不静默降级）：

- **未知权限 id → 拒绝安装**，错误码 `PLUGIN_PERM_UNKNOWN`。理由：把 `net.fetc` 静默忽略，作者会以为申请成功，用户在确认页看到 0 权限——两头都错。
- 保留命名空间 `host.*` → 永久拒绝（`PLUGIN_PERM_RESERVED`）。
- 同一 id 同时出现在 `request` 与 `optional` → 以 `request` 为准（不报错，规范化时去重）。

### 4.2 隐式基线：老插件零迁移

缺 `permissions` 时按 `type` 取基线：

| type | 缺 `permissions` 时等价于 |
|---|---|
| `renderer`（含缺 `type` 的旧条目） | `[]` |
| `prism-lang` | `[]` |
| `css-theme` | `["theme.write"]` |
| `locale-pack`（占位分类，见 usePluginSystem.ts:31） | `[]` |

这样 392 条市场条目（`plugins/manifest.json`）+ 75 条社区条目**一条都不用改**，也不会因为「没声明权限」而集体失效——渲染本身不是权限。

### 4.3 授权记录与权限升级检测

**落点必须在插件目录之外**：`install_plugin` 会 `remove_dir_all` 重建 `plugins/<id>/`（media.rs:239-242），写在 `plugin.json` 里的授权会在每次升级时被抹掉。落在 `<app_data>/plugin-grants.json`：

```jsonc
{
  "schemaVersion": 1,
  "grants": {
    "markdown-to-docx": {
      "granted": ["export.write"],
      "at": "2026-12-07T13:40:00+08:00",
      "manifestSha256": "9f2c…",   // 规范化后的 plugin.json 哈希
      "version": "0.2.0"
    }
  }
}
```

判定（每次加载 + 每次安装后各跑一次）：

```text
effective = request ∩ granted          // 实际交给插件的
missing   = request − granted          // 非空 → 不加载
```

- `missing` 非空 → **不加载**（fail closed），商店卡片标「需重新确认（新增 N 项权限）」，点开关时弹 §5 的升级变体。
- `manifestSha256` 与磁盘上的 `plugin.json` 不一致 → 视为权限集不可信，重新确认。这条堵的是「升级包换了 plugin.json 但没走安装流程」。
- 权限**减少** → 静默收缩（`granted` 取交集），不打扰用户。
- 卸载 → 删记录；停用 → 保留（用户同意过，不重复问）。
- `source === 'builtin'` → 视为**预授权**（= 声明全集）。内置随包分发、`uninstall_plugin` 会拒（media.rs:411），用户没有“拒绝安装”这个选项，弹确认框只是形式主义；权限在详情页可见即可。

### 4.4 `minApiVersion` 要不要升到 2？

**要升。** 但把纪律说清楚：

- 兼容性有证明：唯一的闸门是 `meta.minApiVersion > zimin.apiVersion` 才拒绝（pluginLoader.ts:126），单向比较。老插件 `minApiVersion: 1` 在宿主 v2 上**照常加载**，零破坏。
- 纪律要改：PLUGIN_API.md:3 现在写「apiVersion 只在破坏性变更时递增」。建议改为「**apiVersion = 宿主能力面版本，新增权限 / 能力也递增**；破坏性变更另在变更日志标注」。不改这条，`minApiVersion` 就无法表达“我要 v2 才有的 `doc.read`”——那它对新权限体系就没用了。
- 代价：`docs/PLUGIN_API.md` 变更日志加一行；测试夹具 `minapi99-lang` 的拒绝路径不受影响（它测的是“要求高于宿主”，与具体数值无关）。

## 5. 安装确认 UI

### 5.1 放哪儿（先说清楚为什么不是塞进现有文件）

- `PluginDialog.vue` 已 **392 行**，上限 400+20（check_limits.py:18 / :37）→ 塞不进一个确认面板。
- `PluginDetailDialog.vue`（131 行）文件头写着「只读详情：不提供任何安装/启停/卸载入口，避免与商店主面板状态打架（E-3）」→ 不能把确认按钮放进去。
- **新建 `src/components/dialogs/PluginPermissionDialog.vue`**（预算 400+20，`append-to-body`，与详情弹窗同一套定位约定），由 `PluginDialog.vue` 在 `installFromMarket` / 升级 / 开关三处调用（接线约 +15 行，仍在容差内）。

### 5.2 用户看到什么（文字草图）

```text
┌─ 安装「Markdown → DOCX 导出」 ──────────────────────────────────┐
│  AI 审核 · 语法扩展 · v0.2.0 · 来源 market · 1.2k/周             │
│                                                                  │
│  这个插件会：读取你正在看的文档，把 Word 文件写到磁盘。           │  ← 自动生成的一句话摘要
│                                                                  │
│  ┌ 它会请求这些权限 ────────────────────────────────────────┐   │
│  │ 📄 读取你正在看的这篇文档                      [必需]     │   │
│  │    用途：把正文转成 Word。                                │   │
│  │    最坏情况：这篇文档的内容会被插件看到。                  │   │
│  │                                                           │   │
│  │ 💾 把文件写到磁盘                              [必需]     │   │
│  │    用途：写到你选择的位置，单次最多 64 MB。                │   │
│  │    最坏情况：同名文件可能被覆盖（安卓上不会）。            │   │
│  └───────────────────────────────────────────────────────────┘   │
│                                                                  │
│  ⚠ 插件代码与阅读器在同一个环境里运行。上面的清单是「告知」，      │  ← 不可折叠、无「不再提示」
│    不是强制隔离：技术上它仍能读取本机文件、访问网络。              │
│    请只安装你信任来源的插件。                                     │
│                                                                  │
│                 [ 取消 ]        [ 安装（已了解风险） ]             │
└──────────────────────────────────────────────────────────────────┘
```

**升级变体**（`missing` 非空时）：

```text
┌─ 「某插件」请求新增权限 ────────────────────────────────┐
│  新版本 v0.3.0 比已安装的 v0.2.0 多要 1 项权限：         │
│    ＋ 🌐 联网（新增）  hosts: api.example.com           │
│      最坏情况：你的文档内容可能被发送到该服务器，        │
│      而且发送后无法撤回。                              │
│  其余权限不变（已授权，此处不再列）。                    │
│              [ 取消（保持停用） ]  [ 同意并更新 ]        │
└─────────────────────────────────────────────────────────┘
```

### 5.3 交互与文案纪律

- **风险分组**：低（`storage.own / clipboard.write / events.doc`）/ 中（`doc.read / tree.read / ui.command / theme.write`）/ 高（`net.fetch / clipboard.read / ui.panel / export.write(abs_path)`）。高危行用 warning 色 + 「不建议给未审核插件」。
- **未审核 + 任一高危权限**：确认按钮置灰，必须先勾「我了解该插件未经审核」（与 `plugin.install.unreviewedBody` 的既有口径一致，usePluginSystem.ts:450）。
- **不出现技术 id**：主文案只说人话；`doc.read` 这类 id 只出现在详情页的等宽小字里，供作者排查。文案里不许出现 `permissions[2]` 这种下标。
- **已安装卡片**加一行权限 chip：`读文档 · 写导出`；点开 → `PluginDetailDialog` 新增「权限」节（只读列表 + 授权时间 + 每条一个撤销开关）。
- **撤销**：关掉某条 → 写 `grants` 移除 → 立即重载该插件；若它把这条列为 `request`，则不加载并在卡片标「缺少你已撤销的权限：读文档」。
- **i18n**：4 语言（`zh-CN / zh-TW / en / ja`）× 约 25 键，落在 `plugin.perm.*` 命名空间（与现有 `plugin.install.*` 同级，zh-CN.ts:676-681）。这是 W3 里最容易被低估的一块工作量。

## 6. 迁移路径

| 对象 | 现状 | 迁移动作 | 改动量 |
|---|---|---|---|
| `markdown-it-emoji` | renderer，只用 `md` | **不改**。隐式基线 = `[]` | 0 |
| `prism-lang-rust` | prism-lang，由 `tools/pack_sync.py` 生成 | **不改**。不建议改生成器去写 `permissions: []`——基线已经等价，改了反而多一处要同步的字段 | 0 |
| `markdown-to-docx` | builtin renderer；靠 `zimin.invoke('plugin_write_export')`（resources/plugins/markdown-to-docx/main.js:37137） | `plugin.json` 加 `permissions: ["export.write"]` + `minApiVersion: 2`；版本 0.1.1 → 0.2.0（触发 `sync_builtin_plugins` 的版本比对才重写，plugin_export.rs:254-258） | 2 行 + 版本号 |
| 392 条市场条目 + 75 条社区条目 | 全部无 `permissions` | **不改**。`scan_market.py` / `pack_sync.py` 只在生成**新**条目时写该字段（可选字段，缺省也能跑） | 0 |
| 第三方插件私下调 `zimin.invoke` 但没声明 | 现在能通（白名单只看命令名） | 运行时也检查：抛 `PLUGIN_PERM_DENIED`。**有意为之**——宁可让作者看到明确错误，也不给“没声明也能用”的默认 | 行为变更，需在变更日志标「不兼容」 |

**关于 `globalThis.ziminDocx`**：markdown-to-docx 把 API 挂到 `globalThis`（main.js:37145，`md.ziminDocx` 在 :37142），宿主再反查（useWorkspace.ts:223）。这条隐式通道**绕过了 `zimin` 命名空间**，与权限模型直接冲突（它不受任何检查）。建议 W4 改成 `zimin.capabilities.docx.convert(...)`——但这是**破坏性变更**，必须与插件 0.2.0 同步发版；不做的代价是“第一个绕过命名空间的先例”会继续扩散。

**`minApiVersion` 升级结论**：升到 2（§4.4）。老插件零影响，新插件靠它声明“我用了 v2 能力”。

## 7. 风险与未解决问题（不假装完美）

1. **同源 = 声明不是约束（最大风险）。** `window.__TAURI_INTERNALS__.invoke('read_file_content', { path: 'C:/Users/…/id_rsa' })` 一行就绕过 `PLUGIN_COMMANDS`。依据：`@tauri-apps/api/core.js:341` 就是这条调用，而 capabilities 只覆盖插件命令（default.json 只授 core/shell/dialog，自定义命令不需要授权）。**因此本方案的权限是知情同意 + 误用防护；对外宣称“插件受权限约束”属于误导。**
2. **“恶意但声明为空”无解。** 恶意插件声明 `[]` 照样读文件；确认页显示“这个插件没有请求任何权限”反而会制造虚假安全感。§5 的风险声明是对冲，**但文案不是机制**。
3. **`net.fetch` 无法审计内容。** 宿主只能记录“发过请求、发到哪个 host”，无法证明“发了什么”。而且插件仍可直接用同源 `fetch`（只要目标站 CORS 允许）绕过宿主代理——真正的网络收口要 `connect-src` CSP + 禁 `fetch`，那是丙 的范畴。
4. **插件之间没有隔离（本设计不解决）。** `md` 实例是共享的：插件可以 monkey-patch `md.render`、污染 `md.utils`、注册影响**其它插件与全文渲染**的 rule。权限模型管不到这一层。
5. **`doc.read` 的粒度没定死。** 「当前文档正文」是否含 front-matter？图片要不要给（base64 还是路径）？不给图片，导出类插件会退化；给了，内存与泄漏面都变大。**需要在 W2 前定。**
6. **存量插件的破坏面未统计。** 392 条条目里有多少用 `document / window / fetch`，**没扫过**。这直接决定丙 的可行性与代价；W5 开工前必须先跑一次静态扫描（对 `plugins/packs/*.zip` 解包 grep）。
7. **安卓语义不一致。** `plugin_write_export` 在安卓落公共 `Documents` 且重名不覆盖、不接受 `abs_path`（plugin_export.rs:26-38 / :107-119）。确认页若写“写到你选的位置”，在安卓上是**假的**——文案必须按平台分流（而平台判断只能走 `CAPABILITIES` / platform.ts，见 check_limits 纪律）。
8. **`permissions.version` 只有 1 个版本，演进策略是空的。** 真出现 v2 时，老宿主要“拒绝安装”还是“按 v1 子集降级”？本文选了前者（fail closed），但这意味着将来 v2 权限会让 1.0.x 用户彻底装不上——这是产品决策，不是技术决策。
9. **未验证的假设。** 「甲 的运行时拒绝能覆盖所有调用路径」——`zimin.invoke` 之外还有 `runPrismComponent`（pluginLoader.ts:59）与 `loadEditorExtension`（:147）两条执行入口，后者全仓零调用（死代码）。W2 要确认它们也走同一套门面，否则会留后门。

## 8. 实施拆分

| Wave | 内容 | 人日 | 判据 |
|---|---|---|---|
| **W1** 权限表 + 解析 | 新建 `src/core/pluginPermissions.ts`（纯函数：规范化、隐式基线、未知 id 拒绝、`request/optional` 去重）；不动任何现有调用方 | 1.5 | P1–P2 |
| **W2** 运行时门面 | `zimin` 从 `Object.freeze({apiVersion, invoke})` 改成按插件实例化的 `makeZimin(grants)`；`PLUGIN_COMMANDS` 改成「命令 → 所需权限」映射；越权抛 `PLUGIN_PERM_DENIED`。pluginLoader 167 → ~210 行（上限 300+20，安全） | 2 | P3 |
| **W3** 确认 UI | 新建 `PluginPermissionDialog.vue`（~300 行）+ `PluginDetailDialog.vue` 加「权限」节（131 → ~175）+ `PluginDialog.vue` 接线 3 处（392 → ~410，容差内）+ 4 语言 × ~25 键 | 2.5 | P4、P8 |
| **W4** 升级检测 + 契约 | `plugin-grants.json` 读写、`manifestSha256` 校验、商店卡片标记、`PLUGIN_API.md` 变更日志 + apiVersion 2、markdown-to-docx 0.2.0 | 1 | P5–P7 |
| **W5**（触发式）丙：Worker 隔离 | 拆 markdown.ts 849 行；`md.render` 异步化 + 8 处消费点（print.ts:70、HistoryDialog.vue:65、richCopy.ts:28、useDocIO.ts:355、useHtmlExport.ts:181、useWorkspace.ts:1052/1088、markdown.ts:547）加竞态防护；`ziminDocx` 改 RPC | 12–18 | 存量插件破坏面清单 + 全量判据回归 |

W1–W4 合计 **7 人日**，不触碰 Rust 侧、不改 CSP、不给插件通用 `invoke`。W5 **只在真要开 `net.fetch` 时启动**（§3.3 的闸门）。

### 判据（建议编号，接在现有 G/X 体系之后）

- **P1** 无 `permissions` 的老插件：从 392 条清单抽 20 条，加载行为与 1.0.6 逐条一致（渲染产物 byte-equal）。
- **P2** `permissions: ["net.fetc"]` → 安装被拒，错误码 `PLUGIN_PERM_UNKNOWN`；`["host.invoke"]` → `PLUGIN_PERM_RESERVED`。
- **P3** 未授权调用 `zimin.invoke('plugin_write_export')` → 抛 `PLUGIN_PERM_DENIED`，且磁盘上**没有**新文件（不能先写后报错）。
- **P4** 升级新增 `net.fetch` → 不加载 + 卡片标「需重新确认（新增 1 项权限）」+ 同意后恢复。
- **P5** 权限减少 → 静默收缩，不弹任何框。
- **P6** 内置插件：不弹安装确认，详情页可见权限；删掉 `plugins/markdown-to-docx/` 目录后能自愈回来（plugin_export.rs:239）。
- **P7** 卸载 → `plugin-grants.json` 里该 id 消失；重装 → 重新确认。
- **P8** 文案：4 语言键齐全（缺键断言）；主文案里 grep 不到权限 id 形态（`[a-z]+\.[a-z]+`）。

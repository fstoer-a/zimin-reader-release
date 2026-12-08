# 插件开发手册（apiVersion 2）

> 适用版本：1.0.9 ｜ 面向外部插件作者
> 本文档是插件 API 的契约与开发教程。修改 `zimin.*` 或 `plugin.json` schema 前必须先改本文档。
>
> 阅读路径：§1 五分钟上手 ｜ §2 插件类型 ｜ §3 API 参考 ｜ §4 L2 声明式扩展 ｜ §5 清单字段全表 ｜
> §6 权限与限制（投稿前必读） ｜ §7 调试与工具 ｜ §8 投稿流程 ｜ §9 变更日志

---

## 目录

1. [五分钟上手](#1-五分钟上手)
2. [插件类型](#2-插件类型)
3. [API 参考](#3-api-参考)
4. [L2 声明式扩展](#4-l2-声明式扩展)
5. [manifest 字段全表](#5-manifest-字段全表)
6. [权限与限制](#6-权限与限制)
7. [调试与工具](#7-调试与工具)
8. [投稿流程](#8-投稿流程)
9. [变更日志](#9-变更日志)

---

## 1. 五分钟上手

目标：写一个 `renderer` 插件，把行内的 `==文字==` 渲染为 `<mark>文字</mark>`。

### 1.1 目录结构

插件以目录为单位组织。目录名建议与 `id` 一致，以下三个文件放在同一层目录中：

```
highlight-mark/
├── plugin.json    必需：插件元信息
├── index.js       必需：入口文件（plugin.json 的 main 指向它）
└── LICENSE        建议：许可证全文
```

`plugin.json` 与 `index.js` 必须位于压缩包的**根层级**，不得再套一层同名目录。
换一种说法：把 `highlight-mark/` 目录本身列为压缩内容，或在目录内部全选文件压缩，
而不是压缩 `highlight-mark` 这个文件夹本身。

### 1.2 `plugin.json` 全文

```json
{
  "id": "highlight-mark",
  "name": "高亮标记",
  "nameEn": "Highlight mark",
  "version": "1.0.0",
  "type": "renderer",
  "main": "index.js",
  "description": "把 ==文字== 渲染为高亮标记。",
  "descriptionEn": "Renders ==text== as a highlighted mark.",
  "author": "example",
  "license": "MIT",
  "minApiVersion": 1
}
```

`id` 约定为 npm 包名形态（`kebab-case`）；`@scope/name` 形态在安装时落为单层目录
`@scope__name`，可正常使用。`id` 不得包含 `..`、冒号或路径分隔符前缀。

### 1.3 `index.js` 全文

```js
/**
 * highlight-mark：把行内 ==文字== 渲染为 <mark>文字</mark>。
 * 入口导出一个函数，宿主调用时传入 markdown-it 实例。
 */
module.exports = function highlightMarkPlugin(md) {
  md.inline.ruler.before('emphasis', 'highlight_mark', function (state, silent) {
    var pos = state.pos;
    var src = state.src;

    // 起始标记必须是 ==
    if (src.charCodeAt(pos) !== 0x3d || src.charCodeAt(pos + 1) !== 0x3d) return false;

    var end = pos + 2;
    while (end < src.length) {
      // 反斜杠转义的下一个字符跳过不判定
      if (src.charCodeAt(end) === 0x5c) {
        end += 2;
        continue;
      }
      if (src.charCodeAt(end) === 0x3d && src.charCodeAt(end + 1) === 0x3d) {
        var text = src.slice(pos + 2, end);
        // 空标记（====）不成立
        if (text.trim() === '') return false;
        if (silent) return true;

        state.push('highlight_mark_open', 'mark', 1).markup = '==';
        state.push('text', '', 0).content = text;
        state.push('highlight_mark_close', 'mark', -1).markup = '==';
        state.pos = end + 2;
        return true;
      }
      end++;
    }
    // 找不到闭合标记，交还给后续规则
    return false;
  });
};
```

入口文件的导出形态如下，均受支持：

| 形态 | 写法 | 说明 |
|---|---|---|
| CJS 直接导出函数 | `module.exports = function (md) {}` | 推荐 |
| CJS 默认导出对象 | `module.exports = { default: fn }` | 兼容 Babel 产物 |
| 包导出对象 | `module.exports = { full / bare / light }` | 兼容 markdown-it-emoji v3 一类多入口包，按 full 取用 |
| ESM 默认导出 | `export default function (md) {}` | 入口文件按 ES module 解析时使用 |
| 对象 + 钩子 | `module.exports = { install: fn, blocks, afterRender }` | 见 2.1.1；除 `blocks` / `afterRender` 外**只能有一个函数**，宿主按它取插件函数 |

对象形态的取值顺序：`default` → `full` / `bare` / `light` → 除 `blocks` / `afterRender` 之外的唯一函数。
对象里除钩子外有多个函数时，插件函数无法确定：含钩子时按「只有钩子」加载且不报错，
不含钩子时加载被拒绝并报「入口未导出函数」。

### 1.4 验证结果

上述规则在宿主同版本 markdown-it（14.x）下的实际输出：

| 输入 | 输出 |
|---|---|
| `行内 ==标记== 与 **粗体**。` | `<p>行内 <mark>标记</mark> 与 <strong>粗体</strong>。</p>` |
| `==**嵌套**==` | `<p><mark>**嵌套**</mark></p>`（标记内不再解析行内语法） |
| 含 `==` 的代码片段 | 代码块与行内代码优先于本规则，不进入 `==` 判定 |
| `空 ==== 不匹配` | `<p>空 ==== 不匹配</p>` |
| `未闭合 ==abc` | `<p>未闭合 ==abc</p>` |

若需要标记内部再解析行内语法（例如 `==**粗体**==` 输出 `<mark><strong>粗体</strong></mark>`），
在中止规则时把 `state.pos` 指向内容起点并调用 `md.inline.ruler2` 做后期处理，
或直接改用 `md.inline.ruler.after('emphasis', …)` 观察渲染后的 token 序列。

### 1.5 本地加载与联调

1. 将 `highlight-mark/` 目录内的文件打成 zip（根层级直接是 `plugin.json` 与 `index.js`）。
2. 打开「插件商店」，选择「从本地导入」，选中该 zip。
3. 导入即安装到插件目录并立即生效，无需重启应用。
4. 修改代码后重新导入同一 zip 即可覆盖旧版本。

---

## 2. 插件类型

`plugin.json` 的 `type` 决定加载路径。缺省或空串一律按 `renderer` 处理，
取值大小写不敏感、前后空格忽略。上述四值之外的取值按「不支持的类型」处理：
插件被跳过加载，应用照常运行，商店条目上显示 `不支持的类型：<原值>`。

| type | 能做什么 | 不能做什么 | `main` 指向 |
|---|---|---|---|
| `renderer` | 增加或改写 Markdown 语法与渲染结果；声明 L2 热键 | 改动应用界面结构 | JS 入口 |
| `prism-lang` | 为代码块增加高亮语言、注册语言别名与依赖 | 改动渲染管线的其它环节 | prismjs 组件 JS |
| `css-theme` | 替换阅读区（正文）配色 | 改动顶栏、侧栏等界面元素 | CSS 文件 |
| `locale-pack` | 增加一门界面语言 | 覆盖或修改内置三语的文案 | 文案表 JS |

### 2.1 `renderer`

扩展 Markdown 语法与渲染结果，生态中条目最多。`plugin.json` 最简形态：

```json
{ "id": "my-renderer", "name": "我的渲染插件", "version": "1.0.0", "type": "renderer", "main": "index.js" }
```

入口为 markdown-it 插件函数，宿主在渲染管线装配时调用一次。编写规则时只使用 markdown-it
公开 API（`md.inline.ruler` / `md.block.ruler` / `md.core.ruler` / `md.renderer.rules`），
不要读写实例上的内部私有结构。

可选的 `css` 字段用于随插件注入样式：

```json
{ "id": "my-renderer", "type": "renderer", "main": "index.js", "css": "style.css" }
```

#### 2.1.1 渲染钩子（apiVersion 2 新增）

入口除了导出 markdown-it 插件函数，还可以导出对象，声明下面两类钩子（也可以同时导出插件函数）：

```js
module.exports = {
  // ① 自定义代码块渲染器：```mychart 代码块交给它渲染
  blocks: {
    mychart: function (info, body) {
      return '<div class="mychart">' + body + '</div>';
    },
  },
  // ② 渲染后钩子：拿到已渲染的 HTML 与文档元信息，返回改写后的 HTML
  afterRender: function (html, meta) {
    return html.replace('<h1', '<h1 data-plugin="demo"');
  },
};
```

| 钩子 | 签名 | 说明 |
|---|---|---|
| `blocks` | `(info, body) => string` | `info` 是代码块 info 全文，`body` 是代码正文。仅当 info 的第一个词等于表里的键名时调用；返回字符串 HTML 直接插入，返回 `null` / 非字符串 / 抛错都回退默认代码块渲染 |
| `afterRender` | `(html, meta) => string` | 多个插件按**加载顺序**链式调用（前一个的返回值是后一个的输入）；返回非字符串则跳过该插件、保留上一次的 HTML。阅读态与编辑器预览都生效 |

**文档元信息**：`meta` 与 `zimin.doc` 是同一份只读快照——当前打开文档为
`{ title, path, dir, sizeBytes, wordCount, charCount, lineCount }`，未打开文档时为 `null`。
快照**不含正文**，只给统计量；`wordCount` 与状态栏同口径（渲染后纯文本去空白后的字符数）。

**返回值与失败处理**：

| 情况 | `blocks` | `afterRender` |
|---|---|---|
| 返回字符串 | 作为该代码块的 HTML 插入 | 作为下一个插件的输入，最终结果再消毒 |
| 返回 `null` 或非字符串 | 回退默认代码块渲染 | 跳过该插件，保留上一次 HTML |
| 抛错 | 回退默认代码块渲染，控制台记一条警告 | 跳过该插件，保留上一次 HTML |
| 超时（> 500ms） | 回退默认代码块渲染，**停用该钩子**并在商店记一条错误 | 保留上一次 HTML，**停用该钩子**并在商店记一条错误 |

**匹配与优先级**：

- `blocks` 的键与代码块 info 的**第一个词**比对，**区分大小写**（`DocStat` 与 `docstat` 不是同一个键）；
- 插件声明的块名优先于内置占位渲染：声明 `mermaid` 会覆盖内置的 Mermaid 占位；
- 多个插件声明同一个键名时**先加载的先得**，后加载的不覆盖，并在商店记一条冲突说明（`plugin.error.blockConflict`）。

**超时的实现边界**：

上限为 500ms，但打断发生在**循环**上：宿主在加载期把 CJS 入口里的 `while` / `for` / `for-in` / `for-of`
循环头改写成带 deadline 检查的形式，每轮检查一次；超时抛哨兵错误，按上表的「超时」处理。

| 写法 | 是否被守卫 |
|---|---|
| `while (cond) { … }` | 是：条件求值前检查 |
| `for (a; b; c) { … }` | 是：`c` 求值前检查 |
| `for (x of xs) { … }`、`for (k in o) { … }`（带花括号块体） | 是：块体首行检查 |
| 同上但单语句体（无花括号） | 否 |
| 无限递归、`await` 挂起、单次超长调用 | 否：一直占用主线程，直到函数返回后才按墙钟判定为超时 |
| ESM 入口（`export default`） | 否：含 `export` 语法无法原地改写，只有返回后的墙钟兜底 |

改写结果先做编译校验，编译不过则退回未改写源码（行为与 1.0.8 一致，但也没有守卫）。
守卫只在钩子调用期间生效：普通 markdown-it 渲染规则里的循环不受影响。

**输出消毒**：钩子返回的 HTML 与正文走同一套消毒——`<script>` / `<iframe>` / `<object>` / `<embed>` /
`<form>` / `<base>` / `<meta>` / `<link>` / `<style>` 整节点移除，`on*` 事件属性与 `srcdoc` 去掉，
`href` / `src` / `xlink:href` 取值为 `javascript:` / `vbscript:` / `data:text/html` 时去掉；
`class` 与内联 `style` 保留。消毒在 `afterRender` 链之后执行，钩子无法放行被拦截的标签。

**生效范围**：`afterRender` 在所有经 `markdown.ts` 的渲染出口生效——阅读态、编辑器预览、
大文档分段渲染的**每一片**、打印、HTML 导出、富文本复制、历史版本预览。
分段渲染时钩子对每一片各调用一次，因此钩子必须对片段安全：幂等，且不依赖整篇结构
（例如不统计全文标题数、不包裹整篇容器）。

#### 2.1.2 完整示例：高亮标记 + 文档统计

下面这个插件同时用到行内规则、`blocks` 与 `afterRender`，导入后三处效果可分别验证。
目录由 `plugin.json`、`index.js` 与 `LICENSE` 三个文件构成（许可证全文略）。

`plugin.json`：

```json
{
  "id": "example-plugin",
  "name": "高亮标记示例",
  "nameEn": "Highlight mark example",
  "nameJa": "ハイライトマークの例",
  "nameZhTW": "高亮標記範例",
  "version": "1.0.0",
  "type": "renderer",
  "main": "index.js",
  "description": "把 ==文字== 渲染为高亮标记，并演示 apiVersion 2 的 blocks 与 afterRender 钩子。",
  "descriptionEn": "Renders ==text== as a highlight mark and demonstrates the apiVersion 2 blocks and afterRender hooks.",
  "descriptionJa": "==テキスト== をハイライト表示にし、apiVersion 2 の blocks と afterRender フックを示す。",
  "descriptionZhTW": "把 ==文字== 轉為高亮標記，並示範 apiVersion 2 的 blocks 與 afterRender 鉤子。",
  "author": "zimin",
  "license": "MIT",
  "minApiVersion": 2
}
```

`index.js`：

```js
/**
 * example-plugin：apiVersion 2 的完整示例（renderer）。
 *
 * 三件事：
 *  ① 行内规则：==文字== → <mark>文字</mark>；
 *  ② blocks：docstat 代码块 → 用 zimin.doc 渲染当前文档的统计；
 *  ③ afterRender：为 <img> 补 loading="lazy"（幂等，对分段渲染的每一片都成立）。
 *
 * 导出对象里除 blocks / afterRender 之外只有一个函数 install，宿主据此认定插件函数；
 * 若再放一个函数，宿主无法确定插件函数，只会按钩子加载（不报错）。
 */

function escapeHtml(value) {
  return String(value)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

module.exports = {
  install: function examplePlugin(md) {
    md.inline.ruler.before('emphasis', 'example_highlight', function (state, silent) {
      var pos = state.pos;
      var src = state.src;
      if (src.charCodeAt(pos) !== 0x3d || src.charCodeAt(pos + 1) !== 0x3d) return false;

      var end = pos + 2;
      while (end < src.length) {
        // 反斜杠转义的下一个字符跳过不判定
        if (src.charCodeAt(end) === 0x5c) {
          end += 2;
          continue;
        }
        if (src.charCodeAt(end) === 0x3d && src.charCodeAt(end + 1) === 0x3d) {
          var text = src.slice(pos + 2, end);
          if (text.trim() === '') return false;
          if (silent) return true;

          state.push('example_highlight_open', 'mark', 1).markup = '==';
          state.push('text', '', 0).content = text;
          state.push('example_highlight_close', 'mark', -1).markup = '==';
          state.pos = end + 2;
          return true;
        }
        end++;
      }
      return false;
    });
  },

  blocks: {
    // docstat 命中 info 的第一个词（区分大小写）；body 为代码块正文，本示例不使用。
    docstat: function (info, body) {
      var doc = zimin.doc; // 只读快照，每次现取；未打开文档时为 null
      if (!doc) return '<pre class="docstat">未打开文档</pre>';
      var rows = [
        ['标题', doc.title],
        ['字数', String(doc.wordCount)],
        ['字符', String(doc.charCount)],
        ['行数', String(doc.lineCount)]
      ];
      var html = '<table class="docstat"><tbody>';
      for (var i = 0; i < rows.length; i++) {
        html += '<tr><th>' + escapeHtml(rows[i][0]) + '</th><td>' + escapeHtml(rows[i][1]) + '</td></tr>';
      }
      return html + '</tbody></table>';
    }
  },

  afterRender: function (html, meta) {
    return html.replace(/<img(?![^>]*\bloading=)/g, '<img loading="lazy"');
  }
};
```

实测输出（markdown-it 14.x，与宿主同版本）：

| 输入 | 输出 |
|---|---|
| `正文 ==高亮== 与 **粗体**。` | `<p>正文 <mark>高亮</mark> 与 <strong>粗体</strong>。</p>` |
| `docstat` 代码块（已打开文档） | `<table class="docstat">…</table>`，四行依次为标题、字数、字符、行数 |
| `docstat` 代码块（未打开文档） | `<pre class="docstat">未打开文档</pre>` |
| `<img src="a.png">` 经 `afterRender` | `<img loading="lazy" src="a.png">`，连续执行两次结果不变 |

markdown 图片语法由内置渲染规则补 `loading="lazy"`；示例中的 `afterRender` 处理的是文档里直接书写的
`<img>` 标签，两者不重复。

### 2.2 `prism-lang`

为代码块高亮增加语言。`main` 指向从 prismjs 组件生成的 JS 文件，
宿主把 Prism 实例作为参数传入包代码执行，不把 Prism 挂到 `window` 上。

```json
{
  "id": "prism-rust",
  "name": "Rust 语法高亮",
  "version": "1.0.0",
  "type": "prism-lang",
  "main": "prism-rust.js",
  "language": "rust",
  "aliases": ["rs"],
  "requires": ["markup-templating"]
}
```

- `language` 必填，为 Prism 语言 id；
- `aliases` 可选，加载成功后注册 `Prism.languages[alias] = Prism.languages[language]`；
- `requires` 可选，列出需要先加载的组件 id；缺依赖时该包单独失败并给出原因，其它插件不受影响；
- 兼容 prismjs 1.29 的 `(function (Prism) { … }(Prism))` 与直接赋值 `Prism.languages.x = {…}` 两种形态；
- 停用该插件只移除它新增的 `Prism.languages` 键，内置语言与其它包不受影响。

### 2.3 `css-theme`

替换阅读区配色。`main` 指向 CSS 文件，装载为 `<style data-pkg-theme="<id>">` 追加到文档头部，
停用或切换即移除。建议同时填写 `scheme`（`light` / `dark`），供商店展示与筛选。

```json
{ "id": "my-theme", "name": "我的配色", "version": "1.0.0", "type": "css-theme", "main": "theme.css", "scheme": "dark" }
```

样式作用域由加载器统一前缀化：

- 顶层选择器统一加 `.markdown-body` 前缀；已以 `.markdown-body` 开头的原样保留；
- `:root` / `html` / `body` 改写为 `.markdown-body`，不改变应用级 CSS 变量，不影响顶栏与侧栏；
- `@media` / `@supports` / `@layer` / `@container` 内部递归前缀化；`@keyframes` / `@font-face` 内部不前缀；
- 同一时刻只启用一个主题包，启用新主题自动停用旧的；空值表示应用默认配色。

配色变更落在 `.markdown-body` 上（`--text`、`--code-bg` 一类变量），
主题生效范围是正文与代码块。

### 2.4 `locale-pack`

增加一门界面语言（1.0.7 起）。

```json
{
  "id": "locale-pack-ko",
  "name": "한국어 로케일 팩",
  "version": "1.0.0",
  "type": "locale-pack",
  "main": "ko.js",
  "locale": "ko",
  "localeName": "한국어"
}
```

```js
// ko.js：扁平文案表，也接受嵌套对象
module.exports = {
  "app.name": "지민 문서 리더",
  "settings.title": "설정"
};
```

- `locale` 必填，语言 id 形状为 `^[a-z]{2,3}(-[A-Za-z0-9]{2,8})?`，例如 `ko`、`pt-BR`；
- `locale` 不得占用内置三语 `zh-CN` / `zh-TW` / `en`；`ja` 自 1.0.8 起由语言包插件提供，可以占用；
- key 必须与应用的文案键对齐：对齐不上的 key 被丢弃，一个都对不上则整包加载失败；
- 缺失的 key 显示英文（不是回落到中文），商店会记录缺失数量；
- 启用后该语言自动出现在「设置 → 语言」下拉中；停用或卸载后若界面正停在该语言，回落到英文；
- 多个语言包提供同一语言时，先加载者生效。

---

## 3. API 参考

### 3.1 宿主命名空间 `zimin`

插件入口以 `(module, exports, zimin)` 三个形参执行（CJS），或以 `export default` 返回函数（ESM）。
`zimin` 是冻结对象，对其赋值不会生效，也不抛错。

| 成员 | 类型 | 说明 |
|---|---|---|
| `zimin.apiVersion` | number | 当前值 `2`（1.0.9 起）。插件在 `plugin.json` 用 `minApiVersion` 声明所需最低版本，宿主版本更高时忽略该项声明；`minApiVersion: 1` 的旧插件照常加载 |
| `zimin.invoke` | function | `invoke(command, args?): Promise<unknown>`，受白名单约束，见 3.2 |
| `zimin.doc` | getter | 当前打开文档的只读快照（见 2.1.1 的「文档元信息」）；**每次读取现取**，未打开文档时返回 `null` |

### 3.2 `zimin.invoke` 白名单

白名单当前只有一条命令：

| 命令 | 参数 | 返回值 | 约束 |
|---|---|---|---|
| `plugin_write_export` | `{ filename: string, bytes: number[], abs_path?: string }` | 实际写入的绝对路径 | 单次上限 64 MB；`abs_path` 必须为绝对路径、不含 `..`、父目录须已存在；未给 `abs_path` 时写入宿主导出目录，安卓上同名文件自动追加序号，不覆盖已有文件 |

白名单之外的命令立即被拒绝，错误信息附带完整白名单，便于自查。

`plugin_write_export` 的用途是让插件把自行生成的字节落盘（例如转换为其它格式后的文件），
宿主只负责写文件。

```js
// 同步文本写入示例：插件负责生成字节，宿主负责落盘
function utf8Bytes(text) {
  var out = [];
  for (var i = 0; i < text.length; i++) {
    var c = text.codePointAt(i);
    if (c > 0xffff) i++;
    if (c < 0x80) out.push(c);
    else if (c < 0x800) out.push(0xc0 | (c >> 6), 0x80 | (c & 0x3f));
    else if (c < 0x10000) out.push(0xe0 | (c >> 12), 0x80 | ((c >> 6) & 0x3f), 0x80 | (c & 0x3f));
    else out.push(0xf0 | (c >> 18), 0x80 | ((c >> 12) & 0x3f), 0x80 | ((c >> 6) & 0x3f), 0x80 | (c & 0x3f));
  }
  return out;
}

zimin.invoke('plugin_write_export', {
  filename: 'export.txt',
  bytes: utf8Bytes('hello')
}).then(function (absPath) {
  console.log('已写入', absPath);
}).catch(function (err) {
  console.error('写入失败', err);
});
```

### 3.3 执行与导出约定

- 入口代码在 WebView 中执行，与主界面同源同上下文（见 §6）；
- Node.js 内置模块（`fs` / `path` / `process` 等）不可用；
- 单次写入上限 64 MB，超出即被拒绝；
- 插件可在运行时通过 `console` 输出日志，日志进入 WebView 调试控制台（见 §7）。

---

## 4. L2 声明式扩展

L2a 允许在 `plugin.json` 中声明热键，无需编写代码。仅 `renderer` 类型插件适用。

```json
{
  "id": "my-renderer",
  "type": "renderer",
  "main": "index.js",
  "l2": [
    { "type": "keymap", "title": "放大字号", "hotkey": "Mod-Alt-=", "action": "zoomIn" },
    { "type": "keymap", "title": "恢复字号", "hotkey": "Mod-Alt-0", "action": "zoomReset" }
  ]
}
```

规则：

- `type` 目前仅支持 `keymap`；`hotkey` 与 `action` 必须为字符串，否则该条被忽略，不影响插件加载；
- `action` 必须是下表列出的内置命令名；拼写错误时该热键不触发任何动作；
- `title` 缺省时显示为 `<id>: <action>`；
- 热键支持 `Mod` / `Shift` / `Alt` 修饰，顺序固定为 `Mod-Shift-Alt-<键>`；`Mod--` 表示减号键；
- 停用或卸载插件时其命令一并注销，热键不残留。

可映射的 13 个内置命令：

| `action` | 功能 |
|---|---|
| `zoomIn` | 放大字号 |
| `zoomOut` | 缩小字号 |
| `zoomReset` | 恢复默认字号 |
| `imageReport` | 图片检查报告 |
| `toggleMultiSelect` | 切换多选模式 |
| `saveAs` | 另存为 |
| `toggleEdit` | 切换编辑模式 |
| `printDoc` | 打印文档 |
| `toggleSidebar` | 切换侧栏 |
| `focusSearch` | 聚焦搜索 |
| `copyRich` | 复制为富文本 |
| `find` | 查找 |
| `replace` | 替换 |

系统与编辑器保留键不可绑定：`Mod-C` / `Mod-V` / `Mod-X` / `Mod-A` / `Mod-Z` / `Mod-Y` / `Mod-S`、
`Tab`、`Escape`、`F5`、`F11`、`F12`。

---

## 5. manifest 字段全表

### 5.1 `plugin.json` 加载校验字段

| 字段 | 类型 | 必须 | 说明 |
|---|---|---|---|
| `id` | string | 是 | 插件唯一标识（npm 包名形态） |
| `name` | string | 是 | 显示名（清单条目的同名元数据优先） |
| `version` | string | 是 | 语义化版本 |
| `main` | string | 是 | 入口文件，相对插件目录；`renderer` / `prism-lang` / `locale-pack` 为 JS，`css-theme` 为 CSS。不得写绝对路径 |
| `description` | string | 否 | 描述（清单条目的同名元数据优先） |
| `badge` | string | 否 | `ai-reviewed` / `unreviewed` / `verified-pack`；由维护方在清单中填写，第三方插件保留默认值即可 |
| `minApiVersion` | number | 否 | 要求的最低插件 API 版本；宿主不满足时拒绝加载并提示升级 |
| `l2` | array | 否 | L2a 声明式扩展，见 §4 |
| `type` | string | 否 | `renderer`（缺省值）/ `prism-lang` / `css-theme` / `locale-pack` |
| `language` | string | `prism-lang` 必填 | Prism 语言 id，如 `rust` |
| `aliases` | string[] | 否 | 语言别名，如 `["rs"]` |
| `requires` | string[] | 否 | 需先加载的 Prism 组件 id，如 `["markup-templating"]` |
| `scheme` | string | 否 | `css-theme` 建议值：`light` / `dark`，仅商店展示用 |
| `generated` | object | 否 | 由上游生成包使用，形如 `{ source, version, path }`，用于溯源与重生成 |

### 5.2 多语言字段

| 字段 | 类型 | 说明 |
|---|---|---|
| `nameEn` / `nameJa` / `nameZhTW` | string | 插件名的多语言版本，由作者填写 |
| `descriptionEn` / `descriptionJa` / `descriptionZhTW` | string | 描述的多语言版本 |

取值顺序：简体中文界面直接使用 `name` / `description`；`en` / `ja` / `zh-TW` 界面先取作者填写的
对应字段，缺失时使用构建期译文并标注「机翻」，再缺失则回落原文。由语言包插件引入的其它语言
没有对应字段，一律回落英文。

### 5.3 `locale-pack` 专有字段

| 字段 | 类型 | 必须 | 说明 |
|---|---|---|---|
| `locale` | string | 是 | 语言 id（`ko` / `pt-BR` …），不得占用 `zh-CN` / `zh-TW` / `en` |
| `localeName` | string | 否 | 语言自称（`한국어` / `Français`），用于语言下拉框与商店类型标签；缺失时显示 `locale` |

### 5.4 展示与来源字段

以下字段不参与加载校验，但会写入商店清单并影响卡片与详情展示：

| 字段 | 类型 | 说明 |
|---|---|---|
| `author` | string | 作者署名 |
| `homepage` | string | 作者主页 |
| `license` | string | SPDX 许可证标识 |
| `repository` | string | 源码地址；GPL 类许可证要求对外可见源码时必填 |
| `usage` | string | 用法说明，纯文本，可多行 |
| `example` | string | 示例代码片段，纯文本，按原样展示，不解析、不执行 |
| `css` | string | 需要一并注入的 CSS 文件，相对插件目录 |
| `category` | string | `renderer` 专有：商店分类，由维护方在清单中维护 |
| `conflicts` | string[] | `renderer` 专有：功能冲突标识，由维护方在清单中维护 |

---

## 6. 权限与限制

### 6.1 权限声明是知情同意，不是沙箱

现行机制对插件作者与用户只起告知与同意作用，不提供技术隔离。

| 层面 | 实际做法 | 边界 |
|---|---|---|
| 清单哈希 | 市场安装必须带 SHA-256，安装前校验，不匹配即拒绝 | 只保证拿到的是清单登记的那一个包，不判断包本身是否可信 |
| 安装提示 | 未审核条目每次安装都弹确认框（来源、周下载量、未经审核、风险自担） | 用户点击「继续」即视为知情 |
| 审核分级 | `ai-reviewed` / `verified-pack` / `unreviewed` 三档，影响排序与提示 | 审核是发布前的检查，运行期不再复验 |
| 本地导入 | 用户自选 zip / tgz，允许无哈希，标记为未审核 | 完全由用户自担 |
| 执行隔离 | 无 | 插件与主界面同源同上下文执行 |

插件代码与主界面在同一执行上下文中运行，可访问 `window` / `document`，
`zimin.invoke` 的白名单只约束经它发出的调用，不构成隔离。
插件在技术上可以绕过白名单直接调用底层接口，宿主不对此做运行期拦截。

因此插件作者不得在文档或商店描述中声明插件「被沙箱限制」「无法访问文件」；
用户在安装提示中看到的应当是真实风险，而不是安全承诺。

### 6.2 内容安全策略对网络的限制

1.0.8 起应用声明了内容安全策略（Content Security Policy）。其中：

| 指令 | 当前取值要点 | 对插件的影响 |
|---|---|---|
| `connect-src` | `'self'`、`ipc:` 与本地协议，不含任意 `http(s)` 来源与通配 | `fetch` / `XMLHttpRequest` / `WebSocket` 访问外部地址被浏览器拒绝 |
| `script-src` | 含 `'self'`、`blob:` 与 `'unsafe-eval'` | 插件以字符串代码形式执行依赖 `'unsafe-eval'`，该值保留 |
| `img-src` / `media-src` | `'self'`、`data:`、`blob:` 与本地资源协议 | 文档图片不受影响 |
| `frame-src` | `'self'` | 不能嵌入外部页面实现联网 |

据此，插件**不能**通过网络获取远程资源。需要外部数据时，改为把数据随插件包一并分发。

网络受限不影响：读取本地文件、拉取插件商店清单与安装插件包、导出 PDF 等宿主功能，
它们由宿主自身完成，不经过插件发起请求。

### 6.3 不支持的用途

当前 API 不支持以下用途，实现这些功能会被审核拒绝：

| 用途 | 现状 |
|---|---|
| 读写任意文件 | 无文件系统 API；仅 `plugin_write_export` 可写单个文件到导出目录或指定目录 |
| 访问剪贴板 | 无剪贴板 API |
| 注入自定义界面 | 无界面注入 API；`css-theme` 仅能给 `.markdown-body` 前缀的样式 |
| 发起外部网络请求 | 内容安全策略限制，见 6.2 |
| 调用宿主内部命令 | `zimin.invoke` 白名单之外的命令立即被拒绝 |
| 修改其它插件 | 无跨插件接口 |
| 代码中调用 Tauri 内部接口 | 禁止：调用 `__TAURI_INTERNALS__` 一律拒绝收录，见 §8 |

### 6.4 安全底线

- 不得收集、上传用户文档内容；
- 不得读取或修改用户数据目录以外的文件；
- 不得动态下载并执行代码（内容安全策略与审核标准均禁止）；
- 许可证为 GPL 类时，源码必须可公开获取，并在 `repository` 中给出地址。

---

## 7. 调试与工具

### 7.1 加载本地插件

1. 把插件目录内的文件打成 zip，`plugin.json` 位于压缩包根层级；
2. 打开「插件商店」→「从本地导入」→ 选择该 zip；
3. 导入即安装到插件目录并立即生效，无需重启；重复导入同一 zip 会覆盖旧版本；
4. 停止调试时在商店中停用或卸载该条目。

### 7.2 查看错误

加载失败按类型记录失败原因，并在商店对应条目上显示「加载失败：<原因>」。
定位顺序：

| 现象 | 常见原因 | 处理 |
|---|---|---|
| 商店显示「损坏的插件」 | `plugin.json` 不是合法 JSON | 用 JSON 校验器检查，注意结尾逗号与引号 |
| 条目显示「不支持的类型：X」 | `type` 拼写错误 | 改为 `renderer` / `prism-lang` / `css-theme` / `locale-pack` |
| 加载被拒并提示入口未导出函数 | `main` 指向的文件没有导出函数 | 检查导出形态，见 1.3 |
| 渲染无变化、无报错 | 规则插入位置或判定条件不成立 | 打开 WebView 控制台，确认规则被调用 |
| `prism-lang` 条目显示加载失败 | `requires` 引用的组件不存在 | 补全依赖或改用自包含组件 |
| `locale-pack` 加载失败 | key 与应用文案完全无法对齐 | 对照应用内截图的文案键重写 |
| 重新导入后行为未变 | 应用仍在使用旧目录 | 卸载后重新导入，或确认导入的是新 zip |

单个插件加载失败不影响其它插件，也不阻断主渲染。
启用插件的成功与失败计数可在插件系统的应用结果中读到（`loaded` / `total` / `failed`）。

### 7.3 查看运行时日志

插件运行期日志通过 `console` 输出。桌面端在应用窗口上使用开发者工具查看，
日志不作持久化，重启后清空。

### 7.4 自检清单

先跑一遍静态校验，本节能自动判定的项由脚本覆盖：

```
node tools/check-plugin.mjs <插件目录>
```

- [ ] `plugin.json` 能被 JSON 解析，`id` / `name` / `version` / `main` 齐全；
- [ ] `main` 为相对路径，且文件在 zip 内存在；
- [ ] 入口导出函数（renderer）或文案对象（locale-pack）；
- [ ] 未使用 Node.js 内置模块；
- [ ] 未发起任何外部网络请求；
- [ ] 未调用 `__TAURI_INTERNALS__` 或其它宿主内部接口；
- [ ] `plugin.json` 与 `index.js` 位于 zip 根层级；
- [ ] `name` 与 `description` 已填写，`nameEn` 与 `descriptionEn` 已填写；
- [ ] 已在桌面端与安卓端各导入一次，渲染结果一致。

### 7.5 脚手架与静态校验

插件目录结构与加载校验规则分散在本文多个小节，两个脚本把这些规则固化下来。
两者都在应用源码仓运行，只依赖 Node.js（18 及以上），无需安装额外依赖。

#### 7.5.1 生成骨架 `tools/new-plugin.mjs`

```
node tools/new-plugin.mjs <插件id> [--type renderer|prism-lang|css-theme|locale-pack|exporter]
                          [--out 父目录] [--force]
```

生成 `<插件id>/` 目录：

| 文件 | 内容 |
|---|---|
| `plugin.json` | `id` / `version` / `type` / `main` / `minApiVersion: 1` 已填好，四语字段为 `TODO:` 占位 |
| 入口文件 | `renderer` / `prism-lang` / `locale-pack` 为 `index.js`；`css-theme` 为 `theme.css`，`main` 指向 CSS |
| `README.md` | 改动点、本地调试步骤、投稿流程 |

- `renderer` 模板已实现 `==文字==` → `<mark>文字</mark>`，导入即生效；
- 其余类型给出可加载的最小实现：`prism-lang` 注册一门极简语言，`locale-pack` 以三个内置 key 起头，
  `css-theme` 给一份深色配色；按文件内注释替换为真实实现；
- `exporter` 类型尚未在宿主落地，只生成目录骨架与说明；
- 生成结束会打印下一步：改哪个文件、如何自检、如何打包与投稿。

四语字段（`nameEn` / `nameJa` / `nameZhTW` 与 `descriptionEn` / `descriptionJa` / `descriptionZhTW`）
是投稿必填项，`TODO:` 占位必须替换；`plugin.json` 与入口文件必须位于 zip 根层级。

#### 7.5.2 静态校验 `tools/check-plugin.mjs`

```
node tools/check-plugin.mjs <插件目录 | plugin.json 路径> [--api-version N] [--json] [--strict]
```

| # | 检查 | 级别 |
|---|---|---|
| 1 | `plugin.json` 存在且可解析，语法错误给出行号与列号 | 错误 |
| 2 | 必填字段 `id` / `name` / `version` / `main` | 错误 |
| 3 | `id` 为 npm 包名形态，不含 `..`、冒号或路径分隔符前缀 | 错误 |
| 4 | `version` 为语义化版本 | 错误 |
| 5 | `type` 为受支持类型（大小写与前后空格不敏感）；缺失时告警并按 `renderer` 处理 | 错误 |
| 6 | `main` 为相对路径、不含 `..`、指向的文件存在；`css-theme` 的 `main` 指向 CSS | 错误 |
| 7 | `css` 字段声明的文件存在 | 错误 |
| 8 | `minApiVersion` 为数字且不大于当前 apiVersion | 错误 |
| 9 | 四语字段缺失、或仍是 `TODO:` 占位 | 告警 |
| 10 | 源码出现 `__TAURI_INTERNALS__` / `document.cookie` / `fetch(` | 高危 |
| 11 | 源码出现 `XMLHttpRequest` / `WebSocket` / `eval(` / `new Function(` / `child_process` / Node 内置模块引用 | 告警 |
| 12 | `prism-lang` 的 `language`；`locale-pack` 的 `locale` 形态与内置语言占用 | 错误 |
| 13 | 入口未见导出语句（`renderer` / `prism-lang` / `locale-pack`） | 告警 |

扫描前剥离注释：注释里出现的 `fetch` 一类字样不计为命中。

| 退出码 | 含义 |
|---|---|
| 0 | 通过：没有错误与高危，告警不影响结果 |
| 1 | 有错误或高危 |
| 2 | 参数或环境问题，例如目录不存在 |

- `--strict`：告警同样计为未通过，适合投稿前最后一次自检；
- `--json`：输出 `{ ok, target, apiVersion, apiVersionSource, counts, items }`，便于接入持续集成；
- 当前 apiVersion 默认从 `src/core/pluginLoader.ts` 读取，`--api-version N` 可覆盖。

校验对象是插件目录，不含压缩包结构：zip 内是否多一层目录、哈希是否与清单一致，
仍需打包后人工确认。

---

## 8. 投稿流程

### 8.1 通道

| 通道 | 适用 | 做法 | 审核状态 |
|---|---|---|---|
| npm 自动收录 | 已发布到 npm 的 markdown-it 生态包 | 周下载量达到阈值后由收录脚本并入清单 | `unreviewed` |
| 提交审核 | 作者自研的渲染插件、语法高亮包、主题、语言包 | 向发布仓库提交拉取请求，附插件包与说明 | `ai-reviewed` 或 `verified-pack` |

### 8.2 三条共同要求

1. 包内必须包含 `plugin.json`（或可合成该文件的 `package.json`），且 `main` 指向真实存在的入口；
2. 清单条目必须带完整 64 位 SHA-256，缺失时市场安装会被客户端拒绝；
3. 收录不删除既有条目，下架由维护方人工执行。

### 8.3 提交流程

1. 运行 `node tools/check-plugin.mjs <插件目录>` 自检（见 7.5.2），通过后再打包；
2. 在发布仓库 `plugins/packs/` 中放入插件包，文件名形如 `<id>-<version>-<sha8>.zip`，`sha8` 为 SHA-256 前 8 位；
3. 在 `plugins/manifest.json` 的 `plugins` 数组中追加条目，填写 `id` / `name` / `version` / `type` / `description` / `author` / `license` / `sha256` / `download` / `sizeKb` 等字段；
4. 提交拉取请求，说明插件用途、支持的插件类型、许可证与源码地址；
5. 维护方审核后合并。

清单结构、收录标准、版本规则与常见拒绝原因见 [插件商店清单规则](PLUGIN_STORE.md)，
审核口径见 [插件审核报告](PLUGIN_REVIEW.md)，镜像配置见 [镜像规则](PLUGIN_MIRROR.md)。

---

## 9. 变更日志

| 版本 | 变更 | 应用版本 |
|---|---|---|
| apiVersion 1 | 初版：L1 加载器、L2a keymap、`minApiVersion` 校验 | 0.9.9 |
| apiVersion 1（修订） | L2a 执行内置命令；热键支持 `Alt` 与 `Mod--`；市场安装强制 SHA-256 | 0.9.9-r3 |
| apiVersion 1（修订） | `plugin.json` 增加 `type`（renderer / prism-lang / css-theme）与 `language` / `aliases` / `requires` / `scheme` / `generated`；`badge` 增加 `verified-pack`；主题包互斥 | 0.9.91 |
| apiVersion 1（修订） | 清单增加 `reviewed` / `legacyBadge` / `weeklyDownloads` / `scannedAt`；自动收录条目由 `community` 改判 `unreviewed`；收录阈值 5,000/周 | 0.9.92 |
| apiVersion 1（修订） | 新增 `type: "locale-pack"`（`locale` / `localeName`）；增加 `nameEn` / `nameJa` / `nameZhTW` / `descriptionEn` / `descriptionJa` / `descriptionZhTW`；构建期机翻并标注「机翻」 | 1.0.7 |
| apiVersion 1（修订） | 文档重写为开发教程：五分钟上手（可运行示例与实测输出）、四种类型的写法与加载语义、`zimin` 与白名单、L2 十三条内置命令、字段全表、权限与内容安全策略限制、调试与投稿流程。**无接口变更** | 1.0.8 |
| **apiVersion 2** | `renderer` 新增 `blocks`（自定义代码块渲染器）与 `afterRender`（渲染后钩子）；新增只读文档快照 `zimin.doc`；钩子单次执行 500ms 超时保护、同名 block 先加载先得。**向后兼容**：`minApiVersion: 1` 的旧插件照常加载 | 1.0.9 |
| apiVersion 2（文档修订） | 补齐钩子的返回值与失败处理、块名匹配与优先级、超时守卫的覆盖边界（只覆盖循环、ESM 入口无守卫）、输出消毒口径、`afterRender` 在分段渲染下逐片调用；新增 §2.1.2 完整示例与 §7.5 脚手架 / 静态校验工具。**无接口变更** | 1.0.9 |

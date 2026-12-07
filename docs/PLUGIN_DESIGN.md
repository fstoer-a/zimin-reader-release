# 插件系统设计（历史占位 → 当前实现）

> 本文最初是 0.4.0 的占位设计，**已不代表当前实现**。当前契约以 `PLUGIN_API.md` 为准。
> 保留本文仅用于追溯“为什么先留缝”。

## 当前状态（1.0.7）

| 级别 | 内容 | 状态 |
|---|---|---|
| L1 | markdown-it 插件加载（CJS/ESM，清单 + SHA-256） | 已交付 |
| L2a | `plugin.json` 的 `l2[]` keymap → 命令注册（`plugin.<id>.<action>`） | 已交付；action 映射内置 `app.<action>` |
| L2b | 编辑器扩展 bundle + import map | 基建已交付，生态未起 |
| L3 | 改 UI/流程的深度插件 | 不做（无兼容层） |

扩展类型（`type` 字段，1.0.7 起共四种）：

| type | 交付版本 | 作用 |
|---|---|---|
| `renderer` | 0.9.9 | 扩展 Markdown 渲染 |
| `prism-lang` | 0.9.91 | 增加代码块高亮语言 |
| `css-theme` | 0.9.91 | 替换阅读区配色 |
| `locale-pack` | 1.0.7 | 增加界面语言 |

## 实现落点

- 加载器：`src/core/pluginLoader.ts`（动态执行唯一入口，≤300 行）
- 渲染重建：`src/core/markdown.ts` 的 `applyActivePlugins`（保留 KaTeX/Mermaid）
- 类型分发：`src/composables/usePluginSystem.ts` 的 `applyInstalledPlugins`（按 `type` 分到四条链路）
- Prism 语言包：`src/core/prismPacks.ts`；CSS 主题包：`src/core/themePacks.ts`
- 界面语言包：`src/core/localePacks.ts`；商店条目多语言：`src/core/pluginI18n.ts`
- 商店与启停：`src/composables/usePluginSystem.ts`
- 安装/解包/归一化：`src-tauri/src/commands/media.rs`
- 插件唯一开放的系统命令：`src-tauri/src/commands/plugin_export.rs`（`plugin_write_export`）
- 契约与变更日志：`docs/PLUGIN_API.md`；权限边界证据：`docs/VERIFY_APP_COMMAND_ACL.md`

## 安全边界（务必如实理解）

`pluginLoader` 只是**执行边界**，不是安全沙箱：插件 JS 与页面同上下文，可以访问 `window/document`、发网络请求。
约束手段是：清单哈希、安装前风险提示、AI 审核、失败隔离；不要宣称“插件无法越界”。

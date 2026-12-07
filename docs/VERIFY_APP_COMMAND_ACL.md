# 验证：能否用 ACL 约束插件调用应用命令

> 写于 2026-12-07。结论：**不可行**。本文记录源码级证据，避免以后重复调研。
> 相关：`docs/DESIGN_PLUGIN_PERMISSIONS.md`（权限模型设计）。

## 1. 要解决的问题

插件在 `new Function('module','exports','zimin', code)` 中执行（`src/core/pluginLoader.ts:82-86`），
与主应用**同源**。插件可直接写：

```js
window.__TAURI_INTERNALS__.invoke('read_file_content', { path: 'C:/Users/x/.ssh/id_rsa' })
```

这绕过了 `PLUGIN_COMMANDS` 白名单（该白名单只约束 `zimin.invoke`，见 `pluginLoader.ts:27-40`）。

**原假设**：给应用命令加 ACL 权限，让非授权调用被拒。

## 2. 结论

| 问题 | 结论 |
|---|---|
| Tauri 2 支持给应用自有命令定义权限吗 | **支持**（`src-tauri/permissions/*.toml` + capability 引用） |
| ACL 能区分「主应用调用」与「插件调用」吗 | **不能** |
| 加了 ACL 后应用还能正常工作吗 | **不能**（除非给全部命令授权，等于没做） |

## 3. 证据一：ACL 的判定维度里没有「调用方」

`tauri-2.12.5/src/ipc/authority.rs`：

```rust
fn resolve_access(
    &self,
    command: &str,
    window: &str,
    webview: &str,
    origin: &Origin,
) -> Option<Vec<ResolvedCommand>> {
    if self.is_denied(command, origin) { None } else {
        self.allowed_commands.get(command).and_then(|resolved| {
            let resolved_cmds = resolved.iter().filter(|cmd| {
                origin.matches(&cmd.context)
                    && (cmd.webviews.iter().any(|w| w.matches(webview))
                        || cmd.windows.iter().any(|w| w.matches(window)))
            })
```

判定依据只有四个：**命令名 / window label / webview label / origin**。

而 `Origin` 只有两种：

```rust
pub enum Origin {
    Local,                      // 本地应用
    Remote { url: Url },        // 远程页面
}
```

插件通过 `new Function` 与同源 blob `import()` 执行，**与主应用处于同一 window、同一 webview、同一 `Origin::Local`**。
ACL 结构里**根本不存在「调用方身份」这个字段**，因此无从区分。

## 4. 证据二：app ACL 是全局开关

`tauri-2.12.5/src/webview/mod.rs`：

```rust
// custom commands, when the app defined its ACL manifest,
// or when the request comes from a non-local (remote) origin.
if (plugin_command.is_some() || has_app_acl_manifest || !is_local)
    && request.cmd != FETCH_CHANNEL_DATA_COMMAND
    && invoke.acl.is_none()
{ /* 拒绝 */ }
```

`has_app_acl_manifest` 为真意味着「应用定义了任意一条 ACL 权限」。一旦为真：

- 全部应用命令都要有对应 grant，**漏一条就拒绝**；
- 本项目 `src-tauri/src/lib.rs:17-84` 注册了 **66 条命令**，逐条授权的工作量与出错面都极大；
- 若为了不破坏功能而**全部授权**，则对插件**零约束**。

**要么没用，要么锁死应用。**

## 5. 附带发现：更严重的绕过路径

`src-tauri/tauri.conf.json`：

```json
"security": { "csp": null, "assetProtocol": { "enable": true, "scope": ["**"] } }
```

`scope: ["**"]` 让**任意 JS** 用 `convertFileSrc(path)` + `fetch()` **不经任何 IPC 命令**读取任意文件。
这条路径比 `invoke` 绕过更隐蔽，且与权限模型无关——**即使做了 ACL 也堵不住它**。

## 6. 可行替代方案对比

| 方案 | 机制成立 | 防恶意 | 工时 | 评价 |
|---|---|---|---|---|
| **ACL（本次验证的对象）** | ❌ | — | — | 不可行 |
| 收紧 `assetProtocol.scope` + CSP | ✅ | 部分 | ~1 人日 | **优先做**，属配置失误修正 |
| D5 Rust 侧授权路径集合 | ✅ | ✅ | 4–5 人日 | 读取类命令只放行用户经 dialog/拖放/树扫描产生的路径 |
| Worker 隔离 | ✅ | ✅ | 12–18 人日 | 需 `md.render` 异步化 + 8 处消费点改造 |
| 独立 webview | ✅ | ✅ | 15–25 人日 | 机制成立（`webviews.matches`），但要多养一套渲染栈、每次渲染搬 1–2MB HTML |
| 冻结 `__TAURI_INTERNALS__` | ❌ | 仅防呆 | 低 | 同源代码可用 `Function('return this')()` 拿回全局 |
| IPC 令牌 | ❌ | 伪安全 | — | 不推荐 |

**为什么独立 webview 不如 Worker**：两者防住的东西几乎相同，但独立 webview 成本更高、收益不增。

## 7. 采用路径（用户 2026-12-07 决定）

1. **先做**：收紧 `assetProtocol.scope` + 加 CSP `connect-src`（约 1 天）；
2. **再做**：D5 路径白名单（4–5 天）；
3. **暂不做**：Worker / 独立 webview 隔离——**只在真正开放 `net.fetch` 权限时才启动**。

理由：当前插件唯一能触及的系统能力是导出（Rust 侧已有 64MB / 路径 / basename 校验），
在未开放网络的前提下，隔离的成本远高于收益。

## 8. 复现方式

若要自行验证结论二（app ACL 是全局开关）：

1. 在 `src-tauri/permissions/` 新建一个 `.toml`，只给 `read_file_content` 定义 permission；
2. 在 `src-tauri/capabilities/default.json` 里引用它；
3. `cargo build` 后启动，观察日志：应看到其余 **65 条**命令报 `not allowed by ACL`。

> 本文结论由源码唯一确定，未做运行时验证；上述三步可用于实证。

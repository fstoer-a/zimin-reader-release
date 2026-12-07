# 插件市场镜像配置

> 适用版本：v1.0.7 ｜ 更新：2026-12-07
> 旧版（0.4 时代）的 `config.json` + 源码仓 raw 地址已废弃。

## 清单来源（后端拉取）

插件清单由 Rust 后端用 reqwest 拉取（绕开 WebView 网络限制）。每个地址的请求上限为 6 秒，
按镜像档位并发竞速，先成功者胜出；全部失败时回退到本地缓存，并标注「缓存」与缓存时间。

| 档位 | 候选地址 |
|---|---|
| `cn`（默认） | jsDelivr → ghproxy → GitHub raw |
| `official` | GitHub raw → ghproxy |
| 自定义 URL | `<镜像>/manifest.json`（**必须 https**；本机 `localhost` 调试例外） |

具体地址：

1. `https://cdn.jsdelivr.net/gh/fstoer-a/zimin-reader-release@main/plugins/manifest.json`
2. `https://ghproxy.net/https://raw.githubusercontent.com/fstoer-a/zimin-reader-release/main/plugins/manifest.json`
3. `https://raw.githubusercontent.com/fstoer-a/zimin-reader-release/main/plugins/manifest.json`

所有地址都指向公开仓 `zimin-reader-release` 的 `main` 分支，源码仓不参与运行期分发。

## 自定义镜像

设置 → 插件商店 → 镜像 → 自定义，填入 `https://镜像前缀`。
后端会请求 `<前缀>/manifest.json`；清单内的 `download` 字段决定插件包地址。

## 安全约束

1. **市场安装必须带 SHA-256**：安装时按清单条目的 `review.sha256`（旧格式）或 `sha256`（现行）校验，缺失或校验不匹配即拒绝安装。
2. 本地导入（用户自选 zip/tgz）豁免哈希，但标记为 `unreviewed`。
3. 镜像只影响“从哪里取”，不改变校验；篡改清单会让包哈希对不上而拒绝安装。
4. 自定义镜像只接受 https（localhost 调试例外），避免明文链路上被替换清单。

## 常见问题

- 清单加载失败：先切“官方优先”，再检查自定义地址是否可访问 `/manifest.json`。
- 插件装完不生效：确认 `plugin.json` 有 `main`、插件已启用；重启应用后仍生效（启动加载已修）。

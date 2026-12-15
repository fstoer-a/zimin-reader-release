# scripts/

插件商店清单的同步脚本。供 `.github/workflows/plugin-store-sync.yml` 调用，也可在本地直接运行。
运行环境：Python 3.12，仅依赖标准库。

| 文件 | 作用 |
|---|---|
| `store_sync.py` | 同步编排：扫描 → 打包 → 校验 → 闸门 → 摘要；输出 `changed` 供 workflow 决定是否开 PR |
| `scan_market.py` | 社区插件收录：拉 npm 候选池、按周下载量阈值筛选、并集合并进清单；支持下架名单与「无实质变化不写盘」 |
| `pack_sync.py` | 从固定版本的 prismjs 生成语法高亮语言包与主题包，写入 `plugins/packs/` 与清单；`--verify` 只校验不联网 |

`scan_market.py`、`pack_sync.py` 与源码仓库 `tools/` 的对应脚本功能一致，是公开仓库内的可审计副本；
修改时需与源码仓库同步。`store_sync.py` 只存在于本仓库。

## 用法

```bash
# 完整同步（扫描 + 生成包 + 校验 + 摘要）
python scripts/store_sync.py

# 只读运行：不写清单、不生成包、不提交
python scripts/store_sync.py --dry-run

# 摘要写到文件（workflow 用作 PR 正文）
python scripts/store_sync.py --summary-out /tmp/plugin-store-sync.md

# 离线复现：用本地结果集代替 npm 搜索
python scripts/store_sync.py --results fixture.json
```

`store_sync.py` 常用参数：

| 参数 | 默认 | 说明 |
|---|---|---|
| `--dry-run` | 关 | 只读扫描并校验，不写任何文件 |
| `--summary-out PATH` | 空 | 把 Markdown 摘要写入该文件 |
| `--min-candidates N` | `100` | 候选池下限；低于该值视为上游异常并失败（`0` = 不检查） |
| `--min-downloads N` | `5000` | 周下载量阈值，转发给 `scan_market.py` |
| `--results PATH` | 空 | 离线结果集，转发给 `scan_market.py`（测试用，不触发候选池下限） |
| `--denylist PATH` | `plugins/denylist.json` | 下架名单 |
| `--manifest` / `--community` / `--packs-dir` / `--url-base` | `plugins/` 下对应路径 | 路径与包下载地址前缀 |

`scan_market.py` 常用参数：

| 参数 | 说明 |
|---|---|
| `--apply` | 并集合并进清单；不带此参数为纯只读 |
| `--skip-no-change` | 只有下载量/时间戳等易变字段变动时不写盘 |
| `--denylist PATH` | 下架名单路径；文件不存在则不下架 |
| `--min-candidates N` | 候选池下限，低于该值失败退出（`0` = 不检查） |
| `--min-downloads N` | 周下载量阈值，默认 5000 |
| `--no-hash` | 跳过 tarball 下载与哈希计算（仅预览，正式收录不要用） |
| `--results PATH` | 离线结果集，替代联网扫描 |

## 下架名单

`plugins/denylist.json` 记录人工下架的条目 id。同步时命中名单的候选会被跳过，
已在清单中的同名条目会被移除，且不会在后续扫描中并回。

```json
{
  "version": 1,
  "entries": [
    { "id": "markdown-it-example", "reason": "包已不可用", "removedAt": "2026-01-01" }
  ]
}
```

`id` 与清单条目一致（如 `@scope/name`）；`reason` / `removedAt` 仅作记录，可省略。

## 安全闸

`store_sync.py` 在提交前检查：

1. 清单中不存在 `hashPending` 或缺少哈希（`sha256` / `review.sha256` 均为空）的条目；
2. `pack_sync.py --verify` 通过（清单哈希与磁盘 zip 一致）；
3. 相对 `HEAD` 没有无故减少条目（仅允许下架名单中的条目被移除）；
4. 个别上游请求失败（`[fail]`，如 npm 下载量接口 429 重试耗尽）不中止同步，但在摘要中明确告警，相关条目下次扫描会重试；
5. 候选池为空或低于下限时失败，不按「无变化」处理。

任一检查失败：退出码非 0，不写提交，摘要中记录失败原因。

## 与 workflow 的约定

- `store_sync.py` 在 `GITHUB_OUTPUT` 写入 `changed=true|false`；
- 摘要写入 `GITHUB_STEP_SUMMARY`（若设置了该环境变量）；
- workflow 仅在 `changed=true` 且非 `dry_run` 时创建分支、提交 `plugins/` 并开 PR；不直接推送 `main`。

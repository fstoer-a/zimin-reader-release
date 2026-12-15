#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""插件商店清单同步编排脚本（GitHub Actions 与本地共用）。

流程
  1. 调 scripts/scan_market.py --apply --skip-no-change 收录社区插件（并集合并，跳过下架名单）；
  2. 调 scripts/pack_sync.py 生成/刷新 prism 语言包与主题包；
  3. 调 scripts/pack_sync.py --verify 校验清单哈希与磁盘 zip 一致；
  4. 闸门：拒绝 hashPending 条目；条目数不得无故减少；候选池低于下限时失败；
  5. 汇总本次变更（新增 / 下架 / 未命中中文名模板 / 包文件变化），写入 Step Summary 与摘要文件；
  6. 无变更时退出码 0 并输出 changed=false，由 workflow 决定是否开 PR。

用法
  python scripts/store_sync.py                         # 扫描 + 生成 + 校验 + 摘要
  python scripts/store_sync.py --dry-run               # 只读扫描，不写任何文件
  python scripts/store_sync.py --summary-out out.md    # 摘要另存为文件（PR 正文用）
  python scripts/store_sync.py --results fixture.json  # 用离线结果集测试（转发给 scan_market.py）
退出码：0 = 成功（无论有无变更）；非 0 = 失败（不提交）。
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLUGINS = os.path.join(ROOT, "plugins")
DEFAULT_MANIFEST = os.path.join(PLUGINS, "manifest.json")
DEFAULT_COMMUNITY = os.path.join(PLUGINS, "community_manifest.json")
DEFAULT_PACKS = os.path.join(PLUGINS, "packs")
DEFAULT_DENYLIST = os.path.join(PLUGINS, "denylist.json")


def default_url_base():
    repo = os.environ.get("GITHUB_REPOSITORY", "fstoer-a/zimin-reader-release")
    return "https://raw.githubusercontent.com/%s/main/plugins/packs" % repo


def norm_id(pid):
    return str(pid).replace("/", "__")


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_denylist(path):
    if not path or not os.path.exists(path):
        return set()
    data = load_json(path)
    items = data.get("entries") if isinstance(data, dict) else data
    if not isinstance(items, list):
        raise ValueError("下架名单 %s 格式错误：需要 entries 数组" % path)
    ids = set()
    for item in items:
        if isinstance(item, str):
            ids.add(norm_id(item))
        elif isinstance(item, dict) and item.get("id"):
            ids.add(norm_id(item["id"]))
    return ids


def run_step(title, cmd):
    """执行子步骤：实时打印输出并收集全部行，返回 (退出码, 输出行列表)。"""
    print("\n=== %s ===" % title, flush=True)
    print("$ " + " ".join(cmd), flush=True)
    env = dict(os.environ)
    env["PYTHONUNBUFFERED"] = "1"
    lines = []
    proc = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding="utf-8", errors="replace", bufsize=1, env=env)
    for line in proc.stdout:
        line = line.rstrip("\r\n")
        lines.append(line)
        print(line, flush=True)
    rc = proc.wait()
    return rc, lines


def git(args, check=True):
    r = subprocess.run(["git"] + args, cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if check and r.returncode != 0:
        raise RuntimeError("git %s 失败：%s" % (" ".join(args), (r.stderr or r.stdout).strip()[:400]))
    return r


def head_manifest(manifest_rel):
    """读 HEAD 里的清单，用于对比本次变更；不在 git 仓库或尚无提交时返回 None。"""
    r = git(["show", "HEAD:%s" % manifest_rel], check=False)
    if r.returncode != 0 or not r.stdout.strip():
        return None
    try:
        return json.loads(r.stdout)
    except ValueError:
        return None


def parse_scan_stats(lines):
    """从 scan_market.py 的输出里提取汇总数字。"""
    stats = {}
    patterns = {
        "candidates": r"候选 (\d+) 个",
        "passed": r"阈值通过\(>=[^)]*\): (\d+)",
        "added": r"新增条目\s*: (\d+)",
        "refreshed": r"刷新下载量条目\s*: (\d+)",
        "denied": r"下架名单跳过\s*: (\d+)",
        "rate_limited": r"429 受限次数\s*: (\d+)",
        "failed": r"失败\(重试耗尽\)\s*: (\d+)",
        "before": r"合并前总条目\s*: (\d+)",
    }
    for line in lines:
        for key, pat in patterns.items():
            if key in stats:
                continue
            m = re.search(pat, line)
            if m:
                stats[key] = int(m.group(1))
    return stats


def build_summary(args, ctx):
    """生成 Markdown 摘要（写入 Step Summary，并作为 PR 正文）。"""
    out = []
    out.append("## 插件商店清单同步摘要")
    out.append("")
    out.append("- 时间（UTC）：%s" % time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime()))
    if os.environ.get("GITHUB_EVENT_NAME"):
        out.append("- 触发方式：`%s`" % os.environ.get("GITHUB_EVENT_NAME"))
    if os.environ.get("GITHUB_RUN_ID"):
        server = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
        out.append("- 运行记录：%s/%s/actions/runs/%s" % (
            server, os.environ.get("GITHUB_REPOSITORY", ""), os.environ.get("GITHUB_RUN_ID")))
    out.append("")

    if ctx.get("error"):
        out.append("### 失败")
        out.append("")
        out.append("```text")
        out.append(str(ctx["error"])[:2000])
        out.append("```")
        out.append("")
        out.append("本次运行未提交任何变更。修复原因后重新触发即可。")
        return "\n".join(out) + "\n"

    stats = ctx.get("stats") or {}
    out.append("### 结果")
    out.append("")
    if args.dry_run:
        out.append("- 模式：dry-run（只读扫描，未写入任何文件）")
    out.append("- 清单条目：%s → %s" % (ctx.get("before_total", "?"), ctx.get("after_total", "?")))
    out.append("- 新增条目：%d；下架条目：%d" % (len(ctx.get("added", [])), len(ctx.get("removed", []))))
    if stats:
        out.append("- 扫描：候选 %s 个；阈值通过 %s 个；刷新下载量 %s 条；下架名单跳过 %s 条；429 受限 %s 次；重试耗尽失败 %s 次" % (
            stats.get("candidates", "?"), stats.get("passed", "?"), stats.get("refreshed", "?"),
            stats.get("denied", "?"), stats.get("rate_limited", "?"), stats.get("failed", "?")))
        if stats.get("failed", 0) > 0:
            out.append("- **注意**：本次有 %s 次上游请求失败（重试耗尽，见 Actions 日志中的 `[fail]` 行），"
                       "相关条目可能未收录或下载量未刷新，下次同步会重试。" % stats["failed"])
    out.append("- 校验：pack_sync --verify 通过；无 hashPending 条目；条目数检查通过")
    if ctx.get("pack_lines"):
        out.append("- 打包：%s" % "；".join(ctx["pack_lines"][-3:]))
    out.append("")

    added = ctx.get("added", [])
    out.append("### 新增条目（%d）" % len(added))
    out.append("")
    if added:
        out.append("| id | 中文名 | 周下载量 | 备注 |")
        out.append("|---|---|---|---|")
        for e in added:
            note = []
            if e.get("nameSource") == "template":
                note.append("未命中中文名模板")
            if e.get("hashPending"):
                note.append("缺少哈希")
            out.append("| `%s` | %s | %s | %s |" % (
                e.get("id", ""), e.get("name", ""), e.get("weeklyDownloads", ""), "；".join(note) or "—"))
    else:
        out.append("无。")
    out.append("")

    removed = ctx.get("removed", [])
    out.append("### 下架条目（%d）" % len(removed))
    out.append("")
    if removed:
        for pid in removed:
            out.append("- `%s`" % pid)
    else:
        out.append("无。")
    out.append("")

    if ctx.get("template_new"):
        out.append("### 需要人工确认")
        out.append("")
        out.append("以下新增条目未命中中文名模板，描述为模板生成，合并前建议补写中文名与说明：")
        out.append("")
        for pid in ctx["template_new"]:
            out.append("- `%s`" % pid)
        out.append("")

    if ctx.get("status_lines"):
        out.append("### 变更文件")
        out.append("")
        out.append("```text")
        out.extend(ctx["status_lines"][:80])
        out.append("```")
        out.append("")

    if not ctx.get("changed"):
        out.append("### 结论")
        out.append("")
        out.append("本次无实质变化，未生成提交，也无需创建拉取请求。")
        out.append("")
        return "\n".join(out) + "\n"

    out.append("### 合并说明")
    out.append("")
    out.append("复核 diff 后合并；合并后应用下次拉取 `plugins/manifest.json` 即生效。")
    out.append("若发现不应收录的条目，从清单移除并把其 id 写入 `plugins/denylist.json`，后续同步不会再并回。")
    out.append("")
    return "\n".join(out) + "\n"


def emit(summary, changed, summary_out):
    print("\n" + summary, flush=True)
    if summary_out:
        d = os.path.dirname(os.path.abspath(summary_out))
        if d:
            os.makedirs(d, exist_ok=True)
        with open(summary_out, "w", encoding="utf-8") as f:
            f.write(summary)
    step = os.environ.get("GITHUB_STEP_SUMMARY")
    if step:
        with open(step, "a", encoding="utf-8") as f:
            f.write(summary + "\n")
    gh_out = os.environ.get("GITHUB_OUTPUT")
    if gh_out:
        with open(gh_out, "a", encoding="utf-8") as f:
            f.write("changed=%s\n" % ("true" if changed else "false"))


def main():
    ap = argparse.ArgumentParser(description="插件商店清单同步编排（扫描 + 打包 + 校验 + 摘要）")
    ap.add_argument("--manifest", default=DEFAULT_MANIFEST)
    ap.add_argument("--community", default=DEFAULT_COMMUNITY)
    ap.add_argument("--packs-dir", default=DEFAULT_PACKS)
    ap.add_argument("--denylist", default=DEFAULT_DENYLIST)
    ap.add_argument("--url-base", default=default_url_base())
    ap.add_argument("--min-downloads", type=int, default=5000)
    ap.add_argument("--min-candidates", type=int, default=100,
                    help="候选池下限（低于该值视为上游异常并失败；0 = 不检查）")
    ap.add_argument("--results", default="", help="离线结果集（转发给 scan_market.py，测试用）")
    ap.add_argument("--dry-run", action="store_true", help="只读扫描：不写清单、不生成包、不提交")
    ap.add_argument("--summary-out", default="", help="摘要写入该文件（PR 正文用）")
    ap.add_argument("--scan-script", default=os.path.join(ROOT, "scripts", "scan_market.py"))
    ap.add_argument("--pack-script", default=os.path.join(ROOT, "scripts", "pack_sync.py"))
    args = ap.parse_args()

    manifest = os.path.abspath(args.manifest)
    community = os.path.abspath(args.community)
    packs_dir = os.path.abspath(args.packs_dir)
    denylist_path = os.path.abspath(args.denylist) if args.denylist else ""
    manifest_rel = os.path.relpath(manifest, ROOT).replace("\\", "/")

    ctx = {"changed": False}

    try:
        if not os.path.isfile(manifest):
            raise RuntimeError("找不到清单：%s" % manifest)

        # 1) 社区收录（--skip-no-change：只刷新下载量/时间戳时不写盘）
        scan_cmd = [sys.executable, args.scan_script,
                    "--manifest", manifest, "--community", community,
                    "--min-downloads", str(args.min_downloads)]
        if denylist_path:
            scan_cmd += ["--denylist", denylist_path]
        if args.results:
            scan_cmd += ["--results", os.path.abspath(args.results)]
        elif args.min_candidates:
            scan_cmd += ["--min-candidates", str(args.min_candidates)]
        if args.dry_run:
            scan_cmd += ["--no-hash"]
        else:
            scan_cmd += ["--apply", "--skip-no-change"]
        rc, scan_lines = run_step("1/4 社区插件收录", scan_cmd)
        ctx["stats"] = parse_scan_stats(scan_lines)
        if rc != 0:
            raise RuntimeError("scan_market.py 退出码 %d（见上方日志）；清单未提交" % rc)
        # 个别请求失败（如 npm 下载量接口 429 重试耗尽）不中止同步：结果可能不完整，
        # 在摘要中明确告警，相关条目下次扫描会重试。脚本级致命错误（退出码非 0）才中止。

        # 2) 生成/刷新 prism 语言包与主题包（幂等）
        pack_cmd = [sys.executable, args.pack_script, "--manifest", manifest,
                    "--out-dir", packs_dir, "--url-base", args.url_base]
        if args.dry_run:
            rc, pack_lines = run_step("2/4 生成包（dry-run：仅校验，不写盘）",
                                      [sys.executable, args.pack_script, "--verify",
                                       "--manifest", manifest, "--out-dir", packs_dir])
        else:
            rc, pack_lines = run_step("2/4 生成 prism 语言包与主题包", pack_cmd)
        if rc != 0:
            raise RuntimeError("pack_sync.py 退出码 %d（见上方日志）；清单未提交" % rc)

        # 3) 一致性校验
        verify_cmd = [sys.executable, args.pack_script, "--verify",
                      "--manifest", manifest, "--out-dir", packs_dir]
        rc, verify_lines = run_step("3/4 校验清单哈希与磁盘 zip", verify_cmd)
        if rc != 0:
            raise RuntimeError("pack_sync.py --verify 退出码 %d；清单与包不一致，拒绝提交" % rc)
        ctx["pack_lines"] = [l.strip() for l in pack_lines if l.strip() and not l.startswith("  ")][-4:]

        # 4) 闸门
        doc = load_json(manifest)
        plugins = doc.get("plugins") or []
        ctx["after_total"] = len(plugins)
        # 旧条目把哈希放在 review.sha256，现行条目放在 sha256；两者皆无或 hashPending 才算缺失
        def entry_hash(p):
            return str(p.get("sha256") or (p.get("review") or {}).get("sha256") or "").strip()

        pending = [p.get("id") for p in plugins if p.get("hashPending") or not entry_hash(p)]
        if pending:
            raise RuntimeError("清单中存在缺少哈希（hashPending / 空 sha256）的条目：%s" % ", ".join(pending[:10]))

        old = head_manifest(manifest_rel)
        if old is not None:
            old_plugins = old.get("plugins") or []
            ctx["before_total"] = len(old_plugins)
            old_map = {p.get("id"): p for p in old_plugins}
            new_map = {p.get("id"): p for p in plugins}
            added = [p for p in plugins if p.get("id") not in old_map]
            removed = [p.get("id") for p in old_plugins if p.get("id") not in new_map]
            ctx["added"] = added
            ctx["removed"] = removed
            ctx["template_new"] = [p.get("id") for p in added if p.get("nameSource") == "template"]
            denied = load_denylist(denylist_path)
            unexpected = [pid for pid in removed if norm_id(pid) not in denied]
            if unexpected:
                raise RuntimeError("清单条目被意外移除（不在下架名单中）：%s" % ", ".join(unexpected[:10]))
            ctx["refreshed"] = sum(1 for pid, p in new_map.items()
                                   if pid in old_map and old_map[pid].get("weeklyDownloads") != p.get("weeklyDownloads"))
        else:
            ctx["before_total"] = "?"
            ctx["added"] = []
            ctx["removed"] = []

        # 5) 变更检测（以工作区状态为准，不解析日志措辞）
        if args.dry_run:
            ctx["status_lines"] = []
            ctx["changed"] = False
        else:
            st = git(["status", "--porcelain", "--", "plugins"]).stdout.strip()
            ctx["status_lines"] = st.splitlines() if st else []
            ctx["changed"] = bool(st)
    except Exception as e:
        ctx["error"] = str(e)
        summary = build_summary(args, ctx)
        emit(summary, False, args.summary_out)
        print("\n[fail] %s" % e, file=sys.stderr, flush=True)
        return 1

    summary = build_summary(args, ctx)
    emit(summary, ctx["changed"], args.summary_out)
    if ctx["changed"]:
        print("[ok] 清单有变更，交由 workflow 提交拉取请求", flush=True)
    else:
        print("[ok] 无实质变化，不提交", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

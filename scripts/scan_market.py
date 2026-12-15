# -*- coding: utf-8 -*-
"""
插件市场自动收录器（社区层：收录不筛 + 审核分级）

职责
  1. 拉 npm 候选池（keywords:markdown-it-plugin），按**周下载量阈值**（默认 5,000）收集社区插件；
  2. 计算每个候选 tarball 的 SHA-256 与体积（市场安装缺哈希会被客户端直接拒绝）；
  3. 产出/合并清单，并打审核分级：reviewed=true|false，未审核条目 badge="unreviewed"。

约束
  · 不带 --apply：**纯只读**——一个字节都不写盘，只在终端打印候选报告；
  · 带 --apply：**并集合并**（union merge），只新增/刷新本次扫描到的条目，
    绝不删除、不重排、不整表重写清单里已有的条目；
  · 429 / 5xx：按 Retry-After 退避重试（指数退避 + 抖动），重试耗尽记 [fail]，
    绝不静默 [skip]；
  · 阈值默认 5,000/周；候选池异常（为空或低于下限）时失败退出，不当作「无变化」。

用法
  python tools/scan_market.py                     # 只读扫描 + 打印报告（不写盘）
  python tools/scan_market.py --apply             # 扫描 + 并集合并进清单
  python tools/scan_market.py --no-hash           # 快速预览（跳过 tarball 下载/哈希）
  python tools/scan_market.py --results x.json    # 用离线结果集代替联网扫描（测试用）
  python tools/scan_market.py --min-downloads 5000 --pace 1.0
  python tools/scan_market.py --apply --skip-no-change --denylist plugins/denylist.json
                                                  # 自动化同步：无实质变化不写盘；跳过下架名单
"""
import argparse
import hashlib
import json
import os
import random
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MANIFEST = os.path.join(ROOT, "plugins", "manifest.json")
COMMUNITY = os.path.join(ROOT, "plugins", "community_manifest.json")
DENYLIST = os.path.join(ROOT, "plugins", "denylist.json")
SEARCH_API = "https://registry.npmjs.org/-/v1/search?text=keywords:markdown-it-plugin&size=250"
DL_API = "https://api.npmjs.org/downloads/point/last-week/"
DEFAULT_MIN_DOWNLOADS = 5000          # 周下载量阈值
BULK_LIMIT = 25                       # 下载量批量查询：一次最多拼 25 个包名
UA = "zimin-market-scan/1.0 (+https://github.com/fstoer-a/zimin-reader)"

# 运行时统计（报告用）
STATS = {"requests": 0, "http429": 0, "retries": 0, "fail": 0}

# 「无实质变化」判定时忽略的易变字段：只刷新下载量或时间戳不算实质变化
VOLATILE_KEYS = {"updatedAt", "weeklyDownloads", "scannedAt"}

# 审核分级：只有这两档算「已审核」
REVIEWED_BADGES = {"ai-reviewed", "verified-pack"}
# 旧清单里 badge="community" 的条目一律按未审核处理
LEGACY_UNREVIEWED = {"community", "unreviewed"}


# ---------------------------------------------------------------- HTTP（退避）

def _retry_after(headers):
    """解析 Retry-After（秒），拿不到返回 None。"""
    raw = headers.get("Retry-After") if headers else None
    if not raw:
        return None
    try:
        return max(0.5, float(raw))
    except (TypeError, ValueError):
        return None


def _sleep_backoff(attempt, base=2.0, cap=60.0):
    """指数退避 + 抖动，避免同一时刻再次撞上限流。"""
    delay = min(base * (2 ** attempt), cap)
    delay += random.uniform(0, max(0.2, delay * 0.25))
    STATS["retries"] += 1
    time.sleep(delay)
    return delay


def http_get(url, timeout=30, retries=5, label="", quiet=False):
    """带 429/5xx 退避重试的 GET。重试耗尽抛 RuntimeError（调用方记 [fail]）。"""
    last = None
    for attempt in range(retries + 1):
        try:
            STATS["requests"] += 1
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as e:
            last = e
            retryable = e.code == 429 or e.code >= 500
            if not retryable or attempt >= retries:
                break
            if e.code == 429:
                STATS["http429"] += 1
            wait = _retry_after(e.headers) or min(2.0 * (2 ** attempt), 60.0)
            if not quiet:
                print("  [429] %s 第 %d 次受限（HTTP %d），退避 %.1fs 后重试" % (label, attempt + 1, e.code, wait))
            STATS["retries"] += 1
            time.sleep(wait + random.uniform(0, 0.5))
        except (urllib.error.URLError, socket.timeout, TimeoutError) as e:
            last = e
            if attempt >= retries:
                break
            if not quiet:
                print("  [retry] %s 网络异常（%s），第 %d 次重试" % (label, str(e)[:60], attempt + 1))
            _sleep_backoff(attempt)
    STATS["fail"] += 1
    raise RuntimeError("请求失败（重试 %d 次）：%s" % (retries, str(last)[:120]))


def fetch_json(url, **kw):
    return json.loads(http_get(url, **kw).decode("utf-8"))


# ---------------------------------------------------------------- 下载量

def fetch_downloads(names, pace=0.9, bulk_pace=0.35):
    """批量取周下载量：普通包走 bulk 端点，scope 包只能逐个查（并限速）。"""
    out = {}
    plain = [n for n in names if not n.startswith("@")]
    scoped = [n for n in names if n.startswith("@")]

    for i in range(0, len(plain), BULK_LIMIT):
        batch = plain[i:i + BULK_LIMIT]
        url = DL_API + ",".join(batch)
        try:
            data = fetch_json(url, label="bulk[%d]" % i)
            for k, v in data.items():
                out[k] = int(v.get("downloads") or 0) if isinstance(v, dict) else 0
            # 批量端点对「无数据包」不返回 key，补 0 免得后面取不到
            for n in batch:
                out.setdefault(n, 0)
        except Exception as e:
            print("  [fail] 批量下载量 %s…: %s" % (batch[0], str(e)[:80]))
        time.sleep(bulk_pace)

    for idx, n in enumerate(scoped, 1):
        try:
            data = fetch_json(DL_API + urllib.parse.quote(n, safe=""), label=n)
            out[n] = int(data.get("downloads") or 0)
        except Exception as e:
            print("  [fail] %s: 下载量获取失败 %s（不静默跳过，记为失败）" % (n, str(e)[:80]))
        time.sleep(pace)
    return out


# ---------------------------------------------------------------- 中文名/说明

# 精确命中的中文名（社区高频插件，逐个核对过；覆盖面见 --report）
CN_NAMES = {
    "markdown-it": "Markdown 解析核心",
    "markdown-it-emoji": "表情符号",
    "markdown-it-footnote": "脚注",
    "markdown-it-task-lists": "任务清单",
    "markdown-it-anchor": "标题锚点",
    "markdown-it-sup": "上标",
    "markdown-it-sub": "下标",
    "markdown-it-mark": "高亮标记",
    "markdown-it-ins": "下划线插入",
    "markdown-it-abbr": "缩写标注",
    "markdown-it-attrs": "属性语法",
    "markdown-it-container": "自定义容器",
    "markdown-it-deflist": "定义列表",
    "markdown-it-toc-done-right": "目录生成",
    "markdown-it-table-of-contents": "目录生成",
    "markdown-it-checkbox": "复选框",
    "markdown-it-highlightjs": "highlight.js 代码高亮",
    "markdown-it-prism": "Prism 代码高亮",
    "markdown-it-shiki": "Shiki 代码高亮",
    "markdown-it-katex": "KaTeX 数学公式",
    "markdown-it-mathjax3": "MathJax 数学公式",
    "markdown-it-mermaid": "Mermaid 图表",
    "markdown-it-plantuml": "PlantUML 时序图",
    "markdown-it-drawio-viewer": "draw.io 流程图",
    "markdown-it-imsize": "图片尺寸",
    "markdown-it-image-figures": "图片题注",
    "markdown-it-video": "视频嵌入",
    "markdown-it-html5-media": "HTML5 音视频",
    "markdown-it-multimd-table": "多行表格",
    "markdown-it-mdc": "MDC 组件语法",
    "markdown-it-front-matter": "文首元信息",
    "markdown-it-github": "GitHub 风格扩展",
    "markdown-it-for-inline": "行内规则工具库",
    "markdown-it-theme": "主题样式包",
    "markdown-it-link-attributes": "链接属性",
    "markdown-it-external-links": "外链标识",
    "markdown-it-named-headers": "标题 id 命名",
    "markdown-it-header-sections": "标题分节",
    "markdown-it-collapsible": "折叠块",
    "markdown-it-color": "彩色文字",
    "markdown-it-color-inline": "行内彩色文字",
    "markdown-it-class": "自定义类名",
    "markdown-it-hashtag": "话题标签",
    "markdown-it-br": "换行扩展",
    "markdown-it-smartarrows": "智能箭头",
    "markdown-it-fancy-lists": "花式列表",
    "markdown-it-table-captions": "表格题注",
    "markdown-it-bracketed-spans": "方括号行内样式",
    "markdown-it-cjk-breaks": "中日韩换行",
    "markdown-it-comment-blocks": "注释区块",
    "markdown-it-glossary": "术语表",
    "markdown-it-json": "JSON 代码块",
    "markdown-it-shortcode-tag": "短代码标签",
    "markdown-it-small": "小字号",
    "markdown-it-plain-text": "纯文本提取",
    "markdown-it-replace-link": "链接替换",
    "markdown-it-remove": "内容移除",
    "markdown-it-block-image": "块级图片",
    "markdown-it-title": "文档标题提取",
    "markdown-it-footnote2": "脚注（增强版）",
    "markdown-it-jsr-ref": "JSR 引用",
    "markdown-it-sup-alt": "上标（替代实现）",
    "markdown-it-emphasis-alt": "强调（替代实现）",
    "markdown-it-synapse-math": "Synapse 数学公式",
    "markux": "Markux 渲染器",
    "markdown-exit": "Markdown 解析核心（exit 分支）",
    "@mdit/plugin-alert": "GFM 提示块",
    "@mdit/plugin-attrs": "属性语法",
    "@mdit/plugin-container": "自定义容器",
    "@mdit/plugin-inline-rule": "行内规则工具库",
    "@mdit/plugin-sub": "下标",
    "@mdit/plugin-sup": "上标",
    "@mdit/plugin-tab": "选项卡",
    "@mdit/plugin-tex": "TeX 数学公式",
    "@mdit/plugin-align": "对齐方式",
    "@mdit/plugin-mathjax-slim": "MathJax 数学公式（精简版）",
    "@mdit/plugin-icon": "图标",
    "@mdit/plugin-field": "字段语法",
    "@mdit/plugin-advanced-links": "高级链接",
    "@mdit/plugin-ins": "下划线插入",
    "@mdit/plugin-abbr": "缩写标注",
    "@mdit/plugin-emoji": "表情符号",
    "@mdit/plugin-footnote": "脚注",
    "@mdit/plugin-mark": "高亮标记",
    "@mdit/plugin-deflist": "定义列表",
    "@mdit/plugin-img-size": "图片尺寸",
    "@mdit/plugin-img-mark": "图片标记",
    "@mdit/plugin-katex": "KaTeX 数学公式",
    "@mdit/plugin-plantuml": "PlantUML 时序图",
    "@mdit/plugin-spoiler": "剧透遮挡",
    "@mdit/plugin-ruby": "注音标注",
    "@mdit/plugin-snippet": "片段引用",
    "@mdit/plugin-include": "文件包含",
    "@mdit/plugin-tasklist": "任务清单",
    "@mdit/plugin-uml": "UML 图表",
    "@mdit/plugin-figure": "图片题注",
    "@mdit/plugin-cjk": "中日韩排版",
    "@vscode/markdown-it-katex": "数学公式（增强版）",
    "@nolebase/markdown-it-bi-directional-links": "双向链接",
    "@nolebase/markdown-it-unlazy-img": "懒加载图片",
    "@nuxtjs/markdownit-loader": "Nuxt 构建加载器",
    "@tlylt/markdown-it-imsize": "图片尺寸（社区版）",
    "@renbaoshuo/markdown-it-katex": "KaTeX 数学公式（社区版）",
    "@kaishuu0123/markdown-it-fence": "围栏代码块扩展",
    "@digitalocean/do-markdownit": "DigitalOcean 扩展集",
    "@centerforopenscience/markdown-it-imsize": "图片尺寸（OSF 版）",
    "@hackmd/markdown-it": "HackMD 扩展集",
    "@hanye9895/markdown-it": "Markdown 解析核心（社区分支）",
    "@jsonlee_12138/markdown-it-mermaid": "Mermaid 图表（社区版）",
    "@fedify/markdown-it-hashtag": "话题标签（Fedify 版）",
    "@sage-bionetworks/markdown-it-container": "自定义容器（Sage 版）",
    "@comark/markdown-it": "Comark 渲染扩展",
}

# 精确命中的中文说明（其余走中文模板 + descriptionEn 保留英文原文）
CN_DESCS = {
    "markdown-it-emoji": "把 :smile: 这类短码渲染成 emoji 表情，支持 GitHub 全量表情表。",
    "markdown-it-footnote": "支持 [^1] 脚注引用与文末注释区，适合论文式写作。",
    "markdown-it-task-lists": "把 - [ ] / - [x] 渲染成可勾选任务清单（只读勾选状态）。",
    "markdown-it-anchor": "自动给每个标题生成 id 锚点，方便页内跳转与外部链接定位。",
    "markdown-it-sup": "把 x^2^ 渲染成上标 x²，适合公式与序数。",
    "markdown-it-sub": "把 H~2~O 渲染成下标 H₂O，适合化学式与变量角标。",
    "markdown-it-mark": "把 ==文字== 渲染成高亮标记。",
    "markdown-it-ins": "把 ++文字++ 渲染成插入线。",
    "markdown-it-abbr": "定义缩写词的完整含义，鼠标悬停显示。",
    "markdown-it-attrs": "给标题、段落、行内元素追加 {#id .class key=value} 属性。",
    "markdown-it-container": "用 ::: 名称 包裹一段内容，渲染成带边框和标题的区块。",
    "markdown-it-deflist": "支持 PHP Markdown Extra 的定义列表语法。",
    "markdown-it-toc-done-right": "自动生成目录（TOC），支持锚点跳转。",
    "markdown-it-checkbox": "把 [ ] / [x] 转成复选框输入。",
    "markdown-it-highlightjs": "代码块用 highlight.js 做语法高亮。",
    "markdown-it-prism": "代码块用 Prism 做语法高亮。",
    "markdown-it-katex": "把 $行内$ 与 $$块级$$ 公式用 KaTeX 渲染。",
    "markdown-it-mermaid": "渲染 mermaid 代码块为流程图/时序图。",
    "markdown-it-plantuml": "把 plantuml 代码块渲染成 UML 图。",
    "markdown-it-imsize": "用 =宽x高 语法控制图片显示尺寸。",
    "markdown-it-multimd-table": "表格支持多行单元格、表头分组、题注等扩展语法。",
    "markdown-it-front-matter": "解析文首 YAML/TOML front-matter 并交由插件处理。",
    "markdown-it-github": "补一批 GitHub 风格的行内与块级语法。",
    "markdown-it-for-inline": "为其它插件提供行内 token 规则注册能力的基础库。",
    "markdown-it-link-attributes": "按规则给链接追加 target/rel 等属性。",
    "markdown-it-external-links": "给站外链接自动加图标或属性。",
    "markdown-it-collapsible": "支持可折叠的详情区块。",
    "markdown-it-color": "用语法给文字上色。",
    "markdown-it-class": "给元素挂自定义 class，便于主题定制。",
    "markdown-it-hashtag": "把 #话题 渲染成话题标签。",
    "markdown-it-br": "用单回车产生换行（GFM 行为）。",
    "markdown-it-table-captions": "给表格加题注。",
    "markdown-it-cjk-breaks": "优化中日韩文本的换行位置。",
    "markdown-it-glossary": "维护术语表并在正文中自动关联释义。",
    "markdown-it-title": "从首个标题提取文档标题。",
    "markdown-it-plain-text": "把 Markdown 转成纯文本（去掉标记）。",
    "markdown-it-replace-link": "按回调替换链接地址。",
    "markdown-it-video": "把视频链接嵌入成播放器。",
    "markdown-it-html5-media": "渲染 HTML5 音视频标签。",
    "markdown-it-mdc": "支持 Nuxt Content 的 MDC 组件语法。",
    "markdown-it-shiki": "用 Shiki 做高亮，配色与 VS Code 一致。",
    "markdown-exit": "Markdown 解析核心的社区分支实现。",
    "markdown-it": "markdown-it 解析器本体（多数插件依赖它）。",
    "@mdit/plugin-alert": "支持 > [!NOTE] / [!TIP] / [!WARNING] 等五种 GFM 提示块。",
    "@mdit/plugin-attrs": "给标题、段落、行内元素追加 {#id .class key=value} 属性。",
    "@mdit/plugin-container": "用 ::: 名称 包裹一段内容，渲染成带边框和标题的区块。",
    "@mdit/plugin-sub": "把 H~2~O 渲染成下标 H₂O。",
    "@mdit/plugin-sup": "把 x^2^ 渲染成上标 x²。",
    "@mdit/plugin-tab": "把内容组织成选项卡切换。",
    "@mdit/plugin-tex": "把 TeX 语法渲染成数学公式。",
    "@mdit/plugin-align": "控制块级内容的左/中/右对齐。",
    "@mdit/plugin-icon": "在正文中插入图标字体。",
    "@mdit/plugin-ins": "把 ++文字++ 渲染成插入线。",
    "@mdit/plugin-abbr": "定义缩写词完整含义，悬停显示。",
    "@mdit/plugin-inline-rule": "为其它插件提供行内语法注册能力的基础库。",
}

# 词元 → 中文（精确表没命中的兜底拼名，保证不出现纯英文条目）
TOKEN_CN = {
    "emoji": "表情符号", "footnote": "脚注", "footnotes": "脚注", "task": "任务",
    "tasks": "任务", "list": "列表", "lists": "列表", "anchor": "锚点", "anchors": "锚点",
    "sup": "上标", "sub": "下标", "mark": "高亮标记", "ins": "插入线", "abbr": "缩写",
    "attrs": "属性", "container": "容器", "containers": "容器", "deflist": "定义列表",
    "toc": "目录", "checkbox": "复选框", "highlight": "代码高亮", "hljs": "代码高亮",
    "prism": "代码高亮", "shiki": "代码高亮", "katex": "数学公式", "mathjax": "数学公式",
    "math": "数学公式", "tex": "数学公式", "mermaid": "图表", "plantuml": "时序图",
    "drawio": "流程图", "imsize": "图片尺寸", "image": "图片", "img": "图片",
    "images": "图片", "figure": "题注", "figures": "题注", "video": "视频", "audio": "音频",
    "media": "媒体", "table": "表格", "tables": "表格", "captions": "题注", "mdc": "组件语法",
    "front": "文首", "matter": "元信息", "github": "GitHub 风格", "inline": "行内",
    "link": "链接", "links": "链接", "external": "外链", "named": "命名", "headers": "标题",
    "header": "标题", "sections": "分节", "collapsible": "折叠块", "collapse": "折叠块",
    "color": "彩色", "colors": "彩色", "class": "类名", "classes": "类名",
    "hashtag": "话题标签", "br": "换行", "breaks": "换行", "smartarrows": "智能箭头",
    "fancy": "花式", "glossary": "术语表", "json": "JSON", "shortcode": "短代码",
    "tag": "标签", "small": "小字号", "plain": "纯文本", "text": "文本",
    "replace": "替换", "remove": "移除", "title": "标题", "titles": "标题",
    "icon": "图标", "icons": "图标", "field": "字段", "align": "对齐", "advanced": "增强",
    "alert": "提示块", "alerts": "提示块", "tab": "选项卡", "tabs": "选项卡",
    "tablist": "选项卡", "spoiler": "剧透遮挡", "ruby": "注音标注", "snippet": "片段",
    "include": "包含", "tasklist": "任务清单", "uml": "UML 图表", "cjk": "中日韩排版",
    "spoilers": "剧透遮挡", "bidirectional": "双向", "unlazy": "懒加载", "style": "样式",
    "theme": "主题", "spoiler2": "剧透遮挡", "fence": "围栏代码块", "json5": "JSON5",
    "spans": "行内元素", "bracketed": "方括号", "comment": "注释", "comments": "注释",
    "blocks": "区块", "block": "块级", "jsr": "JSR", "ref": "引用", "synapse": "Synapse",
    "alt": "替代实现", "done": "生成", "right": "靠右", "loader": "加载器",
}


def _stem(pid):
    """把包名归一成词干：@scope/plugin-xxx、markdown-it-xxx → xxx。"""
    s = pid
    if s.startswith("@"):
        s = s.split("/", 1)[1] if "/" in s else s[1:]
    s = s.strip("-").lower()
    for pre in ("markdown-it-", "markdown-it_", "markdown-it"):
        if s.startswith(pre):
            s = s[len(pre):]
            break
    for pre in ("plugin-", "mdit-"):
        if s.startswith(pre):
            s = s[len(pre):]
            break
    return s.strip("-")


def cn_name(pid):
    """(中文名, 是否精确命中)。兜底也要出中文，不留纯英文名。"""
    if pid in CN_NAMES:
        return CN_NAMES[pid], True
    stem = _stem(pid)
    if not stem:
        return "Markdown 解析核心", False
    parts = [p for p in stem.split("-") if p]
    mapped = [TOKEN_CN.get(p) for p in parts]
    if mapped and all(mapped):
        return "".join(mapped), False
    if mapped and len([m for m in mapped if m]) >= max(1, len(parts) - 1):
        return "".join(m if m else ("·" + p) for m, p in zip(mapped, parts)), False
    return "社区插件（%s）" % pid, False


def cn_desc(pid, name, pkg, weekly):
    """中文说明：精确表优先，否则中文模板（英文原文进 descriptionEn）。"""
    if pid in CN_DESCS:
        return CN_DESCS[pid]
    en = (pkg.get("description") or "").strip()
    dl = ("%s/周" % format(weekly, ",")) if weekly else "下载量未知"
    tail = "来自 npm 包 %s（%s）。社区第三方作品，未经审核，安装前请自行确认来源与风险。" % (pid, dl)
    if en:
        return "%s。%s" % (name, tail)
    return "%s。%s" % (name, tail)


# ---------------------------------------------------------------- 清单读写

def load_json(path, default=None):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def detect_indent(path, default=2):
    """沿用既有清单的缩进（新文件用 default），避免整文件格式 diff。"""
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                stripped = line.strip()
                if stripped and stripped.startswith('"') and line[:1] == " ":
                    return max(1, len(line) - len(line.lstrip(" ")))
    except OSError:
        pass
    return default


def norm_id(pid):
    # 安装时会把 @scope/name 归一成 @scope__name，这里用同一规则去重
    return str(pid).replace("/", "__")


def strip_volatile(value):
    """递归剔除易变字段，得到用于「是否实质变化」比较的结构。"""
    if isinstance(value, dict):
        return {k: strip_volatile(v) for k, v in value.items() if k not in VOLATILE_KEYS}
    if isinstance(value, list):
        return [strip_volatile(v) for v in value]
    return value


def load_denylist(path):
    """读取下架名单，返回 (id 集合, 错误信息)。文件不存在 = 空名单。

    支持两种结构：{"entries": ["id" | {"id": ..., "reason": ...}]} 或直接 id 数组。
    """
    if not path or not os.path.exists(path):
        return set(), ""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        return None, "下架名单 %s 读取失败：%s" % (path, str(e)[:120])
    if isinstance(data, dict):
        items = data.get("entries")
        if items is None:
            items = data.get("plugins")
    else:
        items = data
    if not isinstance(items, list):
        return None, "下架名单 %s 格式错误：需要 entries 数组（或 id 字符串数组）" % path
    ids = set()
    for item in items:
        if isinstance(item, str):
            ids.add(norm_id(item))
        elif isinstance(item, dict) and item.get("id"):
            ids.add(norm_id(item["id"]))
        else:
            return None, "下架名单 %s 含无效条目：%r" % (path, item)
    return ids, ""


def classify_reviewed(entry):
    """审核分级：badge → reviewed 布尔；community 旧值改判为 unreviewed。

    返回 (badge, reviewed)。已带 reviewed 显式布尔且 badge 合法的条目按 badge 重算，
    保证整表口径一致（幂等）。
    """
    badge = entry.get("badge")
    if badge in REVIEWED_BADGES:
        return badge, True
    if badge in LEGACY_UNREVIEWED or badge is None:
        return "unreviewed", False
    return badge, False


def apply_review_grading(plugins):
    """就地把审核分级字段写到条目上，返回 (已审核数, 未审核数, 升级数)。"""
    reviewed = unreviewed = upgraded = 0
    for p in plugins:
        old_badge = p.get("badge")
        badge, is_reviewed = classify_reviewed(p)
        if old_badge == "community" and badge == "unreviewed":
            p.setdefault("legacyBadge", "community")   # 保留原 badge 语义
            upgraded += 1
        p["badge"] = badge
        p["reviewed"] = bool(is_reviewed)
        if is_reviewed:
            reviewed += 1
        else:
            unreviewed += 1
    return reviewed, unreviewed, upgraded


def union_merge(existing, incoming):
    """并集合并：只追加不存在的 id，绝不删除/重排/覆盖已有条目。"""
    seen = {norm_id(p.get("id")) for p in existing}
    added = []
    for e in incoming:
        key = norm_id(e["id"])
        if key in seen:
            continue
        existing.append(e)
        seen.add(key)
        added.append(e)
    return added


# ---------------------------------------------------------------- 主流程

def build_entry(pkg, weekly, sha, size_kb):
    pid = pkg["name"]
    name, curated = cn_name(pid)
    author = pkg.get("author")
    if isinstance(author, dict):
        author = author.get("name", "") or ""
    entry = {
        "id": pid,
        "name": name,
        "version": pkg.get("version", ""),
        "description": cn_desc(pid, name, pkg, weekly),
        "descriptionEn": (pkg.get("description") or "")[:200],
        "source": "market",
        "badge": "unreviewed",
        "reviewed": False,
        "legacyBadge": "community",
        "author": author or "",
        "homepage": (pkg.get("links") or {}).get("npm", ""),
        "download": tarball_url(pkg),
        "sha256": sha,
        "sizeKb": size_kb,
        "weeklyDownloads": weekly,
        "deps": [],
        "scannedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    if not curated:
        entry["nameSource"] = "template"
    if not sha:
        entry["hashPending"] = True
    return entry


def tarball_url(pkg):
    name = pkg["name"]
    ver = pkg.get("version", "")
    tail = name.split("/")[-1]
    links = pkg.get("links") or {}
    return links.get("tarball") or "https://registry.npmjs.org/%s/-/%s-%s.tgz" % (name, tail, ver)


def load_offline_results(path):
    """离线结果集：{"plugins":[{name, version, description,...}]} 或直接数组。"""
    data = load_json(path)
    if isinstance(data, dict):
        data = data.get("plugins") or []
    pkgs = []
    for item in data:
        if "name" not in item:
            continue
        pkgs.append({
            "name": item["name"],
            "version": item.get("version", "0.0.0"),
            "description": item.get("description", ""),
            "author": item.get("author", ""),
            "links": item.get("links") or {},
            "_offlineWeekly": int(item.get("weeklyDownloads") or item.get("downloads") or 0),
            "_offlineSha": item.get("sha256"),
            "_offlineSizeKb": item.get("sizeKb"),
        })
    return pkgs


def main():
    ap = argparse.ArgumentParser(description="插件市场社区层收录器（只读/并集合并/429 退避）")
    ap.add_argument("--min-downloads", type=int, default=DEFAULT_MIN_DOWNLOADS,
                    help="周下载量阈值（默认 %d）" % DEFAULT_MIN_DOWNLOADS)
    ap.add_argument("--apply", action="store_true", help="并集合并进清单（不加此参数 = 只读，不写任何文件）")
    ap.add_argument("--manifest", default=MANIFEST, help="主清单路径（默认 plugins/manifest.json）")
    ap.add_argument("--community", default=COMMUNITY, help="社区暂存清单路径（默认 plugins/community_manifest.json）")
    ap.add_argument("--no-hash", action="store_true", help="跳过 tarball 下载与 SHA-256 计算（快速预览）")
    ap.add_argument("--results", default="", help="用离线结果集 JSON 代替联网扫描（测试/复现用）")
    ap.add_argument("--pace", type=float, default=0.9, help="scoped 包下载量查询间隔秒数（默认 0.9）")
    ap.add_argument("--limit", type=int, default=0, help="最多收录多少条（0 = 不限制）")
    ap.add_argument("--denylist", default=DENYLIST, help="下架名单路径（默认 plugins/denylist.json；文件不存在则不下架）")
    ap.add_argument("--skip-no-change", action="store_true",
                    help="无实质变化时不写盘（只刷新下载量/时间戳不算变化），供定时任务避免空提交")
    ap.add_argument("--min-candidates", type=int, default=0,
                    help="候选池下限（0 = 不检查）；低于该值视为上游异常并失败，避免把「抓不到」当成「无变化」")
    args = ap.parse_args()

    if args.no_hash and args.apply:
        print("[warn] --apply 同时用了 --no-hash：条目会带空 sha256 + hashPending=true，市场安装会被客户端拒绝；"
              "正式收录请去掉 --no-hash 由脚本计算哈希")

    manifest = load_json(args.manifest, default=None)
    if manifest is None:
        print("[fatal] 找不到主清单 %s" % args.manifest)
        return 2
    before_total = len(manifest.get("plugins") or [])
    community_doc = load_json(args.community, default={"version": "1.0.0", "plugins": []}) or {"version": "1.0.0", "plugins": []}
    before_community = len(community_doc.get("plugins") or [])
    known = {norm_id(p.get("id")) for p in manifest.get("plugins") or []}
    known |= {norm_id(p.get("id")) for p in community_doc.get("plugins") or []}
    orig_manifest_norm = strip_volatile(manifest)
    orig_community_norm = strip_volatile(community_doc)
    denylist, deny_err = load_denylist(args.denylist)
    if deny_err:
        print("[fatal] %s" % deny_err)
        return 2
    if denylist:
        print("下架名单：%s（%d 条）" % (args.denylist, len(denylist)))

    # 1) 候选池
    if args.results:
        print("使用离线结果集 %s" % args.results)
        pkgs = load_offline_results(args.results)
        print("候选 %d 个（离线）" % len(pkgs))
        by_name = {p["name"]: p for p in pkgs}
    else:
        print("拉取候选池 (npm search keywords:markdown-it-plugin)...")
        pool = fetch_json(SEARCH_API, timeout=60, label="search")
        pkgs = [o["package"] for o in pool.get("objects", [])]
        print("候选 %d 个" % len(pkgs))
        if not pkgs:
            print("[fatal] 候选池为空：npm 搜索接口异常或关键词失效，不按「无变化」处理")
            return 4
        if args.min_candidates and len(pkgs) < args.min_candidates:
            print("[fatal] 候选池 %d 个，低于下限 %d 个：上游数据源可能异常，终止本次扫描" % (len(pkgs), args.min_candidates))
            return 4
        by_name = {p["name"]: p for p in pkgs}

    # 2) 下载量（bulk + scoped 限速）
    if args.results:
        weekly = {p["name"]: p.get("_offlineWeekly", 0) for p in pkgs}
    else:
        print("查询周下载量（普通包批量 / scope 包逐个限速）...")
        weekly = fetch_downloads([p["name"] for p in pkgs], pace=args.pace)

    pool_by_name = {p["name"]: p for p in pkgs}
    passed = [(n, d) for n, d in weekly.items() if d >= args.min_downloads and not n.startswith("@mdit-vue")]
    passed.sort(key=lambda x: -x[1])
    print("阈值 %s/周通过 %d 个（候选 %d）" % (format(args.min_downloads, ","), len(passed), len(pkgs)))

    # 3) 过滤/构建条目（已收录的也要刷新下载量，但绝不整条覆盖）
    new_entries, refreshed = [], 0
    existing_by_key = {norm_id(p.get("id")): p for p in manifest.get("plugins") or []}
    denied_skipped = 0
    for pid, dl in passed:
        key = norm_id(pid)
        pkg = pool_by_name.get(pid) or {"name": pid, "version": "", "description": "", "links": {}}
        if key in denylist:
            denied_skipped += 1
            print("  [下架] %-48s 命中 denylist，跳过" % pid)
            continue
        if key in existing_by_key:
            old = existing_by_key[key]
            if old.get("source") == "market" and ("weeklyDownloads" in old or old.get("badge") in ("community", "unreviewed")):
                if old.get("weeklyDownloads") != dl:
                    old["weeklyDownloads"] = dl
                    refreshed += 1
            continue
        if key in known:
            continue
        if args.limit and len(new_entries) >= args.limit:
            continue
        sha, size_kb = "", 0
        if not args.no_hash:
            if pkg.get("_offlineSha"):
                sha, size_kb = pkg["_offlineSha"], int(pkg.get("_offlineSizeKb") or 0)
            else:
                url = tarball_url(pkg)
                try:
                    data = http_get(url, timeout=90, label=pid)
                    sha = hashlib.sha256(data).hexdigest()
                    size_kb = max(1, round(len(data) / 1024))
                except Exception as e:
                    print("  [fail] %s: tarball 下载失败 %s" % (pid, str(e)[:80]))
                    continue
                time.sleep(0.15)
        entry = build_entry(pkg, dl, sha, size_kb)
        new_entries.append(entry)
        print("  [收录] %-48s %9s/周  %s" % (pid, format(dl, ","), (sha[:12] + "…") if sha else "(未算哈希)"))

    # 4) 报告
    reviewed_total = unreviewed_total = 0
    tmp = list(manifest.get("plugins") or []) + new_entries
    for p in tmp:
        _, r = classify_reviewed(p)
        reviewed_total += 1 if r else 0
        unreviewed_total += 0 if r else 1
    print("")
    print("=" * 72)
    print("扫描汇总")
    print("  候选池            : %d" % len(pkgs))
    print("  阈值通过(>=%s/周): %d" % (format(args.min_downloads, ","), len(passed)))
    print("  新增条目          : %d" % len(new_entries))
    print("  刷新下载量条目    : %d" % refreshed)
    print("  下架名单跳过      : %d" % denied_skipped)
    print("  429 受限次数      : %d（全部退避重试，未静默跳过）" % STATS["http429"])
    print("  退避重试次数      : %d" % STATS["retries"])
    print("  失败(重试耗尽)    : %d" % STATS["fail"])
    print("  合并前总条目      : %d" % before_total)
    print("  预计合并后总条目  : %d" % (before_total + len(new_entries)))
    print("  预计未审核条目    : %d（已审核 %d）" % (unreviewed_total, reviewed_total))
    print("=" * 72)

    if not args.apply:
        print("[只读] 未指定 --apply：没有写入任何文件（manifest / community_manifest 哈希保持不变）")
        if new_entries:
            print("      以上 %d 条为「将要新增」的候选，确认后加 --apply 合并。" % len(new_entries))
        return 0

    # 5) 并集合并（绝不删除已有条目；下架名单中的条目除外）
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    added_main = union_merge(manifest["plugins"], new_entries)
    community_doc.setdefault("plugins", [])
    added_stage = union_merge(community_doc["plugins"], new_entries)

    removed_main = [p for p in manifest["plugins"] if norm_id(p.get("id")) in denylist]
    if removed_main:
        manifest["plugins"] = [p for p in manifest["plugins"] if norm_id(p.get("id")) not in denylist]
    removed_stage = [p for p in community_doc["plugins"] if norm_id(p.get("id")) in denylist]
    if removed_stage:
        community_doc["plugins"] = [p for p in community_doc["plugins"] if norm_id(p.get("id")) not in denylist]

    manifest["updatedAt"] = now
    community_doc["version"] = community_doc.get("version") or "1.0.0"
    community_doc["updatedAt"] = now
    community_doc["minDownloads"] = args.min_downloads

    rev_a, unrev_a, upgraded_a = apply_review_grading(manifest["plugins"])
    rev_b, unrev_b, upgraded_b = apply_review_grading(community_doc["plugins"])

    # 安全闸：合并后条目数不得少于合并前（下架名单移除的条目不计入减少；防止「整表覆盖」事故）
    after_total = len(manifest["plugins"])
    if after_total < before_total - len(removed_main):
        print("[fatal] 合并后条目数 %d < 合并前 %d（下架名单移除 %d 条），拒绝写盘（并集合并只允许因下架减少）"
              % (after_total, before_total, len(removed_main)))
        return 3

    # 无实质变化：只刷新了下载量/时间戳时不写盘，避免定时任务产生空提交
    if args.skip_no_change:
        manifest_changed = strip_volatile(manifest) != orig_manifest_norm
        community_changed = strip_volatile(community_doc) != orig_community_norm
        if not manifest_changed and not community_changed:
            print("[跳过] 无实质变化（仅下载量/时间戳等易变字段变动），未写入任何文件")
            return 0

    manifest_indent = detect_indent(args.manifest)
    community_indent = detect_indent(args.community)
    with open(args.manifest, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=manifest_indent)
        f.write("\n")
    with open(args.community, "w", encoding="utf-8") as f:
        json.dump(community_doc, f, ensure_ascii=False, indent=community_indent)
        f.write("\n")

    print("已并集合并：%s" % args.manifest)
    print("   条目 %d → %d（新增 %d，下架 %d）" % (before_total, after_total, len(added_main), len(removed_main)))
    print("   审核分级：已审核 %d / 未审核 %d（本次 community→unreviewed 升级 %d 条）" % (rev_a, unrev_a, upgraded_a))
    print("暂存清单：%s" % args.community)
    print("   条目 %d → %d（新增 %d）| 已审核 %d / 未审核 %d" % (
        before_community, len(community_doc["plugins"]), len(added_stage), rev_b, unrev_b))
    return 0


if __name__ == "__main__":
    sys.exit(main())

# -*- coding: utf-8 -*-
"""Prism 语言包 / CSS 主题包入库流水线。

从**固定版本**的 prismjs 生成两类插件包，写入 plugins/manifest.json：

  1. prism-lang：components/prism-<lang>.js → zip(plugin.json + index.js + LICENSE)
  2. css-theme ：themes/prism-<name>.css  → zip(plugin.json + index.css + LICENSE)

设计约束：
  - 只从 PRISM_VERSION 生成，generated.source/version 落盘可溯源；
  - 幂等：zip 内文件时间戳固定，重复运行不产生重复条目、不改已存在条目的 sha256；
  - 失败不留半成品：所有 zip 与清单条目先在内存里构建完成，最后才落盘；
    下载/解析失败 → 打印原因 + 退出码 1，不碰磁盘上的清单与包目录。

用法：
  python tools/pack_sync.py                 # 生成并写清单（默认 plugins/）
  python tools/pack_sync.py --verify        # 只校验：清单 sha256 == 磁盘 zip（不联网）
  python tools/pack_sync.py --manifest X --out-dir Y --url-base http://127.0.0.1:8765/packs
"""
import argparse
import hashlib
import io
import json
import os
import re
import shutil
import sys
import tarfile
import tempfile
import time
import urllib.request
import zipfile

PRISM_VERSION = "1.29.0"
PRISM_TGZ_URL = "https://registry.npmjs.org/prismjs/-/prismjs-%s.tgz" % PRISM_VERSION
UA = "zimin-pack-sync/1.0 (+https://github.com/fstoer-a/zimin-reader-release)"

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLUGINS = os.path.join(ROOT, "plugins")
DEFAULT_MANIFEST = os.path.join(PLUGINS, "manifest.json")
DEFAULT_OUT = os.path.join(PLUGINS, "packs")
# 包下载地址（发布仓库的 plugins/packs/ 目录）；换仓库时只改这一行
PACK_URL_BASE = "https://raw.githubusercontent.com/fstoer-a/zimin-reader-release/main/plugins/packs"

LANG_ID_PREFIX = "prism-lang-"
THEME_ID_PREFIX = "prism-theme-"
PACK_VERSION = "1.0.0"
BADGE = "verified-pack"
MIN_API_VERSION = 1

# prism 核心自带（prism.js 内已注册）+ markdown.ts 已静态引入的语言：不生成包，避免重复覆盖
BUILTIN_LANGS = {
    "markup", "css", "clike", "javascript", "python", "typescript",
    "bash", "json", "jsx", "java", "sql",
}

# 中文名映射（常用语言）；未覆盖的回退为「<原名> 语法高亮」
LANG_ZH = {
    "rust": "Rust", "go": "Go", "kotlin": "Kotlin", "swift": "Swift", "dart": "Dart",
    "ruby": "Ruby", "php": "PHP", "csharp": "C#", "c": "C", "cpp": "C++",
    "scala": "Scala", "lua": "Lua", "perl": "Perl", "r": "R", "toml": "TOML",
    "ini": "INI", "docker": "Dockerfile", "nginx": "Nginx", "graphql": "GraphQL",
    "powershell": "PowerShell", "protobuf": "Protocol Buffers", "wasm": "WebAssembly",
    "objectivec": "Objective-C", "groovy": "Groovy", "elixir": "Elixir", "erlang": "Erlang",
    "haskell": "Haskell", "ocaml": "OCaml", "fsharp": "F#", "clojure": "Clojure",
    "coffeescript": "CoffeeScript", "julia": "Julia", "matlab": "MATLAB", "nim": "Nim",
    "zig": "Zig", "crystal": "Crystal", "elm": "Elm", "purescript": "PureScript",
    "solidity": "Solidity", "vbnet": "VB.NET", "fortran": "Fortran", "pascal": "Pascal",
    "delphi": "Delphi", "ada": "Ada", "cobol": "COBOL", "prolog": "Prolog",
    "scheme": "Scheme", "lisp": "Lisp", "racket": "Racket", "verilog": "Verilog",
    "vhdl": "VHDL", "x86asm": "x86 汇编", "nasm": "NASM 汇编", "armasm": "ARM 汇编",
    "avrasm": "AVR 汇编", "markdown": "Markdown", "yaml": "YAML", "json5": "JSON5",
    "hcl": "HCL", "nix": "Nix", "cmake": "CMake", "makefile": "Makefile",
    "batch": "批处理", "latex": "LaTeX", "vim": "Vim Script", "awk": "AWK",
    "diff": "Diff", "http": "HTTP", "jsdoc": "JSDoc", "tsx": "React TSX",
    "markup-templating": "模板标记", "django": "Django 模板", "jinja2": "Jinja2 模板",
    "twig": "Twig 模板", "handlebars": "Handlebars 模板", "mustache": "Mustache 模板",
    "liquid": "Liquid 模板", "pug": "Pug 模板", "haml": "Haml 模板", "smarty": "Smarty 模板",
    "less": "Less", "scss": "SCSS", "sass": "Sass", "stylus": "Stylus",
    "glsl": "GLSL", "hlsl": "HLSL", "opencl": "OpenCL", "qml": "QML",
    "turtle": "Turtle", "wiki": "Wiki 标记", "bbcode": "BBCode", "arduino": "Arduino",
    "abap": "ABAP", "apex": "Apex", "applescript": "AppleScript", "gdscript": "GDScript",
    "llvm": "LLVM IR", "regex": "正则表达式", "rest": "reST", "sas": "SAS",
    "plsql": "PL/SQL", "properties": "Properties", "puppet": "Puppet", "vala": "Vala",
}

# 主题中文名（键为 components.json 里的主题名）
THEME_ZH = {
    "prism": "默认浅色",
    "prism-coy": "Coy 浅色",
    "prism-solarizedlight": "Solarized Light 浅色",
    "prism-dark": "Dark 深色",
    "prism-funky": "Funky 深色",
    "prism-okaidia": "Okaidia 深色",
    "prism-tomorrow": "Tomorrow Night 深色",
    "prism-twilight": "Twilight 深色",
}

# zip 内文件时间戳固定为 2020-01-01，保证同输入产出同字节（幂等的前提）
ZIP_DATE = (2020, 1, 1, 0, 0, 0)


# ---------------------------------------------------------------- 基础工具
def log(msg):
    print("[pack_sync] " + msg, flush=True)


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


def fetch(url, timeout=120):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def make_zip(files):
    """files: [(name, bytes)] → 确定性 zip 字节（固定顺序 + 固定时间戳）"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files:
            info = zipfile.ZipInfo(name, date_time=ZIP_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, data)
    return buf.getvalue()


def as_list(v):
    if isinstance(v, str):
        return [v] if v.strip() else []
    if isinstance(v, list):
        return [str(x).strip() for x in v if str(x).strip()]
    return []


# ---------------------------------------------------------------- 颜色（从上游主题 CSS 推导页面配色）
def parse_hex(color):
    if not color:
        return None
    c = color.strip().lower()
    m = re.fullmatch(r"#([0-9a-f]{3})", c)
    if m:
        return tuple(int(ch * 2, 16) for ch in m.group(1))
    m = re.fullmatch(r"#([0-9a-f]{6})", c)
    if m:
        h = m.group(1)
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    m = re.fullmatch(r"rgba?\(([^)]+)\)", c)
    if m:
        parts = [p.strip() for p in m.group(1).replace("/", ",").split(",")]
        try:
            return tuple(max(0, min(255, int(float(p)))) for p in parts[:3])
        except ValueError:
            return None
    named = {"black": (0, 0, 0), "white": (255, 255, 255)}
    return named.get(c)


def to_hex(rgb):
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(round(v)))) for v in rgb)


def mix(c1, c2, t):
    return tuple(c1[i] + (c2[i] - c1[i]) * t for i in range(3))


def luminance(rgb):
    return (0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]) / 255.0


def split_rules(css):
    """极简 CSS 规则切分：[(selector, body)]，@media 等块整体算一条（body 为内部 CSS 文本）"""
    src = re.sub(r"/\*[\s\S]*?\*/", "", css or "")
    rules = []
    i = 0
    while True:
        brace = src.find("{", i)
        if brace < 0:
            break
        prelude = src[i:brace].strip()
        depth = 0
        end = -1
        for j in range(brace, len(src)):
            if src[j] == "{":
                depth += 1
            elif src[j] == "}":
                depth -= 1
                if depth == 0:
                    end = j
                    break
        if end < 0:
            break
        rules.append((prelude, src[brace + 1:end]))
        i = end + 1
    return rules


def decl_value(body, prop):
    m = re.search(r"(?:^|;|\s)%s\s*:\s*([^;]+)" % re.escape(prop), body or "", re.I)
    return m.group(1).strip() if m else ""


def theme_palette(css):
    """从上游主题 CSS 里推导页面级配色（背景/前景/边框/强调色）"""
    bg = fg = comment = keyword = string = None
    for selector, body in split_rules(css):
        sel = selector.lower()
        if "pre[class*=" in sel and bg is None:
            val = decl_value(body, "background") or decl_value(body, "background-color")
            if val and "none" not in val:
                bg = parse_hex(val)
        if "code[class*=" in sel and fg is None:
            fg = parse_hex(decl_value(body, "color"))
        if ".token.comment" in sel and comment is None:
            comment = parse_hex(decl_value(body, "color"))
        if ".token.keyword" in sel and keyword is None:
            keyword = parse_hex(decl_value(body, "color"))
        if ".token.string" in sel and string is None:
            string = parse_hex(decl_value(body, "color"))
    if fg is None:
        fg = (255, 255, 255) if (bg and luminance(bg) < 0.4) else (30, 30, 30)
    dark = luminance(fg) > 0.5
    if bg is None:
        bg = (30, 30, 30) if dark else (250, 250, 250)
    accent = keyword or string or comment or fg
    return {
        "bg": bg, "fg": fg,
        "muted": mix(fg, bg, 0.42),
        "faint": mix(fg, bg, 0.62),
        "border": mix(bg, fg, 0.20),
        "panel2": mix(bg, fg, 0.07),
        "code_bg": mix(bg, fg, 0.06),
        "accent": accent,
        "scheme": "dark" if luminance(bg) < 0.45 else "light",
    }


def page_palette_css(p):
    """页面级配色（只作用于 .markdown-body）：让主题包真的换掉正文/代码块配色。
    变量写在 .markdown-body 上——自定义属性靠继承生效，不需要提高优先级，
    也不会改写 documentElement 上的全局变量（TC-THEME-06）。"""
    accent = p["accent"]
    accent_soft = "rgba(%d, %d, %d, 0.14)" % accent
    return "\n".join([
        "/* 由 tools/pack_sync.py 从 prismjs %s 主题生成：正文/代码块页面级配色（仅 .markdown-body） */" % PRISM_VERSION,
        ".markdown-body {",
        "  --text: %s;" % to_hex(p["fg"]),
        "  --text-2: %s;" % to_hex(p["muted"]),
        "  --text-3: %s;" % to_hex(p["faint"]),
        "  --border: %s;" % to_hex(p["border"]),
        "  --panel-2: %s;" % to_hex(p["panel2"]),
        "  --code-bg: %s;" % to_hex(p["code_bg"]),
        "  --accent: %s;" % to_hex(accent),
        "  --accent-soft: %s;" % accent_soft,
        "  background: %s;" % to_hex(p["bg"]),
        "  color: %s;" % to_hex(p["fg"]),
        "  padding: 8px 16px;",
        "  border-radius: 10px;",
        "}",
        "/* 双类名是为了压过 html.dark 下的内置深色规则，保证深色模式下主题仍然生效 */",
        ".markdown-body.markdown-body pre.code-block code { color: %s; }" % to_hex(p["fg"]),
        "",
    ])


# ---------------------------------------------------------------- 包构建
def lang_plugin_json(lang, entry, component_code):
    zh = LANG_ZH.get(lang) or entry.get("title") or lang
    aliases = as_list(entry.get("alias"))
    requires = as_list(entry.get("require"))
    desc = "为代码块增加 %s 语法高亮。" % zh
    if aliases:
        desc += "别名：%s。" % " / ".join(aliases)
    return {
        "id": LANG_ID_PREFIX + lang,
        "name": "%s 语法高亮" % zh,
        "version": PACK_VERSION,
        "type": "prism-lang",
        "main": "index.js",
        "language": lang,
        "aliases": aliases,
        "requires": requires,
        "description": desc,
        "descriptionEn": "%s syntax highlighting for fenced code blocks (prismjs %s)."
                         % (entry.get("title") or lang, PRISM_VERSION),
        "minApiVersion": MIN_API_VERSION,
        "source": "market",
        "badge": BADGE,
        "generated": {"source": "prismjs", "version": PRISM_VERSION,
                      "path": "components/prism-%s.js" % lang},
    }


def theme_plugin_json(name, entry, css):
    pal = theme_palette(css)
    zh = THEME_ZH.get(name) or (name.replace("prism-", "").title() + " 主题")
    scheme = pal["scheme"]
    return {
        "id": THEME_ID_PREFIX + name.replace("prism-", "").replace("prism", "default"),
        "name": "%s主题" % zh,
        "version": PACK_VERSION,
        "type": "css-theme",
        "main": "index.css",
        "scheme": scheme,
        "description": "正文与代码块配色主题（%s），只影响阅读区，不改顶栏/侧栏。"
                       % ("深色" if scheme == "dark" else "浅色"),
        "descriptionEn": "Reading-area color theme (prismjs %s / %s)." % (PRISM_VERSION, name),
        "minApiVersion": MIN_API_VERSION,
        "source": "market",
        "badge": BADGE,
        "generated": {"source": "prismjs", "version": PRISM_VERSION,
                      "path": "themes/%s.css" % name},
    }, pal


def manifest_entry(meta, sha, size_bytes, download):
    return {
        "id": meta["id"],
        "name": meta["name"],
        "version": meta["version"],
        "type": meta["type"],
        "description": meta["description"],
        "descriptionEn": meta["descriptionEn"],
        "source": "market",
        "badge": BADGE,
        "sha256": sha,
        "download": download,
        "sizeKb": max(1, int(round(size_bytes / 1024.0))),
        "minApiVersion": MIN_API_VERSION,
        "generated": meta["generated"],
        # 以下字段供商店 UI 展示（语言包 / 主题包）
        **({"language": meta["language"], "aliases": meta["aliases"], "requires": meta["requires"]}
           if meta["type"] == "prism-lang" else {"scheme": meta["scheme"]}),
    }


def build_packs(pkg_dir, url_base):
    """枚举上游组件 → 在内存里生成全部 zip 与清单条目。返回 (entries, zips, skipped)"""
    comp_dir = os.path.join(pkg_dir, "components")
    theme_dir = os.path.join(pkg_dir, "themes")
    comp_json = json.load(open(os.path.join(pkg_dir, "components.json"), encoding="utf-8"))
    languages = comp_json.get("languages", {})
    themes = comp_json.get("themes", {})
    license_text = ""
    lic_path = os.path.join(pkg_dir, "LICENSE")
    if os.path.exists(lic_path):
        license_text = open(lic_path, encoding="utf-8", errors="replace").read()

    entries, zips, skipped = [], [], []

    for lang in sorted(languages):
        if lang == "meta":
            continue
        if lang in BUILTIN_LANGS:
            skipped.append((LANG_ID_PREFIX + lang, "内置语言（prism 核心或 markdown.ts 已引入）"))
            continue
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", lang):
            skipped.append((LANG_ID_PREFIX + lang, "语言 id 含非法字符"))
            continue
        js_path = os.path.join(comp_dir, "prism-%s.js" % lang)
        if not os.path.exists(js_path):
            skipped.append((LANG_ID_PREFIX + lang, "上游缺少组件文件"))
            continue
        code = open(js_path, "r", encoding="utf-8", errors="replace").read()
        if not code.strip():
            skipped.append((LANG_ID_PREFIX + lang, "组件内容为空"))
            continue
        meta = lang_plugin_json(lang, languages.get(lang) or {}, code)
        files = [("plugin.json", json.dumps(meta, ensure_ascii=False, indent=2).encode("utf-8")),
                 ("index.js", code.encode("utf-8"))]
        if license_text:
            files.append(("LICENSE", license_text.encode("utf-8")))
        zips.append((meta, make_zip(files)))

    for name in sorted(themes):
        if name == "meta":
            continue
        css_path = os.path.join(theme_dir, "%s.css" % name)
        if not os.path.exists(css_path):
            skipped.append((THEME_ID_PREFIX + name, "上游缺少主题文件"))
            continue
        upstream = open(css_path, "r", encoding="utf-8", errors="replace").read()
        if not upstream.strip():
            skipped.append((THEME_ID_PREFIX + name, "主题内容为空"))
            continue
        meta, pal = theme_plugin_json(name, themes.get(name) or {}, upstream)
        css = page_palette_css(pal) + "\n/* ---- 上游 prismjs 主题 %s.css（运行时按 .markdown-body 前缀化） ---- */\n" % name + upstream
        files = [("plugin.json", json.dumps(meta, ensure_ascii=False, indent=2).encode("utf-8")),
                 ("index.css", css.encode("utf-8"))]
        if license_text:
            files.append(("LICENSE", license_text.encode("utf-8")))
        zips.append((meta, make_zip(files)))

    for meta, data in zips:
        fname = "%s-%s.zip" % (meta["id"], meta["version"])
        entries.append(manifest_entry(meta, sha256(data), len(data),
                                      "%s/%s" % (url_base.rstrip("/"), fname)))
    return entries, zips, skipped


def normalize_id(pid):
    return str(pid).replace("/", "__")


# ---------------------------------------------------------------- 清单合并
def merge_manifest(old, entries, keep_ids=None):
    """保留既有条目与原有顺序（含旧 38 条，不补 type）；生成条目原位替换，新增条目按 id 顺序追加；id 去重"""
    keep_ids = keep_ids or set()
    old_plugins = list(old.get("plugins") or [])
    old_gen = {p.get("id"): p for p in old_plugins if is_generated(p)}
    taken = {normalize_id(p.get("id")) for p in old_plugins if not is_generated(p)}
    built, added, updated, unchanged = {}, [], [], []
    for entry in entries:
        nid = normalize_id(entry["id"])
        if nid in taken:
            print("  [skip] %s: 清单里已存在同名 id" % entry["id"])
            continue
        taken.add(nid)
        prev = old_gen.get(entry["id"])
        if prev is None:
            added.append(entry["id"])
        elif prev.get("download") == entry["download"] and prev.get("name") == entry["name"] \
                and prev.get("version") == entry["version"] \
                and (prev.get("sha256") == entry["sha256"] or entry["id"] in keep_ids):
            unchanged.append(entry["id"])
            entry = prev  # 原样保留，避免无意义 diff
        else:
            updated.append(entry["id"])
        built[entry["id"]] = entry
    plugins, placed = [], set()
    for p in old_plugins:
        if is_generated(p):
            new = built.get(p.get("id"))
            if new is None:
                continue  # 上游已不再生成：按原语义从清单移除
            plugins.append(new)
            placed.add(p.get("id"))
        else:
            plugins.append(p)
    for entry in entries:
        if entry["id"] in built and entry["id"] not in placed:
            plugins.append(built[entry["id"]])
            placed.add(entry["id"])
    return plugins, added, updated, unchanged


def is_generated(entry):
    pid = str((entry or {}).get("id") or "")
    return pid.startswith(LANG_ID_PREFIX) or pid.startswith(THEME_ID_PREFIX)


def zip_contents_equal(path, data):
    """比较磁盘 zip 与新生 zip 的「解压后内容」是否一致（忽略压缩字节差异）。"""
    try:
        with zipfile.ZipFile(path) as a, zipfile.ZipFile(io.BytesIO(data)) as b:
            if a.namelist() != b.namelist():
                return False
            return all(a.read(n) == b.read(n) for n in a.namelist())
    except Exception:
        return False


def write_zips(zips, out_dir, skip_ids=None):
    skip_ids = skip_ids or set()
    os.makedirs(out_dir, exist_ok=True)
    written = 0
    for meta, data in zips:
        if meta["id"] in skip_ids:
            continue  # 内容一致：保留既有 zip 字节，避免跨平台压缩差异造成全量重写
        path = os.path.join(out_dir, "%s-%s.zip" % (meta["id"], meta["version"]))
        if os.path.exists(path):
            with open(path, "rb") as f:
                if f.read() == data:
                    continue  # 字节一致，不重写（保持 mtime 稳定）
        with open(path, "wb") as f:
            f.write(data)
        written += 1
    return written


# ---------------------------------------------------------------- 主流程
def run_sync(args):
    url = args.source_url or PRISM_TGZ_URL
    log("上游 prismjs@%s → %s" % (PRISM_VERSION, url))
    try:
        tgz = fetch(url)
    except Exception as e:
        log("下载失败：%s" % e)
        log("已放弃（清单未改动）")
        return 1
    if not tgz:
        log("下载为空，已放弃（清单未改动）")
        return 1
    tmp = tempfile.mkdtemp(prefix="pack_sync_")
    try:
        try:
            with tarfile.open(fileobj=io.BytesIO(tgz), mode="r:gz") as tar:
                tar.extractall(tmp)
        except Exception as e:
            log("解包失败：%s（清单未改动）" % e)
            return 1
        pkg_dir = os.path.join(tmp, "package")
        if not os.path.isdir(os.path.join(pkg_dir, "components")):
            log("上游包结构异常：缺少 components/（清单未改动）")
            return 1
        entries, zips, skipped = build_packs(pkg_dir, args.url_base)
        if not entries:
            log("没有生成任何包（清单未改动）")
            return 1
        manifest_path = os.path.abspath(args.manifest)
        old = {"version": "1.0.0", "plugins": []}
        if os.path.exists(manifest_path):
            try:
                old = json.load(open(manifest_path, encoding="utf-8"))
            except Exception as e:
                log("既有清单解析失败：%s（未改动）" % e)
                return 1
        out_dir = os.path.abspath(args.out_dir)
        # 内容一致的包保留既有 zip 字节与清单哈希：不同平台/不同 zlib 版本的压缩结果可能不同，
        # 但解压后的文件内容相同，不应触发全量重写与哈希变更。
        same_ids = set()
        for meta, data in zips:
            path = os.path.join(out_dir, "%s-%s.zip" % (meta["id"], meta["version"]))
            if os.path.exists(path) and zip_contents_equal(path, data):
                same_ids.add(meta["id"])
        plugins, added, updated, unchanged = merge_manifest(old, entries, same_ids)
        # 落盘：先包，后清单（任何一步异常都不写半成品清单）
        written = write_zips(zips, out_dir, same_ids)
        changed = json.dumps(plugins, ensure_ascii=False, sort_keys=False) != \
            json.dumps(old.get("plugins") or [], ensure_ascii=False, sort_keys=False)
        if changed:
            out = dict(old)
            out["version"] = old.get("version") or "1.0.0"
            out["plugins"] = plugins
            out["updatedAt"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            os.makedirs(os.path.dirname(manifest_path) or ".", exist_ok=True)
            indent = detect_indent(manifest_path)
            with open(manifest_path, "w", encoding="utf-8") as f:
                json.dump(out, f, ensure_ascii=False, indent=indent)
                f.write("\n")
            log("清单已更新：%s（总条目 %d）" % (manifest_path, len(plugins)))
        else:
            log("清单无变化（幂等：条目数 %d，sha256 未变）" % len(plugins))

        langs = [e for e in entries if e["type"] == "prism-lang"]
        themes = [e for e in entries if e["type"] == "css-theme"]
        log("语言包 %d 个 / 主题包 %d 个 / 跳过 %d 个" % (len(langs), len(themes), len(skipped)))
        log("新增 %d 条，更新 %d 条，未变 %d 条，重写 zip %d 个"
            % (len(added), len(updated), len(unchanged), written))
        if skipped:
            print("  跳过明细：")
            for pid, why in skipped:
                print("    - %s: %s" % (pid, why))
        # 自检：磁盘 zip 的 sha256 必须与清单一致
        bad = verify_entries(plugins, os.path.abspath(args.out_dir))
        if bad:
            log("自检失败：%d 个条目与磁盘 zip 不一致（%s）" % (len(bad), ", ".join(bad[:3])))
            return 1
        log("自检通过：清单 sha256 与磁盘 zip 一致")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def verify_entries(plugins, out_dir):
    """返回与磁盘 zip 不一致的条目 id 列表"""
    bad = []
    for p in plugins:
        if not is_generated(p):
            continue
        path = os.path.join(out_dir, "%s-%s.zip" % (p["id"], p.get("version") or PACK_VERSION))
        if not os.path.exists(path):
            bad.append(p["id"])
            continue
        with open(path, "rb") as f:
            if sha256(f.read()) != p.get("sha256"):
                bad.append(p["id"])
    return bad


def run_verify(args):
    manifest_path = os.path.abspath(args.manifest)
    if not os.path.exists(manifest_path):
        log("清单不存在：%s" % manifest_path)
        return 1
    plugins = json.load(open(manifest_path, encoding="utf-8")).get("plugins") or []
    gen = [p for p in plugins if is_generated(p)]
    bad = verify_entries(gen, os.path.abspath(args.out_dir))
    log("校验 %d 条生成包（目录 %s）" % (len(gen), os.path.abspath(args.out_dir)))
    if bad:
        log("不一致 %d 条：%s" % (len(bad), ", ".join(bad[:10])))
        return 1
    log("全部一致")
    return 0


def main():
    ap = argparse.ArgumentParser(description="prismjs 语言包/主题包入库流水线（幂等）")
    ap.add_argument("--manifest", default=DEFAULT_MANIFEST, help="清单路径（默认 plugins/manifest.json）")
    ap.add_argument("--out-dir", default=DEFAULT_OUT, help="zip 输出目录（默认 plugins/packs）")
    ap.add_argument("--url-base", default=PACK_URL_BASE, help="包下载地址前缀（写进清单 download 字段）")
    ap.add_argument("--source-url", default="", help="覆盖上游 tgz 地址（断网/坏源演练用）")
    ap.add_argument("--verify", action="store_true", help="只校验清单与磁盘 zip 的 sha256（不联网）")
    args = ap.parse_args()
    if args.verify:
        return run_verify(args)
    return run_sync(args)


if __name__ == "__main__":
    sys.exit(main())

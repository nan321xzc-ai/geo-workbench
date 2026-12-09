"""页面渲染（v2）：左侧导航 + 三级页面结构。

层级：
  一级  栏目页   工作台 / 问题库 / 运行记录 / 概览 / 缺口 / 诊断 / 草稿 / GEOFlow / 设置
  二级  页内切换 意图、批次、草稿状态的 Tab；设置页的子导航
  三级  详情页   批次详情 / 单条采集 / 草稿审核（顶部色带 + 返回 + 右侧信息栏）

样式与脚本在 ui_assets.py。所有链接都显式带 ?brand=，多标签页不会串品牌。
"""

from __future__ import annotations

import html
import json
import os
import re
import threading
import urllib.parse
from datetime import datetime

from . import charts
from .ui_assets import APP_JS, CSS

# 样式和脚本单独由 /assets/ 提供，浏览器缓存后翻页只传页面本身；改了内容版本号会变
import hashlib as _hashlib
ASSET_VER = _hashlib.sha1((CSS + APP_JS).encode("utf-8")).hexdigest()[:10]

# ------------------------------------------------------------------ 上下文

_ctx = threading.local()


def set_context(brand_key: str = "", path: str = "/", static: bool = False,
                role: str = "admin", auth: bool = False) -> None:
    """每个请求开始时由 server 调用（每个请求一个线程，threading.local 是安全的）。"""
    _ctx.brand = brand_key or ""
    _ctx.path = path or "/"
    _ctx.static = static
    _ctx.role = role or "admin"
    _ctx.auth = bool(auth)


def is_guest() -> bool:
    return getattr(_ctx, "role", "admin") == "guest"


def _bk() -> str:
    return getattr(_ctx, "brand", "") or ""


def _static() -> bool:
    return bool(getattr(_ctx, "static", False))


def L(path: str, **params) -> str:
    """站内链接：自动带上当前品牌。"""
    q = {k: v for k, v in params.items() if v not in (None, "", False)}
    if _bk() and "brand" not in q:
        q = {"brand": _bk(), **q}
    return path + ("?" + urllib.parse.urlencode(q) if q else "")


def _A(s: str) -> str:
    """操作类控件：导出的静态报告里不显示。"""
    return "" if _static() else s


# ------------------------------------------------------------------ 小工具

def esc(s) -> str:
    return html.escape(str(s if s is not None else ""), quote=True)


def ts(value: str) -> str:
    s = (value or "").strip()
    if "T" in s:
        s = s[:16].replace("T", " ")
    return s[:16]


def ts_short(value: str) -> str:
    s = ts(value)
    return s[5:] if len(s) >= 16 else s


def ago(value: str) -> str:
    try:
        t = datetime.fromisoformat((value or "")[:19])
    except ValueError:
        return ts_short(value)
    sec = (datetime.now() - t).total_seconds()
    if sec < 90:
        return "刚刚"
    if sec < 3600:
        return f"{int(sec // 60)} 分钟前"
    if sec < 86400:
        return f"{int(sec // 3600)} 小时前"
    if sec < 86400 * 7:
        return f"{int(sec // 86400)} 天前"
    return ts_short(value)


def _wc(text) -> int:
    """字数：去掉空白后的字符数，和前端计数一致。"""
    return len(re.sub(r"\s", "", text or ""))


def pct(v) -> int:
    return int(round(float(v or 0) * 100))


def badge(text, kind: str = "") -> str:
    return f'<span class="badge {kind}">{esc(text)}</span>'


def pbadge(p) -> str:
    p = (p or "P1").upper()
    return badge(p, p.lower() if p in ("P0", "P1", "P2") else "")


def sentiment_badge(s: str) -> str:
    return {"positive": badge("正面", "ok"), "negative": badge("负面", "bad")}.get(s or "", badge("中性"))


def cu(value, dec: int = 0, suffix: str = "") -> str:
    """数字滚动：没有 JS 时直接显示终值。"""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return esc(value)
    return f'<span data-count="{v}" data-dec="{dec}">{v:.{dec}f}</span>{esc(suffix)}'


def delta_html(now, prev, unit=" pt") -> str:
    if now is None or prev is None:
        return ""
    d = pct(now) - pct(prev)
    k = "up" if d > 0 else ("down" if d < 0 else "flat")
    sign = "+" if d > 0 else ("−" if d < 0 else "")
    return f'<span class="delta {k}">{sign}{abs(d)}{unit}</span>'


def jload(s, default):
    try:
        v = json.loads(s or "")
        return v if v is not None else default
    except (ValueError, TypeError):
        return default


def _hidden(**kw) -> str:
    kw.setdefault("brand", _bk())
    return "".join(f'<input type="hidden" name="{esc(k)}" value="{esc(v)}">'
                   for k, v in kw.items() if v is not None)


def _next() -> str:
    return getattr(_ctx, "path", "/") or "/"


IC = {
    "back": '<svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.7"><path d="M10 3 5 8l5 5"/></svg>',
    "go": '<svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.7"><path d="m6 3 5 5-5 5"/></svg>',
    "play": '<svg width="11" height="11" viewBox="0 0 12 12"><path d="M3 1.8v8.4L10 6z" fill="currentColor"/></svg>',
    "bin": '<svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M2.5 4h11M6 4V2.5h4V4M4 4l.7 9.5h6.6L12 4"/></svg>',
    "ok": '<svg width="30" height="30" viewBox="0 0 24 24" fill="none" style="stroke:var(--on-ok)" stroke-width="3"><path d="m5 12.5 4.5 4.5L19 7.5"/></svg>',
    "check": '<svg width="12" height="12" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2"><path d="m3 8.5 3 3L13 4.5"/></svg>',
    "x": '<svg width="11" height="11" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2"><path d="m4 4 8 8M12 4l-8 8"/></svg>',
    "search": '<svg width="15" height="15" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6"><circle cx="7" cy="7" r="4.5"/><path d="M10.5 10.5 14 14"/></svg>',
    "moon": '<svg width="15" height="15" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M13.5 9.6A5.6 5.6 0 0 1 6.4 2.5a5.6 5.6 0 1 0 7.1 7.1z"/></svg>',
    "sun": '<svg width="15" height="15" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6"><circle cx="8" cy="8" r="3"/><path d="M8 1.5v1.6M8 12.9v1.6M1.5 8h1.6M12.9 8h1.6M3.4 3.4l1.1 1.1M11.5 11.5l1.1 1.1M3.4 12.6l1.1-1.1M11.5 4.5l1.1-1.1"/></svg>',
    "auto": '<svg width="15" height="15" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6"><rect x="1.8" y="2.5" width="12.4" height="8.6" rx="1.5"/><path d="M5.5 13.8h5M8 11.1v2.7"/></svg>',
    "menu": '<svg width="18" height="18" viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M3 5h12M3 9h12M3 13h12"/></svg>',
}

INTENT_CN = {"discovery": "发现型", "comparison": "对比型",
             "method": "方法型", "trust": "信任型", "purchase": "购买型"}
INTENT_TIP = {
    "discovery": "用户还不知道要买谁，先问“哪个好”",
    "comparison": "已经圈定几个品牌，让 AI 帮他比",
    "method": "已经决定要装，问“怎么做、注意什么”",
    "trust": "心里有倾向，但在确认“靠不靠谱”",
    "purchase": "已经决定买，问“在哪买、多少钱、怎么下单”",
}
SOURCE_CN = {"seed": "预置", "llm": "AI 生成", "manual": "手动添加"}
TRIGGER_CN = {"manual": "手动", "scheduled": "定时", "single": "单条"}
DRAFT_CN = {"pending": ("待审", "warn"), "approved": ("已通过", "ok"),
            "published": ("已发布", "ok"), "archived": ("归档", "")}
DRAFT_STATES = [("pending", "待审", "warn"), ("approved", "已通过", "ok"),
                ("published", "已发布", "ok"), ("archived", "归档", "")]
CHANNEL_STYLE = {
    "知乎": "长文论证：先给判断，再分点展开",
    "什么值得买": "清单比价：结论放前面，列参数",
    "头条": "资讯短段：一句一段，标题直给",
    "小红书": "口语化、多换行",
    "Reddit": "first-person, plain English",
}
INTENT_STYLE = CHANNEL_STYLE   # 兼容旧名
JOB_CN = {"pipeline": "采集", "drafts": "出草稿", "audit": "站内自检", "push": "推送稿件",
          "push-tasks": "建任务", "questions": "生成问题", "llms": "生成 llms.txt"}

THEMES = {"dark": "深色", "light": "浅色", "system": "跟随系统"}
DEFAULT_THEME = "dark"

NAV = [
    ("监测", [("", "工作台", "/", None), ("prompts", "问题库", "/prompts", "prompts"),
             ("batches", "运行记录", "/batches", "live"), ("overview", "概览", "/overview", None)]),
    ("分析", [("gaps", "缺口", "/gaps", None), ("diagnosis", "诊断", "/diagnosis", None),
             ("citations", "AI 信源", "/citations", None)]),
    ("内容", [("drafts", "草稿", "/drafts", "pending"), ("geoflow", "GEOFlow", "/geoflow", None)]),
    ("系统", [("settings", "设置", "/settings", None)]),
]


# ------------------------------------------------------------------ 外框

def _theme_switch(theme: str) -> str:
    """侧栏的主题切换。有 JS 时就地切换（带圆形展开动画），没有 JS 时提交表单换。"""
    btns = "".join(
        f'<button name="theme" value="{k}" aria-pressed="{"true" if k == theme else "false"}" '
        f'title="{esc(v)}主题" aria-label="{esc(v)}主题">{IC[icon]}</button>'
        for k, v, icon in (("dark", "深色", "moon"), ("light", "浅色", "sun"), ("system", "跟随系统", "auto")))
    return (f'<div class="themesw"><span>外观</span>'
            f'<form method="post" action="/actions/theme">{_hidden(next=_next())}{btns}</form></div>')


def _account() -> str:
    if not getattr(_ctx, "auth", False):
        return ""
    guest = is_guest()
    return (f'<div class="acct"><i class="dot{"" if guest else " on"}"></i>'
            f'<span>{"访客 · 只读" if guest else "管理员"}</span>'
            f'<form method="post" action="/logout"><button class="btn sm ghost">退出</button></form></div>')


def _sidebar(active, brands, current, counts, status, theme=DEFAULT_THEME) -> str:
    counts = counts or {}
    links = ['<div class="ind" id="navInd"></div>']
    for group, items in NAV:
        links.append(f'<div class="ng">{esc(group)}</div>')
        for key, label, path, extra in items:
            tail = ""
            if extra == "prompts" and counts.get("prompts") is not None:
                tail = f'<em>{counts["prompts"]}</em>'
            elif extra == "pending" and counts.get("pending"):
                tail = f'<em class="warn">{counts["pending"]}</em>'
            elif extra == "live":
                tail = f'<i class="live{" on" if counts.get("live") else ""}" id="navLive"></i>'
            links.append(f'<a class="{"on" if key == active else ""}" href="{esc(L(path))}">{esc(label)}{tail}</a>')

    if brands and len(brands) > 1:
        opts = "".join(f'<option value="{esc(b["key"])}"{" selected" if b["key"] == current else ""}>'
                       f'{esc(b["name"])}</option>' for b in brands)
        brand_html = (f'<label class="brandbox"><span>当前品牌</span>'
                      f'<select id="brandSel" aria-label="当前品牌">{opts}</select></label>')
    elif brands:
        brand_html = f'<div class="brandbox"><span>当前品牌</span><b>{esc(brands[0]["name"])}</b></div>'
    else:
        brand_html = ""

    sch = (status or {}).get("schedule") or {}
    on = bool(sch.get("enabled"))
    every = int(float(sch.get("every_hours") or 24))
    sb = sch.get("brand") or ""
    sb_name = "全部品牌" if sb == "*" else next((b["name"] for b in brands or [] if b["key"] == sb),
                                              (brands[0]["name"] if brands else "第一个品牌"))
    nxt = ts_short(sch.get("next_at") or "") if on else ""
    if is_guest():
        btn = ""
    if on:
        sub = f'每 {every} 小时 · 下次 {esc(nxt or "—")}<br>跑「{esc(sb_name)}」{" + 出草稿" if sch.get("full") else ""}'
        btn = (f'<form method="post" action="/actions/schedule">{_hidden(op="off", next=_next())}'
               f'<button class="btn sm">关闭</button></form>')
    else:
        sub = "开启后按间隔自动跑一轮"
        btn = "" if is_guest() else '<button class="btn sm" data-act="sched-open" type="button">开启</button>'
    bopts = "".join(f'<option value="{esc(b["key"])}"{" selected" if b["key"] == (sb or current) else ""}>{esc(b["name"])}</option>'
                    for b in brands or [])
    if brands and len(brands) > 1:
        bopts += f'<option value="*"{" selected" if sb == "*" else ""}>全部品牌（依次跑）</option>'
    hopts = "".join(f'<option value="{h}"{" selected" if h == every else ""}>每 {h} 小时</option>'
                    for h in (6, 12, 24, 48))
    pop = (f'<form class="pop" id="schedPop" method="post" action="/actions/schedule" role="dialog" aria-label="定时设置">'
           f'{_hidden(op="on", next=_next())}'
           f'<label for="schedEvery">间隔</label><select id="schedEvery" name="every_hours">{hopts}</select>'
           f'<label for="schedBrand">跑哪个品牌</label><select id="schedBrand" name="sbrand">{bopts}</select>'
           f'<label for="schedFull">范围</label><select id="schedFull" name="full">'
           f'<option value="0"{"" if sch.get("full") else " selected"}>只采集和分析</option>'
           f'<option value="1"{" selected" if sch.get("full") else ""}>采集 + 出草稿</option></select>'
           f'<div class="note">关掉服务窗口后定时就停了；要长期跑，请用 Windows 计划任务。</div>'
           f'<div style="display:flex;gap:8px;margin-top:12px"><button class="btn primary sm">开启定时</button>'
           f'<button class="btn sm ghost" type="button" data-act="sched-cancel">取消</button></div></form>')
    sched = (f'<div class="sched" id="sched"><div class="sc-row"><i class="dot{" on" if on else ""}"></i>'
             f'<span>定时</span><b>{"开" if on else "关"}</b>{btn}</div>'
             f'<div class="sc-next">{sub}</div>{pop}</div>')

    return (f'<aside class="side" id="side"><a class="logo" href="{esc(L("/"))}"><i>G</i><div><b>GEO 工作台</b>'
            f'<small>本地 · 数据在 data/geo.db</small></div></a>{brand_html}'
            f'<nav id="nav" aria-label="主导航">{"".join(links)}</nav>{sched}{_theme_switch(theme)}{_account()}'
            f'<div class="side-foot">Ctrl K 搜索 · / 也可以</div></aside>'
            f'<div class="smask" id="smask" data-act="menu"></div>')


def _crumbs(group, crumbs, title) -> str:
    crumbs = crumbs or [(title, None)]
    out = [f'<span class="g">{esc(group)}</span><span class="sep">/</span>'] if group else []
    for i, (label, href) in enumerate(crumbs):
        if i < len(crumbs) - 1 and href:
            out.append(f'<a href="{esc(href)}">{esc(label)}</a><span class="sep">/</span>')
        else:
            out.append(f'<span class="cur">{esc(label)}</span>')
    return "".join(out)


def _group_of(active: str) -> str:
    for g, items in NAV:
        if any(k == active for k, *_ in items):
            return g
    return ""


def layout(title: str, body: str, active: str = "", brands=None, current: str = "",
           subtitle: str = "", q: str = "", nav_off: bool = False, status: dict | None = None,
           crumbs=None, group: str | None = None, parent: str = "", flash: dict | None = None,
           watch: int = 0, counts: dict | None = None, theme: str = DEFAULT_THEME) -> str:
    theme = theme if theme in THEMES else DEFAULT_THEME
    if nav_off:
        # 导出的报告发给别人看：跟着看的人的系统走
        return f"""<!doctype html>
<html lang="zh-CN" data-theme="system"><head><meta charset="utf-8">
<meta name="color-scheme" content="dark light">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)} · GEO 工作台</title><style>{CSS}</style></head>
<body class="static"><div class="main">
<div class="rep-h">GEO 工作台导出 · {esc(datetime.now().strftime("%Y-%m-%d %H:%M"))} · {esc(subtitle) if subtitle and "<" not in subtitle else ""}</div>
<main id="view">{body}</main>
<div class="foot">数据来自本地 SQLite（data/geo.db）· 指标口径见 README</div></div>
<script>{APP_JS}</script></body></html>"""

    grp = _group_of(active) if group is None else group
    flash_attr = esc(json.dumps(flash, ensure_ascii=False)) if flash else ""
    return f"""<!doctype html>
<html lang="zh-CN" data-theme="{theme}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="dark light">
<title>{esc(title)} · GEO 工作台</title>
<link rel="stylesheet" href="/assets/app.css?v={ASSET_VER}"></head>
<body data-brand="{esc(current or _bk())}" data-parent="{esc(parent)}" data-flash="{flash_attr}" data-watch="{int(watch or 0)}" data-role="{"guest" if is_guest() else "admin"}">
<div class="app">
{_sidebar(active, brands or [], current or _bk(), counts, status, theme)}
<div class="main">
<header class="topbar">
  <button class="btn icon ghost menu" data-act="menu" type="button" aria-label="打开导航">{IC["menu"]}</button>
  <nav class="crumbs" aria-label="当前位置">{_crumbs(grp, crumbs, title)}</nav>
  <div class="tb-r"><button class="search" data-act="cmdk" type="button" aria-label="搜索或跳转">{IC["search"]}
    <span class="t">搜索或跳转</span><kbd>Ctrl K</kbd></button></div>
</header>
<div class="jobstrip" id="jobstrip" aria-live="polite"><div class="in">
  <i class="pulse"></i><b id="jobKind">任务</b><span class="badge" id="jobBrand"></span>
  <span class="msg" id="jobMsg"></span><span class="pbar indet"><i id="jobBar"></i></span>
  <span class="num faint" id="jobPct" style="min-width:40px;text-align:right"></span>
</div></div>
{'<div class="robar"><b>只读演示</b><span>可以随便点开看，按钮不会真的执行；模型 Key 和 Token 已隐藏。</span></div>' if is_guest() else ""}
<main id="view">{body}</main>
<div class="foot">数据来自本地 SQLite（data/geo.db）· 指标口径见 README · v2 界面</div>
</div></div>
<div class="cmask" id="cmask"><div class="cmdk" role="dialog" aria-label="搜索或跳转">
  <input id="cmdIn" placeholder="搜索页面、问题、草稿、批次…" autocomplete="off">
  <div class="clist" id="clist"></div>
  <div class="cfoot">↑ ↓ 选择 · Enter 打开 · Esc 关闭</div></div></div>
<div class="cmask" id="confirmMask"><div class="dlg" role="alertdialog" aria-labelledby="confirmText">
  <b class="h2">确认一下</b><p id="confirmText"></p>
  <div class="row"><button class="btn ghost" id="confirmNo" type="button">取消</button>
  <button class="btn primary" id="confirmOk" type="button">确定</button></div></div></div>
<div class="toast" id="toast" role="status"><span id="toastMsg"></span><button id="toastAct" type="button"></button></div>
<script src="/assets/app.js?v={ASSET_VER}"></script>
</body></html>"""


# ------------------------------------------------------------------ 页头

def ph(eb: str, title: str, lead: str = "", actions: str = "") -> str:
    """一级页头。lead 是已转义的 HTML。"""
    return (f'<header class="ph"><div class="ph-t">{f"<div class=eb>{esc(eb)}</div>" if eb else ""}'
            f'<h1 class="h1">{esc(title)}</h1>{f"<p class=lead>{lead}</p>" if lead else ""}</div>'
            f'<div class="ph-a">{_A(actions)}</div></header>')


def dh(back_href: str, back_label: str, eb: str, title: str, meta: str = "", actions: str = "") -> str:
    """三级页头：整条色带 + 返回。"""
    return (f'<header class="dh"><div class="dh-in"><a class="back" href="{esc(back_href)}">{IC["back"]} 返回{esc(back_label)}</a>'
            f'<div class="dh-row"><div style="min-width:0"><div class="eb">{esc(eb)}</div>'
            f'<h1 class="h1s">{esc(title)}</h1><div class="metaRow">{meta}</div></div>'
            f'<div class="ph-a">{actions}</div></div></div></header>')


def tabs(group: str, items, cur: str) -> str:
    """二级：页内 Tab。items: [(key, label, count|None, href)]"""
    out = []
    for key, label, count, href in items:
        n = f'<span class="num">{count}</span>' if count is not None else ""
        out.append(f'<a class="tab{" on" if key == cur else ""}" href="{esc(href)}">{esc(label)}{n}</a>')
    return f'<div class="tabs" data-tabs="{esc(group)}">{"".join(out)}<span class="tind"></span></div>'


def kstrip(cells) -> str:
    """cells: [(label, value_html, sub_html)]"""
    return '<div class="kstrip">' + "".join(
        f'<div><span>{esc(k)}</span><b class="{"num" if not str(v).startswith("<b-txt>") else "txt"}">'
        f'{str(v).replace("<b-txt>", "")}</b><small>{s}</small></div>' for k, v, s in cells) + "</div>"


def _empty(msg: str) -> str:
    return f'<div class="empty">{esc(msg)}</div>'


def empty_box(title: str, text: str, actions: str = "") -> str:
    return (f'<section class="panel emptybox"><h2 class="h2">{esc(title)}</h2><p>{text}</p>'
            f'<div class="ph-a">{_A(actions)}</div></section>')


def run_form(prompt_counts: dict | None = None, label: str = "跑一轮", scope: str = "") -> str:
    pc = prompt_counts or {}
    act, miss = pc.get("active", 0), pc.get("miss", 0)
    sel = lambda v: " selected" if str(scope) == str(v) else ""  # noqa: E731
    opts = f'<option value="all"{sel("all")}>全部启用（{act} 条）</option>'
    if miss:
        opts += f'<option value="miss"{sel("miss")}>只跑没提到你的（{miss} 条）</option>'
    # 按五类意图分组：只跑某一类问题，更针对性地验证
    # 注意：循环变量不能用 label，否则会覆盖函数参数 label（按钮文字会变成最后一个意图名）
    groups = ""
    for k, intent_name in INTENT_CN.items():
        n = pc.get(k, 0)
        if n:
            groups += f'<option value="intent:{k}"{sel("intent:" + k)}>{intent_name}（{n} 条）</option>'
    if groups:
        opts += f'<optgroup label="按问题类型跑">{groups}</optgroup>'
    for n in (3, 6):
        if act > n:
            opts += f'<option value="{n}"{sel(n)}>只跑前 {n} 条</option>'
    off = "" if act else " disabled data-off"
    return (f'<form method="post" action="/actions/pipeline" class="split">{_hidden(next=_next())}'
            f'<select name="scope" aria-label="跑一轮的范围">{opts}</select>'
            f'<button class="btn primary" data-kind="pipeline"{off}>{esc(label)}</button></form>')


def kpi(label: str, value: str, sub: str = "") -> str:   # 兼容旧接口
    return (f'<div class="panel"><div class="lbl">{esc(label)}</div>'
            f'<div class="num" style="font-size:28px;font-weight:600">{esc(value)}</div>'
            f'<div class="faint" style="font-size:12px">{esc(sub)}</div></div>')


# ------------------------------------------------------------------ 共用：批次表

def _batch_ok(b) -> int:
    return max(0, int(b.get("prompt_count") or 0) - int(b.get("error_count") or 0))


def batch_rate(b):
    ok = _batch_ok(b)
    return (int(b.get("mentioned_count") or 0) / ok) if ok else None


def _batch_status(b) -> str:
    st = b.get("status")
    note = b.get("note") or ""
    if st == "running":
        return badge("运行中", "warn")
    if st == "done":
        return badge("完成 · 有出错", "warn") if int(b.get("error_count") or 0) else badge("完成", "ok")
    if "中断" in note:
        return badge("中断")
    return badge("出错", "bad")


BATCH_HEAD = ('<thead><tr><th>批次</th><th>触发</th><th class="r">查询</th><th class="r">提及</th>'
              '<th class="r">提及率</th><th class="r">错误</th><th class="r">耗时</th><th>开始时间</th>'
              '<th>状态</th><th></th></tr></thead>')


def batch_rows(batches) -> str:
    if not batches:
        return '<tr><td colspan="10" class="empty">还没有运行记录</td></tr>'
    out = []
    for b in batches:
        r = batch_rate(b)
        e = int(b.get("error_count") or 0)
        note = b.get("note") or ""
        href = L(f"/batch/{b['id']}")
        out.append(
            f'<tr data-href="{esc(href)}"><td class="num"><a class="qlink" href="{esc(href)}">#{b["id"]}</a></td>'
            f'<td>{badge(TRIGGER_CN.get(b.get("trigger"), b.get("trigger") or "—"))}</td>'
            f'<td class="r num">{int(b.get("prompt_count") or 0)}</td>'
            f'<td class="r num">{int(b.get("mentioned_count") or 0)}</td>'
            f'<td class="r num">{f"{pct(r)}%" if r is not None else "—"}</td>'
            f'<td class="r num{" bad-t" if e else ""}">{e}</td>'
            f'<td class="r num">{float(b.get("duration_s") or 0):.0f}s</td>'
            f'<td class="num muted">{esc(ts_short(b.get("started_at")))}</td>'
            f'<td>{_batch_status(b)}{f"<div class=note>{esc(note[:80])}</div>" if note else ""}</td>'
            f'<td class="r"><span class="go">{IC["go"]}</span></td></tr>')
    return "".join(out)


# ------------------------------------------------------------------ 一级：工作台

def brand_note_box(brand: dict) -> str:
    """品牌身份声明条：用于讲清自有官网、与其他同名品牌的关系，避免混淆。"""
    note = (brand or {}).get("site_note") or ""
    site = (brand or {}).get("site") or ""
    if not note and not site:
        return ""
    site_html = (f'<a href="{esc(site)}" target="_blank" rel="noreferrer">{esc(re.sub(r"^https?://", "", site))}</a>'
                 if site else "")
    note_html = f'<div style="margin-top:4px">{esc(note)}</div>' if note else ""
    return (f'<div class="panel src" style="border-color:rgba(240,184,90,.45);margin:0 0 16px">'
            f'<b>自有官网：{site_html}</b>{note_html}</div>')


def workbench_page(data: dict, job=None, history=None) -> str:
    brand = data["brand"]
    s = data.get("stats") or {}
    pc = data.get("prompt_counts") or {}
    counts = data.get("draft_counts") or {}
    series = data.get("series") or []
    batches = data.get("batches") or []
    angles = data.get("angles") or []
    audit = data.get("audit")
    pending = counts.get("pending", 0)
    approved = counts.get("approved", 0)

    if not s.get("runs"):
        lead = "还没有采集数据。先跑一轮：系统会拿问题库里的问题去问 AI，再统计你被提到的情况。"
        acts = ""
        body = empty_box(
            "从这里开始",
            (f'问题库里有 {pc.get("active", 0)} 条启用的问题。'
             + ("" if pc.get("active") else f'先去<a href="{esc(L("/prompts"))}">问题库</a>加几条，或者用 AI 生成。')
             + '<br>只想先看看效果？在命令行跑 <code>python -m geo init --demo</code> 铺演示数据。'),
            run_form(pc, "跑第一轮") if pc.get("active") else f'<a class="btn primary" href="{esc(L("/prompts"))}">去问题库</a>')
        return f'<div class="page">{ph("监测 · 首页", brand["name"] + " · 工作台", esc(lead), acts)}{body}</div>'

    now = series[-1]["v"] if series else s.get("rate", 0)
    prev = series[-2]["v"] if len(series) > 1 else None
    if prev is None:
        lead = f"累计 {s.get('runs', 0)} 次回答里，有 {pct(s.get('rate'))}% 提到了你。"
    else:
        d = pct(now) - pct(prev)
        lead = (f"提及率比上一{'批' if data.get('series_kind') == 'batch' else '天'}"
                + (f"高 {d} 个点。" if d > 0 else (f"低 {-d} 个点，先看看是哪几条掉了。" if d < 0 else "持平。")))
    low = data.get("lowest_intent")
    if low:
        lead += f" 目前最缺你的是{INTENT_CN.get(low[0], low[0])}问题（{pct(low[1])}%）。"

    last = series[-1] if series else None
    unit = "批" if data.get("series_kind") == "batch" else "天"
    last_lbl = (f"最近一批（批次 #{last['id']}）" if last and last.get("id") else f"最近一{unit}") if last else "累计"
    ctx_txt = ""
    if last and last.get("n"):
        ctx_txt = f'{last.get("m", 0)} / {last["n"]} 次回答提到你'
    metric = (
        f'<section class="panel metric"><div class="lbl">提及率 · {esc(last_lbl)}</div>'
        f'<div class="big num">{cu(pct(now))}<small>%</small></div>'
        f'<div class="dl">{delta_html(now, prev)}'
        f'<span class="muted">{f"较上一{unit} {pct(prev)}% · " if prev is not None else ""}{esc(ctx_txt)}</span></div>'
        f'{charts.spark([p["v"] for p in series])}'
        f'<div class="mini"><div><span>Share of Model</span><b class="num">{cu(pct(s.get("som")), 0, "%")}</b></div>'
        f'<div><span>平均位次</span><b class="num">{("#" + cu(s["avg_position"], 1)) if s.get("avg_position") else "—"}</b></div>'
        f'<div><span>站内就绪度</span><b class="num">{cu(s["score"]) if s.get("score") is not None else "—"}</b></div>'
        f'<div><span>累计样本</span><b class="num">{cu(s.get("runs", 0))}</b></div></div></section>')

    todos = []
    if pending:
        todos.append((L("/drafts/next"), badge(f"{pending} 篇", "warn"), "草稿等你审核，审完才能推给 GEOFlow", "开始审核"))
    if pc.get("miss"):
        todos.append((L("/prompts", miss=1), badge(f'{pc["miss"]} 条'), "问题最近一次没有提到你", "看问题"))
    # 「最近一批」看完整的一轮：单条运行只跑一个问题，拿来当进度和出错提醒都不准
    lb = next((b for b in batches if b.get("trigger") != "single"), batches[0] if batches else None)
    if lb and int(lb.get("error_count") or 0):
        todos.append((L(f"/batch/{lb['id']}"), badge(f'{lb["error_count"]} 条', "bad"),
                      f"批次 #{lb['id']} 有采集出错", "看原因"))
    if lb and lb.get("status") == "error" and not int(lb.get("error_count") or 0):
        todos.append((L(f"/batch/{lb['id']}"), badge("出错", "bad"), f"批次 #{lb['id']} 没跑完：{(lb.get('note') or '')[:30]}", "看原因"))
    if not audit:
        todos.append((L("/diagnosis"), badge("未测", "p1"), "还没做站内自检，判断不了是内容问题还是收录问题", "去诊断"))
    elif data.get("llms_missing"):
        todos.append((L("/diagnosis"), badge(f"{audit['score']:.0f} 分", "p1"), "站点缺 llms.txt，就绪度被扣分", "去诊断"))
    if approved and not pending:
        todos.append((L("/geoflow"), badge(f"{approved} 篇", "ok"), "已通过的草稿还没推给 GEOFlow", "去推送"))
    if not angles:
        todos.append((L("/gaps"), badge("—"), "还没有内容角度：跑完一轮会自动分析", "看缺口"))
    todo_html = "".join(
        f'<a class="todo-i" href="{esc(h)}">{b}<span class="t">{esc(t)}</span><em>{esc(a)}</em></a>'
        for h, b, t, a in todos[:5]) or '<p class="muted" style="padding:14px 4px">暂时没有要处理的事。</p>'
    todo = (f'<section class="panel"><h2 class="h2" style="margin-bottom:2px">待你处理</h2>'
            f'<p class="cap" style="margin-bottom:6px">按影响从大到小排</p>{todo_html}</section>')

    p0 = [a for a in angles if (a.get("priority") or "") == "P0"]
    steps = (
        f'<a class="step" href="{esc(L("/prompts"))}"><span class="no">01</span><span class="nm">提问库</span>'
        f'<span class="val">{pc.get("active", 0)} <small>条启用</small></span>'
        f'<span class="ds">{pc.get("miss", 0)} 条最近一次没提到你</span><span class="act">管理问题</span></a>'
        + (f'<a class="step" href="{esc(L("/batch/" + str(lb["id"])))}"><span class="no">02</span><span class="nm">运行</span>'
           f'<span class="val">#{lb["id"]}</span><span class="ds">{esc(ago(lb.get("started_at")))} · '
           f'{int(lb.get("prompt_count") or 0)} 条 · {int(lb.get("error_count") or 0)} 条出错</span>'
           f'<span class="act">看这一批</span></a>' if lb else
           f'<a class="step" href="{esc(L("/batches"))}"><span class="no">02</span><span class="nm">运行</span>'
           f'<span class="val">—</span><span class="ds">还没有批次记录</span><span class="act">运行记录</span></a>')
        + f'<a class="step" href="{esc(L("/gaps"))}"><span class="no">03</span><span class="nm">分析</span>'
          f'<span class="val">{len(angles)} <small>个角度</small></span>'
          f'<span class="ds">{esc(("P0：" + "、".join((a.get("angle") or "")[:10] for a in p0[:2])) if p0 else "暂无 P0 角度")}</span>'
          f'<span class="act">看缺口</span></a>'
        + f'<a class="step{" need" if pending else ""}" href="{esc(L("/drafts"))}"><span class="no">04</span>'
          f'<span class="nm">出稿 / 审核</span><span class="val">{pending} <small>篇待审</small></span>'
          f'<span class="ds">已通过 {approved} 篇，可推 GEOFlow</span>'
          f'<span class="act">{"去审核" if pending else "去草稿"}</span></a>')

    return f"""<div class="page">
{ph("监测 · 首页", brand["name"] + " · 工作台", esc(lead), run_form(pc))}
{brand_note_box(brand)}
<div class="hero">{metric}{todo}</div>
<section class="panel"><div class="sh"><div><h2 class="h2">闭环进度</h2><p>每一段现在到了哪里，点哪段就进哪段</p></div></div>
<div class="steps">{steps}</div></section>
<section class="panel"><div class="sh"><div><h2 class="h2">最近运行</h2><p>点一行看这一批的问与答</p></div>
<a class="btn sm" href="{esc(L("/batches"))}">全部运行记录</a></div>
<div class="tbl"><table>{BATCH_HEAD}<tbody>{batch_rows(batches[:5])}</tbody></table></div></section>
</div>"""


# ------------------------------------------------------------------ 一级：问题库

def _latest_cell(r) -> str:
    if not r.get("run_id"):
        return badge("还没跑")
    if r.get("run_status") and r["run_status"] != "ok":
        return badge("出错", "bad") + f'<div class="note bad-t">{esc((r.get("run_error") or "")[:60])}</div>'
    if r.get("mentioned"):
        pos = f' · 第 {int(r["position"])} 位' if r.get("position") else ""
        return badge("提及" + pos, "ok") + " " + sentiment_badge(r.get("sentiment"))
    return badge("未提及")


def prompts_page(rows: list[dict], brand: dict, intent: str = "all",
                 counts: dict | None = None, miss: bool = False, fresh: int = 0,
                 prompt_counts: dict | None = None, channels: list[str] | None = None,
                 scope: str = "") -> str:
    counts = counts or {}
    pc = prompt_counts or {}
    items = [("all", "全部", counts.get("all", 0), L("/prompts", miss=1 if miss else None))]
    items += [(k, v, counts.get(k, 0), L("/prompts", intent=k, miss=1 if miss else None)) for k, v in INTENT_CN.items()]
    items.append(("archived", "已归档", counts.get("archived", 0), L("/prompts", intent="archived")))
    sw = L("/prompts", intent=None if intent == "all" else intent, miss=None if miss else 1)
    lead = (f"用户会怎么问 AI，而不是你希望他们怎么问。启用的问题里有 {pc.get('miss', 0)} 条最近一次没提到你。"
            if pc.get("active") else "还没有启用的问题。照抄客服、社区里的原话最好。")
    add = _A(
        f'<div class="addrow">'
        f'<form method="post" action="/actions/prompt" class="grow">{_hidden(next=_next())}'
        f'<input type="text" name="text" required placeholder="用户会怎么问 AI？例如：工业网关选型要看哪些参数">'
        f'<select name="intent" aria-label="意图" title="这条新问题属于哪类">'
        + "".join(f'<option value="{k}" title="{esc(INTENT_TIP[k])}"{" selected" if k == intent else ""}>{v}</option>'
                  for k, v in INTENT_CN.items())
        + f'</select><button class="btn">添加</button></form><span class="or">或</span>'
        f'<form method="post" action="/actions/questions">{_hidden(next=_next())}'
        f'<input type="number" name="count" value="8" min="1" max="30" style="width:66px" aria-label="生成条数">'
        f'<button class="btn" data-kind="questions">用 AI 生成</button></form></div>')
    dedupe = _A(
        f'<form method="post" action="/actions/prompts-dedupe" class="inline" '
        f'data-confirm="会比对全部问题，把重复的归档（不删除，可随时启用回来）。继续？">'
        f'{_hidden(next=_next())}<button class="btn" data-kind="prompts">归档重复问题</button></form>')
    mine = _A(
        f'<form method="post" action="/actions/prompts-mine" class="inline">'
        f'{_hidden(next=_next())}'
        f'<span class="lbl">从真实搜索挖</span>'
        f'<input type="number" name="count" value="10" min="3" max="30" style="width:60px" '
        f'aria-label="挖几条">'
        f'<span class="lbl">条</span><button class="btn" data-kind="questions">去搜</button></form>')

    if rows:
        trs = []
        for i, r in enumerate(rows, 1):
            active = bool(r.get("active", 1))
            text = esc(r["text"])
            link = (f'<a class="qlink" href="{esc(L("/runs/" + str(r["run_id"])))}">{text}</a>' if r.get("run_id") else text)
            src = SOURCE_CN.get(r.get("source") or "", r.get("source") or "—")
            if r.get("archived_reason"):
                into = int(r.get("archived_into") or 0)
                src = f"{r.get('archived_reason')}" + (f" → 并入 #{into}" if into else "")
            ops = _A(
                f'<form method="post" action="/actions/run-prompt">{_hidden(prompt_id=r["id"], next=_next())}'
                f'<button class="btn sm icon" title="只跑这一条" aria-label="只跑这一条" data-kind="pipeline"'
                f'{"" if active else " disabled data-off"}>{IC["play"]}</button></form>'
                f'<form method="post" action="/actions/prompt-toggle">{_hidden(prompt_id=r["id"], next=_next())}'
                f'<button class="btn sm">{"停用" if active else "启用"}</button></form>'
                f'<form method="post" action="/actions/draft-question" class="askone">'
                f'{_hidden(prompt_id=r["id"], next=_next())}'
                f'<select name="channel" title="按这条问题出稿，发到哪个平台">'
                + "".join(f'<option value="{esc(c)}">{"知乎" if c == "知乎" else esc(c[:5])}</option>'
                          for c in (channels or ["知乎"]))
                + f'</select><button class="btn sm" data-kind="drafts" title="按这条问题生成一篇草稿">出稿</button></form>'
                f'<form method="post" action="/actions/prompt-delete" data-confirm="删除「{esc(r["text"][:24])}」？它的采集记录也会一起删掉，不能恢复。">'
                f'{_hidden(prompt_id=r["id"], next=_next())}'
                f'<button class="btn sm icon danger" title="删除" aria-label="删除">{IC["bin"]}</button></form>')
            trs.append(
                f'<tr class="{"" if active else "off"}{" fresh" if fresh and r["id"] == fresh else ""}">'
                f'<td><input type="checkbox" name="pid" value="{r["id"]}" form="bulkForm" '
                f'aria-label="选中第 {i} 条"></td>'
                f'<td class="idx num">{i}</td>'
                f'<td>{link}<div class="sub2">{esc(src)} · {esc((r.get("lang") or "zh").upper())}'
                f'{"" if active else (" · 已归档" if r.get("archived_reason") else " · 已停用")}</div></td>'
                f'<td><span class="badge ac" title="{esc(INTENT_TIP.get(r["intent"], ""))}">{esc(INTENT_CN.get(r["intent"], r["intent"]))}</span></td>'
                f'<td>{_latest_cell(r)}</td>'
                f'<td class="muted" style="font-size:var(--fs-label)">{esc((r.get("competitors") or "—").replace(",", "、")[:40])}</td>'
                f'<td class="r num">{int(r.get("n_mentions") or 0)} / {int(r.get("n_runs") or 0)}</td>'
                f'<td class="ops">{ops}</td></tr>')
        bulk = None if _static() else _A(
            f'<form method="post" action="/actions/prompt-bulk-delete" id="bulkForm" '
            f'data-confirm="删除选中的问题？它们的采集记录也会一起删掉，不能恢复。" '
            f'onsubmit="return (document.querySelectorAll(\'#qtable input[name=pid]:checked\').length?true:(alert(\'还没有选中任何问题\'),false))">'
            f'{_hidden(next=_next())}'
            f'<button class="btn sm danger" data-kind="prompts">删除选中的问题</button></form>')
        table = (f'<div class="tbl" id="qtable"><table><thead><tr>'
                 f'<th style="width:26px"><input type="checkbox" id="qall" title="全选" '
                 f'onchange="document.querySelectorAll(\'#qtable input[name=pid]\').forEach(function(c){{c.checked=this.checked}}.bind(this))"></th>'
                 f'<th>#</th><th style="width:34%">用户会怎么问</th><th>意图</th>'
                 f'<th>最近一次</th><th>AI 同时推荐了</th><th class="r">提及 / 查询</th><th>{"" if _static() else "操作"}</th></tr></thead>'
                 f'<tbody>{"".join(trs)}</tbody></table></div>')
    else:
        table = _empty("这个筛选下没有问题" if (intent != "all" or miss) else "还没有问题，用上面的输入框加，或者让 AI 生成一批")
        bulk = None

    # 批量操作条：选中问题后统一删除（checkbox 通过 form 属性关联到这里的表单）
    bulk_bar = (f'<div class="toolrow" style="margin-top:8px">{bulk}'
                f'<span class="faint" style="font-size:var(--fs-label)">'
                f'勾选左侧方框可批量删除；删除会连带删掉这些问题的采集记录</span></div>'
                if not _static() else "")
    return f"""<div class="page">
{ph("监测", "问题库", esc(lead), run_form(pc, scope=scope))}
<section class="panel">
{tabs("intent", items, intent)}
<div class="toolrow"><a class="switch{" on" if miss else ""}" href="{esc(sw)}"><i></i>只看没提到你的</a>
<span class="faint" style="font-size:var(--fs-label)">{esc(INTENT_TIP.get(intent, "五类意图：发现、对比、方法、信任、购买（离成交最近）"))}</span></div>
{add}
<div class="toolrow" style="margin-top:10px">{dedupe}{mine}<span class="faint" style="font-size:var(--fs-label)">重复的会归档，可在「已归档」里找回</span></div>
{bulk_bar}
{table}
</section></div>"""


# ------------------------------------------------------------------ 一级：运行记录

def batches_page(batches: list[dict], flt: str = "all", counts: dict | None = None,
                 jobs_hist: list[dict] | None = None, series=None, prompt_counts=None) -> str:
    counts = counts or {}
    items = [("all", "全部", counts.get("all", 0), L("/batches")),
             ("manual", "手动", counts.get("manual", 0), L("/batches", f="manual")),
             ("scheduled", "定时", counts.get("scheduled", 0), L("/batches", f="scheduled")),
             ("single", "单条", counts.get("single", 0), L("/batches", f="single")),
             ("bad", "有问题", counts.get("bad", 0), L("/batches", f="bad"))]
    series = series or []
    if len(series) >= 2:
        lead = f"共 {counts.get('all', 0)} 批。提及率从 {pct(series[0]['v'])}% 变到 {pct(series[-1]['v'])}%；有 {counts.get('bad', 0)} 批出过问题。"
    else:
        lead = f"共 {counts.get('all', 0)} 批，每次「跑一轮」或单条运行都会记一批。"
    hist = ""
    if jobs_hist:
        rows = "".join(
            f'<tr><td class="num muted">{esc(ts_short(h.get("created_at")))}</td>'
            f'<td>{esc(JOB_CN.get(h.get("kind"), h.get("kind")))}</td><td>{esc(h.get("brand_name") or h.get("brand_key") or "")}</td>'
            f'<td>{badge({"done": "完成", "error": "出错", "running": "运行中"}.get(h.get("status"), h.get("status")), {"done": "ok", "error": "bad", "running": "warn"}.get(h.get("status"), ""))}</td>'
            f'<td class="muted" style="font-size:var(--fs-label)">{esc((h.get("message") or "")[:90])}</td></tr>'
            for h in jobs_hist)
        hist = (f'<section class="panel"><details><summary>最近的后台任务（采集、出草稿、自检、推送都在这里留痕）</summary>'
                f'<div class="tbl" style="margin-top:12px"><table><thead><tr><th>时间</th><th>类型</th><th>品牌</th><th>状态</th>'
                f'<th>消息</th></tr></thead><tbody>{rows}</tbody></table></div></details></section>')
    return f"""<div class="page">
{ph("监测", "运行记录", esc(lead), run_form(prompt_counts))}
<section class="panel">{tabs("batch", items, flt)}
<div class="tbl"><table>{BATCH_HEAD}<tbody>{batch_rows(batches) if batches else '<tr><td colspan="10" class="empty">这个筛选下没有批次</td></tr>'}</tbody></table></div>
</section>{hist}</div>"""


# ------------------------------------------------------------------ 三级：批次详情

def _run_result(x) -> str:
    if (x.get("status") or "ok") != "ok":
        return badge("出错", "bad") + f'<div class="note">{esc((x.get("error") or "—")[:70])}</div>'
    if x.get("mentioned"):
        pos = f' · 第 {int(x["pos"])} 位' if x.get("pos") else ""
        return badge("提及" + pos, "ok")
    return badge("未提及")


def _batch_run_row(x) -> str:
    href = esc(L(f"/runs/{x['id']}"))
    return (f'<tr data-href="{href}"><td><a class="qlink" href="{href}">{esc(x.get("question"))}</a></td>'
            f'<td>{badge(INTENT_CN.get(x.get("intent"), x.get("intent") or "—"), "ac")}</td>'
            f'<td>{_run_result(x)}</td>'
            f'<td class="muted num">{esc((x.get("created_at") or "")[11:19])}</td>'
            f'<td class="r"><span class="go">{IC["go"]}</span></td></tr>')


def batch_page(batch: dict, runs: list[dict], brand: dict, prev: dict | None = None) -> str:
    n = int(batch.get("prompt_count") or 0)
    m = int(batch.get("mentioned_count") or 0)
    e = int(batch.get("error_count") or 0)
    r = batch_rate(batch)
    meta = (badge(TRIGGER_CN.get(batch.get("trigger"), batch.get("trigger") or "—")) + _batch_status(batch)
            + f'<span>开始于 <span class="num">{esc(ts(batch.get("started_at")))}</span></span>'
            + f'<span>耗时 <span class="num">{float(batch.get("duration_s") or 0):.0f}s</span></span>')
    failed = [x["prompt_id"] for x in runs if x.get("status") != "ok" and x.get("prompt_id")]
    acts = ""
    if failed:
        acts = (f'<form method="post" action="/actions/rerun">{_hidden(batch_id=batch["id"], next=_next())}'
                f'<button class="btn" data-kind="pipeline">重跑出错的 {len(failed)} 条</button></form>')
    rows = "".join(_batch_run_row(x) for x in runs) or '<tr><td colspan="5" class="empty">这一批没有记录</td></tr>'
    note = batch.get("note") or ""
    prev_txt = (delta_html(r, batch_rate(prev)) + f' 较批次 #{prev["id"]}') if prev and r is not None and batch_rate(prev) is not None else ""
    cells = [("查询", cu(n), "本批跑的问题数"), ("提及", cu(m), "提到你的回答"),
             ("提及率", (cu(pct(r), 0, "%") if r is not None else "—"), prev_txt or "不含出错的回答"),
             ("错误", f'<span class="{"bad-t" if e else ""}">{cu(e)}</span>', esc(note[:40]) if note else "没有出错")]
    return f"""<div class="page l3">
{dh(L("/batches"), "运行记录", "运行记录 · 批次详情", f"批次 #{batch['id']}：{n} 条查询，{m} 条提到你", meta, acts)}
<div class="l3body">{kstrip(cells)}
<div class="l3grid"><div class="l3main"><section class="panel"><div class="sh"><div><h2 class="h2">这一批的问与答</h2>
<p>点一行看 AI 的完整回答、品牌识别结果和检索来源</p></div></div>
<div class="tbl"><table><thead><tr><th style="width:56%">问题</th><th>意图</th><th>结果</th><th>时间</th><th></th></tr></thead>
<tbody>{rows}</tbody></table></div></section></div>
<aside class="l3side"><section class="panel"><h3 class="h3">这一批</h3>
<div class="kv"><span>触发方式</span><b>{esc(TRIGGER_CN.get(batch.get("trigger"), batch.get("trigger") or "—"))}</b></div>
<div class="kv"><span>模型</span><b class="num">{esc(runs[0].get("model") if runs else "—")}</b></div>
<div class="kv"><span>检索</span><b class="num">{esc(runs[0].get("search_provider") if runs else "—")}</b></div>
<div class="kv"><span>结束于</span><b class="num">{esc(ts(batch.get("finished_at")) or "—")}</b></div>
{f'<p class="note" style="margin-top:10px">{esc(note)}</p>' if note else ""}</section>
<section class="panel"><h3 class="h3">这一批之后</h3><p class="lbl" style="margin-bottom:12px">跑完会按全部回答更新缺口分析</p>
<a class="btn wide" href="{esc(L("/gaps"))}">看缺口结论</a></section></aside></div></div></div>"""


# ------------------------------------------------------------------ 三级：单条采集详情

def _highlight(text: str, selfs: list[str], comps: list[str]) -> str:
    t = esc(text)
    names = [(n, "self") for n in selfs if n] + [(n, "comp") for n in comps if n]
    names = sorted({(esc(n), k) for n, k in names}, key=lambda x: -len(x[0]))
    if not names:
        return t
    kind = {}
    for n, k in names:
        kind.setdefault(n.lower(), k)
    pat = re.compile("|".join(re.escape(n) for n, _ in names), re.I)
    return pat.sub(lambda m: f'<mark class="{kind.get(m.group(0).lower(), "comp")}">{m.group(0)}</mark>', t)


def _mention_row(m) -> str:
    who = badge("我方", "ok") if m.get("is_self") else badge(m.get("target"))
    pos = f' · 第 {int(m["first_position"])} 位' if m.get("first_position") else ""
    ctx = f'<div class="ctx">{esc((m.get("context") or "")[:180])}</div>' if m.get("context") else ""
    labels = jload(m.get("labels"), [])
    lab = f'<div class="note">标签：{esc("、".join(labels))}</div>' if labels else ""
    sent = sentiment_badge(m.get("sentiment")) if m.get("is_self") and m.get("mentioned") else ""
    return (f'<div class="ment">{who}<div class="body"><b>{esc(m.get("target"))}</b> '
            f'<span class="faint">×{int(m.get("mention_count") or 0)} 次{pos}</span>{ctx}{lab}</div>{sent}</div>')


def run_page(run: dict, mentions: list[dict], brand: dict, nav: dict | None = None) -> str:
    nav = nav or {}
    sources = jload(run.get("sources"), [])
    me = next((m for m in mentions if m.get("is_self")), None)
    yes = bool(me and me.get("mentioned"))
    ok = (run.get("status") or "ok") == "ok"
    comps_hit = [m for m in mentions if not m.get("is_self")]
    meta = (badge(INTENT_CN.get(run.get("intent"), run.get("intent") or "—"), "ac")
            + (badge("出错", "bad") if not ok else (badge("提及" + (f' · 第 {int(me["first_position"])} 位' if me and me.get("first_position") else ""), "ok") if yes else badge("未提及")))
            + (sentiment_badge(me.get("sentiment")) if yes else "")
            + f'<span class="num">{esc(run.get("model") or "—")} / {esc(run.get("search_provider") or "—")}</span>'
            + f'<span class="num">{esc(ts(run.get("created_at")))}</span>'
            + (f'<span>批次 <a href="{esc(L("/batch/" + str(run["batch_id"])))}">#{run["batch_id"]}</a></span>' if run.get("batch_id") else ""))
    pager = ""
    if nav.get("total"):
        pv, nx = nav.get("prev"), nav.get("next")
        pager = ('<div class="pager">'
                 + (f'<a class="btn sm" href="{esc(L(f"/runs/{pv}"))}">{IC["back"]} 上一条</a>' if pv else f'<button class="btn sm" disabled>{IC["back"]} 上一条</button>')
                 + f'<span class="pos num">{nav.get("pos")} / {nav.get("total")}</span>'
                 + (f'<a class="btn sm" href="{esc(L(f"/runs/{nx}"))}">下一条 {IC["go"]}</a>' if nx else f'<button class="btn sm" disabled>下一条 {IC["go"]}</button>')
                 + '</div>')

    run_one = _A(f'<form method="post" action="/actions/run-prompt">{_hidden(prompt_id=run.get("prompt_id"), next=_next())}'
                 f'<button class="btn {"primary" if not ok else ""} wide" data-kind="pipeline">{IC["play"]} 只跑这一条</button></form>')
    if not ok:
        main = (f'<section class="panel"><h2 class="h2">这一条没有拿到回答</h2>'
                f'<p class="muted" style="margin:8px 0 16px">{esc(run.get("error") or "未知错误")}</p>'
                f'<p class="lbl">可以单独重跑这一条，不影响同一批的其它结果。</p></section>')
    else:
        names = [m.get("target") for m in comps_hit]
        summary = (f"你排在第 {int(me['first_position'])} 位，同时被推荐的还有 {len(comps_hit)} 家" if yes and me.get("first_position")
                   else ("提到了你" + (f"，同时被推荐的还有 {len(comps_hit)} 家" if comps_hit else "") if yes
                         else ("没有提到你，被推荐的是 " + "、".join(names[:4]) if names else "没有提到你，也没识别到竞品")))
        ments = "".join(_mention_row(m) for m in mentions
                        if m.get("mentioned") or not m.get("is_self")) or _empty("没有识别到任何品牌")
        main = (f'<section class="panel hl-on" id="ansPanel"><div class="sh"><div><h2 class="h2">AI 回答</h2><p>{esc(summary)}</p></div>'
                f'<label class="switch"><input type="checkbox" id="hlToggle" checked><i></i>高亮品牌</label></div>'
                f'<div class="answer">{_highlight(run.get("answer") or "", [brand.get("name")] + list(brand.get("aliases") or []), list(brand.get("competitors") or []))}</div></section>'
                f'<section class="panel"><h2 class="h2" style="margin-bottom:6px">品牌识别结果</h2>{ments}</section>')

    src_html = "".join(
        f'<a class="srcitem" href="{esc(s.get("url"))}" target="_blank" rel="noreferrer"><b>{esc(s.get("title") or s.get("url"))}</b>'
        f'<span>{esc(s.get("url"))}</span></a>' for s in sources[:8]) or _empty("这一条没有检索结果")
    hist = nav.get("history") or []
    hist_html = ""
    if hist:
        cells = "".join(
            f'<a class="{"e" if h.get("status") != "ok" else ("m" if h.get("mentioned") else "")}{" cur" if h["id"] == run["id"] else ""}" '
            f'href="{esc(L("/runs/" + str(h["id"])))}" title="{esc(ts_short(h.get("created_at")))} · '
            f'{"出错" if h.get("status") != "ok" else ("提及" if h.get("mentioned") else "未提及")}">{"!" if h.get("status") != "ok" else ("✓" if h.get("mentioned") else "·")}</a>'
            for h in hist)
        hist_html = f'<p class="lbl" style="margin:12px 0 8px">这条问题最近 {len(hist)} 次（绿色 = 提到你）</p><div class="hist">{cells}</div>'
    return f"""<div class="page l3">
{dh(L(f"/batch/{run['batch_id']}") if run.get("batch_id") else L("/prompts"), f"批次 #{run['batch_id']}" if run.get("batch_id") else "问题库",
   "运行记录 · 采集详情", run.get("question") or "", meta, pager)}
<div class="l3body"><div class="l3grid"><div class="l3main">{main}</div>
<aside class="l3side"><section class="panel"><h3 class="h3">检索来源 · 模型看到的</h3>{src_html}
<p class="src">这是检索结果，不等于模型实际引用的来源</p></section>
<section class="panel"><h3 class="h3">这条问题</h3>
<div class="kv"><span>累计</span><b class="num">{int(nav.get("p_mentions") or 0)} / {int(nav.get("p_runs") or 0)} 次提及</b></div>
{hist_html}<div style="margin-top:14px">{run_one}</div></section></aside></div></div></div>"""


# ------------------------------------------------------------------ 一级：概览

def overview(d: dict, brand: dict, gaps: list[dict], recent: list[dict], series=None) -> str:
    if not d.get("total_runs"):
        return ('<div class="page">' + ph("监测", f"{brand['name']} · 概览")
                + empty_box("还没有数据", "先在工作台跑一轮采集，或者在命令行跑 <code>python -m geo init --demo</code> 看演示数据。",
                            f'<a class="btn primary" href="{esc(L("/"))}">回工作台</a>') + "</div>")
    trend = d.get("trend") or []
    unit = "天"
    pts = [(t["date"][5:], t["rate"]) for t in trend]
    ids = None
    if len(pts) < 2 and series and len(series) >= 2:
        # 只有一天的数据时按天画不出走势，改按批次
        unit = "批"
        pts = [(f'#{p["id"]}', p["v"]) for p in series]
        ids = [p["id"] for p in series]
    first, last = (pts[0][1], pts[-1][1]) if pts else (d["mention_rate"], d["mention_rate"])
    comps = d.get("competitors") or []
    self_runs = int(d.get("self_runs") or 0)
    top = comps[0] if comps else None
    if len(pts) >= 2:
        lead = f"{len(pts)} {unit}里提及率从 {pct(first)}% 变到 {pct(last)}%。"
    else:
        lead = f"累计 {d['total_runs']} 次回答里，{pct(d['mention_rate'])}% 提到了你。"
    if top and self_runs:
        ratio = top["runs"] / self_runs
        lead += (f"{top['name']} 被 {top['runs']} 次回答提到，是你的 {ratio:.1f} 倍。" if ratio > 1.05
                 else "你被提到的次数已经不比头部竞品少。")

    prev = pts[-2][1] if len(pts) > 1 else None
    cells = [
        ("提及率", cu(pct(d["mention_rate"]), 0, "%"), f'{self_runs} / {d["total_runs"]} 次回答提到你'),
        ("Share of Model", cu(pct(d["som"]), 0, "%"), "被推荐品牌中的份额"),
        ("平均出场位次", ("#" + cu(d["avg_position"], 1)) if d.get("avg_position") else "—", "越小越靠前"),
        ("样本量", cu(d["total_runs"]), f'{d.get("days", 0)} 天 · {d.get("prompts", 0)} 个问题'),
    ]
    line = charts.line_chart(pts, ids=ids)
    trend_title = (f"{len(pts)} {unit}里提及率{'上升' if pct(last) > pct(first) else ('下降' if pct(last) < pct(first) else '持平')}"
                   + (f"了 {abs(pct(last) - pct(first))} 个点" if pct(last) != pct(first) else "")) if len(pts) > 1 else "提及率趋势"
    mix = [(brand["name"], self_runs, True)] + [(c["name"], c["runs"]) for c in comps[:6]]
    mix.sort(key=lambda x: -x[1])
    comp_title = (f"{top['name']} 被提到 {top['runs']} 次，是你的 {top['runs'] / self_runs:.1f} 倍"
                  if top and self_runs and top["runs"] > self_runs else
                  (f"你被提到 {self_runs} 次，排在所有品牌前面" if top else "还没有识别到竞品"))
    site_dom = re.sub(r"^https?://(www\.)?", "", (brand.get("site") or "")).split("/")[0].lower()
    srcs = d.get("sources") or []
    total_src = sum(s["count"] for s in srcs) or 1
    src_title = (f"{srcs[0]['domain']} 是模型最常看到的来源，占 {srcs[0]['count'] / total_src:.0%}" if srcs else "还没有检索来源")
    src_items = [(s["domain"], s["count"], bool(site_dom) and site_dom in s["domain"]) for s in srcs[:7]]
    intents = d.get("intents") or []
    low = min(intents, key=lambda i: i["rate"]) if intents else None
    int_items = [(INTENT_CN.get(i["intent"], i["intent"]), pct(i["rate"]), False, i["rate"] < 0.25) for i in intents]
    sent = d.get("sentiment") or {}
    sent_line = " · ".join(f'{ {"positive": "正面", "neutral": "中性", "negative": "负面"}.get(k, k)} {v}'
                           for k, v in sorted(sent.items(), key=lambda kv: -kv[1])) or "—"

    insights = "".join(
        f'<div class="ins"><div>{pbadge(g.get("priority"))}</div><div><div class="d">{esc(g.get("dimension"))}</div>'
        f'<div class="t">{esc(g.get("insight"))}</div><div class="ev">{esc(" · ".join(jload(g.get("evidence"), [])))}</div></div></div>'
        for g in gaps if g.get("dimension") != "内容角度") or _empty("还没有缺口分析")
    rec = "".join(
        f'<tr data-href="{esc(L("/runs/" + str(r["id"])))}"><td><a class="qlink" href="{esc(L("/runs/" + str(r["id"])))}">{esc((r.get("question") or "")[:44])}</a></td>'
        f'<td>{badge(INTENT_CN.get(r.get("intent"), r.get("intent") or "—"), "ac")}</td>'
        f'<td>{badge("提及", "ok") if r.get("mentioned") else badge("未提及")}</td>'
        f'<td class="num muted">{esc(ts_short(r.get("created_at")))}</td></tr>'
        for r in recent) or '<tr><td colspan="4" class="empty">暂无</td></tr>'

    return f"""<div class="page">
{ph("监测", f"{brand['name']} · 概览", esc(lead))}
{kstrip(cells)}
<div class="grid2">
<section class="panel"><h2 class="h2">{esc(trend_title)}</h2><p class="cap">按{unit}汇总，悬停圆点看数值</p>{line}
<p class="src">来源：runs / mentions 表，只算成功拿到回答的采集{f" · 较上一{unit} " + delta_html(last, prev) if prev is not None else ""}</p></section>
<section class="panel"><h2 class="h2">{esc(comp_title)}</h2><p class="cap">每个品牌被多少次回答提到（紫色是你）</p>{charts.hbars(mix, " 次")}
<p class="src">来源：mentions 表，按品牌汇总</p></section></div>
<div class="grid2">
<section class="panel"><h2 class="h2">{esc(src_title)}</h2><p class="cap">检索结果里的域名分布：模型能看到的，不等于实际引用的</p>{charts.hbars(src_items, " 次")}
<p class="src">来源：runs.sources 字段{"（紫色是你的站点）" if any(x[2] for x in src_items) else ""}</p></section>
<section class="panel"><h2 class="h2">{esc((INTENT_CN.get(low["intent"], low["intent"]) + "问题最缺你，提及率 " + str(pct(low["rate"])) + "%") if low else "分意图提及率")}</h2>
<p class="cap">按问题意图分组的提及率，黄色是低于 25% 的</p>{charts.hbars(int_items, "%", 100)}
<p class="src">情感分布：{esc(sent_line)}</p></section></div>
<div class="grid2">
<section class="panel"><div class="sh"><div><h2 class="h2">这一轮的缺口结论</h2><p>竞品靠什么被推荐</p></div>
{_A(f'<a class="btn sm" href="{esc(L("/gaps"))}">看完整缺口</a>')}</div>{insights}</section>
<section class="panel"><h2 class="h2" style="margin-bottom:12px">最近采集</h2>
<div class="tbl"><table style="min-width:480px"><thead><tr><th>问题</th><th>意图</th><th>结果</th><th>时间</th></tr></thead><tbody>{rec}</tbody></table></div></section>
</div></div>"""


# ------------------------------------------------------------------ 一级：缺口

PLATFORM_LABEL = {"qwen": "通义千问", "kimi": "Kimi", "doubao": "豆包", "glm": "智谱"}


def citations_page(st: dict, brand: dict) -> str:
    rows = st.get("rows") or []
    plats = st.get("platforms") or {}
    site = st.get("site") or ""
    form = _A(f'<form method="post" action="/actions/citations" class="inline">{_hidden(next=_next())}'
              f'<select name="limit" aria-label="题数"><option value="10">10 题</option>'
              f'<option value="20">20 题</option><option value="200">全部</option></select> '
              f'<button class="btn primary" data-kind="citations">开始检测</button></form>')
    lead = "让各 AI 平台用自带联网搜索回答问题库里的问题，记下它们实际引用了哪些网页。被引用多的网站，就是值得投稿的地方。"
    if not rows:
        return ('<div class="page">' + ph("分析", "AI 信源", esc(lead), form)
                + empty_box("还没有检测记录", "点右上角「开始检测」，先跑 10 题看看。", "") + "</div>")
    cards = ""
    for p, d in plats.items():
        n = d["n"] or 1
        top = "".join(
            f'<div class="crow"><span class="n">{esc(dm)}{" ★" if site and site in dm else ""}</span>'
            f'<span class="l num">{c} 次</span></div>' for dm, c in d["top"]) or _empty("无引用")
        cards += (f'<section class="panel"><h2 class="h2">{esc(PLATFORM_LABEL.get(p, p))}</h2>'
                  f'<p class="cap">{d["n"]} 题 · 共 {d["refs"]} 条引用 · 回答提到本品牌 {d["mentioned"]} 题'
                  f'（{round(d["mentioned"] * 100 / n)}%）· 引用官网 {d["own"]} 次</p>'
                  f'<h3 style="margin:12px 0 6px">被引用最多的网站</h3>{top}</section>')
    detail = ""
    for r in rows[:60]:
        refs = jload(r.get("refs"), [])
        comps = jload(r.get("competitors"), [])
        links = "".join(
            f'<a class="srcitem" href="{esc(s.get("url"))}" target="_blank" rel="noreferrer">'
            f'<b>{esc(s.get("title") or s.get("url"))}</b><span>{esc(s.get("site") or "")}</span></a>'
            for s in refs[:10]) or _empty("这一题没有引用")
        tag = badge("提到本品牌", "ok") if r.get("mentioned") else badge("未提到", "warn")
        detail += (f'<details class="panel"><summary>{tag} {esc(PLATFORM_LABEL.get(r.get("platform"), r.get("platform")))} · '
                   f'{esc(r.get("question"))} <span class="faint">（{len(refs)} 条引用'
                   f'{"，竞品：" + esc("、".join(comps)) if comps else ""}）· {esc(ts_short(r.get("created_at")))}</span></summary>'
                   f'{links}</details>')
    return f"""<div class="page">
{ph("分析", "AI 信源", esc(lead) + (f'<br><span class="faint">官网域名：{esc(site)}（★ 标记）</span>' if site else ""), form)}
<div class="grid2">{cards}</div>
<h2 class="h2" style="margin-top:18px">每题引用明细</h2>{detail}
</div>"""


def gaps_page(gaps: list[dict], brand: dict, analysis: dict | None = None,
              drafts_by_angle: dict | None = None, briefs: dict | None = None) -> str:
    drafts_by_angle = drafts_by_angle or {}
    insights = [g for g in gaps if g.get("dimension") != "内容角度"]
    angles = [g for g in gaps if g.get("dimension") == "内容角度"]
    if not gaps:
        return ('<div class="page">' + ph("分析", "缺口分析")
                + empty_box("还没有缺口分析", "每跑完一轮采集，系统会自动汇总全部回答、找出竞品靠什么被推荐。",
                            f'<a class="btn primary" href="{esc(L("/"))}">回工作台跑一轮</a>') + "</div>")
    p0 = sum(1 for a in angles if a.get("priority") == "P0")
    stamp = ""
    if analysis:
        stamp = (f'分析于 <span class="num">{esc(ts_short(analysis.get("created_at")))}</span>'
                 + (f' · 基于批次 <a href="{esc(L("/batch/" + str(analysis["batch_id"])))}">#{analysis["batch_id"]}</a>' if analysis.get("batch_id") else ""))
    ins_html = "".join(
        f'<div class="ins"><div>{pbadge(g.get("priority"))}</div><div><div class="d">{esc(g.get("dimension"))}</div>'
        f'<div class="t">{esc(g.get("insight"))}</div><div class="ev">{esc(" · ".join(jload(g.get("evidence"), [])))}</div></div></div>'
        for g in insights) or _empty("暂无")
    ang_html = ""
    for g in angles:
        chans = jload(g.get("target_channels"), [])
        has = drafts_by_angle.get(g.get("angle") or "", 0)
        btn = _A(f'<form method="post" action="/actions/drafts">{_hidden(angle=g.get("angle") or "", next=_next())}'
                 f'<button class="btn sm" data-kind="drafts">{"再出一版" if has else "生成草稿"}</button></form>')
        ext = badge("GEOFlow 任务 #" + str(g["external_ref"]), "ac") if g.get("external_ref") else ""
        br = (briefs or {}).get(g.get("angle") or "")
        brief_html = ""
        if br and br.get("points"):
            items = "".join(f"<li>{esc(x)}</li>" for x in br["points"][:5])
            links = " · ".join(
                f'<a href="{esc(s.get("url"))}" target="_blank" rel="noreferrer">{esc((s.get("title") or s.get("url"))[:28])}</a>'
                for s in (br.get("sources") or [])[:3])
            brief_html = (f'<div class="ev" style="margin-top:6px">🌐 联网线索（{esc(ts_short(br.get("created_at")))}）：'
                          f'<ul style="margin:4px 0 0 18px">{items}</ul>'
                          f'<div class="faint" style="font-size:var(--fs-label)">来源：{links}</div></div>')
        ang_html += (f'<div class="angle">{pbadge(g.get("priority"))}<div class="body"><div class="nm">{esc(g.get("angle"))}</div>'
                     f'<div class="why">{esc(g.get("insight"))}</div>'
                     f'<div class="ev">投放：{esc("、".join(chans) or "—")} · 已有草稿 {has} 篇 {ext}</div>'
                     f'{brief_html}</div>{btn}</div>')
    extra = ""
    if analysis:
        topics = jload(analysis.get("top_topics"), [])
        labels = jload(analysis.get("competitor_labels"), [])
        chips = "".join(f'<span class="chip">{esc(t)}</span>' for t in topics) or '<span class="muted">无</span>'
        lab = "".join(f'<div class="crow"><span class="n">{esc(x.get("name", ""))}</span>'
                      f'<span class="l">{esc(" · ".join(x.get("labels") or []))}</span></div>'
                      for x in labels if isinstance(x, dict)) or '<p class="muted">无</p>'
        raw = esc(json.dumps(jload(analysis.get("raw"), {}), ensure_ascii=False, indent=2))[:6000]
        extra = (f'<div class="grid2"><section class="panel"><h2 class="h2">高频话题</h2><p class="cap">模型回答里反复出现的点</p>{chips}</section>'
                 f'<section class="panel"><h2 class="h2">竞品靠什么被推荐</h2><p class="cap">模型用来形容竞品的词，就是 AI 认可的加分项</p>{lab}</section></div>'
                 f'<section class="panel"><details><summary>查看原始分析 JSON</summary><pre class="raw">{raw}</pre></details></section>')
    lead = f"不是「为什么没提我」，而是「竞品靠什么被提」。这一轮有 {len(angles)} 个内容角度，其中 {p0} 个是 P0。"
    return f"""<div class="page">
{ph("分析", "缺口分析", esc(lead) + (f'<br><span class="faint" style="font-size:var(--fs-label)">{stamp}</span>' if stamp else ""),
    f'<a class="btn" href="{esc(L("/geoflow"))}">推给 GEOFlow</a>')}
<section class="panel"><h2 class="h2">结构性归因</h2><p class="cap">模型基于全部回答汇总的原因</p>{ins_html}</section>
<section class="panel"><div class="sh"><div><h2 class="h2">建议的内容角度</h2><p>每个角度就是「该写什么」：可以直接按它出稿，或推给 GEOFlow 建任务</p></div>
<div>{_A(f'<form method="post" action="/actions/topic-brief" class="inline">{_hidden(next=_next())}<button class="btn" data-kind="topic">全部联网找线索</button></form>')}</div></div>
{ang_html or _empty("暂无内容角度")}</section>
{extra}</div>"""


# ------------------------------------------------------------------ 一级：诊断

def diagnosis_page(dd: dict, llms_path: str = "") -> str:
    brand = dd["brand"]
    audit = dd.get("audit")
    verdict = dd.get("verdict") or {}
    y = dd.get("y") or 0.0
    x = dd.get("x")
    site = (audit or {}).get("url") or brand.get("site") or ""
    audit_form = _A(f'<form method="post" action="/actions/audit" class="inline">{_hidden(next=_next())}'
                    f'<input type="url" name="url" value="{esc(site)}" placeholder="https://你的域名" style="width:230px" aria-label="站点地址" required>'
                    f'<button class="btn{" primary" if not audit else ""}" data-kind="audit">{"重新自检" if audit else "开始自检"}</button></form>')
    if not audit:
        lead = "诊断需要两根轴：外部提及率（已有）和站内能不能被 AI 抓到（还缺）。"
        return (f'<div class="page">{ph("分析", "背离诊断", esc(lead))}'
                + kstrip([("外部提及率", cu(pct(y), 0, "%"), f'{dd.get("self_runs", 0)} / {dd.get("total_runs", 0)} 次回答提到你'),
                          ("Share of Model", cu(pct(dd.get("som")), 0, "%"), "被推荐品牌中的份额"),
                          ("站内就绪度", "—", "还没自检"), ("判定", "<b-txt>还缺一根轴", "先做一次站内自检")])
                + empty_box("先做一次站内自检",
                            "没有第二根轴，就只能说「你没被提到」，说不出是内容问题还是收录问题。<br>"
                            "自检会读 robots.txt、sitemap、llms.txt、结构化数据，大约十几秒；填过的地址会记成这个品牌的站点。",
                            audit_form) + "</div>")

    actions = "".join(f"<li>{esc(a)}</li>" for a in verdict.get("actions") or []) or "<li>暂无</li>"
    checks = audit.get("checks") or []
    lost = sorted(checks, key=lambda c: -(float(c.get("weight") or 0) - float(c.get("points") or 0)))
    worst = lost[0] if lost else None
    sp = " " if worst and str(worst.get("label") or "")[-1:].isascii() else ""
    check_title = (f"就绪度 {audit['score']:.0f} / 100，{worst['label']}{sp}一项丢了 {float(worst['weight']) - float(worst['points']):.0f} 分"
                   if worst and float(worst["weight"]) > float(worst["points"]) else f"就绪度 {audit['score']:.0f} / 100")
    bars = charts.hbars([(c["label"], round(float(c.get("points") or 0)), False, float(c.get("ratio") or 0) < 0.5) for c in checks],
                        max_value=max([float(c.get("weight") or 1) for c in checks] or [1]))
    detail = "".join(f'<div class="kv"><span>{esc(c["label"])}</span><span class="muted" style="font-size:var(--fs-meta)">'
                     f'{esc(c.get("detail") or "")} · <b class="num" style="color:var(--ink)">{float(c.get("points") or 0):.0f}/{c.get("weight")}</b></span></div>'
                     for c in checks)
    bots = audit.get("bots") or {}
    n_ok = sum(1 for v in bots.values() if v)
    bot_html = "".join(badge(("✓ " if ok else "✕ ") + name, "ok" if ok else "bad") for name, ok in bots.items())
    llms_missing = any(c.get("key") == "llms_txt" and float(c.get("ratio") or 0) == 0 for c in checks)
    llms_btn = _A(f'<form method="post" action="/actions/llms">{_hidden(next=_next())}'
                  f'<button class="btn" data-kind="llms">生成 llms.txt 草稿</button></form>') if llms_missing else ""
    llms_note = (f'<p class="src">上次生成的草稿：<code>{esc(llms_path)}</code>，人工校订后放到站点根目录</p>' if llms_path else "")
    rec = ""
    if dd.get("reconcile"):
        r = dd["reconcile"]
        head = "两边基本一致" if r["aligned"] else f'差 {abs(r["delta"]) * 100:.0f} 个点'
        tone = badge("一致" if r["aligned"] else "有差异", "ok" if r["aligned"] else "warn")
        rec = (f'<section class="panel"><div class="sh"><div><h2 class="h2">与导入数据对账：{head}</h2>'
               f'<p>外部导入 {pct(r["external_value"])}% · 本系统实测 {pct(r["ours"])}%</p></div>{tone}</div>'
               f'<p class="muted">{esc(r["note"])}</p></section>')
    title = verdict.get("title") or "—"
    where = {"defend": "右上", "content": "右下", "distribution": "左上", "cold": "左下"}.get(verdict.get("key"), "")
    lead = esc(verdict.get("detail") or "")
    return f"""<div class="page">
{ph("分析", "背离诊断", lead, audit_form)}
{kstrip([("外部提及率", cu(pct(y), 0, "%"), f'{dd.get("self_runs", 0)} / {dd.get("total_runs", 0)} 次回答提到你'),
         ("Share of Model", cu(pct(dd.get("som")), 0, "%"), "被推荐品牌中的份额"),
         ("站内就绪度", cu(round(audit["score"])), f'等级 {esc(audit.get("grade"))} · {esc(re.sub(r"^https?://", "", audit.get("url") or ""))}'),
         ("判定", "<b-txt>" + esc(title), esc(ts_short(audit.get("created_at"))) + " 自检")])}
<div class="grid2">
<section class="panel"><h2 class="h2">{esc(f"{title}（{where}象限）" if where else title)}</h2>
<p class="cap">横轴：能不能被 AI 抓到 · 纵轴：有没有被推荐 · 虚线是及格线</p>
{charts.quadrant(x or 0, y, tx=dd.get("tx", 0.55), ty=dd.get("ty", 0.40))}</section>
<section class="panel"><h2 class="h2">下一步怎么做</h2><p class="cap">按投入产出排序</p><ol class="act-list">{actions}</ol>
<div class="frow">{_A(f'<a class="btn primary" href="{esc(L("/gaps"))}">看缺口角度</a>')}{llms_btn}</div>{llms_note}</section></div>
<div class="grid2">
<section class="panel"><h2 class="h2">{esc(check_title)}</h2><p class="cap">每一项的得分，黄色是不到一半分的</p>{bars}
<div style="margin-top:14px">{detail}</div></section>
<section class="panel"><h2 class="h2">{len(bots)} 个 AI 爬虫里放行了 {n_ok} 个</h2>
<p class="cap">被拦的爬虫，对应平台就拿不到你的站内内容</p><div class="bots">{bot_html or '<span class="muted">没有数据</span>'}</div>
<p class="src" style="margin-top:18px">合规前提：只放开内容页，挡住后台与接口。审计目标 {esc(audit.get("url"))}</p></section></div>
{rec}
<section class="panel"><h2 class="h2">箭头怎么走</h2><p class="muted" style="margin-top:6px">
GEOFlow 负责把横轴拉起来（llms.txt / sitemap / Schema / 发布），本系统负责把纵轴量出来，并把缺口变成内容角度。
横轴涨了纵轴没动 → 内容角度问题；纵轴动了横轴没动 → 检查是不是只有第三方渠道在起作用。</p></section>
</div>"""


# ------------------------------------------------------------------ 一级：草稿

def drafts_page(drafts: list[dict], brand: dict, tab: str = "all",
                counts: dict | None = None, channels: list[str] | None = None,
                has_angles: bool = True, angles: list[dict] | None = None,
                sort: str = "desc") -> str:
    counts = counts or {}
    pend = counts.get("pending", 0)
    items = [(k, lbl, counts.get(k, 0), L("/drafts", tab=k, sort=sort)) for k, lbl, _ in DRAFT_STATES]
    items.append(("all", "全部", counts.get("all", 0), L("/drafts", tab="all", sort=sort)))
    # 排序切换：默认最新在前，方便刚生成的稿子立刻审
    other = "asc" if sort == "desc" else "desc"
    sort_btn = (f'<a class="btn sm ghost" href="{esc(L("/drafts", tab=tab, sort=other))}" '
                f'title="切换排序">{"↓ 最新在前" if sort == "desc" else "↑ 最早在前"}</a>')
    if drafts:
        rows = []
        for d in drafts:
            st = DRAFT_CN.get(d.get("status"), (d.get("status"), ""))
            href = L(f"/drafts/{d['id']}")
            ext = f' · → GEOFlow #{esc(d["external_ref"])}' if d.get("external_ref") else ""
            rows.append(f'<a class="dcard" href="{esc(href)}">{badge(d.get("channel") or "—")}'
                        f'<div class="tt"><b>{esc(d.get("title") or "（无标题）")}</b>'
                        f'<span class="num">#{d["id"]} · {_wc(d.get("body"))} 字 · '
                        f'{esc(ts_short(d.get("created_at")))}{ext}</span></div>'
                        f'{badge(st[0], st[1])}<span class="go">{IC["go"]}</span></a>')
        lst = "".join(rows)
    elif tab == "pending":
        lst = (f'<div class="empty">没有待审的草稿了。'
               + (f'<a href="{esc(L("/geoflow"))}">去 GEOFlow 推送已通过的 {counts.get("approved")} 篇</a>' if counts.get("approved") else "")
               + "</div>")
    else:
        lst = _empty("这个状态下还没有草稿")
    # 默认只勾最常用的 3 个渠道，其余按需勾选（渠道多时全勾会产生大量草稿）
    DEFAULT_ON = ("知乎", "什么值得买", "头条")
    chans = "".join(
        f'<label class="chk"><input type="checkbox" name="channel" value="{esc(c)}"'
        f'{" checked" if c in DEFAULT_ON else ""} data-ch="{esc(c)}">{esc(c)}</label>'
        for c in channels or []) or '<span class="muted">未配置渠道，去设置里加</span>'
    angles_js = json.dumps(angles or [], ensure_ascii=False)
    # 让用户先看清有多少个角度可选，避免"不知道该填几"
    total_angles = len(angles or [])
    p0_angles = sum(1 for a in (angles or []) if a.get("priority") == "P0")
    cap = max(1, min(10, total_angles or 1))
    angle_list = "".join(
        f'<li>{pbadge(a.get("priority"))}{esc((a.get("angle") or "")[:46])}'
        f'{"（已出过 " + "、".join(esc(x) for x in a.get("used")[:3]) + "）" if a.get("used") else ""}</li>'
        for a in (angles or [])[:8])
    more = (f'<div class="faint" style="font-size:var(--fs-label)">还有 {total_angles - 8} 个角度，去'
            f'<a href="{esc(L("/gaps"))}">缺口</a>页看完</div>' if total_angles > 8 else "")
    angle_box = (f'<details style="margin-top:10px"><summary class="lbl" style="cursor:pointer">'
                 f'共 <b class="num">{total_angles}</b> 个可用角度（P0 {p0_angles} 个），点开看是哪些</summary>'
                 f'<ul class="act-list" style="margin-top:8px">{angle_list or "<li>还没有内容角度</li>"}</ul>{more}'
                 f'<div class="faint" style="font-size:var(--fs-label)">'
                 f'不看这里是按 P0 优先、编号靠前的角度依次出稿</div></details>'
                 if total_angles else "")
    gen = _A(f'<form class="gen" method="post" action="/actions/drafts" id="genForm">'
             f'{_hidden(next=_next(), chsel=1)}'
             f'<span class="lbl">按缺口再生成 · 渠道</span>{chans}'
             f'<span class="lbl" style="margin-left:6px">最多用</span>'
             f'<input type="number" name="top" value="{min(2, cap)}" min="1" max="{cap}" style="width:62px" '
             f'id="genTop" aria-label="用几个角度">'
             f'<span class="lbl">个角度</span>'
             f'<span class="lbl" id="genHint" style="margin-left:10px"></span>'
             f'<button class="btn" style="margin-left:auto" data-kind="drafts"'
             f'{"" if has_angles else " disabled data-off title=先跑一轮出缺口"}>生成草稿</button></form>'
             f'{angle_box}'
             f"""<script>(function(){{
var A={angles_js};
function calc(){{
  var n=+((document.getElementById('genTop')||{{}}).value||2);
  var picked=[].slice.call(document.querySelectorAll('#genForm input[name=channel]:checked')).map(function(i){{return i.value}});
  var total=0;
  A.slice(0,n).forEach(function(a){{
    picked.forEach(function(c){{ if((a.used||[]).indexOf(c)<0) total++; }});
  }});
  var h=document.getElementById('genHint');
  if(h) h.textContent = total? ('预计生成 '+total+' 篇') : '已经没有可出的组合';
}}
document.addEventListener('change',function(e){{ if(e.target.closest('#genForm')) calc(); }});
document.addEventListener('input',function(e){{ if(e.target.id==='genTop') calc(); }});
calc();
}})();</script>""")
    if not counts.get("all"):
        lead = "还没有草稿。跑完一轮采集、出了缺口角度之后，可以在下面按角度 × 渠道生成。"
    else:
        lead = ((f"{pend} 篇等你审，{counts.get('approved', 0)} 篇已通过可以推送。" if pend else
                 f"都审完了，{counts.get('approved', 0)} 篇已通过可以推送。")
                + "人工审核通过后才会进推送队列。")
    act = (f'<a class="btn primary" href="{esc(L("/drafts/next"))}">从第一篇开始审</a>' if pend
           else (f'<a class="btn primary" href="{esc(L("/geoflow"))}">去推送</a>' if counts.get("approved") else ""))
    return f"""<div class="page">
{ph("内容", "内容草稿", esc(lead), act)}
<section class="panel"><div style="display:flex;align-items:center;gap:10px">{tabs("draft", items, tab)}{sort_btn}</div><div>{lst}</div>{gen}</section></div>"""


def draft_detail(d: dict, brand: dict, extra: dict | None = None) -> str:
    extra = extra or {}
    st = DRAFT_CN.get(d.get("status"), (d.get("status"), ""))
    pend = extra.get("pending_ids") or []
    gap = extra.get("gap")
    words = extra.get("words") or [800, 1000]
    words_n = _wc(d.get("body"))
    meta = (badge(d.get("channel") or "—") + badge(st[0], st[1])
            + f'<span><span class="num" id="wcTop">{words_n}</span> 字</span>'
            + f'<span>生成于 <span class="num">{esc(ts_short(d.get("created_at")))}</span></span>'
            + (f'<span>改于 <span class="num">{esc(ts_short(d.get("updated_at")))}</span></span>' if d.get("updated_at") else "")
            + (badge("→ GEOFlow #" + str(d["external_ref"]), "ac") if d.get("external_ref") else ""))
    pager = ""
    if d["id"] in pend:
        i = pend.index(d["id"])
        pv = pend[i - 1] if i > 0 else None
        nx = pend[i + 1] if i + 1 < len(pend) else None
        pager = ('<div class="pager">'
                 + (f'<a class="btn sm" href="{esc(L(f"/drafts/{pv}"))}">{IC["back"]} 上一篇</a>' if pv else f'<button class="btn sm" disabled>{IC["back"]} 上一篇</button>')
                 + f'<span class="pos num">待审 {i + 1} / {len(pend)}</span>'
                 + (f'<a class="btn sm" href="{esc(L(f"/drafts/{nx}"))}">下一篇 {IC["go"]}</a>' if nx else f'<button class="btn sm" disabled>下一篇 {IC["go"]}</button>')
                 + "</div>")
    status = d.get("status")
    if status == "pending":
        btns = (f'<button class="btn primary" name="op" value="approve_next">{"保存并通过，下一篇" if len(pend) > 1 else "保存并通过"}</button>'
                + (f'<button class="btn" name="op" value="approve">保存并通过</button>' if len(pend) > 1 else ""))
    elif status in ("approved", "archived"):
        btns = '<button class="btn" name="op" value="reopen">退回待审</button>'
    else:
        btns = ""
    btns += '<button class="btn" name="op" value="save" id="btnSave">只保存</button>'
    if status != "archived":
        btns += '<button class="btn ghost danger" name="op" value="archive" data-confirm="归档这篇草稿？归档后不会进推送队列，之后可以退回待审。">归档</button>'
    why = ""
    if gap:
        why = (f'<section class="panel"><h3 class="h3">为什么写这篇</h3>{pbadge(gap.get("priority"))}'
               f'<p style="margin:8px 0 4px;font-weight:600">{esc(gap.get("angle"))}</p>'
               f'<p class="lbl">{esc(gap.get("insight"))}</p>'
               f'<a href="{esc(L("/gaps"))}" style="display:inline-block;margin-top:10px;font-size:var(--fs-label)">看完整缺口</a></section>')
    elif d.get("angle"):
        why = (f'<section class="panel"><h3 class="h3">为什么写这篇</h3><p style="font-weight:600">{esc(d["angle"])}</p>'
               f'<p class="lbl" style="margin-top:6px">这个角度已经不在最新一轮的缺口里了</p></section>')
    style = CHANNEL_STYLE.get(d.get("channel") or "", "结构清晰、有结论")
    return f"""<div class="page l3">
{dh(L("/drafts", tab=status if status in ("pending", "approved", "published", "archived") else None), "草稿列表",
   f"内容 · 草稿 #{d['id']}", d.get("title") or "（无标题）", meta, pager)}
<div class="l3body">
<form method="post" action="/drafts/{d['id']}/review" data-guard data-stamp>{_hidden(next=_next())}
<div class="l3grid"><section class="panel editor" id="editor">
<label class="f" for="dTitle">标题</label><input type="text" class="title" id="dTitle" name="title" value="{esc(d.get("title"))}" maxlength="180">
<label class="f" for="dBody">正文（Markdown，可以直接贴到平台）</label>
<textarea id="dBody" name="body" rows="22" data-max="{int(words[1])}">{esc(d.get("body"))}</textarea>
<div class="wc"><span>当前 <b class="num" id="wc">{words_n}</b> 字 · {esc(d.get("channel") or "")} 建议 {int(words[0])}–{int(words[1])} 字</span><span>Ctrl + S 保存</span></div>
<label class="f" for="dNote">审核备注（可选）</label>
<input type="text" id="dNote" name="note" placeholder="比如：第二段的数据要再核实" value="{esc(d.get("note") or "")}">
<div class="stamp"><i>{IC["ok"]}</i><b>已通过</b><span class="muted">{"正在打开下一篇…" if len(pend) > 1 else "已进入推送队列"}</span></div>
</section>
<aside class="l3side">{why}
<section class="panel"><h3 class="h3">{esc(d.get("channel") or "渠道")} 的写法</h3>
<div class="kv"><span>字数</span><b>{int(words[0])}–{int(words[1])} 字</b></div>
<div class="kv"><span>风格</span><span>{esc(style)}</span></div></section>
<section class="panel cklist"><h3 class="h3" style="margin-bottom:4px">发布前自查 <span class="num faint" id="ckN">0 / 3</span></h3>
<div class="ckbar"><i id="ckBar"></i></div>
<label><input type="checkbox">文中数据、型号都能在资料里找到出处</label>
<label><input type="checkbox">没有「最好」「第一」这类绝对化用语</label>
<label><input type="checkbox">品牌名和产品名写法统一</label>
<p class="note">只是提醒，不会保存</p></section></aside></div>
<div class="actbar"><div class="in">{btns}<span class="dirty">有未保存的修改</span></div></div>
</form></div></div>"""


# ------------------------------------------------------------------ 一级：GEOFlow

def _sent_cn(sent) -> str:
    if not sent:
        return "—"
    cn = {"positive": "正面", "neutral": "中性", "negative": "负面"}
    return " · ".join(f"{cn.get(k, k)} {v}" for k, v in sorted(sent.items(), key=lambda kv: -kv[1]))


def _pipeline_board(b: dict) -> str:
    if not b:
        return ""
    m = b.get("metrics") or {}
    gf_ok = bool(b.get("geoflow_ready"))
    site = re.sub(r"^https?://", "", b.get("site") or "").rstrip("/")
    stages = [
        ("01", "可信知识与素材", "GEOFlow", False,
         f"本机已备：竞品 {b.get('competitors', 0)} 家 · 问题 {b.get('prompts', 0)} 条 · 信源 {b.get('sources', 0)} 个域", True),
        ("02", "AI 内容生产", "GEOFlow 任务 / 本机草稿", True,
         f"已建任务 {b.get('tasks', 0)} 个 · 本地草稿 {b.get('drafts_total', 0)} 篇", True),
        ("03", "AI 质检门禁", "GEOFlow", False,
         "知识证据 / 引文 / 广告规则打分" + ("" if gf_ok else "：需要先连上 GEOFlow"), gf_ok),
        ("04", "人工审核", "本机 + GEOFlow", True,
         f"本机待审 {b.get('pending', 0)} 篇；GEOFlow 侧另行审核", True),
        ("05", "企业官网", "GEOFlow", False,
         (f"发布到 {site}（含 Schema / llms.txt / sitemap）" if site else "发布通道已连上，品牌还没配置站点域名")
         if gf_ok else f"待部署：发布到 {site or '你的官网'}，含 Schema / llms.txt / sitemap", gf_ok),
        ("06", "托管站点与分发", "GEOFlow", False, "托管子站 / WordPress / 通用 HTTP API", gf_ok),
        ("07", "访问与 AI 可见度分析", "本机复测", True,
         f"可见率 {pct(m.get('rate'))}% · 排名 #{float(m.get('pos') or 0):.1f} · 情感 {_sent_cn(m.get('sentiment'))}", True),
    ]
    rows = "".join(
        f'<div class="stg{" mine" if mine else ""}" style="--i:{i}"><div class="no">{no}</div><div class="body">'
        f'<div class="nm">{esc(name)}{badge(owner)}</div><div class="ds">{esc(desc)}</div></div>'
        f'{badge("已就绪", "ok") if ok else badge("待部署")}</div>'
        for i, (no, name, owner, mine, desc, ok) in enumerate(stages))
    return (f'<section class="panel"><h2 class="h2">七段流水线：本机负责 02、04、07</h2>'
            f'<p class="cap">第 07 段的指标和 GEOFlow 分析页同一套口径，两边数字可以直接对</p>{rows}'
            f'<div class="loopback">↺ 07 段发现的缺口，会回流成下一轮 01 / 02 的选题</div>'
            f'<p class="src">AI 爬虫放行 {m.get("bots", 0)}/{m.get("bots_total") or 10} · 站内就绪度 {float(m.get("score") or 0):.0f}/100：这两项决定 07 能不能看到你的自有站</p></section>')


def geoflow_page(cfg: dict, drafts: list[dict], note: str = "", gaps: list[dict] | None = None,
                 board: dict | None = None, brand_key: str = "") -> str:
    gf = cfg.get("geoflow") or {}
    configured = bool(gf.get("token")) and bool(gf.get("base_url"))
    ready = [d for d in drafts if d.get("status") == "approved" and not d.get("external_ref")]
    waiting = [d for d in drafts if d.get("status") == "pending"]
    pushed = [d for d in drafts if d.get("external_ref")]
    conn = (f'<section class="panel"><div class="conn">{badge("✓ 已配置", "ok") if configured else badge("未配置", "warn")}'
            f'<span class="num muted">{esc(gf.get("base_url") or "—")}</span><span class="muted">· Token {"已填写" if gf.get("token") else "缺失"}</span>'
            f'<span style="margin-left:auto"></span>'
            f'<form method="post" action="/actions/geoflow-test">{_hidden(next=_next())}<button class="btn sm">测试连接</button></form>'
            f'<a class="btn sm ghost" href="{esc(L("/settings"))}#sec-geoflow">修改配置</a></div>'
            f'{f"<p class=src>{esc(note)}</p>" if note else ""}'
            f'<p class="src">Token 需要 <code>articles:write</code>；要自动发布再加 <code>articles:publish</code>。</p></section>')
    ready_html = "".join(f'<div class="kv"><a href="{esc(L("/drafts/" + str(d["id"])))}" style="color:var(--ink2)">{esc(d.get("title"))}</a>'
                         f'{badge(d.get("channel"))}</div>' for d in ready[:8])
    if not ready:
        ready_html = (f'<p class="empty" style="padding:16px 0">没有可推送的草稿。'
                      + (f'待审的 {len(waiting)} 篇要先在<a href="{esc(L("/drafts/next"))}">草稿页</a>点「通过」。' if waiting else "")
                      + "</p>")
    push = (f'<section class="panel"><h2 class="h2">推送成品稿：{len(ready)} 篇可推</h2>'
            f'<p class="cap">只推「已通过」且没推过的草稿，由 GEOFlow 做质检、审核和发布</p>{ready_html}'
            f'<form method="post" action="/actions/push" class="frow">{_hidden(next=_next())}'
            f'<span class="lbl">本次最多推</span><input type="number" name="limit" value="{max(1, min(20, len(ready) or 5))}" min="1" max="20" style="width:64px">'
            f'<span class="lbl">篇</span><button class="btn primary" data-kind="push"{"" if ready and configured else " disabled data-off"}>推送</button></form></section>')
    angles = gaps or []
    gap_rows = "".join(
        f'<div class="kv"><span style="color:var(--ink2)">{esc((g.get("angle") or "")[:40])}</span>'
        f'<span>{pbadge(g.get("priority"))} {badge("任务 #" + str(g["external_ref"]), "ok") if g.get("external_ref") else "<span class=faint>未建</span>"}</span></div>'
        for g in angles[:6]) or f'<p class="empty" style="padding:16px 0">还没有内容角度，先去<a href="{esc(L("/gaps"))}">缺口</a>看看</p>'
    tasks = (f'<section class="panel"><h2 class="h2">把角度推成 GEOFlow 任务</h2>'
             f'<p class="cap">让 GEOFlow 自己产稿：角度进标题库，任务挂在提示词 + 知识库 + 模型上。'
             f'建出来是暂停状态，渠道要在 GEOFlow 后台选好再启动。</p>{gap_rows}'
             f'<form method="post" action="/actions/push-tasks" class="frow">{_hidden(next=_next())}'
             f'<span class="lbl">本次最多建</span><input type="number" name="top" value="3" min="1" max="10" style="width:64px">'
             f'<span class="lbl">个</span><button class="btn" data-kind="push-tasks"{"" if angles and configured else " disabled data-off"}>建任务（暂停状态）</button></form></section>')
    rows = "".join(
        f'<tr><td class="idx num">{i}</td><td><a class="qlink" href="{esc(L("/drafts/" + str(d["id"])))}">{esc((d.get("title") or "")[:52])}</a></td>'
        f'<td>{badge(d.get("channel"))}</td><td>{badge("#" + str(d["external_ref"]), "ac")}</td>'
        f'<td class="q" data-aid="{esc(str(d.get("external_ref") or ""))}"><span class="faint">读取中…</span></td>'
        f'<td class="muted" style="font-size:var(--fs-label)">{esc((d.get("note") or "")[:40])}</td></tr>'
        for i, d in enumerate(pushed, 1)) or '<tr><td colspan="6" class="empty">还没推送过</td></tr>'
    lead = (f"本机负责「该写什么」，GEOFlow 负责写、质检和发布。现在有 {len(ready)} 篇已通过的草稿可以推送。"
            if configured else "还没连上 GEOFlow：先去设置里填地址和 Token。")
    return f"""<div class="page">
{ph("内容", "GEOFlow 对接", esc(lead), "" if configured else f'<a class="btn primary" href="{esc(L("/settings"))}#sec-geoflow">去填写</a>')}
{conn}<div class="grid2">{push}{tasks}</div>
{_pipeline_board(board or {})}
<section class="panel"><h2 class="h2" style="margin-bottom:12px">推送记录</h2>
<div class="tbl"><table><thead><tr><th>#</th><th style="width:42%">标题</th><th>渠道</th><th>GEOFlow</th><th>质检</th><th>备注</th></tr></thead>
<tbody>{rows}</tbody></table></div></section></div>"""


# ------------------------------------------------------------------ 一级：设置

def _keyset(name: str, value: str, env: str = "") -> str:
    if is_guest():
        return f'<div class="keyset">{badge("✓ 已配置", "ok") if value else badge("未配置", "warn")}<span class="faint">访客看不到</span></div>'
    if value:
        tail = value[-4:] if len(value) > 8 else ""
        src = "来自环境变量" if env and os.environ.get(env) else ""
        return (f'<div class="keyset">{badge("✓ 已配置", "ok")}<span class="num muted">••••{esc(tail)}</span>'
                f'{f"<span class=faint>{src}</span>" if src else ""}'
                f'<button class="btn sm" data-act="key-edit" type="button">更换</button></div>'
                f'<input type="password" name="{esc(name)}" value="" placeholder="粘贴新的，留空不改" style="display:none" autocomplete="off">')
    return f'<input type="password" name="{esc(name)}" value="" placeholder="还没配置，粘贴到这里" autocomplete="off">'


def _field(label: str, inner: str, tip: str = "") -> str:
    return f'<div class="field"><label>{esc(label)}</label>{inner}{f"<small>{tip}</small>" if tip else ""}</div>'


def _sel(name: str, options, cur: str) -> str:
    opts = list(options)
    if cur and cur not in [o[0] for o in opts]:
        opts.append((cur, cur))
    return (f'<select name="{esc(name)}">' + "".join(
        f'<option value="{esc(v)}"{" selected" if v == cur else ""}>{esc(t)}</option>' for v, t in opts) + "</select>")


def settings_page(cfg: dict, note: str = "") -> str:
    llm = cfg.get("llm") or {}
    srch = cfg.get("search") or {}
    gf = cfg.get("geoflow") or {}
    task = gf.get("task") or {}
    channels = cfg.get("channels") or []
    cw = cfg.get("channel_words") or {}
    words = cfg.get("draft_words") or [800, 1000]

    def v(x):
        return "" if x is None else str(x)

    cw_rows = "".join(
        f'<tr><td>{esc(c)}</td><td><input type="number" class="cw" name="cw.{esc(c)}.lo" value="{int((cw.get(c) or words)[0])}" min="50" step="50"></td>'
        f'<td><input type="number" class="cw" name="cw.{esc(c)}.hi" value="{int((cw.get(c) or words)[1])}" min="50" step="50"></td>'
        f'<td class="muted" style="font-size:var(--fs-label)">{esc(CHANNEL_STYLE.get(c, "结构清晰、有结论"))}</td></tr>'
        for c in channels) or '<tr><td colspan="4" class="empty">还没有渠道</td></tr>'
    brands = cfg.get("_brands") or []
    brows = ""
    for b in brands:
        brows += (f'<details class="panel brandedit" style="padding:0;margin:0 0 10px;background:var(--sunken)">'
                  f'<summary style="display:flex;gap:14px;align-items:center;padding:14px 16px;cursor:pointer;width:100%">'
                  f'<b style="min-width:120px">{esc(b["name"])}</b><span class="num faint">{esc(b["key"])}</span>'
                  f'<span class="muted" style="flex:1;font-size:var(--fs-label);overflow:hidden;text-overflow:ellipsis;white-space:nowrap">'
                  f'竞品：{esc("、".join(b.get("competitors") or []) or "—")}</span><span class="btn sm">编辑</span></summary>'
                  f'<form method="post" action="/actions/brand" style="padding:0 16px 16px">{_hidden(key=b["key"], edit=1, next=_next())}'
                  f'<div class="form">'
                  + _field("品牌名", f'<input type="text" name="name" value="{esc(b["name"])}" required>')
                  + _field("key", f'<input type="text" value="{esc(b["key"])}" disabled>', "key 建好后不能改，链接和数据都靠它")
                  + _field("别名", f'<input type="text" name="aliases" value="{esc("、".join(b.get("aliases") or []))}">', "别名决定匹配精度：大小写、缩写、空格都写上")
                  + _field("竞品", f'<input type="text" name="competitors" value="{esc("、".join(b.get("competitors") or []))}">')
                  + _field("品类", f'<input type="text" name="category" value="{esc(b.get("category") or "")}">')
                  + _field("站点", f'<input type="url" name="site" value="{esc(b.get("site") or "")}" placeholder="https://域名">')
                  + _field("身份声明", f'<textarea name="site_note" rows="3" placeholder="例如：本官网为自有官网，与某某集团为授权经营关系，需严格区分">'
                                       f'{esc(b.get("site_note") or "")}</textarea>',
                           "会显示在工作台首页，并写进每次出稿的要求里，避免和其他同名品牌混淆")
                  + '</div><div class="frow"><button class="btn primary">保存品牌</button></div></form></details>')
    note_html = f'<section class="panel" style="border-color:rgba(240,184,90,.5)"><b>{esc(note)}</b></section>' if note else ""
    subs = [("sec-llm", "模型"), ("sec-search", "检索"), ("sec-geoflow", "GEOFlow"), ("sec-content", "内容默认值"), ("sec-brand", "品牌")]
    subnav = "".join(f'<a href="#{k}" data-act="sub" data-to="{k}" class="{"on" if i == 0 else ""}">{t}</a>' for i, (k, t) in enumerate(subs))
    return f"""<div class="page">
{ph("系统", "设置", "改完即时生效。Key 只存在本机的 config/settings.json；用环境变量注入的不会被写进文件。")}
{note_html}
<div class="setgrid"><nav class="subnav">{subnav}</nav>
<div class="setbody">
<form method="post" action="/actions/settings" data-guard>{_hidden(next=_next())}
<section class="panel" id="sec-llm"><h2 class="h2">模型</h2><p class="cap" style="margin-bottom:0">分析回答、生成问题和草稿用的模型</p><div class="form">
{_field("Provider", _sel("llm.provider", [("openai", "openai（OpenAI 兼容端点）"), ("mock", "mock（离线演示，不花钱）")], llm.get("provider") or "mock"),
        "DeepSeek、Kimi、通义、硅基流动、火山方舟都选 openai")}
{_field("Base URL", f'<input type="text" name="llm.base_url" value="{esc(llm.get("base_url"))}">')}
{_field("模型名", f'<input type="text" name="llm.model" value="{esc(llm.get("model"))}">')}
{_field("API Key", _keyset("llm.api_key", llm.get("api_key") or "", "GEO_LLM_API_KEY"))}
</div><div class="frow"><button class="btn" form="f-llmtest" data-kind="llm-test">测试模型连接</button>
<span class="faint" style="font-size:var(--fs-label)">发一句很短的话，看能不能拿到回复</span></div></section>
<section class="panel" id="sec-search"><h2 class="h2">检索</h2><p class="cap" style="margin-bottom:0">决定 AI 回答前能看到什么</p><div class="form">
{_field("Provider", _sel("search.provider", [("tavily", "tavily"), ("ddg", "ddg（免费，容易限流）"), ("mock", "mock（离线演示）")], srch.get("provider") or "mock"))}
{_field("API Key（Tavily 才需要）", _keyset("search.api_key", srch.get("api_key") or "", "GEO_SEARCH_API_KEY"))}
</div><div class="frow"><button class="btn" form="f-searchtest">测试检索</button></div></section>
<section class="panel" id="sec-geoflow"><h2 class="h2">GEOFlow 对接</h2><p class="cap" style="margin-bottom:0">下游的生产与发布</p><div class="form">
{_field("Base URL", f'<input type="text" name="geoflow.base_url" value="{esc(gf.get("base_url"))}" placeholder="http://localhost:18080">')}
{_field("API Token", _keyset("geoflow.token", gf.get("token") or "", "GEOFLOW_TOKEN"), "需要 articles:write；要自动发布再加 articles:publish")}
{_field("author_id", f'<input type="text" name="geoflow.author_id" value="{esc(v(gf.get("author_id")))}">', "可以留空")}
{_field("category_id", f'<input type="text" name="geoflow.category_id" value="{esc(v(gf.get("category_id")))}">', "可以留空")}
{_field("task.prompt_id", f'<input type="text" name="geoflow.task.prompt_id" value="{esc(v(task.get("prompt_id")))}">', "留空则从 GET /catalog 自动取第一个")}
{_field("task.title_library_id", f'<input type="text" name="geoflow.task.title_library_id" value="{esc(v(task.get("title_library_id")))}">')}
{_field("task.ai_model_id", f'<input type="text" name="geoflow.task.ai_model_id" value="{esc(v(task.get("ai_model_id")))}">')}
</div></section>
<section class="panel" id="sec-content"><h2 class="h2">内容默认值</h2><p class="cap" style="margin-bottom:0">每个渠道的字数和写法，生成草稿时按它来，超出会自动压缩</p><div class="form">
{_field("发布渠道", f'<input type="text" name="channels" value="{esc("、".join(channels))}">', "用顿号或逗号分隔；新加的渠道保存后会出现在下面的表里")}
{_field("兜底字数", f'<input type="text" name="draft_words" value="{int(words[0])},{int(words[1])}">', "没单独配置的渠道用这个区间，如 800,1000")}
</div><div class="tbl" style="margin-top:16px"><table style="min-width:560px"><thead><tr><th>渠道</th><th>最少字数</th><th>最多字数</th><th>写法</th></tr></thead>
<tbody>{cw_rows}</tbody></table></div></section>
<div class="savebar" id="savebar"><span class="lbl">有未保存的修改</span>
<a class="btn ghost" href="{esc(L("/settings"))}">放弃</a><button class="btn primary">保存设置</button></div>
</form>
<form id="f-llmtest" method="post" action="/actions/llm-test">{_hidden(next=_next())}</form>
<form id="f-searchtest" method="post" action="/actions/search-test">{_hidden(next=_next())}</form>
<section class="panel" id="sec-brand"><h2 class="h2">品牌</h2><p class="cap">别名决定匹配精度：AI 回答里大小写、缩写、空格都不统一</p>
{brows or '<p class="empty">还没有品牌</p>'}
<h3 class="h3" style="margin-top:22px">添加品牌</h3>
<form method="post" action="/actions/brand">{_hidden(next=_next())}<div class="form" style="margin-top:0">
{_field("品牌名", '<input type="text" name="name" required placeholder="比如：云杉智能">')}
{_field("英文 key", '<input type="text" name="key" placeholder="比如：yunshan" pattern="[a-z0-9-]*">', "只用小写字母、数字和横线；不填会自动生成，中文名会变成 brand-xxxxxx 不好认")}
{_field("别名", '<input type="text" name="aliases" placeholder="用顿号或逗号分隔">')}
{_field("竞品", '<input type="text" name="competitors" placeholder="用顿号或逗号分隔">')}
{_field("品类", '<input type="text" name="category" placeholder="比如：全屋智能">')}
{_field("站点", '<input type="url" name="site" placeholder="https://域名">')}
</div><div class="frow"><button class="btn primary">添加品牌</button></div></form></section>
</div></div></div>"""


def brands_page(brands) -> str:   # 兼容旧接口
    rows = "".join(
        f'<tr><td class="num">{esc(b["key"])}</td><td>{esc(b["name"])}</td><td>{esc(b.get("category") or "")}</td>'
        f'<td class="muted">{esc(b.get("site") or "—")}</td><td class="muted">{esc("、".join(b["competitors"]))}</td></tr>'
        for b in brands)
    return (f'<section class="panel"><h2 class="h2">品牌</h2><div class="tbl"><table><thead><tr><th>key</th><th>名称</th>'
            f'<th>品类</th><th>站点</th><th>竞品</th></tr></thead><tbody>{rows}</tbody></table></div></section>')


def not_found(msg: str = "链接可能已经失效。") -> str:
    btn = f'<a class="btn primary" href="{esc(L("/"))}">回到工作台</a>'
    return f'<div class="page">{ph("", "找不到这个页面", esc(msg), btn)}</div>'


# ------------------------------------------------------------------ 导出报告

def static_report(d: dict, brand: dict, gaps: list[dict], drafts: list[dict],
                  recent: list[dict] | None = None, dd: dict | None = None) -> str:
    """导出为单文件 HTML，可直接发给别人看：没有侧栏、没有按钮，只保留结论和图表。"""
    prev_static = _static()
    prev_brand = _bk()
    set_context(brand.get("key", ""), "/", static=True)
    try:
        inner = overview(d, brand, gaps, recent or [])
        if dd:
            inner += '<h2 class="sec">背离诊断</h2>' + diagnosis_page(dd)
        if drafts:
            inner += ('<div class="page"><section class="panel" style="margin-top:18px"><h2 class="h2" style="margin-bottom:10px">草稿清单</h2>'
                      + "".join(f'<div class="kv"><span style="color:var(--ink2)">{esc(x.get("title"))}</span>'
                                f'<span>{badge(x.get("channel"))} {badge(*DRAFT_CN.get(x.get("status"), (x.get("status"), "")))}</span></div>'
                                for x in drafts)
                      + "</section></div>")
        return layout(f"{brand['name']} · GEO 监控报告", inner, nav_off=True,
                      subtitle=f"品类：{brand.get('category') or '—'} · 竞品：{'、'.join(brand.get('competitors') or []) or '—'}")
    finally:
        set_context(prev_brand, "/", static=prev_static)


# ------------------------------------------------------------------ 登录

def login_page(err: str = "", nxt: str = "/", theme: str = DEFAULT_THEME, has_guest: bool = False) -> str:
    theme = theme if theme in THEMES else DEFAULT_THEME
    tip = ("管理员用管理密码；同事用访客密码，只能看不能改。" if has_guest
           else "输入启动窗口里显示的管理密码。")
    return f"""<!doctype html>
<html lang="zh-CN" data-theme="{theme}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="dark light"><meta name="robots" content="noindex">
<title>登录 · GEO 工作台</title>
<link rel="stylesheet" href="/assets/app.css?v={ASSET_VER}"></head>
<body class="loginpage"><main class="login">
<div class="logo" style="padding:0 0 20px"><i>G</i><div><b>GEO 工作台</b><small>本地 · 需要密码</small></div></div>
<h1 class="h2" style="font-size:var(--fs-h1)">登录</h1>
<p class="lead" style="margin:6px 0 20px">{esc(tip)}</p>
{f'<p class="lerr" role="alert">{esc(err)}</p>' if err else ""}
<form method="post" action="/login"><input type="hidden" name="next" value="{esc(nxt)}">
<label class="f" for="pw">密码</label>
<input type="password" id="pw" name="password" required autofocus autocomplete="current-password">
<button class="btn primary wide" style="margin-top:16px;height:42px">登录</button></form>
<p class="src" style="margin-top:18px">忘了密码？看启动工作台的那个黑窗口，密码打印在里面。</p>
</main></body></html>"""

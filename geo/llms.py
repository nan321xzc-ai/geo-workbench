"""llms.txt 草稿生成器。

llms.txt 是给 AI 读的站点摘要（llmstxt.org 约定）：一段开场说明 + 分组的链接清单。
它解决的是「模型第一次来你站，先看哪几页」——比自己猜着写内容便宜得多。

做法：读 sitemap → 抓每个页面的 title / description / h1 → 分组 → 产出草稿。
生成的是**草稿**，描述需要人工校订；自动抓来的 meta description 往往是营销话术。
"""

from __future__ import annotations

import re
from datetime import date
from urllib.parse import urljoin, urlsplit

from .crawl import discover
from .siteaudit import fetch_text

SECTION_RULES = [
    (("doc", "docs", "guide", "help", "faq", "manual"), "文档与帮助"),
    (("blog", "news", "post", "article", "insight"), "文章"),
    (("price", "pricing", "plan"), "价格"),
    (("product", "solution", "feature", "platform"), "产品"),
    (("about", "company", "contact", "team"), "关于"),
    (("case", "customer", "story"), "案例"),
]

TAG_RE = re.compile(r"<[^>]+>", re.S)


def _clean(html_fragment: str) -> str:
    text = TAG_RE.sub(" ", html_fragment or "")
    return re.sub(r"\s+", " ", text).strip()


def _clip(text: str, limit: int = 120) -> str:
    """按句子边界截断，避免出现「仅用于对话时按常规AP」这种断头话。"""
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    head = text[:limit]
    for sep in ("。", "！", "？", "；", ". ", "，", ","):
        idx = head.rfind(sep)
        if idx >= int(limit * 0.55):
            if sep in ("，", ","):
                return head[:idx].rstrip()
            return head[: idx + len(sep)].rstrip()
    return head.rstrip() + "…"


def _section_of(path: str) -> str:
    seg = path.strip("/").split("/")[0].lower()
    if not seg:
        return "核心页面"
    for keys, label in SECTION_RULES:
        if any(k == seg or k in seg for k in keys):
            return label
    return "其他页面"


def _sitemap_urls(root: str, timeout: int = 15) -> list[str]:
    """兼容旧调用：现在统一走 crawl.discover（有 sitemap 用 sitemap，没有就爬）。"""
    urls, _ = discover(root, max_pages=400, timeout=timeout, log=lambda *_: None)
    return urls


def _page_meta(url: str, timeout: int = 12) -> dict:
    status, html = fetch_text(url, timeout=timeout, limit=300_000)
    if status != 200 or not html:
        return {"url": url, "title": "", "desc": "", "ok": False}
    title = re.search(r"<title[^>]*>(.*?)</title>", html, flags=re.I | re.S)
    desc = re.search(r'<meta[^>]+name=["\']description["\'][^>]+content=["\'](.*?)["\']',
                     html, flags=re.I | re.S)
    ogd = re.search(r'<meta[^>]+property=["\']og:description["\'][^>]+content=["\'](.*?)["\']',
                    html, flags=re.I | re.S)
    return {
        "url": url,
        "title": _clip(_clean(title.group(1)) if title else "", 90),
        "desc": _clip(_clean(desc.group(1)) if desc else (
            _clean(ogd.group(1)) if ogd else ""), 120),
        "ok": True,
    }


def build_llms(url: str, brand_name: str = "", max_pages: int = 12,
               timeout: int = 15, log=print) -> str:
    parts = urlsplit(url.rstrip("/") or "")
    if not parts.scheme or not parts.netloc:
        raise RuntimeError(f"地址不合法：{url}（要以 https:// 开头）")
    root = f"{parts.scheme}://{parts.netloc}"

    log(f"· 发现 {root} 的页面")
    urls = _sitemap_urls(root, timeout=timeout)
    if not urls:
        raise RuntimeError("没有发现任何页面（首页可能打不开，或站点全用 JS 渲染）")

    # 首页优先，其余按路径深度排（浅的更像入口页）
    urls.sort(key=lambda u: (u.rstrip("/") != root, len(urlsplit(u).path)))
    picks = urls[:max_pages]
    log(f"  共 {len(urls)} 条，取前 {len(picks)} 条抓元信息")

    pages = []
    for i, u in enumerate(picks, 1):
        meta = _page_meta(u, timeout=timeout)
        if meta["ok"]:
            pages.append(meta)
        if i % 4 == 0:
            log(f"  已抓 {i}/{len(picks)}")

    if not pages:
        raise RuntimeError("所有页面都抓不到元信息")

    _, home = fetch_text(root + "/", timeout=timeout, limit=300_000)
    site_title = re.search(r"<title[^>]*>(.*?)</title>", home or "", flags=re.I | re.S)
    name = brand_name or (_clean(site_title.group(1))[:60] if site_title else parts.netloc)
    summary = ""
    m = re.search(r'<meta[^>]+name=["\']description["\'][^>]+content=["\'](.*?)["\']',
                  home or "", flags=re.I | re.S)
    if m:
        summary = _clean(m.group(1))[:150]
    summary = summary or f"{name} 官方站点的核心页面索引。"

    groups: dict[str, list[dict]] = {}
    for p in pages:
        groups.setdefault(_section_of(urlsplit(p["url"]).path), []).append(p)

    order = ["核心页面", "产品", "文档与帮助", "文章", "价格", "案例", "关于", "其他页面"]
    lines = [
        f"# {name}",
        "",
        f"> {summary}",
        "",
        f"站点：{root} · 生成日期 {date.today().isoformat()} · "
        f"由 geo-system 抓取生成，请人工校订描述后再发布。",
        "",
    ]
    for label in order:
        items = groups.get(label)
        if not items:
            continue
        lines.append(f"## {label}")
        lines.append("")
        for p in items:
            title = p["title"] or urlsplit(p["url"]).path
            note = f": {p['desc']}" if p["desc"] else ""
            lines.append(f"- [{title}]({p['url']}){note}")
        lines.append("")

    text = "\n".join(lines).rstrip() + "\n"
    log(f"  生成 {len(pages)} 行链接，{len(groups)} 个分组")
    return text
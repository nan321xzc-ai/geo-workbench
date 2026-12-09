"""站点 URL 发现：优先读 sitemap，没有就轻量爬一遍内链。

两个命令共用：
  geo sitemap  生成站点地图草稿
  geo llms     生成 llms.txt 草稿（没有 sitemap 也能跑）

对目标站点的请求很克制：只抓 HTML、跳图片/文件、默认 100 页上限、每页间隔 0.12s。
"""

from __future__ import annotations

import re
import time
import urllib.parse
from datetime import date

from .siteaudit import fetch_text, parse_robots

SKIP_EXT = (
    ".jpg", ".jpeg", ".png", ".gif", ".svg", ".webp", ".ico", ".bmp",
    ".pdf", ".zip", ".rar", ".7z", ".mp4", ".mp3", ".avi", ".mov",
    ".css", ".js", ".json", ".xml", ".txt", ".woff", ".woff2", ".ttf",
)

HREF_RE = re.compile(r'<a[^>]+href=["\']([^"\'>]+)["\']', re.I)


def _norm(url: str) -> str:
    """去锚点、去末尾斜杠（根路径保留）。"""
    url = url.split("#")[0].strip()
    if url.endswith("/") and url.count("/") > 3:
        url = url.rstrip("/")
    return url


def _same_host(url: str, host: str) -> bool:
    try:
        return urllib.parse.urlsplit(url).netloc.lower() == host.lower()
    except ValueError:
        return False


def _blocked_by_robots(path: str, rules: list[tuple[str, str]]) -> bool:
    """最长匹配优先，简单版即可覆盖常见写法。"""
    best_len, allowed = -1, True
    for kind, p in rules:
        if not p:
            continue
        if path.startswith(p) and len(p) > best_len:
            best_len, allowed = len(p), (kind == "allow")
    return not allowed


def from_sitemap(root: str, timeout: int = 15, limit: int = 2000) -> list[str]:
    """读 robots 里的 Sitemap，或 /sitemap.xml；支持 sitemapindex 展开一层。"""
    _, robots = fetch_text(root.rstrip("/") + "/robots.txt", timeout=timeout)
    _, sitemaps = parse_robots(robots)
    candidates = [urllib.parse.urljoin(root.rstrip("/") + "/", s) for s in sitemaps] or [
        root.rstrip("/") + "/sitemap.xml"]

    urls: list[str] = []
    for sm in candidates[:3]:
        status, body = fetch_text(sm, timeout=timeout)
        if status != 200 or not body:
            continue
        locs = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", body)
        if "<sitemapindex" in body:
            for child in locs[:5]:
                st2, b2 = fetch_text(child, timeout=timeout)
                if st2 == 200 and b2:
                    urls.extend(re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", b2))
        else:
            urls.extend(locs)
        if urls:
            break
    return [_norm(u) for u in dict.fromkeys(u.strip() for u in urls)][:limit]


def crawl(root: str, max_pages: int = 100, depth: int = 3,
          timeout: int = 12, log=print) -> list[str]:
    """从首页 BFS，只在同域内、跳过静态资源、遵守 robots。"""
    host = urllib.parse.urlsplit(root).netloc
    _, robots = fetch_text(root.rstrip("/") + "/robots.txt", timeout=timeout)
    groups, _ = parse_robots(robots)
    star_rules: list[tuple[str, str]] = []
    for agents, rules in groups:
        if any(a.strip() == "*" for a in agents):
            star_rules = rules
            break

    start = root.rstrip("/") + "/"
    queue: list[tuple[str, int]] = [(start, 0)]
    seen: set[str] = {start}
    out: list[str] = []

    while queue and len(out) < max_pages:
        url, d = queue.pop(0)
        status, html = fetch_text(url, timeout=timeout, limit=400_000)
        if status != 200 or not html:
            continue
        out.append(url)
        if len(out) % 20 == 0:
            log(f"  已抓 {len(out)} 页…")
        if d >= depth:
            continue

        for href in HREF_RE.findall(html):
            nxt = urllib.parse.urljoin(url, href)
            nxt = _norm(nxt)
            if not nxt.startswith("http"):
                continue
            if not _same_host(nxt, host):
                continue
            if nxt.lower().endswith(SKIP_EXT):
                continue
            path = urllib.parse.urlsplit(nxt).path or "/"
            if star_rules and _blocked_by_robots(path, star_rules):
                continue
            if nxt in seen:
                continue
            seen.add(nxt)
            queue.append((nxt, d + 1))

        time.sleep(0.12)

    return out


def discover(root: str, max_pages: int = 100, depth: int = 3,
             timeout: int = 15, log=print) -> tuple[list[str], str]:
    """返回 (urls, source)，source ∈ {sitemap, crawl}。"""
    root = root.rstrip("/")
    sm = from_sitemap(root, timeout=timeout, limit=max_pages)
    if sm:
        log(f"· 从 sitemap 读到 {len(sm)} 条 URL")
        return sm, "sitemap"
    log("· 没有可用 sitemap，改为爬内链（深度 3，上限 %d 页）" % max_pages)
    crawled = crawl(root, max_pages=max_pages, depth=depth, timeout=timeout, log=log)
    return crawled, "crawl"


def build_sitemap_xml(urls: list[str], root: str) -> str:
    today = date.today().isoformat()
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    root_norm = root.rstrip("/")
    for u in urls:
        depth = (urllib.parse.urlsplit(u).path or "/").strip("/").count("/")
        priority = "1.0" if u.rstrip("/") == root_norm else ("0.8" if depth == 0 else "0.6")
        loc = u.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        lines.append("  <url>")
        lines.append(f"    <loc>{loc}</loc>")
        lines.append(f"    <lastmod>{today}</lastmod>")
        lines.append("    <changefreq>weekly</changefreq>")
        lines.append(f"    <priority>{priority}</priority>")
        lines.append("  </url>")
    lines.append("</urlset>")
    return "\n".join(lines) + "\n"
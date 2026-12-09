"""站内 AI 抓取就绪度自检。

不需要 GEOFlow，也不需要对方给数据：直接问站点「AI 能不能吃到你」。
这是「内容有没有被看见」的物理前提——llms.txt、sitemap、结构化数据、AI 爬虫放行。

GEOFlow 的 AI 可见度只在超管后台，没有公开 API，
所以这条自检既是对 GEOFlow 输出的验收，也是独立于它的第二根轴。
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from urllib.parse import urljoin, urlsplit

from . import db

UA = "Mozilla/5.0 (compatible; GEOAudit/1.0)"

# (爬虫名, 说明)
AI_BOTS = [
    ("GPTBot", "OpenAI 索引"),
    ("OAI-SearchBot", "OpenAI 搜索"),
    ("ChatGPT-User", "ChatGPT 实时抓取"),
    ("ClaudeBot", "Anthropic"),
    ("PerplexityBot", "Perplexity"),
    ("Google-Extended", "Gemini"),
    ("Bytespider", "字节 / 豆包"),
    ("CCBot", "Common Crawl"),
    ("Applebot-Extended", "Apple 智能"),
    ("Bingbot", "Bing / Copilot"),
]

CHECKS = [
    ("robots_ai", "AI 爬虫放行", 25),
    ("llms_txt", "llms.txt", 20),
    ("sitemap", "sitemap", 15),
    ("structured", "结构化数据", 15),
    ("meta", "标题与摘要", 10),
    ("crawlable", "基础可抓取性", 15),
]


def _fetch(url: str, timeout: int = 15, limit: int = 600_000):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read(limit)
            return resp.status, raw.decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, ""
    except Exception:
        return 0, ""


def fetch_text(url: str, timeout: int = 15, limit: int = 600_000):
    """包一层，给 llms.txt 生成器复用。"""
    return _fetch(url, timeout=timeout, limit=limit)


def parse_robots(text: str):
    groups: list[tuple[list[str], list[tuple[str, str]]]] = []
    sitemaps: list[str] = []
    agents: list[str] = []
    rules: list[tuple[str, str]] = []
    for raw in (text or "").splitlines():
        line = raw.split("#")[0].strip()
        if not line or ":" not in line:
            continue
        key, _, val = line.partition(":")
        key, val = key.strip().lower(), val.strip()
        if key == "user-agent":
            if rules:
                groups.append((agents, rules))
                agents, rules = [], []
            agents.append(val)
        elif key in ("allow", "disallow"):
            rules.append((key, val))
        elif key == "sitemap":
            sitemaps.append(val)
    if agents or rules:
        groups.append((agents, rules))
    return groups, sitemaps


def bot_allowed(groups, bot: str) -> bool:
    target = None
    for agents, rules in groups:
        if any(a.lower() == bot.lower() for a in agents):
            target = rules
            break
    if target is None:
        for agents, rules in groups:
            if any(a.strip() == "*" for a in agents):
                target = rules
                break
    if target is None:
        return True
    allowed = True
    for kind, path in target:
        if path == "":
            continue
        if path in ("/", "/*"):
            allowed = kind == "allow"
    return allowed


def _html_signals(html: str) -> dict:
    def has(pattern: str) -> bool:
        return re.search(pattern, html, flags=re.I | re.S) is not None

    title = re.search(r"<title[^>]*>(.*?)</title>", html, flags=re.I | re.S)
    desc = re.search(
        r'<meta[^>]+name=["\']description["\'][^>]+content=["\'](.*?)["\']',
        html, flags=re.I | re.S)
    og = has(r'<meta[^>]+property=["\']og:')
    canonical = has(r'<link[^>]+rel=["\']canonical["\']')
    ld = len(re.findall(r'<script[^>]+application/ld\+json', html, flags=re.I))
    h1 = len(re.findall(r"<h1[\s>]", html, flags=re.I))
    noindex = has(r'<meta[^>]+name=["\']robots["\'][^>]+content=["\'][^"\']*noindex')
    text_len = len(re.sub(r"<[^>]+>", " ", html))
    return {
        "title": (title.group(1).strip()[:120] if title else ""),
        "description": (desc.group(1).strip()[:200] if desc else ""),
        "og": og, "canonical": canonical, "ld_json": ld, "h1": h1,
        "noindex": noindex, "text_len": text_len,
    }


def audit(url: str, timeout: int = 15, log=print) -> dict:
    base = url.rstrip("/")
    parts = urlsplit(base)
    root = f"{parts.scheme}://{parts.netloc}"

    log(f"· 审计 {base}")
    status, html = _fetch(base, timeout=timeout)
    if status != 200 or not html:
        raise RuntimeError(f"首页抓不到（HTTP {status}）。检查地址是否可公开访问。")

    _, robots_txt = _fetch(urljoin(root, "/robots.txt"), timeout=timeout)
    groups, sitemaps = parse_robots(robots_txt)

    bots = {name: bot_allowed(groups, name) for name, _ in AI_BOTS}
    allowed_ratio = sum(1 for v in bots.values() if v) / len(bots)

    _, llms = _fetch(urljoin(root, "/llms.txt"), timeout=timeout)
    llms_links = len(re.findall(r"^\s*[-*]\s*\[", llms, flags=re.M)) if llms else 0
    llms_headings = len(re.findall(r"^\s*#", llms, flags=re.M)) if llms else 0

    # robots.txt 里的 Sitemap 经常写成相对路径（/sitemap.xml），必须补全
    sm_urls = [urljoin(root + "/", s) for s in sitemaps] or [
        urljoin(root + "/", "/sitemap.xml")]
    sm_status, sm_body = _fetch(sm_urls[0], timeout=timeout)
    sm_locs = len(re.findall(r"<loc>", sm_body, flags=re.I))
    sm_exists = sm_status == 200 and sm_locs > 0

    sig = _html_signals(html)

    def ratio(cond_pairs):
        got = sum(w for ok, w in cond_pairs if ok)
        base_w = sum(w for _, w in cond_pairs)
        return got / base_w if base_w else 0.0

    scores = {
        "robots_ai": allowed_ratio,
        "llms_txt": ratio([(bool(llms), 0.6), (llms_links >= 5 or llms_headings >= 3, 0.4)]),
        "sitemap": 1.0 if sm_exists else (0.4 if sm_status == 200 else 0.0),
        "structured": ratio([(sig["ld_json"] > 0, 0.7), (sig["canonical"], 0.3)]),
        "meta": ratio([(bool(sig["title"]), 0.4), (bool(sig["description"]), 0.35),
                       (sig["og"], 0.25)]),
        "crawlable": ratio([(status == 200, 0.4), (not sig["noindex"], 0.2),
                            (sig["h1"] > 0, 0.2), (sig["text_len"] > 2000, 0.2)]),
    }

    checks = []
    total = 0.0
    for key, label, weight in CHECKS:
        r = max(0.0, min(1.0, scores[key]))
        total += r * weight
        checks.append({
            "key": key, "label": label, "weight": weight,
            "ratio": round(r, 3), "points": round(r * weight, 1),
            "detail": _detail(key, bots, llms, llms_links, sm_locs, sig),
        })

    score = round(total, 1)
    grade = ("A" if score >= 85 else "B" if score >= 70
             else "C" if score >= 50 else "D")
    log(f"  就绪度 {score}/100（{grade}）· AI 爬虫放行 {sum(bots.values())}/{len(bots)}"
        f" · llms.txt {'有' if llms else '无'} · sitemap {'有' if sm_exists else '无'}")

    return {
        "url": base, "score": score, "grade": grade,
        "checks": checks, "bots": bots,
        "signals": {k: sig[k] for k in ("title", "description", "ld_json", "h1", "noindex")},
    }


def _detail(key, bots, llms, llms_links, sm_locs, sig) -> str:
    if key == "robots_ai":
        blocked = [n for n, ok in bots.items() if not ok]
        return ("全部放行" if not blocked else "被拒：" + "、".join(blocked))
    if key == "llms_txt":
        return f"{llms_links} 条链接" if llms else "未提供（这是 AI 优先读的站点摘要）"
    if key == "sitemap":
        return f"{sm_locs} 条 URL" if sm_locs else "未找到可用 sitemap"
    if key == "structured":
        return f"JSON-LD {sig['ld_json']} 段，canonical {'有' if sig['canonical'] else '无'}"
    if key == "meta":
        return (f"title {'有' if sig['title'] else '无'}，"
                f"description {'有' if sig['description'] else '无'}，"
                f"og {'有' if sig['og'] else '无'}")
    if key == "crawlable":
        return f"H1 {sig['h1']} 个，正文 {sig['text_len']} 字符" + \
               ("，⚠ noindex" if sig["noindex"] else "")
    return ""


def audit_and_store(conn, brand_row, url: str | None = None, log=print) -> dict:
    brand = db.brand_dict(brand_row)
    target = (url or brand.get("site") or "").strip()
    if not target:
        raise RuntimeError(
            f"品牌 {brand['name']} 没有配置站点。用 --url 指定，"
            f"或在 config/brands.json 里加 \"site\": \"https://你的域名\"。")
    result = audit(target, log=log)
    conn.execute(
        "INSERT INTO site_audits(brand_id,url,score,grade,checks,bots,created_at) "
        "VALUES(?,?,?,?,?,?,?)",
        (brand["id"], result["url"], result["score"], result["grade"],
         json.dumps(result["checks"], ensure_ascii=False),
         json.dumps(result["bots"], ensure_ascii=False),
         db.now()),
    )
    conn.commit()
    result["brand"] = brand["name"]
    return result
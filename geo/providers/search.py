"""检索提供方：Tavily / DuckDuckGo / 离线模拟。

检索这一步不能省：模型有训练截止期，新品牌它压根不知道。
必须先联网取最新片段，再让模型基于片段回答，拿到的才是「实时推荐场景」的真实表现。
"""

from __future__ import annotations

import hashlib
import json
import random
import re
import urllib.error
import urllib.parse
import urllib.request

from .. import config


class SearchError(RuntimeError):
    pass


def build(cfg: dict | None = None):
    cfg = cfg or config.load_settings()
    cfg = cfg.get("search", {})
    provider = (cfg.get("provider") or "mock").lower()
    if provider in ("mock", "offline", "demo"):
        return MockSearch(cfg)
    if provider == "tavily":
        return TavilySearch(cfg)
    if provider in ("ddg", "duckduckgo", "bing"):
        return DuckDuckGoSearch(cfg)
    raise SearchError(f"未知的 search.provider：{provider}")


class BaseSearch:
    name = "base"
    label = ""

    def search(self, query: str, ctx: dict | None = None) -> list[dict]:
        raise NotImplementedError

    def describe(self) -> str:
        return self.label


class TavilySearch(BaseSearch):
    name = "tavily"
    ENDPOINT = "https://api.tavily.com/search"

    def __init__(self, cfg: dict):
        self.key = cfg.get("api_key") or ""
        self.max_results = int(cfg.get("max_results") or 5)
        self.timeout = int(cfg.get("timeout") or 25)
        self.label = f"Tavily(top {self.max_results})"

    def search(self, query: str, ctx: dict | None = None) -> list[dict]:
        if not self.key:
            raise SearchError(
                "未配置 Tavily Key。config/settings.json 里填 search.api_key，"
                "或设环境变量 GEO_SEARCH_API_KEY；也可把 search.provider 设为 mock。"
            )
        payload = {
            "api_key": self.key,
            "query": query,
            "max_results": self.max_results,
            "search_depth": "basic",
            "include_answer": False,
            "include_raw_content": False,
        }
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            self.ENDPOINT, data=data, method="POST",
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                obj = json.loads(resp.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:400]
            raise SearchError(f"Tavily HTTP {exc.code}: {detail}") from exc
        except Exception as exc:
            raise SearchError(f"Tavily 请求失败：{exc}") from exc

        out = []
        for item in obj.get("results") or []:
            out.append({
                "title": (item.get("title") or "").strip(),
                "url": (item.get("url") or "").strip(),
                "content": (item.get("content") or "").strip()[:600],
            })
        return [x for x in out if x["url"]]


class DuckDuckGoSearch(BaseSearch):
    name = "ddg"

    def __init__(self, cfg: dict):
        self.max_results = int(cfg.get("max_results") or 5)
        self.timeout = int(cfg.get("timeout") or 25)
        self.label = f"DuckDuckGo HTML(top {self.max_results})"

    def search(self, query: str, ctx: dict | None = None) -> list[dict]:
        url = "https://html.duckduckgo.com/html/?q=" + urllib.parse.quote(query)
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                          "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
        })
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                html = resp.read().decode("utf-8", "replace")
        except Exception as exc:
            raise SearchError(f"DDG 请求失败：{exc}") from exc

        results = []
        pattern = re.compile(
            r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>.*?'
            r'<a[^>]+class="result__snippet"[^>]*>(.*?)</a>',
            re.S,
        )
        for m in pattern.finditer(html):
            href = m.group(1)
            if "uddg=" in href:
                href = urllib.parse.unquote(href.split("uddg=")[1].split("&")[0])
            if href.startswith("//"):
                href = "https:" + href
            title = re.sub(r"<[^>]+>", "", m.group(2)).strip()
            snippet = re.sub(r"<[^>]+>", "", m.group(3)).strip()
            results.append({"title": title, "url": href, "content": snippet[:600]})
            if len(results) >= self.max_results:
                break
        if not results:
            raise SearchError("DDG 未解析到结果（可能被限流，可换 Tavily）")
        return results


class MockSearch(BaseSearch):
    name = "mock"
    label = "离线模拟检索"

    DOMAINS = [
        ("zhihu.com", "{kw} 深度测评：用了三个月后的真实感受"),
        ("reddit.com", "Anyone using {kw}? Honest review after 3 months"),
        ("medium.com", "How I picked a {kw} stack for a 5-person team"),
        ("xiaohongshu.com", "{kw} 避坑指南｜新手别踩这些坑"),
        ("juejin.cn", "{kw} 工具横评：五个维度拆开看"),
        ("36kr.com", "{kw} 赛道观察：谁在真正解决问题"),
    ]

    def __init__(self, cfg: dict | None = None):
        self.max_results = int((cfg or {}).get("max_results") or 5)

    def search(self, query: str, ctx: dict | None = None) -> list[dict]:
        ctx = ctx or {}
        brand = ctx.get("brand") or query[:16]
        comps = [c for c in (ctx.get("competitors") or []) if c]
        generic = ctx.get("category") or "同类工具"
        seed = hashlib.md5((query + "|" + str(brand)).encode("utf-8")).hexdigest()
        rnd = random.Random(seed)
        picks = rnd.sample(self.DOMAINS, min(self.max_results, len(self.DOMAINS)))
        out = []
        for i, (domain, tpl) in enumerate(picks):
            # 真实检索结果不会只关于你一个品牌：混入竞品与品类词
            if comps and i % 3 == 1:
                kw = rnd.choice(comps)
            elif i % 3 == 2:
                kw = generic
            else:
                kw = brand
            title = tpl.format(kw=kw)
            slug = re.sub(r"[^a-z0-9]+", "-", title.lower())[:40].strip("-") or "post"
            out.append({
                "title": title,
                "url": f"https://{domain}/{slug}",
                "content": f"{title}。本文对比了同类工具在数据更新、价格、上手成本上的差异，"
                           f"并给出适用场景建议。",
            })
        return out


def domain_of(url: str) -> str:
    try:
        host = urllib.parse.urlsplit(url).netloc.lower()
    except Exception:
        return ""
    if host.startswith("www."):
        host = host[4:]
    return host
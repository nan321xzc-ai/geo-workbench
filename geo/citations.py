"""AI 信源检测：调用各 AI 平台自带的联网搜索，记录它们实际引用的网页。

当前支持：qwen（DashScope 通义千问，用 llm 配置里的 key）。
以后在 settings.json 的 citations.platforms 里加 kimi / doubao / glm。
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request

SCHEMA = """
CREATE TABLE IF NOT EXISTS citations(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  brand_id INTEGER, platform TEXT, prompt_id INTEGER,
  question TEXT, answer TEXT, refs TEXT DEFAULT '[]',
  mentioned INTEGER DEFAULT 0, competitors TEXT DEFAULT '[]',
  created_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_citations_brand ON citations(brand_id, platform);
"""


def ensure_table(conn):
    conn.executescript(SCHEMA)
    conn.commit()


def domain_of(url: str) -> str:
    try:
        h = urllib.parse.urlsplit(url).netloc.lower()
        return h[4:] if h.startswith("www.") else h
    except Exception:
        return ""


def _post(url, key, payload, timeout=120):
    req = urllib.request.Request(
        url, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        method="POST", headers={"Content-Type": "application/json",
                                "Authorization": f"Bearer {key}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"HTTP {exc.code}: {exc.read().decode('utf-8','replace')[:300]}")


def ask_qwen(question: str, cfg: dict) -> dict:
    """通义联网搜索：必须走流式 + agent 策略才有引用（见 providers/qwen_search.py）。"""
    from .providers import qwen_search
    res = qwen_search.ask(question, {**cfg, "brief": True, "max_output_tokens": 800})
    return {"answer": res["answer"], "refs": res["sources"]}


def ask_doubao(question: str, cfg: dict) -> dict:
    """火山方舟 Responses API + web_search 工具；引用在 annotations 里。"""
    payload = {
        "model": cfg.get("model") or "doubao-seed-2-1-lite-260915",
        "input": [{"role": "user", "content": question}],
        "tools": [{"type": "web_search", "max_keyword": 3}],
        "max_output_tokens": 1500,
    }
    obj = _post("https://ark.cn-beijing.volces.com/api/v3/responses",
                cfg.get("api_key") or "", payload, timeout=180)
    answer, refs, seen = "", [], set()
    for item in obj.get("output") or []:
        for c in item.get("content") or []:
            answer += c.get("text") or ""
            for a in c.get("annotations") or []:
                u = (a.get("url") or "").strip()
                if u and u not in seen:
                    seen.add(u)
                    refs.append({"title": a.get("title") or "", "url": u,
                                 "site": a.get("site_name") or domain_of(u)})
    return {"answer": answer, "refs": refs}


PLATFORMS = {"qwen": ("通义千问", ask_qwen), "doubao": ("豆包", ask_doubao)}


def platform_cfgs(settings: dict) -> dict:
    """平台名 -> 配置。qwen 默认复用 llm 配置（若是 dashscope）。"""
    out = {}
    extra = (settings.get("citations") or {}).get("platforms") or {}
    llm = settings.get("llm") or {}
    if "dashscope" in (llm.get("base_url") or "") or llm.get("provider") == "dashscope":
        out["qwen"] = {"base_url": llm.get("base_url"), "api_key": llm.get("api_key"),
                       "model": "qwen-plus"}
    for k, v in extra.items():
        if k in PLATFORMS and (v or {}).get("api_key"):
            out[k] = v
    return out


def run(conn, brand: dict, prompts: list, settings: dict, log=print, limit=None) -> dict:
    ensure_table(conn)
    cfgs = platform_cfgs(settings)
    if not cfgs:
        log("× 没有可用平台：需要 DashScope key（llm 配置）或 citations.platforms")
        return {"ok": 0, "failed": 0}
    names = [n for n in [brand.get("name")] + list(brand.get("aliases") or []) if n]
    comps = list(brand.get("competitors") or [])
    ok = failed = 0
    todo = prompts[:limit] if limit else prompts
    for plat, cfg in cfgs.items():
        label, fn = PLATFORMS[plat]
        log(f"· {label}：{len(todo)} 个问题")
        for p in todo:
            q = p.get("question") or p.get("text") or ""
            try:
                res = fn(q, cfg)
            except Exception as exc:
                failed += 1
                log(f"  ✗ {q[:24]} {str(exc)[:80]}")
                continue
            ans = res["answer"]
            mentioned = int(any(n.lower() in ans.lower() for n in names))
            hit = [c for c in comps if c and c.lower() in ans.lower()]
            conn.execute(
                "INSERT INTO citations(brand_id,platform,prompt_id,question,answer,refs,"
                "mentioned,competitors,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                (brand["id"], plat, p.get("id"), q, ans,
                 json.dumps(res["refs"], ensure_ascii=False), mentioned,
                 json.dumps(hit, ensure_ascii=False), time.strftime("%Y-%m-%d %H:%M:%S")))
            conn.commit()
            ok += 1
            log(f"  ✓ {q[:24]} → {len(res['refs'])} 条引用{'，提到本品牌' if mentioned else ''}")
    return {"ok": ok, "failed": failed}


def stats(conn, brand: dict) -> dict:
    ensure_table(conn)
    rows = [dict(r) if not isinstance(r, dict) else r for r in conn.execute(
        "SELECT * FROM citations WHERE brand_id=? ORDER BY id DESC", (brand["id"],))]
    site = domain_of(brand.get("site") or "")
    from collections import Counter
    by_plat: dict = {}
    for r in rows:
        refs = json.loads(r["refs"] or "[]")
        d = by_plat.setdefault(r["platform"], {"n": 0, "mentioned": 0, "refs": 0,
                                               "domains": Counter(), "own": 0})
        d["n"] += 1
        d["mentioned"] += r["mentioned"] or 0
        d["refs"] += len(refs)
        for s in refs:
            dm = domain_of(s["url"])
            d["domains"][dm] += 1
            if site and site in dm:
                d["own"] += 1
    for d in by_plat.values():
        d["top"] = d.pop("domains").most_common(15)
    return {"rows": rows, "platforms": by_plat, "site": site}

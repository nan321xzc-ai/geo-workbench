"""问题库维护：语义去重 + 自动扩题。

去重分两级：
  1. 向量相似度（DashScope text-embedding-v3）找出语义相近的候选对，带磁盘缓存；
  2. 高置信（≥0.90）直接归档；0.80–0.90 交给模型逐对确认后再归档。
重复的只保留一条（优先保留有采集记录的），其余 active=0 归档，不物理删除，随时可启用回来。
"""
from __future__ import annotations

import difflib
import hashlib
import json
import math
import re
import urllib.error
import urllib.request

from . import config, db
from .providers import llm as llm_mod
from . import prompts as P

PUNCT = re.compile(r"[\s，。！？、,.!?；;：:\"'“”‘’()（）【】\[\]~～—-]")
CACHE = config.DATA_DIR / "emb_cache.json"
AUTO = 0.90          # 相似度 ≥ 此值直接归档
MAYBE = 0.80         # 到此值之间需要模型确认


def norm(t: str) -> str:
    return PUNCT.sub("", (t or "").lower())


def _ratio(a: str, b: str) -> float:
    if abs(len(a) - len(b)) > 18:
        return 0.0
    return difflib.SequenceMatcher(None, a, b).ratio()


# ---------------------------------------------------------------- 向量
def _load_cache() -> dict:
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_cache(c: dict) -> None:
    try:
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        CACHE.write_text(json.dumps(c), encoding="utf-8")
    except Exception:
        pass


def embed(texts: list[str], settings: dict) -> list[list[float]] | None:
    """返回向量；接口不可用时返回 None，调用方退回字面比对。"""
    key = ((settings.get("llm") or {}).get("api_key") or "")
    if not key:
        return None
    cache = _load_cache()
    out, todo = [], []
    for t in texts:
        h = hashlib.sha1(t.encode("utf-8")).hexdigest()
        if h in cache:
            out.append(cache[h])
        else:
            out.append(None)
            todo.append((h, t))
    if todo:
        try:
            for i in range(0, len(todo), 10):
                chunk = todo[i:i + 10]
                req = urllib.request.Request(
                    "https://dashscope.aliyuncs.com/compatible-mode/v1/embeddings",
                    data=json.dumps({"model": "text-embedding-v3",
                                     "input": [t for _, t in chunk]}).encode(),
                    headers={"Content-Type": "application/json",
                             "Authorization": "Bearer " + key}, method="POST")
                r = json.loads(urllib.request.urlopen(req, timeout=60).read().decode())
                for (h, _), d in zip(chunk, r["data"]):
                    cache[h] = d["embedding"]
            _save_cache(cache)
            out = [cache[hashlib.sha1(t.encode("utf-8")).hexdigest()] for t in texts]
        except Exception:
            return None
    return out


def _cos(a, b) -> float:
    s = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)); nb = math.sqrt(sum(y * y for y in b))
    return s / (na * nb) if na and nb else 0.0


def candidate_pairs(conn, brand_id: int, settings: dict, limit: int = 60):
    """返回 [(相似度, a, b)]，a/b 是含 id/text/runs 的 dict。优先用向量，失败退回字面。"""
    rows = [dict(r) for r in conn.execute(
        "SELECT p.id,p.text,p.intent,COALESCE(p.active,1) a,"
        "(SELECT COUNT(*) FROM runs r WHERE r.prompt_id=p.id) runs "
        "FROM prompts p WHERE p.brand_id=? ORDER BY p.id", (brand_id,))]
    if len(rows) < 2:
        return []
    vecs = embed([r["text"] for r in rows], settings)
    out = []
    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            if vecs:
                c = _cos(vecs[i], vecs[j])
            else:
                a, b = norm(rows[i]["text"]), norm(rows[j]["text"])
                c = 1.0 if a == b else _ratio(a, b)
            if c >= (MAYBE if vecs else 0.55):
                out.append((round(c, 3), rows[i], rows[j]))
    out.sort(key=lambda x: -x[0])
    return out[:limit]


# ---------------------------------------------------------------- 模型确认
def ai_judge(llm, pairs: list, log=print) -> list[dict]:
    results = []
    for start in range(0, len(pairs), 12):
        batch = pairs[start:start + 12]
        listing = "\n".join(
            f'{k}. [A/{a.get("intent") or "-"}] {a["text"]}\n   [B/{b.get("intent") or "-"}] {b["text"]}'
            for k, (_, a, b) in enumerate(batch, 1))
        msgs = [
            {"role": "system", "content": "你是严格的问题库审核员，只输出 JSON，不要代码块。"},
            {"role": "user", "content":
                f"判断每一对问题是不是「同一个问题」——用户想要的答案是同一套。\n\n{listing}\n\n"
                "必须同时满足才算：\n"
                "1. 问题类型相同（不同类型一律不算）；\n"
                "2. 对象相同：对比类里比较的对手必须一致（和绿米比 ≠ 和摩根比）；\n"
                "3. 诉求相同：问品牌 ≠ 问价格 ≠ 问安装时机 ≠ 问售后 ≠ 问兼容性；"
                "问选型 ≠ 问施工细节（「有线无线怎么选」≠「布线要注意什么」）。\n"
                "措辞、语气、详略不同不影响判定。拿不准一律填 false。\n"
                '输出：{"results":[{"id":1,"same":true}]}'},
        ]
        try:
            raw = llm.chat(msgs, task="questions", ctx={"count": len(batch)}, temperature=0,
                           response_json=True)
            got = llm_mod.extract_json(raw).get("results") or []
        except Exception as exc:
            log(f"  ! 判重失败：{str(exc)[:90]}")
            continue
        by_id = {}
        for it in got:
            try:
                by_id[int(it.get("id"))] = bool(it.get("same"))
            except (TypeError, ValueError):
                continue
        for k, (r, a, b) in enumerate(batch, 1):
            if by_id.get(k) and (a.get("intent") or "") == (b.get("intent") or ""):
                results.append({"keep": None, "drop": None, "ratio": r,
                                "keep_text": a["text"], "drop_text": b["text"],
                                "_a": a, "_b": b, "by": "ai"})
    return results


# ---------------------------------------------------------------- 主流程
def merge_pairs(conn, brand_id: int, llm=None, settings: dict | None = None, log=print) -> list[dict]:
    settings = settings or config.load_settings()
    cands = candidate_pairs(conn, brand_id, settings)
    if not cands:
        return []

    def pick(a, b):
        return (a, b) if (a["runs"], -a["id"]) >= (b["runs"], -b["id"]) else (b, a)

    sure = [(r, a, b) for r, a, b in cands if r >= AUTO]
    maybe = [(r, a, b) for r, a, b in cands if MAYBE <= r < AUTO]
    judged = []
    if maybe and llm:
        log(f"  · {len(sure)} 组高置信，{len(maybe)} 组交给模型确认")
        judged = ai_judge(llm, maybe, log=log)
    out, seen = [], set()
    edges = []
    for r, a, b in sure:
        edges.append((r, a, b))
    for p in judged:
        a, b = p.pop("_a"), p.pop("_b")
        edges.append((p["ratio"], a, b))
    if not edges:
        log("  · 没有需要归档的重复")
        return []
    # 不做链式合并（A≈B、B≈C 会把不同问题连成一片），只处理两两配对：
    # 按相似度从高到低，每条最多归档一次；已归档的节点不再参与后续配对。
    edges.sort(key=lambda e: -e[0])
    for r, a, b in edges:
        if a["id"] in seen or b["id"] in seen:
            continue
        keep, drop = ((a, b) if (a["runs"], -a["id"]) >= (b["runs"], -b["id"]) else (b, a))
        seen.add(drop["id"])
        out.append({"keep": keep["id"], "drop": drop["id"], "ratio": r,
                    "keep_text": keep["text"], "drop_text": drop["text"], "by": "pair"})
    return out


def archive_dups(conn, brand_id: int, llm=None, settings: dict | None = None,
                 log=print, max_ratio: float = 0.15) -> dict:
    pairs = merge_pairs(conn, brand_id, llm, settings, log=log)
    total = conn.execute("SELECT COUNT(*) c FROM prompts WHERE brand_id=? AND COALESCE(active,1)=1",
                         (brand_id,)).fetchone()["c"]
    cap = max(1, int(total * max_ratio))
    n = 0
    for p in pairs:
        if n >= cap:
            log(f"  ! 已达单次上限 {cap} 条，其余下次再处理")
            break
        cur = conn.execute("SELECT COALESCE(active,1) a FROM prompts WHERE id=? AND brand_id=?",
                           (p["drop"], brand_id)).fetchone()
        if not cur or not cur["a"]:
            continue
        conn.execute("UPDATE prompts SET active=0, archived_reason='重复归档', archived_into=? WHERE id=?",
                     (p["keep"], p["drop"]))
        n += 1
        log(f"  · 归档 #{p['drop']}「{p['drop_text'][:24]}」，保留 #{p['keep']}")
    conn.commit()
    return {"archived": n, "pairs": pairs}


def _llm_search_questions(cat: str, settings: dict, log=print) -> list[str]:
    """用 DashScope 自带联网搜索（和「AI 信源」同一套接口）找真实讨论，
    让模型只复述搜索结果里出现过的提问，附来源标题。"""
    import urllib.request
    key = (settings.get("llm") or {}).get("api_key") or ""
    if not key:
        return []
    prompt = (
        f"请用联网搜索查一下网友在讨论「{cat}」时，真实提出过哪些问题。\n"
        "只列出搜索结果里**确实出现**的用户提问或讨论标题所对应的问句，不要自行发挥，不要编造。\n"
        "输出 JSON：{\"items\":[{\"q\":\"用户的问题（口语化，20-40字）\",\"src\":\"来源站点或标题关键词\"}]}\n"
        "最多 20 条，覆盖不同角度：选品牌、比价格、装修时机、售后靠谱度、有线无线、和竞品比较。"
    )
    payload = {
        "model": "qwen-plus",
        "input": {"messages": [{"role": "user", "content": prompt}]},
        "parameters": {"enable_search": True, "result_format": "message", "max_tokens": 1800,
                       "search_options": {"enable_source": True, "forced_search": True}},
    }
    try:
        req = urllib.request.Request(
            "https://dashscope.aliyuncs.com/api/v1/services/aigc/text-generation/generation",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json", "Authorization": "Bearer " + key},
            method="POST")
        obj = json.loads(urllib.request.urlopen(req, timeout=120).read().decode())
        out = obj.get("output") or {}
        text = (out.get("choices") or [{}])[0].get("message", {}).get("content") or ""
        hits = len((out.get("search_info") or {}).get("search_results") or [])
        log(f"  · 联网搜索命中 {hits} 条网页")
        data = llm_mod.extract_json(text)
        items = data.get("items") or []
        log(f"  · 模型从结果里提炼 {len(items)} 条提问")
        return [i.get("q", "").strip() for i in items if i.get("q")]
    except Exception as exc:
        log(f"  ! 联网搜索失败：{str(exc)[:90]}")
        return []


def _qwen_mine(cat: str, settings: dict, count: int = 10, log=print) -> list[dict]:
    """用通义联网搜索挖真实提问，返回 [{text,intent,src}]。"""
    llm = settings.get("llm") or {}
    key = llm.get("api_key") or ""
    if not key:
        return []
    prompt = (
        f"用联网搜索查一下：网友在讨论「{cat}」时，真实提出过哪些问题。\n"
        "只列出搜索结果里确实出现的用户提问、或讨论标题对应的问句，不要编造，不要抄广告文案。\n"
        f"最多 {count} 条，覆盖这些角度：选品牌、比价格、装修时机、售后靠谱度、有线无线、和竞品对比。\n"
        "每条给出问题原文和来源站点。\n"
        '严格输出 JSON：{"items":[{"q":"用户问题（口语化，20-40字）",'
        '"intent":"discovery|comparison|method|trust|purchase","src":"来源站点"}]}'
    )
    try:
        from .providers import qwen_search
        res = qwen_search.ask(prompt, {**llm, "brief": False, "max_output_tokens": 1500})
    except Exception as exc:
        log(f"  ! 通义联网搜索失败：{str(exc)[:90]}")
        return []
    log(f"  · 通义联网命中 {len(res['sources'])} 条网页")
    data = llm_mod.extract_json(res["answer"])
    items = data.get("items") or []
    out = [{"text": (it.get("q") or "").strip(),
            "intent": it.get("intent") or "discovery",
            "src": it.get("src") or ""}
           for it in items if (it.get("q") or "").strip()]
    log(f"  · 提炼出 {len(out)} 条真实提问")
    return out


def _doubao_mine(cat: str, settings: dict, count: int = 10, log=print) -> list[dict]:
    """用豆包（火山方舟）联网搜索挖真实提问，返回 [{text,intent,src}]。"""
    import urllib.request
    key = (((settings.get("citations") or {}).get("platforms") or {}).get("doubao") or {}).get("api_key") or ""
    if not key:
        return []
    prompt = (
        f"用联网搜索查一下：网友在讨论「{cat}」时，真实提出过哪些问题。\n"
        "只列出搜索结果里确实出现的用户提问、或讨论标题对应的问句，不要编造，不要抄广告文案。\n"
        f"最多 {count} 条，覆盖这些角度：选品牌、比价格、装修时机、售后靠谱度、有线无线、和竞品对比。\n"
        "每条给出问题原文和来源站点。\n"
        '严格输出 JSON：{"items":[{"q":"用户问题（口语化，20-40字）",'
        '"intent":"discovery|comparison|method|trust|purchase","src":"来源站点"}]}'
    )
    payload = {"model": "doubao-seed-2-1-lite-260915",
               "input": [{"role": "user", "content": prompt}],
               "tools": [{"type": "web_search", "max_keyword": 3}],
               "max_output_tokens": 2200}
    try:
        req = urllib.request.Request(
            "https://ark.cn-beijing.volces.com/api/v3/responses",
            data=json.dumps(payload, ensure_ascii=False).encode(), method="POST",
            headers={"Content-Type": "application/json", "Authorization": "Bearer " + key})
        r = json.loads(urllib.request.urlopen(req, timeout=180).read().decode())
    except Exception as exc:
        log(f"  ! 豆包联网搜索失败：{str(exc)[:90]}")
        return []
    text, refs = "", []
    for item in r.get("output") or []:
        for c in item.get("content") or []:
            text += c.get("text") or ""
            for a in c.get("annotations") or []:
                if a.get("url"):
                    refs.append(a.get("url"))
    log(f"  · 豆包联网命中 {len(refs)} 条网页")
    data = llm_mod.extract_json(text)
    items = data.get("items") or []
    out = []
    for it in items:
        q = (it.get("q") or "").strip()
        if q:
            out.append({"text": q, "intent": it.get("intent") or "discovery",
                        "src": it.get("src") or ""})
    log(f"  · 提炼出 {len(out)} 条真实提问")
    return out


def mine_from_search(conn, brand: dict, settings: dict, count: int = 10, llm=None,
                     log=print) -> dict:
    """从真实联网搜索里挖用户问题。

    优先用豆包（火山方舟）联网搜索：能拿到真实网页标题和链接，提炼出的提问更接近真人在问。
    没有豆包 Key 时退回工作台自己的检索（DDG/Tavily）。
    """
    from .providers import search as search_mod
    llm = llm or llm_mod.build(settings)
    cat = brand.get("category") or "全屋智能"

    items = _qwen_mine(cat, settings, count, log=log)
    engine = "通义"
    if not items:
        log("· 通义没拿到结果，尝试豆包")
        items = _doubao_mine(cat, settings, count, log=log)
        engine = "豆包"
    materials = items
    if not items:
        log("· 没有豆包 Key 或搜索失败，改用站内检索（DDG/Tavily）")
        site_q = [f"{cat} 哪个品牌好", f"{cat} 怎么选 避坑", f"{cat} 多少钱 预算",
                  f"{cat} 值不值得装", f"{cat} 装修 什么时候装", f"{cat} 有线 无线", f"{cat} 售后 靠谱吗"]
        try:
            srch = search_mod.build(settings)
        except Exception as exc:
            log(f"× 检索不可用：{exc}")
            return {"added": 0, "skipped": 0, "found": 0}
        log(f"· 用 {srch.describe()} 搜真实讨论")
        mats, seen = [], set()
        for q in site_q:
            try:
                res = srch.search(q, ctx={"brand": brand["name"]})
            except Exception as exc:
                log(f"  ! 「{q}」搜索失败：{str(exc)[:60]}")
                continue
            for r in res or []:
                u = r.get("url") or ""
                if not u or u in seen:
                    continue
                seen.add(u)
                mats.append(f"标题：{r.get('title') or ''}\n摘要：{(r.get('content') or '')[:200]}")
        if not mats:
            log("× 两种搜索都没拿到材料（DDG 常被限流；建议配豆包 Key 或 Tavily）")
            return {"added": 0, "skipped": 0, "found": 0}
        materials = mats
        msgs = [
            {"role": "system", "content": "你是用户研究员，从真实讨论里提炼用户提问，只输出 JSON。"},
            {"role": "user", "content":
                f"下面是用户在讨论「{cat}」的真实帖子标题和摘要。\n\n" + "\n\n".join(mats[:40]) +
                f"\n\n请提炼出 {count} 条真实用户会向 AI 助手提的问题：口语化、20-40 字、要具体；"
                "覆盖 discovery/comparison/method/trust/purchase 五类意图。\n"
                '输出：{"questions":[{"text":"...","intent":"discovery","lang":"zh"}]}'},
        ]
        try:
            raw = llm.chat(msgs, task="questions", ctx={"brand": brand["name"], "count": count},
                           temperature=0.5, response_json=True)
            got = llm_mod.extract_json(raw).get("questions") or []
            items = [{"text": g.get("text", ""), "intent": g.get("intent") or "discovery"}
                     for g in got]
        except Exception as exc:
            log(f"× 提炼失败：{str(exc)[:90]}")
            return {"added": 0, "skipped": 0, "found": len(mats)}
        materials = got
    have = {norm(r["text"]) for r in conn.execute("SELECT text FROM prompts WHERE brand_id=?", (brand["id"],))}
    added = skipped = 0
    for q in items[:count]:
        text = (q.get("text") or "").strip()
        intent = q.get("intent") if q.get("intent") in ("discovery", "comparison", "method", "trust", "purchase") else "discovery"
        lang = q.get("lang") if q.get("lang") in ("zh", "en") else "zh"
        if not text:
            continue
        k = norm(text)
        if any(k == h or _ratio(k, h) >= 0.86 for h in have):
            skipped += 1
            continue
        if db.add_prompt(conn, brand["id"], text, intent, lang, "search"):
            have.add(k)
            added += 1
            log(f"  + {text[:42]}")
        else:
            skipped += 1
    return {"added": added, "skipped": skipped, "found": len(materials)}


def extend(conn, brand: dict, settings: dict, count: int = 5, llm=None, log=print) -> dict:
    """AI 生成新问题，去重后入库（source=auto）。"""
    llm = llm or llm_mod.build(settings)
    have = {norm(r["text"]) for r in conn.execute("SELECT text FROM prompts WHERE brand_id=?", (brand["id"],))}
    langs = settings.get("prompt_langs") or ["zh"]
    try:
        raw = llm.chat(
            P.questions_messages(brand["name"], brand.get("category") or "",
                                 brand.get("competitors") or [], count, langs),
            task="questions",
            ctx={"brand": brand["name"], "category": brand.get("category") or "",
                 "competitors": brand.get("competitors"), "count": count},
            temperature=0.85, response_json=True)
        items = llm_mod.extract_json(raw).get("questions") or []
    except Exception as exc:
        log(f"× 生成失败：{str(exc)[:90]}")
        return {"added": 0, "skipped": 0}
    added = skipped = 0
    for q in items:
        text = (q.get("text") or "").strip()
        intent = q.get("intent") if q.get("intent") in ("discovery", "comparison", "method", "trust", "purchase") else "discovery"
        lang = q.get("lang") if q.get("lang") in ("zh", "en") else "zh"
        if not text or lang not in langs:
            continue
        k = norm(text)
        if any(k == h or _ratio(k, h) >= 0.86 for h in have):
            skipped += 1
            continue
        if db.add_prompt(conn, brand["id"], text, intent, lang, "auto"):
            have.add(k)
            added += 1
            log(f"  + {text[:40]}")
        else:
            skipped += 1
    return {"added": added, "skipped": skipped}
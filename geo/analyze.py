"""第五步：缺口分析。把数字变成归因，再把归因变成可执行的内容方向。"""

from __future__ import annotations

import json
import statistics
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from . import config, db
from .providers import llm as llm_mod
from .providers.search import domain_of
from . import prompts as P


def _chunked(seq, n=400):
    for i in range(0, len(seq), n):
        yield seq[i: i + n]


def load_runs(conn, brand_id: int, days: int | None = None) -> list[dict]:
    sql = ("SELECT r.*, p.intent AS intent, p.lang AS lang FROM runs r "
           "JOIN prompts p ON p.id = r.prompt_id "
           "WHERE r.brand_id=? AND r.status='ok'")
    params: list = [brand_id]
    if days:
        since = (datetime.now() - timedelta(days=int(days))).isoformat(timespec="seconds")
        sql += " AND r.created_at >= ?"
        params.append(since)
    sql += " ORDER BY r.id ASC"
    return [dict(x) for x in conn.execute(sql, params)]


def load_mentions(conn, run_ids: list[int]) -> list[dict]:
    out = []
    for part in _chunked(run_ids):
        marks = ",".join("?" * len(part))
        out.extend(dict(x) for x in conn.execute(
            f"SELECT * FROM mentions WHERE run_id IN ({marks})", part))
    return out


def compute(conn, brand_row, days: int | None = None) -> dict:
    brand = db.brand_dict(brand_row)
    runs = load_runs(conn, brand["id"], days)
    base = {
        "brand": brand["name"], "brand_key": brand["key"],
        "total_runs": 0, "self_runs": 0, "mention_rate": 0.0, "som": 0.0,
        "avg_position": None, "sentiment": {}, "intents": [], "competitors": [],
        "sources": [], "trend": [], "missing_prompts": [], "days": 0,
        "prompts": 0, "runs": [],
    }
    if not runs:
        return base

    mentions = load_mentions(conn, [r["id"] for r in runs])
    by_run: dict[int, dict] = defaultdict(lambda: {"self": None, "comps": []})
    for m in mentions:
        if m["is_self"]:
            by_run[m["run_id"]]["self"] = m
        else:
            by_run[m["run_id"]]["comps"].append(m)

    self_runs = 0
    self_total = 0
    comp_total = 0
    positions: list[int] = []
    sentiments = Counter()
    comp_agg: dict[str, dict] = defaultdict(lambda: {"total": 0, "runs": 0, "labels": Counter()})
    sources = Counter()
    intent_agg = defaultdict(lambda: {"total": 0, "mentioned": 0})
    by_date = defaultdict(lambda: {"total": 0, "self": 0, "self_n": 0, "all_n": 0})
    missing = []
    run_summaries = []

    for r in runs:
        info = by_run[r["id"]]
        me = info["self"]
        yes = bool(me and me["mentioned"])
        date = (r["created_at"] or "")[:10]
        bucket = by_date[date]
        bucket["total"] += 1
        intent_agg[r["intent"]]["total"] += 1

        if yes:
            self_runs += 1
            bucket["self"] += 1
            intent_agg[r["intent"]]["mentioned"] += 1
            self_total += int(me["mention_count"] or 1)
            sentiments[me["sentiment"] or "neutral"] += 1
            if me["first_position"]:
                positions.append(int(me["first_position"]))
            bucket["self_n"] += int(me["mention_count"] or 1)
        else:
            if info["comps"]:
                missing.append({
                    "question": r["question"],
                    "competitors": sorted({c["target"] for c in info["comps"]})[:3],
                })

        for c in info["comps"]:
            n = int(c["mention_count"] or 1)
            comp_total += n
            bucket["all_n"] += n
            agg = comp_agg[c["target"]]
            agg["total"] += n
            agg["runs"] += 1
            for lb in json.loads(c["labels"] or "[]"):
                agg["labels"][lb] += 1

        for s in json.loads(r["sources"] or "[]"):
            d = domain_of(s.get("url", ""))
            if d:
                sources[d] += 1

        run_summaries.append({
            "id": r["id"], "question": r["question"], "intent": r["intent"],
            "mentioned": yes, "sentiment": (me["sentiment"] if yes else ""),
            "date": date,
            "competitors": "、".join(sorted({c["target"] for c in info["comps"]})),
            "sources": len(json.loads(r["sources"] or "[]")),
        })

    total_all = self_total + comp_total
    dates = sorted(by_date)
    trend = []
    for d in dates:
        b = by_date[d]
        trend.append({
            "date": d,
            "rate": b["self"] / b["total"] if b["total"] else 0.0,
            "som": (b["self_n"] / (b["self_n"] + b["all_n"])) if (b["self_n"] + b["all_n"]) else 0.0,
            "total": b["total"],
        })

    comps = [
        {
            "name": name,
            "total": v["total"],
            "runs": v["runs"],
            "share": (v["total"] / total_all) if total_all else 0.0,
            "labels": [lb for lb, _ in v["labels"].most_common(3)],
        }
        for name, v in sorted(comp_agg.items(), key=lambda kv: -kv[1]["total"])
    ]

    span_days = 1
    if dates:
        try:
            first = datetime.fromisoformat(dates[0])
            span_days = max(1, (datetime.now() - first).days + 1)
        except ValueError:
            span_days = len(dates)

    base.update({
        "total_runs": len(runs),
        "self_runs": self_runs,
        "mention_rate": self_runs / len(runs),
        "som": (self_total / total_all) if total_all else 0.0,
        "avg_position": statistics.mean(positions) if positions else None,
        "sentiment": dict(sentiments),
        "intents": [
            {"intent": k, "total": v["total"], "mentioned": v["mentioned"],
             "rate": v["mentioned"] / v["total"] if v["total"] else 0.0}
            for k, v in sorted(intent_agg.items(), key=lambda kv: -kv[1]["total"])
        ],
        "competitors": comps,
        "sources": [{"domain": d, "count": c} for d, c in sources.most_common(10)],
        "trend": trend,
        "missing_prompts": missing[:8],
        "days": span_days,
        "prompts": len({r["prompt_id"] for r in runs}),
        "runs": run_summaries,
    })
    return base


def stats_for_llm(d: dict) -> dict:
    return {
        "brand": d["brand"],
        "mention_rate": d["mention_rate"],
        "som": d["som"],
        "total_runs": d["total_runs"],
        "avg_position": d["avg_position"],
        "sentiment": d["sentiment"],
        "intents": [{"intent": i["intent"], "rate": round(i["rate"], 3)} for i in d["intents"]],
        "competitors": [{"name": c["name"], "total": c["total"],
                         "labels": c["labels"]} for c in d["competitors"][:6]],
        "sources": d["sources"][:6],
        "missing_prompts": d["missing_prompts"][:6],
    }


def _fallback_gap(d: dict) -> dict:
    return {
        "insights": [{
            "dimension": "可见度",
            "insight": f"提及率 {d['mention_rate']:.0%}，Share of Model {d['som']:.0%}。",
            "evidence": [f"{d['self_runs']}/{d['total_runs']}"],
            "priority": "P0" if d["mention_rate"] < 0.5 else "P1",
        }],
        "missing_angles": [{
            "angle": f"{d['brand']} 与主要竞品的横向对比",
            "why": "对比型提问是 AI 最常被触发的场景。",
            "target_channels": ["知乎"],
            "reference_competitor": d["competitors"][0]["name"] if d["competitors"] else "",
        }],
    }


def analyze_and_store(conn, brand_row, settings: dict | None = None,
                      persist: bool = True, log=print, batch_id: int = 0):
    settings = settings or config.load_settings()
    brand = db.brand_dict(brand_row)
    d = compute(conn, brand_row)
    if not d["total_runs"]:
        log("！没有可分析的采集记录，先跑 `python -m geo run`")
        return d, None

    llm = llm_mod.build(settings)
    stats = stats_for_llm(d)
    try:
        raw = llm.chat(P.gap_messages(stats), task="gap", ctx={"stats": stats},
                       temperature=0.2, response_json=True)
        gap = llm_mod.extract_json(raw)
    except Exception as exc:
        log(f"！缺口分析失败，使用本地兜底结论：{exc}")
        gap = _fallback_gap(d)

    if persist:
        conn.execute("DELETE FROM gaps WHERE brand_id=?", (brand["id"],))
        now = db.now()
        for ins in gap.get("insights") or []:
            conn.execute(
                "INSERT INTO gaps(brand_id,dimension,angle,insight,evidence,"
                "target_channels,priority,created_at) VALUES(?,?,?,?,?,?,?,?)",
                (brand["id"], str(ins.get("dimension") or "结论")[:40], None,
                 str(ins.get("insight") or "")[:800],
                 json.dumps(ins.get("evidence") or [], ensure_ascii=False),
                 "[]", str(ins.get("priority") or "P1")[:4], now),
            )
        for idx, ang in enumerate(gap.get("missing_angles") or []):
            conn.execute(
                "INSERT INTO gaps(brand_id,dimension,angle,insight,evidence,"
                "target_channels,priority,created_at) VALUES(?,?,?,?,?,?,?,?)",
                (brand["id"], "内容角度", str(ang.get("angle") or "")[:200],
                 str(ang.get("why") or "")[:600], "[]",
                 json.dumps(ang.get("target_channels") or [], ensure_ascii=False),
                 "P0" if idx < 2 else "P1", now),
            )
        # 留档这一轮的分析结果（供「运行历史 → 查看」）
        conn.execute(
            "INSERT INTO analysis_runs(brand_id,batch_id,mention_rate,som,top_topics,"
            "competitor_labels,angles,raw,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
            (brand["id"], int(batch_id), d["mention_rate"], d["som"],
             json.dumps(gap.get("top_topics") or [], ensure_ascii=False),
             json.dumps(gap.get("competitor_labels") or [], ensure_ascii=False),
             json.dumps(gap.get("missing_angles") or [], ensure_ascii=False),
             json.dumps(gap, ensure_ascii=False), now),
        )
        conn.commit()
    return d, gap


def stored_gaps(conn, brand_id: int) -> list[dict]:
    return [dict(x) for x in conn.execute(
        "SELECT * FROM gaps WHERE brand_id=? ORDER BY CASE priority "
        "WHEN 'P0' THEN 0 WHEN 'P1' THEN 1 ELSE 2 END, id", (brand_id,))]
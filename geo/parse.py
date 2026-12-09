"""第四步：解析 AI 回答。正则初筛 + LLM 精细分析。"""

from __future__ import annotations

import json
import re

from . import config, db
from .providers import llm as llm_mod
from . import prompts as P


def _regex_hit(answer: str, names: list[str]) -> dict:
    """廉价的兜底解析：够用，但拿不到情感和标签。"""
    if not answer:
        return {"mentioned": False, "mention_count": 0, "first_position": None,
                "sentiment": "neutral", "context": "", "our_labels": [],
                "competitors": [], "answer_summary": ""}
    hits = []
    for n in names:
        if not n:
            continue
        for m in re.finditer(re.escape(n), answer, flags=re.I):
            hits.append(m.start())
    hits.sort()
    return {
        "mentioned": bool(hits),
        "mention_count": len(hits),
        "first_position": 1 if hits else None,
        "sentiment": "neutral",
        "context": answer[max(0, hits[0] - 50): hits[0] + 70].replace("\n", " ") if hits else "",
        "our_labels": [],
        "competitors": [],
        "answer_summary": answer[:80].replace("\n", " "),
    }


def _normalize(data: dict, brand: dict) -> dict:
    out = {
        "mentioned": bool(data.get("mentioned")),
        "mention_count": int(data.get("mention_count") or 0),
        "first_position": data.get("first_position"),
        "sentiment": (data.get("sentiment") or "neutral").lower(),
        "context": (data.get("context") or "")[:600],
        "our_labels": [str(x)[:30] for x in (data.get("our_labels") or [])][:6],
        "competitors": [],
        "answer_summary": (data.get("answer_summary") or "")[:200],
    }
    if out["sentiment"] not in ("positive", "neutral", "negative"):
        out["sentiment"] = "neutral"
    try:
        out["first_position"] = int(out["first_position"]) if out["first_position"] else None
    except (TypeError, ValueError):
        out["first_position"] = None
    for c in data.get("competitors") or []:
        if not isinstance(c, dict) or not c.get("name"):
            continue
        out["competitors"].append({
            "name": str(c["name"])[:60],
            "mention_count": int(c.get("mention_count") or 1),
            "labels": [str(x)[:30] for x in (c.get("labels") or [])][:6],
            "context": str(c.get("context") or "")[:400],
        })
    return out


def parse_run(conn, run_row, brand: dict, llm, fast: bool = False) -> dict:
    answer = run_row["answer"] or ""
    names = [brand["name"]] + list(brand["aliases"])
    pre = _regex_hit(answer, names)

    # fast 模式下，正则都没命中就不再花钱调模型
    if fast and not pre["mentioned"]:
        data = pre
    else:
        try:
            raw = llm.chat(
                P.parse_messages(answer, brand["name"], brand["aliases"],
                                 brand["competitors"]),
                task="parse",
                ctx={"answer": answer, "brand": brand["name"],
                     "aliases": brand["aliases"], "competitors": brand["competitors"]},
                temperature=0.0, response_json=True,
            )
            data = _normalize(llm_mod.extract_json(raw), brand)
        except Exception as exc:
            data = pre
            data["_error"] = str(exc)[:300]

    conn.execute("DELETE FROM mentions WHERE run_id=?", (run_row["id"],))

    conn.execute(
        "INSERT INTO mentions(run_id,brand_id,target,is_self,mentioned,mention_count,"
        "first_position,sentiment,context,labels) VALUES(?,?,?,?,?,?,?,?,?,?)",
        (
            run_row["id"], brand["id"], brand["name"], 1,
            1 if data["mentioned"] else 0,
            data["mention_count"], data["first_position"], data["sentiment"],
            data["context"], json.dumps(data["our_labels"], ensure_ascii=False),
        ),
    )
    for c in data["competitors"]:
        conn.execute(
            "INSERT INTO mentions(run_id,brand_id,target,is_self,mentioned,mention_count,"
            "first_position,sentiment,context,labels) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (
                run_row["id"], brand["id"], c["name"], 0, 1,
                c["mention_count"], None, "neutral", c["context"],
                json.dumps(c["labels"], ensure_ascii=False),
            ),
        )
    conn.commit()
    data["run_id"] = run_row["id"]
    return data


def parse_all(conn, brand_row, settings: dict | None = None,
              limit: int | None = None, fast: bool = False, log=print) -> dict:
    settings = settings or config.load_settings()
    brand = db.brand_dict(brand_row)
    llm = llm_mod.build(settings)

    sql = ("SELECT * FROM runs WHERE brand_id=? AND status='ok' "
           "ORDER BY id DESC")
    params: list = [brand["id"]]
    if limit:
        sql += f" LIMIT {int(limit)}"
    rows = conn.execute(sql, params).fetchall()
    if not rows:
        log("！没有可解析的采集记录")
        return {"parsed": 0, "mentioned": 0}

    mentioned = 0
    for i, r in enumerate(rows, 1):
        try:
            d = parse_run(conn, r, brand, llm, fast=fast)
        except Exception as exc:
            log(f"  [{i}/{len(rows)}] 解析异常：{exc}")
            continue
        mentioned += 1 if d["mentioned"] else 0
        mark = "✓" if d["mentioned"] else "·"
        log(f"  [{i}/{len(rows)}] {mark} {(r['question'] or '')[:26]}… "
            f"{'提及' if d['mentioned'] else '未提及'} {d['sentiment']}")
    return {"parsed": len(rows), "mentioned": mentioned}
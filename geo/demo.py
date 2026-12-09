"""演示数据：用离线模拟在最近 N 天铺出一条可信的历史曲线。

不联网、不花钱，装完立刻能看到看板长什么样。
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta

from . import analyze as analyze_mod
from . import config, db
from . import parse as parse_mod
from . import prompts as P
from .providers import llm as llm_mod
from .providers import search as search_mod


def seed_demo(conn, brand_row, days: int = 6, per_day: int = 4, log=print) -> int:
    brand = db.brand_dict(brand_row)
    settings = json.loads(json.dumps(config.load_settings()))
    settings["llm"]["provider"] = "mock"
    settings["search"]["provider"] = "mock"
    llm = llm_mod.build(settings)
    srch = search_mod.build(settings)

    prompts = conn.execute(
        "SELECT * FROM prompts WHERE brand_id=? ORDER BY id", (brand["id"],)
    ).fetchall()
    if not prompts:
        log("！问题库为空，无法生成演示数据")
        return 0

    created = 0
    for back in range(days - 1, -1, -1):
        day = datetime.now() - timedelta(days=back)
        base_ts = day.replace(hour=10, minute=30, second=0, microsecond=0)
        step = (days - 1 - back) * per_day
        for i in range(per_day):
            p = prompts[(step + i) % len(prompts)]
            question = p["text"]
            try:
                sources = srch.search(question, ctx={"brand": brand["name"],
                                                 "competitors": brand["competitors"],
                                                 "category": brand.get("category") or ""})
            except Exception:
                sources = []
            ctx = {
                "brand": brand["name"],
                "aliases": brand["aliases"],
                "competitors": brand["competitors"],
                "prompt": question,
                "intent": p["intent"],
                "sources": sources,
                "salt": base_ts.date().isoformat(),
            }
            try:
                answer = llm.chat(
                    P.answer_messages(question, sources, brand["name"]),
                    task="answer", ctx=ctx, temperature=0.4,
                )
            except Exception:
                continue
            ts = (base_ts + timedelta(minutes=7 * i)).isoformat(timespec="seconds")
            cur = conn.execute(
                "INSERT INTO runs(brand_id,prompt_id,engine,search_provider,model,status,"
                "error,question,query,sources,answer,created_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (brand["id"], p["id"], "mock", srch.name, "mock", "ok", "",
                 question, question, json.dumps(sources, ensure_ascii=False), answer, ts),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM runs WHERE id=?", (cur.lastrowid,)).fetchone()
            try:
                parse_mod.parse_run(conn, row, brand, llm)
            except Exception:
                pass
            created += 1

    log(f"· 演示数据：{created} 条采集记录，覆盖 {days} 天")
    analyze_mod.analyze_and_store(conn, brand_row, settings)
    return created
"""第一步：采集。检索 → 拼上下文 → 问模型 → 落库。"""

from __future__ import annotations

import json

from . import config, db
from .providers import llm as llm_mod
from .providers import search as search_mod
from .providers import doubao
from .providers import qwen_search
from . import prompts as P


def select_prompts(conn, brand_id: int, limit: int | None = None,
                   intent: str | None = None, prompt_ids: list[int] | None = None):
    sql = "SELECT * FROM prompts WHERE brand_id=? AND COALESCE(active,1)=1"
    params: list = [brand_id]
    if intent:
        sql += " AND intent=?"
        params.append(intent)
    if prompt_ids:
        marks = ",".join("?" * len(prompt_ids))
        sql += f" AND id IN ({marks})"
        params.extend(prompt_ids)
    sql += " ORDER BY id"
    if limit:
        sql += f" LIMIT {int(limit)}"
    return conn.execute(sql, params).fetchall()


def collect(conn, brand_row, settings: dict | None = None,
            limit: int | None = None, intent: str | None = None,
            log=print, batch_id: int = 0,
            prompt_ids: list[int] | None = None) -> dict:
    settings = settings or config.load_settings()
    brand = db.brand_dict(brand_row)
    llm = llm_mod.build(settings)
    # 检索方式：doubao = 直接问豆包联网，回答和引用都是它自己找的（更接近真实用户看到的）
    engine = str(((settings.get("search") or {}).get("provider") or "qwen")).lower()
    db_cfg = (((settings.get("citations") or {}).get("platforms") or {}).get("doubao") or {})
    llm_cfg = settings.get("llm") or {}
    use_qwen = engine == "qwen" and bool(llm_cfg.get("api_key"))
    use_doubao = (not use_qwen) and engine == "doubao" and bool(db_cfg.get("api_key"))
    srch = None if (use_qwen or use_doubao) else search_mod.build(settings)

    rows = select_prompts(conn, brand["id"], limit=limit, intent=intent,
                          prompt_ids=prompt_ids)
    if not rows:
        log("！问题库为空，先运行 `python -m geo init` 或 `geo prompts --add`")
        return {"total": 0, "ok": 0, "error": 0, "run_ids": []}

    log(f"· 采集开始：{brand['name']} / {len(rows)} 个问题 / "
        + ("通义联网搜索" if use_qwen else "豆包联网搜索" if use_doubao
           else "模型 " + llm.describe() + " / 检索 " + srch.describe()))

    run_ids, errors = [], 0
    for i, p in enumerate(rows, 1):
        question = p["text"]
        if use_qwen:
            got = None
            # 通义流式搜索偶尔会返回空引用（搜索没触发或限流），重试一次再判失败
            for _try in (1, 2):
                try:
                    got = qwen_search.ask(question, {**llm_cfg})
                    answer, sources, status, err = got["answer"], got["sources"], "ok", ""
                    u = got.get("usage") or {}
                    if u:
                        log(f"    · 用量 {u.get('total_tokens')} tokens")
                    if sources:
                        break
                    if _try == 1:
                        log("    · 本次未取到网页引用，重试一次")
                        time.sleep(2)
                except Exception as exc:
                    answer, sources, status, err = "", [], "error", str(exc)[:500]
                    log(f"  [{i}/{len(rows)}] ✗ 通义：{err[:80]}")
                    if _try == 2:
                        break
                    time.sleep(2)
        elif use_doubao:
            try:
                got = doubao.ask(question, db_cfg)
                answer, sources, status, err = got["answer"], got["sources"], "ok", ""
                u = got.get("usage") or {}
                if u:
                    log(f"    · 用量 {u.get('total_tokens')} tokens"
                        f"（入 {u.get('input_tokens')} / 出 {u.get('output_tokens')}）")
            except Exception as exc:
                answer, sources, status, err = "", [], "error", str(exc)[:500]
                log(f"  [{i}/{len(rows)}] ✗ 豆包：{err[:80]}")
        else:
            try:
                sources = srch.search(question, ctx={"brand": brand["name"],
                                                     "competitors": brand["competitors"],
                                                     "category": brand.get("category") or "",
                                                     "intent": p["intent"]})
            except Exception as exc:
                log(f"  [{i}/{len(rows)}] 检索失败，降级为无检索：{exc}")
                sources = []

            ctx = {
                "brand": brand["name"],
                "aliases": brand["aliases"],
                "competitors": brand["competitors"],
                "prompt": question,
                "intent": p["intent"],
                "sources": sources,
                "salt": db.now()[:10],
            }
            try:
                answer = llm.chat(
                    P.answer_messages(question, sources, brand["name"]),
                    task="answer", ctx=ctx, temperature=0.4,
                )
                status, err = "ok", ""
            except Exception as exc:
                answer, status, err = "", "error", str(exc)[:500]

        if status == "ok" and not sources:
            # 必须有联网来源：拿不到来源的回答不算有效采集，避免用模型记忆冒充联网结果
            status, err, answer = "error", "未取得联网来源（搜索无结果），已跳过", ""
        cur = conn.execute(
            "INSERT INTO runs(brand_id,prompt_id,engine,search_provider,model,status,error,"
            "question,query,sources,answer,created_at,batch_id) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                brand["id"], p["id"], "api" if (use_qwen or use_doubao or llm.name != "mock") else "mock",
                "qwen" if use_qwen else "doubao" if use_doubao else srch.name,
                (llm_cfg.get("model") or "qwen-plus") if use_qwen
                else (db_cfg.get("model") or "doubao") if use_doubao else getattr(llm, "model", "mock"),
                status, err,
                question, question,
                json.dumps(sources, ensure_ascii=False),
                answer, db.now(), int(batch_id),
            ),
        )
        conn.commit()
        run_ids.append(cur.lastrowid)
        if status == "error":
            errors += 1
            log(f"  [{i}/{len(rows)}] ✗ {question[:24]}… → {err[:80]}")
        else:
            mentions = sum(1 for c in brand["competitors"] if c and c in answer)
            flag = "命中本品牌" if any(
                n and n in answer for n in [brand["name"]] + brand["aliases"]
            ) else "未提及"
            log(f"  [{i}/{len(rows)}] ✓ {question[:24]}… → {flag}，提到竞品 {mentions} 个")

    return {"total": len(rows), "ok": len(rows) - errors, "error": errors,
            "run_ids": run_ids}
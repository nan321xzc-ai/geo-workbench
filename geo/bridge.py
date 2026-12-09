"""把本仓库的草稿推到 GEOFlow，形成「监测 → 生产 → 发布 → 复测」的闭环。

分工：
  本仓库负责发现「该写什么」（缺口 + 角度 + 草稿）
  GEOFlow 负责「发到哪、谁来审、怎么被爬虫抓到」（知识库 + 质检 + 站点）

幂等：每篇草稿的幂等键固定为 geo-draft-<id>，重复 push 不会重复建稿。
状态：默认只推 approved 的草稿，保持「人工审核后才进入发布链路」这条红线。
"""

from __future__ import annotations

import hashlib
import re

from . import db
from .geoflow import Client, GeoFlowError


def _slug(draft_id: int, title: str, salt: str = "") -> str:
    ascii_part = re.sub(r"[^a-zA-Z0-9]+", "-", title or "").strip("-").lower()[:40]
    base = f"geo-{draft_id}-{ascii_part}" if ascii_part else f"geo-draft-{draft_id}"
    return f"{base}-{salt}" if salt else base


def _excerpt(body: str, limit: int = 120) -> str:
    """生成干净的摘要：去 markdown 符号，在句末截断，不留半句话。"""
    text = body or ""
    text = re.sub(r"^#+.*$", "", text, flags=re.M)          # 标题行
    text = re.sub(r"^\s*(---|\*\*\*|___)\s*$", "", text, flags=re.M)  # 分隔线
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)        # 图片
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)    # 链接只留文字
    text = re.sub(r"[*_`>#]+", "", text)                    # 强调/引用/代码符号
    text = re.sub(r"^\s*[-•]\s*", "", text, flags=re.M)     # 列表符号
    text = re.sub(r"\s+", "", text)                         # 中文正文不需要空格
    if len(text) <= limit:
        return text
    # 在 limit 之前找最后一个句末标点，找不到才硬截
    cut = max(text.rfind(p, 0, limit) for p in "。！？")
    return text[:cut + 1] if cut >= 40 else text[:limit].rstrip("，、；：") + "…"


def _clean_body(body: str, title: str) -> str:
    """推送前统一清理：恢复分段、去掉正文开头的标题行、兜底删内部来源字样。
    正文没有标题行时只做分段整理，不删任何句子。"""
    from .generate import strip_internal, split_title, normalize_body
    body, _ = strip_internal(body or "")
    body = normalize_body(body)
    lines = body.split("\n")
    if lines and title and lines[0].strip().strip("*# ").strip() == title.strip():
        body = "\n".join(lines[1:]).strip()
    _, rest = split_title(body)
    return rest.strip()


def build_payload(draft: dict, settings: dict, brand: dict, salt: str = "") -> dict:
    gf = settings.get("geoflow") or {}
    title = (draft.get("title") or "").strip()
    payload = {
        "title": title[:180],
        "content": _clean_body(draft.get("body") or "", title),
        "excerpt": _excerpt(_clean_body(draft.get("body") or "", title)),
        "slug": _slug(draft["id"], draft.get("title") or "", salt),
        "status": "draft",
        "ai_generated": True,
    }
    if gf.get("author_id") or (gf.get("author_map") or {}).get(brand.get("key") or ""):
        # 作者也要按品牌取，否则 A 品牌的稿子会挂在 B 品牌的作者名下
        payload["author_id"] = ((gf.get("author_map") or {}).get(brand.get("key") or "")
                                or gf.get("author_id"))
    if gf.get("category_id"):
        payload["category_id"] = gf["category_id"]
    # 不绑定任务的文章，GEOFlow 的 AI 质检会判定归属缺失直接失败。
    # 按品牌取任务：task_map 里配了就用它，否则退回全局 task_id。
    task_map = (gf.get("task_map") or {})
    task_id = task_map.get(brand.get("key") or "") or gf.get("task_id")
    if task_id:
        payload["task_id"] = task_id
    keywords = gf.get("keywords")
    if keywords:
        payload["keywords"] = keywords
    return payload


def push_drafts(conn, brand_row, settings: dict, status: str = "approved",
                limit: int = 5, publish: bool = False, dry_run: bool = False,
                log=print) -> dict:
    brand = db.brand_dict(brand_row)
    rows = [dict(r) for r in conn.execute(
        "SELECT * FROM drafts WHERE brand_id=? AND status=? "
        "AND COALESCE(external_ref,'')='' ORDER BY id LIMIT ?",
        (brand["id"], status, int(limit)),
    )]
    if not rows:
        log(f"· 没有待推送的草稿（status={status}，且未推送过）")
        return {"pushed": 0, "skipped": 0, "failed": 0}

    client = None
    if not dry_run:
        try:
            client = Client(settings.get("geoflow") or {})
        except GeoFlowError as exc:
            log(f"× {exc}")
            return {"pushed": 0, "skipped": 0, "failed": len(rows)}

    gf = settings.get("geoflow") or {}
    pushed = failed = 0
    for d in rows:
        if not _clean_body(d.get("body") or "", d.get("title") or "").strip():
            failed += 1
            log(f"  ✗ #{d['id']} 正文为空，已跳过（请在审核页补全正文）")
            continue
        digest = hashlib.sha256(
            ((d.get("title") or "") + (d.get("body") or "")).encode()).hexdigest()[:8]
        key = f"geo-draft-{d['id']}-{digest}"
        payload = build_payload(d, settings, brand, digest)
        if dry_run:
            log(f"  [dry-run] 将推送 #{d['id']} → {payload['title'][:40]}")
            import json as _json
            log(_json.dumps(payload, ensure_ascii=False, indent=2)[:600])
            pushed += 1
            continue
        try:
            obj = client.create_article(payload, idempotency_key=key)
            article_id = obj.get("id") or (obj.get("article") or {}).get("id")
            conn.execute(
                "UPDATE drafts SET external_ref=?, pushed_at=?, updated_at=? WHERE id=?",
                (str(article_id or ""), db.now(), db.now(), d["id"]),
            )
            conn.commit()
            log(f"  ✓ #{d['id']} → GEOFlow 文章 {article_id}：{payload['title'][:36]}")
            if article_id and gf.get("auto_quality", True):
                try:
                    client.request_quality(article_id)
                    log("    · 已排队 AI 质检（结果见下表「质检」列）")
                except GeoFlowError as exc:
                    log(f"    ! 质检排队失败：{exc}")
            if publish and article_id:
                client.publish_article(article_id, idempotency_key=f"geo-publish-{d['id']}")
                conn.execute("UPDATE drafts SET status='approved', updated_at=? WHERE id=?",
                             (db.now(), d["id"]))
                conn.commit()
                log(f"    · 已发布")
            pushed += 1
        except GeoFlowError as exc:
            failed += 1
            log(f"  ✗ #{d['id']} 推送失败：{exc}")
    return {"pushed": pushed, "skipped": 0, "failed": failed}


def push_tasks(conn, brand_row, settings: dict, top: int = 3, log=print) -> dict:
    """把「内容角度」直接建成 GEOFlow 任务，让它自己产稿。

    和 push_drafts 的区别：
      push_drafts  推的是成品文章（我们写的），GEOFlow 只做审核发布
      push_tasks   推的是生产指令（角度+标题库+提示词+知识库），GEOFlow 自己生成

    后者更符合两边分工：我们负责「该写什么」，它负责「怎么写、发哪」。
    """
    from .geoflow import pick_ids

    brand = db.brand_dict(brand_row)
    gf = settings.get("geoflow") or {}
    gaps = [dict(r) for r in conn.execute(
        "SELECT * FROM gaps WHERE brand_id=? AND dimension='内容角度' "
        "AND COALESCE(external_ref,'')='' "
        "ORDER BY CASE priority WHEN 'P0' THEN 0 WHEN 'P1' THEN 1 ELSE 2 END, id LIMIT ?",
        (brand["id"], int(top)),
    )]
    if not gaps:
        log("· 没有待推送的角度，或这些角度都已经建过任务")
        return {"created": 0, "failed": 0}

    try:
        client = Client(gf)
        catalog = client.get_catalog()
    except GeoFlowError as exc:
        log("× " + str(exc).splitlines()[0])
        return {"created": 0, "failed": len(gaps)}

    ids = pick_ids(catalog, gf.get("task") or {})
    # 知识库和标题库必须按品牌挑：只要名字里含本品牌名/别名的，
    # 避免挂上「平台后台操作指南」这类无关库，或把 A 品牌的库挂给 B 品牌。
    names = [n for n in [brand.get("name")] + list(brand.get("aliases") or []) if n]
    def _mine(x):
        nm = str((x or {}).get("name") or (x or {}).get("title") or "")
        return any(n.lower() in nm.lower() for n in names)
    if not (gf.get("task") or {}).get("knowledge_base_ids"):
        kbs = [x["id"] for x in (catalog.get("knowledge_bases") or [])
               if isinstance(x, dict) and x.get("id") is not None and _mine(x)]
        ids["knowledge_base_ids"] = kbs
    libs = [x["id"] for x in (catalog.get("title_libraries") or [])
            if isinstance(x, dict) and x.get("id") is not None and _mine(x)]
    if libs and str(ids.get("title_library_id")) not in [str(i) for i in libs]:
        ids["title_library_id"] = libs[-1]
    log(f"· 本品牌知识库 {ids.get('knowledge_base_ids') or '无'}，标题库 {ids.get('title_library_id')}")
    missing = [k for k in ("prompt_id", "title_library_id", "ai_model_id")
               if not ids.get(k)]
    if missing:
        log(f"× catalog 里缺这些 ID：{'、'.join(missing)}")
        log("  先在 GEOFlow 后台建好提示词 / 标题库 / 模型，"
            "或在「设置」页手动填 task.*_id。")
        return {"created": 0, "failed": len(gaps)}

    created = failed = 0
    for g in gaps:
        angle = (g.get("angle") or "").strip()
        if not angle:
            continue
        payload = {
            "name": f"{brand['name']}｜{angle}"[:110],
            "title_library_id": ids["title_library_id"],
            "prompt_id": ids["prompt_id"],
            "ai_model_id": ids["ai_model_id"],
            "need_review": ids["need_review"],
            "status": "paused",
            "publish_scope": "local_only",
        }
        if ids.get("knowledge_base_ids"):
            payload["knowledge_base_ids"] = list(ids["knowledge_base_ids"])

        # 让「角度」真正进入生成流程：先塞进标题库
        if (gf.get("task") or {}).get("with_title", True):
            try:
                client.add_title(ids["title_library_id"], angle[:120],
                                 idempotency_key=f"geo-title-{g['id']}")
            except GeoFlowError as exc:
                log(f"  ! 写标题库失败，继续建任务：{str(exc).splitlines()[0][:70]}")

        try:
            obj = client.create_task(payload, idempotency_key=f"geo-task-{g['id']}")
            tid = obj.get("id") or (obj.get("task") or {}).get("id")
            conn.execute("UPDATE gaps SET external_ref=? WHERE id=?",
                         (str(tid or ""), g["id"]))
            conn.commit()
            log(f"  ✓ 角度 → 任务 {tid}：{angle[:34]}")
            created += 1
        except GeoFlowError as exc:
            failed += 1
            log(f"  ✗ {angle[:26]} 建任务失败：{str(exc).splitlines()[0][:110]}")
    return {"created": created, "failed": failed}


def sync_status(conn, brand_row, settings: dict, log=print) -> int:
    brand = db.brand_dict(brand_row)
    rows = [dict(r) for r in conn.execute(
        "SELECT * FROM drafts WHERE brand_id=? AND COALESCE(external_ref,'')<>''",
        (brand["id"],))]
    if not rows:
        log("· 还没有推送过的草稿")
        return 0
    try:
        client = Client(settings.get("geoflow") or {})
    except GeoFlowError as exc:
        log(f"× {exc}")
        return 0
    n = 0
    for d in rows:
        try:
            obj = client.get_article(d["external_ref"])
        except GeoFlowError as exc:
            log(f"  ✗ #{d['id']} 读取失败：{exc}")
            continue
        st = obj.get("status") or obj.get("review_status") or ""
        conn.execute("UPDATE drafts SET note=?, updated_at=? WHERE id=?",
                     (f"GEOFlow: {st}", db.now(), d["id"]))
        conn.commit()
        log(f"  · #{d['id']} GEOFlow #{d['external_ref']} → {st or '未知'}")
        n += 1
    return n
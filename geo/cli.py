"""命令行入口。"""

from __future__ import annotations

import argparse
import os
import json
import re
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

from . import __version__
from . import analyze, bridge, config, crawl, db, demo, divergence, generate, kb, llms, render, siteaudit
from . import collect as collect_mod
from . import parse as parse_mod
from .providers import llm as llm_mod
from .providers import search as search_mod


def out(*args) -> None:
    print(*args)


def _slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return s or "brand"


def _brand_or_die(conn, key: str | None):
    row = db.get_brand(conn, key)
    if not row:
        out("× 未找到品牌。先运行 `python -m geo init`，")
        out("  或在 config/brands.json 里配置后重跑 init。")
        raise SystemExit(1)
    return row


def _print_metrics(d: dict) -> None:
    if not d.get("total_runs"):
        out("  （暂无数据）")
        return
    pos = f"#{d['avg_position']:.1f}" if d.get("avg_position") else "—"
    out("")
    out(f"  提及率         {d['mention_rate']:.0%}   ({d['self_runs']}/{d['total_runs']})")
    out(f"  Share of Model {d['som']:.0%}")
    out(f"  平均出场位次   {pos}")
    if d["competitors"]:
        out("  竞品提及       " + " / ".join(
            f"{c['name']} {c['total']}次" for c in d["competitors"][:4]))
    if d["intents"]:
        out("  分意图         " + " / ".join(
            f"{i['intent']} {i['rate']:.0%}" for i in d["intents"]))


# ------------------------------------------------------------------ 各命令

def cmd_init(args) -> int:
    conn = db.init_db(fresh=args.fresh)
    data = config.load_brands()
    brands = data.get("brands") or []
    if not brands:
        out("× config/brands.json 里没有任何品牌")
        return 1
    out(f"· 初始化数据库：{config.DB_PATH}")
    for b in brands:
        name = b.get("name") or b.get("key")
        key = b.get("key") or _slug(name)
        bid = db.upsert_brand(conn, key, name, b.get("aliases") or [],
                              b.get("competitors") or [], b.get("category") or "",
                              b.get("site") or "")
        added = 0
        for p in b.get("prompts") or []:
            if isinstance(p, str):
                p = {"text": p}
            if db.add_prompt(conn, bid, p["text"], p.get("intent", "discovery"),
                             p.get("lang", "zh")):
                added += 1
        total = conn.execute("SELECT COUNT(*) c FROM prompts WHERE brand_id=?",
                             (bid,)).fetchone()["c"]
        out(f"  ✓ {name}（{key}）：问题 {total} 个（本次新增 {added}）")
    conn.commit()

    if args.demo:
        rows = conn.execute("SELECT * FROM brands ORDER BY id").fetchall()
        for i, r in enumerate(rows):
            demo.seed_demo(conn, r,
                           days=args.days if i == 0 else max(3, args.days - 2),
                           per_day=4 if i == 0 else 2)
    out("\n下一步：python -m geo run --limit 8   或   python -m geo serve")
    return 0


def _parse_ids(raw) -> list[int] | None:
    if not raw:
        return None
    return [int(x) for x in str(raw).replace("，", ",").split(",") if x.strip().isdigit()]


def _run_once(args, quiet: bool = False) -> int:
    conn = db.connect()
    db.init_db()
    try:
        row = _brand_or_die(conn, getattr(args, "brand", None))
        settings = config.load_settings()
        brand = db.brand_dict(row)

        res = collect_mod.collect(conn, row, settings, limit=getattr(args, "limit", None),
                                  intent=getattr(args, "intent", None),
                                  prompt_ids=_parse_ids(getattr(args, "ids", None)))
        if not res["ok"]:
            out("！本轮没有成功采集的记录")
            return 1

        llm = llm_mod.build(settings)
        mentioned = 0
        for rid in res["run_ids"]:
            r = conn.execute("SELECT * FROM runs WHERE id=?", (rid,)).fetchone()
            if not r or r["status"] != "ok":
                continue
            try:
                d = parse_mod.parse_run(conn, r, brand, llm,
                                        fast=getattr(args, "fast", False))
                mentioned += 1 if d["mentioned"] else 0
            except Exception as exc:
                out(f"  ! 解析失败 #{rid}：{exc}")
        out(f"· 解析完成：{mentioned}/{len(res['run_ids'])} 条提及 {brand['name']}")

        d, gap = analyze.analyze_and_store(conn, row, settings)
        if not quiet:
            _print_metrics(d)
            if gap and gap.get("insights"):
                out("\n  缺口结论：")
                for ins in gap["insights"][:3]:
                    out(f"   · [{ins.get('priority', 'P1')}] {ins.get('insight', '')[:70]}")
                out("\n  建议角度：")
                for ang in (gap.get("missing_angles") or [])[:3]:
                    out(f"   → {ang.get('angle', '')[:70]}")
            out("\n下一步：python -m geo drafts   |   python -m geo serve")
        return 0
    finally:
        conn.close()


def cmd_run(args) -> int:
    return _run_once(args)


def cmd_analyze(args) -> int:
    conn = db.connect()
    db.init_db()
    try:
        row = _brand_or_die(conn, args.brand)
        settings = config.load_settings()
        d, gap = analyze.analyze_and_store(conn, row, settings)
        _print_metrics(d)
        if gap:
            out("\n  缺口结论：")
            for ins in gap.get("insights") or []:
                out(f"   · [{ins.get('priority', 'P1')}] {ins.get('insight', '')}")
            out("\n  建议角度：")
            for ang in gap.get("missing_angles") or []:
                chans = "、".join(ang.get("target_channels") or [])
                out(f"   → {ang.get('angle', '')}")
                out(f"       为什么：{ang.get('why', '')}")
                if chans:
                    out(f"       渠道：{chans}")
        return 0
    finally:
        conn.close()


def cmd_gaps(args) -> int:
    conn = db.connect()
    db.init_db()
    try:
        row = _brand_or_die(conn, args.brand)
        gaps = analyze.stored_gaps(conn, row["id"])
        if not gaps:
            out("还没有缺口分析，先运行：python -m geo analyze")
            return 0
        out("== 结构性归因 ==")
        for g in gaps:
            if g["dimension"] == "内容角度":
                continue
            ev = json.loads(g["evidence"] or "[]")
            out(f"\n[{g['priority']}] {g['dimension']}")
            out(f"  {g['insight']}")
            if ev:
                out(f"  证据：{' · '.join(ev)}")
        out("\n== 建议内容角度 ==")
        for g in gaps:
            if g["dimension"] != "内容角度":
                continue
            chans = "、".join(json.loads(g["target_channels"] or "[]"))
            out(f"\n[{g['priority']}] {g['angle']}")
            out(f"  {g['insight']}")
            if chans:
                out(f"  渠道：{chans}")
        return 0
    finally:
        conn.close()


def cmd_drafts(args) -> int:
    conn = db.connect()
    db.init_db()
    try:
        row = _brand_or_die(conn, args.brand)
        settings = config.load_settings()
        channels = args.channel or None
        out(f"· 生成草稿（top {args.top}）")
        created = generate.make_drafts(conn, row, settings, top=args.top,
                                       channels=channels, angle_like=args.angle)
        if created:
            out(f"\n共生成 {len(created)} 篇，待人工审核：python -m geo serve")
        else:
            out("没有生成新草稿（可能已有同角度同渠道的待审稿）")
        return 0
    finally:
        conn.close()


def cmd_report(args) -> int:
    conn = db.connect()
    db.init_db()
    try:
        row = _brand_or_die(conn, args.brand)
        brand = db.brand_dict(row)
        d = analyze.compute(conn, row)
        gaps = analyze.stored_gaps(conn, brand["id"])
        drafts = [dict(x) for x in conn.execute(
            "SELECT * FROM drafts WHERE brand_id=? ORDER BY id DESC LIMIT 12",
            (brand["id"],))]
        recent = [dict(x) for x in conn.execute(
            "SELECT r.id, r.question, r.created_at, p.intent, "
            "COALESCE((SELECT m.mentioned FROM mentions m "
            "WHERE m.run_id=r.id AND m.is_self=1), 0) AS mentioned "
            "FROM runs r JOIN prompts p ON p.id=r.prompt_id "
            "WHERE r.brand_id=? AND r.status='ok' ORDER BY r.id DESC LIMIT 10",
            (brand["id"],))]
        html = render.static_report(d, brand, gaps, drafts, recent,
                                    divergence.diagnose(conn, row))
        out_path = Path(args.out) if args.out else (
            config.OUT_DIR / f"report-{brand['key']}.html")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(html, encoding="utf-8")
        out(f"✓ 报告已导出：{out_path}")
        return 0
    finally:
        conn.close()


def cmd_push(args) -> int:
    conn = db.connect()
    db.init_db()
    try:
        row = _brand_or_die(conn, args.brand)
        settings = config.load_settings()
        base = (settings.get("geoflow") or {}).get("base_url") or "未配置"
        out(f"· 目标 GEOFlow：{base}" + ("（dry-run，不真正发送）" if args.dry_run else ""))
        if args.tasks:
            res = bridge.push_tasks(conn, row, settings, top=args.limit)
            out(f"\n建任务 {res['created']} 个，失败 {res['failed']} 个")
            return 0
        res = bridge.push_drafts(conn, row, settings, status=args.status,
                                 limit=args.limit, publish=args.publish,
                                 dry_run=args.dry_run)
        out(f"\n推送 {res['pushed']} 篇，失败 {res['failed']} 篇")
        if not args.dry_run and res["pushed"]:
            out("下一步：在 GEOFlow 后台走质检 → 人工审核 → 发布；"
                "发布后回到本系统 `python -m geo run` 复测提及率。")
        return 0
    finally:
        conn.close()


def cmd_sync(args) -> int:
    conn = db.connect()
    db.init_db()
    try:
        row = _brand_or_die(conn, args.brand)
        settings = config.load_settings()
        n = bridge.sync_status(conn, row, settings)
        out(f"· 同步 {n} 篇")
        return 0
    finally:
        conn.close()


def cmd_audit(args) -> int:
    conn = db.connect()
    db.init_db()
    try:
        row = _brand_or_die(conn, args.brand)
        res = siteaudit.audit_and_store(conn, row, args.url)
        out("")
        for c in res["checks"]:
            n = int(round(c["ratio"] * 16))
            bar = "=" * n + " " * (16 - n)
            out(f"  {c['label']:<10} |{bar}| {c['points']:>5.1f}/{c['weight']:<3} {c['detail']}")
        out(f"\n  就绪度 {res['score']}/100（{res['grade']}）  {res['url']}")
        out("  下一步：python -m geo diagnose")
        return 0
    finally:
        conn.close()


def cmd_import(args) -> int:
    conn = db.connect()
    db.init_db()
    try:
        row = _brand_or_die(conn, args.brand)
        res = divergence.import_metrics(conn, row, args.file,
                                        source=args.source, metric=args.metric)
        out(f"✓ 已导入 {res['stored']} 条，代表值 {res['value']:.0%}"
            f"（{res['date'] or '未知日期'}）")
        out("  下一步：python -m geo diagnose")
        return 0
    finally:
        conn.close()


def cmd_diagnose(args) -> int:
    conn = db.connect()
    db.init_db()
    try:
        row = _brand_or_die(conn, args.brand)
        dd = divergence.diagnose(conn, row)
        audit = dd.get("audit")
        out(f"品牌：{dd['brand']['name']}")
        out(f"  外部提及率   {dd['mention_rate']:.0%}"
            f"（{dd['self_runs']}/{dd['total_runs']} 次回答）")
        out(f"  Share of Model {dd['som']:.0%}")
        if audit:
            out(f"  站内就绪度   {audit['score']:.0f}/100（{audit['grade']}）{audit['url']}")
        else:
            out("  站内就绪度   未测（先跑 python -m geo audit）")
        if dd.get("external"):
            out(f"  导入的外部值 {dd['external']['value']:.0%}"
                f"（{dd['external']['source']} / {dd['external']['date']}）")
        verdict = dd.get("verdict") or {}
        if verdict:
            out("")
            out(f"判定：{verdict.get('title')}")
            out(f"  {verdict.get('detail')}")
            out("  下一步：")
            for a in verdict.get("actions") or []:
                out(f"   → {a}")
        if dd.get("reconcile"):
            r = dd["reconcile"]
            out("")
            out(f"对账：外部 {r['external_value']:.0%} vs 本系统 {r['ours']:.0%}"
                f"（差 {r['delta'] * 100:+.0f} pt）")
            out(f"  {r['note']}")
        return 0
    finally:
        conn.close()


def cmd_llms(args) -> int:
    conn = db.connect()
    db.init_db()
    try:
        row = _brand_or_die(conn, args.brand)
        brand = db.brand_dict(row)
        url = args.url or brand.get("site") or ""
        if not url:
            raise RuntimeError(
                "没有站点地址。用 --url 指定，或给品牌加 site 字段。")
        text = llms.build_llms(url, brand["name"], max_pages=args.max_pages)
        if args.stdout:
            out("")
            out(text)
            return 0
        out_path = Path(args.out) if args.out else (
            config.OUT_DIR / f"llms-{brand['key']}.txt")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text, encoding="utf-8")
        out(f"✓ 已生成：{out_path}")
        out("下一步：人工校订描述 → 放到站点根目录 /llms.txt → python -m geo audit 复查")
        return 0
    finally:
        conn.close()


def cmd_sitemap(args) -> int:
    conn = db.connect()
    db.init_db()
    try:
        row = _brand_or_die(conn, args.brand)
        brand = db.brand_dict(row)
        url = args.url or brand.get("site") or ""
        if not url:
            raise RuntimeError("没有站点地址。用 --url 指定，或给品牌加 site 字段。")

        out(f"· 发现 {url} 的页面（最多 {args.max_pages} 页，深度 {args.depth}）")
        urls, source = crawl.discover(url, max_pages=args.max_pages,
                                      depth=args.depth)
        if not urls:
            raise RuntimeError("没有发现任何页面（首页可能打不开）")

        xml = crawl.build_sitemap_xml(urls, url.rstrip("/"))
        if args.stdout:
            out("")
            out(xml)
            return 0

        path = Path(args.out) if args.out else (
            config.OUT_DIR / f"sitemap-{brand['key']}.xml")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(xml, encoding="utf-8")
        out(f"✓ 已生成 {len(urls)} 条 URL（来源：{source}）")
        out(f"  {path}")
        out("")
        out("  上线步骤：")
        out(f"   1. 上传到站点根目录，使其可通过 {url.rstrip('/')}/sitemap.xml 访问")
        out(f"   2. robots.txt 加一行：Sitemap: {url.rstrip('/')}/sitemap.xml")
        out("   3. python -m geo audit --brand " + brand["key"] + "  复查是否满分")
        return 0
    finally:
        conn.close()


def cmd_kb(args) -> int:
    conn = db.connect()
    db.init_db()
    try:
        row = _brand_or_die(conn, getattr(args, "brand", None))
        bid = row["id"]
        if args.action == "import":
            path = args.dir or (config.ROOT / "knowledge")
            out(f"· 导入知识库到「{row['name']}」：{path}")
            res = kb.import_dir(conn, str(path), bid, log=out)
            out(f"\n共 {res['files']} 个文件，{res['chunks']} 个片段")
            out("下一步：python -m geo kb search --brand "
                f"{row['key']} \"断网\"  试检索；之后 geo drafts 会自动带上事实依据")
            return 0
        if args.action == "search":
            if not args.query:
                out("用法：python -m geo kb search \"查询词\"")
                return 1
            hits = kb.search(conn, args.query, k=args.k, brand_id=bid)
            if not hits:
                out("没有命中")
                return 0
            for i, h in enumerate(hits, 1):
                out(f"\n[{i}] score={h['score']}  {h['doc']} / {h['section']}")
                out("   " + h["text"][:220].replace("\n", " "))
            return 0
        st = kb.stats(conn, bid)
        out(f"「{row['name']}」知识库：{st['chunks']} 段 / {st['chars']:,} 字")
        for d in st["docs"]:
            out(f"  {d['doc']:<44} {d['c']:>4} 段  {d['s']:>8,} 字")
        return 0
    finally:
        conn.close()


def cmd_serve(args) -> int:
    from .server import serve
    serve(port=args.port, open_browser=args.open, host=args.host,
          password=args.password, guest_password=args.guest_password)
    return 0


def cmd_status(args) -> int:
    conn = db.connect()
    db.init_db()
    settings = config.load_settings()
    try:
        brands = [db.brand_dict(r) for r in conn.execute("SELECT * FROM brands ORDER BY id")]
        out(f"GEO {__version__}")
        out(f"  模型：{llm_mod.build(settings).describe()}")
        out(f"  检索：{search_mod.build(settings).describe()}")
        out(f"  数据库：{config.DB_PATH}")
        if not brands:
            out("  （还没有品牌，先运行 python -m geo init）")
            return 0
        for b in brands:
            n_p = conn.execute("SELECT COUNT(*) c FROM prompts WHERE brand_id=?",
                               (b["id"],)).fetchone()["c"]
            n_r = conn.execute("SELECT COUNT(*) c FROM runs WHERE brand_id=?",
                               (b["id"],)).fetchone()["c"]
            d = analyze.compute(conn, conn.execute(
                "SELECT * FROM brands WHERE id=?", (b["id"],)).fetchone())
            out(f"\n  {b['name']}（{b['key']}）")
            out(f"    问题 {n_p} · 采集 {n_r} 条 · 提及率 "
                f"{(d['mention_rate'] if n_r else 0):.0%}")
        return 0
    finally:
        conn.close()


def cmd_prompts(args) -> int:
    conn = db.connect()
    db.init_db()
    try:
        row = _brand_or_die(conn, args.brand)
        brand = db.brand_dict(row)
        if args.add:
            pid = db.add_prompt(conn, brand["id"], args.add, args.intent, "zh", "manual")
            out("✓ 已添加" if pid else "· 已存在，跳过")
            return 0
        if args.generate:
            settings = config.load_settings()
            llm = llm_mod.build(settings)
            from . import prompts as P
            raw = llm.chat(
                P.questions_messages(brand["name"], brand.get("category") or "",
                                     brand["competitors"], args.generate,
                                     settings.get("prompt_langs") or ["zh"]),
                task="questions",
                ctx={"brand": brand["name"], "category": brand.get("category") or "",
                     "competitors": brand["competitors"], "count": args.generate},
                temperature=0.8, response_json=True,
            )
            data = llm_mod.extract_json(raw)
            added = 0
            for q in data.get("questions") or []:
                if db.add_prompt(conn, brand["id"], q.get("text", ""),
                                 q.get("intent", "discovery"), q.get("lang", "zh"), "llm"):
                    added += 1
                    out(f"  + [{q.get('intent', '')}] {q.get('text', '')}")
            out(f"· 新增 {added} 个问题")
            return 0

        rows = conn.execute(
            "SELECT intent, COUNT(*) c FROM prompts WHERE brand_id=? GROUP BY intent",
            (brand["id"],)).fetchall()
        if not rows:
            out("问题库为空，运行 python -m geo init")
            return 0
        out(f"{brand['name']} 问题库：")
        total = 0
        for r in rows:
            out(f"  {r['intent']:<12} {r['c']}")
            total += r["c"]
        out(f"  {'合计':<11} {total}")
        return 0
    finally:
        conn.close()


def cmd_brand(args) -> int:
    conn = db.connect()
    db.init_db()
    try:
        if args.action == "list":
            rows = [db.brand_dict(r) for r in conn.execute("SELECT * FROM brands ORDER BY id")]
            if not rows:
                out("（无品牌）")
            for b in rows:
                out(f"  {b['key']:<16} {b['name']:<14} 竞品：{'、'.join(b['competitors']) or '—'}")
            return 0
        if not args.name:
            out("× 需要 --name")
            return 1
        key = args.key or _slug(args.name)
        aliases = [s.strip() for s in (args.aliases or "").split(",") if s.strip()]
        comps = [s.strip() for s in (args.competitors or "").split(",") if s.strip()]
        bid = db.upsert_brand(conn, key, args.name, aliases, comps,
                              args.category or "", args.site or "")
        out(f"✓ 品牌已保存：{args.name}（{key}），id={bid}")
        out("  接着补充问题库：python -m geo prompts --brand " + key + " --generate 10")
        return 0
    finally:
        conn.close()


def cmd_config(args) -> int:
    if args.action == "show":
        cfg = config.load_settings()
        cfg["llm"]["api_key"] = "***" if cfg["llm"].get("api_key") else ""
        cfg["search"]["api_key"] = "***" if cfg["search"].get("api_key") else ""
        out(json.dumps(cfg, ensure_ascii=False, indent=2))
        return 0
    if not args.pair or "=" not in args.pair:
        out("用法：python -m geo config set llm.provider=openai")
        return 1
    key, value = args.pair.split("=", 1)
    config.set_setting(key.strip(), value.strip())
    out(f"✓ 已写入 {key.strip()}")
    return 0


def _interval_seconds(text: str) -> float:
    s = (text or "24h").strip().lower()
    m = re.fullmatch(r"([\d.]+)\s*([smhd]?)", s)
    if not m:
        raise ValueError(f"无法解析间隔：{text}（示例：30m / 6h / 24h）")
    n = float(m.group(1))
    unit = m.group(2) or "h"
    return n * {"s": 1, "m": 60, "h": 3600, "d": 86400}[unit]


def cmd_schedule(args) -> int:
    seconds = _interval_seconds(args.every)
    out(f"· 定时任务启动，每 {args.every} 一轮（Ctrl+C 停止）")
    rounds = 0
    while True:
        rounds += 1
        out(f"\n== 第 {rounds} 轮 · {datetime.now():%Y-%m-%d %H:%M:%S} ==")
        try:
            code = _run_once(args)
            if args.full:
                conn = db.connect()
                try:
                    row = db.get_brand(conn, args.brand)
                    if row:
                        generate.make_drafts(conn, row, config.load_settings(),
                                             top=args.top)
                finally:
                    conn.close()
        except Exception as exc:
            out(f"！本轮失败：{exc}")
        if args.once:
            return 0
        nxt = datetime.now() + timedelta(seconds=seconds)
        out(f"下一轮：{nxt:%Y-%m-%d %H:%M:%S}（{args.every} 后）")
        try:
            time.sleep(seconds)
        except KeyboardInterrupt:
            out("\n已停止定时任务。")
            return 0


# ------------------------------------------------------------------ 解析

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="geo", description="GEO 系统：监控品牌在 AI 回答中的可见度，并产出内容。")
    p.add_argument("--version", action="version", version=f"GEO {__version__}")
    sub = p.add_subparsers(dest="cmd")

    s = sub.add_parser("init", help="初始化数据库与问题库")
    s.add_argument("--fresh", action="store_true", help="清空重建")
    s.add_argument("--demo", action="store_true", help="同时铺演示历史数据")
    s.add_argument("--days", type=int, default=6, help="演示数据覆盖天数")
    s.set_defaults(func=cmd_init)

    s = sub.add_parser("run", help="采集 + 解析 + 分析")
    s.add_argument("--brand")
    s.add_argument("--limit", type=int)
    s.add_argument("--intent")
    s.add_argument("--ids", help="只跑指定问题 id，逗号分隔，如 45,46,47")
    s.add_argument("--fast", action="store_true", help="正则未命中即跳过模型解析，省钱")
    s.set_defaults(func=cmd_run)

    s = sub.add_parser("analyze", help="只做分析（不采集）")
    s.add_argument("--brand")
    s.set_defaults(func=cmd_analyze)

    s = sub.add_parser("gaps", help="查看已存下的缺口结论")
    s.add_argument("--brand")
    s.set_defaults(func=cmd_gaps)

    s = sub.add_parser("drafts", help="按缺口生成内容草稿")
    s.add_argument("--brand")
    s.add_argument("--top", type=int, default=3)
    s.add_argument("--channel", action="append", help="可重复，如 --channel 知乎")
    s.add_argument("--angle", help="只生成匹配这个关键词的角度")
    s.set_defaults(func=cmd_drafts)

    s = sub.add_parser("push", help="把审核过的草稿推送到 GEOFlow")
    s.add_argument("--brand")
    s.add_argument("--status", default="approved", help="只推这个状态的草稿")
    s.add_argument("--limit", type=int, default=5)
    s.add_argument("--publish", action="store_true", help="创建后立即发布（谨慎）")
    s.add_argument("--dry-run", action="store_true", help="只打印 payload，不发送")
    s.add_argument("--tasks", action="store_true",
                   help="推缺口为 GEOFlow 任务（而不是推成品稿）")
    s.set_defaults(func=cmd_push)

    s = sub.add_parser("sync", help="从 GEOFlow 读回文章状态")
    s.add_argument("--brand")
    s.set_defaults(func=cmd_sync)

    s = sub.add_parser("diagnose", help="背离诊断：内容问题还是收录问题")
    s.add_argument("--brand")
    s.set_defaults(func=cmd_diagnose)

    s = sub.add_parser("audit", help="站内 AI 抓取就绪度自检")
    s.add_argument("--brand")
    s.add_argument("--url")
    s.set_defaults(func=cmd_audit)

    s = sub.add_parser("import", help="导入外部可见度数据（GEOFlow 等导出的 CSV/JSON）")
    s.add_argument("--file", required=True)
    s.add_argument("--brand")
    s.add_argument("--source", default="geoflow")
    s.add_argument("--metric", default="mention_rate")
    s.set_defaults(func=cmd_import)

    s = sub.add_parser("sitemap", help="生成 sitemap.xml 草稿")
    s.add_argument("--brand")
    s.add_argument("--url")
    s.add_argument("--max-pages", type=int, default=100)
    s.add_argument("--depth", type=int, default=3)
    s.add_argument("--out")
    s.add_argument("--stdout", action="store_true")
    s.set_defaults(func=cmd_sitemap)

    s = sub.add_parser("llms", help="按 sitemap 生成 llms.txt 草稿")
    s.add_argument("--brand")
    s.add_argument("--url")
    s.add_argument("--max-pages", type=int, default=12)
    s.add_argument("--out")
    s.add_argument("--stdout", action="store_true", help="直接打印，不写文件")
    s.set_defaults(func=cmd_llms)

    s = sub.add_parser("kb", help="品牌知识库（切分 / 检索 / 统计）")
    s.add_argument("action", choices=["import", "stats", "search"])
    s.add_argument("--brand")
    s.add_argument("--dir", help="Markdown 目录，默认 geo-system/knowledge")
    s.add_argument("query", nargs="?", help="检索词（kb search 用）")
    s.add_argument("-k", type=int, default=5)
    s.set_defaults(func=cmd_kb)

    s = sub.add_parser("report", help="导出单文件 HTML 报告")
    s.add_argument("--brand")
    s.add_argument("--out")
    s.set_defaults(func=cmd_report)

    s = sub.add_parser("serve", help="启动本地看板")
    s.add_argument("--port", type=int, default=8765)
    s.add_argument("--open", action="store_true")
    s.add_argument("--host", default=os.environ.get("GEO_HOST", "127.0.0.1"),
                   help="监听地址。给同事演示用 0.0.0.0（这时一定会要求密码）")
    s.add_argument("--password", default=os.environ.get("GEO_PASSWORD", ""),
                   help="管理密码（完整权限）。对外监听又没给时会自动生成")
    s.add_argument("--guest-password", default=os.environ.get("GEO_GUEST_PASSWORD", ""),
                   help="访客密码（只读）。写 auto 自动生成")
    s.set_defaults(func=cmd_serve)

    s = sub.add_parser("status", help="查看系统状态")
    s.add_argument("--brand")
    s.set_defaults(func=cmd_status)

    s = sub.add_parser("prompts", help="问题库管理")
    s.add_argument("--brand")
    s.add_argument("--add")
    s.add_argument("--intent", default="discovery")
    s.add_argument("--generate", type=int, help="用模型扩充 N 个问题")
    s.set_defaults(func=cmd_prompts)

    s = sub.add_parser("brand", help="品牌管理")
    s.add_argument("action", choices=["list", "add"])
    s.add_argument("--name")
    s.add_argument("--key")
    s.add_argument("--aliases", default="")
    s.add_argument("--competitors", default="")
    s.add_argument("--category", default="")
    s.add_argument("--site", default="")
    s.set_defaults(func=cmd_brand)

    s = sub.add_parser("config", help="查看 / 修改配置")
    s.add_argument("action", choices=["show", "set"])
    s.add_argument("pair", nargs="?", help="key=value")
    s.set_defaults(func=cmd_config)

    s = sub.add_parser("schedule", help="定时循环采集")
    s.add_argument("--brand")
    s.add_argument("--every", default="24h", help="间隔，如 30m / 6h / 24h")
    s.add_argument("--limit", type=int)
    s.add_argument("--top", type=int, default=2)
    s.add_argument("--full", action="store_true", help="每轮顺带生成草稿")
    s.add_argument("--once", action="store_true")
    s.set_defaults(func=cmd_schedule)
    return p


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 0
    try:
        return args.func(args) or 0
    except KeyboardInterrupt:
        out("\n已中断。")
        return 130
    except RuntimeError as exc:      # 提供方错误 / 文件缺失 / 配置不全
        out(f"× {exc}")
        return 1
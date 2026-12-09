"""本地工作台：页面 + 表单动作 + 后台任务。

设计上只做「上游」：监控、采集、分析、诊断、出角度。
真正的内容生产与发布交给 GEOFlow（通过 /geoflow 页推送）。

v2 界面约定：
- 所有页面链接、表单跳转都显式带 ?brand=，多个标签页开不同品牌也不会串
- 表单提交后用一次性 cookie（geo_flash）带回结果提示，页面底部弹出
- 长任务在后台线程跑；任何页面顶部都有进度条，跑完自动刷新并提示结果
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import socket
import sys
import threading
import time
import urllib.parse
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import (analyze, bridge, collect as collect_mod, config, db, divergence,
               generate, jobs, parse as parse_mod, prompts as P, render,
               siteaudit, topic as topic_mod)
from .geoflow import Client as GeoFlowClient, GeoFlowError
from .providers import llm as llm_mod

L = render.L
JOB_CN = render.JOB_CN


# ------------------------------------------------------------------ 访问控制
#
# 两个角色：管理员（完整权限）、访客（只读）。按密码分角色，而不是按来源地址：
# 用 ngrok / cpolar 穿透时，所有请求在本机看来都来自 127.0.0.1，按地址放行等于不设防。

AUTH = {"enabled": False, "admin": "", "guest": "", "secret": secrets.token_bytes(32),
        "otp": "", "otp_exp": 0.0, "fails": {}}
_AUTH_LOCK = threading.Lock()
SESSION_HOURS = 12
GUEST_POST_OK = ("/actions/theme", "/logout", "/login")


def _phash(p: str) -> str:
    return hashlib.sha256(("geo-auth:" + p).encode("utf-8")).hexdigest()


def gen_password(n: int = 10) -> str:
    """好念好抄的随机密码：去掉 0/O/1/l/I 这类容易看错的字符。"""
    alpha = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    raw = "".join(secrets.choice(alpha) for _ in range(n))
    return raw[:n // 2] + "-" + raw[n // 2:]


def configure_auth(password: str = "", guest_password: str = "") -> dict:
    """返回实际生效的明文密码（只用于启动时打印）。"""
    password, guest_password = (password or "").strip(), (guest_password or "").strip()
    if guest_password.lower() == "auto":
        guest_password = gen_password()
    if guest_password and not password:
        password = gen_password()     # 开了访客就一定要有管理员，否则自己也只能看
    if password and password == guest_password:
        raise SystemExit("× 管理密码和访客密码不能一样")
    for label, pw in (("管理密码", password), ("访客密码", guest_password)):
        if pw and len(pw) < 6:
            raise SystemExit(f"× {label}至少 6 位")
    AUTH.update(enabled=bool(password), admin=_phash(password) if password else "",
                guest=_phash(guest_password) if guest_password else "")
    return {"admin": password, "guest": guest_password}


def _sign(msg: str) -> str:
    return hmac.new(AUTH["secret"], msg.encode("utf-8"), "sha256").hexdigest()[:32]


def make_session(role: str, hours: int = SESSION_HOURS) -> str:
    msg = f"{role}.{int(time.time() + hours * 3600)}"
    return f"{msg}.{_sign(msg)}"


def check_session(tok: str) -> str | None:
    try:
        role, exp, sig = (tok or "").split(".")
    except ValueError:
        return None
    if role not in ("admin", "guest") or not exp.isdigit() or int(exp) < time.time():
        return None
    if role == "guest" and not AUTH["guest"]:
        return None
    return role if hmac.compare_digest(sig, _sign(f"{role}.{exp}")) else None


def make_otp(minutes: int = 10) -> str:
    """一次性登录链接：启动时自动打开浏览器用，管理员不用再手输密码。"""
    with _AUTH_LOCK:
        AUTH["otp"] = secrets.token_urlsafe(18)
        AUTH["otp_exp"] = time.time() + minutes * 60
        return AUTH["otp"]


def _use_otp(tok: str) -> bool:
    with _AUTH_LOCK:
        ok = bool(AUTH["otp"]) and time.time() < AUTH["otp_exp"] and hmac.compare_digest(tok or "", AUTH["otp"])
        if ok:
            AUTH["otp"] = ""
        return ok


def _too_many(ip: str) -> bool:
    now = time.time()
    with _AUTH_LOCK:
        lst = [t for t in AUTH["fails"].get(ip, []) if now - t < 600]
        AUTH["fails"][ip] = lst
        return len(lst) >= 8


def _record_fail(ip: str) -> None:
    with _AUTH_LOCK:
        AUTH["fails"].setdefault(ip, []).append(time.time())


# ------------------------------------------------------------------ 配置写入

def _patch_settings(updates: dict) -> None:
    """只改 settings.json 里指定的几项。

    不能用 load_settings() 读出来再整个存回去：那份里混进了环境变量，
    一保存就会把 GEO_LLM_API_KEY 之类写进文件。
    """
    config.ensure_dirs()
    raw = {}
    if config.SETTINGS_PATH.exists():
        try:
            raw = json.loads(config.SETTINGS_PATH.read_text(encoding="utf-8-sig"))
        except Exception:
            raw = {}
    for dotted, value in updates.items():
        node = raw
        parts = dotted.split(".")
        for p in parts[:-1]:
            if not isinstance(node.get(p), dict):
                node[p] = {}
            node = node[p]
        node[parts[-1]] = value
    config.save_settings(raw)


def _split_list(s: str) -> list[str]:
    return [x.strip() for x in re.split(r"[,，、;；\n]+", s or "") if x.strip()]


def _id_or_none(s: str):
    s = (s or "").strip()
    if not s:
        return None
    return int(s) if s.isdigit() else s


# ------------------------------------------------------------------ 查询

def _brands(conn) -> list[dict]:
    return [db.brand_dict(r) for r in conn.execute("SELECT * FROM brands ORDER BY id")]


def _resolve_brand(conn, key):
    row = db.get_brand(conn, key) if key else None
    return db.brand_dict(row) if row else None


def _brand_row(conn, brand: dict):
    return conn.execute("SELECT * FROM brands WHERE id=?", (brand["id"],)).fetchone()


def _prompt_rows(conn, brand_id: int, intent: str | None = None) -> list[dict]:
    sql = """
    WITH lr AS (SELECT prompt_id, MAX(id) AS rid FROM runs WHERE brand_id=? GROUP BY prompt_id)
    SELECT p.id, p.text, p.intent, p.lang, p.source, COALESCE(p.active,1) AS active,
      COALESCE(p.archived_reason,'') AS archived_reason, COALESCE(p.archived_into,0) AS archived_into,
      lr.rid AS run_id, r.status AS run_status, r.error AS run_error,
      (SELECT m.mentioned FROM mentions m WHERE m.run_id=lr.rid AND m.is_self=1 LIMIT 1) AS mentioned,
      (SELECT m.sentiment FROM mentions m WHERE m.run_id=lr.rid AND m.is_self=1 LIMIT 1) AS sentiment,
      (SELECT m.first_position FROM mentions m WHERE m.run_id=lr.rid AND m.is_self=1 LIMIT 1) AS position,
      (SELECT group_concat(DISTINCT m.target) FROM mentions m WHERE m.run_id=lr.rid AND m.is_self=0) AS competitors,
      (SELECT COUNT(*) FROM runs x WHERE x.prompt_id=p.id) AS n_runs,
      (SELECT COUNT(*) FROM runs x JOIN mentions m ON m.run_id=x.id AND m.is_self=1 AND m.mentioned=1
         WHERE x.prompt_id=p.id) AS n_mentions
    FROM prompts p
    LEFT JOIN lr ON lr.prompt_id=p.id
    LEFT JOIN runs r ON r.id=lr.rid
    WHERE p.brand_id=?
    """
    params: list = [brand_id, brand_id]
    if intent:
        sql += " AND p.intent=?"
        params.append(intent)
    sql += " ORDER BY p.id"
    return [dict(r) for r in conn.execute(sql, params)]


def _is_miss(r: dict) -> bool:
    """最近一次跑过、拿到了回答、但没提到你。"""
    return bool(r.get("active")) and bool(r.get("run_id")) and (r.get("run_status") or "ok") == "ok" \
        and not r.get("mentioned")


def _prompt_counts(rows: list[dict]) -> dict:
    out = {"all": len(rows), "active": sum(1 for r in rows if r.get("active")),
           "miss": sum(1 for r in rows if _is_miss(r))}
    for r in rows:
        if r.get("active"):
            k = r.get("intent") or ""
            out[k] = out.get(k, 0) + 1
    return out


def _recent(conn, brand_id: int, limit: int = 10) -> list[dict]:
    sql = """
    SELECT r.id, r.question, r.created_at, p.intent,
      COALESCE((SELECT m.mentioned FROM mentions m WHERE m.run_id=r.id AND m.is_self=1), 0) AS mentioned
    FROM runs r JOIN prompts p ON p.id=r.prompt_id
    WHERE r.brand_id=? AND r.status='ok' ORDER BY r.id DESC LIMIT ?
    """
    return [dict(x) for x in conn.execute(sql, (brand_id, limit))]


def _draft_counts(conn, brand_id: int) -> dict:
    counts = {"all": 0}
    for st, c in conn.execute("SELECT status, COUNT(*) FROM drafts WHERE brand_id=? GROUP BY status", (brand_id,)):
        counts[st] = c
        counts["all"] += c
    return counts


def _series(conn, brand_id: int, d: dict) -> tuple[list[dict], str]:
    """提及率走势：优先按批次（能和「上一批」比），批次不够两批时退回按天。"""
    pts = []
    for b in conn.execute(
            "SELECT * FROM batches WHERE brand_id=? AND status='done' AND trigger!='single' "
            "ORDER BY id DESC LIMIT 12", (brand_id,)):
        ok = int(b["prompt_count"] or 0) - int(b["error_count"] or 0)
        if ok > 0:
            pts.append({"label": (b["started_at"] or "")[5:10], "v": (b["mentioned_count"] or 0) / ok,
                        "id": b["id"], "n": ok, "m": int(b["mentioned_count"] or 0)})
    pts.reverse()
    if len(pts) >= 2:
        return pts, "batch"
    trend = d.get("trend") or []
    return [{"label": t["date"][5:], "v": t["rate"], "id": None, "n": t.get("total"),
             "m": round((t.get("total") or 0) * t["rate"])} for t in trend], "date"


def _stats(conn, brand: dict, d: dict | None = None) -> dict:
    d = d or analyze.compute(conn, _brand_row(conn, brand))
    audit = divergence.latest_audit(conn, brand["id"])
    pending = conn.execute("SELECT COUNT(*) c FROM drafts WHERE brand_id=? AND status='pending'",
                           (brand["id"],)).fetchone()["c"]
    return {"rate": d["mention_rate"], "som": d["som"], "runs": d["total_runs"],
            "avg_position": d.get("avg_position"),
            "score": audit["score"] if audit else None, "pending": pending}


def _workbench_data(conn, brand: dict) -> dict:
    d = analyze.compute(conn, _brand_row(conn, brand))
    rows = _prompt_rows(conn, brand["id"])
    batches = [dict(r) for r in conn.execute(
        "SELECT * FROM batches WHERE brand_id=? ORDER BY id DESC LIMIT 6", (brand["id"],))]
    series, kind = _series(conn, brand["id"], d)
    audit = divergence.latest_audit(conn, brand["id"])
    llms_missing = bool(audit) and any(
        c.get("key") == "llms_txt" and float(c.get("ratio") or 0) == 0 for c in audit.get("checks") or [])
    intents = [i for i in d.get("intents") or [] if i.get("total")]
    low = min(intents, key=lambda i: i["rate"]) if intents else None
    angles = [g for g in analyze.stored_gaps(conn, brand["id"]) if g["dimension"] == "内容角度"]
    return {"brand": brand, "stats": _stats(conn, brand, d), "prompt_counts": _prompt_counts(rows),
            "batches": batches, "series": series, "series_kind": kind,
            "draft_counts": _draft_counts(conn, brand["id"]), "angles": angles,
            "audit": audit, "llms_missing": llms_missing,
            "lowest_intent": (low["intent"], low["rate"]) if low and low["rate"] < 0.5 else None}


def _nav_counts(conn, brand: dict) -> dict:
    p = conn.execute("SELECT COUNT(*) c FROM prompts WHERE brand_id=?", (brand["id"],)).fetchone()["c"]
    pend = conn.execute("SELECT COUNT(*) c FROM drafts WHERE brand_id=? AND status='pending'",
                        (brand["id"],)).fetchone()["c"]
    return {"prompts": p, "pending": pend, "live": bool(jobs.is_running("pipeline"))}


def _brand_names(conn) -> dict:
    return {r["key"]: r["name"] for r in conn.execute("SELECT key, name FROM brands")}


def _job_summary(j: dict, names: dict) -> tuple[str, str]:
    """把任务结果翻成一句人话 + 一个「查看」链接。"""
    kind, bk = j.get("kind"), j.get("brand_key") or ""
    q = {"brand": bk} if bk and bk != "*" else {}

    def link(path, **extra):
        p = {**q, **extra}
        return path + ("?" + urllib.parse.urlencode(p) if p else "")

    name = JOB_CN.get(kind, kind)
    sp = " " if name[-1:].isascii() else ""
    if j.get("status") == "error":
        return f"{name}{sp}出错：{(j.get('message') or '')[:160]}", ""
    try:
        r = json.loads(j.get("result") or "{}")
    except ValueError:
        r = {}
    if kind == "pipeline":
        if r.get("brands"):
            return f"定时任务跑完 {r['brands']} 个品牌", link("/batches")
        if r.get("batch_id"):
            return (f"批次 #{r['batch_id']} 跑完：{r.get('runs', 0)} 条查询，{r.get('mentioned', 0)} 条提到你",
                    link(f"/batch/{r['batch_id']}"))
    if kind == "drafts":
        n = int(r.get("created") or 0)
        return (f"生成了 {n} 篇草稿" if n else "没有新草稿：同角度同渠道的稿子已经有了"), link("/drafts", tab="pending")
    if kind == "audit":
        return f"站内自检完成：{float(r.get('score') or 0):.0f} 分（等级 {r.get('grade', '—')}）", link("/diagnosis")
    if kind == "questions":
        return f"新增 {int(r.get('added') or 0)} 条问题（重复的已去掉）", link("/prompts")
    if kind == "push":
        return (f"推送完成：成功 {r.get('pushed', 0)} 篇，跳过 {r.get('skipped', 0)}，失败 {r.get('failed', 0)}",
                link("/geoflow"))
    if kind == "push-tasks":
        return f"建任务完成：成功 {r.get('created', 0)} 个，失败 {r.get('failed', 0)}", link("/geoflow")
    if kind == "llms":
        return f"llms.txt 草稿已生成：{r.get('path', '')}", link("/diagnosis")
    return f"{name}{sp}完成", ""


# ------------------------------------------------------------------ 任务体

def _pipeline_log(log):
    """把采集日志里的 [3/12] 换算成进度：采集 5–65%，解析 65–92%，汇总 92%+。"""
    def plog(msg, progress=None):
        if progress is None:
            m = re.search(r"\[(\d+)/(\d+)\]", str(msg))
            if m and int(m.group(2)):
                progress = 0.05 + 0.6 * int(m.group(1)) / int(m.group(2))
        log(msg, progress)
    return plog


def _job_pipeline(brand_key: str, limit: int | None, trigger: str = "manual",
                  prompt_ids: list[int] | None = None):
    def run(log):
        log = _pipeline_log(log)
        conn = db.connect()
        db.init_db()
        started = time.time()
        row = db.get_brand(conn, brand_key)
        if not row:
            raise RuntimeError(f"找不到品牌 {brand_key}")
        brand = db.brand_dict(row)
        settings = config.load_settings()

        cur = conn.execute(
            "INSERT INTO batches(brand_id,trigger,status,started_at) VALUES(?,?,?,?)",
            (brand["id"], trigger, "running", db.now()))
        batch_id = cur.lastrowid
        conn.commit()
        counts = {"total": 0, "mentioned": 0, "errors": 0}

        def finish(status: str, note: str = ""):
            conn.execute(
                "UPDATE batches SET status=?, prompt_count=?, mentioned_count=?, "
                "error_count=?, duration_s=?, note=?, finished_at=? WHERE id=?",
                (status, counts["total"], counts["mentioned"], counts["errors"],
                 round(time.time() - started, 1), note[:200], db.now(), batch_id))
            conn.commit()

        try:
            log("准备采集…", 0.02)
            res = collect_mod.collect(conn, row, settings, limit=limit, log=log,
                                      batch_id=batch_id, prompt_ids=prompt_ids)
            counts["total"] = len(res["run_ids"])
            counts["errors"] = res["error"]
            if not res["run_ids"]:
                finish("error", "没有可跑的问题")
                raise RuntimeError(
                    f"「{brand['name']}」还没有可跑的问题。去「问题库」加几条或用 AI 生成；"
                    f"停用的问题不会被跑。")

            llm = llm_mod.build(settings)
            n = len(res["run_ids"])
            for i, rid in enumerate(res["run_ids"], 1):
                r = conn.execute("SELECT * FROM runs WHERE id=?", (rid,)).fetchone()
                if not r or r["status"] != "ok":
                    continue
                log(f"解析 {i}/{n}：{(r['question'] or '')[:22]}", 0.65 + 0.27 * i / n)
                d = parse_mod.parse_run(conn, r, brand, llm)
                counts["mentioned"] += 1 if d["mentioned"] else 0

            log("汇总 AI 回答、分析主题 / 竞争 / 缺口…", 0.93)
            d, _ = analyze.analyze_and_store(conn, row, settings, log=log, batch_id=batch_id)
            finish("done", f"{counts['errors']} 条采集出错" if counts["errors"] else "")
            return {"batch_id": batch_id, "runs": counts["total"],
                    "mentioned": counts["mentioned"],
                    "mention_rate": round(d["mention_rate"], 3),
                    "duration_s": round(time.time() - started, 1)}
        except Exception as exc:
            finish("error", str(exc))
            raise
        finally:
            conn.close()
    return run


def _job_run_prompt(brand_key: str, prompt_id: int):
    return _job_pipeline(brand_key, None, trigger="single", prompt_ids=[prompt_id])


def _job_draft_question(brand_key: str, prompt_id: int, channel: str):
    """按问题库里的某一条问题出稿。"""
    def run(log):
        conn = db.connect()
        db.init_db()
        try:
            row = db.get_brand(conn, brand_key)
            if not row:
                raise RuntimeError(f"找不到品牌 {brand_key}")
            p = conn.execute("SELECT * FROM prompts WHERE id=? AND brand_id=?",
                             (prompt_id, row["id"])).fetchone()
            if not p:
                raise RuntimeError("找不到这条问题")
            log(f"按问题出稿：「{p['text'][:36]}」（{channel}）")
            settings = config.load_settings()
            d = generate.make_draft_from_question(conn, row, p["text"], channel, settings, log=log)
            return {"created": 1 if d else 0, "draft_id": (d or {}).get("id"), "channel": channel}
        finally:
            conn.close()
    return run


def _job_drafts(brand_key: str, top: int = 2, channels: list[str] | None = None,
                angle: str | None = None):
    def run(log):
        conn = db.connect()
        db.init_db()
        try:
            row = db.get_brand(conn, brand_key)
            if not row:
                raise RuntimeError(f"找不到品牌 {brand_key}")
            settings = config.load_settings()
            log(f"渠道：{'、'.join(channels) if channels else '默认'}")
            log(("按这个角度出稿：" + angle[:30]) if angle else "按缺口生成草稿…（每个角度 × 每个渠道）")
            created = generate.make_drafts(conn, row, settings, top=top, channels=channels,
                                           log=log, angle_like=angle or None)
            return {"created": len(created)}
        finally:
            conn.close()
    return run


def _job_audit(brand_key: str, url: str | None = None):
    def run(log):
        conn = db.connect()
        db.init_db()
        try:
            row = db.get_brand(conn, brand_key)
            if not row:
                raise RuntimeError(f"找不到品牌 {brand_key}")
            res = siteaudit.audit_and_store(conn, row, url or None, log=log)
            return {"score": res["score"], "grade": res["grade"]}
        finally:
            conn.close()
    return run


def _job_citations(brand_key: str, limit: int = 10):
    def run(log):
        from . import citations as cit_mod
        conn = db.connect()
        db.init_db()
        try:
            row = db.get_brand(conn, brand_key)
            if not row:
                raise RuntimeError(f"找不到品牌 {brand_key}")
            brand = db.brand_dict(row)
            ps = [dict(r) for r in conn.execute(
                "SELECT * FROM prompts WHERE brand_id=? AND COALESCE(active,1)=1 ORDER BY id",
                (brand["id"],))]
            return cit_mod.run(conn, brand, ps, config.load_settings(),
                               log=log, limit=limit)
        finally:
            conn.close()
    return run


def _job_llms(brand_key: str):
    def run(log):
        from . import llms as llms_mod
        conn = db.connect()
        try:
            row = db.get_brand(conn, brand_key)
            if not row:
                raise RuntimeError(f"找不到品牌 {brand_key}")
            brand = db.brand_dict(row)
            audit = divergence.latest_audit(conn, brand["id"])
            url = brand.get("site") or (audit or {}).get("url") or ""
            if not url:
                raise RuntimeError("没有站点地址：先在诊断页填站点做一次自检")
            log(f"读取 {url} 的 sitemap 和页面摘要…")
            text = llms_mod.build_llms(url, brand["name"], max_pages=12)
            out = config.OUT_DIR / f"llms-{brand['key']}.txt"
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(text, encoding="utf-8")
            return {"path": f"out/{out.name}"}
        finally:
            conn.close()
    return run


def _job_push(brand_key: str, limit: int = 5):
    def run(log):
        conn = db.connect()
        db.init_db()
        try:
            row = db.get_brand(conn, brand_key)
            if not row:
                raise RuntimeError(f"找不到品牌 {brand_key}")
            settings = config.load_settings()
            log("推送已通过的草稿到 GEOFlow…")
            return bridge.push_drafts(conn, row, settings, status="approved", limit=limit, log=log)
        finally:
            conn.close()
    return run


def _job_push_tasks(brand_key: str, top: int = 3):
    def run(log):
        conn = db.connect()
        db.init_db()
        try:
            row = db.get_brand(conn, brand_key)
            if not row:
                raise RuntimeError(f"找不到品牌 {brand_key}")
            settings = config.load_settings()
            log("读取 GEOFlow catalog…")
            return bridge.push_tasks(conn, row, settings, top=top, log=log)
        finally:
            conn.close()
    return run


def _job_topic_brief(brand_key: str, angles: list[str] | None = None):
    """选题环节联网：为内容角度抓「大家最近在讨论什么」，结果只作线索展示。"""
    def run(log):
        from . import topic as topic_mod
        conn = db.connect()
        db.init_db()
        try:
            row = db.get_brand(conn, brand_key)
            if not row:
                raise RuntimeError(f"找不到品牌 {brand_key}")
            brand = db.brand_dict(row)
            settings = config.load_settings()
            # 注意：这里不能写 angles = ...，那会让 angles 变成 run 的局部变量，
            # 读外层参数时报 UnboundLocalError。用独立名字承接。
            targets = list(angles or [])
            if not targets:
                targets = [r["angle"] for r in conn.execute(
                    "SELECT angle FROM gaps WHERE brand_id=? AND dimension='内容角度' ORDER BY id",
                    (brand["id"],)) if r["angle"]]
            n = 0
            for a in targets:
                log(f"· 联网调研：{a[:34]}")
                if topic_mod.fetch(conn, brand["id"], a, brand["name"], settings, log=log, force=True):
                    n += 1
            return {"angles": n}
        finally:
            conn.close()
    return run


def _job_prompts_mine(brand_key: str, count: int = 10):
    """从真实搜索结果的标题/摘要里挖用户问题。"""
    def run(log):
        from . import promptlib
        conn = db.connect()
        db.init_db()
        try:
            row = db.get_brand(conn, brand_key)
            if not row:
                raise RuntimeError(f"找不到品牌 {brand_key}")
            settings = config.load_settings()
            brand = db.brand_dict(row)
            r = promptlib.mine_from_search(conn, brand, settings, count,
                                           llm=llm_mod.build(settings), log=log)
            log(f"· 搜到 {r.get('found', 0)} 条材料，新增 {r['added']} 条问题")
            return r
        finally:
            conn.close()
    return run


def _job_prompts(brand_key: str, mode: str = "auto", count: int = 5):
    """mode=auto 自动扩题；mode=dedupe 只归档重复；mode=both 先扩题再去重。"""
    def run(log):
        from . import promptlib
        conn = db.connect()
        db.init_db()
        try:
            row = db.get_brand(conn, brand_key)
            if not row:
                raise RuntimeError(f"找不到品牌 {brand_key}")
            brand = db.brand_dict(row)
            settings = config.load_settings()
            llm = llm_mod.build(settings)
            out = {}
            if mode in ("auto", "both"):
                log("让 AI 生成新问题…", 0.1)
                out["added"] = promptlib.extend(conn, brand, settings, count, llm=llm, log=log)["added"]
            if mode in ("dedupe", "both"):
                log("比对重复问题…", 0.7)
                out["archived"] = promptlib.archive_dups(conn, brand["id"], llm=llm, log=log)["archived"]
            return out
        finally:
            conn.close()
    return run


def _job_questions(brand_key: str, count: int = 8):
    def run(log):
        conn = db.connect()
        db.init_db()
        try:
            row = db.get_brand(conn, brand_key)
            if not row:
                raise RuntimeError(f"找不到品牌 {brand_key}")
            brand = db.brand_dict(row)
            settings = config.load_settings()
            llm = llm_mod.build(settings)
            log(f"让模型按五类意图生成 {count} 个问题…", 0.2)
            raw = llm.chat(
                P.questions_messages(brand["name"], brand.get("category") or "",
                                     brand["competitors"], count,
                                     settings.get("prompt_langs") or ["zh"]),
                task="questions",
                ctx={"brand": brand["name"], "category": brand.get("category") or "",
                     "competitors": brand["competitors"], "count": count},
                temperature=0.8, response_json=True)
            log("去重并写入问题库…", 0.85)
            added = 0
            for q in llm_mod.extract_json(raw).get("questions") or []:
                if db.add_prompt(conn, brand["id"], q.get("text", ""),
                                 q.get("intent", "discovery"), q.get("lang", "zh"), "llm"):
                    added += 1
            return {"added": added}
        finally:
            conn.close()
    return run


def _job_scheduled(keys: list[str], full: bool):
    """定时：按顺序跑一个或多个品牌；某个品牌出错不影响后面的。"""
    def run(log):
        done, last, errors = 0, None, []
        for i, k in enumerate(keys, 1):
            prefix = f"[品牌 {i}/{len(keys)}] " if len(keys) > 1 else ""
            try:
                res = _job_pipeline(k, None, trigger="scheduled")(lambda m, p=None: log(prefix + str(m), p))
                last = res
                if full:
                    _job_drafts(k)(lambda m, p=None: log(prefix + str(m)))
                done += 1
            except Exception as exc:
                errors.append(f"{k}: {exc}")
                log(f"{prefix}出错：{exc}")
        if len(keys) > 1:
            return {"brands": done, "errors": errors}
        if errors and not last:
            raise RuntimeError(errors[0])
        return last or {}
    return run


# ------------------------------------------------------------------ 定时

def _set_next(now: datetime | None = None) -> None:
    sch = (config.load_settings().get("schedule") or {})
    hours = float(sch.get("every_hours") or 24)
    now = now or datetime.now()
    _patch_settings({"schedule.last_at": now.isoformat(timespec="seconds"),
                     "schedule.next_at": (now + timedelta(hours=hours)).isoformat(timespec="seconds")})


def _schedule_status() -> dict:
    sch = (config.load_settings().get("schedule") or {})
    return {"enabled": bool(sch.get("enabled")),
            "every_hours": sch.get("every_hours") or 24,
            "next_at": sch.get("next_at") or "",
            "last_at": sch.get("last_at") or "",
            "brand": sch.get("brand") or "",
            "full": bool(sch.get("full"))}


def _scheduled_keys(conn, sb: str) -> list[str]:
    if sb == "*":
        return [r["key"] for r in conn.execute("SELECT key FROM brands ORDER BY id")]
    row = db.get_brand(conn, sb) if sb else None
    row = row or db.get_brand(conn, None)
    return [row["key"]] if row else []


def _prompts_due() -> bool:
    """问题库自动扩题：默认每 7 天给每个品牌加 5 条，可在设置里关。"""
    from datetime import datetime
    cfg = (config.load_settings().get("prompts_auto") or {})
    if not cfg.get("enabled", True):
        return False
    nxt = cfg.get("next_at") or ""
    if not nxt:
        _prompts_set_next()
        return False
    try:
        return datetime.now() >= datetime.fromisoformat(nxt)
    except ValueError:
        _prompts_set_next()
        return False


def _prompts_set_next(now: datetime | None = None) -> None:
    from datetime import datetime
    cfg = (config.load_settings().get("prompts_auto") or {})
    days = float(cfg.get("every_days") or 7)
    now = now or datetime.now()
    _patch_settings({"prompts_auto.last_at": now.isoformat(timespec="seconds"),
                     "prompts_auto.next_at": (now + timedelta(days=days)).isoformat(timespec="seconds")})


def _job_prompts_auto(count: int = 5):
    def run(log):
        from . import promptlib
        conn = db.connect()
        db.init_db()
        try:
            settings = config.load_settings()
            llm = llm_mod.build(settings)
            added = archived = 0
            for row in conn.execute("SELECT * FROM brands ORDER BY id"):
                b = db.brand_dict(row)
                log(f"· {b['name']}：生成新问题")
                added += promptlib.extend(conn, b, settings, count, llm=llm, log=log)["added"]
                log(f"· {b['name']}：归档重复")
                archived += promptlib.archive_dups(conn, b["id"], llm=llm, log=log)["archived"]
            return {"added": added, "archived": archived}
        finally:
            conn.close()
    return run


def _scheduler_loop() -> None:
    while True:
        time.sleep(20)
        try:
            # 问题库每周自动扩题 + 去重（与采集定时任务独立）
            if _prompts_due() and not jobs.is_running("prompts"):
                n = int((config.load_settings().get("prompts_auto") or {}).get("count") or 5)
                jobs.start("prompts", "*", _job_prompts_auto(n))
                _prompts_set_next()
            sch = _schedule_status()
            if not sch["enabled"] or jobs.is_running("pipeline"):
                continue
            next_at = sch["next_at"]
            if not next_at:
                _set_next()
                continue
            try:
                due = datetime.fromisoformat(next_at)
            except ValueError:
                _set_next()
                continue
            if datetime.now() >= due:
                try:
                    conn = db.connect()
                    keys = _scheduled_keys(conn, sch["brand"])
                    conn.close()
                    if keys:
                        jobs.start("pipeline", keys[0] if len(keys) == 1 else "*",
                                   _job_scheduled(keys, sch["full"]))
                finally:
                    # 不管提交是否成功都要推进下次到期时间，
                    # 否则一旦 jobs.start 抛异常，next_at 停在过去，
                    # 下一轮循环（20 秒后）又会判定到期，无限重复提交同一批任务。
                    _set_next()
        except Exception as exc:
            print(f"[scheduler] 定时循环出错（已忽略，20 秒后重试）: {exc}", file=sys.stderr)
            continue


# ------------------------------------------------------------------ 服务

def _safe_next(path: str, default: str = "/") -> str:
    path = (path or "").strip()
    if not path.startswith("/") or path.startswith("//") or "\\" in path:
        return default
    return path


def _with_brand(path: str, key: str) -> str:
    if not key or "brand=" in path:
        return path
    base, frag = (path.split("#", 1) + [""])[:2]
    base += ("&" if "?" in base else "?") + "brand=" + urllib.parse.quote(key)
    return base + ("#" + frag if frag else "")


def _strip_brand(path_qs: str) -> str:
    """当前页地址去掉 brand 参数，用作表单的 next（L() 会再加回来）。"""
    p = urllib.parse.urlparse(path_qs)
    q = [(k, v) for k, v in urllib.parse.parse_qsl(p.query) if k not in ("brand",)]
    return p.path + ("?" + urllib.parse.urlencode(q) if q else "")


class Handler(BaseHTTPRequestHandler):
    server_version = "GEO/2.0"

    def log_message(self, fmt, *args):
        pass

    # -------------------------------------------------------------- cookie / 提示
    def _cookie(self, name: str) -> str:
        raw = self.headers.get("Cookie") or ""
        for part in raw.split(";"):
            k, _, v = part.strip().partition("=")
            if k == name:
                return urllib.parse.unquote(v)
        return ""

    def _flash(self, text: str, kind: str = "ok", href: str = "", label: str = "", watch: int = 0):
        self._flash_out = {"text": text, "kind": kind, "href": href, "label": label, "watch": watch}

    def _cookie_headers(self):
        out = []
        cookie = getattr(self, "_brand_cookie", "")
        if cookie:
            out.append(f"geo_brand={urllib.parse.quote(cookie)}; Path=/; Max-Age=15552000; SameSite=Lax")
        auth = getattr(self, "_auth_cookie", None)
        if auth is not None:
            out.append(f"geo_auth={auth}; Path=/; Max-Age={SESSION_HOURS * 3600 if auth else 0}; HttpOnly; SameSite=Lax")
        theme = getattr(self, "_theme_cookie", "")
        if theme:
            out.append(f"geo_theme={theme}; Path=/; Max-Age=31536000; SameSite=Lax")
        fo = getattr(self, "_flash_out", None)
        if fo:
            out.append("geo_flash=" + urllib.parse.quote(json.dumps(fo, ensure_ascii=False))
                       + "; Path=/; Max-Age=60; SameSite=Lax")
        elif getattr(self, "_flash_used", False):
            out.append("geo_flash=; Path=/; Max-Age=0; SameSite=Lax")
        return out

    # -------------------------------------------------------------- 输出
    def _send(self, code: int, body: str, ctype="text/html; charset=utf-8"):
        data = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        if ctype.startswith("text/html"):
            for c in self._cookie_headers():
                self.send_header("Set-Cookie", c)
        self.end_headers()
        self.wfile.write(data)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False, default=str), "application/json; charset=utf-8")

    def _go(self, path: str):
        key = getattr(self, "_brand_cookie", "")
        path = _with_brand(path, key)
        # Location 头只能放 ASCII，中文必须先百分号编码，否则 send_header 直接抛错
        safe = urllib.parse.quote(path, safe="/?=&%:#-_.~")
        self.send_response(303)
        for c in self._cookie_headers():
            self.send_header("Set-Cookie", c)
        self.send_header("Location", safe)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _page(self, title, body, active="", brands=None, current="", crumbs=None,
              parent="", code=200, conn=None, brand=None, group=None):
        flash = None
        raw = self._cookie("geo_flash")
        if raw:
            try:
                flash = json.loads(raw)
            except ValueError:
                flash = None
            self._flash_used = True
        counts = _nav_counts(conn, brand) if conn is not None and brand else None
        self._send(code, render.layout(
            title, body, active=active, brands=brands, current=current,
            status={"schedule": _schedule_status()}, crumbs=crumbs, group=group,
            parent=parent, flash=flash, watch=(flash or {}).get("watch") or 0, counts=counts,
            theme=self._theme()))

    def _role(self) -> str | None:
        if not AUTH["enabled"]:
            return "admin"
        return check_session(self._cookie("geo_auth"))

    def _client_ip(self) -> str:
        return (self.client_address or ("?",))[0]

    def _login_get(self, qs):
        nxt = _safe_next((qs.get("next") or ["/"])[0], "/")
        if nxt.startswith("/login"):
            nxt = "/"
        otp = (qs.get("otp") or [""])[0]
        if otp:
            if _use_otp(otp):
                self._auth_cookie = make_session("admin")
                return self._go(nxt)
            return self._send(200, render.login_page("这个登录链接已经用过或过期了，请输入密码", nxt,
                                                     self._theme(), bool(AUTH["guest"])))
        if not AUTH["enabled"] or self._role():
            return self._go(nxt)
        return self._send(200, render.login_page("", nxt, self._theme(), bool(AUTH["guest"])))

    def _login_post(self, f):
        nxt = _safe_next(f("next"), "/")
        if nxt.startswith("/login"):
            nxt = "/"
        if not AUTH["enabled"]:
            return self._go(nxt)
        ip = self._client_ip()
        if _too_many(ip):
            return self._send(429, render.login_page("试错太多次了，10 分钟后再试", nxt, self._theme(), bool(AUTH["guest"])))
        h = _phash(f("password"))
        role = ("admin" if hmac.compare_digest(h, AUTH["admin"]) else
                "guest" if AUTH["guest"] and hmac.compare_digest(h, AUTH["guest"]) else None)
        if not role:
            _record_fail(ip)
            time.sleep(0.4)
            return self._send(401, render.login_page("密码不对", nxt, self._theme(), bool(AUTH["guest"])))
        self._auth_cookie = make_session(role)
        self._flash("已用访客账号登录：可以随便看，按钮不会真的执行" if role == "guest" else "已登录", "ok")
        return self._go(nxt)

    def _theme(self) -> str:
        t = self._cookie("geo_theme")
        return t if t in render.THEMES else render.DEFAULT_THEME

    def _start(self, kind: str, brand_key: str, func, label: str, back: str):
        if jobs.is_running(kind):
            conn = db.connect()
            try:
                who = _brand_names(conn).get(jobs.running_brand(kind), "另一个品牌")
            finally:
                conn.close()
            self._flash(f"{who} 正在{JOB_CN.get(kind, kind)}，跑完再试", "warn")
            return self._go(back)
        jid = jobs.start(kind, brand_key, func)
        self._flash(f"已开始{label}。可以先去看别的页面，进度在顶部", "info", watch=jid)
        return self._go(back)

    # -------------------------------------------------------------- GET
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        qs = urllib.parse.parse_qs(parsed.query)

        def qv(name, default=""):
            return (qs.get(name) or [default])[0]

        if path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return
        if path in ("/assets/app.css", "/assets/app.js"):
            from .ui_assets import APP_JS, CSS
            css = path.endswith(".css")
            data = (CSS if css else APP_JS).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/css; charset=utf-8" if css else "application/javascript; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            # 地址里带版本号，内容变了地址就变，可以放心长缓存
            self.send_header("Cache-Control", "public, max-age=31536000, immutable")
            self.end_headers()
            self.wfile.write(data)
            return

        if path == "/login":
            return self._login_get(qs)
        role = self._role()
        if role is None:
            if path.startswith("/api/"):
                return self._json({"_error": "未登录或登录已过期", "login": True}, 401)
            return self._go("/login?next=" + urllib.parse.quote(self.path, safe=""))
        self._role_v = role

        conn = db.connect()
        try:
            if path == "/api/jobs":
                return self._api_jobs(conn)

            brands = _brands(conn)
            if not brands:
                render.set_context("", "/settings", role=role, auth=AUTH["enabled"])
                cfg = {**config.load_settings(), "_brands": []}
                self._page("还没有品牌", render.settings_page(cfg, "先在下面添加一个品牌，然后就可以开始采集了"),
                           "settings", [], "")
                return

            brand = _resolve_brand(conn, qv("brand") or self._cookie("geo_brand")) or brands[0]
            key = brand["key"]
            self._brand_cookie = key
            render.set_context(key, _strip_brand(self.path), role=role, auth=AUTH["enabled"])
            row = _brand_row(conn, brand)

            def page(title, body, active="", crumbs=None, parent="", code=200, group=None):
                self._page(title, body, active, brands, key, crumbs=crumbs, parent=parent,
                           code=code, conn=conn, brand=brand, group=group)

            if path == "/api/quality.json":
                return self._api_quality(conn, brand)
            if path == "/api/palette.json":
                return self._api_palette(conn, brand)
            if path == "/api/summary.json":
                d = analyze.compute(conn, row)
                d.pop("runs", None)
                return self._json({"brand": brand["name"], "metrics": d,
                                   "gaps": analyze.stored_gaps(conn, brand["id"])})

            if path == "/":
                page("工作台", render.workbench_page(_workbench_data(conn, brand)), "")
                return

            if path == "/prompts":
                it = qv("intent", "all")
                if it not in ("all", "archived", *render.INTENT_CN):
                    it = "all"
                miss = qv("miss") == "1"
                all_rows = _prompt_rows(conn, brand["id"])
                archived = [r for r in all_rows if r.get("archived_reason")]
                live = [r for r in all_rows if not r.get("archived_reason")]
                counts = {"all": len(live), "archived": len(archived)}
                for r in live:
                    counts[r["intent"]] = counts.get(r["intent"], 0) + 1
                if it == "archived":
                    rows = archived
                else:
                    rows = [r for r in live if (it == "all" or r["intent"] == it) and (not miss or _is_miss(r))]
                fresh = int(qv("fresh", "0") or 0) if qv("fresh", "0").isdigit() else 0
                page("问题库", render.prompts_page(rows, brand, it, counts, miss, fresh, _prompt_counts(all_rows),
                                                  config.load_settings().get("channels") or [],
                                                  scope=qv("scope", "all")),
                     "prompts")
                return

            if path == "/batches":
                flt = qv("f", "all")
                allb = [dict(r) for r in conn.execute(
                    "SELECT * FROM batches WHERE brand_id=? ORDER BY id DESC LIMIT 200", (brand["id"],))]
                bad = lambda b: b["status"] != "done" or int(b["error_count"] or 0) > 0  # noqa: E731
                counts = {"all": len(allb), "bad": sum(1 for b in allb if bad(b))}
                for b in allb:
                    counts[b["trigger"]] = counts.get(b["trigger"], 0) + 1
                if flt == "bad":
                    shown = [b for b in allb if bad(b)]
                elif flt in ("manual", "scheduled", "single"):
                    shown = [b for b in allb if b["trigger"] == flt]
                else:
                    flt, shown = "all", allb
                names = _brand_names(conn)
                hist = []
                for h in jobs.recent(conn, 12):
                    h["brand_name"] = names.get(h.get("brand_key"), "全部品牌" if h.get("brand_key") == "*" else "")
                    hist.append(h)
                d = analyze.compute(conn, row)
                series, _ = _series(conn, brand["id"], d)
                page("运行记录", render.batches_page(shown, flt, counts, hist, series,
                                                 _prompt_counts(_prompt_rows(conn, brand["id"]))), "batches")
                return

            if path.startswith("/batch/"):
                bid = path.split("/")[-1]
                b = conn.execute("SELECT * FROM batches WHERE id=?", (bid,)).fetchone() if bid.isdigit() else None
                if not b:
                    page("找不到批次", render.not_found("这个批次不存在，可能已经被删掉了。"), "batches", code=404)
                    return
                if b["brand_id"] != brand["id"]:
                    owner = conn.execute("SELECT key FROM brands WHERE id=?", (b["brand_id"],)).fetchone()
                    if owner:
                        self._brand_cookie = owner["key"]
                        return self._go(f"/batch/{bid}?brand={owner['key']}")
                runs = [dict(x) for x in conn.execute("""
                  SELECT r.id, r.prompt_id, r.question, r.created_at, r.status, r.error, r.model, r.search_provider,
                    p.intent,
                    COALESCE((SELECT m.mentioned FROM mentions m WHERE m.run_id=r.id AND m.is_self=1), 0) AS mentioned,
                    (SELECT m.first_position FROM mentions m WHERE m.run_id=r.id AND m.is_self=1) AS pos
                  FROM runs r LEFT JOIN prompts p ON p.id=r.prompt_id WHERE r.batch_id=? ORDER BY r.id""", (bid,))]
                prev = conn.execute(
                    "SELECT * FROM batches WHERE brand_id=? AND id<? AND status='done' AND trigger!='single' "
                    "ORDER BY id DESC LIMIT 1", (brand["id"], int(bid))).fetchone()
                page(f"批次 #{bid}", render.batch_page(dict(b), runs, brand, dict(prev) if prev else None),
                     "batches", crumbs=[("运行记录", L("/batches")), (f"批次 #{bid}", None)], parent="/batches")
                return

            if path.startswith("/runs/"):
                rid = path.split("/")[-1]
                r = conn.execute("SELECT r.*, p.intent FROM runs r LEFT JOIN prompts p ON p.id=r.prompt_id "
                                 "WHERE r.id=?", (rid,)).fetchone() if rid.isdigit() else None
                if not r:
                    page("找不到记录", render.not_found("这条采集记录不存在。"), "batches", code=404)
                    return
                if r["brand_id"] != brand["id"]:
                    owner = conn.execute("SELECT key FROM brands WHERE id=?", (r["brand_id"],)).fetchone()
                    if owner:
                        self._brand_cookie = owner["key"]
                        return self._go(f"/runs/{rid}?brand={owner['key']}")
                r = dict(r)
                ments = [dict(x) for x in conn.execute(
                    "SELECT * FROM mentions WHERE run_id=? ORDER BY is_self DESC, "
                    "COALESCE(first_position, 99), mention_count DESC", (rid,))]
                nav = {}
                if r.get("batch_id"):
                    ids = [x["id"] for x in conn.execute("SELECT id FROM runs WHERE batch_id=? ORDER BY id", (r["batch_id"],))]
                    if r["id"] in ids:
                        i = ids.index(r["id"])
                        nav.update(prev=ids[i - 1] if i else None, next=ids[i + 1] if i + 1 < len(ids) else None,
                                   pos=i + 1, total=len(ids))
                hist = [dict(x) for x in conn.execute("""
                  SELECT r.id, r.status, r.created_at,
                    COALESCE((SELECT m.mentioned FROM mentions m WHERE m.run_id=r.id AND m.is_self=1), 0) AS mentioned
                  FROM runs r WHERE r.prompt_id=? ORDER BY r.id DESC LIMIT 12""", (r["prompt_id"],))]
                hist.reverse()
                agg = conn.execute("""
                  SELECT COUNT(*) n, SUM(CASE WHEN EXISTS(SELECT 1 FROM mentions m WHERE m.run_id=r.id AND m.is_self=1
                    AND m.mentioned=1) THEN 1 ELSE 0 END) m FROM runs r WHERE r.prompt_id=?""", (r["prompt_id"],)).fetchone()
                nav.update(history=hist, p_runs=agg["n"] or 0, p_mentions=agg["m"] or 0)
                if r.get("batch_id"):
                    crumbs = [("运行记录", L("/batches")), (f"批次 #{r['batch_id']}", L(f"/batch/{r['batch_id']}")),
                              (f"采集 #{rid}", None)]
                else:
                    crumbs = [("问题库", L("/prompts")), (f"采集 #{rid}", None)]
                page("采集详情", render.run_page(r, ments, brand, nav), "batches", crumbs=crumbs, parent="/batches")
                return

            if path == "/overview":
                d = analyze.compute(conn, row)
                series, _ = _series(conn, brand["id"], d)
                page(f"{brand['name']} · 概览",
                     render.overview(d, brand, analyze.stored_gaps(conn, brand["id"]), _recent(conn, brand["id"]),
                                     series),
                     "overview", crumbs=[("概览", None)])
                return

            if path == "/gaps":
                gaps = analyze.stored_gaps(conn, brand["id"])
                a = conn.execute("SELECT * FROM analysis_runs WHERE brand_id=? ORDER BY id DESC LIMIT 1",
                                 (brand["id"],)).fetchone()
                by_angle = {x["angle"]: x["c"] for x in conn.execute(
                    "SELECT angle, COUNT(*) c FROM drafts WHERE brand_id=? AND status!='archived' GROUP BY angle",
                    (brand["id"],))}
                page("缺口分析", render.gaps_page(gaps, brand, dict(a) if a else None, by_angle,
                                              topic_mod.all_briefs(conn, brand["id"])), "gaps",
                     crumbs=[("缺口", None)])
                return

            if path == "/citations":
                from . import citations as cit_mod
                st = cit_mod.stats(conn, brand)
                page("AI 信源", render.citations_page(st, brand), "citations",
                     crumbs=[("AI 信源", None)])
                return

            if path == "/diagnosis":
                dd = divergence.diagnose(conn, row)
                dd["tx"], dd["ty"] = divergence.THRESHOLD_X, divergence.THRESHOLD_Y
                lp = config.OUT_DIR / f"llms-{key}.txt"
                page("背离诊断", render.diagnosis_page(dd, f"out/{lp.name}" if lp.exists() else ""), "diagnosis",
                     crumbs=[("诊断", None)])
                return

            if path == "/drafts/next":
                cur_id = int(qv("after", "0") or 0) if qv("after", "0").isdigit() else 0
                nxt = conn.execute("SELECT id FROM drafts WHERE brand_id=? AND status='pending' AND id>? "
                                   "ORDER BY id LIMIT 1", (brand["id"], cur_id)).fetchone() or \
                    conn.execute("SELECT id FROM drafts WHERE brand_id=? AND status='pending' ORDER BY id LIMIT 1",
                                 (brand["id"],)).fetchone()
                if nxt:
                    return self._go(f"/drafts/{nxt['id']}")
                self._flash("没有待审的草稿了", "ok")
                return self._go("/drafts?tab=pending")

            if path == "/drafts":
                counts = _draft_counts(conn, brand["id"])
                tab = qv("tab", "pending" if counts.get("pending") else "all")
                if tab not in ("all", "pending", "approved", "published", "archived"):
                    tab = "all"
                sql = "SELECT * FROM drafts WHERE brand_id=?"
                params: list = [brand["id"]]
                if tab != "all":
                    sql += " AND status=?"
                    params.append(tab)
                sort = qv("sort", "desc")
                if sort not in ("asc", "desc"):
                    sort = "desc"
                # 默认最新在前：刚生成的草稿排最上面，方便马上审核
                sql += " ORDER BY created_at " + ("ASC" if sort == "asc" else "DESC") + ", id " + \
                       ("ASC" if sort == "asc" else "DESC")
                drafts = [dict(x) for x in conn.execute(sql, params)]
                has_angles = conn.execute("SELECT 1 FROM gaps WHERE brand_id=? AND dimension='内容角度' LIMIT 1",
                                          (brand["id"],)).fetchone() is not None
                # 交给页面估算「预计生成几篇」：角度按 P0 优先，带上已出过的渠道
                ang_rows = [dict(r) for r in conn.execute(
                    "SELECT angle, priority FROM gaps WHERE brand_id=? AND dimension='内容角度' "
                    "ORDER BY CASE priority WHEN 'P0' THEN 0 WHEN 'P1' THEN 1 ELSE 2 END, id",
                    (brand["id"],))]
                used = {}
                for r in conn.execute(
                        "SELECT angle, channel FROM drafts WHERE brand_id=? AND status!='archived'",
                        (brand["id"],)):
                    used.setdefault(r["angle"] or "", []).append(r["channel"] or "")
                for a in ang_rows:
                    a["used"] = used.get(a["angle"] or "", [])
                page("内容草稿", render.drafts_page(drafts, brand, tab, counts,
                                                config.load_settings().get("channels") or [], has_angles,
                                                ang_rows, sort=sort),
                     "drafts", crumbs=[("草稿", None)])
                return

            if path.startswith("/drafts/"):
                did = path.split("/")[-1]
                d = conn.execute("SELECT * FROM drafts WHERE id=?", (did,)).fetchone() if did.isdigit() else None
                if not d:
                    page("找不到草稿", render.not_found("这篇草稿不存在。"), "drafts", code=404)
                    return
                # 草稿属于别的品牌时，自动切到它自己的品牌，避免跨品牌串读
                if d["brand_id"] != brand["id"]:
                    owner = conn.execute("SELECT key FROM brands WHERE id=?", (d["brand_id"],)).fetchone()
                    if owner:
                        self._brand_cookie = owner["key"]
                        return self._go(f"/drafts/{did}?brand={owner['key']}")
                d = dict(d)
                settings = config.load_settings()
                pend = [x["id"] for x in conn.execute(
                    "SELECT id FROM drafts WHERE brand_id=? AND status='pending' ORDER BY id", (brand["id"],))]
                gap = conn.execute("SELECT * FROM gaps WHERE brand_id=? AND dimension='内容角度' AND angle=? LIMIT 1",
                                   (brand["id"], d.get("angle") or "")).fetchone()
                words = (settings.get("channel_words") or {}).get(d.get("channel") or "") \
                    or settings.get("draft_words") or [800, 1000]
                page(f"草稿 #{did}", render.draft_detail(d, brand, {"pending_ids": pend, "gap": dict(gap) if gap else None,
                                                                    "words": words}),
                     "drafts", crumbs=[("草稿", L("/drafts")), (f"草稿 #{did}", None)], parent="/drafts")
                return

            if path == "/geoflow":
                return self._geoflow(conn, brand, row, qv("note"), page)

            if path == "/settings":
                cfg = config.load_settings()
                cfg["_brands"] = brands
                page("设置", render.settings_page(cfg, qv("note")), "settings", crumbs=[("设置", None)])
                return

            page("找不到页面", render.not_found(), code=404)
        finally:
            conn.close()

    # -------------------------------------------------------------- GET 辅助
    def _api_jobs(self, conn):
        names = _brand_names(conn)
        run = []
        for kind, (jid, bk) in jobs.running().items():
            j = conn.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
            if not j:
                continue
            run.append({"id": jid, "kind": kind, "brand_key": bk,
                        "brand": names.get(bk, "全部品牌" if bk == "*" else bk),
                        "message": j["message"], "progress": j["progress"] or 0, "started": j["created_at"]})
        recent = []
        for j in jobs.recent(conn, 8):
            summary, href = _job_summary(j, names)
            level = "err" if j["status"] == "error" else "ok"
            if j["status"] == "done" and re.search(r"失败 [1-9]", summary):
                level = "warn"
            recent.append({"id": j["id"], "kind": j["kind"], "brand_key": j["brand_key"], "status": j["status"],
                           "message": j["message"], "summary": summary, "href": href, "level": level})
        self._json({"running": run, "recent": recent,
                    "latest": recent[0] if recent else None})

    def _api_quality(self, conn, brand):
        gfcfg = config.load_settings().get("geoflow") or {}
        out = {}
        try:
            client = GeoFlowClient(gfcfg)
            for r in conn.execute(
                    "SELECT external_ref FROM drafts WHERE brand_id=? AND COALESCE(external_ref,'')<>'' "
                    "ORDER BY id DESC LIMIT 20", (brand["id"],)):
                aid = r["external_ref"]
                try:
                    out[str(aid)] = client.quality_of(aid)
                except Exception as exc:
                    out[str(aid)] = {"error": str(exc)[:80]}
        except Exception as exc:
            out = {"_error": str(exc)[:120]}
        self._json(out)

    def _api_palette(self, conn, brand):
        pages = [("工作台", "/"), ("问题库", "/prompts"), ("运行记录", "/batches"), ("概览", "/overview"),
                 ("缺口", "/gaps"), ("诊断", "/diagnosis"), ("草稿", "/drafts"), ("GEOFlow", "/geoflow"),
                 ("设置", "/settings")]
        items = [{"g": "页面", "n": n, "k": "打开", "href": L(p), "top": True} for n, p in pages]
        pend = conn.execute("SELECT COUNT(*) c FROM drafts WHERE brand_id=? AND status='pending'",
                            (brand["id"],)).fetchone()["c"]
        if pend:
            items.append({"g": "快捷", "n": f"审核下一篇待审草稿（还有 {pend} 篇）", "k": "草稿",
                          "href": L("/drafts/next"), "top": True})
        items.append({"g": "快捷", "n": "只看没提到你的问题", "k": "问题库", "href": L("/prompts", miss=1), "top": True})
        lb = conn.execute("SELECT id FROM batches WHERE brand_id=? ORDER BY id DESC LIMIT 1", (brand["id"],)).fetchone()
        if lb:
            items.append({"g": "快捷", "n": f"最近一批：批次 #{lb['id']}", "k": "运行记录",
                          "href": L(f"/batch/{lb['id']}"), "top": True})
        items.append({"g": "快捷", "n": "设置 · 模型和 Key", "k": "设置", "href": L("/settings"), "top": True})
        for r in _prompt_rows(conn, brand["id"]):
            items.append({"g": "问题", "n": r["text"], "k": render.INTENT_CN.get(r["intent"], r["intent"]),
                          "href": L(f"/runs/{r['run_id']}") if r.get("run_id") else L("/prompts", intent=r["intent"])})
        for d in conn.execute("SELECT id, title, status FROM drafts WHERE brand_id=? ORDER BY id DESC LIMIT 80",
                              (brand["id"],)):
            items.append({"g": "草稿", "n": d["title"] or f"草稿 #{d['id']}",
                          "k": render.DRAFT_CN.get(d["status"], (d["status"], ""))[0], "href": L(f"/drafts/{d['id']}")})
        for b in conn.execute("SELECT * FROM batches WHERE brand_id=? ORDER BY id DESC LIMIT 20", (brand["id"],)):
            items.append({"g": "批次", "n": f"批次 #{b['id']} · {render.ts_short(b['started_at'])} · "
                                         f"{b['mentioned_count']}/{b['prompt_count']} 提及",
                          "k": render.TRIGGER_CN.get(b["trigger"], b["trigger"]), "href": L(f"/batch/{b['id']}")})
        self._json({"items": items})

    def _geoflow(self, conn, brand, row, note, page):
        cfg = config.load_settings()
        drafts = [dict(x) for x in conn.execute(
            "SELECT * FROM drafts WHERE brand_id=? AND (status IN ('approved','pending') "
            "OR COALESCE(external_ref,'')<>'') ORDER BY (status='approved') DESC, id DESC LIMIT 40",
            (brand["id"],))]
        gaps = [g for g in analyze.stored_gaps(conn, brand["id"]) if g["dimension"] == "内容角度"][:10]
        d = analyze.compute(conn, row)
        audit = divergence.latest_audit(conn, brand["id"])
        counts = _draft_counts(conn, brand["id"])
        tasks = conn.execute("SELECT COUNT(*) c FROM gaps WHERE brand_id=? AND COALESCE(external_ref,'')<>''",
                             (brand["id"],)).fetchone()["c"]
        gf = cfg.get("geoflow") or {}
        board = {
            "competitors": len(brand["competitors"]),
            "prompts": conn.execute("SELECT COUNT(*) c FROM prompts WHERE brand_id=?", (brand["id"],)).fetchone()["c"],
            "sources": len(d.get("sources") or []), "tasks": tasks,
            "drafts_total": counts.get("all", 0), "pending": counts.get("pending", 0),
            "geoflow_ready": bool(gf.get("token") and gf.get("base_url")),
            "site": brand.get("site") or (audit or {}).get("url") or "",
            "metrics": {
                "rate": d.get("mention_rate") or 0, "pos": d.get("avg_position") or 0,
                "sentiment": d.get("sentiment") or {},
                "top_domain": (d.get("sources") or [{}])[0].get("domain", "—"),
                "bots": sum(1 for v in (audit or {}).get("bots", {}).values() if v),
                "bots_total": len((audit or {}).get("bots") or {}),
                "score": (audit or {}).get("score") or 0,
            },
        }
        page("GEOFlow 对接", render.geoflow_page(cfg, drafts, note, gaps, board, brand["key"]), "geoflow",
             crumbs=[("GEOFlow", None)])

    # -------------------------------------------------------------- POST
    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path.rstrip("/")
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length).decode("utf-8", "replace") if length else ""
        form = urllib.parse.parse_qs(raw, keep_blank_values=True)

        def f(name, default=""):
            return (form.get(name) or [default])[0].strip()

        if path == "/login":
            return self._login_post(f)
        if path == "/logout":
            self._auth_cookie = ""
            return self._go("/login")
        role = self._role()
        if role is None:
            return self._go("/login")
        if role == "guest" and path not in GUEST_POST_OK:
            self._flash("访客账号只能查看，不能执行操作", "warn")
            return self._go(_safe_next(f("next"), "/"))

        def fint(name, default, lo=1, hi=999):
            try:
                return max(lo, min(hi, int(f(name, str(default)) or default)))
            except ValueError:
                return default

        conn = db.connect()
        try:
            brand = _resolve_brand(conn, f("brand") or self._cookie("geo_brand"))
            if not brand and path != "/actions/brand":
                first = db.get_brand(conn, None)
                brand = db.brand_dict(first) if first else None
            key = brand["key"] if brand else ""
            if key:
                self._brand_cookie = key
            back = _safe_next(f("next"), "/")
            render.set_context(key, back, role=role, auth=AUTH["enabled"])
            return self._post(path, f, fint, form, conn, brand, key, back)
        finally:
            conn.close()

    def _post(self, path, f, fint, form, conn, brand, key, back):
        # ---------------- 主题（没有 JS 时走这里；有 JS 时前端直接改 cookie，不提交）
        if path == "/actions/theme":
            t = f("theme")
            if t in render.THEMES:
                self._theme_cookie = t
                self._flash(f"已切换到{render.THEMES[t]}主题", "ok")
            return self._go(back)

        # ---------------- 草稿：保存和审核是同一个提交，改了正文再点「通过」不会丢
        if path.startswith("/drafts/") and path.endswith("/review"):
            did = int(path.split("/")[-2])
            d = conn.execute("SELECT * FROM drafts WHERE id=?", (did,)).fetchone()
            if not d:
                self._flash("草稿不存在", "err")
                return self._go("/drafts")
            op = f("op") or {"approved": "approve", "archived": "archive", "pending": "reopen"}.get(f("status"), "save")
            if "body" in form or "title" in form:
                conn.execute("UPDATE drafts SET title=?, body=?, note=?, updated_at=? WHERE id=?",
                             (f("title")[:180] or d["title"], (form.get("body") or [d["body"]])[0],
                              f("note"), db.now(), did))
                conn.commit()
            note = f("note") if "note" in form else (d["note"] or "")
            title = (f("title") or d["title"] or "")[:16]
            if op == "save":
                self._flash("已保存", "ok")
                return self._go(f"/drafts/{did}")
            if op == "reopen":
                generate.review(conn, did, "pending", note)
                self._flash("已退回待审", "ok")
                return self._go(f"/drafts/{did}")
            status = "approved" if op in ("approve", "approve_next") else "archived"
            generate.review(conn, did, status, note)
            word = "已通过" if status == "approved" else "已归档"
            nxt = conn.execute("SELECT id FROM drafts WHERE brand_id=? AND status='pending' AND id>? ORDER BY id LIMIT 1",
                               (d["brand_id"], did)).fetchone() or \
                conn.execute("SELECT id FROM drafts WHERE brand_id=? AND status='pending' ORDER BY id LIMIT 1",
                             (d["brand_id"],)).fetchone()
            if op in ("approve_next", "archive") and nxt:
                self._flash(f"{word}「{title}…」，这是下一篇", "ok", L(f"/drafts/{did}"), "回看上一篇")
                return self._go(f"/drafts/{nxt['id']}")
            if status == "approved":
                self._flash(f"{word}「{title}…」，进入推送队列" + ("；待审的都审完了" if not nxt else ""), "ok",
                            L("/geoflow"), "去推送")
            else:
                self._flash(f"{word}「{title}…」", "ok")
            return self._go("/drafts?tab=pending" if not nxt else f"/drafts/{did}")

        if path == "/actions/draft/save":       # 旧表单兼容
            did = int(f("id") or 0)
            if did:
                conn.execute("UPDATE drafts SET title=?, body=?, updated_at=? WHERE id=?",
                             (f("title")[:180], (form.get("body") or [""])[0], db.now(), did))
                conn.commit()
            self._flash("已保存", "ok")
            return self._go(f"/drafts/{did}")

        if not brand and path != "/actions/brand":
            self._flash("还没有品牌，先在设置里添加一个", "warn")
            return self._go("/settings")

        # ---------------- 采集
        if path == "/actions/pipeline":
            scope = f("scope") or f("limit") or "all"
            rows = _prompt_rows(conn, brand["id"])
            if scope == "miss":
                ids = [r["id"] for r in rows if _is_miss(r)]
                if not ids:
                    self._flash("没有「最近一次没提到你」的问题", "warn")
                    return self._go(back)
                func, label = _job_pipeline(key, None, prompt_ids=ids), f"采集（{len(ids)} 条没提到你的问题）"
            elif scope.startswith("intent:"):
                it = scope.split(":", 1)[1]
                if it not in render.INTENT_CN:
                    self._flash("未知的问题类型", "warn")
                    return self._go(back)
                ids = [r["id"] for r in rows if r.get("active") and r.get("intent") == it]
                if not ids:
                    self._flash(f"「{render.INTENT_CN[it]}」没有启用的问题", "warn")
                    return self._go(back)
                func, label = (_job_pipeline(key, None, prompt_ids=ids),
                               f"采集（{render.INTENT_CN[it]} {len(ids)} 条）")
            elif scope.isdigit():
                func, label = _job_pipeline(key, int(scope)), f"采集（前 {int(scope)} 条）"
            else:
                n = sum(1 for r in rows if r.get("active"))
                func, label = _job_pipeline(key, None), f"采集（{n} 条启用的问题）"
            # 记住这次选的类型：带在跳转参数里，刷新后下拉框停在同一项
            keep = back + ("&" if "?" in back else "?") + "scope=" + urllib.parse.quote(scope)
            return self._start("pipeline", key, func, label, keep)

        if path == "/actions/run-prompt":
            pid = int(f("prompt_id") or 0)
            p = conn.execute("SELECT text FROM prompts WHERE id=? AND brand_id=?", (pid, brand["id"])).fetchone()
            if not p:
                self._flash("找不到这条问题", "err")
                return self._go(back)
            return self._start("pipeline", key, _job_run_prompt(key, pid), f"单条采集「{p['text'][:14]}…」", back)

        if path == "/actions/rerun":
            bid = int(f("batch_id") or 0)
            ids = [r["prompt_id"] for r in conn.execute(
                "SELECT DISTINCT prompt_id FROM runs WHERE batch_id=? AND brand_id=? AND status!='ok'",
                (bid, brand["id"]))]
            if not ids:
                self._flash("这一批没有出错的问题", "ok")
                return self._go(back)
            return self._start("pipeline", key, _job_pipeline(key, None, prompt_ids=ids),
                               f"重跑 {len(ids)} 条出错的问题", back)

        # ---------------- 问题库
        if path == "/actions/draft-question":
            pid = fint("prompt_id", 0, 0, 10**9)
            ch = f("channel") or "知乎"
            if not pid:
                self._flash("先挑一条问题", "warn")
                return self._go(back)
            return self._start("drafts", key, _job_draft_question(key, pid, ch),
                               f"按问题出稿（{ch}）", back)

        if path == "/actions/prompts-mine":
            n = fint("count", 10, 3, 30)
            return self._start("questions", key, _job_prompts_mine(key, n),
                               f"从真实搜索挖 {n} 条问题", back)

        if path == "/actions/prompts-dedupe":
            return self._start("prompts", key, _job_prompts(key, "dedupe"), "归档重复问题", back)
        if path == "/actions/prompt-bulk-delete":
            pids = [int(x) for x in (form.get("pid") or []) if str(x).isdigit()]
            if not pids:
                self._flash("没有选中任何问题", "warn")
                return self._go(back)
            marks = ",".join("?" * len(pids))
            n = conn.execute(f"SELECT COUNT(*) c FROM prompts WHERE brand_id=? AND id IN ({marks})",
                             [brand["id"], *pids]).fetchone()["c"]
            conn.execute(f"DELETE FROM mentions WHERE run_id IN "
                         f"(SELECT id FROM runs WHERE brand_id=? AND prompt_id IN ({marks}))",
                         [brand["id"], *pids])
            conn.execute(f"DELETE FROM runs WHERE brand_id=? AND prompt_id IN ({marks})",
                         [brand["id"], *pids])
            conn.execute(f"DELETE FROM prompts WHERE brand_id=? AND id IN ({marks})",
                         [brand["id"], *pids])
            conn.commit()
            self._flash(f"已删除 {n} 条问题及其采集记录", "ok")
            return self._go(back if back.startswith("/prompts") else "/prompts")

        if path == "/actions/prompt-delete":
            pid = int(f("prompt_id") or 0)
            p = conn.execute("SELECT text FROM prompts WHERE id=? AND brand_id=?", (pid, brand["id"])).fetchone()
            if p:
                conn.execute("DELETE FROM prompts WHERE id=?", (pid,))
                conn.commit()
                self._flash(f"已删除「{p['text'][:16]}…」及其采集记录", "ok")
            return self._go(back if back.startswith("/prompts") else "/prompts")

        if path == "/actions/prompt-toggle":
            pid = int(f("prompt_id") or 0)
            conn.execute("UPDATE prompts SET active = 1 - COALESCE(active,1), "
                         "archived_reason = CASE WHEN COALESCE(active,1)=1 THEN archived_reason ELSE '' END "
                         "WHERE id=? AND brand_id=?",
                         (pid, brand["id"]))
            conn.commit()
            r = conn.execute("SELECT active FROM prompts WHERE id=?", (pid,)).fetchone()
            if r:
                self._flash("已启用，下一轮会跑这条" if r["active"] else "已停用，下一轮不会跑这条", "ok")
            return self._go(back)

        if path == "/actions/prompt":
            text = f("text")
            intent = f("intent", "discovery")
            if intent not in render.INTENT_CN:
                intent = "discovery"
            if not text:
                self._flash("先写一条用户会问的问题", "warn")
                return self._go(back)
            pid = db.add_prompt(conn, brand["id"], text, intent, "zh", "manual")
            if not pid:
                self._flash("这条问题已经在问题库里了", "warn")
                return self._go(back)
            self._flash(f"已添加到{render.INTENT_CN[intent]}，下一轮会一起跑", "ok")
            return self._go(f"/prompts?fresh={pid}")

        if path == "/actions/questions":
            n = fint("count", 8, 1, 30)
            return self._start("questions", key, _job_questions(key, n), f"让 AI 生成 {n} 条问题",
                               back if back.startswith("/prompts") else "/prompts")

        # ---------------- 草稿 / 自检 / 推送
        if path == "/actions/topic-brief":
            one = f("angle")
            angles = [one] if one else None
            return self._start("topic", key, _job_topic_brief(key, angles),
                               "联网找选题线索", back)

        if path == "/actions/drafts":
            angle = f("angle")
            chosen = [c for c in form.get("channel") or [] if c.strip()]
            settings = config.load_settings()
            if angle and not chosen:
                g = conn.execute("SELECT target_channels FROM gaps WHERE brand_id=? AND angle=? LIMIT 1",
                                 (brand["id"], angle)).fetchone()
                conf = settings.get("channels") or []
                want = json.loads(g["target_channels"] or "[]") if g else []
                chosen = [c for c in want if c in conf] or conf[:1]
            if f("chsel") and not chosen and not angle:
                self._flash("至少选一个渠道", "warn")
                return self._go(back)
            top = 1 if angle else fint("top", 2, 1, 10)
            label = f"出草稿（{'、'.join(chosen) or '默认渠道'}）"
            return self._start("drafts", key, _job_drafts(key, top, chosen or None, angle or None), label, back)

        if path == "/actions/audit":
            url = f("url")
            if url and not re.match(r"^https?://", url):
                url = "https://" + url
            if url and not brand.get("site"):
                conn.execute("UPDATE brands SET site=? WHERE id=?", (url, brand["id"]))
                conn.commit()
            if not url and not brand.get("site"):
                self._flash("先填站点地址", "warn")
                return self._go(back)
            return self._start("audit", key, _job_audit(key, url or None), "站内自检", back)

        if path == "/actions/citations":
            lim = fint("limit", 10, 1, 200)
            return self._start("citations", key, _job_citations(key, lim), f"检测 AI 信源（{lim} 题）", back)

        if path == "/actions/llms":
            return self._start("llms", key, _job_llms(key), "生成 llms.txt 草稿", back)

        if path == "/actions/push":
            return self._start("push", key, _job_push(key, fint("limit", 5, 1, 20)), "推送到 GEOFlow", back)

        if path == "/actions/push-tasks":
            return self._start("push-tasks", key, _job_push_tasks(key, fint("top", 3, 1, 10)), "在 GEOFlow 建任务", back)

        # ---------------- 定时
        if path in ("/actions/schedule", "/actions/schedule-toggle"):
            sch = _schedule_status()
            op = f("op") or ("off" if sch["enabled"] else "on")
            if op == "on":
                upd = {"schedule.enabled": True}
                if f("every_hours"):
                    upd["schedule.every_hours"] = fint("every_hours", 24, 1, 24 * 14)
                if "sbrand" in form:
                    upd["schedule.brand"] = f("sbrand")
                if "full" in form:
                    upd["schedule.full"] = f("full") == "1"
                upd["schedule.next_at"] = ""
                _patch_settings(upd)
                _set_next()
                s2 = _schedule_status()
                self._flash(f"定时已开启：每 {int(float(s2['every_hours']))} 小时一次，下次 {render.ts_short(s2['next_at'])}", "ok")
            else:
                _patch_settings({"schedule.enabled": False, "schedule.next_at": ""})
                self._flash("定时已关闭", "ok")
            return self._go(back)

        if path == "/actions/schedule-every":   # 旧接口兼容
            if f("every_hours"):
                _patch_settings({"schedule.every_hours": fint("every_hours", 24, 1, 24 * 14)})
                _set_next()
            return self._go(back)

        # ---------------- 品牌
        if path == "/actions/brand":
            name = f("name")
            if not name:
                self._flash("品牌名不能为空", "warn")
                return self._go("/settings#sec-brand")
            edit = f("edit") == "1"
            bkey = f("key").lower()
            if edit:
                if not db.get_brand(conn, bkey):
                    self._flash("找不到这个品牌", "err")
                    return self._go("/settings#sec-brand")
            else:
                if bkey and not re.fullmatch(r"[a-z0-9][a-z0-9-]*", bkey):
                    self._flash("key 只能用小写字母、数字和横线", "warn")
                    return self._go("/settings#sec-brand")
                if not bkey:
                    bkey = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
                    if not re.search(r"[a-z]", bkey):
                        # 纯中文品牌名会退化成空或纯数字，加个短哈希保证唯一
                        bkey = "brand-" + hashlib.sha256(name.encode()).hexdigest()[:6]
                if db.get_brand(conn, bkey):
                    self._flash(f"key「{bkey}」已经被占用了，换一个", "warn")
                    return self._go("/settings#sec-brand")
            site = f("site")
            if site and not re.match(r"^https?://", site):
                site = "https://" + site
            db.upsert_brand(conn, bkey, name, _split_list(f("aliases")), _split_list(f("competitors")),
                            f("category"), site)
            if "site_note" in form:      # 身份声明：讲清自有官网、与其他同名品牌的关系
                conn.execute("UPDATE brands SET site_note=? WHERE key=?", (f("site_note").strip(), bkey))
                conn.commit()
            if edit:
                self._flash(f"已保存「{name}」", "ok")
            else:
                self._flash(f"已添加「{name}」", "ok", f"/?brand={urllib.parse.quote(bkey)}", "切换过去")
            return self._go("/settings#sec-brand")

        # ---------------- 设置
        if path == "/actions/settings":
            upd = {}
            for field in ("llm.provider", "llm.base_url", "llm.model", "search.provider"):
                if f(field):
                    upd[field] = f(field)
            for field in ("llm.api_key", "search.api_key", "geoflow.token"):   # 密钥：留空表示不改
                if f(field):
                    upd[field] = f(field)
            if "geoflow.base_url" in form:
                upd["geoflow.base_url"] = f("geoflow.base_url").rstrip("/")
            for field in ("geoflow.author_id", "geoflow.category_id", "geoflow.task.prompt_id",
                          "geoflow.task.title_library_id", "geoflow.task.ai_model_id"):
                if field in form:
                    upd[field] = _id_or_none(f(field))
            chans = None
            if "channels" in form:
                chans = _split_list(f("channels"))
                upd["channels"] = chans
            if f("draft_words"):
                nums = [int(x) for x in re.findall(r"\d+", f("draft_words"))[:2]]
                if len(nums) == 2:
                    upd["draft_words"] = sorted(nums)
            cw = dict(config.load_settings().get("channel_words") or {})
            changed = False
            for name in (chans if chans is not None else list(cw)):
                lo, hi = f(f"cw.{name}.lo"), f(f"cw.{name}.hi")
                if lo.isdigit() and hi.isdigit():
                    cw[name] = sorted([int(lo), int(hi)])
                    changed = True
            if changed:
                upd["channel_words"] = cw
            if upd:
                _patch_settings(upd)
            self._flash("设置已保存，即时生效", "ok")
            return self._go("/settings")

        if path == "/actions/llm-test":
            settings = config.load_settings()
            if (settings["llm"].get("provider") or "mock") == "mock":
                self._flash("现在用的是 mock，不会真的调用模型；要测试请先把 Provider 改成 openai 并保存", "warn")
                return self._go("/settings#sec-llm")
            t0 = time.time()
            try:
                llm = llm_mod.build(settings)
                out = llm.chat([{"role": "user", "content": "只回复两个字：收到"}], task="ping", ctx={},
                               temperature=0)
                self._flash(f"模型连接成功 · {time.time() - t0:.1f} 秒 · 回复「{str(out).strip()[:20]}」", "ok")
            except Exception as exc:
                self._flash(f"模型连接失败：{str(exc).splitlines()[0][:140] if str(exc) else type(exc).__name__}", "err")
            return self._go("/settings#sec-llm")

        if path == "/actions/search-test":
            settings = config.load_settings()
            if (settings["search"].get("provider") or "mock") == "mock":
                self._flash("现在用的是 mock 检索；要测试请先改成 tavily 或 ddg 并保存", "warn")
                return self._go("/settings#sec-search")
            t0 = time.time()
            try:
                from .providers import search as search_mod
                srch = search_mod.build(settings)
                res = srch.search(f"{brand['name']} {brand.get('category') or ''}".strip(),
                                  ctx={"brand": brand["name"], "competitors": brand["competitors"],
                                       "category": brand.get("category") or "", "intent": "discovery"})
                self._flash(f"检索连接成功 · {time.time() - t0:.1f} 秒 · 返回 {len(res or [])} 条结果", "ok")
            except Exception as exc:
                self._flash(f"检索失败：{str(exc).splitlines()[0][:140] if str(exc) else type(exc).__name__}", "err")
            return self._go("/settings#sec-search")

        if path == "/actions/geoflow-test":
            cfg = config.load_settings()
            try:
                client = GeoFlowClient(cfg.get("geoflow") or {})
                obj = client._request("GET", "/articles")
                note, kind = f"连接成功，远端可见 {obj.get('total', '若干')} 篇文章", "ok"
            except GeoFlowError as exc:
                note, kind = "连接失败：" + str(exc).splitlines()[0][:110], "err"
            except Exception as exc:
                note, kind = f"连接失败：{type(exc).__name__} {str(exc)[:90]}", "err"
            self._flash(note, kind)
            return self._go("/geoflow?note=" + urllib.parse.quote(note))

        self._send(404, "not found", "text/plain; charset=utf-8")


class _Server(ThreadingHTTPServer):
    # Windows 上 SO_REUSEADDR 允许两个进程绑同一端口，必须关掉
    allow_reuse_address = False
    daemon_threads = True


def _lan_ips() -> list[str]:
    ips = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))     # 不会真的发包，只是让系统选出对外网卡
        ips.append(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    try:
        for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
            if not ip.startswith("127.") and ip not in ips:
                ips.append(ip)
    except OSError:
        pass
    return ips


def serve(port: int = 8765, open_browser: bool = False, host: str = "127.0.0.1",
          password: str = "", guest_password: str = "") -> None:
    host = host or "127.0.0.1"
    public = host not in ("127.0.0.1", "localhost", "::1")
    if public and not (password or guest_password):
        password = gen_password()          # 对外开放时不允许裸奔：没给就自动生成
    pw = configure_auth(password, guest_password)
    db.init_db()
    # 进程重启后，之前没跑完的任务/批次标成中断，避免界面一直显示「运行中」
    conn = db.connect()
    conn.execute("UPDATE jobs SET status='error', message='服务重启，任务中断', "
                 "updated_at=? WHERE status='running'", (db.now(),))
    conn.execute("UPDATE batches SET status='error', note='服务重启，批次中断', "
                 "finished_at=? WHERE status='running'", (db.now(),))
    conn.commit()
    conn.close()
    url = f"http://127.0.0.1:{port}/"
    try:
        httpd = _Server((host, port), Handler)
    except OSError:
        print(f"× 端口 {port} 已被占用（工作台可能已经在跑）")
        print(f"  直接打开：{url}")
        if open_browser:
            import webbrowser
            webbrowser.open(url)
        return
    print(f"GEO 工作台已启动：{url}")
    if public:
        print("")
        print("  同事可以访问：")
        for ip in _lan_ips() or ["你的局域网 IP"]:
            print(f"    http://{ip}:{port}/")
        print("  （第一次启动 Windows 会弹防火墙提示，选「允许专用网络」）")
    if AUTH["enabled"]:
        print("")
        print(f"  管理密码（完整权限，只给自己用）：{pw['admin']}")
        print(f"  访客密码（只读，给同事）：      {pw['guest'] or '没设置；加 --guest-password 可以给同事一个只读密码'}")
        print("  登录 12 小时有效；重启服务后所有人都要重新登录。")
    print("")
    print("关闭这个窗口（或按 Ctrl+C）即停止。")
    threading.Thread(target=_scheduler_loop, daemon=True).start()
    if open_browser:
        import webbrowser
        webbrowser.open(f"http://127.0.0.1:{port}/login?otp={make_otp()}" if AUTH["enabled"] else url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。")
    finally:
        httpd.server_close()

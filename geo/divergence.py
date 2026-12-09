"""背离诊断：把「外部提及率」和「站内可被抓取度」放在同一张图上。

回答一个具体问题：不是内容不行，还是内容没被看到。

  y 轴 = 外部提及率   （本仓库自己采集的真实 AI 回答）
  x 轴 = 站内就绪度   （llms.txt / sitemap / robots / 结构化数据自检）

四个象限对应四种病因，动作完全不同——这是单看任何一个指标都给不出的结论。
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from . import analyze, db

THRESHOLD_X = 0.55   # 就绪度及格线
THRESHOLD_Y = 0.40   # 提及率及格线（品类差异大，可按需改）


def latest_audit(conn, brand_id: int) -> dict | None:
    row = conn.execute(
        "SELECT * FROM site_audits WHERE brand_id=? ORDER BY id DESC LIMIT 1",
        (brand_id,)).fetchone()
    if not row:
        return None
    d = dict(row)
    d["checks"] = json.loads(d.get("checks") or "[]")
    d["bots"] = json.loads(d.get("bots") or "{}")
    return d


def latest_external(conn, brand_id: int) -> dict | None:
    """取最新一天所有采样行的均值，而不是最后一行——单行会被个别关键词带偏。"""
    last = conn.execute(
        "SELECT * FROM external_metrics WHERE brand_id=? ORDER BY id DESC LIMIT 1",
        (brand_id,)).fetchone()
    if not last:
        return None
    date = last["date"] or ""
    if date:
        vals = [r["value"] for r in conn.execute(
            "SELECT value FROM external_metrics WHERE brand_id=? AND date=?",
            (brand_id, date))]
    else:
        vals = [last["value"]]
    vals = [float(v) for v in vals if v is not None]
    avg = sum(vals) / len(vals) if vals else float(last["value"])
    return {"source": last["source"], "metric": last["metric"],
            "value": avg, "date": date, "samples": len(vals)}


# ------------------------------------------------------------------ 判定

def _verdict(x: float, y: float) -> dict:
    hi_x, hi_y = x >= THRESHOLD_X, y >= THRESHOLD_Y
    if hi_x and hi_y:
        return {
            "key": "defend", "title": "双高：进入份额战",
            "detail": "基建到位，模型也在推荐你。现在的对手不是「没人知道你」，"
                      "而是「被推荐时排在竞品后面」。",
            "actions": [
                "把指标从提及率切到 Share of Model，盯位次和语境",
                "补「我们 vs 头部竞品」的对比页，抢对比型提问",
                "为每个核心场景做一页可被引用的数据页（带时间与口径）",
            ],
        }
    if hi_x and not hi_y:
        return {
            "key": "content", "title": "内容没被引用：叙事问题",
            "detail": "站点对 AI 是友好的（llms.txt / sitemap / 结构化数据都有），"
                      "但模型回答里仍然不提你——问题在内容形态和角度，不在分发。",
            "actions": [
                "换角度：写「适合谁 / 不适合谁」，而不是「我们有多好」",
                "补可比数据：真实数字、时间线、可复现步骤",
                "优先攻对比型与方法型提问，别只做品牌词",
            ],
        }
    if not hi_x and hi_y:
        return {
            "key": "distribution", "title": "曝光靠外部：站点没吃到",
            "detail": "模型提到你，但你的站内基建不达标——大概率是第三方内容和旧缓存"
                      "在起作用，这种曝光很脆弱，站点改版或模型重训就会掉。",
            "actions": [
                "补 llms.txt、sitemap、JSON-LD，让自有站成为可引用的第一信源",
                "把第三方平台的内容回流到自有站（加 canonical 指向原站）",
                "开放 AI 爬虫（GPTBot / ClaudeBot / PerplexityBot / Bytespider）",
            ],
        }
    return {
        "key": "cold", "title": "双低：先修地基",
        "detail": "既没被推荐，站点也不利于抓取。此时堆内容性价比最低，"
                  "先把「能被抓到」解决掉，否则写多少都是沉没成本。",
        "actions": [
            "先做 robots / sitemap / llms.txt 三件套",
            "用 4 类意图问题跑一轮基线，别急着量产内容",
            "选 2 个最容易赢的对比型问题打样，验证链路通了再放量",
        ],
    }


def diagnose(conn, brand_row) -> dict:
    brand = db.brand_dict(brand_row)
    d = analyze.compute(conn, brand_row)
    audit = latest_audit(conn, brand["id"])
    ext = latest_external(conn, brand["id"])

    y = d["mention_rate"]
    x = (audit["score"] / 100.0) if audit else None

    out = {
        "brand": brand,
        "mention_rate": y,
        "som": d["som"],
        "total_runs": d["total_runs"],
        "self_runs": d["self_runs"],
        "audit": audit,
        "external": ext,
        "x": x,
        "y": y,
        "verdict": None,
        "reconcile": None,
    }

    if x is not None and d["total_runs"]:
        out["verdict"] = _verdict(x, y)
    elif x is None and d["total_runs"]:
        out["verdict"] = {
            "key": "no_audit", "title": "缺少站内审计",
            "detail": "只有外部提及率，无法判断是内容问题还是收录问题。",
            "actions": ["先跑一次 python -m geo audit --brand " + brand["key"]],
        }

    # 与导入的外部数据对账：差异过大说明「口径」不同，不是谁对谁错
    if ext and d["total_runs"]:
        try:
            ev = float(ext["value"])
        except (TypeError, ValueError):
            ev = None
        if ev is not None:
            delta = ev - y
            out["reconcile"] = {
                "external_value": ev,
                "ours": y,
                "delta": delta,
                "aligned": abs(delta) <= 0.15,
                "note": (
                    "两边基本一致，可信度较高。"
                    if abs(delta) <= 0.15 else
                    f"差 {abs(delta) * 100:.0f} 个百分点。常见原因：关键词集不同、"
                    f"引擎不同（它采样的平台与你测的不同）、时间窗不同，"
                    f"或它统计的是「出现」而你统计的是「被推荐」。"
                    "先对齐这三个变量再比较，不要直接采信任何一方。"
                ),
            }
    return out


# ------------------------------------------------------------------ 导入

VALUE_KEYS = ["value", "rate", "mention_rate", "visibility", "share",
              "提及率", "可见度", "占比", "数值"]
DATE_KEYS = ["date", "day", "sampled_at", "日期", "采样时间"]
LABEL_KEYS = ["keyword", "prompt", "query", "label", "关键词", "问题"]


def _read_any(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8-sig")
    stripped = text.lstrip()
    if path.suffix.lower() == ".json" or stripped[:1] in "{[":
        obj = json.loads(text)
        rows = obj.get("metrics") if isinstance(obj, dict) else obj
        return [dict(r) for r in (rows or [])]
    return [dict(r) for r in csv.DictReader(io.StringIO(text))]


def _pick(row: dict, keys: list[str]):
    low = {(k or "").strip().lower(): v for k, v in row.items()}
    for k in keys:
        v = low.get(k.lower())
        if v not in (None, ""):
            return v
    return None


def _to_rate(raw) -> float | None:
    if raw is None:
        return None
    s = str(raw).strip().replace("%", "").replace("，", "").replace(",", "")
    try:
        v = float(s)
    except ValueError:
        return None
    if v > 1.0:            # 传进来是百分数
        v /= 100.0
    return max(0.0, min(1.0, v))


def import_metrics(conn, brand_row, path: str, source: str = "geoflow",
                   metric: str = "mention_rate", log=print) -> dict:
    p = Path(path)
    if not p.exists():
        raise RuntimeError(f"文件不存在：{p}")
    rows = _read_any(p)
    if not rows:
        raise RuntimeError("文件里没有数据行")

    stored = 0
    values: list[tuple[str, float]] = []
    for r in rows:
        rate = _to_rate(_pick(r, VALUE_KEYS))
        if rate is None:
            continue
        date = str(_pick(r, DATE_KEYS) or "")[:10]
        label = str(_pick(r, LABEL_KEYS) or "")[:120]
        conn.execute(
            "INSERT INTO external_metrics(brand_id,source,metric,value,label,date,created_at) "
            "VALUES(?,?,?,?,?,?,?)",
            (brand_row["id"], source, metric, rate, label, date, db.now()),
        )
        values.append((date, rate))
        stored += 1
    conn.commit()

    if not values:
        raise RuntimeError(
            "没识别出数值列。请确保文件有 value / rate / 提及率 这类表头，"
            "或最后一列是数字。")

    # 取最新一天的均值作为对外口径的代表值
    latest = max(d for d, _ in values)
    same_day = [v for d, v in values if d == latest]
    summary = sum(same_day) / len(same_day)
    log(f"· 导入 {stored} 条（来源 {source} / 指标 {metric}），"
        f"最新日期 {latest or '未知'} 均值 {summary:.0%}")
    return {"stored": stored, "value": summary, "date": latest,
            "source": source, "metric": metric}
"""选题环节联网：用豆包联网搜索看这个话题下大家在讨论什么，产出「选题线索」。

线索只进备注和缺口页，不写进正文——正文的事实仍以知识库为准。
"""
from __future__ import annotations

import json
import re
import time

from . import db
from .providers import doubao
from .providers import llm as llm_mod

SCHEMA = """
CREATE TABLE IF NOT EXISTS topic_briefs(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  brand_id INTEGER NOT NULL,
  angle TEXT NOT NULL,
  points TEXT DEFAULT '[]',
  sources TEXT DEFAULT '[]',
  created_at TEXT,
  UNIQUE(brand_id, angle)
);
"""


def ensure_table(conn):
    conn.executescript(SCHEMA)
    conn.commit()


def _prompt(angle: str, brand: str) -> str:
    return (
        f"选题调研。品牌：{brand}；内容角度：{angle}\n"
        "请联网看看这个话题下，用户和媒体最近都在讨论什么，回答控制在 400 字内。\n"
        "只要这几样：\n"
        "1. 大家最关心的 3-5 个具体问题（一句话一个）；\n"
        "2. 常被提到的争议点或误区；\n"
        "3. 出现频率高的场景（新房/精装/老人/预算档位等）。\n"
        "不要写解决方案，不要写品牌推荐，不要编造数据。"
    )


def _clean_points(lines: list[str]) -> list[str]:
    """把模型输出里的套话、Markdown 符号、小标题清理掉，只留有信息量的线索。"""
    out = []
    for raw in lines:
        t = raw.strip()
        # 去掉 markdown 记号、编号、列表符
        t = re.sub(r"^[#>*\-•·\d\.、\)\]]+\s*", "", t)
        t = t.replace("**", "").replace("__", "").strip()
        if len(t) < 6:
            continue
        # 丢套话：以"根据/来源/整理/以下是/综上/如上"开头的过渡句
        if re.match(r"^(根据|来源|整理|以下是|综上|如上|下面|以上|本(文|次)|截至)", t):
            continue
        # 丢弃以冒号结尾的小标题，如"最关心的5个具体问题:"
        if re.search(r"[:：]\s*$", t):
            continue
        if t not in out:
            out.append(t)
    return out[:8]


def fetch(conn, brand_id: int, angle: str, brand_name: str, settings: dict,
          log=print, force: bool = False, max_age_days: int = 7) -> dict | None:
    """取（或联网生成）某个角度的选题线索。有缓存且未过期就直接用。"""
    ensure_table(conn)
    row = conn.execute("SELECT * FROM topic_briefs WHERE brand_id=? AND angle=?",
                       (brand_id, angle)).fetchone()
    if row and not force:
        try:
            fresh = (time.time() - time.mktime(time.strptime(row["created_at"][:19], "%Y-%m-%dT%H:%M:%S"))
                     ) < max_age_days * 86400
        except Exception:
            fresh = False
        if fresh:
            return {"points": json.loads(row["points"] or "[]"),
                    "sources": json.loads(row["sources"] or "[]"),
                    "created_at": row["created_at"], "cached": True}

    cfg = ((settings.get("citations") or {}).get("platforms") or {}).get("qwen") or {}
    if not cfg.get("api_key"):
        llm = settings.get("llm") or {}
        if llm.get("api_key"):
            cfg = {"api_key": llm["api_key"], "model": llm.get("model") or "qwen-plus"}
    if not cfg.get("api_key"):
        log("  ! 没配通义 Key，选题线索跳过")
        return None
    try:
        from .providers import qwen_search
        res = qwen_search.ask(_prompt(angle, brand_name),
                              {**cfg, "brief": False, "max_output_tokens": 1000})
        answer, sources = res["answer"], res["sources"]
    except Exception as exc:
        log(f"  ! 选题线索获取失败：{str(exc)[:90]}")
        return None
    lines = [x.strip(" ·-—\t") for x in answer.splitlines() if x.strip()]
    points = _clean_points(lines)
    srcs = [{"title": s.get("title", ""), "url": s.get("url", "")} for s in sources[:8]]
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    conn.execute(
        "INSERT INTO topic_briefs(brand_id,angle,points,sources,created_at) VALUES(?,?,?,?,?) "
        "ON CONFLICT(brand_id,angle) DO UPDATE SET points=excluded.points, "
        "sources=excluded.sources, created_at=excluded.created_at",
        (brand_id, angle, json.dumps(points, ensure_ascii=False),
         json.dumps(srcs, ensure_ascii=False), now))
    conn.commit()
    log(f"  · 线索已更新（{len(points)} 条，{len(srcs)} 个来源）")
    return {"points": points, "sources": srcs, "created_at": now, "cached": False}


def get(conn, brand_id: int, angle: str) -> dict | None:
    ensure_table(conn)
    row = conn.execute("SELECT * FROM topic_briefs WHERE brand_id=? AND angle=?",
                       (brand_id, angle)).fetchone()
    if not row:
        return None
    return {"points": json.loads(row["points"] or "[]"),
            "sources": json.loads(row["sources"] or "[]"),
            "created_at": row["created_at"], "cached": True}


def all_briefs(conn, brand_id: int) -> dict:
    ensure_table(conn)
    return {r["angle"]: {"points": json.loads(r["points"] or "[]"),
                         "sources": json.loads(r["sources"] or "[]"),
                         "created_at": r["created_at"]}
            for r in conn.execute("SELECT * FROM topic_briefs WHERE brand_id=?", (brand_id,))}


def brief_lines(conn, brand_id: int, angle: str, limit: int = 4) -> str:
    b = get(conn, brand_id, angle)
    if not b or not b["points"]:
        return ""
    return "；".join(b["points"][:limit])
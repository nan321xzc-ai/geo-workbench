"""知识库：把品牌资料切成可检索的片段，给草稿生成提供事实依据。

不做向量检索（不引入 embedding 依赖），用「标题路径 + 中文二元组」做轻量匹配。
对 7 份几百 K 的 Markdown 足够好用，且完全可解释——每条命中都能指回原文小节。
"""

from __future__ import annotations

import re
from pathlib import Path

from . import db

HEAD = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
CJK = re.compile(r"[\u4e00-\u9fff]")
WORD = re.compile(r"[A-Za-z0-9_]{2,}")

MIN_CHUNK = 220      # 太短的段落并到前一段
MAX_CHUNK = 1400     # 太长的按段落拆


def _split_long(text: str, limit: int = MAX_CHUNK) -> list[str]:
    if len(text) <= limit:
        return [text]
    paras = [p for p in re.split(r"\n\s*\n", text) if p.strip()]
    out, buf = [], ""
    for p in paras:
        if len(buf) + len(p) + 2 <= limit:
            buf = (buf + "\n\n" + p).strip()
        else:
            if buf:
                out.append(buf)
            buf = p
    if buf:
        out.append(buf)
    return out


def parse_markdown(text: str) -> list[dict]:
    """按标题切分，保留「H1 > H2 > H3」路径。"""
    stack: list[tuple[int, str]] = []
    buf: list[str] = []
    raw: list[dict] = []

    def flush():
        body = "\n".join(buf).strip()
        if body:
            raw.append({"section": " > ".join(t for _, t in stack), "text": body})

    for line in text.splitlines():
        m = HEAD.match(line)
        if m:
            flush()
            buf = []
            level = len(m.group(1))
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, m.group(2).strip()))
        else:
            buf.append(line)
    flush()

    # 合并过短的小节
    merged: list[dict] = []
    for item in raw:
        if merged and len(item["text"]) < MIN_CHUNK:
            merged[-1]["text"] += "\n\n" + item["text"]
        else:
            merged.append(item)

    chunks: list[dict] = []
    for item in merged:
        for part in _split_long(item["text"]):
            chunks.append({"section": item["section"], "text": part})
    return chunks


def import_dir(conn, path: str, brand_id: int, log=print) -> dict:
    p = Path(path)
    if not p.exists():
        raise RuntimeError(f"目录不存在：{p}")
    files = sorted(p.glob("*.md"))
    if not files:
        raise RuntimeError(f"{p} 下没有 .md 文件")

    total = 0
    for f in files:
        text = f.read_text(encoding="utf-8-sig", errors="replace")
        chunks = parse_markdown(text)
        conn.execute("DELETE FROM kb_chunks WHERE brand_id=? AND doc=?", (brand_id, f.name))
        for c in chunks:
            conn.execute(
                "INSERT INTO kb_chunks(brand_id, doc, section, text, chars, created_at) "
                "VALUES(?,?,?,?,?,?)",
                (brand_id, f.name, c["section"][:300], c["text"], len(c["text"]), db.now()))
        conn.commit()
        total += len(chunks)
        log(f"  ✓ {f.name}：{len(chunks)} 段 / {len(text):,} 字")
    return {"files": len(files), "chunks": total}


# ------------------------------------------------------------------ 检索

def _terms(text: str) -> set[str]:
    t = text.lower()
    words = set(WORD.findall(t))
    cjk = "".join(ch if CJK.match(ch) else " " for ch in t)
    grams: set[str] = set()
    for seg in cjk.split():
        for i in range(len(seg) - 1):
            grams.add(seg[i:i + 2])
        if len(seg) == 1:
            grams.add(seg)
    return words | grams


def search(conn, query: str, k: int = 5, brand_id: int | None = None) -> list[dict]:
    q = _terms(query)
    if not q:
        return []
    sql = "SELECT id, doc, section, text, chars FROM kb_chunks"
    params: list = []
    if brand_id:
        sql += " WHERE brand_id=?"
        params.append(brand_id)
    rows = conn.execute(sql, params).fetchall()
    scored = []
    for r in rows:
        hay = (r["section"] + " " + r["text"]).lower()
        score = 0
        for term in q:
            c = hay.count(term)
            if c:
                score += min(c, 4)          # 词频封顶，避免长文刷分
        if score:
            # 按长度归一，长文不天然占优；标题命中加权
            title_hit = sum(1 for term in q if term in r["section"].lower())
            scored.append((score / (len(r["text"]) ** 0.5) + title_hit * 0.6, r))
    scored.sort(key=lambda x: -x[0])
    return [{"doc": r["doc"], "section": r["section"], "text": r["text"],
             "score": round(s, 3)} for s, r in scored[:k]]


def chunks_for(conn, query: str, k: int = 5, max_chars: int = 1200,
               brand_id: int | None = None) -> list[str]:
    """给提示词用的片段文本，带来源标注。"""
    out = []
    used = 0
    for hit in search(conn, query, k=k * 2, brand_id=brand_id):
        snippet = hit["text"][:max_chars]
        label = f"[{hit['doc'].replace('.md', '')} / {hit['section']}]"
        block = f"{label}\n{snippet}"
        if used + len(block) > 5200:
            break
        out.append(block)
        used += len(block)
        if len(out) >= k:
            break
    return out


def stats(conn, brand_id: int | None = None) -> dict:
    where, params = ("WHERE brand_id=?", [brand_id]) if brand_id else ("", [])
    row = conn.execute(f"SELECT COUNT(*) c, SUM(chars) s FROM kb_chunks {where}", params).fetchone()
    docs = conn.execute(
        f"SELECT doc, COUNT(*) c, SUM(chars) s FROM kb_chunks {where} GROUP BY doc ORDER BY doc",
        params
    ).fetchall()
    return {"chunks": row["c"] or 0, "chars": row["s"] or 0,
            "docs": [dict(d) for d in docs]}
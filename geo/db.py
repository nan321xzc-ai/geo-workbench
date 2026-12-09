"""SQLite 存储层。"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS brands (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  key TEXT UNIQUE NOT NULL,
  name TEXT NOT NULL,
  aliases TEXT NOT NULL DEFAULT '[]',
  competitors TEXT NOT NULL DEFAULT '[]',
  category TEXT DEFAULT '',
  site TEXT DEFAULT '',
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS prompts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  brand_id INTEGER NOT NULL REFERENCES brands(id) ON DELETE CASCADE,
  text TEXT NOT NULL,
  intent TEXT NOT NULL DEFAULT 'discovery',
  lang TEXT NOT NULL DEFAULT 'zh',
  source TEXT DEFAULT 'seed',
  active INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_prompt_unique ON prompts(brand_id, text);

CREATE TABLE IF NOT EXISTS runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  brand_id INTEGER NOT NULL REFERENCES brands(id) ON DELETE CASCADE,
  prompt_id INTEGER NOT NULL REFERENCES prompts(id) ON DELETE CASCADE,
  engine TEXT, search_provider TEXT, model TEXT,
  status TEXT DEFAULT 'ok', error TEXT DEFAULT '',
  question TEXT, query TEXT,
  sources TEXT DEFAULT '[]',
  answer TEXT DEFAULT '',
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_runs_brand ON runs(brand_id, created_at);

CREATE TABLE IF NOT EXISTS mentions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
  brand_id INTEGER NOT NULL,
  target TEXT NOT NULL,
  is_self INTEGER NOT NULL DEFAULT 0,
  mentioned INTEGER NOT NULL DEFAULT 1,
  mention_count INTEGER DEFAULT 1,
  first_position INTEGER,
  sentiment TEXT DEFAULT 'neutral',
  context TEXT DEFAULT '',
  labels TEXT DEFAULT '[]'
);
CREATE INDEX IF NOT EXISTS idx_mentions_run ON mentions(run_id);

CREATE TABLE IF NOT EXISTS gaps (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  brand_id INTEGER NOT NULL REFERENCES brands(id) ON DELETE CASCADE,
  dimension TEXT, angle TEXT, insight TEXT,
  evidence TEXT DEFAULT '[]',
  target_channels TEXT DEFAULT '[]',
  priority TEXT DEFAULT 'P1',
  external_ref TEXT DEFAULT '',
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS drafts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  brand_id INTEGER NOT NULL,
  gap_id INTEGER,
  angle TEXT DEFAULT '',
  channel TEXT, title TEXT, body TEXT,
  status TEXT DEFAULT 'pending',
  note TEXT DEFAULT '',
  created_at TEXT, updated_at TEXT
);

CREATE TABLE IF NOT EXISTS site_audits (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  brand_id INTEGER NOT NULL,
  url TEXT, score REAL, grade TEXT,
  checks TEXT DEFAULT '[]',
  bots TEXT DEFAULT '{}',
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_brand ON site_audits(brand_id, id);

CREATE TABLE IF NOT EXISTS external_metrics (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  brand_id INTEGER NOT NULL,
  source TEXT, metric TEXT, value REAL,
  label TEXT DEFAULT '', date TEXT DEFAULT '',
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS jobs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL,
  brand_key TEXT DEFAULT '',
  status TEXT DEFAULT 'running',
  progress REAL DEFAULT 0,
  message TEXT DEFAULT '',
  result TEXT DEFAULT '',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS batches (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  brand_id INTEGER NOT NULL,
  trigger TEXT DEFAULT 'manual',
  status TEXT DEFAULT 'running',
  prompt_count INTEGER DEFAULT 0,
  mentioned_count INTEGER DEFAULT 0,
  error_count INTEGER DEFAULT 0,
  duration_s REAL DEFAULT 0,
  note TEXT DEFAULT '',
  started_at TEXT NOT NULL,
  finished_at TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS analysis_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  brand_id INTEGER NOT NULL,
  batch_id INTEGER DEFAULT 0,
  mention_rate REAL DEFAULT 0,
  som REAL DEFAULT 0,
  top_topics TEXT DEFAULT '[]',
  competitor_labels TEXT DEFAULT '[]',
  angles TEXT DEFAULT '[]',
  raw TEXT DEFAULT '{}',
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS kb_chunks (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  brand_id INTEGER,
  doc TEXT NOT NULL,
  section TEXT DEFAULT '',
  text TEXT NOT NULL,
  chars INTEGER DEFAULT 0,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_kb_doc ON kb_chunks(doc);
CREATE INDEX IF NOT EXISTS idx_kb_brand ON kb_chunks(brand_id);
"""


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def connect(path: Path | str | None = None) -> sqlite3.Connection:
    p = Path(path or config.DB_PATH)
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db(fresh: bool = False) -> sqlite3.Connection:
    config.ensure_dirs()
    if fresh and Path(config.DB_PATH).exists():
        for suffix in ("", "-wal", "-shm"):
            f = Path(str(config.DB_PATH) + suffix)
            if f.exists():
                f.unlink()
    conn = connect()
    conn.executescript(SCHEMA)
    _migrate(conn)
    conn.commit()
    return conn


def _migrate(conn: sqlite3.Connection) -> None:
    """给老库补字段，避免升级时丢数据。"""
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(drafts)")}
    additions = [
        ("external_ref", "TEXT DEFAULT ''"),
        ("external_url", "TEXT DEFAULT ''"),
        ("pushed_at", "TEXT DEFAULT ''"),
        ("angle", "TEXT DEFAULT ''"),
    ]
    for name, ddl in additions:
        if name not in cols:
            conn.execute(f"ALTER TABLE drafts ADD COLUMN {name} {ddl}")

    bcols = {r["name"] for r in conn.execute("PRAGMA table_info(brands)")}
    if "site" not in bcols:
        conn.execute("ALTER TABLE brands ADD COLUMN site TEXT DEFAULT ''")
    # 品牌身份声明：用来在界面上和写稿时讲清「这个官网是我们的」，
    # 避免与同名/同集团的其他品牌混淆（例如同一集团的中国区与海外主体）。
    if "site_note" not in bcols:
        conn.execute("ALTER TABLE brands ADD COLUMN site_note TEXT DEFAULT ''")

    gcols = {r["name"] for r in conn.execute("PRAGMA table_info(gaps)")}
    if "external_ref" not in gcols:
        conn.execute("ALTER TABLE gaps ADD COLUMN external_ref TEXT DEFAULT ''")

    rcols = {r["name"] for r in conn.execute("PRAGMA table_info(runs)")}
    if "batch_id" not in rcols:
        conn.execute("ALTER TABLE runs ADD COLUMN batch_id INTEGER DEFAULT 0")

    pcols = {r["name"] for r in conn.execute("PRAGMA table_info(prompts)")}
    if "active" not in pcols:
        conn.execute("ALTER TABLE prompts ADD COLUMN active INTEGER NOT NULL DEFAULT 1")
    # 归档（重复判定并入别的题）单独标记，与「手动停用」区分开
    if "archived_reason" not in pcols:
        conn.execute("ALTER TABLE prompts ADD COLUMN archived_reason TEXT DEFAULT ''")
    if "archived_into" not in pcols:
        conn.execute("ALTER TABLE prompts ADD COLUMN archived_into INTEGER DEFAULT 0")

    # 知识库必须按品牌隔离：否则 A 品牌的资料会被拿去给 B 品牌做事实依据
    kcols = {r["name"] for r in conn.execute("PRAGMA table_info(kb_chunks)")}
    if "brand_id" not in kcols:
        conn.execute("ALTER TABLE kb_chunks ADD COLUMN brand_id INTEGER")
        first = conn.execute("SELECT id FROM brands ORDER BY id LIMIT 1").fetchone()
        if first:
            conn.execute("UPDATE kb_chunks SET brand_id=? WHERE brand_id IS NULL", (first["id"],))
        conn.execute("CREATE INDEX IF NOT EXISTS idx_kb_brand ON kb_chunks(brand_id)")

    # 同一 (品牌, 渠道, 角度) 的活动草稿只允许一条——防止并发生成出重复稿
    try:
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_draft_unique_active "
            "ON drafts(brand_id, channel, angle) "
            "WHERE status IN ('pending','approved','published')")
    except sqlite3.IntegrityError:
        pass

    # 状态词表统一：rejected → archived（对齐「全部/待审/已审/已发布/归档」）
    conn.execute("UPDATE drafts SET status='archived' WHERE status='rejected'")
    conn.commit()


# ---------------------------------------------------------------- 便捷写入

def upsert_brand(conn, key: str, name: str, aliases, competitors,
                 category="", site="") -> int:
    row = conn.execute("SELECT id FROM brands WHERE key=?", (key,)).fetchone()
    if row:
        conn.execute(
            "UPDATE brands SET name=?, aliases=?, competitors=?, category=?, site=? "
            "WHERE id=?",
            (name, json.dumps(aliases, ensure_ascii=False),
             json.dumps(competitors, ensure_ascii=False), category, site, row["id"]),
        )
        conn.commit()
        return row["id"]
    cur = conn.execute(
        "INSERT INTO brands(key,name,aliases,competitors,category,site,created_at) "
        "VALUES(?,?,?,?,?,?,?)",
        (key, name, json.dumps(aliases, ensure_ascii=False),
         json.dumps(competitors, ensure_ascii=False), category, site, now()),
    )
    conn.commit()
    return cur.lastrowid


def add_prompt(conn, brand_id: int, text: str, intent: str, lang: str, source="seed") -> int | None:
    text = text.strip()
    if not text:
        return None
    try:
        cur = conn.execute(
            "INSERT INTO prompts(brand_id,text,intent,lang,source,created_at) VALUES(?,?,?,?,?,?)",
            (brand_id, text, intent, lang, source, now()),
        )
        conn.commit()
        return cur.lastrowid
    except sqlite3.IntegrityError:
        return None


def get_brand(conn, key: str | None = None):
    if key:
        return conn.execute("SELECT * FROM brands WHERE key=?", (key,)).fetchone()
    return conn.execute("SELECT * FROM brands ORDER BY id LIMIT 1").fetchone()


def brand_dict(row) -> dict:
    d = dict(row)
    d["aliases"] = json.loads(d.get("aliases") or "[]")
    d["competitors"] = json.loads(d.get("competitors") or "[]")
    return d
"""后台任务：让网页上的按钮能跑长任务，而不必回到命令行。

一个极简线程池：
- 同一类任务同时只跑一个（避免重复采集把数据库写乱）
- 进度写进 jobs 表，前端轮询 /api/jobs 就能看到（任何页面都有顶部进度条）
- 任务失败把异常写进 message，不吞错
"""

from __future__ import annotations

import json
import threading

from . import db

_RUNNING: dict[str, int] = {}
_BRAND: dict[str, str] = {}
_LOCK = threading.Lock()


def _touch(conn, job_id: int, **fields) -> None:
    keys = list(fields)
    sets = ", ".join(f"{k}=?" for k in keys)
    conn.execute(f"UPDATE jobs SET {sets}, updated_at=? WHERE id=?",
                 (*[fields[k] for k in keys], db.now(), job_id))
    conn.commit()


def latest(conn, kind: str | None = None) -> dict | None:
    sql = "SELECT * FROM jobs"
    params: list = []
    if kind:
        sql += " WHERE kind=?"
        params.append(kind)
    sql += " ORDER BY id DESC LIMIT 1"
    row = conn.execute(sql, params).fetchone()
    return dict(row) if row else None


def recent(conn, limit: int = 8) -> list[dict]:
    return [dict(r) for r in conn.execute(
        "SELECT * FROM jobs ORDER BY id DESC LIMIT ?", (limit,))]


def is_running(kind: str) -> int | None:
    with _LOCK:
        return _RUNNING.get(kind)


def running() -> dict[str, tuple[int, str]]:
    """{kind: (job_id, brand_key)}：当前所有在跑的任务。"""
    with _LOCK:
        return {k: (v, _BRAND.get(k, "")) for k, v in _RUNNING.items()}


def running_brand(kind: str) -> str:
    with _LOCK:
        return _BRAND.get(kind, "") if kind in _RUNNING else ""


def start(kind: str, brand_key: str, func) -> int:
    """func(log) -> dict；log(msg, progress=None) 会实时写进 jobs.message / progress。

    同一类任务已在跑时，直接返回那个 job id，不再起第二个——
    两个并发跑同一批生成会把草稿写重复。调用方可以先用 is_running() 判断并提示用户。
    """
    with _LOCK:
        running_id = _RUNNING.get(kind)
    if running_id:
        return running_id

    conn = db.connect()
    cur = conn.execute(
        "INSERT INTO jobs(kind,brand_key,status,progress,message,result,"
        "created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
        (kind, brand_key, "running", 0.0, "准备中…", "", db.now(), db.now()),
    )
    job_id = cur.lastrowid
    conn.commit()
    conn.close()

    with _LOCK:
        _RUNNING[kind] = job_id
        _BRAND[kind] = brand_key

    def run():
        c = db.connect()
        try:
            def log(msg, progress=None):
                fields = {"message": str(msg)[:400]}
                if progress is not None:
                    fields["progress"] = max(0.0, min(0.99, float(progress)))
                _touch(c, job_id, **fields)

            result = func(log) or {}
            _touch(c, job_id, status="done", progress=1.0,
                   message="完成", result=json.dumps(result, ensure_ascii=False)[:3000])
        except Exception as exc:      # 任务失败也要留痕
            _touch(c, job_id, status="error",
                   message=f"{type(exc).__name__}: {exc}"[:400])
        finally:
            c.close()
            with _LOCK:
                _RUNNING.pop(kind, None)
                _BRAND.pop(kind, None)

    threading.Thread(target=run, daemon=True).start()
    return job_id

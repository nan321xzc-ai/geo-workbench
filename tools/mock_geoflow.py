"""最小的 GEOFlow API v1 假服务，用来在本地验证 bridge 的请求格式。

不需要真的装 PHP/Postgres/Laravel，就能确认：
  POST /api/v1/articles              建稿（校验 title/content，支持幂等键）
  GET  /api/v1/articles/{id}          读回
  POST /api/v1/articles/{id}/review   审核
  POST /api/v1/articles/{id}/publish  发布

用法：
  python tools/mock_geoflow.py --port 18080
  # 另开一个窗口：
  $env:GEOFLOW_TOKEN="test-token"
  python -m geo push --limit 2
"""

from __future__ import annotations

import argparse
import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ARTICLES: dict[int, dict] = {}
TASKS: dict[int, dict] = {}
TITLES: list[dict] = []
IDEMPOTENCY: dict[str, int] = {}
SEQ = [0]
TASK_SEQ = [0]

CATALOG = {
    "prompts": [{"id": 2, "name": "GEO 文章生成"}],
    "title_libraries": [{"id": 1, "name": "默认标题库"}],
    "ai_models": [{"id": 3, "name": "deepseek-chat"}],
    "knowledge_bases": [{"id": 4, "name": "品牌知识库"}],
    "authors": [{"id": 5, "name": "内容组"}],
}


class Handler(BaseHTTPRequestHandler):
    server_version = "MockGEOFlow/1.0"

    def log_message(self, fmt, *args):
        print(f"  [{self.command}] {self.path}")

    # ------------------------------------------------------------------
    def _json(self, code: int, obj: dict):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _ok(self, data):
        self._json(200, {"success": True, "data": data})

    def _fail(self, code: int, message: str, fields=None):
        self._json(code, {"success": False,
                          "error": {"code": code, "message": message,
                                    "field_errors": fields or {}}})

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return {}
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception:
            return {}

    def _auth_ok(self) -> bool:
        header = self.headers.get("Authorization") or ""
        return header.startswith("Bearer ") and len(header) > 8

    # ------------------------------------------------------------------
    def do_POST(self):
        if not self._auth_ok():
            return self._fail(401, "missing or invalid token")
        path = self.path.split("?")[0].rstrip("/")

        if path == "/api/v1/articles":
            payload = self._body()
            errors = {}
            if not (payload.get("title") or "").strip():
                errors["title"] = ["标题不能为空"]
            if not (payload.get("content") or "").strip():
                errors["content"] = ["正文不能为空"]
            if errors:
                return self._fail(422, "validation failed", errors)

            key = self.headers.get("X-Idempotency-Key")
            if key and key in IDEMPOTENCY:
                return self._ok(ARTICLES[IDEMPOTENCY[key]])

            SEQ[0] += 1
            article = {
                "id": SEQ[0],
                "title": payload["title"],
                "slug": payload.get("slug") or f"article-{SEQ[0]}",
                "status": payload.get("status") or "draft",
                "review_status": "pending",
                "excerpt": payload.get("excerpt") or "",
                "created_at": "2026-11-20T16:30:00+08:00",
            }
            ARTICLES[article["id"]] = article
            if key:
                IDEMPOTENCY[key] = article["id"]
            return self._ok(article)

        m = re.fullmatch(r"/api/v1/materials/title-libraries/(\d+)/items", path)
        if m:
            body = self._body()
            if not (body.get("title") or "").strip():
                return self._fail(422, "validation failed", {"title": ["不能为空"]})
            TITLES.append({"library_id": int(m.group(1)), "title": body["title"]})
            return self._ok({"id": len(TITLES), "title": body["title"]})

        if path == "/api/v1/tasks":
            payload = self._body()
            errors = {}
            for field in ("name", "title_library_id", "prompt_id", "ai_model_id"):
                if payload.get(field) in (None, ""):
                    errors[field] = ["必填"]
            if "need_review" not in payload:
                errors["need_review"] = ["必须显式指定是否人工审核"]
            if errors:
                return self._fail(422, "validation failed", errors)

            key = self.headers.get("X-Idempotency-Key")
            if key and key in IDEMPOTENCY:
                return self._ok(TASKS[IDEMPOTENCY[key]])

            TASK_SEQ[0] += 1
            task = {"id": TASK_SEQ[0], "status": payload.get("status", "paused"),
                    "name": payload["name"],
                    "need_review": payload["need_review"],
                    "title_library_id": payload["title_library_id"],
                    "prompt_id": payload["prompt_id"],
                    "ai_model_id": payload["ai_model_id"]}
            TASKS[task["id"]] = task
            if key:
                IDEMPOTENCY[key] = task["id"]
            return self._ok(task)

        m = re.fullmatch(r"/api/v1/articles/(\d+)/publish", path)
        if m:
            article = ARTICLES.get(int(m.group(1)))
            if not article:
                return self._fail(404, "article not found")
            article["status"] = "published"
            article["review_status"] = "approved"
            return self._ok(article)

        m = re.fullmatch(r"/api/v1/articles/(\d+)/review", path)
        if m:
            article = ARTICLES.get(int(m.group(1)))
            if not article:
                return self._fail(404, "article not found")
            article["review_status"] = self._body().get("status") or "approved"
            return self._ok(article)

        return self._fail(404, "unknown endpoint")

    def do_GET(self):
        if not self._auth_ok():
            return self._fail(401, "missing or invalid token")
        path = self.path.split("?")[0].rstrip("/")
        if path == "/api/v1/catalog":
            return self._ok(CATALOG)
        if path == "/api/v1/tasks":
            return self._ok({"items": list(TASKS.values()), "total": len(TASKS)})
        m = re.fullmatch(r"/api/v1/tasks/(\d+)", path)
        if m:
            t = TASKS.get(int(m.group(1)))
            return self._ok(t) if t else self._fail(404, "task not found")
        if path == "/api/v1/articles":
            return self._ok({"items": list(ARTICLES.values()), "total": len(ARTICLES)})
        m = re.fullmatch(r"/api/v1/articles/(\d+)", path)
        if m:
            article = ARTICLES.get(int(m.group(1)))
            return self._ok(article) if article else self._fail(404, "article not found")
        return self._fail(404, "unknown endpoint")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=18080)
    args = ap.parse_args()
    httpd = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"Mock GEOFlow 已启动：http://127.0.0.1:{args.port}（Ctrl+C 停止）")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。")
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
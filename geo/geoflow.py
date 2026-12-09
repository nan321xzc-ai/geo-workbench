"""GEOFlow API v1 客户端。

只走 HTTP，不引入对方的 PHP 代码，属于松散耦接：
- 上游（本仓库）：监测 AI 回答、找缺口、出草稿
- 下游（GEOFlow）：知识库 → 文章 → AI 质检 → 人工审核 → 发布到自有站点

用到的端点（见 GEOFlow routes/api.php）：
  POST /api/v1/articles                    创建文章（status=draft）
  GET  /api/v1/articles/{id}               读回状态
  POST /api/v1/articles/{id}/publish        发布
所有写操作可带 X-Idempotency-Key，重复调用不会重复建稿。
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request


class GeoFlowError(RuntimeError):
    pass


class Client:
    def __init__(self, cfg: dict):
        self.base = (cfg.get("base_url") or "").rstrip("/")
        self.token = cfg.get("token") or ""
        self.timeout = int(cfg.get("timeout") or 30)
        if not self.base:
            raise GeoFlowError("未配置 geoflow.base_url，例如 http://localhost:18080")
        if not self.token:
            raise GeoFlowError(
                "未配置 geoflow.token。两种方式：\n"
                "  1) config/settings.json 里填 geoflow.token\n"
                "  2) 环境变量 GEOFLOW_TOKEN（推荐）\n"
                "Token 来自 GEOFlow 后台：API Token，需要 articles:write（发布还需 articles:publish）"
            )

    # ---------------------------------------------------------------- 底层
    def _request(self, method: str, path: str, payload=None, idempotency_key=None):
        url = f"{self.base}/api/v1{path}"
        headers = {
            "Accept": "application/json",
            "Authorization": f"Bearer {self.token}",
        }
        data = None
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if idempotency_key:
            headers["X-Idempotency-Key"] = idempotency_key

        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                body = resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:800]
            hint = {
                401: "Token 无效或过期",
                403: "Token 缺少 scope（articles:write / articles:publish）",
                409: "幂等冲突或正在处理，先读回资源状态",
                422: "字段校验失败，看 field_errors",
                423: "资源被锁定，检查工作流状态",
                429: "被限流，按 retry_after 等待",
            }.get(exc.code, "")
            raise GeoFlowError(f"HTTP {exc.code} {hint}\n{detail}") from exc
        except Exception as exc:
            raise GeoFlowError(f"请求失败 @ {url}：{exc}") from exc

        try:
            obj = json.loads(body)
        except json.JSONDecodeError:
            raise GeoFlowError(f"返回不是 JSON（可能地址填成了后台路径）：{body[:200]}")

        if isinstance(obj, dict):
            if obj.get("success") is False:
                raise GeoFlowError(str(obj.get("error") or obj)[:500])
            return obj.get("data", obj)
        return obj

    # ---------------------------------------------------------------- 业务
    def create_article(self, payload: dict, idempotency_key: str | None = None) -> dict:
        return self._request("POST", "/articles", payload, idempotency_key)

    def get_article(self, article_id) -> dict:
        return self._request("GET", f"/articles/{article_id}")

    def publish_article(self, article_id, idempotency_key: str | None = None) -> dict:
        return self._request("POST", f"/articles/{article_id}/publish",
                             {}, idempotency_key)

    def review_article(self, article_id, status: str = "approved",
                       note: str = "", idempotency_key: str | None = None) -> dict:
        return self._request("POST", f"/articles/{article_id}/review",
                             {"status": status, "note": note}, idempotency_key)

    # ---------------------------------------------------------------- 质检
    def quality_of(self, article_id) -> dict:
        """返回 {status, score, decision, coverage, error}

        注意：_request 已经剥掉外层 {"data": ...}，这里拿到的是文章对象本身。
        """
        a = self.get_article(article_id) or {}
        q = a.get("ai_quality") or {}
        return {"status": q.get("status"), "score": q.get("score"),
                "decision": q.get("decision"),
                "coverage": q.get("knowledge_coverage"),
                "error": q.get("error_code")}

    def request_quality(self, article_id) -> bool:
        """给某篇文章排队一次 AI 质检；GEOFlow 要求带上配置版本号。"""
        a = self.get_article(article_id) or {}
        cv = (a.get("ai_quality") or {}).get("config_version")
        self._request("POST", f"/articles/{article_id}/ai-quality/recheck",
                      {"config_version": cv})
        return True

    # ---------------------------------------------------------------- 任务
    def get_catalog(self) -> dict:
        """下拉元数据：模型、提示词、标题库、关键词库、知识库、作者、分类。"""
        return self._request("GET", "/catalog")

    def create_task(self, payload: dict, idempotency_key: str | None = None) -> dict:
        return self._request("POST", "/tasks", payload, idempotency_key)

    def get_task(self, task_id) -> dict:
        return self._request("GET", f"/tasks/{task_id}")

    def add_title(self, title_library_id, title: str,
                  idempotency_key: str | None = None) -> dict:
        """往标题库里塞一条，让「角度」真正进入 GEOFlow 的生成流程。"""
        return self._request(
            "POST", f"/materials/title-libraries/{title_library_id}/items",
            {"title": title}, idempotency_key)


def pick_ids(catalog: dict, overrides: dict | None = None) -> dict:
    """从 catalog 里挑默认值；settings 里显式指定的优先。

    真实 catalog 的键名可能有出入，这里按常见别名逐个试，
    找不到就返回 None，由调用方报清楚的错，而不是瞎猜一个 ID。
    """
    overrides = overrides or {}

    def items(*keys):
        for k in keys:
            v = catalog.get(k)
            if isinstance(v, list) and v:
                return v
        nested = catalog.get("data")
        if isinstance(nested, dict):
            for k in keys:
                v = nested.get(k)
                if isinstance(v, list) and v:
                    return v
        return []

    def first_id(*keys):
        for it in items(*keys):
            if isinstance(it, dict) and it.get("id") is not None:
                return it["id"]
        return None

    return {
        "prompt_id": overrides.get("prompt_id") or first_id("prompts"),
        "title_library_id": overrides.get("title_library_id")
        or first_id("title_libraries", "titleLibraries", "titles"),
        "ai_model_id": overrides.get("ai_model_id")
        or first_id("ai_models", "models", "aiModels"),
        "knowledge_base_ids": overrides.get("knowledge_base_ids")
        or [x.get("id") for x in items("knowledge_bases", "knowledgeBases")
            if isinstance(x, dict) and x.get("id") is not None][:5] or [],
        "need_review": 1 if overrides.get("need_review", 1) else 0,
    }
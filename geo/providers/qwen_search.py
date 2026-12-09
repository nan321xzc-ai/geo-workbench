"""通义（DashScope）联网搜索采集：流式 + agent 搜索策略，能拿到真实网页引用。

关键点（踩过的坑）：
- 非流式调用时，``search_options.search_strategy='agent'`` 会报
  "Non-streaming mode does not support agent strategy"，且 turbo 策略虽然计入
  usage.plugins.search，却始终返回空的 search_results。
- 必须用 SSE 流式（请求头 X-DashScope-SSE: enable + incremental_output），
  search_info.search_results 才会在流里出现。
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request

URL = "https://dashscope.aliyuncs.com/api/v1/services/aigc/text-generation/generation"
BRIEF = ("请先联网检索再回答，回答控制在 400 字以内：先给结论，再列 2-4 个要点，"
         "不要复述搜索过程，不要编造数据。\n\n")


class QwenSearchError(RuntimeError):
    pass


def ask(question: str, cfg: dict, timeout: int = 180) -> dict:
    """返回 {answer, sources, usage}；sources 是真实网页引用。"""
    key = (cfg or {}).get("api_key") or ""
    if not key:
        raise QwenSearchError("未配置通义 Key（settings.json → llm.api_key）")
    model = (cfg or {}).get("model") or "qwen-plus"
    brief = (cfg or {}).get("brief", True)
    payload = {
        "model": model,
        "input": {"messages": [{"role": "user",
                                "content": (BRIEF if brief else "") + question}]},
        "parameters": {
            "enable_search": True,
            "result_format": "message",
            "incremental_output": True,
            "max_tokens": int((cfg or {}).get("max_output_tokens") or 800),
            "search_options": {"enable_source": True, "forced_search": True,
                               "search_strategy": "agent"},
        },
    }
    req = urllib.request.Request(
        URL, data=json.dumps(payload, ensure_ascii=False).encode(), method="POST",
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + key,
                 "X-DashScope-SSE": "enable"})
    answer, hits, usage = "", [], {}
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            for raw in resp:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:"):
                    continue
                body = line[5:].strip()
                if not body or body == "[DONE]":
                    continue
                try:
                    obj = json.loads(body)
                except Exception:
                    continue
                if obj.get("code"):                     # 流内报错
                    raise QwenSearchError(f"{obj.get('code')}: {obj.get('message')}")
                out = obj.get("output") or {}
                si = out.get("search_info") or {}
                if si.get("search_results"):
                    hits = si["search_results"]
                if obj.get("usage"):
                    usage = obj["usage"]
                answer += ((out.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        raise QwenSearchError(f"通义 HTTP {exc.code}: {detail}") from exc
    except QwenSearchError:
        raise
    except Exception as exc:
        raise QwenSearchError(f"通义请求失败：{exc}") from exc

    sources, seen = [], set()
    for s in hits:
        u = (s.get("url") or "").strip()
        if u and u not in seen:
            seen.add(u)
            sources.append({"title": s.get("title") or "", "url": u,
                            "content": (s.get("content") or s.get("title") or "")[:400]})
    return {"answer": answer.strip(), "sources": sources, "usage": usage}
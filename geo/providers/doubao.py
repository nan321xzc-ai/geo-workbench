"""豆包（火山方舟）联网搜索：直接拿它带引用的回答，作为一次采集结果。

和「工作台自己搜 + 喂给通义」相比，这种方式更接近用户在 AI 里真正看到的东西：
回答是模型自己联网后给出的，引用链接也是它真正采纳的来源。
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request


class DoubaoError(RuntimeError):
    pass


BRIEF = ("请直接回答，400 字以内，先给结论再列 2-4 个要点，不要长篇铺陈，不要重复搜索过程。\n\n")


def ask(question: str, cfg: dict, timeout: int = 180) -> dict:
    """返回 {answer, sources:[{title,url,content}], usage}。cfg 需要 api_key，可选 model。

    豆包会先做多轮联网检索再作答，思考过程也占输出额度；额度不够时会出现
    status=incomplete 且没有正文。这里自动提高额度重试一次。
    为了省 token，默认只做 1 轮关键词搜索、回答控制在 400 字内。
    """
    brief = (cfg or {}).get("brief", True)
    q = (BRIEF + question) if brief else question
    first = _once(q, cfg, timeout, int((cfg or {}).get("max_output_tokens") or 1200))
    if first["answer"].strip():
        return first
    again = _once(q, cfg, timeout, 2400)
    if again["answer"].strip():
        return again
    raise DoubaoError("豆包返回空回答（检索后没有生成正文，可稍后重试或换模型）")


def _once(question: str, cfg: dict, timeout: int, max_tokens: int) -> dict:
    key = (cfg or {}).get("api_key") or ""
    if not key:
        raise DoubaoError("未配置豆包 Key（settings.json → citations.platforms.doubao.api_key）")
    payload = {
        "model": (cfg or {}).get("model") or "doubao-seed-2-1-lite-260915",
        "input": [{"role": "user", "content": question}],
        "tools": [{"type": "web_search",
                   "max_keyword": int((cfg or {}).get("max_keyword") or 1)}],
        # 强制先联网检索：不指定时模型有时会跳过搜索直接用记忆作答
        "tool_choice": {"type": "web_search"},
        "max_output_tokens": max_tokens,
    }
    req = urllib.request.Request(
        "https://ark.cn-beijing.volces.com/api/v3/responses",
        data=json.dumps(payload, ensure_ascii=False).encode(), method="POST",
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + key})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            obj = json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        if exc.code == 403 and "AccountOverdue" in detail:
            raise DoubaoError("豆包账号欠费：免费额度已用完且未开通按量付费，"
                              "请到火山方舟控制台充值或开通付费后再跑") from exc
        if exc.code == 429:
            raise DoubaoError("豆包调用太频繁被限流，等一分钟再跑") from exc
        raise DoubaoError(f"豆包 HTTP {exc.code}: {detail}") from exc
    except Exception as exc:
        raise DoubaoError(f"豆包请求失败：{exc}") from exc

    answer, sources, seen = "", [], set()
    for item in obj.get("output") or []:
        if item.get("type") not in (None, "message"):
            continue                      # 跳过 reasoning / web_search_call
        for c in item.get("content") or []:
            if c.get("type") not in (None, "output_text", "text"):
                continue
            answer += c.get("text") or ""
            for a in c.get("annotations") or []:
                u = (a.get("url") or "").strip()
                if u and u not in seen:
                    seen.add(u)
                    sources.append({"title": a.get("title") or "", "url": u,
                                    "content": a.get("title") or ""})
    return {"answer": answer.strip(), "sources": sources, "usage": obj.get("usage") or {}}
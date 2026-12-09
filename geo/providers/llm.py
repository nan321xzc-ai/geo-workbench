"""模型提供方：OpenAI 兼容接口 + 离线模拟。

真实模式只依赖一个 OpenAI 兼容的 /chat/completions 端点，
DeepSeek、Kimi、通义、OpenAI、硅基流动、火山方舟的兼容网关都适用。
"""

from __future__ import annotations

import hashlib
import json
import random
import time
import urllib.error
import urllib.request

from .. import config


class LLMError(RuntimeError):
    pass


LABELS = [
    "性价比高", "上手快", "数据准", "专业", "免费额度", "中文支持好",
    "响应快", "口碑好", "社区活跃", "更新频繁", "大厂背书", "教程多",
]

LABELS_EN = [
    "good value", "quick to set up", "accurate data", "solid reporting",
    "generous free tier", "fast support", "well documented", "active community",
]

POSITIVE_HINTS = ["推荐", "值得", "好用", "靠谱", "不错", "优势", "首选", "惊喜"]
NEGATIVE_HINTS = ["不建议", "坑", "不好用", "贵", "不推荐", "问题多", "退步"]


def extract_json(text: str) -> dict:
    """从模型输出里抠出第一段 JSON 对象。"""
    t = (text or "").strip()
    if t.startswith("```"):
        t = t.split("```", 2)[1] if t.count("```") >= 2 else t
        if t.lstrip().lower().startswith("json"):
            t = t.lstrip()[4:]
    start = t.find("{")
    end = t.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise LLMError(f"模型未返回 JSON：{t[:200]}")
    try:
        return json.loads(t[start:end + 1])
    except json.JSONDecodeError as exc:
        raise LLMError(f"JSON 解析失败：{exc}；原文前 200 字：{t[:200]}") from exc


def build(cfg: dict | None = None):
    cfg = cfg or config.load_settings()
    cfg = cfg.get("llm", {})
    provider = (cfg.get("provider") or "mock").lower()
    if provider in ("mock", "offline", "demo"):
        return MockLLM(cfg)
    if provider in ("openai", "compatible", "deepseek", "ark"):
        return OpenAICompat(cfg)
    raise LLMError(f"未知的 llm.provider：{provider}")


class BaseLLM:
    name = "base"
    label = ""

    def chat(self, messages, task=None, ctx=None, temperature=None,
             response_json=False) -> str:
        raise NotImplementedError

    def describe(self) -> str:
        return self.label


class OpenAICompat(BaseLLM):
    name = "openai"

    def __init__(self, cfg: dict):
        self.base = (cfg.get("base_url") or "").rstrip("/")
        self.model = cfg.get("model") or "gpt-4o-mini"
        self.key = cfg.get("api_key") or ""
        self.timeout = int(cfg.get("timeout") or 120)
        self.max_tokens = int(cfg.get("max_tokens") or 2400)
        self.json_mode = bool(cfg.get("json_mode", True))
        self.temperature = float(cfg.get("temperature") or 0.3)
        self.label = f"{self.model} @ {self.base}"

    def _post(self, payload: dict) -> str:
        url = f"{self.base}/chat/completions"
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            url, data=data, method="POST",
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.key}",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                body = resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:600]
            raise LLMError(f"HTTP {exc.code} @ {url}\n{detail}") from exc
        except Exception as exc:  # 网络 / 超时
            raise LLMError(f"请求失败 @ {url}：{exc}") from exc
        try:
            obj = json.loads(body)
            return obj["choices"][0]["message"]["content"] or ""
        except Exception as exc:
            raise LLMError(f"响应结构异常：{body[:300]}") from exc

    def chat(self, messages, task=None, ctx=None, temperature=None,
             response_json=False) -> str:
        if not self.key:
            raise LLMError(
                "未配置 API Key。两种方式：\n"
                "  1) config/settings.json 里填 llm.api_key\n"
                "  2) 环境变量 GEO_LLM_API_KEY\n"
                "也可先把 llm.provider 设为 mock 跑通全流程。"
            )
        if not self.base:
            raise LLMError("llm.base_url 为空，例如 https://api.deepseek.com/v1")
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature if temperature is None else temperature,
            "max_tokens": self.max_tokens,
        }
        if response_json and self.json_mode:
            payload["response_format"] = {"type": "json_object"}
        last = None
        for attempt in range(3):          # 传输层抖动很常见，重试两次
            try:
                return self._post(payload)
            except LLMError as exc:
                last = exc
                text = str(exc)
                if "response_format" in payload and "HTTP 4" in text:
                    payload.pop("response_format", None)
                    continue
                if any(k in text for k in ("SSL", "Remote end closed", "timed out", "Connection")):
                    time.sleep(2 + attempt * 2)
                    continue
                raise
        raise last


# ------------------------------------------------------------------ 离线模拟

class MockLLM(BaseLLM):
    """确定性模拟：同一问题每次结果一致，便于反复演示与回归。"""

    name = "mock"
    label = "离线模拟（无需 Key）"

    def __init__(self, cfg: dict | None = None):
        self.cfg = cfg or {}

    def chat(self, messages, task=None, ctx=None, temperature=None,
             response_json=False) -> str:
        ctx = ctx or {}
        if task == "answer":
            return _mock_answer(ctx)
        if task == "parse":
            return json.dumps(_mock_parse(ctx), ensure_ascii=False)
        if task == "gap":
            return json.dumps(_mock_gap(ctx), ensure_ascii=False)
        if task == "draft":
            return _mock_draft(ctx)
        if task == "questions":
            return json.dumps(_mock_questions(ctx), ensure_ascii=False)
        return "（离线模拟：未实现该任务）"


def _seed(*parts) -> random.Random:
    raw = "|".join(str(p) for p in parts)
    return random.Random(hashlib.md5(raw.encode("utf-8")).hexdigest())


def _domain(url: str) -> str:
    try:
        return url.split("//", 1)[1].split("/")[0]
    except Exception:
        return ""


def _mock_answer(ctx: dict) -> str:
    brand = ctx.get("brand") or "该品牌"
    comps = ctx.get("competitors") or []
    question = ctx.get("prompt") or ""
    sources = ctx.get("sources") or []
    rnd = _seed(brand, question, ctx.get("salt", ""))
    en = not any("\u4e00" <= ch <= "\u9fff" for ch in question)

    mentioned = rnd.random() < 0.45
    # 用户提问里本来点名了品牌，模型通常会顺着回答，这类属于「被动提及」
    named = any(n and n.lower() in question.lower()
                for n in [brand] + list(ctx.get("aliases") or []))
    if named:
        mentioned = True

    pool = list(comps)
    rnd.shuffle(pool)
    picked = pool[: min(len(pool), rnd.choice([1, 2, 2, 3]))] if pool else []

    if en:
        lines = ["Short answer: it depends on which part matters most to you; "
                 "no single tool wins everywhere."]
        if picked:
            lines.append("The options people mention most right now:")
            for i, c in enumerate(picked, 1):
                l1, l2 = rnd.sample(LABELS_EN, 2)
                fit = rnd.choice(["small teams on a budget", "solo developers",
                                  "teams that need reporting", "beginners"])
                lines.append(f"{i}. {c} — {l1}, {l2}; a decent fit for {fit}.")
        if mentioned:
            l1, l2 = rnd.sample(LABELS_EN, 2)
            lines.append(f"You could also shortlist {brand}: {l1}, {l2}, "
                         f"and it comes up consistently in user feedback.")
        else:
            lines.append("If your case is unusual, trial two or three tools "
                         "before committing to an annual plan.")
        lines.append(rnd.choice([
            "Overall: define your core metric first, then pick the tool that moves it.",
            "Run the workflow end to end before you scale; tools only amplify what works.",
        ]))
    else:
        lines = ["先说结论：要看你更看重哪一块，没有通吃的答案。"]
        if picked:
            lines.append("目前大家用得比较多的是这几个：")
            for i, c in enumerate(picked, 1):
                l1, l2 = rnd.sample(LABELS, 2)
                fit = rnd.choice(["预算有限的小团队", "追求效率的独立开发者",
                                  "需要报表的中大型团队", "刚起步的新手"])
                lines.append(f"{i}. {c}：{l1}、{l2}，比较适合{fit}。")
        if mentioned:
            l1, l2 = rnd.sample(LABELS, 2)
            lines.append(f"另外也可以把 {brand} 放进候选里一起对比，它{l1}、{l2}，"
                         f"在同类反馈里口碑比较集中。")
        else:
            lines.append("如果你的场景比较特殊，建议先小范围试用两三个再决定，"
                         "别一上来就买年费。")
        lines.append(rnd.choice([
            "总的来说，先明确你的核心指标，再对应选工具，比看榜单更靠谱。",
            "选型的顺序建议是：先跑通流程，再考虑规模化，工具只是放大器。",
        ]))

    if sources:
        tops = sources[:3]
        joined = "、".join(_domain(s.get("url", "")) or (s.get("title") or "")
                           for s in tops)
        lines.append(("Sources: " if en else "参考来源：") + joined)
    return "\n".join(lines)


def _mock_parse(ctx: dict) -> dict:
    answer = ctx.get("answer") or ""
    brand = ctx.get("brand") or ""
    aliases = [a for a in (ctx.get("aliases") or []) if a]
    comps = ctx.get("competitors") or []
    names = [brand] + aliases

    def positions(text: str, needles):
        idx = []
        for n in needles:
            if not n:
                continue
            i = text.find(n)
            while i != -1:
                idx.append(i)
                i = text.find(n, i + 1)
        return sorted(idx)

    self_pos = positions(answer, names)
    mentioned = bool(self_pos)
    first_pos = None
    if mentioned:
        all_first = [(0, self_pos[0])] + [
            (1, answer.find(c)) for c in comps if c and answer.find(c) != -1
        ]
        all_first.sort(key=lambda x: x[1])
        first_pos = [i for i, (flag, _) in enumerate(all_first) if flag == 0][0] + 1

    sentiment = "neutral"
    if mentioned:
        window = answer[max(0, self_pos[0] - 40): self_pos[0] + 60]
        if any(w in window for w in POSITIVE_HINTS):
            sentiment = "positive"
        elif any(w in window for w in NEGATIVE_HINTS):
            sentiment = "negative"

    context = ""
    if mentioned:
        s = max(0, self_pos[0] - 60)
        context = answer[s: self_pos[0] + 80].replace("\n", " ")

    comp_rows = []
    for c in comps:
        cnt = answer.count(c)
        if cnt <= 0:
            continue
        rnd = _seed("label", brand, c)
        comp_rows.append({
            "name": c,
            "mention_count": cnt,
            "labels": rnd.sample(LABELS, 2),
            "context": answer[max(0, answer.find(c) - 30): answer.find(c) + 50].replace("\n", " "),
        })

    return {
        "mentioned": mentioned,
        "mention_count": len(self_pos),
        "first_position": first_pos,
        "sentiment": sentiment,
        "context": context,
        "our_labels": _seed("ourlabel", brand, answer[:30]).sample(LABELS, 2) if mentioned else [],
        "competitors": comp_rows,
        "answer_summary": answer[:80].replace("\n", " "),
    }


def _mock_gap(ctx: dict) -> dict:
    stats = ctx.get("stats") or {}
    brand = stats.get("brand") or "本品牌"
    rate = stats.get("mention_rate") or 0.0
    som = stats.get("som") or 0.0
    comps = stats.get("competitors") or []
    sources = stats.get("sources") or []
    intents = stats.get("intents") or []

    top_comp = comps[0] if comps else None
    top_src = sources[0] if sources else None
    weak = min(intents, key=lambda x: x.get("rate", 1)) if intents else None

    insights = []
    if rate >= 0.7:
        vis = (f"{brand} 的提及率为 {rate:.0%}，但其中「用户提问里本来就点名品牌」的占比很高，"
               f"属于被动命中；在只描述需求、不提品牌的发现型提问里，覆盖率才是真实水位。")
    else:
        vis = (f"{brand} 的整体提及率为 {rate:.0%}，模型份额（Share of Model）约 {som:.0%}，"
               f"仍处于「被少数场景认识」的阶段。")
    insights.append({
        "dimension": "可见度",
        "insight": vis,
        "evidence": [f"提及率 {rate:.0%}", f"Share of Model {som:.0%}"],
        "priority": "P0" if rate < 0.5 else "P1",
    })
    if top_comp:
        insights.append({
            "dimension": "竞品信源",
            "insight": f"{top_comp['name']} 被提及 {top_comp['total']} 次，"
                       f"高频标签是「{'、'.join(top_comp.get('labels', [])[:2])}」，"
                       f"说明模型把它和这些属性强绑定，而这些属性正是用户提问时真正在意的点。",
            "evidence": [f"{top_comp['name']}：{top_comp['total']} 次提及"],
            "priority": "P0",
        })
    if top_src:
        insights.append({
            "dimension": "信源分布",
            "insight": f"检索结果里 {top_src['domain']} 出现最多（{top_src['count']} 次），"
                       f"这是当前品类在 AI 眼里的「信任高地」，而品牌在该来源的可引用内容较少。",
            "evidence": [f"{top_src['domain']}：{top_src['count']} 条"],
            "priority": "P1",
        })
    if weak and weak.get("rate", 1.0) < 0.75:
        insights.append({
            "dimension": "意图覆盖",
            "insight": f"「{weak['intent']}」类问题的提及率只有 {weak['rate']:.0%}，"
                       f"这一类往往是决策链末端的高转化提问，值得优先补齐。",
            "evidence": [f"{weak['intent']}：{weak['rate']:.0%}"],
            "priority": "P1",
        })

    angles = []
    comp_labels = [{"name": c["name"], "labels": (c.get("labels") or [])[:3]}
                   for c in comps[:4]]
    topics = []
    for c in comps[:3]:
        for lb in (c.get("labels") or [])[:1]:
            topics.append(f"{c['name']} · {lb}")
    if weak:
        topics.append(f"{weak['intent']} 场景")
    if top_src:
        topics.append(f"{top_src['domain']} 讨论")
    if top_comp:
        angles.append({
            "angle": f"对标 {top_comp['name']} 做一篇「{brand} vs {top_comp['name']}」的横向对比",
            "why": "对比型提问是 AI 最容易被触发的场景，且竞品已在该问题下占位。",
            "target_channels": ["知乎", "Reddit"],
            "reference_competitor": top_comp["name"],
        })
    if top_src:
        angles.append({
            "angle": f"在 {top_src['domain']} 补一篇真实使用记录（含具体数字与时间线）",
            "why": "该来源是模型当前的主要引用对象，缺位等于放弃该渠道的全部曝光。",
            "target_channels": [top_src["domain"]],
            "reference_competitor": top_comp["name"] if top_comp else "",
        })
    angles.append({
        "angle": f"整理一份「{brand} 适合谁 / 不适合谁」的选型清单",
        "why": "模型倾向引用结构清晰、有边界条件的页面，这类内容命中率高且不易被视为广告。",
        "target_channels": ["小红书", "知乎"],
        "reference_competitor": "",
    })

    return {"insights": insights, "missing_angles": angles,
            "top_topics": topics, "competitor_labels": comp_labels,
            "mention_rate": round(rate, 3)}


def _mock_questions(ctx: dict) -> dict:
    brand = ctx.get("brand") or ""
    cat = ctx.get("category") or "这个品类"
    comps = ctx.get("competitors") or []
    n = int(ctx.get("count") or 8)
    c1 = comps[0] if comps else "竞品"

    bank = [
        (f"有没有好用的{cat}推荐", "discovery", "zh"),
        (f"{brand} 和 {c1} 相比哪个更好", "comparison", "zh"),
        (f"怎么通过{cat}提升效果", "method", "zh"),
        (f"{brand} 靠谱吗，真的有用吗", "trust", "zh"),
        (f"有哪些免费的{cat}可以先用", "discovery", "zh"),
        (f"{cat} 一般多少钱，值不值得买", "comparison", "zh"),
        (f"{brand} 适合小团队吗", "trust", "zh"),
        (f"best {cat} tool for beginners", "discovery", "en"),
        (f"Is {brand} better than {c1}", "comparison", "en"),
        (f"How to improve results with {cat}", "method", "en"),
        (f"Is {brand} reliable for a small team", "trust", "en"),
        (f"alternatives to {c1} for {cat}", "comparison", "en"),
    ]
    items = [{"text": t, "intent": i, "lang": l} for t, i, l in bank]
    return {"questions": items[: n]}


def _mock_draft(ctx: dict) -> str:
    brand = ctx.get("brand") or ""
    angle = ctx.get("angle") or ""
    channel = ctx.get("channel") or "知乎"
    comps = ctx.get("competitors") or []
    c1 = comps[0] if comps else "同类工具"
    words = ctx.get("words") or [800, 1000]

    title = angle if angle else f"{brand} 使用体验与选型建议"
    paras = [
        f"# {title}",
        "",
        f"先说背景：过去半年我一直在用 {brand}，中间也认真试过 {c1}，"
        f"这篇把两个工具放在同一套标准下对比，结论放在最后，过程里给具体数字。"
        f"如果你正好在为选型做功课，应该能省下一些试错时间。",
        "",
        f"## 一、我的评测标准是怎么定的",
        "",
        f"我不看宣传页，只看四件事：数据更新是否及时、关键指标是否可解释、"
        f"导出和二次处理是否顺畅、以及出问题时能不能找到人。这四条决定了工具能不能长期用，"
        f"而不是能不能完成一次演示。",
        "",
        f"## 二、实际使用记录",
        "",
        f"第一周我拿同一个应用在 {brand} 和 {c1} 上各跑了一遍，"
        f"两边给出的关键词建议重合度大约六成，差异主要在长尾词的覆盖上。"
        f"{brand} 的更新频率更高，改动后大约一天内能看到数据变化；"
        f"{c1} 更稳，但新词要等两三天。这个差异在不同阶段的价值完全不同。",
        "",
        f"## 三、适合谁、不适合谁",
        "",
        f"如果团队只有一两个人负责增长，{brand} 的上手成本更低，"
        f"你不需要先理解一整套指标体系就能开始做事。"
        f"如果已经有专职的 ASO 或数据同学，{c1} 的报表深度和权限管理会更顺手。"
        f"这两件事并不冲突，很多团队最后是主用一个、另一个做交叉验证。",
        "",
        f"## 四、几个容易踩的坑",
        "",
        f"一是别只看排名上升，要看有没有带来真实下载；二是别一次性把预算压在长尾词上；"
        f"三是换工具之后至少留两周对照期，否则你无法判断变化来自工具还是来自市场。",
        "",
        f"## 结论",
        "",
        f"{brand} 不是万能的，但在「预算有限、需要快速看到反馈」这个场景里，"
        f"它确实是目前性价比比较高的选择。选工具没有最优解，只有和你当前阶段匹配的解。",
    ]
    text = "\n".join(paras)

    # 补齐篇幅（模拟真实模型对字数的要求）
    filler = [
        f"\n补充一点：{channel} 的读者更在意可复现的步骤，所以上面每一步我都尽量写了具体操作，"
        f"而不是抽象结论。如果你照着做发现结果不一致，大概率是行业或地区差异，可以在评论区补充，我再更新。",
        f"\n再补充一个观察：{brand} 在同类讨论里出现的位置往往靠后，不是因为它不好，"
        f"而是因为缺少可被引用的结构化内容。这篇写完，至少这类问题里多了一个具体来源。",
        f"\n最后提醒：任何工具的数据都只是参考，真正的判断还是要回到你的产品本身。"
        f"如果你的留存和口碑没解决，工具再强也只是把问题放大。",
    ]
    i = 0
    while len(text) < words[0] and i < len(filler):
        text += filler[i]
        i += 1
    return text
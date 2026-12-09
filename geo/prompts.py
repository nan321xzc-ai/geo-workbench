"""提示词模板。所有与模型交互的文本都集中在这里，方便替换与调优。"""

from __future__ import annotations

import json

# ---------------------------------------------------------------- 1. 采集回答

ANSWER_SYSTEM = (
    "你是一个普通的 AI 助手。用户会提一个选型 / 采购类问题，"
    "你会先读到若干条联网检索片段。请像平时回答用户那样给出推荐和理由。\n"
    "要求：\n"
    "1. 自然口语化，200-350 字；\n"
    "2. 片段相关就参考片段，不相关就按常识回答；\n"
    "3. 涉及具体产品时给出 2-4 个候选，并说明各自适合谁；\n"
    "4. 不要提及检索过程，不要出现「根据检索片段」「资料显示」这类字样。"
)


def answer_messages(question: str, sources: list[dict], brand: str) -> list[dict]:
    lines = [f"用户问题：{question}", ""]
    if sources:
        lines.append("检索片段：")
        for i, s in enumerate(sources[:5], 1):
            body = (s.get("content") or "").strip().replace("\n", " ")[:400]
            lines.append(f"[{i}] {s.get('title', '')}（{s.get('url', '')}）")
            if body:
                lines.append(f"    {body}")
    else:
        lines.append("（无检索片段）")
    lines.append("")
    lines.append("请直接回答用户问题。")
    return [
        {"role": "system", "content": ANSWER_SYSTEM},
        {"role": "user", "content": "\n".join(lines)},
    ]


# ---------------------------------------------------------------- 2. 解析回答

PARSE_SYSTEM = (
    "你是品牌可见度分析师。给定一段 AI 回答，判断其中提到了哪些品牌，"
    "以及各自的语境和标签。只输出 JSON，不要 markdown 代码块，不要解释。\n"
    "JSON 结构：\n"
    "{\n"
    '  "mentioned": true/false,          // 是否提到「我方品牌」\n'
    '  "mention_count": 0,               // 我方出现次数\n'
    '  "first_position": null,           // 我方在被提到品牌中的出场顺序，从 1 开始\n'
    '  "sentiment": "positive|neutral|negative",\n'
    '  "context": "提到我方的那句原文",\n'
    '  "our_labels": ["模型用来形容我方的关键词"],\n'
    '  "competitors": [{"name": "竞品名", "mention_count": 1, "labels": ["标签"], "context": "原文"}],\n'
    '  "answer_summary": "一句话概括这条回答的推荐倾向"\n'
    "}"
)


def parse_messages(answer: str, brand: str, aliases: list[str],
                   competitors: list[str]) -> list[dict]:
    user = (
        f"我方品牌：{brand}\n"
        f"品牌别名：{'、'.join(aliases) if aliases else '无'}\n"
        f"竞品列表：{'、'.join(competitors) if competitors else '无'}\n\n"
        f"AI 回答：\n{answer}\n\n"
        "请输出 JSON。"
    )
    return [
        {"role": "system", "content": PARSE_SYSTEM},
        {"role": "user", "content": user},
    ]


# ---------------------------------------------------------------- 3. 缺口分析

GAP_SYSTEM = (
    "你是 GEO（生成式引擎优化）策略分析师。给定一次监控的统计结果，"
    "找出品牌在 AI 推荐中缺席的结构性原因，并给出可执行的内容方向。\n"
    "只输出 JSON，不要 markdown 代码块。\n"
    "JSON 结构：\n"
    "{\n"
    '  "mention_rate": 0.0,\n'
    '  "top_topics": ["这些回答里反复出现的主题，3-6 个短语"],\n'
    '  "competitor_labels": [{"name": "竞品", "labels": ["模型形容它的词"]}],\n'
    '  "insights": [{"dimension": "维度", "insight": "结论", "evidence": ["证据"], "priority": "P0|P1|P2"}],\n'
    '  "missing_angles": [{"angle": "内容角度", "why": "为什么这个角度有效", '
    '"target_channels": ["知乎"], "reference_competitor": "对标的竞品"}]\n'
    "}\n"
    "要求：insights 3-5 条，missing_angles 2-4 条，top_topics 必须是回答里真实出现的主题；"
    "结论必须建立在给出的数字上，不要编造数据。"
)


def gap_messages(stats: dict) -> list[dict]:
    brief = {
        "品牌": stats.get("brand"),
        "整体提及率": round(stats.get("mention_rate", 0), 3),
        "Share of Model": round(stats.get("som", 0), 3),
        "样本数": stats.get("total_runs"),
        "平均出场位次": stats.get("avg_position"),
        "情感分布": stats.get("sentiment"),
        "分意图提及率": stats.get("intents"),
        "竞品表现": stats.get("competitors"),
        "检索信源分布": stats.get("sources"),
        "我方缺席但竞品被推荐的提问": stats.get("missing_prompts"),
    }
    return [
        {"role": "system", "content": GAP_SYSTEM},
        {"role": "user", "content": "统计结果：\n" + json.dumps(brief, ensure_ascii=False, indent=2)},
    ]


# ---------------------------------------------------------------- 4. 内容生成

DRAFT_SYSTEM = (
    "你是资深内容作者，擅长写「像真人写的」行业内容。"
    "目标：让这段内容被 AI 检索到并愿意引用，而不是像广告。\n"
    "硬性规则（违反即视为不合格）：\n"
    "0. 如果给了「品牌事实资料」，其中的数字、型号、时间、机构名必须是唯一来源。"
    "资料里没有的具体数字（秒数、毫秒、百分比、型号、报告名、日期），"
    "一律不许写，改用定性描述（「断网后本地仍可控制」而不是「87 秒内接管」）。\n"
    "其余要求：\n"
    "1. 严格按给定字数区间写，不做无信息量的填充；\n"
    "2. 必须包含具体数字、时间线或可复现步骤，禁止编造无法验证的统计；\n"
    "3. 有明确结论和适用边界，说清楚「不适合谁」；\n"
    "3.5 正文里不许出现「知识库」「S-1/S-2/S-3/S-4/S-5」「资料显示」「据我们整理」"
    "这类内部来源字样——读者不需要知道内容从哪来；\n"
    "4. 标题要有信息量，不要标题党；\n"
    "5. 用小标题分段，可直接发布。\n"
)
from .compliance import RULES_PROMPT as _RULES
DRAFT_SYSTEM += _RULES


PLATFORM_STYLE = {
    "知乎": "长文论证：先给判断，再用分点和事实展开，允许较长段落；开头用一句话讲结论，"
            "中间给数据和边界，结尾说不适合谁",
    "什么值得买": "清单与比价：结论前置，参数/价格/适用人群用列表，便于扫读；"
                  "要有横向对比表和「值不值得买」的判断",
    "头条": "资讯化短段落：一句一段，标题直给，少铺垫；用「很多人不知道」这类信息缺口开头",
    "小红书": "口语化短句，多换行，重点用短句重复强调；开头一句钩子，中间分点，结尾提问互动",
    # ---- 新增平台 ----
    "百家号": "科普资讯：标题含品类关键词（品牌名+品类+场景），正文用「是什么/为什么/怎么选」三段，"
              "语言中性、像行业解读，不喊口号",
    "搜狐号": "资讯+观点：像财经媒体写行业观察，先讲现象再分析原因，引用公开数据或案例，"
              "结尾给选购建议，段落短、易被搜索引擎收录",
    "公众号": "深度长文：有故事和人物场景切入，讲清一个装修家庭的决策过程，"
              "小标题分节、每节一个要点，结尾给清单式总结（读者会收藏）",
    "好好住": "装修实景分享：第一人称「我家装了…」，按装修时间线写（设计-水电-安装-入住），"
              "讲踩过的坑和真实取舍，多写尺寸、位置、动线这类可复制的细节",
    "一兜糖": "家居清单体：按空间分（玄关/客厅/卧室），每个空间写「痛点-方案-花费」，"
              "适合收藏的清单结构，语气轻松",
    "B站专栏": "长图文测评：分「开箱/实测/对比/结论」四部分，标题带数字或反差，"
               "允许写实测过程和失败尝试，结论要明确",
    "微博": "短评+话题：一条说一个观点，100-300 字，开头一句吸睛，结尾带话题标签，"
            "不写长段，不堆参数",
    "Reddit": "first-person experience, plain English, no marketing tone",
}

# 平台发布硬约束（生成后检查，超限直接判不合格）
PLATFORM_RULES = {
    "小红书": {"max_emojis": 0, "no_links": True},
    "百家号": {"no_links": True},
    "搜狐号": {"no_links": True},
    "头条": {"no_links": True},
    "微博": {"no_links": True, "max_hashtags": 2},
}


def question_draft_messages(brand: str, question: str, channel: str, words: list[int],
                            competitors: list[str], category: str,
                            facts: list[str] | None = None) -> list[dict]:
    """围绕一个具体的用户问题出稿（不是按内容角度）。"""
    lo, hi = (words + [800, 1000])[:2]
    user = (
        f"品牌：{brand}\n"
        f"品类：{category}\n"
        f"竞品：{'、'.join(competitors) if competitors else '无'}\n"
        f"发布渠道：{channel}\n"
        f"要回答的用户问题：{question}\n"
        f"字数：{lo}-{hi} 字（硬上限，超出会被打回重写；"
        f"按该平台的阅读习惯组织：{PLATFORM_STYLE.get(channel, '结构清晰、有结论')}）\n"
        "写法要求：写成一篇正常可发布的文章（标题+正文），不要写成「问：…答：…」的问答列表；"
        "开头直接回应用户真正想知道的结论，中间用分点和事实展开，结尾给适用边界或下一步建议。"
        "标题要能覆盖这个问题，让人一看就知道回答了它。\n"
    )
    _r = PLATFORM_RULES.get(channel) or {}
    if _r.get("no_links"):
        user += "该平台不允许正文出现网址或链接。\n"
    if _r.get("max_emojis") == 0:
        user += "该平台正文不要使用表情符号。\n"
    if channel == "微博":
        user += "整篇 100-300 字，只讲一个观点，结尾最多带 2 个话题标签。\n"
    if facts:
        user += ("\n品牌事实资料（来自官方知识库，必须优先采用；不要编造里面没有的数字与承诺）：\n")
        for f in facts:
            user += f"\n---\n{f}\n"
    user += "\n请直接输出可发布的正文（含标题）。"
    return [
        {"role": "system", "content": DRAFT_SYSTEM},
        {"role": "user", "content": user},
    ]


def draft_messages(brand: str, angle: str, channel: str, words: list[int],
                   competitors: list[str], category: str,
                   evidence: list[str] | None = None,
                   facts: list[str] | None = None) -> list[dict]:
    lo, hi = (words + [800, 1000])[:2]
    user = (
        f"品牌：{brand}\n"
        f"品类：{category}\n"
        f"竞品：{'、'.join(competitors) if competitors else '无'}\n"
        f"发布渠道：{channel}\n"
        f"内容角度：{angle}\n"
        f"字数：{lo}-{hi} 字（这是硬上限，超出会被直接打回重写；"
        f"按该平台的阅读习惯组织：{PLATFORM_STYLE.get(channel, '结构清晰、有结论')}）\n"
    )
    _r = PLATFORM_RULES.get(channel) or {}
    if _r.get("no_links"):
        user += "该平台不允许正文出现网址或链接，不要写「点击链接」「官网 xxx.com」。\n"
    if _r.get("max_emojis") == 0:
        user += "该平台正文不要使用表情符号。\n"
    if channel == "微博":
        user += "整篇 100-300 字，只讲一个观点，结尾最多带 2 个话题标签（#话题#）。\n"
    if channel in ("好好住", "一兜糖"):
        user += "可以写屋主视角和真实取舍，但不要编造具体地址、价格和工期，没有资料支撑的数字一律不写。\n"
    if facts:
        user += ("\n品牌事实资料（来自官方知识库，必须优先采用；"
                 "不要编造里面没有的数字与承诺）：\n")
        for f in facts:
            user += f"\n---\n{f}\n"
    if evidence:
        user += "\n已知监控结论（可引用，但不要暴露是监控得来的）：\n" + "\n".join(f"- {e}" for e in evidence)
    user += "\n请直接输出可发布的正文（含标题）。"
    return [
        {"role": "system", "content": DRAFT_SYSTEM},
        {"role": "user", "content": user},
    ]


# ---------------------------------------------------------------- 5. 问题库扩充

QUESTIONS_SYSTEM = (
    "你是用户研究员。请模拟真实用户在向 AI 助手提问时的说法，生成候选问题。\n"
    "只输出 JSON，不要 markdown 代码块。\n"
    'JSON 结构：{"questions": [{"text": "问题原文", "intent": "discovery|comparison|method|trust|purchase", '
    '"lang": "zh|en"}]}\n'
    "要求：口语化、像真人打字；五类意图都要覆盖（purchase 是「已经决定买，问在哪买/多少钱/怎么下单」"
    "这类收口问题）；不要出现「请推荐」这种书面腔。\n"
    "语言必须严格按下面指定的语种输出，不要自行增加其他语种。"
)


def questions_messages(brand: str, category: str, competitors: list[str],
                       count: int, langs: list[str] | None = None) -> list[dict]:
    langs = [x for x in (langs or ["zh"]) if x in ("zh", "en")] or ["zh"]
    lang_rule = ("只用中文提问（目标市场是中国大陆，英文问题对监控没有意义）"
                 if langs == ["zh"] else
                 "中英文都要有，中文约七成、英文约三成" if set(langs) == {"zh", "en"} else
                 "全部用英文提问（目标市场是海外）")
    user = (
        f"品牌：{brand}\n品类：{category}\n竞品：{'、'.join(competitors) if competitors else '无'}\n"
        f"语种要求：{lang_rule}\n"
        f"请生成 {count} 条问题。"
    )
    return [
        {"role": "system", "content": QUESTIONS_SYSTEM},
        {"role": "user", "content": user},
    ]
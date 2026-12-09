"""广告法 + 自媒体平台违禁词/灰度词检查。

两层：
- BANNED：广告法第九条绝对化用语、医疗/功效、虚假承诺、诱导等 → 必须删除或替换；
- GRAY：各平台（知乎/头条/什么值得买/小红书/公众号）常见限流词 → 自动替换成安全说法。
另外检查「推销意图未标识」：正文出现购买引导时，要求文末有广告/合作标识。
词表可在 config/settings.json 的 compliance.extra_banned / extra_gray 里追加。
"""
from __future__ import annotations

import re

# 绝对化 / 最高级（广告法第九条）——替换为中性表达
BANNED = {
    "唯一": "少数", "首个": "较早的", "首家": "较早的", "首款": "较早推出的",
    "国家级": "", "世界级": "", "全球领先": "", "行业领先": "", "遥遥领先": "",
    "最佳": "较好", "最好": "较好", "最优": "较优", "最强": "较强", "最高级": "高阶",
    "最先进": "较先进", "最低价": "较低价", "最便宜": "价格较低", "最新科技": "新技术",
    "顶级": "高端", "极致": "", "顶尖": "", "巅峰": "", "王牌": "", "销量冠军": "",
    "绝对": "", "100%": "", "百分百": "", "零风险": "风险较低", "零故障": "故障率较低",
    "永久": "长期", "永不": "不易", "万能": "多用途", "完美": "", "史无前例": "",
    "独家": "", "独一无二": "", "无可替代": "", "无与伦比": "", "填补国内空白": "",
    "领导品牌": "", "领袖品牌": "", "领先品牌": "", "第一品牌": "",
    "国家认证": "", "特供": "", "专供": "", "驰名商标": "",
    "根治": "", "治愈": "", "包治": "", "保证": "确保", "承诺": "说明", "无副作用": "",
    "抄底": "", "秒杀": "", "抢疯了": "", "错过再等": "", "仅此一次": "", "史上最低": "",
    "随时涨价": "", "马上降价": "", "限时抢购": "", "点击领取": "", "免费领": "",
}

# 平台灰度/限流词——替换成更平实的说法
GRAY = {
    "全网最低": "价格较低", "全网第一": "", "吊打": "优于", "碾压": "优于", "秒杀一切": "",
    "智商税": "性价比存疑", "割韭菜": "溢价", "坑爹": "不太好", "垃圾": "体验较差",
    "加微信": "", "加V": "", "私信我": "", "vx": "", "VX": "", "薇信": "", "扫码": "",
    "淘宝搜": "", "某宝": "电商平台", "拼夕夕": "电商平台", "天猫店": "官方渠道",
    "下单链接": "", "购买链接": "", "优惠券": "", "返利": "", "代购": "",
    "引流": "", "涨粉": "", "爆款": "热门", "必买": "值得考虑", "闭眼入": "可以考虑",
    "无脑买": "可以考虑", "冲就完事": "", "赶紧买": "", "速度下单": "",
    "国产之光": "国产品牌", "黑科技": "新技术", "神器": "好用的工具",
}

# 出现这些说明有推销/引导购买意图 → 要求有广告标识
PROMO = ["立即购买", "马上下单", "咨询客服", "预约上门", "领取方案", "联系我们", "官方热线",
         "到店体验", "限时优惠", "下单", "报价单"]
# 「第一」只拦排名义（行业第一、销量第一），放过「第一步/第一次/第一阶段」这类序数
FIRST = re.compile(r"(?<![第])第一(?!步|次|阶段|个|章|节|天|时间|批|层|眼|印象|条|点|类|种|件|周|年|轮|期|部分|项|位置)")
AD_MARK = re.compile(r"(本文为.{0,8}(广告|推广|合作)|\[?广告\]?|【广告】|商业合作|品牌合作内容)")
AD_NOTE = "\n\n（本文为品牌合作内容，信息仅供参考，具体以官方说明为准。）"
# 关掉广告标识时，把这些由模型自己写进去的声明句一起去掉
AD_STRIP = re.compile(
    r"\n*[（(]?\s*(本文为(品牌)?合作内容|本文为广告|广告[:：]|\[?广告\]?)[^。\n]*[。]?\s*[）)]?\s*$"
    r"|\n*本文(?:所有信息|内容)?(?:均)?(?:来自|由)[^。\n]{0,60}核验[。]?\s*$", re.M)


def _lists(settings: dict | None):
    c = (settings or {}).get("compliance") or {}
    banned = dict(BANNED); gray = dict(GRAY)
    for w in c.get("extra_banned") or []:
        banned.setdefault(w, "")
    for w in c.get("extra_gray") or []:
        gray.setdefault(w, "")
    return banned, gray


def _ad_mode(settings: dict | None) -> str:
    """广告标识策略：off=不写进正文；auto=有购买引导时才写；always=每篇都写。
    默认 off：正文更自然，广告标识交给平台自带的「广告/合作」声明。"""
    return str(((settings or {}).get("compliance") or {}).get("ad_disclosure") or "off").lower()


def check(text: str, settings: dict | None = None) -> list[dict]:
    """返回问题列表：[{kind, word, hint}]。"""
    banned, gray = _lists(settings)
    out = []
    for w in sorted(banned, key=len, reverse=True):
        if w and w in text:
            out.append({"kind": "广告法违禁词", "word": w, "hint": banned[w] or "删除"})
    for w in sorted(gray, key=len, reverse=True):
        if w and w in text:
            out.append({"kind": "平台灰度词", "word": w, "hint": gray[w] or "删除"})
    if FIRST.search(text):
        out.append({"kind": "广告法违禁词", "word": "第一", "hint": "删除排名表述"})
    mode = _ad_mode(settings)
    need = (mode == "always") or (mode == "auto" and any(p in text for p in PROMO))
    if need and not AD_MARK.search(text):
        out.append({"kind": "推销未标识", "word": "", "hint": "文末加广告/合作标识"})
    return out


def fix(text: str, settings: dict | None = None) -> tuple[str, list[dict]]:
    """自动替换违禁词/灰度词，必要时补广告标识。返回 (新文本, 修改记录)。"""
    banned, gray = _lists(settings)
    log = []
    for table in (banned, gray):
        for w in sorted(table, key=len, reverse=True):
            if w and w in text:
                text = text.replace(w, table[w])
                log.append({"word": w, "to": table[w]})
    if FIRST.search(text):
        text = FIRST.sub("领先", text)
        log.append({"word": "第一", "to": "领先"})
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"([，。、；])\1+", r"\1", text)
    mode = _ad_mode(settings)
    need = (mode == "always") or (mode == "auto" and any(p in text for p in PROMO))
    if need and not AD_MARK.search(text):
        text = text.rstrip() + AD_NOTE
        log.append({"word": "（广告标识）", "to": "已补充"})
    elif mode == "off":
        # 关掉时把模型自己加的标识句一并去掉，避免正文里出现生硬的声明
        before = text
        text = AD_STRIP.sub("", text).rstrip()
        if text != before:
            log.append({"word": "（广告标识）", "to": "已移除"})
    return text, log


# 品牌级红线：有「不得互联网销售」类授权的品牌（例如区域独家代理证书），
# 正文里不能出现电商平台与下单引导，否则等于变相线上销售。
ONLINE_SALE = ["天猫", "京东", "淘宝", "拼多多", "抖音商城", "线上下单", "网上购买",
               "立即购买", "点击购买", "下单链接", "购物车", "电商旗舰店", "旗舰店下单"]


def brand_guard(text: str, brand: dict | None) -> tuple[str, list[dict]]:
    """按品牌声明里的销售限制清理正文，返回 (新文本, 修改记录)。"""
    note = ((brand or {}).get("site_note") or "")
    if "不得通过互联网销售" not in note and "不得在互联网销售" not in note:
        return text, []
    out, log = text, []
    for w in ONLINE_SALE:
        if w in out:
            out = out.replace(w, "")
            log.append({"word": w, "to": "删除（该品牌不得线上销售）"})
    if log:
        out = re.sub(r"[，。、；]{2,}", "。", out)
        out = re.sub(r"\s{2,}", " ", out)
    return out, log


def summary(issues: list[dict], limit: int = 8) -> str:
    return "；".join(f"{i['kind']}「{i['word']}」→{i['hint']}" if i["word"] else f"{i['kind']}：{i['hint']}"
                    for i in issues[:limit])


RULES_PROMPT = (
    "合规硬规则（违反即不合格）：\n"
    "a. 遵守《广告法》：禁止「唯一/第一/首个/最好/最强/顶级/极致/绝对/100%/永久/独家/领先品牌」等绝对化或最高级用语；"
    "禁止「保证/承诺/零风险/零故障」等无法兑现的承诺；\n"
    "b. 不写资料里没有出处的技术主张（如「唯一支持 X」「只有我们能 Y」「完全兼容 Z」），"
    "对比竞品只写可核实的事实，不贬低；\n"
    "c. 禁止各平台限流词：吊打/碾压/智商税/割韭菜/全网最低/闭眼入/无脑买/神器/黑科技/爆款，"
    "以及加微信、私信、扫码、购买链接、优惠券等导流字样；\n"
    "d. 不写促销话术（限时抢购、错过再等、秒杀）；不要在正文里自行添加「本文为广告」「品牌合作内容」"
    "之类的声明句，广告标识由发布平台设置。\n"
)

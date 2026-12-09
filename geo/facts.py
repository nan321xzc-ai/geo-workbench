"""事实校验：禁止虚构数据。

规则很简单，但执行很硬：
1. 正文里任何「带单位的数字、型号代码、报告/白皮书/机构名」都必须在给定的资料原文中出现；
2. 出现一次就判不合格，把原句和缺失项回喂给模型重写；
3. 重写三次仍不合格，就机械删除这些句子，删除后若正文不足则整篇丢弃、不落库。

它挡不住「语义层面的编故事」，但能挡住最危险的一类：
精确到毫秒/型号/百分比/报告名的假数据——这类内容最容易被读者和 AI 当真。
"""

from __future__ import annotations

import re

# 带单位的数字：87 秒、127ms、3.5 米、68%、10 万元、第 3 层
NUM = re.compile(
    r"\d+(?:\.\d+)?\s*"
    r"(?:秒|分钟|小时|天|周|个月|年|ms|毫秒|%|个|条|款|类|项|层|路|倍|次|"
    r"㎡|平米|平方米|米|元|万|人|户|台|套|点|分)"
)

# 型号 / 协议版本：UH-9000、IMA-OS、v3.2.1、KNX、Zigbee3.0
CODE = re.compile(r"\b(?:[A-Z]{2,}[-\s]?\d{2,}[A-Za-z0-9\-]*|v\d+\.\d+(?:\.\d+)?)\b")

# 机构 / 报告类引用
INST = re.compile(
    r"[\u4e00-\u9fffA-Za-z0-9·]{2,18}(?:报告|白皮书|蓝皮书|榜单|研究院|研究所|协会|认证|统计)"
)

SENT = re.compile(r"[^。！？\n]+[。！？]?")


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


def _tokens(text: str) -> list[str]:
    """从一句话里抽出所有「必须能被资料支持」的硬事实。"""
    out: list[str] = []
    for rx in (NUM, CODE, INST):
        out.extend(m.group(0) for m in rx.finditer(text))
    return [_norm(t) for t in out if t.strip()]


def violations(body: str, source: str) -> list[dict]:
    """返回 [{sentence, missing:[...]}]；空列表表示全部有出处。"""
    src = _norm(source)
    bad: list[dict] = []
    for sent in SENT.findall(body or ""):
        s = sent.strip()
        if len(s) < 4:
            continue
        toks = _tokens(s)
        if not toks:
            continue
        missing = [t for t in toks if t not in src]
        if missing:
            bad.append({"sentence": s, "missing": sorted(set(missing))})
    return bad


def scrub(body: str, source: str) -> tuple[str, int]:
    """兜底：删掉含无出处数据的整句。返回 (新正文, 删除句数)。

    按「句」而不是按「行」删——之前按行删会和 violations 的判定口径对不上，
    结果一条都没删掉，整篇被误判为不合格。
    """
    src = _norm(source)
    kept: list[str] = []
    removed = 0
    for sent in SENT.findall(body or ""):
        toks = _tokens(sent)
        if toks and any(t not in src for t in toks):
            removed += 1
            continue
        kept.append(sent)
    return "".join(kept).strip(), removed


def summary(bad: list[dict], limit: int = 6) -> str:
    items = []
    for b in bad[:limit]:
        items.append(f"「{b['sentence'][:40]}…」缺：{'、'.join(b['missing'][:3])}")
    if len(bad) > limit:
        items.append(f"等共 {len(bad)} 处")
    return "；".join(items)
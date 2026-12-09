"""第六步：内容生成。按缺口出草稿，强制人工审核，不自动发布。"""

from __future__ import annotations

import json
import re
import time

from . import config, db, kb
from . import facts as facts_mod
from .providers import llm as llm_mod
from . import prompts as P
from . import topic as topic_mod


_TITLE_PREFIX = re.compile(r"^[#>*\-\s]*(?:标题|题目|Title)?\s*[:：]?\s*", re.I)


def _break_before_heading(m: re.Match) -> str:
    """在小标题（一、二、）前断行；已经是 # 开头的行不再动，避免把 ## 拆成两半。"""
    before = m.string[:m.start()].rstrip(" \t")
    return m.group(0) if before.endswith("#") else "\n\n"


def normalize_body(text: str) -> str:
    """模型偶尔把整篇压成一行（换行变成双空格或直接丢失），这里恢复分段。"""
    t = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    t = re.sub(r"[ \t\u3000]{2,}", "\n", t)                                   # 双空格 = 被吞掉的换行
    t = re.sub(r"\s*(?<!\n)(?:---|\*\*\*)(?!\n)\s*", "\n\n", t)              # 行内分隔线
    t = re.sub(r"(?<=[^\n])[ \t]*(?=(?:#{1,6}[ \t]*)?(?:\*\*)?[一二三四五六七八九十]+、)", _break_before_heading, t)  # 一、二、小标题
    t = re.sub(r"(?<=[。！？；）)\*])\s*(?=(?:[-•]|\d+[.、])\s)", "\n", t)      # 列表项
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def split_title(text: str) -> tuple[str, str]:
    """把模型输出拆成（标题, 正文）。

    只有明确的标题行（「标题：」「# 」「**…**」开头）才会从正文里拿掉；
    没有标题标记时正文一字不动，标题取第一句。"""
    t = normalize_body(text)
    lines = t.split("\n")
    i = 0
    while i < len(lines) and not lines[i].strip().strip("*#_-> "):
        i += 1
    if i >= len(lines):
        return "未命名草稿", ""
    first = lines[i].strip()
    rest = ""
    m = re.match(r"^[#>\s]*\*\*\s*(?:(?:标题|题目|Title)\s*[:：]\s*)?(.+?)\s*\*\*\s*(.*)$", first, re.I)
    if m:                                                   # **标题** 或 **标题：xxx**，后面可能紧跟正文
        title, rest = m.group(1), m.group(2)
    elif re.match(r"^[#>*\s]*(?:标题|题目|Title)\s*[:：]", first, re.I) or first.startswith("#"):
        head = re.sub(r"^[#>*\s]*(?:(?:标题|题目|Title)\s*[:：])?\s*", "", first, flags=re.I)
        title = head
        if len(head) > 80:                                  # 「标题：」后面挤着正文
            cut = re.search(r"[。！？]", head)
            k = cut.start() if cut and cut.start() <= 80 else 80
            title, rest = head[:k], head[k:].lstrip("。！？ ")
    else:                                                   # 没有标题标记：正文原样保留
        cut = re.search(r"[。！？，：]", first)
        title = first[:cut.start()] if cut and 8 <= cut.start() <= 60 else first[:60]
        return title.strip("*_ ").strip() or "未命名草稿", t
    title = title.strip("*_ ：:").strip()[:100] or "未命名草稿"
    body_lines = ([rest] if rest.strip() else []) + lines[i + 1:]
    while body_lines and body_lines[0].strip() in ("", "---", "***"):
        body_lines = body_lines[1:]
    return title, "\n".join(lines[:i] + body_lines).strip()


def _title_of(text: str) -> str:
    return split_title(text)[0]


_INTERNAL_RE = re.compile(
    r"[（(\[【]?\s*(?:来源|出处|参考|依据)?\s*[:：]?\s*"
    r"(?:知识库\s*[/／·\-]?\s*)?S\s*[-－]\s*[1-5xX](?:\s*[、,，/／]\s*S?\s*[-－]?\s*[1-5])*"
    r"(?:\s*(?:证据|卖点|产品|场景|用户)?维度)?(?:知识库)?\s*[）)\]】]?")
_INTERNAL_WORDS = re.compile(r"(?:据我们整理|资料显示|根据知识库|知识库显示|知识库中|据知识库)[，,：:]?")


def strip_internal(body: str) -> tuple[str, int]:
    """删掉正文里的内部来源字样（知识库/S-1…S-5/资料显示），不改其余内容。"""
    n = 0
    body, k = _INTERNAL_RE.subn("", body or "")
    n += k
    body, k = _INTERNAL_WORDS.subn("", body)
    n += k
    if n:  # 只在真删了东西时收拾残留，避免动到 Markdown 的行尾双空格
        body = re.sub(r"[（(]\s*[）)]", "", body)
        body = re.sub(r"(?<=\S)[ \t]{2,}(?=\S)", " ", body)
    return body, n


def check_numbers(body: str, facts: str) -> list[str]:
    """挑出正文里「带单位的数字」，检查是否出现在知识库里。

    不做语义判断，只做机械对账——它抓不到所有幻觉，但能抓住最危险的那类：
    编造出来的秒数、毫秒、百分比、型号。
    """
    import re
    pattern = r"\d+(?:\.\d+)?\s*(?:秒|分钟|小时|天|年|ms|毫秒|%|个|条|款|类|㎡|平米|元|万|倍|次)"
    candidates = {m.group(0).replace(" ", "") for m in re.finditer(pattern, body)}
    hay = (facts or "").replace(" ", "")
    return sorted({c for c in candidates if c not in hay})


def dedupe(conn, brand_id: int | None = None, log=None) -> int:
    """同一 (品牌, 角度, 渠道) 只保留最新一篇，其余归档。

    生成时虽然有查重，但两个任务并发跑会同时通过检查 → 各插一条。
    这里做兜底，配合 db 里的唯一索引一起用。
    """
    sql = ("SELECT id, brand_id, channel, angle FROM drafts "
           "WHERE status IN ('pending','approved','published')")
    params: list = []
    if brand_id:
        sql += " AND brand_id=?"
        params.append(brand_id)
    rows = conn.execute(sql + " ORDER BY id", params).fetchall()

    seen: dict[tuple, int] = {}
    dupes: list[int] = []
    for r in rows:
        key = (r["brand_id"], r["channel"] or "", (r["angle"] or "").strip())
        if key in seen:
            dupes.append(seen[key])
        seen[key] = r["id"]

    for did in dupes:
        conn.execute(
            "UPDATE drafts SET status='archived', note=coalesce(note,'')||'（同角度同渠道重复，自动归档）', "
            "updated_at=? WHERE id=?", (db.now(), did))
    if dupes:
        conn.commit()
        if log:
            log(f"  · 自动归档 {len(dupes)} 篇重复草稿：{sorted(dupes)}")
    return len(dupes)


def make_drafts(conn, brand_row, settings: dict | None = None, top: int = 3,
                channels: list[str] | None = None, log=print,
                angle_like: str | None = None) -> list[dict]:
    settings = settings or config.load_settings()
    brand = db.brand_dict(brand_row)
    channels = channels or settings.get("channels") or ["知乎"]
    fallback_words = settings.get("draft_words") or [1000, 1500]
    # 每个平台的字数区间不同：知乎要长论证、什么值得买要清单、头条要短资讯
    channel_words = settings.get("channel_words") or {}

    gaps = [dict(x) for x in conn.execute(
        "SELECT * FROM gaps WHERE brand_id=? AND dimension='内容角度' "
        + ("AND angle LIKE ? " if angle_like else "")
        + "ORDER BY CASE priority WHEN 'P0' THEN 0 WHEN 'P1' THEN 1 ELSE 2 END, id LIMIT ?",
        ((brand["id"], f"%{angle_like}%", int(top)) if angle_like
         else (brand["id"], int(top))),
    )]
    if not gaps:
        log("！还没有内容角度，先跑 `python -m geo analyze`")
        return []

    llm = llm_mod.build(settings)
    created = []
    for gap in gaps:
        angle = gap["angle"] or ""
        evidence = json.loads(gap["evidence"] or "[]")
        for channel in channels:
            words = channel_words.get(channel) or fallback_words
            lo, hi = int(words[0]), int(words[1])
            # 去重按「角度 + 渠道」，而不是 gap_id——
            # 因为每次 analyze 会重建 gaps，gap_id 不稳定，会导致重复出稿
            exists = conn.execute(
                "SELECT id FROM drafts WHERE brand_id=? AND channel=? AND angle=? "
                "AND status IN ('pending','approved') LIMIT 1",
                (brand["id"], channel, angle),
            ).fetchone()
            if exists:
                log(f"  · 跳过（已有同角度同渠道草稿）：{channel} / {angle[:20]}")
                continue
            facts = []
            try:
                facts = kb.chunks_for(conn, f"{angle} {brand['name']}", k=4,
                                      brand_id=brand["id"])
                if facts:
                    log(f"    · 命中知识库 {len(facts)} 段，作为事实依据")
                else:
                    log(f"    ⚠ 「{brand['name']}」还没有知识库片段——"
                        f"只能写定性内容，且不允许出现任何数据")
            except Exception as exc:
                log(f"    ! 知识库检索失败：{exc}")

            source = "\n".join(facts)
            base_msgs = P.draft_messages(brand["name"], angle, channel, words,
                                         brand["competitors"], brand.get("category") or "",
                                         evidence, facts)
            if brand.get("site_note"):
                # 品牌身份声明：避免把本品牌写成同名集团/其他主体
                base_msgs.append({"role": "user", "content":
                                  "品牌身份说明（写作时必须遵守，不得混淆）：" + brand["site_note"]})
            if not facts:
                # 该品牌还没有任何资料：从第一版就禁止写数据，否则会被删到不成篇
                base_msgs.append({"role": "user", "content":
                                  f"注意：「{brand['name']}」目前还没有提交任何品牌资料。"
                                  "全文不得出现任何数字、百分比、型号、年份、机构名或报告名，"
                                  "只能写定性判断、可执行步骤和适用边界。"})
            body, bad, attempts = "", [], 0
            for attempt in range(1, 4):          # 最多重写 3 次
                attempts = attempt
                msgs = list(base_msgs)
                if attempt > 1:
                    msgs.append({"role": "assistant", "content": body})
                    msgs.append({"role": "user", "content":
                                 "上一版有 " + str(len(bad)) + " 处内容在资料里找不到出处：\n"
                                 + "\n".join(f"- 「{b['sentence'][:60]}」缺：{'、'.join(b['missing'][:4])}"
                                             for b in bad[:6])
                                 + "\n请重写全文：这些数字/型号/报告名必须删除或改成定性描述，"
                                   "只允许使用资料里原样出现的事实。字数仍需达标。"})
                try:
                    body = llm.chat(
                        msgs, task="draft",
                        ctx={"brand": brand["name"], "angle": angle, "channel": channel,
                             "competitors": brand["competitors"], "words": words},
                        temperature=0.6 if attempt > 1 else 0.7,
                    )
                except Exception as exc:
                    log(f"  ✗ 生成失败（{channel}，第 {attempt} 次）：{str(exc)[:80]}")
                    time.sleep(3)
                    continue

                bad = facts_mod.violations(body, source)
                # source 为空也要检查：没有资料时，任何数字/型号都属于无出处
                if not bad:
                    break
                log(f"    ⚠ 第 {attempt} 版有 {len(bad)} 处无出处数据，回炉重写")

            if not body:
                log(f"  ✗ {channel}：多次生成失败，跳过")
                continue

            # 平台字数区间：超出太多就压一版（只压缩，不新增事实）
            if len(body) > hi * 1.2:
                try:
                    body2 = llm.chat(
                        [{"role": "system", "content": "你是中文编辑，只做压缩，不新增任何事实、数字或案例。"},
                         {"role": "user", "content":
                          f"把下面这篇文章压缩到 {lo}–{hi} 字：保留小标题与结论，"
                          f"删掉重复表述和铺垫，不要新增内容。\n\n{body}"}],
                        task="draft",
                        ctx={"brand": brand["name"], "angle": angle, "channel": channel,
                             "competitors": brand["competitors"], "words": [lo, hi]},
                        temperature=0.3)
                    if body2 and len(body2) < len(body):
                        body = body2
                        bad = facts_mod.violations(body, source)
                        log(f"    · 篇幅超限，已压缩到 {len(body)} 字（目标 {lo}–{hi}）")
                except Exception as exc:
                    log(f"    ! 压缩失败：{str(exc)[:60]}")

            scrubbed = 0
            if bad:
                body, scrubbed = facts_mod.scrub(body, source)
                bad = facts_mod.violations(body, source)
                log(f"    · 已删除 {scrubbed} 句无出处内容")
                if bad:
                    log(f"  ✗ {channel}：仍有 {len(bad)} 处无法核实，整篇丢弃")
                    continue
                if len(body) < 380:
                    log(f"  ✗ {channel}：删除后仅剩 {len(body)} 字，丢弃")
                    continue

            body, internal = strip_internal(body)
            if internal:
                log(f"    · 已自动删除 {internal} 处内部来源字样")
            # 选题线索（联网调研）：只写进备注供人看，不进正文
            brief = ""
            if settings.get("drafts_web_brief", True):
                try:
                    b = topic_mod.fetch(conn, brand["id"], angle, brand["name"], settings, log=log)
                    if b:
                        brief = "；".join(b["points"][:3])
                except Exception as exc:
                    log(f"    ! 选题线索跳过：{str(exc)[:60]}")
            # 合规：广告法违禁词 / 平台灰度词自动替换，推销内容补广告标识
            from . import compliance
            body, fixed = compliance.fix(body, settings)
            body, banned = compliance.brand_guard(body, brand)
            if banned:
                fixed += banned
                log(f"    · 品牌销售红线：删除 {len(banned)} 处线上销售字样")
            elif fixed:
                log(f"    · 合规替换 {len(fixed)} 处：" + "、".join(f["word"] for f in fixed[:8]))
            left = compliance.check(body, settings)
            if left:
                log(f"  ✗ {channel}：仍有合规问题，整篇丢弃：{compliance.summary(left)}")
                continue
            title, body = split_title(body)
            now = db.now()
            bits = []
            if fixed:
                bits.append(f"合规替换 {len(fixed)} 处")
            if brief:
                bits.append(f"联网线索：{brief[:120]}")
            if internal:
                bits.append(f"已自动删除 {internal} 处内部来源字样")
            if not source:
                bits.append("⚠ 无知识库依据，全部事实需人工核实")
            elif attempts > 1:
                bits.append(f"已按资料重写 {attempts - 1} 次")
            if scrubbed:
                bits.append(f"自动删除 {scrubbed} 句无出处内容")
            if not (lo <= len(body) <= hi * 1.2):
                bits.append(f"字数 {len(body)}，偏离 {lo}–{hi} 区间")
            note = "；".join(bits)
            cur = conn.execute(
                "INSERT INTO drafts(brand_id,gap_id,angle,channel,title,body,status,"
                "note,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (brand["id"], gap["id"], angle[:200], channel, title, body, "pending",
                 note, now, now),
            )
            conn.commit()
            log(f"  ✓ {channel}：{title[:40]}（{len(body)} 字）"
                + (f"｜{note}" if note else ""))
            created.append({"id": cur.lastrowid, "channel": channel, "title": title,
                            "body": body, "status": "pending"})
    dedupe(conn, brand["id"], log=log)
    return created


def make_draft_from_question(conn, brand_row, question: str, channel: str,
                             settings: dict | None = None, log=print) -> dict | None:
    """围绕一条具体问题出稿。与按角度出稿走同一套事实校验与合规检查。"""
    settings = settings or config.load_settings()
    brand = db.brand_dict(brand_row)
    question = (question or "").strip()
    if not question:
        return None
    words = (settings.get("channel_words") or {}).get(channel) or settings.get("draft_words") or [800, 1000]
    lo, hi = int(words[0]), int(words[1])
    angle = f"用户问题：{question}"[:200]
    exists = conn.execute(
        "SELECT id FROM drafts WHERE brand_id=? AND channel=? AND angle=? "
        "AND status IN ('pending','approved') LIMIT 1",
        (brand["id"], channel, angle)).fetchone()
    if exists:
        log(f"· 这个问题在{channel}已经有草稿 #{exists['id']}，不重复出")
        return None

    facts = []
    try:
        facts = kb.chunks_for(conn, f"{question} {brand['name']}", k=4, brand_id=brand["id"])
    except Exception as exc:
        log(f"  ! 知识库检索失败：{exc}")
    if not facts:
        log("  ⚠ 没命中知识库，只能写定性内容，不允许出现任何数据")
    source = "\n".join(facts)
    llm = llm_mod.build(settings)
    base = P.question_draft_messages(brand["name"], question, channel, words,
                                     brand["competitors"], brand.get("category") or "", facts)
    if brand.get("site_note"):
        base.append({"role": "user", "content":
                     "品牌身份说明（写作时必须遵守，不得混淆）：" + brand["site_note"]})
    if not facts:
        base.append({"role": "user", "content":
                     f"注意：「{brand['name']}」这里没有检索到品牌资料。全文不得出现任何数字、百分比、型号、"
                     "年份、机构名或报告名，只能写定性判断、可执行步骤和适用边界。"})
    body, bad, attempts = "", [], 0
    for attempt in range(1, 4):
        attempts = attempt
        msgs = list(base)
        if attempt > 1:
            msgs.append({"role": "assistant", "content": body})
            msgs.append({"role": "user", "content":
                         "上一版有 " + str(len(bad)) + " 处内容在资料里找不到出处：\n"
                         + "\n".join(f"- 「{b['sentence'][:60]}」缺：{'、'.join(b['missing'][:4])}" for b in bad[:6])
                         + "\n请重写全文：这些数字/型号/报告名必须删除或改成定性描述，字数仍需达标。"})
        try:
            body = llm.chat(msgs, task="draft",
                            ctx={"brand": brand["name"], "angle": question, "channel": channel,
                                 "competitors": brand["competitors"], "words": words},
                            temperature=0.65 if attempt == 1 else 0.5)
        except Exception as exc:
            log(f"  ✗ 生成失败（第 {attempt} 次）：{str(exc)[:80]}")
            time.sleep(3)
            continue
        bad = facts_mod.violations(body, source)
        if not bad:
            break
        log(f"    ⚠ 第 {attempt} 版有 {len(bad)} 处无出处数据，回炉重写")
    if not body:
        log("  ✗ 多次生成失败")
        return None
    if len(body) > hi * 1.2:
        try:
            body2 = llm.chat(
                [{"role": "system", "content": "你是中文编辑，只做压缩，不新增任何事实、数字或案例。"},
                 {"role": "user", "content": f"把下面这篇文章压缩到 {lo}–{hi} 字：保留小标题与结论，"
                                             f"删掉重复表述和铺垫，不要新增内容。\n\n{body}"}],
                task="draft", ctx={"brand": brand["name"], "angle": question, "channel": channel,
                                   "competitors": brand["competitors"], "words": [lo, hi]},
                temperature=0.3)
            if body2 and len(body2) < len(body):
                body = body2
                bad = facts_mod.violations(body, source)
                log(f"    · 篇幅超限，已压缩到 {len(body)} 字（目标 {lo}–{hi}）")
        except Exception as exc:
            log(f"    ! 压缩失败：{str(exc)[:60]}")
    scrubbed = 0
    if bad:
        body, scrubbed = facts_mod.scrub(body, source)
        bad = facts_mod.violations(body, source)
        log(f"    · 已删除 {scrubbed} 句无出处内容")
        if bad or len(body) < 300:
            log("  ✗ 无法核实的内容太多，这篇不出")
            return None
    body, internal = strip_internal(body)
    from . import compliance
    body, fixed = compliance.fix(body, settings)
    body, banned = compliance.brand_guard(body, brand)
    if banned:
        fixed += banned
        log(f"    · 品牌销售红线：删除 {len(banned)} 处线上销售字样")
    left = compliance.check(body, settings)
    if left:
        log(f"  ✗ 合规检查未通过：{compliance.summary(left)}")
        return None
    title, body = split_title(body)
    now = db.now()
    bits = [f"按问题出稿：{question[:40]}"]
    if fixed:
        bits.append(f"合规替换 {len(fixed)} 处")
    if internal:
        bits.append(f"已自动删除 {internal} 处内部来源字样")
    if scrubbed:
        bits.append(f"自动删除 {scrubbed} 句无出处内容")
    if not facts:
        bits.append("⚠ 无知识库依据，需人工核实")
    if not (lo <= len(body) <= hi * 1.2):
        bits.append(f"字数 {len(body)}，偏离 {lo}–{hi} 区间")
    cur = conn.execute(
        "INSERT INTO drafts(brand_id,gap_id,angle,channel,title,body,status,note,created_at,updated_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?)",
        (brand["id"], None, angle, channel, title, body, "pending", "；".join(bits), now, now))
    conn.commit()
    log(f"  ✓ {channel}：{title[:36]}（{len(body)} 字）")
    return {"id": cur.lastrowid, "channel": channel, "title": title, "body": body}


def review(conn, draft_id: int, status: str, note: str = "") -> bool:
    if status not in ("pending", "approved", "published", "archived"):
        return False
    # 命令行在 GBK 控制台里传中文备注，会被替换成一串问号；这种备注没有信息，直接丢掉
    if note and re.fullmatch(r"[?？\s]+", note):
        note = ""
    conn.execute("UPDATE drafts SET status=?, note=?, updated_at=? WHERE id=?",
                 (status, note, db.now(), draft_id))
    conn.commit()
    return True
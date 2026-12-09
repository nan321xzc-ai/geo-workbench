"""把品牌知识库（一堆 Markdown）构建成带向量的导入包，供下游内容系统使用。

用法：
  set GEO_EMB_API_KEY=sk-...            # 任何 OpenAI 兼容的 embedding 端点
  python tools/build_kb_package.py --src knowledge/我的品牌 --tag mybrand

输出 out/kb-import-<tag>.json：每个 .md 一条知识库记录，含分段与 1024 维向量。
配套的写入脚本见 tools/import_kb.php（GEOFlow 侧用）。

带磁盘缓存：每条文本的向量按 sha256 缓存到 out/emb-cache.json，
接口抖动重跑时不会重复花钱；每批都落盘，可随时中断续跑。
"""

import argparse
import hashlib
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, ".")
from geo import kb as kbmod  # noqa: E402

_key = os.environ.get("GEO_EMB_API_KEY", "")
KEY = _key
_ap = argparse.ArgumentParser()
_ap.add_argument("--src", required=True, help="知识库 Markdown 目录")
_ap.add_argument("--tag", default="", help="输出文件名后缀，也用作知识库描述")
_ap.add_argument("--api-base", default=os.environ.get(
    "GEO_EMB_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1"))
_ap.add_argument("--model", default=os.environ.get("GEO_EMB_MODEL", "text-embedding-v3"))
_args = _ap.parse_args()

SRC = Path(_args.src)
_suffix = f"-{_args.tag}" if _args.tag else ""
OUT = Path(f"out/kb-import{_suffix}.json")
CACHE = Path("out/emb-cache.json")
PROGRESS = Path(f"out/kb-progress{_suffix}.txt")
EMB_URL = _args.api_base.rstrip("/") + "/embeddings"


def log(msg: str) -> None:
    print(msg, flush=True)
    with PROGRESS.open("a", encoding="utf-8") as f:
        f.write(msg + "\n")


def _h(t: str) -> str:
    return hashlib.sha256(t.encode()).hexdigest()


def _embed_call(texts: list[str], retries: int = 5) -> list[list[float]]:
    payload = json.dumps({"model": _args.model, "input": texts,
                          "dimensions": 1024, "encoding_format": "float"}).encode()
    last = None
    for attempt in range(retries):
        req = urllib.request.Request(EMB_URL, data=payload, headers={
            "Authorization": "Bearer " + KEY, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                d = json.loads(r.read().decode())
            return [x["embedding"] for x in sorted(d["data"], key=lambda x: x["index"])]
        except Exception as e:
            last = e
            time.sleep(2 + attempt * 2)
    raise RuntimeError(f"embedding 失败（{len(texts)} 条）：{last}")


def embed_many(texts: list[str]) -> list[list[float]]:
    """整批失败就二分，最终退化到单条。"""
    try:
        return _embed_call(texts)
    except RuntimeError:
        if len(texts) == 1:
            raise
        mid = len(texts) // 2
        return embed_many(texts[:mid]) + embed_many(texts[mid:])


def main():
    if not KEY:
        raise SystemExit("× 缺少 embedding API Key：请先设置环境变量 GEO_EMB_API_KEY")
    if not SRC.is_dir():
        raise SystemExit(f"× 知识库目录不存在：{SRC}")
    if PROGRESS.exists():
        PROGRESS.unlink()
    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    files = sorted(SRC.glob("*.md"))
    log(f"文件 {len(files)} 个，已有缓存 {len(cache)} 条向量")

    out = []
    for f in files:
        text = f.read_text(encoding="utf-8-sig", errors="replace")
        chunks = kbmod.parse_markdown(text)
        todo = [c["text"] for c in chunks if _h(c["text"]) not in cache]
        log(f"· {f.name}：{len(chunks)} 段（待嵌入 {len(todo)}）")

        done = 0
        for i in range(0, len(todo), 4):
            batch = todo[i:i + 4]
            vecs = embed_many(batch)
            for t, v in zip(batch, vecs):
                cache[_h(t)] = v
            done += len(batch)
            CACHE.write_text(json.dumps(cache), encoding="utf-8")
            log(f"    {done}/{len(todo)}")

        rows = [{
            "content": c["text"],
            "section_path": c["section"][:500],
            "content_hash": _h(c["text"]),
            "token_count": max(1, len(c["text"]) // 2),
            "embedding": cache[_h(c["text"])],
        } for c in chunks]
        out.append({
            "name": f.stem,
            "description": f"{_args.tag or f.stem} 品牌知识库（由工作台同步）",
            "content": text,
            "character_count": len(text),
            "word_count": len(text),
            "source_hash": _h(text),
            "chunks": rows,
        })
        log(f"  ✓ {f.name} 完成")

    OUT.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    total = sum(len(k["chunks"]) for k in out)
    log(f"✓ 写出 {OUT}：{len(out)} 个知识库 / {total} 段")


if __name__ == "__main__":
    main()
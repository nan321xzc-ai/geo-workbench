"""配置与路径。所有路径都以项目根为基准，可从任何目录运行。"""

from __future__ import annotations

import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
DATA_DIR = ROOT / "data"
OUT_DIR = ROOT / "out"
SETTINGS_PATH = CONFIG_DIR / "settings.json"
BRANDS_PATH = CONFIG_DIR / "brands.json"
DB_PATH = DATA_DIR / "geo.db"

DEFAULT_SETTINGS = {
    "llm": {
        "provider": "mock",            # mock | openai
        "base_url": "https://api.deepseek.com/v1",
        "api_key": "",
        "model": "deepseek-chat",
        "temperature": 0.3,
        "timeout": 120,
        "max_tokens": 2400,
        "json_mode": True,
    },
    "search": {
        "provider": "mock",            # mock | tavily | ddg
        "api_key": "",
        "max_results": 5,
        "timeout": 25,
    },
    "channels": ["知乎", "小红书", "Reddit"],
    # 每个平台的篇幅区间（字）：知乎要长论证、什么值得买要清单、头条要短资讯
    "channel_words": {
        "知乎": [1500, 2200],
        "什么值得买": [1200, 1800],
        "头条": [900, 1400],
        "小红书": [400, 700],
        "Reddit": [700, 1100],
    },
    # 让模型扩题时允许的语种：国内品牌只出中文；要监控海外市场再加 "en"
    "prompt_langs": ["zh"],
    "draft_words": [800, 1000],
    "geoflow": {
        "base_url": "http://localhost:18080",
        "token": "",
        "author_id": None,
        "category_id": None,
        "timeout": 30,
        # 把缺口推送成 GEOFlow 任务时用的默认 ID；留空则自动从 catalog 取第一个
        "task": {
            "prompt_id": None,
            "title_library_id": None,
            "ai_model_id": None,
            "knowledge_base_ids": [],
            "need_review": 1,
            "with_title": True,
        },
        # 推送文章时挂到哪个任务上；不绑任务的文章在 GEOFlow 里过不了 AI 质检
        "task_id": None,
        # 每个品牌在 GEOFlow 里对应的作者 id
        "author_map": {},
        # 推送后自动排队一次 GEOFlow 的 AI 质检
        "auto_quality": True,
    },
    "brand": None,                     # 默认品牌 key，空则取第一个
    "schedule": {
        "enabled": False,
        "every_hours": 24,
        "next_at": "",
        "last_at": "",
    },
}


def ensure_dirs() -> None:
    for d in (CONFIG_DIR, DATA_DIR, OUT_DIR):
        d.mkdir(parents=True, exist_ok=True)


def _merge(base: dict, patch: dict) -> dict:
    out = dict(base)
    for k, v in (patch or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load_settings() -> dict:
    ensure_dirs()
    raw = {}
    if SETTINGS_PATH.exists():
        try:
            raw = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
        except Exception:
            raw = {}
    cfg = _merge(DEFAULT_SETTINGS, raw)

    llm = cfg["llm"]
    srch = cfg["search"]
    # 环境变量优先，便于 CI / 定时任务里注入密钥，不必写进文件
    llm["provider"] = os.environ.get("GEO_LLM_PROVIDER", llm.get("provider") or "mock")
    llm["api_key"] = os.environ.get("GEO_LLM_API_KEY", llm.get("api_key") or "")
    llm["base_url"] = os.environ.get("GEO_LLM_BASE_URL", llm.get("base_url") or "")
    llm["model"] = os.environ.get("GEO_LLM_MODEL", llm.get("model") or "deepseek-chat")
    srch["provider"] = os.environ.get("GEO_SEARCH_PROVIDER", srch.get("provider") or "mock")
    srch["api_key"] = os.environ.get("GEO_SEARCH_API_KEY", srch.get("api_key") or "")

    gf = cfg.setdefault("geoflow", {})
    gf["base_url"] = os.environ.get("GEOFLOW_BASE_URL", gf.get("base_url") or "")
    gf["token"] = os.environ.get("GEOFLOW_TOKEN", gf.get("token") or "")
    return cfg


def save_settings(cfg: dict) -> None:
    ensure_dirs()
    SETTINGS_PATH.write_text(
        json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def set_setting(dotted: str, value: str) -> dict:
    """支持 `llm.provider=openai` 这种点路径写入。"""
    cfg = load_settings()
    node = cfg
    parts = dotted.split(".")
    for p in parts[:-1]:
        node = node.setdefault(p, {})
    old = node.get(parts[-1])
    if isinstance(old, bool):
        value = value.lower() in ("1", "true", "yes", "on")
    elif isinstance(old, int) and not isinstance(old, bool):
        try:
            value = int(value)
        except ValueError:
            pass
    elif isinstance(old, list):
        value = [s.strip() for s in value.split(",") if s.strip()]
    node[parts[-1]] = value
    save_settings(cfg)
    return cfg


def load_brands() -> dict:
    ensure_dirs()
    if not BRANDS_PATH.exists():
        return {"brands": []}
    try:
        return json.loads(BRANDS_PATH.read_text(encoding="utf-8"))
    except Exception as exc:
        raise SystemExit(f"config/brands.json 解析失败：{exc}")


def save_brands(data: dict) -> None:
    ensure_dirs()
    BRANDS_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
import json
import re
from datetime import datetime
from typing import Any

from . import agent
from .config import get_settings
from .index import get_store
from .llm import SYSTEM_PROMPT, chat


def _log(record: dict) -> None:
    settings = get_settings()
    settings.log_dir.mkdir(parents=True, exist_ok=True)
    record["time"] = datetime.now().isoformat(timespec="seconds")
    with (settings.log_dir / "run.log").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def index_status() -> dict[str, Any]:
    settings = get_settings()
    raw_files = (
        [p for p in settings.data_dir.rglob("*") if p.is_file()]
        if settings.data_dir.exists()
        else []
    )
    return {
        "raw_files": len(raw_files),
        "index_ready": get_store().ready,
        "chunks": len(get_store().chunks),
        "rerank": get_store().rerank_state,
    }


# 片段格式由 ingest 生成：`药材名 字段：正文`，主治段末尾带条目地址
CHUNK_HEAD = re.compile(r"^([一-龥]{2,6})\s+(性味归经|功能|主治)[：:]")
URL_PAT = re.compile(r"https?://[^\s，。]+")


def _entry_urls() -> dict[str, str]:
    """主治片段里带着条目地址，按药材名建索引，供引用面板回溯原文。"""
    urls: dict[str, str] = {}
    for chunk in get_store().chunks:
        match = URL_PAT.search(chunk["text"])
        if not match:
            continue
        head = CHUNK_HEAD.match(chunk["text"])
        if head:
            urls.setdefault(head.group(1), match.group(0))
    return urls


def _build_context(hits: list[dict]) -> str:
    blocks = []
    for i, hit in enumerate(hits, start=1):
        blocks.append(f"[{i}] 来源：{hit['doc']} 第{hit['page']}页\n{hit['text']}")
    return "\n\n".join(blocks)


def _refuse(text: str, tool_calls: list[str], record: dict) -> dict[str, Any]:
    _log({**record, "refused": True, "answer_chars": 0})
    return {"answer": text, "sources": [], "tool_calls": tool_calls, "refused": True}


def answer(question: str) -> dict[str, Any]:
    question = (question or "").strip()
    if not question:
        return {
            "answer": "请输入有效的问题。",
            "sources": [],
            "tool_calls": [],
            "refused": True,
        }

    settings = get_settings()
    store = get_store()
    if not store.ready:
        return {
            "answer": "知识库还没有建立索引。请先在侧边栏点击「构建索引」。",
            "sources": [],
            "tool_calls": ["check_index -> ready=False"],
            "refused": True,
        }

    result = agent.run(question)
    tool_calls = ["check_index -> ready=True", *result["tool_calls"]]
    evidence = result["evidence"]

    if result["direct_answer"]:
        text = result["direct_answer"]
        _log(
            {
                "question": question,
                "route": result["tool_calls"][0],
                "refused": result["refused"],
                "answer_chars": len(text),
            }
        )
        return {
            "answer": text,
            "sources": [],
            "tool_calls": tool_calls,
            "refused": result["refused"],
        }

    if not evidence:
        return _refuse(
            "资料中未找到相关内容。可以换个说法，或补充相关文档后再试。",
            tool_calls,
            {"question": question, "hits": 0, "reason": "low_score"},
        )

    urls = _entry_urls()
    sources = []
    for number, hit in enumerate(evidence, start=1):
        head = CHUNK_HEAD.match(hit["text"])
        herb, field = (head.group(1), head.group(2)) if head else ("", "")
        sources.append(
            {
                "index": number,
                "doc": hit["doc"],
                "page": hit["page"],
                "snippet": hit["text"][:80],
                "text": hit["text"],
                "herb": herb,
                "field": field,
                "url": urls.get(herb, ""),
                "score": round(hit["score"], 3),
            }
        )

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": f"【资料片段】\n{_build_context(evidence)}\n\n【问题】\n{question}",
        },
    ]

    try:
        text = chat(settings, messages)
        tool_calls.append(f"llm(model={settings.llm_model}) -> ok")
    except RuntimeError as exc:
        text = (
            f"（{exc}，当前只展示检索结果）\n\n"
            + "\n\n".join(f"[{i}] {h['text'][:200]}" for i, h in enumerate(evidence, start=1))
        )
        tool_calls.append(f"llm -> unavailable: {exc}")
    except Exception as exc:
        text = f"调用模型失败：{exc}"
        tool_calls.append(f"llm -> error: {exc}")

    _log(
        {
            "question": question,
            "route": result["tool_calls"][0],
            "used": len(evidence),
            "top_score": round(evidence[0]["score"], 3),
            "refused": False,
            "answer_chars": len(text),
        }
    )

    return {"answer": text, "sources": sources, "tool_calls": tool_calls, "refused": False}

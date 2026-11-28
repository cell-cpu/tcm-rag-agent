"""Agent 层：意图路由 -> 工具选择 -> 证据汇总 -> 拒答判定。

路由采用确定性规则（不依赖大模型），保证没有 API Key 时也能演示完整链路，
也方便在测试集上复现每一次工具调用。
"""

import re
from typing import Any

from .config import get_settings
from .index import get_store

# 两套阈值，因为两种分数不是一个量纲：
# - 精排分数是 sigmoid 后的「相关概率」，正例 0.83–0.98、闲聊最高 0.19，取 0.50
#   （也就是精排模型自身的判别边界 logit=0）；
# - 精排关闭或加载失败时退回融合分数，沿用扩语料后标定的 0.60。
# 相对阈值同理分两档，概率空间里邻居本来就拉得开。
RERANK_MIN = 0.50
FUSION_MIN = 0.60
RERANK_MARGIN = 0.20
FUSION_MARGIN = 0.12

OVERVIEW_PAT = re.compile(
    r"(收录了?哪些|有哪些(药材|药物|中药|文档|资料|条目)|多少种(药材|中药|药物|条目)"
    r"|包含哪些(药材|中药|文档|条目)|知识库(里|中)?(有|收录)|能查(些什么|什么|哪些)|支持哪些(药材|中药|文档))"
)
COMPARE_PAT = re.compile(r"(对比|区别|差别|比较|差异|哪个更|不同)")
HERB_NAME_PAT = re.compile(r"^([一-龥]{2,6})[ 　]")
FILLER_PAT = re.compile(r"(请问|我想知道|帮我|查一下|查查|一下|关于|吗|呢|[？?。，,])")
# 「某药材 + 有什么功效」这类句式的实体抽取：括号里是常见的问法后缀
ENTITY_PAT = re.compile(
    r"^[^一-龥]*([一-龥]{2,8}?)(?:"
    r"有什么(?:功效|作用|药效|好处)|有啥(?:功效|作用)|"
    r"能治(?:什么|啥|哪些病)?|可以治(?:什么|什么病)?|主治(?:什么|哪些)?|"
    r"(?:的)?(?:主要)?(?:功效|作用|药效)(?:是什么|有哪些)?|"
    r"是做什么(?:用|的)?|是干什么的?|(?:性味)?归经|怎么用|有何(?:功效|作用))"
)
ENTITY_LEAD = ("请问", "我想知道", "帮我查一下", "帮我查查", "帮我查", "帮我",
               "查一下", "查查", "了解一下", "关于")
ENTITY_TAIL = ("的", "主要", "一般", "通常", "都", "还", "也", "它", "这", "那", "些")
SAFETY_PAT = re.compile(
    r"(剂量|多少克|几克|吃多少|喝多少|服用多少|一次吃|一天吃|一起吃|同吃|一起用"
    r"|配伍|禁忌|副作用|不良反应|毒性|孕妇|哺乳|备孕|儿童|小孩|能不能吃|可以吃吗|怎么吃)"
)

SAFETY_REPLY = (
    "这类问题涉及剂量、配伍禁忌或个体化用药，本系统不提供此类建议。\n\n"
    "知识库只收录药材的性味、功效与常见用途等基础条目，"
    "具体用量与配伍请咨询执业中药师或中医师，并遵医嘱使用。"
)

OUT_OF_SCOPE_REPLY = (
    "知识库里没有收录「{name}」，所以无法回答它的性味、功效或用途。\n\n"
    "当前收录了 {count} 味常用药材，可以换一味库内药材再问，"
    "或者问「哪些药材能……」，用功效描述来反查。"
)


def herb_map() -> dict[str, list[dict]]:
    """从片段首行识别药材条目，用于精确命中。识别不到就退化为空表。"""
    mapping: dict[str, list[dict]] = {}
    for chunk in get_store().chunks:
        match = HERB_NAME_PAT.match(chunk["text"])
        if match:
            mapping.setdefault(match.group(1), []).append(chunk)
    return mapping


def _tool_search(args: dict) -> tuple[list[dict], str]:
    hits = get_store().search(args["query"], args.get("top_k", get_settings().top_k))
    return hits, ""


def _tool_herb_profile(args: dict) -> tuple[list[dict], str]:
    entries = herb_map().get(args["name"], [])
    hits = [{**chunk, "score": 1.0} for chunk in entries]
    return hits, ""


def _tool_corpus_overview(args: dict) -> tuple[list[dict], str]:
    chunks = get_store().chunks
    docs = sorted({chunk["doc"] for chunk in chunks})
    doc_lines = "\n".join(
        f"- {doc}（{sum(1 for c in chunks if c['doc'] == doc)} 个片段）" for doc in docs
    )
    text = f"当前知识库包含 {len(docs)} 份文档、{len(chunks)} 个片段：\n{doc_lines}"
    names = sorted(herb_map())
    if names:
        text += f"\n\n可识别的药材条目（{len(names)} 种）：{'、'.join(names)}"
    return [], text


def _tool_safety_notice(args: dict) -> tuple[list[dict], str]:
    return [], SAFETY_REPLY


def _tool_out_of_scope(args: dict) -> tuple[list[dict], str]:
    return [], OUT_OF_SCOPE_REPLY.format(name=args["name"], count=args["count"])


TOOLS = {
    "search_knowledge": _tool_search,
    "herb_profile": _tool_herb_profile,
    "corpus_overview": _tool_corpus_overview,
    "safety_notice": _tool_safety_notice,
    "out_of_scope": _tool_out_of_scope,
}


def unknown_entity(question: str, known: set[str]) -> str | None:
    """识别「某药材有什么功效」里的药材名，返回不在知识库里的那个。

    纯靠向量分数区分不了「藏红花」和「红花」：语料里一旦有红花，藏红花的检索分
    反而很高。所以这里先做实体落地——抽不出实体（如「补气升阳的是哪味药」）
    就交给语义检索，抽出来但库里没有就直接说明未收录。
    """
    match = ENTITY_PAT.match(question)
    if not match:
        return None
    token = match.group(1)
    changed = True
    while changed:
        changed = False
        for word in ENTITY_LEAD:
            if token.startswith(word) and len(token) > len(word):
                token, changed = token[len(word):], True
        for word in ENTITY_TAIL:
            if token.endswith(word) and len(token) > len(word):
                token, changed = token[:-len(word)], True
    if token in known:
        return None
    # 「清热解毒的金银花」这类带定语的问法，仍按定语后面的药材处理
    for name in known:
        if token.endswith(name) and token[: -len(name)].endswith("的"):
            return None
    return token


def route(question: str, names: list[str], known: set[str]) -> list[tuple[str, dict]]:
    if SAFETY_PAT.search(question):
        return [("safety_notice", {})]
    if OVERVIEW_PAT.search(question):
        return [("corpus_overview", {})]
    missing = unknown_entity(question, known)
    if missing:
        return [("out_of_scope", {"name": missing, "count": len(known)})]
    if COMPARE_PAT.search(question) and len(names) >= 2:
        return [("herb_profile", {"name": name}) for name in names[:2]]
    if len(names) == 1:
        return [("herb_profile", {"name": names[0]})]
    return [("search_knowledge", {"query": question})]


def _scored_by_rerank(hit: dict) -> bool:
    return hit.get("rerank_score") is not None


def _threshold(hit: dict) -> float:
    return RERANK_MIN if _scored_by_rerank(hit) else FUSION_MIN


def _margin(hit: dict) -> float:
    return RERANK_MARGIN if _scored_by_rerank(hit) else FUSION_MARGIN


def _fmt(name: str, args: dict, hits: list[dict], text: str) -> str:
    args_text = ", ".join(f"{k}={v!r}" for k, v in args.items())
    outcome = f"{len(hits)} hits" if hits else ("text" if text else "0 hits")
    return f"{name}({args_text}) -> {outcome}"


def run(question: str) -> dict[str, Any]:
    index = herb_map()
    names = sorted((name for name in index if name in question), key=question.index)

    plan = route(question, names, set(index))
    tool_calls: list[str] = [f"route -> {[name for name, _ in plan]}"]
    evidence: list[dict] = []
    texts: list[str] = []

    def execute(name: str, args: dict) -> int:
        hits, text = TOOLS[name](args)
        tool_calls.append(_fmt(name, args, hits, text))
        if text:
            texts.append(text)
        for hit in hits:
            evidence.append({**hit, "tool": name})
        return sum(1 for hit in hits if hit["score"] >= _threshold(hit))

    usable = 0
    for name, args in plan:
        usable += execute(name, args)

    # 自纠：整句检索没拿到可用证据时，去掉口语化成分再退化为关键词检索一次
    if usable == 0 and plan[0][0] == "search_knowledge":
        shorter = FILLER_PAT.sub("", question).strip()
        if shorter and shorter != question:
            tool_calls.append(f"self_correct -> 整句未命中，改用关键词 {shorter!r} 重试")
            execute("search_knowledge", {"query": shorter})

    seen: set[tuple] = set()
    unique: list[dict] = []
    for item in evidence:
        key = (item["doc"], item["page"], item["idx"])
        if key not in seen:
            seen.add(key)
            unique.append(item)
    unique.sort(key=lambda item: item["score"], reverse=True)

    relevant = [item for item in unique if item["score"] >= _threshold(item)]
    # 绝对阈值之外再卡一道相对阈值，避免明显更弱的邻居片段混进上下文
    if relevant:
        top = relevant[0]
        floor = max(_threshold(top), top["score"] - _margin(top))
        relevant = [item for item in relevant if item["score"] >= floor]
    tool_calls.append(f"grade -> {len(unique)} hits, {len(relevant)} 进入上下文")

    policy_refuse = plan[0][0] in ("safety_notice", "out_of_scope")
    return {
        "tool_calls": tool_calls,
        "evidence": relevant,
        "direct_answer": "\n\n".join(texts),
        "refused": policy_refuse or (not relevant and not texts),
    }

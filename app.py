import streamlit as st

from src.config import get_settings
from src.index import get_store, rebuild_store
from src.pipeline import answer, index_status

RERANK_LABELS = {
    "on": "已加载",
    "idle": "待加载（首次检索或点下方按钮）",
    "off": "已关闭（RERANK=off）",
    "unavailable": "加载失败，已退回混合排序",
}


def render_sources(sources: list[dict]) -> None:
    if not sources:
        return
    st.markdown("**出处**")
    for source in sources:
        title = f"[{source['index']}] "
        title += f"{source['herb']} · {source['field']}" if source["herb"] else source["doc"]
        title += f"（相关度 {source['score']:.2f}）"
        with st.expander(title):
            st.markdown(source["text"])
            if source["url"]:
                st.markdown(f"条目地址：{source['url']}")
            else:
                st.caption(f"文档：{source['doc']} 第 {source['page']} 页")


def render_tools(tool_calls: list[str]) -> None:
    if not tool_calls:
        return
    with st.expander("工具调用记录"):
        for call in tool_calls:
            st.code(call, language="text")


st.set_page_config(page_title="中药材知识问答智能体", layout="wide")

settings = get_settings()
store = get_store()

# 云端每次重启都是干净容器，data/index 不入库，进页面先自动建一次索引
status = index_status()
if status["chunks"] == 0 and status["raw_files"] > 0 and not st.session_state.get("auto_build_tried"):
    st.session_state.auto_build_tried = True
    with st.spinner("首次运行：下载向量模型并构建索引，大约需要一分钟..."):
        try:
            rebuild_store()
            st.rerun()
        except Exception as exc:
            st.error(f"自动构建索引失败：{exc}")

with st.sidebar:
    st.subheader("知识库")
    status = index_status()
    st.metric("文档数", status["raw_files"])
    st.metric("片段数", status["chunks"])

    if st.button("构建索引", type="primary", use_container_width=True):
        try:
            with st.spinner("正在解析文档并生成向量..."):
                stats = rebuild_store()
            st.success(f"完成：{stats['docs']} 个文档，{stats['chunks']} 个片段")
            st.rerun()
        except Exception as exc:
            st.error(f"构建失败：{exc}")

    st.caption(f"精排模型：{RERANK_LABELS.get(status['rerank'], status['rerank'])}")
    if status["rerank"] == "idle":
        if st.button("加载精排模型", use_container_width=True):
            with st.spinner("正在加载精排模型，首次使用需要下载约 570MB 权重..."):
                state = store.warm_rerank()
            if state == "on":
                st.success("精排模型已就绪")
            else:
                st.error(f"加载失败：{store.rerank_error}")
            st.rerun()

    st.divider()
    st.caption(f"对话模型：{settings.llm_model}")
    st.caption(f"向量模型：{settings.embed_model}")
    if not settings.llm_api_key:
        st.warning("未配置 LLM_API_KEY，当前只显示检索结果")

st.title("中药材知识问答智能体")
st.caption("基于本地知识库的检索增强问答，回答附带原文出处。")

if "messages" not in st.session_state:
    st.session_state.messages = []

for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])
        render_sources(message.get("sources", []))
        render_tools(message.get("tool_calls", []))

question = st.chat_input("输入问题，例如：黄芪的功效是什么？")
if question:
    st.session_state.messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)

    with st.chat_message("assistant"):
        with st.spinner("检索中..."):
            result = answer(question)
        st.markdown(result["answer"])
        render_sources(result["sources"])
        render_tools(result["tool_calls"])

    st.session_state.messages.append(
        {
            "role": "assistant",
            "content": result["answer"],
            "sources": result["sources"],
            "tool_calls": result["tool_calls"],
        }
    )

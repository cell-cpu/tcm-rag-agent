import requests

from .config import Settings

SYSTEM_PROMPT = """你是中药材知识问答助手，只能依据给定的【资料片段】回答。
规则：
1. 资料中没有的信息，直接回答"资料中未找到相关内容"，不得推测或补充常识。
2. 回答中用 [编号] 标注依据的片段编号。
3. 不提供处方、剂量建议或个体化用药指导。
4. 用简洁的中文回答，先说结论后说依据。"""


def chat(settings: Settings, messages: list[dict], temperature: float = 0.2, timeout: int = 90) -> str:
    if not settings.llm_api_key:
        raise RuntimeError("未配置 LLM_API_KEY")

    response = requests.post(
        f"{settings.llm_base_url.rstrip('/')}/chat/completions",
        headers={
            "Authorization": f"Bearer {settings.llm_api_key}",
            "Content-Type": "application/json",
        },
        json={
            "model": settings.llm_model,
            "messages": messages,
            "temperature": temperature,
            "stream": False,
        },
        timeout=timeout,
    )
    try:
        response.raise_for_status()
    except requests.HTTPError as exc:
        hints = {
            401: "LLM_API_KEY 无效或已过期",
            402: "账户余额不足",
            404: "LLM_BASE_URL 或 LLM_MODEL 填写有误",
            429: "请求过于频繁，请稍后再试",
        }
        raise RuntimeError(
            f"模型接口返回 {response.status_code}，{hints.get(response.status_code, '请检查网络与接口配置')}"
        ) from exc
    return response.json()["choices"][0]["message"]["content"]

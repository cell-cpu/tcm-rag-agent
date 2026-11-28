import os
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SECRET_KEYS = (
    "LLM_BASE_URL",
    "LLM_API_KEY",
    "LLM_MODEL",
    "EMBED_BACKEND",
    "EMBED_MODEL",
    "TOP_K",
    "RERANK",
    "RERANK_MODEL",
    "HF_ENDPOINT",
)


def _load_streamlit_secrets() -> None:
    """部署在 Streamlit Cloud 时配置放在应用的 secrets 里，命令行脚本下无副作用。"""
    st = sys.modules.get("streamlit")
    if st is None:
        return
    try:
        for key in SECRET_KEYS:
            if key in st.secrets:
                os.environ.setdefault(key, str(st.secrets[key]))
    except Exception:
        pass


# 必须在 fastembed / huggingface_hub 导入前设置端点
_load_streamlit_secrets()

# 国内网络访问 HuggingFace 经常超时，默认走镜像；云端可在 secrets 里设 HF_ENDPOINT 覆盖
os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


@dataclass(frozen=True)
class Settings:
    llm_base_url: str
    llm_api_key: str
    llm_model: str
    embed_model: str
    embed_backend: str
    top_k: int
    rerank_enabled: bool
    rerank_model: str
    data_dir: Path
    index_dir: Path
    log_dir: Path


def get_settings() -> Settings:
    _load_dotenv(ROOT / ".env")
    return Settings(
        llm_base_url=os.getenv("LLM_BASE_URL", "https://api.deepseek.com/v1"),
        llm_api_key=os.getenv("LLM_API_KEY", ""),
        llm_model=os.getenv("LLM_MODEL", "deepseek-chat"),
        embed_model=os.getenv("EMBED_MODEL", "BAAI/bge-small-zh-v1.5"),
        embed_backend=os.getenv("EMBED_BACKEND", "fastembed"),
        top_k=int(os.getenv("TOP_K", "5")),
        rerank_enabled=os.getenv("RERANK", "on").strip().lower() not in ("0", "off", "false", "no"),
        rerank_model=os.getenv("RERANK_MODEL", "BAAI/bge-reranker-v2-m3-int8"),
        data_dir=ROOT / "data" / "raw",
        index_dir=ROOT / "data" / "index",
        log_dir=ROOT / "logs",
    )

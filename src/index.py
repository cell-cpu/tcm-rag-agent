import json
from functools import lru_cache
from math import exp
from pathlib import Path

import faiss
import numpy as np
from fastembed import TextEmbedding
from fastembed.rerank.cross_encoder import TextCrossEncoder

from .config import ROOT, get_settings
from .ingest import build_chunks

INDEX_FILE = "faiss.index"
META_FILE = "chunks.json"

# 向量召回池与关键词融合权重：功效反查类问题的措辞与原文高度重合，
# 只靠向量时短片段会被稀释（「健脾益气、燥湿利水」的白术一度排到第 19 位）。
CANDIDATES = 20
LEX_WEIGHT = 0.20
# cross-encoder 是逐对推理，20 条在 CPU 上要 3 秒；融合排序的前 12 条已覆盖
# 全部正例（功效反查的正例最差也排在第 5），只精排这一段，延迟降到 1.5 秒左右。
RERANK_POOL = 12


def _sigmoid(x: float) -> float:
    """把精排模型的 logit 压到 0–1，作为「片段与问题相关」的概率。"""
    if x >= 0:
        return 1.0 / (1.0 + exp(-x))
    z = exp(x)
    return z / (1.0 + z)


def _bigrams(text: str) -> set[str]:
    han = [ch for ch in text if "一" <= ch <= "龥"]
    return {a + b for a, b in zip(han, han[1:])}


def _lexical_score(query_grams: set[str], text: str) -> float:
    """查询字二元组被片段覆盖的比例，作为关键词侧的相似度。"""
    if not query_grams:
        return 0.0
    return len(query_grams & _bigrams(text)) / len(query_grams)


class VectorStore:
    def __init__(
        self,
        index_dir: Path,
        model_name: str,
        rerank_model: str = "",
        rerank_enabled: bool = True,
    ):
        self.index_dir = index_dir
        self.model_name = model_name
        self.rerank_model = rerank_model
        self.rerank_requested = rerank_enabled and bool(rerank_model)
        self._model: TextEmbedding | None = None
        self._reranker: TextCrossEncoder | None = None
        self._rerank_error = ""
        self._index: faiss.Index | None = None
        self._chunks: list[dict] = []

    @property
    def ready(self) -> bool:
        return self._index is not None and bool(self._chunks)

    @property
    def rerank_state(self) -> str:
        """on（已加载）/ idle（开了但还没用过）/ off（配置关闭）/ unavailable（加载失败）。"""
        if not self.rerank_requested:
            return "off"
        if self._rerank_error:
            return "unavailable"
        return "on" if self._reranker is not None else "idle"

    @property
    def rerank_error(self) -> str:
        return self._rerank_error

    def _get_reranker(self) -> TextCrossEncoder | None:
        """LOAD 失败（首次下载超时、磁盘满）时降级回融合排序，不影响问答。"""
        if not self.rerank_requested or self._rerank_error:
            return None
        if self._reranker is None:
            try:
                self._reranker = TextCrossEncoder(
                    model_name=self.rerank_model,
                    cache_dir=str(ROOT / "data" / "models"),
                    cuda=False,
                )
            except Exception as exc:
                self._rerank_error = str(exc)
                return None
        return self._reranker

    def warm_rerank(self) -> str:
        """提前加载精排模型，避免首次检索时才现下载 570MB 权重。"""
        self._get_reranker()
        return self.rerank_state

    @property
    def chunks(self) -> list[dict]:
        return self._chunks

    def _embedder(self) -> TextEmbedding:
        if self._model is None:
            self._model = TextEmbedding(
                model_name=self.model_name,
                cache_dir=str(ROOT / "data" / "models"),
            )
        return self._model

    def _encode(self, texts: list[str]) -> np.ndarray:
        vectors = np.array(list(self._embedder().embed(texts)), dtype="float32")
        faiss.normalize_L2(vectors)
        return vectors

    def load(self) -> bool:
        index_path = self.index_dir / INDEX_FILE
        meta_path = self.index_dir / META_FILE
        if not index_path.exists() or not meta_path.exists():
            return False
        # faiss 的原生文件接口在中文路径下会报 Illegal byte sequence，改用内存序列化
        self._index = faiss.deserialize_index(np.frombuffer(index_path.read_bytes(), dtype="uint8"))
        self._chunks = json.loads(meta_path.read_text(encoding="utf-8"))
        return True

    def build(self) -> dict:
        chunks = build_chunks(get_settings().data_dir)
        if not chunks:
            raise ValueError("data/raw 下没有可用的文档（支持 .txt/.md/.pdf）")

        vectors = self._encode([c.text for c in chunks])
        index = faiss.IndexFlatIP(vectors.shape[1])
        index.add(vectors)

        self.index_dir.mkdir(parents=True, exist_ok=True)
        (self.index_dir / INDEX_FILE).write_bytes(faiss.serialize_index(index).tobytes())
        (self.index_dir / META_FILE).write_text(
            json.dumps([c.to_dict() for c in chunks], ensure_ascii=False, indent=1),
            encoding="utf-8",
        )

        self._index = index
        self._chunks = [c.to_dict() for c in chunks]
        return {"chunks": len(chunks), "docs": len({c.doc for c in chunks})}

    def search(self, query: str, top_k: int = 5, lex_weight: float = LEX_WEIGHT) -> list[dict]:
        """两阶段检索：向量 + 关键词融合召回 20 条，再用 cross-encoder 精排取 top_k。

        精排解决的是「说法不同但意思相同」——字二元组只认字面重合，
        问「身上没劲、吃什么都不消化」时白术的关键词分是 0，只有精排能救。
        """
        if not self.ready:
            return []
        vector = self._encode([query])
        pool = min(max(top_k, CANDIDATES), len(self._chunks))
        scores, ids = self._index.search(vector, pool)
        grams = _bigrams(query)
        hits = []
        for score, i in zip(scores[0], ids[0]):
            if i < 0:
                continue
            chunk = dict(self._chunks[int(i)])
            lexical = _lexical_score(grams, chunk["text"])
            chunk["vector_score"] = round(float(score), 3)
            chunk["lexical"] = round(lexical, 3)
            chunk["score"] = float(score) + lex_weight * lexical
            chunk["fusion_score"] = round(chunk["score"], 3)
            hits.append(chunk)
        hits.sort(key=lambda item: item["score"], reverse=True)

        reranker = self._get_reranker()
        if reranker is not None:
            head = hits[:RERANK_POOL]
            try:
                ranked = list(reranker.rerank(query, [hit["text"] for hit in head]))
            except Exception as exc:
                self._rerank_error = str(exc)
                ranked = []
            if len(ranked) == len(head):
                for hit, logit in zip(head, ranked):
                    hit["rerank_score"] = round(float(logit), 3)
                    hit["score"] = _sigmoid(float(logit))
                head.sort(key=lambda item: item["score"], reverse=True)
                hits = head + hits[RERANK_POOL:]

        return hits[:top_k]


@lru_cache(maxsize=1)
def get_store() -> VectorStore:
    settings = get_settings()
    store = VectorStore(
        settings.index_dir,
        settings.embed_model,
        rerank_model=settings.rerank_model,
        rerank_enabled=settings.rerank_enabled,
    )
    store.load()
    return store


def rebuild_store() -> dict:
    settings = get_settings()
    store = VectorStore(
        settings.index_dir,
        settings.embed_model,
        rerank_model=settings.rerank_model,
        rerank_enabled=settings.rerank_enabled,
    )
    stats = store.build()
    get_store.cache_clear()
    return stats

"""本地医疗知识库 RAG 检索工具。"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import faiss
import numpy as np
from openai import AsyncOpenAI
from pydantic import BaseModel, Field

from agents import RunContextWrapper, function_tool

from config.settings import Settings, get_settings

logger = logging.getLogger(__name__)

CHUNK_SIZE = 400
CHUNK_OVERLAP = 80


class SearchGuidelinesInput(BaseModel):
    """检索本地医疗指南的参数。"""

    query: str = Field(description="需要检索的医学问题或关键词")
    top_k: int = Field(default=3, description="返回的文档片段数量，默认 3")


class MedicalRAGIndex:
    """基于 FAISS 的本地医疗知识索引。"""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._client = AsyncOpenAI(
            api_key=self.settings.api_key,
            base_url=self.settings.base_url,
        )
        self._index: faiss.IndexFlatIP | None = None
        self._chunks: list[str] = []
        self._sources: list[str] = []
        self._dim: int | None = None
        self._built = False

    def _load_documents(self) -> list[tuple[str, str]]:
        docs: list[tuple[str, str]] = []
        knowledge_dir = self.settings.knowledge_dir
        if not knowledge_dir.exists():
            logger.warning("知识库目录不存在: %s", knowledge_dir)
            return docs

        for path in sorted(knowledge_dir.glob("*.txt")):
            text = path.read_text(encoding="utf-8").strip()
            if text:
                docs.append((path.name, text))
        return docs

    @staticmethod
    def _split_text(text: str, source: str) -> list[tuple[str, str]]:
        chunks: list[tuple[str, str]] = []
        start = 0
        while start < len(text):
            end = min(start + CHUNK_SIZE, len(text))
            chunk = text[start:end].strip()
            if chunk:
                chunks.append((source, chunk))
            if end >= len(text):
                break
            start = max(end - CHUNK_OVERLAP, start + 1)
        return chunks

    async def _embed(self, texts: list[str]) -> np.ndarray:
        response = await self._client.embeddings.create(
            model=self.settings.embedding_model,
            input=texts,
        )
        vectors = np.array(
            [item.embedding for item in response.data],
            dtype=np.float32,
        )
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        norms = np.where(norms == 0, 1, norms)
        return vectors / norms

    async def build(self) -> None:
        if self._built:
            return

        documents = self._load_documents()
        if not documents:
            logger.warning("未找到可用的医疗知识文档，RAG 索引为空。")
            self._built = True
            return

        all_chunks: list[tuple[str, str]] = []
        for source, text in documents:
            all_chunks.extend(self._split_text(text, source))

        texts = [chunk for _, chunk in all_chunks]
        embeddings = await self._embed(texts)
        self._dim = embeddings.shape[1]
        self._index = faiss.IndexFlatIP(self._dim)
        self._index.add(embeddings)
        self._chunks = texts
        self._sources = [source for source, _ in all_chunks]
        self._built = True
        logger.info("RAG 索引构建完成，共 %d 个片段。", len(self._chunks))

    async def search(self, query: str, top_k: int = 3) -> list[dict[str, str]]:
        await self.build()
        if not self._index or not self._chunks:
            return []

        query_vec = await self._embed([query])
        k = min(top_k, len(self._chunks))
        scores, indices = self._index.search(query_vec, k)

        results: list[dict[str, str]] = []
        for score, idx in zip(scores[0], indices[0]):
            if idx < 0:
                continue
            results.append(
                {
                    "source": self._sources[idx],
                    "content": self._chunks[idx],
                    "score": f"{float(score):.4f}",
                }
            )
        return results


_rag_index: MedicalRAGIndex | None = None


def get_rag_index() -> MedicalRAGIndex:
    global _rag_index
    if _rag_index is None:
        _rag_index = MedicalRAGIndex()
    return _rag_index


@function_tool(strict_mode=False)
async def search_guidelines(ctx: RunContextWrapper[None], query: str, top_k: int = 3) -> str:
    """检索本地医疗知识库中的指南与文档片段，用于辅助临床决策参考。"""
    index = get_rag_index()
    results = await index.search(query=query, top_k=top_k)
    if not results:
        return "未在本地知识库中找到相关内容，请结合网络搜索或临床经验判断。"
    return json.dumps(results, ensure_ascii=False, indent=2)

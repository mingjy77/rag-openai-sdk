"""快速回答：绕过 Agent 工具循环，单次 LLM 调用。"""

from __future__ import annotations

import json
import logging
from typing import Any, Callable

from openai import AsyncOpenAI

from config.settings import Settings, get_settings
from core.timing import StageTimer
from tools.rag import get_rag_index

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[str], None]

QUICK_SYSTEM_PROMPT = """你是一名医疗咨询助手。请基于提供的本地知识库片段回答用户问题。

要求：
1. 简洁、结构化，优先给出可操作建议。
2. 若知识库无相关内容，基于通用医学常识简要回答，并说明「建议线下就医确认」。
3. 末尾注明：仅供参考，不能替代专业医疗诊断与线下就医。
4. 不要编造具体的药品剂量或诊断结论。"""


async def chat_quick(
    client: AsyncOpenAI,
    user_input: str,
    settings: Settings | None = None,
    on_progress: ProgressCallback | None = None,
    timer: StageTimer | None = None,
) -> str:
    """快速模式：预检索 RAG + 单次 LLM，无 Agent 工具循环。"""
    settings = settings or get_settings()
    timer = timer or StageTimer()

    def _progress(msg: str) -> None:
        if on_progress:
            on_progress(msg)
        logger.info("[quick] %s", msg)

    _progress("快速模式：检索本地知识库…")
    rag_results = await get_rag_index().search(user_input, top_k=3)
    timer.mark("RAG 预检索")

    rag_block = "（本地知识库无匹配内容）"
    if rag_results:
        rag_block = json.dumps(rag_results, ensure_ascii=False, indent=2)

    _progress("快速模式：生成回答（单次 LLM，无工具调用）…")
    response = await client.chat.completions.create(
        model=settings.quick_model,
        messages=[
            {"role": "system", "content": QUICK_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    f"用户问题：{user_input}\n\n"
                    f"本地知识库检索结果：\n{rag_block}"
                ),
            },
        ],
        temperature=0.3,
        max_tokens=1024,
    )
    timer.mark(f"LLM ({settings.quick_model})")

    reply = (response.choices[0].message.content or "").strip()
    if not reply:
        reply = "未能生成有效回复，请重试或切换到「完整 Agent 模式」。"
    return reply


async def prefetch_rag_context(query: str, top_k: int = 3) -> str:
    """为完整 Agent 模式预注入 RAG 上下文，减少 tool-call 往返。"""
    results = await get_rag_index().search(query, top_k=top_k)
    if not results:
        return ""
    return json.dumps(results, ensure_ascii=False, indent=2)

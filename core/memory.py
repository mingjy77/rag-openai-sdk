"""会话滑动窗口与自动摘要压缩。"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any

from openai import AsyncOpenAI

from config.settings import Settings, get_settings

logger = logging.getLogger(__name__)

# 延迟导入避免循环依赖
def _strip_images_from_history(history: list[Any]) -> list[Any]:
    from core.router import EntryRouter
    return EntryRouter.sanitize_history_for_text_agent(history)


def _extract_text(item: Any) -> str:
    """从 SDK 输入项中提取可读文本。"""
    if isinstance(item, str):
        return item
    if isinstance(item, dict):
        role = item.get("role", "")
        content = item.get("content", "")
        if isinstance(content, str):
            prefix = f"[{role}] " if role else ""
            return prefix + content
        if isinstance(content, list):
            parts: list[str] = []
            for block in content:
                if isinstance(block, dict):
                    if block.get("type") in ("input_text", "text", "output_text"):
                        parts.append(str(block.get("text", "")))
                    elif block.get("type") in ("input_image", "image_url", "image"):
                        parts.append("[图片内容]")
            prefix = f"[{role}] " if role else ""
            return prefix + " ".join(parts)
    return str(item)


@dataclass
class MemoryState:
    """跨轮次维护的摘要状态。"""

    summary: str = ""
    compressed_turns: int = 0


class ConversationMemoryManager:
    """当对话轮数超过阈值时，对早期历史进行摘要并裁剪。"""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.state = MemoryState()
        self._pending_trimmed: list[Any] | None = None
        self._client = AsyncOpenAI(
            api_key=self.settings.api_key,
            base_url=self.settings.base_url,
        )

    @staticmethod
    def _count_user_turns(history: list[Any]) -> int:
        count = 0
        for item in history:
            if isinstance(item, dict) and item.get("role") == "user":
                count += 1
            elif isinstance(item, str):
                count += 1
        return count

    async def _summarize(self, turns: list[Any]) -> str:
        dialogue = "\n".join(_extract_text(t) for t in turns if _extract_text(t))
        if not dialogue.strip():
            return ""

        prompt = (
            "你是一名医疗病历整理助手。请将以下早期问诊对话压缩为简洁的「历史病历摘要」，"
            "保留：主诉、关键症状、已提及的检查/用药、过敏史等重要信息。"
            "不要添加未出现的内容。\n\n"
            f"{dialogue}"
        )
        try:
            response = await self._client.chat.completions.create(
                model=self.settings.summary_model,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.2,
            )
            return (response.choices[0].message.content or "").strip()
        except Exception as exc:
            logger.warning("摘要生成失败，将仅裁剪历史: %s", exc)
            return dialogue[:2000]

    def build_instructions_suffix(self) -> str:
        if not self.state.summary:
            return ""
        return (
            f"\n\n## 历史病历摘要（系统自动压缩）\n{self.state.summary}\n"
            "请结合以上摘要理解当前对话上下文。"
        )

    async def maybe_compress(self, history: list[Any]) -> list[Any]:
        """若轮数超过阈值，摘要前 N 轮并返回裁剪后的历史。"""
        turn_count = self._count_user_turns(history)
        threshold = self.settings.memory_turn_threshold
        summarize_n = self.settings.memory_summarize_turns

        if turn_count <= threshold:
            return history

        # 按 user 轮次定位需摘要的边界
        user_seen = 0
        cut_index = 0
        for i, item in enumerate(history):
            if isinstance(item, dict) and item.get("role") == "user":
                user_seen += 1
            elif isinstance(item, str):
                user_seen += 1
            if user_seen >= summarize_n:
                cut_index = i + 1
                break

        if cut_index <= 0:
            return history

        to_summarize = history[:cut_index]
        remaining = history[cut_index:]

        new_summary = await self._summarize(to_summarize)
        if new_summary:
            if self.state.summary:
                self.state.summary = (
                    f"{self.state.summary}\n\n---\n\n{new_summary}"
                )
            else:
                self.state.summary = new_summary
            self.state.compressed_turns += summarize_n
            logger.info(
                "已压缩 %d 轮对话，当前摘要长度 %d",
                summarize_n,
                len(self.state.summary),
            )

        return remaining

    def session_input_callback(self, history: list[Any], new_input: list[Any]) -> list[Any]:
        """RunConfig.session_input_callback 同步包装（压缩在 run 前异步完成）。"""
        trimmed = list(history)
        if self._pending_trimmed is not None:
            trimmed = self._pending_trimmed
            self._pending_trimmed = None
        safe_history = _strip_images_from_history(trimmed)
        return safe_history + list(new_input)

    async def prepare_for_run(self, history: list[Any]) -> None:
        """在 Runner.run 之前异步执行压缩。"""
        self._pending_trimmed = await self.maybe_compress(history)

    def debug_state(self) -> dict[str, Any]:
        return {
            "summary": self.state.summary,
            "compressed_turns": self.state.compressed_turns,
        }

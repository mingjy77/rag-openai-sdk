"""用户输入路由：检测多模态消息并选择起始 Agent。"""

from __future__ import annotations

from typing import Any

IMAGE_CONTENT_TYPES = frozenset(
    {
        "input_image",
        "image",
        "image_url",
        "image_file",
    }
)

class EntryRouter:
    """拦截用户输入，检测是否包含图片，决定首发 Agent。"""

    @staticmethod
    def _content_has_image(content: Any) -> bool:
        if not isinstance(content, list):
            return False
        for block in content:
            if not isinstance(block, dict):
                continue
            block_type = block.get("type", "")
            if block_type in IMAGE_CONTENT_TYPES:
                return True
            if block_type == "image_url" or "image_url" in block:
                return True
        return False

    @classmethod
    def has_image(cls, user_input: str | list[Any]) -> bool:
        """检测输入是否包含图片（多模态）。"""
        if isinstance(user_input, str):
            lowered = user_input.lower()
            if "data:image/" in lowered:
                return True
            if "image_url" in lowered and "http" in lowered:
                return True
            return False

        if not isinstance(user_input, list):
            return False

        for item in user_input:
            if isinstance(item, str):
                if cls.has_image(item):
                    return True
                continue
            if not isinstance(item, dict):
                continue

            content = item.get("content")
            if cls._content_has_image(content):
                return True

            item_type = item.get("type", "")
            if item_type in IMAGE_CONTENT_TYPES:
                return True

        return False

    @classmethod
    def strip_images_for_text_agent(cls, user_input: str | list[Any]) -> str | list[Any]:
        """为不支持视觉的 main_agent 剥离图片，仅保留文本描述占位。"""
        if isinstance(user_input, str):
            return user_input

        cleaned: list[Any] = []
        for item in user_input:
            if isinstance(item, str):
                cleaned.append(item)
                continue
            if not isinstance(item, dict):
                cleaned.append(item)
                continue

            content = item.get("content")
            if isinstance(content, list):
                text_parts: list[str] = []
                for block in content:
                    if isinstance(block, dict):
                        if block.get("type") in ("input_text", "text", "output_text"):
                            text_parts.append(str(block.get("text", "")))
                        elif block.get("type") in IMAGE_CONTENT_TYPES:
                            text_parts.append("[用户上传了医学影像，已由视觉 Agent 解析]")
                new_item = dict(item)
                new_item["content"] = " ".join(text_parts).strip() or "[医学影像已解析]"
                cleaned.append(new_item)
            else:
                cleaned.append(item)
        return cleaned

    @classmethod
    def sanitize_history_for_text_agent(cls, history: list[Any]) -> list[Any]:
        """从 Session 历史中剥离图片，防止非 VLM 模型（如 DeepSeek）收到 image_url。"""
        if not history:
            return history
        result: list[Any] = []
        for item in history:
            if (
                isinstance(item, dict)
                and item.get("role") == "user"
                and cls._content_has_image(item.get("content"))
            ):
                stripped = cls.strip_images_for_text_agent([item])
                if isinstance(stripped, list):
                    result.extend(stripped)
                else:
                    result.append(stripped)
            else:
                result.append(item)
        return result

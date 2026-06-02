"""多模态输入构建：供 CLI 与 Web UI 共用。"""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any


def build_image_input(image_path: str, prompt: str) -> list[dict[str, Any]]:
    """从本地图片路径构建 Chat Completions 多模态消息。"""
    path = Path(image_path)
    suffix = path.suffix.lower().lstrip(".")
    mime = {"jpg": "jpeg", "jpeg": "jpeg", "png": "png", "gif": "gif", "webp": "webp"}.get(
        suffix, suffix
    )
    data = base64.standard_b64encode(path.read_bytes()).decode("ascii")
    return _wrap_multimodal(prompt, mime, data)


def build_image_input_from_bytes(data: bytes, prompt: str, mime: str = "png") -> list[dict[str, Any]]:
    """从上传字节构建多模态消息。"""
    encoded = base64.standard_b64encode(data).decode("ascii")
    return _wrap_multimodal(prompt, mime, encoded)


def _wrap_multimodal(prompt: str, mime: str, b64_data: str) -> list[dict[str, Any]]:
    url = f"data:image/{mime};base64,{b64_data}"
    return [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": url}},
            ],
        }
    ]

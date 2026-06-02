"""全局配置：硅基流动 API 端点与模型名称。"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parent.parent
KNOWLEDGE_DIR = PROJECT_ROOT / "医疗知识文档"


@dataclass
class Settings:
    api_key: str = field(default_factory=lambda: os.getenv("SILICONFLOW_API_KEY", ""))
    base_url: str = "https://api.siliconflow.cn/v1"

    vision_model: str = "Qwen/Qwen3-VL-8B-Instruct"
    main_model: str = "deepseek-ai/DeepSeek-V4-Pro"
    quick_model: str = "Qwen/Qwen2.5-7B-Instruct"
    embedding_model: str = "Qwen/Qwen3-Embedding-8B"
    summary_model: str = "Qwen/Qwen2.5-7B-Instruct"

    knowledge_dir: Path = KNOWLEDGE_DIR
    websearch_mcp_url: str | None = field(
        default_factory=lambda: os.getenv("WEBSEARCH_MCP_URL") or None
    )

    memory_turn_threshold: int = 10
    memory_summarize_turns: int = 6

    def validate(self) -> None:
        if not self.api_key:
            raise ValueError(
                "未设置 SILICONFLOW_API_KEY，请在 .env 中配置或导出环境变量。"
            )


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings

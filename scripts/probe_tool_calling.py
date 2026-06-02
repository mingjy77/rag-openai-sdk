"""探测硅基流动各模型 tool calling 兼容性。"""
import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv
from openai import AsyncOpenAI

load_dotenv()

client = AsyncOpenAI(
    api_key=os.getenv("SILICONFLOW_API_KEY"),
    base_url="https://api.siliconflow.cn/v1",
)

TOOL = {
    "type": "function",
    "function": {
        "name": "transfer_to_main_agent",
        "description": "移交给主控",
        "parameters": {"type": "object", "properties": {}, "required": []},
    },
}


async def probe(model: str) -> str:
    try:
        r = await client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": "说你好，如需移交可调用工具"}],
            tools=[TOOL],
            max_tokens=100,
            temperature=0.7,
        )
        m = r.choices[0].message
        content = (m.content or "")[:80]
        return f"content={content!r} tool_calls={bool(m.tool_calls)}"
    except Exception as exc:
        return f"ERR: {exc}"


async def main() -> None:
    models = [
        "Qwen/Qwen3-VL-8B-Instruct",
        "Qwen/Qwen2.5-VL-3B-Instruct",
        "deepseek-ai/DeepSeek-V4-Pro",
        "Qwen/Qwen2.5-7B-Instruct",
    ]
    for model in models:
        print(model, "=>", await probe(model))


if __name__ == "__main__":
    asyncio.run(main())

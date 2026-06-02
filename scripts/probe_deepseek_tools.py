"""探测 DeepSeek + MCP tools 的 API 延迟。"""
import asyncio
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv
from openai import AsyncOpenAI

load_dotenv()

client = AsyncOpenAI(
    api_key=os.getenv("SILICONFLOW_API_KEY"),
    base_url="https://api.siliconflow.cn/v1",
)

SEARCH_TOOL = {
    "type": "function",
    "function": {
        "name": "search",
        "description": "Search the web",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "engines": {"type": "array", "items": {"type": "string"}},
                "limit": {"type": "number"},
            },
            "required": ["query"],
        },
    },
}


async def main() -> None:
    t0 = time.time()
    r = await client.chat.completions.create(
        model="deepseek-ai/DeepSeek-V4-Pro",
        messages=[{"role": "user", "content": "调用 search 工具 query=hypertension engines=bing limit=2"}],
        tools=[SEARCH_TOOL],
        max_tokens=200,
    )
    print(f"elapsed={time.time()-t0:.1f}s")
    m = r.choices[0].message
    print("content:", (m.content or "")[:100])
    print("tool_calls:", m.tool_calls)


if __name__ == "__main__":
    asyncio.run(main())

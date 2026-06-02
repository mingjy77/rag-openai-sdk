"""快速 MCP 搜索对话测试。"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from main import MedicalAgentSystem


async def main() -> None:
    system = MedicalAgentSystem(session_id="mcp_search_quick", enable_mcp=True)
    await system.initialize()
    query = (
        "必须且仅调用一次 search 工具，参数 query='hypertension WHO'、"
        "engines=['bing']、limit=2，然后根据返回结果用一句话总结。"
    )
    print("开始 MCP 搜索对话...", flush=True)
    result = await asyncio.wait_for(system.chat(query), timeout=150)
    reply = result.reply
    print(f"完成，回复长度 {len(reply)}")
    print(f"[耗时] {result.timer.summary_inline()}")
    print(reply[:800])
    await system.shutdown()


if __name__ == "__main__":
    asyncio.run(main())

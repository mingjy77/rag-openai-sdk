"""调试 MCP + Runner 卡住位置。"""
import asyncio
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agents import RunConfig, Runner, SQLiteSession

from main import setup_siliconflow_client
from core.agents_factory import build_agents
from tools.mcp_search import MCPSearchManager


async def main() -> None:
    client = setup_siliconflow_client()
    mgr = MCPSearchManager()
    await mgr.connect()
    print("mcp ok", flush=True)
    va, ma = build_agents(client, mcp_server=mgr.server)
    session = SQLiteSession("debug_mcp_run")
    q = "调用 search(query='hypertension', engines=['bing'], limit=2) 后一句话总结"
    print("run start", flush=True)
    t0 = time.time()
    result = await asyncio.wait_for(
        Runner.run(ma, q, session=session, run_config=RunConfig()),
        timeout=300,
    )
    print(f"done {time.time()-t0:.1f}s", flush=True)
    print((result.final_output or "")[:500])
    await mgr.cleanup()


if __name__ == "__main__":
    asyncio.run(main())

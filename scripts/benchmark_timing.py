"""对比快速模式 vs 完整 Agent 模式各环节耗时。"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from main import MedicalAgentSystem

QUERY = "高血压患者日常饮食需要注意什么？"


async def main() -> None:
    print("=" * 60)
    print("耗时对比测试")
    print(f"问题: {QUERY}")
    print("=" * 60)

    for mode, enable_mcp in [("quick", False), ("full", False)]:
        label = "快速模式" if mode == "quick" else "完整 Agent（无 MCP）"
        print(f"\n--- {label} ---")
        system = MedicalAgentSystem(
            session_id=f"bench_{mode}",
            enable_mcp=enable_mcp,
        )
        try:
            await system.initialize()
            result = await system.chat(QUERY, mode=mode)  # type: ignore[arg-type]
            print(result.reply[:300] + "...")
            print("\n耗时明细:")
            print(result.timer.summary())
        finally:
            await system.shutdown()


if __name__ == "__main__":
    asyncio.run(main())

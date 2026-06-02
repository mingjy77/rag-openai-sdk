"""集成测试：MCP 网络搜索 + 图片 Handoff 流程。"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from main import MedicalAgentSystem
from core.multimodal import build_image_input as _build_image_input
from core.router import EntryRouter
from tools.mcp_search import MCPSearchManager
from config.settings import get_settings


async def test_mcp_connection() -> bool:
    print("\n" + "=" * 60)
    print("【测试 1】MCP open-websearch 连接")
    print("=" * 60)
    manager = MCPSearchManager()
    try:
        await asyncio.wait_for(manager.connect(), timeout=90)
        tools = await manager.server.list_tools()
        if isinstance(tools, list):
            names = [getattr(t, "name", str(t)) for t in tools]
        elif hasattr(tools, "tools"):
            names = [t.name for t in tools.tools]
        else:
            names = []
        print(f"✅ MCP 连接成功，可用工具 ({len(names)}): {names[:8]}")
        return len(names) > 0
    except Exception as exc:
        print(f"❌ MCP 连接失败: {exc}")
        return False
    finally:
        await manager.cleanup()


async def test_mcp_search_chat() -> bool:
    print("\n" + "=" * 60)
    print("【测试 2】MCP 网络搜索（经 main_agent）")
    print("=" * 60)
    system = MedicalAgentSystem(session_id="test_mcp_fresh", enable_mcp=True)
    try:
        await system.initialize()
        if not system._mcp_manager:
            print("❌ MCP 未挂载，跳过搜索测试")
            return False

        query = (
            "请调用 search 工具，参数 query='hypertension WHO guidelines'、limit=3，"
            "然后根据返回结果用 2 条 bullet 总结并注明来源。"
        )
        print(f"提问: {query[:60]}...")
        reply = await asyncio.wait_for(system.chat(query), timeout=60)
        text = reply.reply
        print("\n--- 回复 ---")
        print(text[:2000] + ("..." if len(text) > 2000 else ""))
        ok = len(text) > 50
        print(f"\n{'✅' if ok else '⚠️'} MCP 搜索对话 {'成功' if ok else '未返回有效内容（可能因 DuckDuckGo 网络超时，可设 USE_PROXY=true）'}")
        return ok
    except asyncio.TimeoutError:
        print("⚠️ MCP 搜索超时（60s）。")
        return False
    except Exception as exc:
        print(f"❌ MCP 搜索测试异常: {exc}")
        import traceback
        traceback.print_exc()
        return False
    finally:
        await system.shutdown()


async def test_image_handoff() -> bool:
    print("\n" + "=" * 60)
    print("【测试 3】图片 Handoff（vision_agent → main_agent）")
    print("=" * 60)

    fixture = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "sample_xray.png"
    if not fixture.exists():
        from scripts.create_test_image import create_test_xray_png

        create_test_xray_png(fixture)

    user_input = _build_image_input(
        str(fixture),
        "这是一张模拟胸部 X 光片。请描述影像特征，然后移交给主控医生给出是否需要进一步检查的建议。",
    )

    has_image = EntryRouter.has_image(user_input)
    print(f"EntryRouter 检测到图片: {has_image}")
    if not has_image:
        print("❌ 图片检测失败")
        return False

    system = MedicalAgentSystem(session_id="test_handoff_fresh", enable_mcp=False)
    try:
        await system.initialize()
        print(f"测试图片: {fixture}")
        result = await system.chat(user_input)
        reply = result.reply
        print("\n--- 最终回复（应来自 main_agent 综合判断）---")
        print(reply[:2500] + ("..." if len(reply) > 2500 else ""))
        print(f"\n[耗时] {result.timer.summary_inline()}")

        ok = len(reply) > 80
        print(f"\n{'✅' if ok else '❌'} Handoff 流程 {'成功' if ok else '失败'}")
        return ok
    except Exception as exc:
        print(f"❌ Handoff 测试异常: {exc}")
        import traceback
        traceback.print_exc()
        return False
    finally:
        await system.shutdown()


async def main() -> None:
    print("医疗多智能体系统集成测试")
    print(f"API: {get_settings().base_url}")

    results = {
        "mcp_connect": await test_mcp_connection(),
        "mcp_search": False,
        "image_handoff": False,
    }

    if results["mcp_connect"]:
        results["mcp_search"] = await test_mcp_search_chat()
    else:
        print("\n⚠️  MCP 连接失败，跳过搜索对话测试")

    results["image_handoff"] = await test_image_handoff()

    print("\n" + "=" * 60)
    print("测试汇总")
    print("=" * 60)
    for name, ok in results.items():
        print(f"  {'✅' if ok else '❌'} {name}")

    if not all(results.values()):
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())

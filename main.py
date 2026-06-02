"""医疗多智能体系统入口：EntryRouter + Handoff + RAG + MCP + Memory。"""

from __future__ import annotations

import asyncio
import io
import logging
import sys
from dataclasses import dataclass, field
from typing import Any, Callable, Literal


def _configure_console_encoding() -> None:
    """Windows 控制台默认 GBK，无法输出 emoji 等字符，统一改为 UTF-8。"""
    if sys.platform != "win32":
        return
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
        elif hasattr(stream, "buffer"):
            try:
                wrapper = io.TextIOWrapper(stream.buffer, encoding="utf-8", errors="replace")
                if stream is sys.stdout:
                    sys.stdout = wrapper
                elif stream is sys.stderr:
                    sys.stderr = wrapper
            except Exception:
                pass


_configure_console_encoding()

from openai import AsyncOpenAI

from agents import (
    RunConfig,
    Runner,
    SQLiteSession,
    set_default_openai_api,
    set_default_openai_client,
    set_tracing_disabled,
)

from config.settings import get_settings
from core.agents_factory import build_agents
from core.context import AppContext
from core.memory import ConversationMemoryManager
from core.quick_chat import chat_quick, prefetch_rag_context
from core.router import EntryRouter
from core.timing import StageTimer
from tools.mcp_search import MCPSearchManager
from tools.rag import get_rag_index

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

ChatMode = Literal["full", "quick"]
ProgressCallback = Callable[[str], None]


@dataclass
class ChatResult:
    """对话结果，含回复文本与耗时明细。"""

    reply: str
    mode: ChatMode = "full"
    timer: StageTimer = field(default_factory=StageTimer)
    route: str = "main_agent"

    @property
    def timing_footer(self) -> str:
        mode_label = "快速回答" if self.mode == "quick" else "完整 Agent"
        return f"\n\n---\n*模式：{mode_label} · 路由：{self.route}*\n*耗时：{self.timer.summary_inline()}*"


def setup_siliconflow_client() -> AsyncOpenAI:
    """初始化硅基流动 OpenAI 兼容客户端。"""
    settings = get_settings()
    settings.validate()

    client = AsyncOpenAI(
        api_key=settings.api_key,
        base_url=settings.base_url,
    )
    set_default_openai_client(client=client, use_for_tracing=False)
    set_default_openai_api("chat_completions")
    set_tracing_disabled(disabled=True)
    return client


class MedicalAgentSystem:
    """医疗多智能体系统：编排路由、记忆、MCP 与 Agent 运行。"""

    def __init__(
        self,
        session_id: str = "default",
        enable_mcp: bool = True,
    ) -> None:
        self.settings = get_settings()
        self.client = setup_siliconflow_client()
        self.session = SQLiteSession(session_id)
        self.memory = ConversationMemoryManager(self.settings)
        self.context = AppContext()
        self.enable_mcp = enable_mcp
        self._mcp_manager: MCPSearchManager | None = None
        self._vision_agent = None
        self._main_agent = None

    async def initialize(self) -> None:
        """预构建 RAG 索引，可选连接 MCP。"""
        await get_rag_index().build()
        logger.info("RAG 索引就绪")

        mcp_server = None
        enable_web_search = False
        if self.enable_mcp:
            try:
                self._mcp_manager = MCPSearchManager(self.settings)
                await self._mcp_manager.connect()
                self.context.mcp_manager = self._mcp_manager
                enable_web_search = True
                logger.info("MCP WebSearch 已连接（经 search function_tool 桥接）")
            except Exception as exc:
                logger.warning("MCP 连接失败，将仅使用本地 RAG: %s", exc)
                self._mcp_manager = None
                self.context.mcp_manager = None

        memory_suffix = self.memory.build_instructions_suffix()
        self._vision_agent, self._main_agent = build_agents(
            client=self.client,
            memory_suffix=memory_suffix,
            enable_web_search=enable_web_search,
            settings=self.settings,
        )

    async def shutdown(self) -> None:
        if self._mcp_manager:
            await self._mcp_manager.cleanup()

    async def _prepare_memory(self) -> None:
        history = await self.session.get_items()
        await self.memory.prepare_for_run(history)

        memory_suffix = self.memory.build_instructions_suffix()
        if memory_suffix and self._main_agent:
            base = self._main_agent.instructions.split("\n\n## 历史病历摘要")[0]
            self._main_agent.instructions = base + memory_suffix

    async def chat(
        self,
        user_input: str | list[Any],
        mode: ChatMode = "full",
        on_progress: ProgressCallback | None = None,
    ) -> ChatResult:
        """处理单轮用户输入，返回 Agent 最终回复与耗时统计。"""
        timer = StageTimer()

        def _progress(msg: str) -> None:
            if on_progress:
                on_progress(msg)
            logger.info("[chat] %s", msg)

        if not self._vision_agent or not self._main_agent:
            _progress("初始化系统（RAG / MCP / Agent）…")
            await self.initialize()
        timer.mark("系统就绪")

        if mode == "quick" and isinstance(user_input, str):
            _progress("快速模式：跳过 Agent 工具循环…")
            reply = await chat_quick(
                client=self.client,
                user_input=user_input,
                settings=self.settings,
                on_progress=on_progress,
                timer=timer,
            )
            return ChatResult(reply=reply, mode="quick", timer=timer, route="quick+rag")

        _progress("准备会话记忆…")
        await self._prepare_memory()
        timer.mark("记忆准备")

        run_config = RunConfig(
            session_input_callback=self.memory.session_input_callback,
        )

        if EntryRouter.has_image(user_input):
            _progress("检测到图片 → vision_agent 分析影像…")
            reply = await self._chat_with_image_handoff(
                user_input, run_config, timer=timer, on_progress=on_progress
            )
            return ChatResult(
                reply=reply, mode="full", timer=timer, route="vision_agent → main_agent"
            )

        effective_input: str | list[Any] = user_input
        if isinstance(user_input, str):
            _progress("预检索本地知识库（减少工具调用往返）…")
            rag_ctx = await prefetch_rag_context(user_input)
            timer.mark("RAG 预检索")
            if rag_ctx:
                effective_input = (
                    f"{user_input}\n\n"
                    "[系统预检索本地知识库，请优先参考以下内容回答；"
                    "仅在信息不足时再调用 search_guidelines]\n"
                    f"{rag_ctx}"
                )

        _progress("main_agent 推理中（DeepSeek 可能调用 RAG/MCP 工具，请稍候）…")
        result = await Runner.run(
            self._main_agent,
            effective_input,
            session=self.session,
            run_config=run_config,
            context=self.context,
        )
        timer.mark("main_agent (含工具循环)")
        return ChatResult(
            reply=result.final_output or "",
            mode="full",
            timer=timer,
            route="main_agent + tools",
        )

    async def _chat_with_image_handoff(
        self,
        user_input: str | list[Any],
        run_config: RunConfig,
        timer: StageTimer | None = None,
        on_progress: ProgressCallback | None = None,
    ) -> str:
        """编排式 Handoff：vision_agent 解析影像 → main_agent 综合建议。

        硅基流动 Qwen3-VL 在 tools/handoffs 存在时返回空内容，无法使用 SDK 原生
        LLM 触发 handoff；改由 Runner 连续两次 run，Session 自动持久化中间结果。
        """
        timer = timer or StageTimer()
        logger.info("检测到图片输入，编排式 Handoff: vision_agent → main_agent")

        vision_result = await Runner.run(
            self._vision_agent,
            user_input,
            session=self.session,
            run_config=run_config,
            context=self.context,
        )
        timer.mark("vision_agent")
        vision_report = (vision_result.final_output or "").strip()
        if not vision_report:
            vision_report = "（vision_agent 未返回有效影像描述，请结合用户文字说明判断。）"
            logger.warning("vision_agent 返回空报告")

        logger.info("vision_agent 完成，移交 main_agent（报告 %d 字）", len(vision_report))
        if on_progress:
            on_progress("vision_agent 完成 → main_agent 综合建议…")

        handoff_prompt = (
            f"【vision_agent 影像分析报告】\n{vision_report}\n\n"
            "请结合上述影像分析，给出是否需要进一步检查的建议；"
            "必要时可调用 search_guidelines 检索相关指南。"
            "注明「仅供参考，不能替代线下就医」。"
        )
        main_result = await Runner.run(
            self._main_agent,
            handoff_prompt,
            session=self.session,
            run_config=run_config,
            context=self.context,
        )
        timer.mark("main_agent (handoff)")
        return main_result.final_output or ""

    async def chat_loop(self) -> None:
        """交互式 CLI 对话循环。"""
        await self.initialize()
        print("医疗多智能体系统已启动（输入 quit 退出）")
        print("支持：纯文本问诊 | 图片路径（如 C:\\img.png）| 多模态消息")
        print("-" * 50)

        try:
            while True:
                try:
                    user_text = input("\n您: ").strip()
                except (EOFError, KeyboardInterrupt):
                    print("\n再见。")
                    break

                if not user_text:
                    continue
                if user_text.lower() in {"quit", "exit", "q"}:
                    print("再见。")
                    break

                user_input: str | list[Any] = user_text
                if _looks_like_image_path(user_text):
                    user_input = _build_image_input(
                        user_text, "请分析这张医学影像并给出初步观察。"
                    )

                print("\n助手: ", end="", flush=True)
                try:
                    result = await self.chat(user_input)
                    print(result.reply)
                    print(f"\n[耗时] {result.timer.summary_inline()}")
                except Exception as exc:
                    logger.exception("运行失败")
                    print(f"[错误] {exc}")
        finally:
            await self.shutdown()


def _looks_like_image_path(text: str) -> bool:
    lowered = text.lower()
    return lowered.endswith((".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"))


from core.multimodal import build_image_input as _build_image_input


async def _demo() -> None:
    """非交互式演示：纯文本 + RAG 检索。"""
    system = MedicalAgentSystem(session_id="demo", enable_mcp=False)
    try:
        await system.initialize()
        reply = await system.chat("高血压患者日常饮食需要注意什么？请检索本地指南。")
        print("演示回复:\n", reply.reply)
        print("\n耗时明细:\n", reply.timer.summary())
    finally:
        await system.shutdown()


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] == "--demo":
        asyncio.run(_demo())
    elif len(sys.argv) > 1 and sys.argv[1] in ("--ui", "--web"):
        from ui.app import launch_ui

        launch_ui()
    else:
        system = MedicalAgentSystem()
        asyncio.run(system.chat_loop())


if __name__ == "__main__":
    main()

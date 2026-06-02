"""医疗多智能体系统 — Gradio 可视化界面。"""

from __future__ import annotations

import asyncio
import logging
import uuid
from dataclasses import dataclass, field
from typing import Any, Generator

import gradio as gr

from core.multimodal import build_image_input
from core.router import EntryRouter
from main import ChatMode, MedicalAgentSystem

logger = logging.getLogger(__name__)

DISCLAIMER = (
    "> **免责声明**：本系统仅供学习参考，不能替代专业医疗诊断与线下就医。"
)

CSS = """
.main-title { text-align: center; margin-bottom: 0.2rem; }
.sub-title { text-align: center; color: #666; font-size: 0.95rem; margin-bottom: 1rem; }
.status-box { font-size: 0.85rem; line-height: 1.6; }
.progress-box { font-size: 0.9rem; color: #555; min-height: 1.5rem; }
"""


@dataclass
class UIState:
    """跨轮次 UI 状态。"""

    session_id: str = field(default_factory=lambda: f"web_{uuid.uuid4().hex[:8]}")
    enable_mcp: bool = False
    quick_mode: bool = True
    initialized: bool = False
    mcp_connected: bool = False
    rag_ready: bool = False


_system_cache: dict[str, MedicalAgentSystem] = {}


def _get_or_create_loop() -> asyncio.AbstractEventLoop:
    try:
        loop = asyncio.get_event_loop()
        if loop.is_closed():
            raise RuntimeError
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    return loop


async def _get_system(state: UIState) -> MedicalAgentSystem:
    if state.session_id not in _system_cache:
        system = MedicalAgentSystem(
            session_id=state.session_id,
            enable_mcp=state.enable_mcp,
        )
        await system.initialize()
        _system_cache[state.session_id] = system
        state.initialized = True
        state.rag_ready = True
        state.mcp_connected = system._mcp_manager is not None
    return _system_cache[state.session_id]


async def _shutdown_system(session_id: str) -> None:
    system = _system_cache.pop(session_id, None)
    if system:
        await system.shutdown()


def _run_async(coro):
    loop = _get_or_create_loop()
    return loop.run_until_complete(coro)


def _format_status(state: UIState) -> str:
    mcp = "已连接 (Bing)" if state.mcp_connected else ("未启用" if not state.enable_mcp else "未连接")
    mode = "⚡ 快速回答（RAG + 单次 LLM）" if state.quick_mode else "🤖 完整 Agent（工具循环）"
    return (
        f"**会话 ID**：`{state.session_id}`\n\n"
        f"- 回答模式：{mode}\n"
        f"- RAG 本地知识库：{'就绪' if state.rag_ready else '未就绪'}\n"
        f"- MCP 网络搜索：{mcp}\n"
        f"- 图片路由：vision_agent → main_agent\n"
        f"- 完整模式：main_agent + search_guidelines [+ MCP]"
    )


def _progress_message(step: str) -> str:
    return f"⏳ **处理中** — {step}"


def _append_assistant(history: list[dict[str, Any]], content: str) -> list[dict[str, Any]]:
    if history and history[-1].get("role") == "assistant":
        history = history[:-1]
    return history + [{"role": "assistant", "content": content}]


async def _warmup(state: UIState) -> UIState:
    """页面加载时预热 RAG / Agent，避免首问长时间等待。"""
    try:
        await _get_system(state)
    except Exception as exc:
        logger.warning("预热失败: %s", exc)
    return state


def warmup_sync(state: UIState) -> tuple[str, UIState]:
    state = _run_async(_warmup(state))
    return _format_status(state), state


def respond_sync(
    message: str,
    image_path: str | None,
    history: list[dict[str, Any]],
    state: UIState,
    quick_mode: bool,
    progress=gr.Progress(track_tqdm=False),
) -> Generator[tuple[list[dict[str, Any]], UIState, str, str], None, None]:
    """流式更新：进度文案 + 中间占位回复。"""
    if not message.strip() and not image_path:
        yield history, state, _format_status(state), ""
        return

    state = UIState(
        session_id=state.session_id,
        enable_mcp=state.enable_mcp,
        quick_mode=quick_mode,
        initialized=state.initialized,
        mcp_connected=state.mcp_connected,
        rag_ready=state.rag_ready,
    )

    if image_path:
        prompt = message.strip() or "请分析这张医学影像，描述可见征象并给出初步建议。"
        user_input = build_image_input(image_path, prompt)
        user_display = f"📷 {prompt}"
        chat_mode: ChatMode = "full"
    else:
        user_input = message.strip()
        user_display = message.strip()
        chat_mode = "quick" if quick_mode else "full"

    history = history + [{"role": "user", "content": user_display}]
    progress(0.05, desc="连接系统…")
    yield (
        _append_assistant(history, _progress_message("连接系统…")),
        state,
        _format_status(state),
        "连接系统…",
    )

    loop = _get_or_create_loop()
    system = loop.run_until_complete(_get_system(state))
    progress(0.15, desc="系统就绪")

    latest_progress = "系统就绪，开始处理…"
    if chat_mode == "quick":
        latest_progress = "快速模式：RAG 检索 + 单次 LLM…"
    elif image_path:
        latest_progress = "完整模式：vision_agent → main_agent…"
    else:
        latest_progress = "完整模式：main_agent 推理（含工具调用）…"

    yield (
        _append_assistant(history, _progress_message(latest_progress)),
        state,
        _format_status(state),
        latest_progress,
    )

    def on_progress(msg: str) -> None:
        nonlocal latest_progress
        latest_progress = msg

    progress(0.3, desc=latest_progress)
    try:
        result = loop.run_until_complete(
            system.chat(user_input, mode=chat_mode, on_progress=on_progress)
        )
        progress(0.95, desc="生成完成")
        reply = result.reply
        timing_detail = f"\n\n<details><summary>各环节耗时</summary>\n\n{result.timer.summary()}\n</details>"
        route_hint = ""
        if image_path or EntryRouter.has_image(user_input):
            route_hint = f"\n\n*路由：{result.route}*"
        elif chat_mode == "quick":
            route_hint = "\n\n*路由：快速模式（RAG + 单次 LLM，无 Agent 工具循环）*"
        else:
            route_hint = f"\n\n*路由：{result.route}*"

        final_content = f"{reply}{route_hint}{timing_detail}\n\n{DISCLAIMER}"
        history = _append_assistant(history, final_content)
        progress(1.0, desc="完成")
        yield history, state, _format_status(state), f"✅ 完成 · {result.timer.summary_inline()}"
    except Exception as exc:
        logger.exception("UI 对话失败")
        history = _append_assistant(history, f"**错误**：{exc}")
        yield history, state, _format_status(state), f"❌ 失败：{exc}"


async def _new_session(state: UIState) -> tuple[list, UIState, str, None, str]:
    await _shutdown_system(state.session_id)
    new_state = UIState(enable_mcp=state.enable_mcp, quick_mode=state.quick_mode)
    await _get_system(new_state)
    return [], new_state, _format_status(new_state), None, ""


def new_session_sync(state: UIState):
    return _run_async(_new_session(state))


async def _toggle_mcp(enable: bool, state: UIState) -> tuple[UIState, str]:
    if enable == state.enable_mcp and state.initialized:
        return state, _format_status(state)
    await _shutdown_system(state.session_id)
    new_state = UIState(
        session_id=state.session_id,
        enable_mcp=enable,
        quick_mode=state.quick_mode,
    )
    await _get_system(new_state)
    return new_state, _format_status(new_state)


def toggle_mcp_sync(enable: bool, state: UIState):
    return _run_async(_toggle_mcp(enable, state))


def _on_quick_mode_change(quick_mode: bool, state: UIState) -> tuple[UIState, str]:
    state.quick_mode = quick_mode
    return state, _format_status(state)


def launch_ui(server_name: str = "127.0.0.1", server_port: int = 7860) -> None:
    """启动 Gradio Web UI。"""
    initial_state = UIState()

    with gr.Blocks(title="医疗多智能体助手") as demo:
        gr.Markdown("# 医疗多智能体助手", elem_classes="main-title")
        gr.Markdown(
            "基于 OpenAI Agents SDK · 硅基流动 API · RAG · MCP · 编排式 Handoff",
            elem_classes="sub-title",
        )

        ui_state = gr.State(initial_state)

        with gr.Row():
            with gr.Column(scale=3):
                chatbot = gr.Chatbot(
                    label="对话",
                    height=480,
                    buttons=["copy"],
                )
                progress_text = gr.Markdown("", elem_classes="progress-box")
                with gr.Row():
                    msg = gr.Textbox(
                        label="输入问题",
                        placeholder="例如：高血压患者日常饮食需要注意什么？",
                        scale=4,
                        lines=2,
                    )
                    send = gr.Button("发送", variant="primary", scale=1)
                image = gr.Image(
                    label="医学影像（可选，上传后自动走 vision_agent → main_agent）",
                    type="filepath",
                    sources=["upload", "clipboard"],
                    height=200,
                )
                with gr.Row():
                    clear = gr.Button("清空对话")
                    new_sess = gr.Button("新建会话")

            with gr.Column(scale=1):
                gr.Markdown("### 系统状态")
                status = gr.Markdown(_format_status(initial_state), elem_classes="status-box")
                quick_toggle = gr.Checkbox(
                    label="⚡ 快速回答 (Answer Right Now)",
                    value=True,
                    info="RAG + 单次 LLM，跳过 Agent 工具循环，通常 5–15 秒",
                )
                mcp_toggle = gr.Checkbox(
                    label="启用 MCP 网络搜索 (Bing)",
                    value=False,
                    info="完整 Agent 模式下可用，会增加 10–30 秒",
                )
                gr.Markdown(
                    "### 使用提示\n"
                    "1. **快速回答（默认）**：预检索 RAG + Qwen2.5 单次回复，最快\n"
                    "2. **完整 Agent**：DeepSeek + 工具循环，质量更高但更慢（30–120 秒）\n"
                    "3. **图片分析**：上传影像，自动 Handoff（仅完整模式）\n\n"
                    "启动命令：`python main.py --ui`"
                )

        demo.load(
            fn=warmup_sync,
            inputs=[ui_state],
            outputs=[status, ui_state],
        )

        respond_inputs = [msg, image, chatbot, ui_state, quick_toggle]
        respond_outputs = [chatbot, ui_state, status, progress_text]

        send.click(
            respond_sync,
            respond_inputs,
            respond_outputs,
        ).then(lambda: "", outputs=[msg])

        msg.submit(
            respond_sync,
            respond_inputs,
            respond_outputs,
        ).then(lambda: "", outputs=[msg])

        clear.click(lambda: [], outputs=[chatbot])

        new_sess.click(
            new_session_sync,
            [ui_state],
            [chatbot, ui_state, status, image, msg],
        )

        mcp_toggle.change(
            toggle_mcp_sync,
            [mcp_toggle, ui_state],
            [ui_state, status],
        )

        quick_toggle.change(
            _on_quick_mode_change,
            [quick_toggle, ui_state],
            [ui_state, status],
        )

    demo.launch(
        server_name=server_name,
        server_port=server_port,
        show_error=True,
        css=CSS,
        theme=gr.themes.Soft(),
    )


if __name__ == "__main__":
    launch_ui()

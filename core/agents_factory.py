"""多智能体工厂：vision_agent / main_agent 及 Handoff 配置。"""

from __future__ import annotations

from openai import AsyncOpenAI

from agents import Agent, ModelSettings, OpenAIChatCompletionsModel

from config.settings import Settings, get_settings
from tools.rag import search_guidelines
from tools.mcp_search import web_search

# 硅基流动 Qwen3-VL 在请求中带 tools 时会返回空内容，故 vision_agent 不挂载 handoffs，
# 改由 main.py 编排式双 Runner 完成「影像分析 → 主控综合」交接。
VISION_INSTRUCTIONS = """你是一名专业的医学影像分析助手（vision_agent），使用 Qwen3-VL 模型。

## 职责
1. 分析用户上传的医学影像（X 光、CT、MRI、超声、皮肤镜等）。
2. 输出结构化的**纯文本**影像分析报告，包含：
   - 影像类型与部位
   - 可见征象描述（客观、不含最终诊断）
   - 需关注的异常发现
   - 建议进一步检查方向

## 重要约束
- 你只负责影像描述，不做最终诊断或处方。
- 输出必须为纯文本，不包含图片引用或代码块。
- 即使影像质量有限，也要给出尽可能详细的客观描述。
"""

MAIN_INSTRUCTIONS_BASE = """你是一名资深医疗主控助手（main_agent），负责综合诊疗咨询。

## 能力
1. **本地知识检索**：调用 `search_guidelines` 检索本地医疗指南。
2. **网络搜索**（若已启用）：调用 `search` 工具（MCP open-websearch）获取最新医学资讯。
3. **综合诊断**：结合用户描述、影像分析报告（如有）、检索结果给出建议。

## 工作原则
- 所有建议需注明「仅供参考，不能替代线下就医」。
- 遇到急重症迹象，优先建议立即就医。
- 优先使用工具检索，避免凭空编造医学事实。
- **严禁**直接处理图片；影像分析由 vision_agent 完成并以文本形式提供。

## 影像上下文
若对话中包含 vision_agent 的影像分析报告，请将其作为重要参考纳入综合判断。
"""


def create_models(client: AsyncOpenAI, settings: Settings | None = None):
    settings = settings or get_settings()
    vision_model = OpenAIChatCompletionsModel(
        model=settings.vision_model,
        openai_client=client,
    )
    main_model = OpenAIChatCompletionsModel(
        model=settings.main_model,
        openai_client=client,
    )
    return vision_model, main_model


def build_agents(
    client: AsyncOpenAI,
    memory_suffix: str = "",
    enable_web_search: bool = False,
    settings: Settings | None = None,
) -> tuple[Agent, Agent]:
    """构建 vision_agent 与 main_agent，配置 Handoff 与工具。"""
    settings = settings or get_settings()
    vision_model, main_model = create_models(client, settings)

    main_instructions = MAIN_INSTRUCTIONS_BASE + memory_suffix

    main_tools = [search_guidelines]
    if enable_web_search:
        main_tools.append(web_search)

    main_agent = Agent(
        name="main_agent",
        instructions=main_instructions,
        model=main_model,
        tools=main_tools,
    )

    vision_agent = Agent(
        name="vision_agent",
        instructions=VISION_INSTRUCTIONS,
        model=vision_model,
        model_settings=ModelSettings(temperature=0.7, max_tokens=1024),
    )

    return vision_agent, main_agent

# OpenAI Agents SDK 知识笔记

> 本文档包含两部分：**对你原有概括的审校**，以及 **本项目（rag_agent_sdk）中的实际用法映射**。

---

## 一、对你原有概括的审校

### 总体评价

你的概括**方向正确**，抓住了 SDK 的核心卖点（Pydantic 约束、Handoff、记忆、企业能力），但存在两处需要修正的表述：

| 你的表述 | 审校结论 |
|----------|----------|
| Pydantic **全链路**强类型 + **强制** `strict` | ⚠️ **部分准确**。SDK 默认 `strict_mode=True`，但对接硅基流动等第三方 API 时往往需**主动关闭** strict，否则 tool calling 易报错。本项目即采用 `strict_mode=False`。 |
| 分层记忆 + **compact 自动摘要** | ⚠️ **概念准确，但本项目未直接用 SDK 内置 compact**。我们用的是 `SQLiteSession` + `session_input_callback` + 自定义 LLM 摘要，属于「基于 SDK Session 钩子扩展」，而非原生 `SessionSettings.compact`。 |
| Handoff 无硬编码路由 | ⚠️ **Handoff 本身无硬编码**，但多模态场景仍需**应用层 EntryRouter** 决定「首发 Agent」，SDK 不会自动识别「该把图片发给谁」。 |
| Guardrails / Sandbox / Trace 企业能力 | ✅ SDK **确实提供**这些能力；❌ **本项目 Phase 1–2 基本未启用**（Trace 主动关闭，Sandbox 待 Phase 3）。 |

### 分项审校

#### 1. Pydantic 全链路强类型约束 —— **基本正确，需补充边界**

- ✅ SDK 通过 `@function_tool` 从函数签名 / Pydantic 模型自动生成 JSON Schema，并在 tool call 时做本地校验。
- ✅ 工具入参、Handoff 的 `input_type`、结构化输出 `output_type` 均支持 Pydantic。
- ⚠️ 「全链路」在本项目中只覆盖了 **Tool 入参**（`search_guidelines`），未使用 `output_type` 结构化输出。
- ⚠️ 「自动校验报错重试」是 SDK **能力之一**，并非默认对所有错误自动重试；本项目依赖 SDK 标准 tool loop，未单独配置 retry policy。

#### 2. 原生 Handoff 多 Agent 调度 —— **正确，是本项目的核心亮点**

- ✅ `handoff(agent=main_agent)` 将转交暴露为 LLM 可调用的 `transfer_to_main_agent` 工具。
- ✅ 会话历史在 Handoff 后默认透传给下一 Agent（除非配置 `input_filter`）。
- ✅ `RECOMMENDED_PROMPT_PREFIX` 帮助模型理解 Handoff 语义。
- ⚠️ 「无硬编码路由」指 Handoff **链内**由模型决策；**链外**首发路由（图片 → vision / 文本 → main）仍需应用层实现。

#### 3. 分层记忆体系 —— **概念正确，实现方式需区分**

- ✅ SDK 提供 `SQLiteSession` 等 Session，自动在 `Runner.run` 前后读写历史。
- ✅ `RunConfig.session_input_callback` 可裁剪 / 重排历史后再送入模型。
- ⚠️ SDK 另有原生 **compaction**（`SessionSettings`、Responses API `context_management`），本项目**未使用**，而是自定义 `ConversationMemoryManager` 调用摘要模型 + 动态改写 `instructions`。
- ⚠️ `RunContextWrapper.context` 强类型业务上下文在本项目中**未使用**。

#### 4. 企业级配套能力 —— **SDK 能力描述正确，本项目覆盖有限**

- Guardrails（输入/输出/tool 护栏）：SDK 支持，**本项目未配置**。
- Sandbox Agents：SDK 0.14+ 支持，**Phase 3 待实现**。
- Tracing：SDK 内置，**本项目因第三方 API 调用 `set_tracing_disabled(True)`**。

### 对你「核心优点」的审校

三条优点作为 **SDK 相对 LangChain 手工拼装的通用评价** 是成立的；结合本项目：

1. **驯服 LLM 不确定性** —— 体现在 tool calling 结构化入参、Handoff 工具化转交；尚未用到 `output_type` 约束最终回答格式。
2. **多代理开发极简** —— 本项目 `core/agents_factory.py` 约 100 行即完成双 Agent + Handoff + 工具 + MCP 挂载，验证了这一点。
3. **生产开箱友好** —— Session 持久化已用；Trace / Guardrails 待后续 Phase 补齐。

---

## 二、本项目对 SDK 特性的实际使用映射

### 特性对照总表

| SDK 特性 | 是否使用 | 本项目落点 | 关键代码 / 行为 |
|----------|----------|------------|-----------------|
| `Agent` + `Runner` | ✅ | 全部对话入口 | `main.py` → `Runner.run(...)` |
| 第三方 OpenAI 兼容端点 | ✅ | 硅基流动 | `set_default_openai_client` + `OpenAIChatCompletionsModel` |
| `@function_tool` | ✅ | RAG 检索工具 | `tools/rag.py` → `search_guidelines` |
| Pydantic Tool Schema | ✅（部分） | 参数模型 + 装饰器签名 | `SearchGuidelinesInput`；运行时 schema 来自函数签名 |
| `strict_mode=False` | ✅ | 第三方 API 兼容 | `@function_tool(strict_mode=False)` |
| `handoff()` | ✅ | 影像 → 主控 | `core/agents_factory.py` |
| `RECOMMENDED_PROMPT_PREFIX` | ✅ | Handoff 提示词增强 | `agents.extensions.handoff_prompt` |
| 异构模型 per Agent | ✅ | VL + DeepSeek 分工 | 各 Agent 绑定不同 `OpenAIChatCompletionsModel` |
| `SQLiteSession` | ✅ | 多轮对话持久化 | `main.py` → `MedicalAgentSystem.session` |
| `RunConfig.session_input_callback` | ✅ | 历史裁剪 | `core/memory.py` |
| SDK 原生 compact | ❌ | — | 改用自定义摘要 + instructions 注入 |
| `RunContextWrapper.context` | ❌ | — | — |
| `output_type` 结构化输出 | ❌ | — | — |
| MCP `mcp_servers` | ✅ | open-websearch | `tools/mcp_search.py` + `Agent(mcp_servers=[...])` |
| `MCPServerStdio` / `StreamableHttp` | ✅ | stdio / HTTP 双模式 | `tools/mcp_search.py` |
| Guardrails | ❌ | — | — |
| Tracing | ❌（主动关闭） | 第三方 Key 无 OpenAI Trace | `set_tracing_disabled(True)` |
| Sandbox Agents | ❌ | Phase 3 待做 | — |

---

### 1. Agent 运行时内核：`Agent` + `Runner` + `asyncio`

**如何用到的：**

- 所有用户输入统一经 `Runner.run(start_agent, user_input, session=..., run_config=...)` 驱动。
- SDK 内部自动完成：模型调用 → tool call 循环 → Handoff 链式切换 → 写入 Session。

**体现 SDK 能力的细节：**

```python
# main.py
result = await Runner.run(
    start_agent,          # vision_agent 或 main_agent
    user_input,
    session=self.session,
    run_config=RunConfig(session_input_callback=...),
)
return result.final_output
```

- 开发者无需手写 ReAct 循环、tool 解析、消息拼接；一次 `Runner.run` 覆盖多 Agent 协作全流程。

---

### 2. 第三方模型接入：`OpenAIChatCompletionsModel`

**如何用到的：**

```python
# main.py
set_default_openai_client(client=AsyncOpenAI(base_url=硅基流动, ...))
set_default_openai_api("chat_completions")  # 多数第三方仅支持 Chat Completions

# core/agents_factory.py
vision_model = OpenAIChatCompletionsModel(model="Qwen/Qwen3-VL-8B-Instruct", openai_client=client)
main_model   = OpenAIChatCompletionsModel(model="deepseek-ai/DeepSeek-V4-Pro", openai_client=client)
```

**体现 SDK 能力的细节：**

- **Provider-agnostic**：同一套 `Agent` / `Runner` / `handoff` / `function_tool` API，只替换 `Model` 对象即可对接硅基流动。
- **异构模型混用**：`vision_agent` 与 `main_agent` 各绑不同 Model，SDK 在 Handoff 切换时自动使用目标 Agent 的模型。

---

### 3. Pydantic / Tool Calling：`@function_tool`

**如何用到的：**

```python
# tools/rag.py
class SearchGuidelinesInput(BaseModel):
    query: str = Field(description="...")
    top_k: int = Field(default=3, description="...")

@function_tool(strict_mode=False)
async def search_guidelines(ctx: RunContextWrapper[None], query: str, top_k: int = 3) -> str:
    ...
```

**体现 SDK 能力的细节：**

- SDK 从函数签名自动生成 JSON Schema 并注册为 LLM 可见工具；`RunContextWrapper` 作为首参由框架注入，**不会**暴露给 LLM。
- `SearchGuidelinesInput` 作为显式 Pydantic 模型文档化参数约束（与装饰器签名保持一致）。
- **`strict_mode=False`**：针对硅基流动对 OpenAI `strict: true` 支持不稳定的问题（tasks.md Trap 2），属 SDK 提供的官方兼容开关。

**已验证行为（demo）：** `main_agent` 收到「检索本地指南」指令后，自动发起 `search_guidelines` tool call，返回 FAISS 检索 JSON，再生成结构化回答。

---

### 4. 原生 Handoff：多 Agent 无缝转交

**如何用到的：**

```python
# core/agents_factory.py
vision_agent = Agent(
    name="vision_agent",
    model=vision_model,
    handoffs=[
        handoff(
            agent=main_agent,
            tool_description_override="将影像分析纯文本报告移交给医疗主控大脑...",
        )
    ],
)
```

**体现 SDK 能力的细节：**

- Handoff 被 SDK **自动暴露为工具** `transfer_to_main_agent`，LLM 在影像分析完成后主动调用。
- Handoff 后**会话历史默认透传**，`main_agent` 可看到 `vision_agent` 的影像描述文本，无需手动拼消息。
- 配合 `RECOMMENDED_PROMPT_PREFIX`，在 instructions 中注入 SDK 推荐的多 Agent 协作说明，降低模型「不知道何时转交」的概率。

**应用层补充（非 SDK 内置）：**

```python
# core/router.py + main.py
# EntryRouter 检测 image_url → 强制 Runner.run 从 vision_agent 启动
# 避免 DeepSeek(main_agent) 直接收到图片导致 API 报错（Trap 1）
```

---

### 5. Session 记忆：`SQLiteSession` + `session_input_callback`

**如何用到的：**

```python
# main.py
self.session = SQLiteSession(session_id)

run_config = RunConfig(
    session_input_callback=self.memory.session_input_callback,
)
```

```python
# core/memory.py
# 轮数 > 10 时，用摘要模型压缩前 6 轮
# 摘要注入 main_agent.instructions；历史经 callback 裁剪后再送入模型
```

**体现 SDK 能力的细节：**

- `SQLiteSession`：**自动**在每次 `Runner.run` 前加载历史、运行后持久化新消息（含 tool call、Handoff 中间结果），CLI 多轮对话零手工 `to_input_list()`。
- `session_input_callback(history, new_input)`：SDK 官方扩展点，允许在模型调用前**自定义历史合并策略**；本项目用它实现滑动窗口裁剪。

**与 SDK 原生 compact 的区别：**

| 方式 | 本项目 | SDK 原生 compact |
|------|--------|------------------|
| 触发 | 轮数 > 10 自定义逻辑 | `SessionSettings` / Responses `context_management` |
| 摘要 | 外部 LLM（Qwen2.5-7B） | SDK / API 内置 |
| 注入 | 改写 `Agent.instructions` | Session 内部 compaction |

---

### 6. MCP 工具：`mcp_servers` 原生集成

**如何用到的：**

```python
# tools/mcp_search.py
from agents.mcp import MCPServerStdio, MCPServerStreamableHttp

# main_agent 挂载
main_agent = Agent(..., mcp_servers=[mcp_server])
```

**体现 SDK 能力的细节：**

- SDK **自动发现** MCP Server 暴露的工具，与 `function_tool` 本地工具合并为统一 tool list，LLM 无感知差异。
- `MCPSearchManager` 管理 `connect()` / `cleanup()` 生命周期，配合 `async with` 避免 Agent Loop 中阻塞事件循环。
- 支持 **stdio**（`npx open-websearch`）与 **Streamable HTTP** 两种 MCP 传输，通过环境变量切换。

**当前状态：** 代码与挂载逻辑已完成；本地 MCP 首次 `npx` 拉包可能超时，已将 `client_session_timeout_seconds` 调至 120s。MCP 连接失败时系统**优雅降级**为仅 RAG。

---

### 7. 尚未使用但 SDK 已具备的扩展点（Phase 3+）

| 扩展点 | 潜在用途 |
|--------|----------|
| `output_type` + Pydantic | 强制诊断报告 JSON 结构 |
| `input_filter` on handoff | Handoff 时剥离 tool call 历史 |
| `RunContextWrapper.context` | 注入患者 ID、权限等业务上下文 |
| Guardrails | 医疗敏感词 / 急症预警 |
| Sandbox Agents | Phase 3 Python 沙箱计算 |
| Tracing | 生产环境链路追踪（需 OpenAI 或自定义 Processor） |

---

## 三、一句话总括（修订版）

OpenAI Agents SDK 以 **Agent + Runner** 为运行时内核，通过 **function_tool（Pydantic Schema）**、**handoff**、**Session**、**MCP** 等声明式 API，用少量代码实现多模型、多工具、多 Agent 协作；本项目在对接硅基流动时，进一步验证了 **第三方 Chat Completions 兼容**、**strict_mode 降级**、**应用层 EntryRouter + SDK Handoff 组合** 等生产排雷模式。

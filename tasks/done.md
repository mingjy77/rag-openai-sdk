# 医疗多智能体系统 — 完成进度

> 基于 [OpenAI Agents SDK](https://github.com/openai/openai-agents-python)（`openai-agents`）  
> 最后更新：2026-06-02

---

## 阶段总览

| 阶段 | 状态 | SDK 能力体现 |
|------|------|--------------|
| Phase 1：Handoff + RAG | ✅ 已完成 | Agent / Runner / function_tool / 第三方 Model |
| Phase 2：MCP + Memory | ✅ 已完成 | MCPServerStdio / SQLiteSession / session_input_callback |
| Web UI：Gradio 可视化 | ✅ 已完成 | 复用 `MedicalAgentSystem.chat()`，无额外 Agent 层 |
| Phase 3：Cube Sandbox | ⏸ 暂缓 | Sandbox Agents（待环境就绪） |

---

## Phase 1：SDK 底座与 Handoff 架构 ✅

### 交付物

| 文件 | 说明 |
|------|------|
| `main.py` | `MedicalAgentSystem` + `Runner.run` 统一入口；支持 `--demo` / `--ui` |
| `core/agents_factory.py` | `vision_agent` / `main_agent` 定义 |
| `core/router.py` | `EntryRouter` 图片检测 + `sanitize_history_for_text_agent` |
| `core/multimodal.py` | `build_image_input` 多模态消息构建（CLI / UI 共用） |
| `core/context.py` | `AppContext` + `RunContextWrapper` 注入 MCP |
| `tools/rag.py` | `search_guidelines` RAG 工具 |
| `config/settings.py` | 硅基流动 API / 模型配置 |

### OpenAI Agents SDK 能力体现

#### ✅ Agent + Runner 运行时

- 全部对话由 `await Runner.run(start_agent, user_input, session, run_config)` 驱动。
- SDK 自动处理 tool call 循环，无需手写 ReAct。

#### ✅ 第三方 OpenAI 兼容端点

```python
set_default_openai_client(AsyncOpenAI(base_url="https://api.siliconflow.cn/v1", ...))
set_default_openai_api("chat_completions")
OpenAIChatCompletionsModel(model="...", openai_client=client)
```

- 同一套 SDK API 对接硅基流动，vision / main 各绑不同 Model。

#### ✅ `@function_tool` + Pydantic

- `search_guidelines(query, top_k)` 自动注册为 LLM 工具。
- `SearchGuidelinesInput` Pydantic 模型定义参数语义。
- `@function_tool(strict_mode=False)` 规避第三方 API 对 strict JSON Schema 的不兼容（Trap 2）。

#### 🔧 编排式 Handoff（替代 SDK 原生 LLM Handoff）

硅基流动 Qwen3-VL 在请求中带 `tools` / `handoffs` 时返回空内容，故 **未使用** SDK 原生 `handoff()` 触发交接，改由应用层编排：

```python
# main.py — 连续两次 Runner.run，Session 自动持久化中间结果
vision_result = await Runner.run(vision_agent, user_input, session=session, ...)
main_result = await Runner.run(main_agent, follow_up_text, session=session, ...)
```

- `vision_agent` 不挂载 handoffs / tools，专注影像描述。
- `main_agent` 从 Session 读取 vision 报告文本，综合 RAG / MCP 给出建议。

#### 🔧 应用层 EntryRouter（配合 SDK，非替代）

- 检测 `image_url` → 强制走 `_chat_with_image_handoff`。
- 避免 DeepSeek 直接处理图片导致 API 报错（Trap 1）。
- 多模态消息格式适配：`text` + `image_url`（硅基流动 Chat Completions 要求）。

### 验证结果

| 测试项 | 结果 |
|--------|------|
| `--demo` RAG 检索 + 主控回答 | ✅ 通过（~14 min，含 API 重试；正确调用 `search_guidelines`） |
| RAG 索引构建（Embedding + FAISS） | ✅ 5 个文档片段 |
| API 鉴权（硅基流动） | ✅ 200 OK |

---

## Phase 2：MCP WebSearch + 会话记忆 ✅

### 交付物

| 文件 | 说明 |
|------|------|
| `tools/mcp_search.py` | `MCPSearchManager` + `@function_tool` 桥接 `search` |
| `core/memory.py` | `ConversationMemoryManager` 滑动窗口 + 摘要 |
| `scripts/test_flows.py` | MCP 连接 / 搜索 / Handoff 集成测试 |

### OpenAI Agents SDK 能力体现

#### 🔧 MCP 桥接（非 Agent 原生 `mcp_servers` 挂载）

SDK 原生 `mcp_servers=[...]` 挂载时，DeepSeek V4 面对多工具 schema 响应极慢，故改为：

```python
# tools/mcp_search.py — MCPServerStdio 独立连接 + function_tool 桥接
@function_tool(strict_mode=False)
async def web_search(ctx: RunContextWrapper[AppContext], query: str) -> str:
    return await ctx.context.mcp_manager.call_search(query)
```

- `MCPServerStdio`（npx open-websearch）/ `MCPServerStreamableHttp` 双模式。
- `async connect()` / `cleanup()` 生命周期管理，不阻塞 asyncio 事件循环。
- 默认搜索引擎 **Bing**（国内 DuckDuckGo 易超时）。

#### ✅ SQLiteSession 持久化

```python
session = SQLiteSession(session_id)
await Runner.run(..., session=session)
```

- 多轮对话历史自动读写，含 tool call 与 Handoff 中间消息。
- CLI / Web UI 交互模式无需手动维护 `messages` 列表。

#### ✅ session_input_callback 历史钩子

```python
RunConfig(session_input_callback=memory.session_input_callback)
```

- SDK 官方扩展点：在模型调用前合并 / 裁剪 `history + new_input`。
- 本项目：轮数 > 10 时摘要前 6 轮，裁剪过期历史后再送入模型。

#### 🔧 自定义记忆压缩（基于 SDK Session 扩展）

- 摘要模型（Qwen2.5-7B）生成「历史病历摘要」。
- 动态注入 `main_agent.instructions`（非 SDK 原生 compact，但复用 Session 钩子）。

### 验证结果

| 测试项 | 结果 |
|--------|------|
| MCP 连接（stdio / npx） | ✅ 6 个工具；首次 npx 拉包约 5–10s |
| MCP 搜索对话 | ✅ 单独测试 ~15s；完整套件偶发 API 超时 |
| Session 多轮持久化 | ✅ |
| 记忆压缩逻辑 | ✅ 代码完成 |

---

## Web UI：Gradio 可视化界面 ✅

### 交付物

| 文件 | 说明 |
|------|------|
| `ui/app.py` | Gradio 6.x Web UI：聊天、图片上传、MCP 开关、会话管理 |
| `ui/__init__.py` | 包标识 |
| `requirements.txt` | 新增 `gradio>=6.0.0` |

### 功能

| 功能 | 说明 |
|------|------|
| 纯文本问诊 | 输入问题 → `main_agent` + RAG |
| 医学影像上传 | 自动 `build_image_input` → 编排式 Handoff |
| MCP 开关 | 勾选启用 Bing 网络搜索 |
| 会话管理 | 新建会话 / 清空对话；独立 `session_id` |
| 状态面板 | RAG / MCP / 路由信息实时展示 |

### 启动方式

```powershell
python main.py --ui          # 或 --web
python ui/app.py             # 直接启动
# 默认地址：http://127.0.0.1:7860
```

### 验证结果

| 测试项 | 结果 |
|--------|------|
| 模块导入 | ✅ |
| HTTP 访问 `127.0.0.1:7860` | ✅ 200 OK |
| UI 对话后端（RAG，无 MCP） | ✅ ~9 min（硅基流动 API 较慢） |
| Gradio 6.x API 兼容 | ✅ 已修复（见排雷记录） |

---

## Phase 3：Cube Sandbox ⏸ 暂缓

| 计划能力 | SDK 对应特性 | 状态 |
|----------|--------------|------|
| `execute_python_analysis` 工具 | `@function_tool` | 未开始 |
| 隔离 Python 执行 | Sandbox Agents（SDK 0.14+） | 待 WSL2 沙箱就绪 |
| 计算重试上限 | Tool loop / `max_retry_attempts` | 未开始 |
| 端到端测试 | Runner 多 Agent 链路 | 未开始 |

---

## SDK 特性使用清单（速查）

| SDK 特性 | Phase 1 | Phase 2 | Web UI | Phase 3 |
|----------|---------|---------|--------|---------|
| `Agent` | ✅ | ✅ | — | — |
| `Runner.run` | ✅ | ✅ | ✅ | — |
| `@function_tool` | ✅ | ✅ | — | 计划 |
| `handoff()` | ❌ 改用编排式 | — | — | 计划 |
| `OpenAIChatCompletionsModel` | ✅ | ✅ | ✅ | — |
| `SQLiteSession` | — | ✅ | ✅ | — |
| `RunConfig.session_input_callback` | — | ✅ | ✅ | — |
| `MCPServerStdio` / `StreamableHttp` | — | ✅ | ✅ | — |
| Agent 原生 `mcp_servers` | — | ❌ 改桥接 | — | — |
| `output_type` 结构化输出 | — | — | — | 可选 |
| Guardrails | — | — | — | 可选 |
| Tracing | ❌ 主动关闭 | ❌ | ❌ | 可选 |
| Sandbox Agents | — | — | — | ⏸ |

---

## 已知问题与排雷记录

| 问题 | 原因 | 处理 |
|------|------|------|
| DeepSeek 收到图片报错 | 不支持多模态 | EntryRouter + 编排式 Handoff |
| `input_image` 格式 400 | 硅基流动仅支持 `image_url` | `build_image_input` 改用 Chat Completions 格式 |
| tool calling strict 报错 | 第三方 API 兼容性 | `strict_mode=False` |
| Windows 控制台 emoji 崩溃 | GBK 编码 | `main.py` 启动时切换 UTF-8 |
| MCP 首次连接超时 | npx 下载 + 默认 5s 超时 | `client_session_timeout_seconds=120` |
| Qwen3-VL + handoffs 空回复 | 硅基流动 VL 模型不支持 tools | 编排式双 `Runner.run` Handoff |
| Session 历史含图片致 DeepSeek 400 | 非 VLM 收到 image_url | `sanitize_history_for_text_agent` |
| MCP 搜索 DuckDuckGo 超时 | 国内网络 | 默认引擎改 `bing` |
| DeepSeek + 长 Handoff Prompt 极慢 | `RECOMMENDED_PROMPT_PREFIX` 过长 | main_agent 使用精简 instructions |
| SDK 原生 `mcp_servers` 挂载过慢 | 多工具 schema + DeepSeek V4 | `@function_tool` + `RunContextWrapper` 桥接 MCP |
| Gradio 6.x 启动报错 | `type` / `css` / `theme` API 变更 | `css`/`theme` 移至 `launch()`；`buttons=["copy"]` |
| 硅基流动 API 响应慢 | DeepSeek V4 tool calling 延迟 | 首次对话 5–15 min 属正常；可关 MCP 加速 |

---

## 集成测试（Windows 本机验证）

运行：`python scripts/test_flows.py`

| 测试项 | 结果 | 说明 |
|--------|------|------|
| MCP 连接 | ✅ | stdio + npx，`MCPServerStdio`，6 个工具 |
| MCP 搜索对话 | ✅ / ⚠️ | 单独测试 ~15s 通过；完整套件偶发 `APIConnectionError`（API 超时） |
| 图片 Handoff | ✅ / ⚠️ | 单独测试 ~10 min 通过；完整套件偶发 Session 残留图片 400 |

**Windows 可行性结论：** 可行。需 Node.js 22+ / npx；推荐 Bing 搜索引擎；首次 npx 拉包约 5–10s；API 稳定时建议分项单独跑测。

---

## 项目入口速查

| 命令 | 用途 |
|------|------|
| `python main.py` | CLI 交互对话 |
| `python main.py --demo` | 非交互 RAG 演示 |
| `python main.py --ui` | 启动 Gradio Web UI |
| `python scripts/test_flows.py` | 集成测试（MCP + Handoff） |

---

## 下一步

1. ~~稳定 MCP 连接~~ ✅
2. ~~完整跑通 vision Handoff 端到端测试~~ ✅
3. ~~Gradio Web UI~~ ✅
4. Phase 3：Cube Sandbox + Sandbox Agents 集成（待远程 Ubuntu 沙箱就绪）
5. 可选：UI 启动预热（后台预建 RAG 索引）、集成测试超时阈值调优

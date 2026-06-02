这是一套为你量身定制的、面向 Cursor (Composer/Agent 模式) 的 3 阶段 `task.md` 提示词。

作为架构师，我在这三份提示词中**直接植入了“排雷逻辑”**（多模态消息兼容性拦截、严格模式降级策略），确保 Cursor 生成的代码不仅能跑通，还能在实际对接硅基流动 API 时避免报错。

你可以按顺序新建 `skills1.md`, `skills2.md`, `skills3.md`，然后分别喂给 Cursor。
尽量使用 openai-agent-sdk（https://github.com/openai/openai-agents-python/blob/main/README.md）实现任务，因为 我想要 它具有 tasks\openai-agent-sdk-knowledge.md中描述的优良特性。

补充：
使用的 依赖环境是：
.venv\Scripts\pip install -r requirements.txt

---

### 阶段一：基础框架、多智能体 Handoff 与 RAG (skills1.md)

**核心目标：** 搭建基于 `openai-agents-python` 的底座，实现“视觉模型”与“主控模型”的安全交接，并接入本地医疗知识库。

```markdown
# 医疗多智能体系统 - Phase 1: SDK 底座与 Handoff 架构
你是一位精通 `openai-agents-python` (OpenAI Agents SDK) 的 AI 架构师。请基于 Python `asyncio` 

## 核心架构要求
1. **模型端点**：统一切换为硅基流动 (SiliconFlow) API (`https://api.siliconflow.cn/v1`)。
2. **多智能体定义**：
   - `vision_agent`: 使用 `Qwen/Qwen3-VL-8B-Instruct`，专职医学影像解析。
   - `main_agent`: 使用 `deepseek-ai/DeepSeek-V4-Pro`，作为医疗主控大脑。
3. **RAG 工具 (`tools/rag.py`)**：使用 `Qwen/Qwen3-Embedding-8B` 和 `faiss-cpu` 构建本地检索工具 `search_guidelines`，并作为 `main_agent` 的 Tool，用于检索 本地的 医疗知识文档/医疗知识.txt（后续会补全）。

## ⚠️ 架构师排雷指南 (必须严格执行)
- **多模态崩溃拦截 (Trap 1)**：DeepSeek 处理带有 `image_url` 的消息会直接报错。**严禁**将包含图片的原始 Message 直接扔给 `main_agent`。
  - **解决方案**：实现一个 `EntryRouter`。拦截用户输入，如果检测到图片上传，**强制首发路由**给 `vision_agent`。`vision_agent` 提取出纯文本诊断报告后，使用 SDK 原生的 `Handoff(target=main_agent)` 将纯文本上下文移交给 `main_agent`。
- **Schema 严格模式兼容 (Trap 2)**：第三方 API 对 OpenAI 的 `strict: true` 结构化输出支持不稳定。在使用 Pydantic 定义 Tools 时，请保持 Schema 简单，并全局/局部关闭原生 SDK 强制注入的 `strict=True` 参数（若 SDK 支持），或通过标准 `function calling` 格式规避报错。

## 交付任务
1. 搭建项目结构，初始化 SDK 的 `Agent` 和 `Runner`。
2. 完成 RAG 工具的 Pydantic 模型定义。
3. 实现包含图片路由拦截和 `Handoff` 机制的核心 `main.py` 入口。

```

---

### 阶段二：动态网络搜索 MCP 与 会话记忆管理 (skills2.md)

**核心目标：** 引入 MCP 标准协议扩充动态外部知识，并利用 SDK 或自定义机制解决上下文超长溢出问题。

```markdown
# 医疗多智能体系统 - Phase 2: MCP WebSearch 与 Memory
在 Phase 1 的基础上，为系统引入动态网络检索能力，并强化主控大脑的记忆管理。

## 核心架构要求
1. **MCP WebSearch 接入 (`tools/mcp_search.py`)**：
   - 编写一个 MCP Client，对接本地运行的 `open-websearch` MCP Server。
   - 动态获取 Server 暴露的搜索 Tool，将其适配并注入为 `main_agent` (DeepSeek) 可调用的 OpenAI Agent SDK 工具。
2. **上下文截断与记忆压缩 (`core/memory.py`)**：
   - 医疗问诊极易造成 Context Window 溢出。
   - 挂载一个前置 Hook 或对 SDK 的 History 列表进行管理：当对话轮数超过阈值（如 10 轮）时，调用轻量级模型对前 6 轮对话进行摘要。
   - 将生成的“历史病历摘要”动态注入到 `main_agent` 的 `instructions` (System Prompt) 中，并裁剪过期的 History。

## ⚠️ 架构师排雷指南
- **异步锁与并发安全**：MCP 客户端的初始化和查询涉及网络 IO，必须使用 `async/await`。确保在 SDK 的 Agent Loop 中调用 MCP 工具时不会阻塞主事件循环。
- **多轮次丢失问题**：在执行 Handoff (交接) 操作后，确保 `vision_agent` 提取的图像分析结果被以 `assistant` 或 `tool` 的身份正确持久化在会话中，不能在 Handoff 过程中丢失关键病症描述。

## 交付任务
1. 实现 `MCPSearchTool` 并挂载至 `main_agent`。
2. 实现会话滑动窗口与自动摘要压缩机制。

```

---

### 阶段三：Cube Sandbox 本地代码沙箱隔离 (skills3.md)

**核心目标：** 赋予 DeepSeek 数据科学家级别的计算能力，防止复杂生理指标换算或趋势分析时的计算幻觉。

```markdown
# 医疗多智能体系统 - Phase 3: Cube Sandbox 硬核计算
现在我们要赋予主控大脑处理表格数据、生成图表和执行硬核计算的能力。目标环境为部署在 WSL2/Ubuntu 上的 Cube Sandbox。

## 核心架构要求
1. **沙箱工具开发 (`tools/sandbox.py`)**：
   - 定义一个强大的工具 `execute_python_analysis(code: str) -> dict`。
   - 工具内部通过 HTTP POST 请求发送代码到本地 WSL2 沙箱服务 (假设 endpoint 为 `http://localhost:8080/run`)。
2. **深度集成与 Prompt 增强**：
   - 更新 `main_agent` (DeepSeek) 的 `instructions`：明确告知它拥有一个隔离的 Python 沙箱环境。当面对多项血液指标对比、药代动力学计算、或需要绘制生理指标趋势图时，**必须**写 Python 代码调用沙箱，而不是直接猜答案。
   - 处理沙箱返回的 `stdout` (文本) 和生成的图片 (Base64)。将图片 Base64 转化为 Markdown 语法或特定的占位符返回给前端用户。

## ⚠️ 架构师排雷指南
- **无限循环死锁防护**：大模型写代码容易报错重试。在使用 SDK 的 Tool Calling 时，必须在工具内部或 Runner 层加入**最大重试次数 (Max Retries)** 限制（比如最多试错 3 次）。如果代码一直报错，强制返回错误日志让大模型直接回答“计算失败”，防止 Token 耗尽。
- **环境隔离断言**：在 Prompt 中明确禁止 DeepSeek 尝试执行系统级危险命令（如 `os.system('rm -rf /')`），虽然在 Cube 沙箱中这是安全的，但明确指令可以减少越狱行为的发生概率。

## 交付任务
1. 实现带有超时控制和重试机制的 `CubeSandboxTool`。
2. 完善多 Agent (影像解析 -> 沙箱计算 -> RAG检索 -> 综合诊断) 的端到端测试用例。

```

---

这套提示词结构规避了框架带来的潜在致命错误。针对这个全新的架构设计，你在规划 WSL2 与宿主机 (MacBook) 之间的 Cube Sandbox 网络通信时，是否已经确定了端口映射方案或具体的 HTTP 交互格式？暂时没有，后面再 解决 cube sandbox的问题，目前暂时不实现，沙盒 还没有就绪。
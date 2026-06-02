# 医疗多智能体系统

基于 [OpenAI Agents SDK](https://github.com/openai/openai-agents-python) 构建的医疗问诊多智能体系统，对接硅基流动 (SiliconFlow) API，支持影像分析 Handoff、本地 RAG 检索、MCP 网络搜索与会话记忆压缩。

## 架构概览

```mermaid
flowchart LR
    User[用户输入] --> Router{EntryRouter}
    Router -->|含图片| Vision[vision_agent<br/>Qwen3-VL-8B]
    Router -->|纯文本| Main[main_agent<br/>DeepSeek-V4-Pro]
    Vision -->|Handoff 纯文本报告| Main
    Main --> RAG[search_guidelines<br/>本地 FAISS]
    Main --> MCP[open-websearch MCP]
    Main --> Memory[会话记忆压缩]
```

### 智能体分工

| Agent | 模型 | 职责 |
|-------|------|------|
| `vision_agent` | `Qwen/Qwen3-VL-8B-Instruct` | 医学影像解析，输出纯文本报告 |
| `main_agent` | `deepseek-ai/DeepSeek-V4-Pro` | 综合诊疗咨询，调用 RAG / MCP 工具 |

### 排雷设计

1. **多模态拦截**：DeepSeek 无法处理 `image_url`，`EntryRouter` 检测到图片时强制首发 `vision_agent`，经 Handoff 移交纯文本后再由 `main_agent` 处理。
2. **Schema 兼容**：自定义工具使用 `@function_tool(strict_mode=False)`，避免第三方 API 对 `strict: true` 支持不稳定导致报错。

## 项目结构

```
rag_agent_sdk/
├── main.py                    # CLI 入口与 MedicalAgentSystem
├── config/settings.py         # API 端点、模型名、记忆阈值
├── core/
│   ├── agents_factory.py      # Agent 定义与 Handoff
│   ├── router.py              # EntryRouter 图片检测
│   └── memory.py              # 滑动窗口 + 自动摘要
├── tools/
│   ├── rag.py                 # search_guidelines (FAISS + Embedding)
│   └── mcp_search.py          # open-websearch MCP 客户端
└── 医疗知识文档/               # 本地 RAG 知识库 (*.txt)
```

## 环境要求

- Python 3.10+
- [硅基流动 API Key](https://cloud.siliconflow.cn)
- （可选）Node.js 18+ — 用于 stdio 模式启动 `open-websearch` MCP

## 快速开始

### 1. 安装依赖

```powershell
cd rag_agent_sdk
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
```

### 2. 配置环境变量

```powershell
copy .env.example .env
```

编辑 `.env`，填入你的 API Key：

```env
SILICONFLOW_API_KEY=sk-your-api-key-here
```

可选：若已本地运行 open-websearch HTTP 服务，可设置：

```env
WEBSEARCH_MCP_URL=http://localhost:3000/mcp
```

### 3. 运行

**交互式对话：**

```powershell
.venv\Scripts\python main.py
```

**演示模式**（不启用 MCP，测试 RAG + 主控 Agent）：

```powershell
.venv\Scripts\python main.py --demo
```

输入 `quit` 或 `exit` 退出交互模式。

### 4. 图片分析

在交互模式中直接输入本地图片路径，系统会自动构建多模态消息并路由到 `vision_agent`：

```
您: C:\path\to\chest_xray.png
```

## 配置说明

在 `config/settings.py` 或通过环境变量可调整：

| 配置项 | 默认值 | 说明 |
|--------|--------|------|
| `base_url` | `https://api.siliconflow.cn/v1` | API 端点 |
| `vision_model` | `Qwen/Qwen3-VL-8B-Instruct` | 视觉模型 |
| `main_model` | `deepseek-ai/DeepSeek-V4-Pro` | 主控模型 |
| `embedding_model` | `Qwen/Qwen3-Embedding-8B` | RAG 嵌入模型 |
| `summary_model` | `Qwen/Qwen2.5-7B-Instruct` | 记忆摘要模型 |
| `memory_turn_threshold` | `10` | 触发摘要的轮数阈值 |
| `memory_summarize_turns` | `6` | 每次摘要的早期轮数 |

## 本地知识库

将 `.txt` 文件放入 `医疗知识文档/` 目录，启动时会自动分块、向量化并建立 FAISS 索引。`main_agent` 可通过 `search_guidelines` 工具检索相关内容。

## MCP 网络搜索

默认通过 `npx open-websearch@latest` 以 stdio 模式启动 MCP Server。若连接失败，系统会自动降级为仅使用本地 RAG，不影响主流程。

Windows 下需确保 `npx` 在 PATH 中可用。

## 实现阶段

| 阶段 | 状态 | 内容 |
|------|------|------|
| Phase 1 | ✅ 已完成 | SDK 底座、Handoff、RAG、EntryRouter |
| Phase 2 | ✅ 已完成 | MCP WebSearch、会话记忆压缩 |
| Phase 3 | ⏸ 暂缓 | Cube Sandbox 本地代码沙箱（待环境就绪） |

## 免责声明

本系统仅供学习与辅助参考，**不能替代专业医疗诊断与线下就医**。任何健康决策请咨询持证医务人员。

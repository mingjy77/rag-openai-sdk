"""open-websearch MCP 客户端封装。"""

from __future__ import annotations

import json
import logging
import os
import sys

from agents import RunContextWrapper, function_tool
from agents.mcp import MCPServerStdio, MCPServerStreamableHttp

from config.settings import Settings, get_settings
from core.context import AppContext

logger = logging.getLogger(__name__)


def create_websearch_mcp_server(settings: Settings | None = None):
    """创建 open-websearch MCP Server 连接。

    优先使用 HTTP 模式（WEBSEARCH_MCP_URL），否则回退到 stdio + npx。
    """
    settings = settings or get_settings()

    if settings.websearch_mcp_url:
        logger.info("使用 HTTP 模式连接 MCP: %s", settings.websearch_mcp_url)
        return MCPServerStreamableHttp(
            name="open-websearch",
            params={
                "url": settings.websearch_mcp_url,
                "timeout": 30,
            },
            cache_tools_list=True,
            max_retry_attempts=3,
            client_session_timeout_seconds=120,
        )

    env = {
        **os.environ,
        "MODE": "stdio",
        "DEFAULT_SEARCH_ENGINE": "bing",
        "ALLOWED_SEARCH_ENGINES": "bing,duckduckgo,exa",
    }
    # 国内网络访问 DuckDuckGo 常需代理，可在 .env 或系统环境变量中设置 USE_PROXY=true
    if os.getenv("USE_PROXY", "").lower() in ("true", "1", "yes"):
        env["USE_PROXY"] = "true"
        if proxy := os.getenv("PROXY_URL"):
            env["PROXY_URL"] = proxy

    if sys.platform == "win32":
        params = {
            "command": "cmd",
            "args": ["/c", "npx", "-y", "open-websearch@latest"],
            "env": env,
        }
    else:
        params = {
            "command": "npx",
            "args": ["-y", "open-websearch@latest"],
            "env": env,
        }

    logger.info("使用 stdio 模式启动 open-websearch MCP")
    return MCPServerStdio(
        name="open-websearch",
        params=params,
        cache_tools_list=True,
        max_retry_attempts=3,
        client_session_timeout_seconds=120,
    )


class MCPSearchManager:
    """管理 MCP Server 生命周期，确保 async 连接与清理。"""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.server = create_websearch_mcp_server(self.settings)
        self._connected = False

    async def connect(self) -> None:
        if not self._connected:
            await self.server.connect()
            self._connected = True

    async def cleanup(self) -> None:
        if self._connected:
            await self.server.cleanup()
            self._connected = False

    async def __aenter__(self):
        await self.connect()
        return self.server

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.cleanup()
        return False


def _extract_tool_text(result) -> str:
    if hasattr(result, "content") and result.content:
        parts = []
        for block in result.content:
            text = getattr(block, "text", None)
            if text:
                parts.append(text)
        if parts:
            return "\n".join(parts)
    return str(result)


@function_tool(name_override="search", strict_mode=False)
async def web_search(
    ctx: RunContextWrapper[AppContext],
    query: str,
    limit: int = 5,
) -> str:
    """通过 MCP open-websearch 搜索互联网，engines 默认 bing，返回 JSON 结果。"""
    mgr = ctx.context.mcp_manager if ctx.context else None
    if not mgr or not mgr._connected:
        return "MCP 搜索服务未连接，请检查 Node.js/npx 或配置 WEBSEARCH_MCP_URL。"

    try:
        result = await mgr.server.call_tool(
            "search",
            {"query": query, "limit": limit, "engines": ["bing"]},
        )
        return _extract_tool_text(result)
    except Exception as exc:
        logger.warning("MCP search 调用失败: %s", exc)
        return json.dumps({"error": str(exc), "query": query}, ensure_ascii=False)

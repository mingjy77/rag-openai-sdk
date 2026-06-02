"""应用级 RunContext，向 function_tool 注入 MCP 等依赖。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from tools.mcp_search import MCPSearchManager


@dataclass
class AppContext:
    mcp_manager: MCPSearchManager | None = None

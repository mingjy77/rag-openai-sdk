"""各环节耗时统计。"""

from __future__ import annotations

import time
from dataclasses import dataclass, field


@dataclass
class StageTimer:
    """记录流水线各阶段耗时（毫秒）。"""

    _started_at: float = field(default_factory=time.perf_counter)
    _last_mark: float = field(default_factory=time.perf_counter)
    stages: list[tuple[str, float]] = field(default_factory=list)

    def mark(self, name: str) -> None:
        now = time.perf_counter()
        self.stages.append((name, (now - self._last_mark) * 1000))
        self._last_mark = now

    @property
    def total_ms(self) -> float:
        return (time.perf_counter() - self._started_at) * 1000

    def summary(self) -> str:
        lines = [f"- {name}：{ms:.0f} ms" for name, ms in self.stages]
        lines.append(f"- **合计**：{self.total_ms:.0f} ms")
        return "\n".join(lines)

    def summary_inline(self) -> str:
        parts = [f"{name} {ms:.0f}ms" for name, ms in self.stages]
        parts.append(f"合计 {self.total_ms:.0f}ms")
        return " · ".join(parts)

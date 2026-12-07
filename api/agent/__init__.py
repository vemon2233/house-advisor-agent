"""Agent 包（V2-T01）：AI Agent 范式的核心——运行时 + 9 工具面 + 系统提示词。

分层：runtime（循环/挂起/护栏）调 tools（工具入口执法硬漏斗）调既有层
（GuardedDAL / rules.engine / obs）；prompt 只做软引导。V2-T02 在其上加 SSE 传输。
"""

from api.agent.prompt import build_system_prompt
from api.agent.runtime import run_turn

__all__ = ["build_system_prompt", "run_turn"]

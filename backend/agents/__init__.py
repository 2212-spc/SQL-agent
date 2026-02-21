"""
Agents模块

核心导出：
- SQLBotAgent: 主 Agent 入口
- AgentState / OutputMode / DataFormat: Pipeline 状态类型

其他组件请按需从子模块导入：
- backend.agents.router_agent
- backend.agents.multi_candidate_generator
- backend.agents.clarification_agent
- backend.agents.pipeline.*
"""

from .sqlbot_agent import SQLBotAgent
from .pipeline.state import AgentState, OutputMode, DataFormat

__all__ = [
    'SQLBotAgent',
    'AgentState',
    'OutputMode',
    'DataFormat',
]

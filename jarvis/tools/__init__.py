"""Build the complete Jarvis tool registry."""

from __future__ import annotations

from jarvis.config import Settings
from jarvis.storage import Storage
from jarvis.tools.dev_tools import register_dev_tools
from jarvis.tools.productivity_tools import TimerManager, register_productivity_tools
from jarvis.tools.registry import ToolRegistry
from jarvis.tools.system_tools import register_system_tools
from jarvis.tools.web_tools import register_web_tools


def build_tool_registry(
    settings: Settings,
    storage: Storage,
    timer_manager: TimerManager,
) -> ToolRegistry:
    registry = ToolRegistry()
    register_system_tools(registry, settings)
    register_web_tools(registry, settings)
    register_productivity_tools(registry, storage, timer_manager)
    register_dev_tools(registry)
    return registry

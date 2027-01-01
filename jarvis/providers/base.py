"""Normalized provider interfaces and response dataclasses."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from jarvis.tools.registry import ToolRegistry


@dataclass
class ToolCallRequest:
    id: str
    name: str
    arguments: dict[str, Any] = field(default_factory=dict)


@dataclass
class ProviderResponse:
    text: str = ""
    tool_calls: list[ToolCallRequest] = field(default_factory=list)
    provider: str = "fallback"
    raw_message: dict[str, Any] | None = None


class LLMProvider(ABC):
    """Abstract interface for Jarvis reasoning backends."""

    name: str = "base"

    @abstractmethod
    async def generate(
        self,
        system_prompt: str,
        messages: list[dict[str, Any]],
        registry: ToolRegistry,
    ) -> ProviderResponse:
        """Generate a conversational reply or one or more tool call requests."""

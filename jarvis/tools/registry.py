"""Tool registry supporting OpenAI, Gemini, and Ollama function schemas."""

from __future__ import annotations

import inspect
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

ToolHandler = Callable[..., dict[str, Any] | Awaitable[dict[str, Any]]]


@dataclass
class ToolDefinition:
    """Single-source metadata and handler for a Jarvis action tool."""

    name: str
    description: str
    category: str
    parameters: dict[str, Any]
    handler: ToolHandler
    requires_confirmation: bool = False
    confirmation_message: Callable[[dict[str, Any]], str] | None = None

    def to_openai_schema(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }

    def to_gemini_schema(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "parameters": _strip_unsupported_gemini_fields(self.parameters),
        }

    def to_ollama_schema(self) -> dict[str, Any]:
        return self.to_openai_schema()

    def public_summary(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "category": self.category,
            "requires_confirmation": self.requires_confirmation,
            "parameters": list(self.parameters.get("properties", {}).keys()),
        }


def _strip_unsupported_gemini_fields(schema: dict[str, Any]) -> dict[str, Any]:
    """Ensure JSON schema dicts conform cleanly to Gemini function declarations."""
    cleaned: dict[str, Any] = {}
    for key, value in schema.items():
        if key == "additionalProperties":
            continue
        if isinstance(value, dict):
            cleaned[key] = _strip_unsupported_gemini_fields(value)
        elif isinstance(value, list):
            cleaned[key] = [
                _strip_unsupported_gemini_fields(item) if isinstance(item, dict) else item
                for item in value
            ]
        else:
            cleaned[key] = value
    return cleaned


@dataclass
class ToolExecutionResult:
    """Normalized outcome of running a tool."""

    name: str
    ok: bool
    summary: str
    data: dict[str, Any] = field(default_factory=dict)
    duration_ms: float = 0.0
    needs_confirmation: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "ok": self.ok,
            "summary": self.summary,
            "data": self.data,
            "duration_ms": round(self.duration_ms, 1),
            "needs_confirmation": self.needs_confirmation,
        }


class ToolRegistry:
    """Central registry for registering, describing, and executing tools."""

    def __init__(self) -> None:
        self._tools: dict[str, ToolDefinition] = {}

    def register(self, tool: ToolDefinition) -> None:
        self._tools[tool.name] = tool

    def get(self, name: str) -> ToolDefinition | None:
        return self._tools.get(name)

    def all_tools(self) -> list[ToolDefinition]:
        return list(self._tools.values())

    def openai_schemas(self) -> list[dict[str, Any]]:
        return [t.to_openai_schema() for t in self._tools.values()]

    def gemini_schemas(self) -> list[dict[str, Any]]:
        return [t.to_gemini_schema() for t in self._tools.values()]

    def ollama_schemas(self) -> list[dict[str, Any]]:
        return [t.to_ollama_schema() for t in self._tools.values()]

    def catalog(self) -> list[dict[str, Any]]:
        return [t.public_summary() for t in self._tools.values()]

    async def execute(
        self,
        name: str,
        arguments: dict[str, Any] | None = None,
        *,
        confirmed: bool = False,
    ) -> ToolExecutionResult:
        tool = self._tools.get(name)
        if not tool:
            return ToolExecutionResult(
                name=name,
                ok=False,
                summary=f"I don't have a tool named '{name}'.",
            )

        args = dict(arguments or {})

        if tool.requires_confirmation and not confirmed:
            prompt = (
                tool.confirmation_message(args)
                if tool.confirmation_message
                else f"Should I go ahead and run {name}?"
            )
            return ToolExecutionResult(
                name=name,
                ok=False,
                summary=prompt,
                data={"arguments": args},
                needs_confirmation=True,
            )

        started = time.perf_counter()
        try:
            sig = inspect.signature(tool.handler)
            valid_args = {
                k: v for k, v in args.items() if k in sig.parameters
            }
            if inspect.iscoroutinefunction(tool.handler):
                result = await tool.handler(**valid_args)
            else:
                result = tool.handler(**valid_args)
                if inspect.isawaitable(result):
                    result = await result

            elapsed = (time.perf_counter() - started) * 1000
            if not isinstance(result, dict):
                result = {"ok": True, "summary": str(result), "data": {}}
            return ToolExecutionResult(
                name=name,
                ok=bool(result.get("ok", True)),
                summary=str(result.get("summary", "Done.")),
                data=dict(result.get("data", {})),
                duration_ms=elapsed,
                needs_confirmation=bool(result.get("needs_confirmation", False)),
            )
        except Exception as exc:  # noqa: BLE001
            elapsed = (time.perf_counter() - started) * 1000
            return ToolExecutionResult(
                name=name,
                ok=False,
                summary=f"Action '{name}' failed: {exc}",
                duration_ms=elapsed,
            )

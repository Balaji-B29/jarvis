"""Local Ollama provider with tool calling support."""

from __future__ import annotations

import json
import uuid
from typing import Any

import httpx

from jarvis.providers.base import LLMProvider, ProviderResponse, ToolCallRequest
from jarvis.tools.registry import ToolRegistry


class OllamaProvider(LLMProvider):
    name = "ollama"

    def __init__(self, base_url: str = "http://localhost:11434", model: str = "llama3.2") -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model

    async def is_available(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=1.5) as client:
                resp = await client.get(f"{self.base_url}/api/tags")
                return resp.status_code == 200
        except Exception:  # noqa: BLE001
            return False

    async def generate(
        self,
        system_prompt: str,
        messages: list[dict[str, Any]],
        registry: ToolRegistry,
    ) -> ProviderResponse:
        normalized_messages: list[dict[str, Any]] = [
            {"role": "system", "content": system_prompt}
        ]
        for msg in messages:
            role = msg.get("role", "user")
            if role == "tool":
                normalized_messages.append(
                    {"role": "tool", "content": str(msg.get("content", ""))}
                )
            else:
                entry: dict[str, Any] = {
                    "role": role,
                    "content": str(msg.get("content", "") or ""),
                }
                if msg.get("tool_calls"):
                    entry["tool_calls"] = msg["tool_calls"]
                normalized_messages.append(entry)

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": normalized_messages,
            "tools": registry.ollama_schemas(),
            "stream": False,
        }

        async with httpx.AsyncClient(timeout=45.0) as client:
            resp = await client.post(f"{self.base_url}/api/chat", json=payload)
            if resp.status_code == 400:
                # Model may not support native tools; retry plain chat
                payload.pop("tools", None)
                resp = await client.post(f"{self.base_url}/api/chat", json=payload)
            resp.raise_for_status()
            data = resp.json()

        msg = data.get("message") or {}
        tool_calls: list[ToolCallRequest] = []
        for tc in msg.get("tool_calls") or []:
            fn = tc.get("function") or {}
            args = fn.get("arguments") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {}
            tool_calls.append(
                ToolCallRequest(
                    id=f"oll_{uuid.uuid4().hex[:8]}",
                    name=fn.get("name", ""),
                    arguments=dict(args),
                )
            )

        return ProviderResponse(
            text=(msg.get("content") or "").strip(),
            tool_calls=tool_calls,
            provider=self.name,
            raw_message=msg,
        )

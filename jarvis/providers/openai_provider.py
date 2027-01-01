"""OpenAI Chat Completions provider with native function calling."""

from __future__ import annotations

import json
from typing import Any

import httpx

from jarvis.providers.base import LLMProvider, ProviderResponse, ToolCallRequest
from jarvis.tools.registry import ToolRegistry


class OpenAIProvider(LLMProvider):
    name = "openai"

    def __init__(self, api_key: str, model: str = "gpt-4o-mini") -> None:
        self.api_key = api_key
        self.model = model

    async def generate(
        self,
        system_prompt: str,
        messages: list[dict[str, Any]],
        registry: ToolRegistry,
    ) -> ProviderResponse:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [{"role": "system", "content": system_prompt}, *messages],
            "tools": registry.openai_schemas(),
            "tool_choice": "auto",
            "temperature": 0.6,
        }

        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                "https://api.openai.com/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()

        choice = (data.get("choices") or [{}])[0]
        msg = choice.get("message") or {}
        tool_calls: list[ToolCallRequest] = []
        for tc in msg.get("tool_calls") or []:
            fn = tc.get("function") or {}
            raw_args = fn.get("arguments") or "{}"
            try:
                parsed = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
            except json.JSONDecodeError:
                parsed = {}
            tool_calls.append(
                ToolCallRequest(
                    id=tc.get("id", f"call_{fn.get('name', 'tool')}"),
                    name=fn.get("name", ""),
                    arguments=parsed,
                )
            )

        return ProviderResponse(
            text=(msg.get("content") or "").strip(),
            tool_calls=tool_calls,
            provider=self.name,
            raw_message=msg,
        )

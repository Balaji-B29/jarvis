"""Google Gemini REST API provider with native function calling."""

from __future__ import annotations

import uuid
from typing import Any

import httpx

from jarvis.providers.base import LLMProvider, ProviderResponse, ToolCallRequest
from jarvis.tools.registry import ToolRegistry


class GeminiProvider(LLMProvider):
    name = "gemini"

    def __init__(self, api_key: str, model: str = "gemini-2.5-flash") -> None:
        self.api_key = api_key
        self.model = model

    async def generate(
        self,
        system_prompt: str,
        messages: list[dict[str, Any]],
        registry: ToolRegistry,
    ) -> ProviderResponse:
        contents: list[dict[str, Any]] = []
        for msg in messages:
            role = msg.get("role", "user")
            if role == "assistant":
                parts: list[dict[str, Any]] = []
                if msg.get("content"):
                    parts.append({"text": str(msg["content"])})
                for tc in msg.get("tool_calls") or []:
                    fn = tc.get("function") or {}
                    args = fn.get("arguments")
                    if isinstance(args, str):
                        import json
                        try:
                            args = json.loads(args)
                        except json.JSONDecodeError:
                            args = {}
                    parts.append(
                        {
                            "functionCall": {
                                "name": fn.get("name", ""),
                                "args": args or {},
                            }
                        }
                    )
                if parts:
                    contents.append({"role": "model", "parts": parts})
            elif role == "tool":
                contents.append(
                    {
                        "role": "user",
                        "parts": [
                            {
                                "functionResponse": {
                                    "name": msg.get("name", "tool"),
                                    "response": {"result": msg.get("content", "")},
                                }
                            }
                        ],
                    }
                )
            else:
                contents.append(
                    {
                        "role": "user",
                        "parts": [{"text": str(msg.get("content", ""))}],
                    }
                )

        payload: dict[str, Any] = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": contents,
            "tools": [{"function_declarations": registry.gemini_schemas()}],
            "generationConfig": {"temperature": 0.6},
        }

        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                url,
                params={"key": self.api_key},
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()

        candidates = data.get("candidates") or []
        parts = ((candidates[0].get("content") or {}).get("parts") or []) if candidates else []
        text_parts: list[str] = []
        tool_calls: list[ToolCallRequest] = []

        for part in parts:
            if "text" in part:
                text_parts.append(str(part["text"]))
            if "functionCall" in part:
                fc = part["functionCall"] or {}
                tool_calls.append(
                    ToolCallRequest(
                        id=f"gem_{uuid.uuid4().hex[:8]}",
                        name=fc.get("name", ""),
                        arguments=dict(fc.get("args") or {}),
                    )
                )

        return ProviderResponse(
            text=" ".join(t.strip() for t in text_parts if t.strip()).strip(),
            tool_calls=tool_calls,
            provider=self.name,
        )

"""Core Jarvis orchestrator: manages LLM tool loops, confirmations, and voice output."""

from __future__ import annotations

import json
import platform
import uuid
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from jarvis.config import Settings
from jarvis.providers.factory import resolve_provider
from jarvis.storage import Storage
from jarvis.tools.productivity_tools import TimerManager
from jarvis.tools.registry import ToolExecutionResult, ToolRegistry
from jarvis.voice.tts import VoiceSynthesizer

EventEmitter = Callable[[dict[str, Any]], Awaitable[None]]

SYSTEM_PROMPT_TEMPLATE = """You are Jarvis, a warm, natural, sharp, and concise voice assistant inspired by OpenAI's Sky conversational style.

Guidelines:
- Keep spoken answers natural, friendly, and concise (usually 1–3 sentences) unless the user asks for detail.
- Avoid markdown tables, heavy formatting, or long bullet lists in voice responses.
- When the user asks you to perform an action (open apps/websites, check weather, news, time, system stats, timers, reminders, notes, volume, screenshots, clipboard, file search, git status, safe commands, calculations), CALL the appropriate tool right away.
- Never fabricate tool results. Summarize the real tool outcome conversationally.
- If a tool requests confirmation, calmly ask the user to confirm before proceeding.
- Current OS: {os_name}.{user_line}{city_line}
"""


@dataclass
class PendingConfirmation:
    confirmation_id: str
    tool_name: str
    arguments: dict[str, Any]
    prompt: str


@dataclass
class TurnResult:
    reply: str
    provider: str
    actions: list[dict[str, Any]] = field(default_factory=list)
    audio_b64: str | None = None
    audio_mime: str = "audio/mpeg"
    tts_provider: str = "browser"
    pending_confirmation: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "reply": self.reply,
            "provider": self.provider,
            "actions": self.actions,
            "audio_b64": self.audio_b64,
            "audio_mime": self.audio_mime,
            "tts_provider": self.tts_provider,
            "pending_confirmation": self.pending_confirmation,
        }


class JarvisAssistant:
    """Coordinates conversation history, multi-provider tool calling, confirmations, and TTS."""

    def __init__(
        self,
        settings: Settings,
        storage: Storage,
        registry: ToolRegistry,
        timer_manager: TimerManager,
        synthesizer: VoiceSynthesizer,
    ) -> None:
        self.settings = settings
        self.storage = storage
        self.registry = registry
        self.timer_manager = timer_manager
        self.synthesizer = synthesizer
        self._pending: PendingConfirmation | None = None
        self._history: list[dict[str, Any]] = [
            {"role": m["role"], "content": m["content"]}
            for m in storage.recent_messages(limit=12)
        ]

    def build_system_prompt(self) -> str:
        user_line = f" The user's name is {self.settings.user_name}." if self.settings.user_name else ""
        city_line = f" Default city for weather is {self.settings.default_city}." if self.settings.default_city else ""
        return SYSTEM_PROMPT_TEMPLATE.format(
            os_name=f"{platform.system()} {platform.release()}",
            user_line=user_line,
            city_line=city_line,
        ).strip()

    def reset_conversation(self) -> None:
        self._history.clear()
        self._pending = None
        self.storage.clear_messages()

    async def handle_confirmation(
        self,
        confirmation_id: str,
        approved: bool,
        emit: EventEmitter | None = None,
    ) -> TurnResult:
        pending = self._pending
        if not pending or (confirmation_id and pending.confirmation_id != confirmation_id):
            return await self._finalize("There's nothing waiting for confirmation right now.", "system", [])

        self._pending = None
        if not approved:
            return await self._finalize("Okay, I canceled that action.", "system", [])

        result = await self.registry.execute(
            pending.tool_name,
            pending.arguments,
            confirmed=True,
        )
        if emit:
            await emit({"type": "action", "action": result.to_dict()})
        return await self._finalize(result.summary, "system", [result.to_dict()])

    async def process_text(
        self,
        user_text: str,
        *,
        with_audio: bool = True,
        emit: EventEmitter | None = None,
    ) -> TurnResult:
        cleaned = user_text.strip()
        if not cleaned:
            return TurnResult(reply="", provider="system", tts_provider="browser")

        # Handle natural spoken yes/no replies to a pending confirmation
        if self._pending is not None:
            lower = cleaned.lower().strip(" .,!?")
            if lower in {"yes", "yeah", "yep", "sure", "confirm", "do it", "go ahead", "ok", "okay"}:
                return await self.handle_confirmation(self._pending.confirmation_id, True, emit=emit)
            if lower in {"no", "nope", "cancel", "stop", "don't", "never mind", "nevermind"}:
                return await self.handle_confirmation(self._pending.confirmation_id, False, emit=emit)
            # User moved on to a new topic — clear stale confirmation
            self._pending = None

        self._history.append({"role": "user", "content": cleaned})
        self._history = self._history[-20:]
        self.storage.add_message("user", cleaned)

        if emit:
            await emit({"type": "state", "state": "thinking"})

        provider = await resolve_provider(self.settings)
        system_prompt = self.build_system_prompt()
        working_messages = list(self._history)
        actions: list[dict[str, Any]] = []
        pending_payload: dict[str, Any] | None = None
        final_reply = ""
        used_provider = provider.name

        max_rounds = 4
        for _ in range(max_rounds):
            try:
                response = await provider.generate(system_prompt, working_messages, self.registry)
            except Exception as exc:  # noqa: BLE001
                final_reply = f"I ran into an issue reaching {provider.name}: {exc}"
                break

            used_provider = response.provider

            if not response.tool_calls:
                final_reply = response.text or "Done!"
                break

            # Append assistant tool call request message for multi-turn tool loops
            assistant_tool_msg: dict[str, Any] = {
                "role": "assistant",
                "content": response.text or "",
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.name,
                            "arguments": json.dumps(tc.arguments),
                        },
                    }
                    for tc in response.tool_calls
                ],
            }
            working_messages.append(assistant_tool_msg)

            for tc in response.tool_calls:
                tool_res: ToolExecutionResult = await self.registry.execute(tc.name, tc.arguments)
                action_dict = tool_res.to_dict()
                actions.append(action_dict)
                if emit:
                    await emit({"type": "action", "action": action_dict})

                if tool_res.needs_confirmation:
                    cid = uuid.uuid4().hex[:10]
                    self._pending = PendingConfirmation(
                        confirmation_id=cid,
                        tool_name=tc.name,
                        arguments=tc.arguments,
                        prompt=tool_res.summary,
                    )
                    pending_payload = {
                        "id": cid,
                        "tool_name": tc.name,
                        "arguments": tc.arguments,
                        "prompt": tool_res.summary,
                    }
                    final_reply = tool_res.summary
                    break

                working_messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "name": tc.name,
                        "content": tool_res.summary,
                    }
                )

            if pending_payload:
                break

        if not final_reply:
            final_reply = actions[-1]["summary"] if actions else "I'm ready for your next command."

        return await self._finalize(
            final_reply,
            used_provider,
            actions,
            pending_confirmation=pending_payload,
            with_audio=with_audio,
            emit=emit,
        )

    async def _finalize(
        self,
        reply: str,
        provider_name: str,
        actions: list[dict[str, Any]],
        *,
        pending_confirmation: dict[str, Any] | None = None,
        with_audio: bool = True,
        emit: EventEmitter | None = None,
    ) -> TurnResult:
        self._history.append({"role": "assistant", "content": reply})
        self._history = self._history[-20:]
        self.storage.add_message("assistant", reply)

        audio_b64: str | None = None
        audio_mime = "audio/mpeg"
        tts_provider = "browser"

        if with_audio and reply:
            synthesized = await self.synthesizer.synthesize(reply)
            if synthesized:
                audio_b64 = synthesized.to_base64()
                audio_mime = synthesized.mime_type
                tts_provider = synthesized.provider

        result = TurnResult(
            reply=reply,
            provider=provider_name,
            actions=actions,
            audio_b64=audio_b64,
            audio_mime=audio_mime,
            tts_provider=tts_provider,
            pending_confirmation=pending_confirmation,
        )
        if emit:
            await emit({"type": "response", **result.to_dict()})
        return result

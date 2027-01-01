"""Built-in offline intent router so every core Jarvis action works with zero API keys."""

from __future__ import annotations

import re
import uuid
from typing import Any

from jarvis.providers.base import LLMProvider, ProviderResponse, ToolCallRequest
from jarvis.tools.registry import ToolRegistry
from jarvis.tools.system_tools import WEBSITE_SHORTCUTS


def _call(name: str, **arguments: Any) -> ProviderResponse:
    return ProviderResponse(
        tool_calls=[
            ToolCallRequest(
                id=f"fb_{uuid.uuid4().hex[:8]}",
                name=name,
                arguments=arguments,
            )
        ],
        provider="fallback",
    )


def _parse_duration_seconds(text: str) -> int | None:
    total = 0
    matched = False
    for amount_str, unit in re.findall(r"(\d+)\s*(hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)\b", text):
        matched = True
        amount = int(amount_str)
        if unit.startswith("h"):
            total += amount * 3600
        elif unit.startswith("m"):
            total += amount * 60
        else:
            total += amount
    return total if matched and total > 0 else None


def route_intent(text: str) -> ProviderResponse:
    raw = text.strip()
    lower = raw.lower().strip(" .,!?")

    # Greetings & conversational small talk
    if lower in {"hi", "hello", "hey", "hey jarvis", "hi jarvis", "good morning", "good afternoon", "good evening"}:
        return ProviderResponse(
            text="Hey! I'm here and listening. What can I help you with?",
            provider="fallback",
        )
    if re.search(r"\b(who are you|what is your name|what are you)\b", lower):
        return ProviderResponse(
            text="I'm Jarvis, your voice assistant. I can open apps and websites, control volume, check weather and news, manage timers, reminders, and notes, run safe dev commands, and answer quick questions.",
            provider="fallback",
        )
    if re.search(r"\b(how are you|what's up|whats up)\b", lower):
        return ProviderResponse(
            text="I'm doing great and ready to help! What should we do?",
            provider="fallback",
        )
    if lower in {"thank you", "thanks", "thanks jarvis", "awesome", "cool", "great"}:
        return ProviderResponse(
            text="Anytime! Just say Jarvis whenever you need me.",
            provider="fallback",
        )
    if re.search(r"\b(what can you do|help|commands|capabilities)\b", lower):
        return ProviderResponse(
            text=(
                "Try saying things like: what's the weather in Bengaluru, set a 5 minute timer, "
                "open GitHub, check system stats, turn the volume down, take a note, "
                "play lo-fi music on YouTube, or check git status."
            ),
            provider="fallback",
        )

    # Time & Date
    if re.search(r"\b(what time|current time|time is it|what day|today'?s date|what is the date|date today)\b", lower):
        return _call("get_current_datetime")

    # Timers
    if re.search(r"\b(cancel|stop|clear|delete)\b.*\btimer", lower):
        return _call("cancel_timer")
    if re.search(r"\b(list|show|check|any)\b.*\btimers?\b", lower):
        return _call("list_timers")
    if "timer" in lower or re.search(r"\bcountdown\b", lower):
        secs = _parse_duration_seconds(lower)
        if secs:
            label_match = re.search(r"(?:timer|countdown)\s+(?:for\s+)?(?:a\s+)?(?:.+?\s+)?(?:for|called|named)\s+(.+)$", raw, re.I)
            label = label_match.group(1).strip(" .,!?") if label_match else "Timer"
            if re.fullmatch(r"\d+\s*(hours?|hrs?|minutes?|mins?|seconds?|secs?)", label, re.I):
                label = "Timer"
            return _call("set_timer", seconds=secs, label=label)

    # Reminders
    if re.search(r"\b(list|show|read|what are my|check)\b.*\breminders?\b", lower):
        return _call("list_reminders")
    rem_match = re.match(r"^(?:remind me to|add (?:a )?reminder(?: to)?|remember to)\s+(.+)$", raw, re.I)
    if rem_match:
        body = rem_match.group(1).strip(" .,!?")
        mins = None
        dur = _parse_duration_seconds(body.lower())
        if dur and " in " in body.lower():
            mins = max(1, round(dur / 60))
            body = re.sub(r"\s+in\s+\d+\s*(?:hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)\b", "", body, flags=re.I).strip()
        return _call("add_reminder", text=body, when_minutes=mins)

    # Notes
    if re.search(r"\b(list|show|read|check)\b.*\bnotes?\b", lower):
        return _call("list_notes")
    search_note_match = re.match(r"^(?:search|find)\s+(?:my\s+)?notes?\s+(?:for|about)\s+(.+)$", raw, re.I)
    if search_note_match:
        return _call("search_notes", query=search_note_match.group(1).strip(" .,!?"))
    note_match = re.match(r"^(?:take a note|note down|save (?:a )?note|write (?:a )?note)[:\s]+(.+)$", raw, re.I)
    if note_match:
        content = note_match.group(1).strip()
        title = " ".join(content.split()[:4]).strip(".,!?") or "Quick Note"
        return _call("take_note", title=title, content=content)

    # Weather
    if "weather" in lower or "temperature" in lower or "forecast" in lower:
        city_match = re.search(r"\bin\s+([a-zA-Z\s]+?)(?:\s+today|\s+right now|\?|$)", raw, re.I)
        city = city_match.group(1).strip(" .,!?") if city_match else ""
        return _call("get_weather", city=city)

    # News
    if "news" in lower or "headlines" in lower:
        topic_match = re.search(r"(?:about|on|for)\s+(.+)$", raw, re.I)
        topic = topic_match.group(1).strip(" .,!?") if topic_match else ""
        return _call("get_news", topic=topic)

    # YouTube / Music
    yt_match = re.match(r"^(?:play|watch)\s+(.+?)(?:\s+on youtube)?$", raw, re.I)
    if yt_match and ("youtube" in lower or lower.startswith("play ")):
        query = yt_match.group(1).strip(" .,!?")
        if query and query.lower() not in {"music", "video"}:
            return _call("play_youtube", query=query)
        return _call("play_youtube", query=query or "relaxing music")

    # Volume controls
    if re.search(r"\bunmute\b", lower):
        return _call("set_volume", level_or_action="unmute")
    if re.search(r"\bmute\b", lower):
        return _call("set_volume", level_or_action="mute")
    if "volume" in lower or "sound" in lower:
        num = re.search(r"(\d{1,3})\s*%?", lower)
        if num:
            return _call("set_volume", level_or_action=str(min(100, int(num.group(1)))))
        if any(w in lower for w in ("up", "louder", "increase", "raise")):
            return _call("set_volume", level_or_action="up")
        if any(w in lower for w in ("down", "quieter", "lower", "decrease")):
            return _call("set_volume", level_or_action="down")

    # Screenshot
    if "screenshot" in lower or "screen shot" in lower or "capture screen" in lower:
        return _call("take_screenshot")

    # System stats
    if re.search(r"\b(system stats|system status|cpu|ram|memory|battery|disk space|storage|uptime)\b", lower):
        return _call("get_system_stats")

    # Power actions (confirmation-gated!)
    if re.search(r"\block\b.*\b(screen|computer|pc|laptop|mac|system)\b", lower) or lower == "lock":
        return _call("power_action", action="lock")
    if re.search(r"\b(sleep|suspend)\b", lower):
        return _call("power_action", action="sleep")

    # Clipboard
    if re.search(r"\b(read|what'?s on|show)\b.*\bclipboard\b", lower):
        return _call("clipboard_action", action="read")
    copy_match = re.match(r"^copy\s+(.+?)(?:\s+to (?:my )?clipboard)?$", raw, re.I)
    if copy_match:
        return _call("clipboard_action", action="write", text=copy_match.group(1).strip())

    # Developer tools
    if re.search(r"\b(open|launch)\s+(?:vs\s*code|visual studio code)\b", lower):
        return _call("open_vscode")
    if re.search(r"\bgit status\b|\bcheck git\b|\bstatus of repo\b", lower):
        return _call("git_status")
    if re.search(r"\b(list|show)\s+(?:my\s+)?projects\b", lower):
        return _call("list_projects")
    cmd_match = re.match(r"^(?:run command|execute|terminal)\s+(.+)$", raw, re.I)
    if cmd_match:
        return _call("run_safe_command", command=cmd_match.group(1).strip())

    # File search
    file_match = re.match(r"^(?:find|search for|locate)\s+(?:the\s+)?files?\s+(?:named|called|matching)?\s*(.+)$", raw, re.I)
    if file_match:
        return _call("search_files", query=file_match.group(1).strip(" .,!?"))

    # Math / Calculation
    calc_match = re.match(r"^(?:calculate|compute|what is|what's)\s+([\d\s\+\-\*/x×÷\.\(\)\^]+)\??$", raw, re.I)
    if calc_match:
        expr = calc_match.group(1).replace("x", "*").strip()
        if any(op in expr for op in ("+", "-", "*", "/", "^")):
            return _call("calculate", expression=expr)

    # Open website or application
    open_match = re.match(r"^(?:open|launch|start|go to)\s+(.+)$", raw, re.I)
    if open_match:
        target = open_match.group(1).strip(" .,!?")
        t_low = target.lower()
        if t_low in WEBSITE_SHORTCUTS or ("." in t_low and " " not in t_low):
            return _call("open_website", url_or_name=target)
        return _call("open_application", app_name=target)

    # Search / Wikipedia quick answers
    search_match = re.match(r"^(?:search(?: for)?|google|look up)\s+(.+)$", raw, re.I)
    if search_match:
        return _call("web_search", query=search_match.group(1).strip(" .,!?"))

    wiki_match = re.match(r"^(?:who is|what is|what are|tell me about|explain)\s+(.+)$", raw, re.I)
    if wiki_match:
        topic = wiki_match.group(1).strip(" .,!?")
        return _call("quick_answer", topic=topic)

    return ProviderResponse(
        text=(
            f"I heard '{raw}'. In offline fallback mode I handle direct actions like weather, timers, notes, "
            "apps, websites, volume, system stats, YouTube, and git status. Connect OpenAI, Gemini, or local "
            "Ollama in `.env` for full free-form conversation!"
        ),
        provider="fallback",
    )


class FallbackProvider(LLMProvider):
    name = "fallback"

    async def generate(
        self,
        system_prompt: str,
        messages: list[dict[str, Any]],
        registry: ToolRegistry,
    ) -> ProviderResponse:
        # After a tool executes in fallback mode, return the tool summary directly
        if messages and messages[-1].get("role") == "tool":
            return ProviderResponse(
                text=str(messages[-1].get("content", "Done.")),
                provider=self.name,
            )

        last_user = ""
        for msg in reversed(messages):
            if msg.get("role") == "user":
                last_user = str(msg.get("content", ""))
                break

        return route_intent(last_user)

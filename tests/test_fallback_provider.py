"""Tests for the zero-key offline fallback intent router."""

from __future__ import annotations

from jarvis.providers.fallback_provider import route_intent


def test_routes_core_voice_intents():
    cases = [
        ("What time is it?", "get_current_datetime", {}),
        ("Set a 5 minute timer", "set_timer", {"seconds": 300}),
        ("Check my timers", "list_timers", {}),
        ("Cancel timer", "cancel_timer", {}),
        ("Remind me to buy milk in 15 minutes", "add_reminder", {"when_minutes": 15}),
        ("Show my reminders", "list_reminders", {}),
        ("Take a note: deploy Jarvis tonight", "take_note", {}),
        ("List my notes", "list_notes", {}),
        ("What's the weather in Bengaluru?", "get_weather", {"city": "Bengaluru"}),
        ("Latest news about AI", "get_news", {"topic": "AI"}),
        ("Play lofi beats on YouTube", "play_youtube", {"query": "lofi beats"}),
        ("Set volume to 40", "set_volume", {"level_or_action": "40"}),
        ("Mute audio", "set_volume", {"level_or_action": "mute"}),
        ("Take a screenshot", "take_screenshot", {}),
        ("Check system stats", "get_system_stats", {}),
        ("Lock my computer", "power_action", {"action": "lock"}),
        ("Open GitHub", "open_website", {"url_or_name": "GitHub"}),
        ("Open VS Code", "open_vscode", {}),
        ("Check git status", "git_status", {}),
        ("What is 12 * 12?", "calculate", {"expression": "12 * 12"}),
        ("Who is Ada Lovelace?", "quick_answer", {"topic": "Ada Lovelace"}),
    ]

    for prompt, expected_tool, expected_subset in cases:
        resp = route_intent(prompt)
        assert len(resp.tool_calls) == 1, f"Expected tool call for {prompt!r}, got {resp}"
        tc = resp.tool_calls[0]
        assert tc.name == expected_tool, f"{prompt!r}: expected {expected_tool}, got {tc.name}"
        for k, v in expected_subset.items():
            assert tc.arguments.get(k) == v, f"{prompt!r}: expected {k}={v!r}, got {tc.arguments!r}"


def test_conversational_greeting():
    resp = route_intent("Hey Jarvis")
    assert not resp.tool_calls
    assert "listening" in resp.text.lower()

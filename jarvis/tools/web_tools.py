"""Web & information tools (search, weather, news, Wikipedia quick answers, YouTube)."""

from __future__ import annotations

import urllib.parse
import webbrowser
import xml.etree.ElementTree as ET
from typing import Any

import httpx

from jarvis.config import Settings
from jarvis.tools.registry import ToolDefinition, ToolRegistry

HTTP_TIMEOUT = 10.0
USER_AGENT = "JarvisVoiceAssistant/0.1 (+https://github.com/Balaji-B29/jarvis)"


async def _web_search(query: str, open_browser: bool = False) -> dict[str, Any]:
    cleaned = query.strip()
    if not cleaned:
        return {"ok": False, "summary": "Please tell me what to search for."}

    encoded = urllib.parse.quote_plus(cleaned)
    search_url = f"https://duckduckgo.com/?q={encoded}"

    if open_browser:
        webbrowser.open(search_url)

    try:
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT, headers={"User-Agent": USER_AGENT}) as client:
            resp = await client.get(
                "https://api.duckduckgo.com/",
                params={"q": cleaned, "format": "json", "no_html": "1", "skip_disambig": "1"},
            )
            resp.raise_for_status()
            data = resp.json()
    except Exception:  # noqa: BLE001
        if not open_browser:
            webbrowser.open(search_url)
        return {
            "ok": True,
            "summary": f"I opened web search results for '{cleaned}'.",
            "data": {"url": search_url, "query": cleaned},
        }

    abstract = (data.get("AbstractText") or "").strip()
    if abstract:
        short = abstract[:320].rsplit(".", 1)[0] + "." if len(abstract) > 320 else abstract
        return {
            "ok": True,
            "summary": short,
            "data": {
                "query": cleaned,
                "heading": data.get("Heading", cleaned),
                "url": data.get("AbstractURL") or search_url,
            },
        }

    related = []
    for item in data.get("RelatedTopics", [])[:3]:
        if isinstance(item, dict) and item.get("Text"):
            related.append(item["Text"][:180])

    if related:
        return {
            "ok": True,
            "summary": related[0],
            "data": {"query": cleaned, "snippets": related, "url": search_url},
        }

    if not open_browser:
        webbrowser.open(search_url)
    return {
        "ok": True,
        "summary": f"I opened search results for '{cleaned}' in your browser.",
        "data": {"query": cleaned, "url": search_url},
    }


async def _get_weather(city: str = "", default_city: str = "") -> dict[str, Any]:
    target = (city or default_city).strip()
    location_path = urllib.parse.quote(target) if target else ""
    url = f"https://wttr.in/{location_path}?format=j1"

    try:
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT, headers={"User-Agent": USER_AGENT}) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            payload = resp.json()
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "summary": f"I couldn't fetch the weather right now: {exc}"}

    current = (payload.get("current_condition") or [{}])[0]
    area = (payload.get("nearest_area") or [{}])[0]
    place_name = (
        target
        or ((area.get("areaName") or [{}])[0].get("value"))
        or "your area"
    )
    temp_c = current.get("temp_C", "?")
    feels_c = current.get("FeelsLikeC", "?")
    desc = ((current.get("weatherDesc") or [{}])[0].get("value") or "clear").strip()
    humidity = current.get("humidity", "?")
    wind_kmph = current.get("windspeedKmph", "?")

    summary = (
        f"It's currently {temp_c}°C and {desc.lower()} in {place_name}, "
        f"feels like {feels_c}°C with {humidity}% humidity and winds at {wind_kmph} km/h."
    )
    return {
        "ok": True,
        "summary": summary,
        "data": {
            "location": place_name,
            "temp_c": temp_c,
            "feels_like_c": feels_c,
            "condition": desc,
            "humidity": humidity,
            "wind_kmph": wind_kmph,
        },
    }


async def _get_news(topic: str = "", limit: int = 5) -> dict[str, Any]:
    bound = max(1, min(8, int(limit or 5)))
    if topic.strip():
        q = urllib.parse.quote_plus(topic.strip())
        url = f"https://news.google.com/rss/search?q={q}&hl=en&gl=US&ceid=US:en"
    else:
        url = "https://news.google.com/rss?hl=en&gl=US&ceid=US:en"

    try:
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT, headers={"User-Agent": USER_AGENT}) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            root = ET.fromstring(resp.text)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "summary": f"I couldn't load the latest headlines right now: {exc}"}

    headlines: list[dict[str, str]] = []
    for item in root.findall(".//item")[:bound]:
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        if title:
            headlines.append({"title": title, "link": link})

    if not headlines:
        return {"ok": False, "summary": "I didn't find any recent headlines for that topic."}

    spoken = "; ".join(h["title"].split(" - ")[0] for h in headlines[:3])
    prefix = f"Top headlines about {topic}: " if topic.strip() else "Here are today's top headlines: "
    return {
        "ok": True,
        "summary": f"{prefix}{spoken}.",
        "data": {"topic": topic.strip() or "top", "headlines": headlines},
    }


async def _quick_answer(topic: str) -> dict[str, Any]:
    cleaned = topic.strip()
    if not cleaned:
        return {"ok": False, "summary": "Please tell me what topic to look up."}

    slug = urllib.parse.quote(cleaned.replace(" ", "_"))
    url = f"https://en.wikipedia.org/api/rest_v1/page/summary/{slug}"

    try:
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT, headers={"User-Agent": USER_AGENT}) as client:
            resp = await client.get(url, follow_redirects=True)
            if resp.status_code == 404:
                return await _web_search(cleaned)
            resp.raise_for_status()
            data = resp.json()
    except Exception:  # noqa: BLE001
        return await _web_search(cleaned)

    extract = (data.get("extract") or "").strip()
    if not extract:
        return await _web_search(cleaned)

    short = extract[:340].rsplit(".", 1)[0] + "." if len(extract) > 340 else extract
    return {
        "ok": True,
        "summary": short,
        "data": {
            "title": data.get("title", cleaned),
            "url": (data.get("content_urls") or {}).get("desktop", {}).get("page", ""),
        },
    }


def _play_youtube(query: str) -> dict[str, Any]:
    cleaned = query.strip()
    if not cleaned:
        return {"ok": False, "summary": "What would you like me to play on YouTube?"}
    url = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(cleaned)}"
    opened = webbrowser.open(url)
    return {
        "ok": True,
        "summary": f"Searching YouTube for '{cleaned}'.",
        "data": {"query": cleaned, "url": url, "browser_opened": opened},
    }


def register_web_tools(registry: ToolRegistry, settings: Settings) -> None:
    registry.register(
        ToolDefinition(
            name="web_search",
            description="Search the web for answers or open search results in the browser.",
            category="web",
            parameters={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Search query."},
                    "open_browser": {
                        "type": "boolean",
                        "description": "Whether to open search results directly in the browser.",
                    },
                },
                "required": ["query"],
            },
            handler=_web_search,
        )
    )

    async def _weather_handler(city: str = "") -> dict[str, Any]:
        return await _get_weather(city=city, default_city=settings.default_city)

    registry.register(
        ToolDefinition(
            name="get_weather",
            description="Get current weather conditions for a city (or the user's location if omitted).",
            category="web",
            parameters={
                "type": "object",
                "properties": {
                    "city": {"type": "string", "description": "City name, e.g. Bengaluru, London, New York."}
                },
            },
            handler=_weather_handler,
        )
    )

    registry.register(
        ToolDefinition(
            name="get_news",
            description="Fetch recent news headlines, optionally filtered by topic.",
            category="web",
            parameters={
                "type": "object",
                "properties": {
                    "topic": {"type": "string", "description": "Optional topic like technology, AI, sports, or India."},
                    "limit": {"type": "integer", "description": "Number of headlines to fetch (1-8)."},
                },
            },
            handler=_get_news,
        )
    )

    registry.register(
        ToolDefinition(
            name="quick_answer",
            description="Get a concise factual summary for a topic, person, or concept from Wikipedia.",
            category="web",
            parameters={
                "type": "object",
                "properties": {
                    "topic": {"type": "string", "description": "Topic to summarize."}
                },
                "required": ["topic"],
            },
            handler=_quick_answer,
        )
    )

    registry.register(
        ToolDefinition(
            name="play_youtube",
            description="Search YouTube for a video, song, or tutorial and open it in the browser.",
            category="web",
            parameters={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Song, video, or topic to play."}
                },
                "required": ["query"],
            },
            handler=_play_youtube,
        )
    )

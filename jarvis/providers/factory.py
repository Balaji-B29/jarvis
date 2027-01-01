"""Provider selection and automatic detection."""

from __future__ import annotations

from jarvis.config import Settings
from jarvis.providers.base import LLMProvider
from jarvis.providers.fallback_provider import FallbackProvider
from jarvis.providers.gemini_provider import GeminiProvider
from jarvis.providers.ollama_provider import OllamaProvider
from jarvis.providers.openai_provider import OpenAIProvider


async def resolve_provider(settings: Settings) -> LLMProvider:
    choice = settings.provider.lower()

    if choice == "openai":
        if settings.openai_api_key:
            return OpenAIProvider(settings.openai_api_key, settings.openai_model)
        return FallbackProvider()

    if choice == "gemini":
        if settings.gemini_api_key:
            return GeminiProvider(settings.gemini_api_key, settings.gemini_model)
        return FallbackProvider()

    if choice == "ollama":
        provider = OllamaProvider(settings.ollama_base_url, settings.ollama_model)
        if await provider.is_available():
            return provider
        return FallbackProvider()

    if choice == "fallback":
        return FallbackProvider()

    # Auto mode: OpenAI -> Gemini -> Ollama -> Fallback
    if settings.openai_api_key:
        return OpenAIProvider(settings.openai_api_key, settings.openai_model)
    if settings.gemini_api_key:
        return GeminiProvider(settings.gemini_api_key, settings.gemini_model)
    ollama = OllamaProvider(settings.ollama_base_url, settings.ollama_model)
    if await ollama.is_available():
        return ollama
    return FallbackProvider()

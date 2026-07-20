"""OpenRouter adapter using the OpenAI-compatible chat surface."""

from __future__ import annotations

from private_ai_terminal.providers.openai_compatible import OpenAICompatibleProvider


class OpenRouterProvider(OpenAICompatibleProvider):
    provider_name = "openrouter"

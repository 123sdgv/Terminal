"""Provider adapters."""

from private_ai_terminal.providers.contracts import ChatProvider
from private_ai_terminal.providers.fake import FakeProvider
from private_ai_terminal.providers.ollama import OllamaProvider
from private_ai_terminal.providers.openai_compatible import OpenAICompatibleProvider
from private_ai_terminal.providers.openrouter import OpenRouterProvider

__all__ = [
    "ChatProvider",
    "FakeProvider",
    "OllamaProvider",
    "OpenAICompatibleProvider",
    "OpenRouterProvider",
]

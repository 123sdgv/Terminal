"""Trusted provider-neutral search adapters."""

from private_ai_terminal.search.contracts import SearchProvider, SearchProviderRequest, SearchProviderResponse
from private_ai_terminal.search.registry import SearchProviderRegistry

__all__ = ["SearchProvider", "SearchProviderRequest", "SearchProviderResponse", "SearchProviderRegistry"]

"""Search Provider adapter registry."""

from __future__ import annotations

from collections.abc import Mapping

from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.search.brave import BraveWebSearchProvider
from private_ai_terminal.search.contracts import SearchProvider


class SearchProviderRegistry:
    def __init__(self, providers: Mapping[str, SearchProvider] | None = None) -> None:
        resolved: dict[str, SearchProvider] = {"brave_web": BraveWebSearchProvider()}
        if providers:
            resolved.update({str(key).strip().lower(): value for key, value in providers.items()})
        self._providers = resolved

    def get(self, provider_name: str) -> SearchProvider:
        normalized = provider_name.strip().lower()
        provider = self._providers.get(normalized)
        if provider is None:
            raise AppError(
                "PTA-SEARCH-PROVIDER-1000",
                "Search Provider is not supported by the trusted adapter registry.",
                400,
                details={"provider_name": normalized or "missing"},
            )
        return provider

    def supported_names(self) -> tuple[str, ...]:
        return tuple(sorted(self._providers))

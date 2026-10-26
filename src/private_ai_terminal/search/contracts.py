"""Contracts for server-owned Search Provider execution."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True, slots=True)
class SearchProviderRequest:
    query_text: str
    result_limit: int = 5
    country: str | None = None
    search_lang: str | None = None
    ui_lang: str | None = None
    freshness: str | None = None
    safesearch: str = "moderate"
    extra_snippets: bool = False
    timeout_seconds: float = 20.0
    request_id: str | None = None


@dataclass(frozen=True, slots=True)
class SearchProviderResponse:
    provider_name: str
    results: tuple[dict[str, Any], ...]
    request_metadata: dict[str, Any] = field(default_factory=dict)
    response_metadata: dict[str, Any] = field(default_factory=dict)


class SearchProvider(Protocol):
    provider_name: str

    def search(self, request: SearchProviderRequest, *, api_key: str) -> SearchProviderResponse: ...

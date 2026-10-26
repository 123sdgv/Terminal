from __future__ import annotations

import io
import json
import urllib.error
from typing import Any

import pytest

from private_ai_terminal.providers.contracts import ProviderAuthError, ProviderError, ProviderRateLimitError
from private_ai_terminal.search.brave import BRAVE_WEB_SEARCH_ENDPOINT, BraveWebSearchProvider
from private_ai_terminal.search.contracts import SearchProviderRequest


class FakeResponse:
    def __init__(self, payload: dict[str, Any], *, status: int = 200) -> None:
        self.status = status
        self._body = json.dumps(payload).encode("utf-8")

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None

    def read(self, size: int = -1) -> bytes:
        return self._body[:size]


class CapturingOpener:
    def __init__(self, response: FakeResponse | Exception) -> None:
        self.response = response
        self.requests: list[tuple[Any, float]] = []

    def open(self, request, timeout: float):  # type: ignore[no-untyped-def]
        self.requests.append((request, timeout))
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


def test_brave_adapter_uses_fixed_endpoint_token_header_and_normalizes_only_safe_results() -> None:
    opener = CapturingOpener(
        FakeResponse(
            {
                "query": {"original": "test query", "more_results_available": True},
                "web": {
                    "results": [
                        {
                            "title": "Safe",
                            "url": "https://example.com/page",
                            "description": "Safe snippet",
                            "type": "search_result",
                            "extra_snippets": ["extra one"],
                        },
                        {
                            "title": "Unsafe URL",
                            "url": "javascript:alert(1)",
                            "description": "must be excluded",
                        },
                    ]
                },
            }
        )
    )
    provider = BraveWebSearchProvider(opener=opener)
    response = provider.search(
        SearchProviderRequest(
            query_text="test query",
            result_limit=2,
            country="US",
            search_lang="en",
            ui_lang="en-US",
            freshness="pw",
            safesearch="strict",
            extra_snippets=True,
            timeout_seconds=7.5,
        ),
        api_key="secret-token",
    )
    request, timeout = opener.requests[0]
    assert request.full_url.startswith(BRAVE_WEB_SEARCH_ENDPOINT + "?")
    assert "q=test+query" in request.full_url
    assert "count=2" in request.full_url
    assert "freshness=pw" in request.full_url
    assert request.get_header("X-subscription-token") == "secret-token"
    assert timeout == 7.5
    assert len(response.results) == 1
    assert response.results[0]["url"] == "https://example.com/page"
    assert response.response_metadata["raw_response_stored"] is False
    assert "secret-token" not in json.dumps(response.response_metadata)


def test_brave_adapter_rejects_nonofficial_endpoint() -> None:
    with pytest.raises(ValueError):
        BraveWebSearchProvider(endpoint="https://example.invalid/search")


@pytest.mark.parametrize(
    ("status", "expected"),
    [(401, ProviderAuthError), (403, ProviderAuthError), (429, ProviderRateLimitError)],
)
def test_brave_adapter_normalizes_sensitive_http_errors(status: int, expected: type[Exception]) -> None:
    error = urllib.error.HTTPError(
        BRAVE_WEB_SEARCH_ENDPOINT,
        status,
        "sensitive upstream error secret-token",
        hdrs=None,
        fp=io.BytesIO(b"sensitive body secret-token"),
    )
    provider = BraveWebSearchProvider(opener=CapturingOpener(error))
    with pytest.raises(expected) as exc_info:
        provider.search(SearchProviderRequest(query_text="x"), api_key="secret-token")
    assert "secret-token" not in str(exc_info.value)


def test_brave_adapter_rejects_oversized_response_without_storing_body() -> None:
    class OversizedResponse(FakeResponse):
        def read(self, size: int = -1) -> bytes:
            return b"x" * size

    provider = BraveWebSearchProvider(opener=CapturingOpener(OversizedResponse({})))
    with pytest.raises(ProviderError) as exc_info:
        provider.search(SearchProviderRequest(query_text="x"), api_key="secret-token")
    assert exc_info.value.code == "PTA-SEARCH-PROVIDER-TOO-LARGE"
    assert "secret-token" not in str(exc_info.value)

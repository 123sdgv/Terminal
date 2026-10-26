"""Brave Web Search adapter with a fixed official endpoint and secret-safe errors."""

from __future__ import annotations

import json
import socket
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from private_ai_terminal.providers.contracts import (
    ProviderAuthError,
    ProviderError,
    ProviderInvalidResponseError,
    ProviderRateLimitError,
    ProviderTimeoutError,
)
from private_ai_terminal.search.contracts import SearchProviderRequest, SearchProviderResponse

BRAVE_WEB_SEARCH_ENDPOINT = "https://api.search.brave.com/res/v1/web/search"
_MAX_RESPONSE_BYTES = 2 * 1024 * 1024


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        return None


class BraveWebSearchProvider:
    provider_name = "brave_web"

    def __init__(self, *, endpoint: str = BRAVE_WEB_SEARCH_ENDPOINT, opener: Any | None = None) -> None:
        if endpoint != BRAVE_WEB_SEARCH_ENDPOINT:
            raise ValueError("Brave Web Search endpoint must be the fixed official HTTPS endpoint.")
        self._endpoint = endpoint
        self._opener = opener or urllib.request.build_opener(_NoRedirect())

    def search(self, request: SearchProviderRequest, *, api_key: str) -> SearchProviderResponse:
        if not api_key.strip():
            raise ProviderAuthError()
        params: dict[str, str] = {
            "q": request.query_text,
            "count": str(max(1, min(request.result_limit, 20))),
            "safesearch": request.safesearch,
        }
        if request.country:
            params["country"] = request.country
        if request.search_lang:
            params["search_lang"] = request.search_lang
        if request.ui_lang:
            params["ui_lang"] = request.ui_lang
        if request.freshness:
            params["freshness"] = request.freshness
        if request.extra_snippets:
            params["extra_snippets"] = "true"
        url = f"{self._endpoint}?{urllib.parse.urlencode(params)}"
        headers = {
            "Accept": "application/json",
            "X-Subscription-Token": api_key,
            "User-Agent": "PrivateAITerminal/0.31 trusted-search-adapter",
        }
        http_request = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with self._opener.open(http_request, timeout=request.timeout_seconds) as response:
                body = response.read(_MAX_RESPONSE_BYTES + 1)
                status = int(getattr(response, "status", 200))
        except (TimeoutError, socket.timeout) as exc:
            raise ProviderTimeoutError() from exc
        except urllib.error.HTTPError as exc:
            if exc.code in {401, 403}:
                raise ProviderAuthError() from exc
            if exc.code == 429:
                raise ProviderRateLimitError() from exc
            raise ProviderError(
                "PTA-SEARCH-PROVIDER-HTTP",
                "Search Provider HTTP request failed.",
                retryable=500 <= exc.code <= 599,
                status_code=502,
            ) from exc
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, socket.timeout):
                raise ProviderTimeoutError() from exc
            raise ProviderError(
                "PTA-SEARCH-PROVIDER-NETWORK",
                "Search Provider network request failed.",
                retryable=True,
                status_code=502,
            ) from exc
        if len(body) > _MAX_RESPONSE_BYTES:
            raise ProviderError(
                "PTA-SEARCH-PROVIDER-TOO-LARGE",
                "Search Provider response exceeded the safe size limit.",
                retryable=False,
                status_code=502,
            )
        try:
            parsed = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ProviderInvalidResponseError() from exc
        if not isinstance(parsed, dict):
            raise ProviderInvalidResponseError()
        web = parsed.get("web")
        raw_results = web.get("results", []) if isinstance(web, dict) else []
        if not isinstance(raw_results, list):
            raise ProviderInvalidResponseError()
        results: list[dict[str, Any]] = []
        for item in raw_results[: max(1, min(request.result_limit, 20))]:
            if not isinstance(item, dict):
                continue
            url_value = str(item.get("url") or "").strip()
            title = str(item.get("title") or "").strip()
            description = str(item.get("description") or "").strip()
            if not (url_value or title or description):
                continue
            parsed_url = urllib.parse.urlparse(url_value)
            if url_value and parsed_url.scheme.lower() not in {"http", "https"}:
                continue
            source_name = parsed_url.hostname or ""
            extra = item.get("extra_snippets") if isinstance(item.get("extra_snippets"), list) else []
            results.append(
                {
                    "title": title,
                    "url": url_value,
                    "source_name": source_name,
                    "snippet": description,
                    "published_at": item.get("page_age") or item.get("age"),
                    "credibility_label": "provider_unverified",
                    "metadata": {
                        "provider_result_type": item.get("type"),
                        "extra_snippets": [str(value)[:700] for value in extra[:5]],
                    },
                }
            )
        query_meta = parsed.get("query") if isinstance(parsed.get("query"), dict) else {}
        return SearchProviderResponse(
            provider_name=self.provider_name,
            results=tuple(results),
            request_metadata={
                "result_limit": max(1, min(request.result_limit, 20)),
                "country": request.country,
                "search_lang": request.search_lang,
                "ui_lang": request.ui_lang,
                "freshness": request.freshness,
                "safesearch": request.safesearch,
                "extra_snippets": request.extra_snippets,
            },
            response_metadata={
                "http_status": status,
                "more_results_available": bool(query_meta.get("more_results_available")),
                "provider_query_original": query_meta.get("original"),
                "raw_response_stored": False,
            },
        )

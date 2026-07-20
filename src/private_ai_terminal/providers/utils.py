"""Provider helper functions with secret-safe errors."""

from __future__ import annotations

import json
import socket
import urllib.error
import urllib.request
from typing import Any

from private_ai_terminal.providers.contracts import (
    ProviderAuthError,
    ProviderInvalidResponseError,
    ProviderRateLimitError,
    ProviderTimeoutError,
    ProviderError,
)


def join_url(base_url: str, path: str) -> str:
    return base_url.rstrip("/") + "/" + path.lstrip("/")


def post_json(url: str, *, payload: dict[str, Any], api_key: str | None, timeout_seconds: float) -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    request = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
            body = response.read().decode("utf-8")
    except TimeoutError as exc:
        raise ProviderTimeoutError() from exc
    except socket.timeout as exc:
        raise ProviderTimeoutError() from exc
    except urllib.error.HTTPError as exc:
        if exc.code in {401, 403}:
            raise ProviderAuthError() from exc
        if exc.code == 429:
            raise ProviderRateLimitError() from exc
        retryable = 500 <= exc.code <= 599
        raise ProviderError("PTA-PROVIDER-HTTP", "Provider HTTP request failed.", retryable=retryable, status_code=502) from exc
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, socket.timeout):
            raise ProviderTimeoutError() from exc
        raise ProviderError("PTA-PROVIDER-NETWORK", "Provider network request failed.", retryable=True, status_code=502) from exc
    try:
        parsed = json.loads(body)
    except json.JSONDecodeError as exc:
        raise ProviderInvalidResponseError() from exc
    if not isinstance(parsed, dict):
        raise ProviderInvalidResponseError()
    return parsed


def get_json(url: str, *, api_key: str | None, timeout_seconds: float) -> dict[str, Any]:
    headers: dict[str, str] = {}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    request = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
            body = response.read().decode("utf-8")
    except TimeoutError as exc:
        raise ProviderTimeoutError() from exc
    except socket.timeout as exc:
        raise ProviderTimeoutError() from exc
    except urllib.error.HTTPError as exc:
        if exc.code in {401, 403}:
            raise ProviderAuthError() from exc
        if exc.code == 429:
            raise ProviderRateLimitError() from exc
        raise ProviderError("PTA-PROVIDER-HTTP", "Provider HTTP request failed.", retryable=500 <= exc.code <= 599, status_code=502) from exc
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, socket.timeout):
            raise ProviderTimeoutError() from exc
        raise ProviderError("PTA-PROVIDER-NETWORK", "Provider network request failed.", retryable=True, status_code=502) from exc
    try:
        parsed = json.loads(body)
    except json.JSONDecodeError as exc:
        raise ProviderInvalidResponseError() from exc
    if not isinstance(parsed, dict):
        raise ProviderInvalidResponseError()
    return parsed

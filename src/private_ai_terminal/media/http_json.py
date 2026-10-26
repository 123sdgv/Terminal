"""Generic HTTPS JSON Media Provider adapter.

The server owns the network call. Input and output binary bodies are represented
as base64 inside the provider protocol but are never stored in SQLite.
"""

from __future__ import annotations

import base64
import binascii
import json
import socket
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from private_ai_terminal.media.contracts import MediaProviderRequest, MediaProviderResponse
from private_ai_terminal.providers.contracts import (
    ProviderAuthError,
    ProviderError,
    ProviderInvalidResponseError,
    ProviderRateLimitError,
    ProviderTimeoutError,
)

_MAX_RESPONSE_BYTES = 16 * 1024 * 1024
_ALLOWED_TASKS = {"image_understanding", "ocr", "image_generation", "speech_to_text", "text_to_speech"}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        return None


class HttpJsonMediaProvider:
    provider_name = "http_json_media"

    def __init__(self, *, endpoint: str, allow_insecure_local_http: bool = False, opener: Any | None = None) -> None:
        parsed = urllib.parse.urlparse(endpoint.strip())
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("Media Provider endpoint must be an absolute HTTP(S) URL.")
        is_local = (parsed.hostname or "").lower() in {"127.0.0.1", "localhost", "::1"}
        if parsed.scheme != "https" and not (allow_insecure_local_http and is_local):
            raise ValueError("Media Provider endpoint must use HTTPS; local HTTP requires explicit opt-in.")
        if parsed.username or parsed.password or parsed.fragment:
            raise ValueError("Media Provider endpoint must not contain credentials or fragments.")
        self._endpoint = endpoint.rstrip("/")
        self._opener = opener or urllib.request.build_opener(_NoRedirect())

    def execute(self, request: MediaProviderRequest, *, api_key: str) -> MediaProviderResponse:
        if request.task_kind not in _ALLOWED_TASKS:
            raise ProviderError("PTA-MEDIA-PROVIDER-TASK", "Media Provider task kind is unsupported.", status_code=400)
        if not api_key.strip():
            raise ProviderAuthError()
        payload: dict[str, Any] = {
            "task_kind": request.task_kind,
            "prompt_text": request.prompt_text,
            "input_mime_type": request.input_mime_type,
            "input_filename": request.input_filename,
            "request_id": request.request_id,
        }
        if request.input_bytes is not None:
            payload["input_base64"] = base64.b64encode(request.input_bytes).decode("ascii")
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        http_request = urllib.request.Request(
            self._endpoint,
            data=body,
            method="POST",
            headers={
                "Accept": "application/json",
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
                "User-Agent": "PrivateAITerminal/0.33 trusted-media-adapter",
            },
        )
        try:
            with self._opener.open(http_request, timeout=request.timeout_seconds) as response:
                raw = response.read(_MAX_RESPONSE_BYTES + 1)
                status = int(getattr(response, "status", 200))
        except (TimeoutError, socket.timeout) as exc:
            raise ProviderTimeoutError() from exc
        except urllib.error.HTTPError as exc:
            if exc.code in {401, 403}:
                raise ProviderAuthError() from exc
            if exc.code == 429:
                raise ProviderRateLimitError() from exc
            raise ProviderError(
                "PTA-MEDIA-PROVIDER-HTTP",
                "Media Provider HTTP request failed.",
                retryable=500 <= exc.code <= 599,
                status_code=502,
            ) from exc
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, socket.timeout):
                raise ProviderTimeoutError() from exc
            raise ProviderError(
                "PTA-MEDIA-PROVIDER-NETWORK",
                "Media Provider network request failed.",
                retryable=True,
                status_code=502,
            ) from exc
        if len(raw) > _MAX_RESPONSE_BYTES:
            raise ProviderError(
                "PTA-MEDIA-PROVIDER-TOO-LARGE",
                "Media Provider response exceeded the safe size limit.",
                retryable=False,
                status_code=502,
            )
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ProviderInvalidResponseError() from exc
        if not isinstance(parsed, dict):
            raise ProviderInvalidResponseError()
        identity = str(parsed.get("provider_name") or self.provider_name).strip().lower()
        if identity != self.provider_name:
            raise ProviderError(
                "PTA-MEDIA-PROVIDER-IDENTITY",
                "Media Provider response identity did not match the configured adapter.",
                status_code=502,
            )
        result_text = str(parsed.get("text") or parsed.get("result_text") or "")
        if len(result_text) > 262_144:
            raise ProviderError("PTA-MEDIA-PROVIDER-TEXT-LIMIT", "Media Provider text result is too large.", status_code=502)
        result = parsed.get("result") if isinstance(parsed.get("result"), dict) else {}
        output_bytes = None
        encoded_output = parsed.get("data_base64") or parsed.get("output_base64")
        if encoded_output:
            try:
                output_bytes = base64.b64decode(str(encoded_output), validate=True)
            except (binascii.Error, ValueError) as exc:
                raise ProviderInvalidResponseError() from exc
            if len(output_bytes) > request.max_output_bytes:
                raise ProviderError(
                    "PTA-MEDIA-PROVIDER-OUTPUT-LIMIT",
                    "Media Provider binary result exceeded the configured size limit.",
                    status_code=502,
                )
        if request.task_kind in {"image_understanding", "ocr", "speech_to_text"} and not result_text.strip():
            raise ProviderInvalidResponseError()
        if request.task_kind in {"image_generation", "text_to_speech"} and output_bytes is None:
            raise ProviderInvalidResponseError()
        return MediaProviderResponse(
            provider_name=self.provider_name,
            result_text=result_text,
            result=result,
            output_bytes=output_bytes,
            output_mime_type=str(parsed.get("mime_type") or parsed.get("output_mime_type") or ""),
            output_filename=str(parsed.get("filename") or parsed.get("output_filename") or ""),
            request_metadata={
                "task_kind": request.task_kind,
                "input_bytes": len(request.input_bytes or b""),
                "input_binary_stored_in_database": False,
            },
            response_metadata={
                "http_status": status,
                "output_bytes": len(output_bytes or b""),
                "raw_response_stored": False,
            },
        )

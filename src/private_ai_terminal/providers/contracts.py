"""Provider contracts for M05 invocation gateway.

Provider code is intentionally identity-neutral: returned model names are metadata only and
must never rewrite model_instances.system_identity_type or core_ai_binding.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True, slots=True)
class ProviderCapability:
    """Describes a provider capability."""

    name: str
    enabled: bool = False


@dataclass(frozen=True, slots=True)
class ProviderMessage:
    role: str
    content: str


@dataclass(frozen=True, slots=True)
class ProviderTokenUsage:
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    token_status: str = "unknown"

    def as_dict(self) -> dict[str, Any]:
        return {
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "total_tokens": self.total_tokens,
            "token_status": self.token_status,
        }


@dataclass(frozen=True, slots=True)
class ProviderRequest:
    provider_name: str
    base_url: str
    api_key: str | None
    upstream_model_id: str
    messages: Sequence[ProviderMessage]
    stream: bool = False
    timeout_seconds: float = 30.0
    request_id: str | None = None
    temperature: float | None = None
    max_output_tokens: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ProviderResponse:
    provider_name: str
    upstream_model_id: str
    response_model_id: str
    content: str
    finish_reason: str = "stop"
    token_usage: ProviderTokenUsage = field(default_factory=ProviderTokenUsage)
    raw_metadata: dict[str, Any] = field(default_factory=dict)

    def as_public_dict(self) -> dict[str, Any]:
        return {
            "provider_name": self.provider_name,
            "upstream_model_id": self.upstream_model_id,
            "response_model_id": self.response_model_id,
            "content": self.content,
            "finish_reason": self.finish_reason,
            "token_usage": self.token_usage.as_dict(),
            "metadata": self.raw_metadata,
        }


@dataclass(frozen=True, slots=True)
class ProviderChunk:
    delta: str
    finish_reason: str | None = None
    raw_metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ProviderModel:
    id: str
    display_name: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


class ProviderError(Exception):
    """Safe normalized provider error."""

    def __init__(
        self,
        code: str,
        public_message: str,
        *,
        retryable: bool = False,
        status_code: int = 502,
    ) -> None:
        super().__init__(f"{code}: {public_message}")
        self.code = code
        self.public_message = public_message
        self.retryable = retryable
        self.status_code = status_code


class ProviderTimeoutError(ProviderError):
    def __init__(self) -> None:
        super().__init__("PTA-PROVIDER-TIMEOUT", "Provider request timed out.", retryable=True, status_code=504)


class ProviderRateLimitError(ProviderError):
    def __init__(self) -> None:
        super().__init__("PTA-PROVIDER-RATE-LIMIT", "Provider rate limit reached.", retryable=True, status_code=429)


class ProviderAuthError(ProviderError):
    def __init__(self) -> None:
        super().__init__("PTA-PROVIDER-AUTH", "Provider rejected the API key.", retryable=False, status_code=401)


class ProviderInvalidResponseError(ProviderError):
    def __init__(self) -> None:
        super().__init__("PTA-PROVIDER-INVALID-JSON", "Provider returned invalid JSON.", retryable=False, status_code=502)


class ProviderCancelledError(ProviderError):
    def __init__(self) -> None:
        super().__init__("PTA-PROVIDER-CANCELLED", "Provider request was cancelled.", retryable=False, status_code=499)


class ChatProvider(Protocol):
    provider_name: str

    def list_models(self, *, base_url: str, api_key: str | None, timeout_seconds: float) -> list[ProviderModel]: ...

    def chat(self, request: ProviderRequest) -> ProviderResponse: ...

    def stream_chat(self, request: ProviderRequest) -> Iterable[ProviderChunk]: ...


def coerce_messages(messages: Sequence[dict[str, str]] | Sequence[ProviderMessage]) -> list[ProviderMessage]:
    coerced: list[ProviderMessage] = []
    for message in messages:
        if isinstance(message, ProviderMessage):
            coerced.append(message)
        else:
            coerced.append(ProviderMessage(role=str(message["role"]), content=str(message["content"])))
    return coerced

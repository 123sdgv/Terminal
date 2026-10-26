"""Contracts for server-owned Media Provider execution."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True, slots=True)
class MediaProviderRequest:
    task_kind: str
    prompt_text: str
    input_bytes: bytes | None = None
    input_mime_type: str = ""
    input_filename: str = ""
    timeout_seconds: float = 60.0
    max_output_bytes: int = 10 * 1024 * 1024
    request_id: str | None = None


@dataclass(frozen=True, slots=True)
class MediaProviderResponse:
    provider_name: str
    result_text: str = ""
    result: dict[str, Any] = field(default_factory=dict)
    output_bytes: bytes | None = None
    output_mime_type: str = ""
    output_filename: str = ""
    request_metadata: dict[str, Any] = field(default_factory=dict)
    response_metadata: dict[str, Any] = field(default_factory=dict)


class MediaProvider(Protocol):
    provider_name: str

    def execute(self, request: MediaProviderRequest, *, api_key: str) -> MediaProviderResponse: ...

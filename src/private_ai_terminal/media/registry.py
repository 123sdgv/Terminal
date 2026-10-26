"""Media Provider adapter registry."""

from __future__ import annotations

from collections.abc import Callable, Mapping

from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.media.contracts import MediaProvider
from private_ai_terminal.media.http_json import HttpJsonMediaProvider

MediaProviderFactory = Callable[[str, bool], MediaProvider]


class MediaProviderRegistry:
    def __init__(self, factories: Mapping[str, MediaProviderFactory] | None = None) -> None:
        resolved: dict[str, MediaProviderFactory] = {
            "http_json_media": lambda endpoint, allow_insecure: HttpJsonMediaProvider(
                endpoint=endpoint, allow_insecure_local_http=allow_insecure
            )
        }
        if factories:
            resolved.update({str(k).strip().lower(): v for k, v in factories.items()})
        self._factories = resolved

    def build(self, provider_name: str, *, endpoint: str, allow_insecure_local_http: bool = False) -> MediaProvider:
        normalized = provider_name.strip().lower()
        factory = self._factories.get(normalized)
        if factory is None:
            raise AppError(
                "PTA-MEDIA-PROVIDER-1000",
                "Media Provider is not supported by the trusted adapter registry.",
                400,
                details={"provider_name": normalized or "missing"},
            )
        try:
            return factory(endpoint, allow_insecure_local_http)
        except ValueError as exc:
            raise AppError("PTA-MEDIA-PROVIDER-ENDPOINT", str(exc), 400) from exc

    def supported_names(self) -> tuple[str, ...]:
        return tuple(sorted(self._factories))

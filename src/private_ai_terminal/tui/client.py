"""Loopback-only HTTP client used by the final terminal interface."""

from __future__ import annotations

from dataclasses import dataclass
import http.cookiejar
import ipaddress
import json
import socket
from typing import Any, Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit, urlunsplit
from urllib.request import (
    HTTPCookieProcessor,
    HTTPRedirectHandler,
    ProxyHandler,
    Request,
    build_opener,
)

_MAX_RESPONSE_BYTES = 4_000_000
_LOOPBACK_HOSTS = {"localhost"}


class _RejectRedirects(HTTPRedirectHandler):
    """Prevent loopback requests from being redirected to another origin."""

    def redirect_request(
        self,
        request: Request,
        file_pointer: Any,
        code: int,
        message: str,
        headers: Any,
        new_url: str,
    ) -> None:
        return None


@dataclass(slots=True)
class TuiApiError(Exception):
    """Public backend failure without cookie or credential material."""

    code: str
    message: str
    status_code: int = 0
    request_id: str = "unavailable"
    recovery: dict[str, Any] | None = None

    def __str__(self) -> str:
        return f"{self.code}: {self.message}"


class TuiBackendClient(Protocol):
    """Small client contract used by the interactive application and tests."""

    base_url: str

    def bootstrap(self) -> dict[str, Any]: ...

    def get_context(self) -> dict[str, Any]: ...

    def return_to_root(self) -> dict[str, Any]: ...

    def switch_scope(self, space_id: str) -> dict[str, Any]: ...

    def doctor(self, workspace_root: str | None = None, *, active: bool = False) -> dict[str, Any]: ...

    def readiness(self, workspace_root: str, *, execute_protocol_probe: bool = True) -> dict[str, Any]: ...

    def list_conversations(self) -> list[dict[str, Any]]: ...

    def list_models(self) -> list[dict[str, Any]]: ...

    def list_sessions(self) -> list[dict[str, Any]]: ...

    def list_tasks(self) -> list[dict[str, Any]]: ...

    def create_task(self, payload: dict[str, Any]) -> dict[str, Any]: ...

    def get_task(self, task_id: str) -> dict[str, Any]: ...

    def confirm_task(self, task_id: str) -> dict[str, Any]: ...

    def reject_task(self, task_id: str) -> dict[str, Any]: ...

    def cancel_task(self, task_id: str) -> dict[str, Any]: ...

    def grant_result_context(self, task_id: str) -> dict[str, Any]: ...

    def revoke_result_context(self, task_id: str) -> dict[str, Any]: ...

    def get_session(self, session_id: str) -> dict[str, Any]: ...

    def end_session(self, session_id: str) -> dict[str, Any]: ...

    def get_run(self, run_id: str) -> dict[str, Any]: ...

    def list_events(self, run_id: str, *, after_sequence: int = 0) -> list[dict[str, Any]]: ...

    def cancel_run(self, run_id: str) -> dict[str, Any]: ...

    def get_change_set(self, change_set_id: str) -> dict[str, Any]: ...

    def review_change_set(self, change_set_id: str, file_ids: list[str]) -> dict[str, Any]: ...

    def reject_change_set(self, change_set_id: str, reason: str) -> dict[str, Any]: ...

    def apply_change_set(self, change_set_id: str) -> dict[str, Any]: ...


class TuiApiClient:
    """Cookie-aware JSON client restricted to the local backend."""

    def __init__(self, base_url: str, *, timeout_seconds: float = 20.0) -> None:
        self.base_url = self._normalize_base_url(base_url)
        self.timeout_seconds = timeout_seconds
        self._cookies = http.cookiejar.CookieJar()
        self._opener = build_opener(
            ProxyHandler({}),
            HTTPCookieProcessor(self._cookies),
            _RejectRedirects(),
        )

    @staticmethod
    def _normalize_base_url(value: str) -> str:
        candidate = value.strip().rstrip("/")
        parsed = urlsplit(candidate)
        hostname = (parsed.hostname or "").lower()
        if parsed.scheme not in {"http", "https"}:
            raise ValueError("TUI backend URL must use http or https.")
        if not TuiApiClient._is_loopback_host(hostname):
            raise ValueError("TUI backend URL must resolve only to a loopback address.")
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("TUI backend URL cannot contain credentials, query parameters, or fragments.")
        if parsed.path not in {"", "/"}:
            raise ValueError("TUI backend URL must not contain an application path.")
        netloc = parsed.netloc
        return urlunsplit((parsed.scheme, netloc, "", "", ""))

    @staticmethod
    def _is_loopback_host(hostname: str) -> bool:
        if not hostname:
            return False
        try:
            return ipaddress.ip_address(hostname).is_loopback
        except ValueError:
            if hostname not in _LOOPBACK_HOSTS:
                return False
        try:
            addresses = socket.getaddrinfo(hostname, None, type=socket.SOCK_STREAM)
        except socket.gaierror:
            return False
        resolved = {item[4][0] for item in addresses}
        return bool(resolved) and all(ipaddress.ip_address(item).is_loopback for item in resolved)

    @property
    def cookie_count(self) -> int:
        return sum(1 for _ in self._cookies)

    @staticmethod
    def _segment(value: str) -> str:
        if not value or any(ord(character) < 32 for character in value):
            raise ValueError("Backend resource identifiers cannot be empty or contain controls.")
        return quote(value, safe="")

    def bootstrap(self) -> dict[str, Any]:
        self._request("GET", "/", expect_json=False)
        if self.cookie_count < 1:
            raise TuiApiError(
                "PTA-TUI-AUTH-0500",
                "The local backend did not issue a trusted session cookie.",
                500,
            )
        return self.get_context()

    def get_context(self) -> dict[str, Any]:
        return self._request("GET", "/api/session/context")

    def return_to_root(self) -> dict[str, Any]:
        return self._request("POST", "/api/session/context/root", {})

    def switch_scope(self, space_id: str) -> dict[str, Any]:
        return self._request("POST", "/api/session/context/switch", {"space_id": space_id})

    def doctor(self, workspace_root: str | None = None, *, active: bool = False) -> dict[str, Any]:
        if active:
            if not workspace_root:
                raise ValueError("An active doctor check requires a workspace root.")
            return self._request(
                "POST",
                "/api/cli/doctor/check",
                {"workspace_root": workspace_root, "execute_protocol_probe": True},
            )
        query = {"workspace_root": workspace_root} if workspace_root else None
        return self._request("GET", "/api/cli/doctor", query=query)

    def readiness(self, workspace_root: str, *, execute_protocol_probe: bool = True) -> dict[str, Any]:
        return self._request(
            "POST",
            "/api/cli/readiness/check",
            {
                "workspace_root": workspace_root,
                "execute_protocol_probe": execute_protocol_probe,
            },
        )

    def list_conversations(self) -> list[dict[str, Any]]:
        return list(self._request("GET", "/api/conversations").get("conversations") or [])

    def list_models(self) -> list[dict[str, Any]]:
        return list(self._request("GET", "/api/model-instances").get("model_instances") or [])

    def list_sessions(self) -> list[dict[str, Any]]:
        return list(self._request("GET", "/api/cli/sessions").get("cli_sessions") or [])

    def list_tasks(self) -> list[dict[str, Any]]:
        return list(
            self._request("GET", "/api/cli-orchestrator/tasks").get("cli_orchestrator_tasks") or []
        )

    def create_task(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", "/api/cli-orchestrator/tasks", payload)

    def get_task(self, task_id: str) -> dict[str, Any]:
        return self._request("GET", f"/api/cli-orchestrator/tasks/{self._segment(task_id)}")

    def confirm_task(self, task_id: str) -> dict[str, Any]:
        return self._request("POST", f"/api/cli-orchestrator/tasks/{self._segment(task_id)}/confirm", {})

    def reject_task(self, task_id: str) -> dict[str, Any]:
        return self._request("POST", f"/api/cli-orchestrator/tasks/{self._segment(task_id)}/reject", {})

    def cancel_task(self, task_id: str) -> dict[str, Any]:
        return self._request("POST", f"/api/cli-orchestrator/tasks/{self._segment(task_id)}/cancel", {})

    def grant_result_context(self, task_id: str) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/api/cli-orchestrator/tasks/{self._segment(task_id)}/result-context/grant",
            {"confirm": True},
        )

    def revoke_result_context(self, task_id: str) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/api/cli-orchestrator/tasks/{self._segment(task_id)}/result-context/revoke",
            {},
        )

    def get_session(self, session_id: str) -> dict[str, Any]:
        return self._request("GET", f"/api/cli/sessions/{self._segment(session_id)}")

    def end_session(self, session_id: str) -> dict[str, Any]:
        return self._request("POST", f"/api/cli/sessions/{self._segment(session_id)}/end", {})

    def get_run(self, run_id: str) -> dict[str, Any]:
        return self._request("GET", f"/api/cli/runs/{self._segment(run_id)}")

    def list_events(self, run_id: str, *, after_sequence: int = 0) -> list[dict[str, Any]]:
        payload = self._request(
            "GET",
            f"/api/cli/runs/{self._segment(run_id)}/events",
            query={"after_sequence": after_sequence},
        )
        return list(payload.get("cli_events") or [])

    def cancel_run(self, run_id: str) -> dict[str, Any]:
        return self._request("POST", f"/api/cli/runs/{self._segment(run_id)}/cancel", {})

    def get_change_set(self, change_set_id: str) -> dict[str, Any]:
        return self._request("GET", f"/api/cli/change-sets/{self._segment(change_set_id)}")

    def review_change_set(self, change_set_id: str, file_ids: list[str]) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/api/cli/change-sets/{self._segment(change_set_id)}/review",
            {"approved_file_ids": file_ids, "confirm": True},
        )

    def reject_change_set(self, change_set_id: str, reason: str) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/api/cli/change-sets/{self._segment(change_set_id)}/reject",
            {"reason": reason},
        )

    def apply_change_set(self, change_set_id: str) -> dict[str, Any]:
        return self._request("POST", f"/api/cli/change-sets/{self._segment(change_set_id)}/apply", {})

    def _request(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
        *,
        query: dict[str, Any] | None = None,
        expect_json: bool = True,
    ) -> dict[str, Any]:
        suffix = path
        if query:
            filtered = {key: value for key, value in query.items() if value is not None}
            if filtered:
                suffix = f"{path}?{urlencode(filtered)}"
        url = f"{self.base_url}{suffix}"
        data = None
        headers = {
            "Accept": "application/json",
            "User-Agent": "Private-AI-Terminal-TUI/1",
        }
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"
        request = Request(url, data=data, headers=headers, method=method)
        try:
            with self._opener.open(request, timeout=self.timeout_seconds) as response:
                raw = response.read(_MAX_RESPONSE_BYTES + 1)
                if len(raw) > _MAX_RESPONSE_BYTES:
                    raise TuiApiError(
                        "PTA-TUI-RESPONSE-0500",
                        "The backend response exceeded the terminal safety limit.",
                        500,
                    )
                if not expect_json:
                    return {}
                return self._decode_json(raw)
        except HTTPError as exc:
            raw = exc.read(_MAX_RESPONSE_BYTES + 1)
            if len(raw) > _MAX_RESPONSE_BYTES:
                raise TuiApiError(
                    "PTA-TUI-RESPONSE-0500",
                    "The backend error response exceeded the terminal safety limit.",
                    500,
                ) from exc
            body = self._decode_json(raw, allow_empty=True)
            error = body.get("error") if isinstance(body, dict) else None
            if isinstance(error, dict):
                recovery = error.get("recovery")
                raise TuiApiError(
                    str(error.get("code") or f"PTA-HTTP-{exc.code:04d}"),
                    str(error.get("message") or "Backend request failed."),
                    exc.code,
                    str(error.get("request_id") or "unavailable"),
                    dict(recovery) if isinstance(recovery, dict) else {},
                ) from exc
            raise TuiApiError(
                f"PTA-HTTP-{exc.code:04d}",
                "Backend request failed.",
                exc.code,
            ) from exc
        except (URLError, TimeoutError, socket.timeout, ConnectionError, OSError) as exc:
            raise TuiApiError(
                "PTA-TUI-CONNECTION-0503",
                "The local backend is unavailable. Start the backend and retry.",
                503,
                recovery={
                    "recoverable": True,
                    "retry_allowed": True,
                    "recommended_action": "Start the local backend, then run connect or doctor.",
                    "authority_grant": False,
                },
            ) from exc

    @staticmethod
    def _decode_json(raw: bytes, *, allow_empty: bool = False) -> dict[str, Any]:
        if not raw and allow_empty:
            return {}
        try:
            value = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise TuiApiError(
                "PTA-TUI-RESPONSE-0500",
                "The backend returned an invalid JSON response.",
                500,
            ) from exc
        if not isinstance(value, dict):
            raise TuiApiError(
                "PTA-TUI-RESPONSE-0500",
                "The backend returned an unexpected response shape.",
                500,
            )
        return value

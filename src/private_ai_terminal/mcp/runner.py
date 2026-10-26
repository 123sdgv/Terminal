"""Server-owned MCP stdio and Streamable HTTP runner.

The runner never accepts result bodies from the HTTP client. It resolves opaque
credential references immediately before launch, keeps secrets out of SQLite and
logs, uses JSON-RPC without a shell, and tears down stdio process trees after each
bounded operation.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import queue
import shutil
import signal
import subprocess
import sys
import threading
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from private_ai_terminal.api.config import Settings
from private_ai_terminal.services.api_key_service import ApiKeyService

_JSONRPC = "2.0"
_ENV_ALLOWLIST = {
    "PATH",
    "PATHEXT",
    "SYSTEMROOT",
    "WINDIR",
    "COMSPEC",
    "TEMP",
    "TMP",
    "HOME",
    "USERPROFILE",
    "LOCALAPPDATA",
    "APPDATA",
    "LANG",
    "LC_ALL",
}


class MCPRunnerError(RuntimeError):
    def __init__(self, code: str, message: str, *, retryable: bool = False, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable
        self.details = details or {}


@dataclass(frozen=True, slots=True)
class MCPRunnerResponse:
    protocol_version: str
    transport: str
    result: dict[str, Any]
    response_metadata: dict[str, Any]


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        return None


class MCPRunner:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._keys = ApiKeyService(settings)

    def list_tools(self, server: dict[str, Any]) -> MCPRunnerResponse:
        return self._execute(server, method="tools/list", params={})

    def call_tool(self, server: dict[str, Any], *, tool_name: str, arguments: dict[str, Any]) -> MCPRunnerResponse:
        return self._execute(server, method="tools/call", params={"name": tool_name, "arguments": arguments})

    def _execute(self, server: dict[str, Any], *, method: str, params: dict[str, Any]) -> MCPRunnerResponse:
        transport = str(server.get("transport_type") or "")
        if not bool(server.get("enabled")):
            raise MCPRunnerError("PTA-MCP-RUNNER-DISABLED", "MCP server is disabled.")
        if transport == "stdio":
            return self._execute_stdio(server, method=method, params=params)
        if transport == "streamable_http":
            return self._execute_http(server, method=method, params=params)
        if transport == "sse":
            raise MCPRunnerError(
                "PTA-MCP-RUNNER-SSE-UNSUPPORTED",
                "Legacy HTTP+SSE MCP transport is not enabled by the trusted runner; migrate the server to Streamable HTTP.",
            )
        raise MCPRunnerError("PTA-MCP-RUNNER-TRANSPORT", "Unsupported MCP transport.")

    def _execute_stdio(self, server: dict[str, Any], *, method: str, params: dict[str, Any]) -> MCPRunnerResponse:
        command = self._resolve_command(str(server.get("command") or ""))
        args = [str(item) for item in list(server.get("args") or [])]
        cwd = self._resolve_cwd(str(server.get("cwd") or ""))
        env, secret_values = self._build_stdio_env(server)
        timeout = self._timeout(server)
        creationflags = 0
        kwargs: dict[str, Any] = {}
        if os.name == "nt":
            creationflags = int(getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
        else:
            kwargs["start_new_session"] = True
        try:
            process = subprocess.Popen(
                [command, *args],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=cwd,
                env=env,
                shell=False,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                creationflags=creationflags,
                **kwargs,
            )
        except OSError as exc:
            raise MCPRunnerError("PTA-MCP-RUNNER-START", "MCP stdio process could not be started.", details={"os_error": type(exc).__name__}) from exc

        stdout_queue: queue.Queue[str | None] = queue.Queue()
        stderr_lines: list[str] = []
        stderr_lock = threading.Lock()

        def read_stdout() -> None:
            assert process.stdout is not None
            try:
                for line in process.stdout:
                    stdout_queue.put(line)
            finally:
                stdout_queue.put(None)

        def read_stderr() -> None:
            assert process.stderr is not None
            for line in process.stderr:
                with stderr_lock:
                    if sum(len(item) for item in stderr_lines) < 16_384:
                        stderr_lines.append(line)

        threading.Thread(target=read_stdout, name="pta-mcp-stdout", daemon=True).start()
        threading.Thread(target=read_stderr, name="pta-mcp-stderr", daemon=True).start()
        started = time.monotonic()
        try:
            init = self._rpc_request(1, "initialize", {
                "protocolVersion": self._settings.mcp_protocol_version,
                "capabilities": {},
                "clientInfo": {"name": "private-ai-terminal", "version": self._settings.app_version},
            })
            self._write_stdio(process, init)
            init_response = self._wait_stdio_response(process, stdout_queue, request_id=1, timeout=timeout, started=started)
            init_result = self._result_or_raise(init_response)
            protocol = str(init_result.get("protocolVersion") or self._settings.mcp_protocol_version)
            self._write_stdio(process, {"jsonrpc": _JSONRPC, "method": "notifications/initialized"})
            self._write_stdio(process, self._rpc_request(2, method, params))
            operation_response = self._wait_stdio_response(process, stdout_queue, request_id=2, timeout=timeout, started=started)
            result = self._redact_value(self._result_or_raise(operation_response), secret_values)
            with stderr_lock:
                stderr_excerpt = "".join(stderr_lines)[:4_000]
            return MCPRunnerResponse(
                protocol_version=protocol,
                transport="stdio",
                result=result,
                response_metadata={
                    "process_exit_code_before_cleanup": process.poll(),
                    "stderr_excerpt": self._redact_text(stderr_excerpt, secret_values),
                    "raw_response_stored": False,
                },
            )
        finally:
            self._terminate_process_tree(process)

    def _execute_http(self, server: dict[str, Any], *, method: str, params: dict[str, Any]) -> MCPRunnerResponse:
        url = self._validate_http_url(str(server.get("url") or ""))
        timeout = self._timeout(server)
        headers, secret_values = self._build_http_headers(server)
        init_payload = self._rpc_request(1, "initialize", {
            "protocolVersion": self._settings.mcp_protocol_version,
            "capabilities": {},
            "clientInfo": {"name": "private-ai-terminal", "version": self._settings.app_version},
        })
        init_response, init_headers, init_status = self._http_jsonrpc(url, init_payload, headers=headers, timeout=timeout)
        init_result = self._result_or_raise(init_response)
        protocol = str(init_result.get("protocolVersion") or self._settings.mcp_protocol_version)
        session_id = str(init_headers.get("Mcp-Session-Id") or init_headers.get("mcp-session-id") or "")
        session_headers = dict(headers)
        if session_id:
            session_headers["Mcp-Session-Id"] = session_id
        self._http_jsonrpc(
            url,
            {"jsonrpc": _JSONRPC, "method": "notifications/initialized"},
            headers=session_headers,
            timeout=timeout,
            expect_notification=True,
        )
        operation_response, response_headers, status = self._http_jsonrpc(
            url,
            self._rpc_request(2, method, params),
            headers=session_headers,
            timeout=timeout,
        )
        result = self._redact_value(self._result_or_raise(operation_response), secret_values)
        return MCPRunnerResponse(
            protocol_version=protocol,
            transport="streamable_http",
            result=result,
            response_metadata={
                "initialize_http_status": init_status,
                "operation_http_status": status,
                "session_id_present": bool(session_id),
                "response_content_type": str(response_headers.get("Content-Type") or response_headers.get("content-type") or ""),
                "raw_response_stored": False,
            },
        )

    def _http_jsonrpc(
        self,
        url: str,
        payload: dict[str, Any],
        *,
        headers: dict[str, str],
        timeout: float,
        expect_notification: bool = False,
    ) -> tuple[dict[str, Any], dict[str, str], int]:
        encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        request_headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": self._settings.mcp_protocol_version,
            **headers,
        }
        method = str(payload.get("method") or "")
        if method:
            request_headers["Mcp-Method"] = method
        params = payload.get("params") if isinstance(payload.get("params"), dict) else {}
        name = str((params or {}).get("name") or (params or {}).get("uri") or "")
        if name:
            request_headers["Mcp-Name"] = name
        opener = build_opener(_NoRedirect())
        try:
            with opener.open(Request(url, data=encoded, headers=request_headers, method="POST"), timeout=timeout) as response:
                status = int(getattr(response, "status", 200))
                response_headers = {str(key): str(value) for key, value in response.headers.items()}
                body = response.read(self._settings.mcp_max_response_bytes + 1)
        except HTTPError as exc:
            safe_status = int(exc.code)
            raise MCPRunnerError("PTA-MCP-RUNNER-HTTP", f"MCP HTTP server returned status {safe_status}.", retryable=safe_status >= 500, details={"http_status": safe_status}) from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise MCPRunnerError("PTA-MCP-RUNNER-NETWORK", "MCP HTTP request failed.", retryable=True, details={"error_type": type(exc).__name__}) from exc
        if len(body) > self._settings.mcp_max_response_bytes:
            raise MCPRunnerError("PTA-MCP-RUNNER-TOO-LARGE", "MCP response exceeded the configured size limit.")
        if expect_notification and status in {202, 204} and not body:
            return {}, response_headers, status
        if not body:
            raise MCPRunnerError("PTA-MCP-RUNNER-EMPTY", "MCP server returned an empty response.")
        content_type = str(response_headers.get("Content-Type") or response_headers.get("content-type") or "").lower()
        try:
            if "text/event-stream" in content_type:
                value = self._parse_sse_json(body.decode("utf-8", errors="replace"))
            else:
                value = json.loads(body.decode("utf-8"))
        except (UnicodeError, json.JSONDecodeError) as exc:
            raise MCPRunnerError("PTA-MCP-RUNNER-JSON", "MCP server returned invalid JSON-RPC data.") from exc
        if not isinstance(value, dict):
            raise MCPRunnerError("PTA-MCP-RUNNER-JSON", "MCP server response must be a JSON object.")
        return value, response_headers, status

    @staticmethod
    def _parse_sse_json(value: str) -> dict[str, Any]:
        for block in value.replace("\r\n", "\n").split("\n\n"):
            data_lines = [line[5:].lstrip() for line in block.splitlines() if line.startswith("data:")]
            if not data_lines:
                continue
            parsed = json.loads("\n".join(data_lines))
            if isinstance(parsed, dict):
                return parsed
        raise json.JSONDecodeError("No JSON SSE data event", value, 0)

    @staticmethod
    def _rpc_request(request_id: int, method: str, params: dict[str, Any]) -> dict[str, Any]:
        return {"jsonrpc": _JSONRPC, "id": request_id, "method": method, "params": params}

    @staticmethod
    def _write_stdio(process: subprocess.Popen[str], payload: dict[str, Any]) -> None:
        if process.stdin is None or process.poll() is not None:
            raise MCPRunnerError("PTA-MCP-RUNNER-EXITED", "MCP stdio process exited before the request was sent.")
        try:
            process.stdin.write(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n")
            process.stdin.flush()
        except (BrokenPipeError, OSError) as exc:
            raise MCPRunnerError("PTA-MCP-RUNNER-PIPE", "MCP stdio request pipe failed.") from exc

    def _wait_stdio_response(
        self,
        process: subprocess.Popen[str],
        stdout_queue: queue.Queue[str | None],
        *,
        request_id: int,
        timeout: float,
        started: float,
    ) -> dict[str, Any]:
        while True:
            remaining = timeout - (time.monotonic() - started)
            if remaining <= 0:
                raise MCPRunnerError("PTA-MCP-RUNNER-TIMEOUT", "MCP stdio operation timed out.", retryable=True)
            try:
                line = stdout_queue.get(timeout=min(remaining, 0.25))
            except queue.Empty:
                if process.poll() is not None:
                    raise MCPRunnerError("PTA-MCP-RUNNER-EXITED", "MCP stdio process exited before replying.", details={"exit_code": process.returncode})
                continue
            if line is None:
                raise MCPRunnerError("PTA-MCP-RUNNER-EXITED", "MCP stdio output closed before replying.", details={"exit_code": process.poll()})
            if len(line.encode("utf-8")) > self._settings.mcp_max_response_bytes:
                raise MCPRunnerError("PTA-MCP-RUNNER-TOO-LARGE", "MCP stdio response exceeded the configured size limit.")
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(message, dict) and message.get("id") == request_id:
                return message

    @staticmethod
    def _result_or_raise(response: dict[str, Any]) -> dict[str, Any]:
        error = response.get("error")
        if isinstance(error, dict):
            code = str(error.get("code") or "unknown")
            message = str(error.get("message") or "MCP server error.")[:1_000]
            raise MCPRunnerError("PTA-MCP-RUNNER-RPC", message, details={"rpc_error_code": code})
        result = response.get("result")
        if not isinstance(result, dict):
            raise MCPRunnerError("PTA-MCP-RUNNER-RPC", "MCP JSON-RPC response does not contain an object result.")
        return result

    def _build_stdio_env(self, server: dict[str, Any]) -> tuple[dict[str, str], list[str]]:
        env = {key: value for key, value in os.environ.items() if key.upper() in _ENV_ALLOWLIST}
        secret_values: list[str] = []
        for key, value in dict(server.get("env") or {}).items():
            if str(value) != "***":
                env[str(key)] = str(value)
        for key, ref_id in dict(server.get("env_key_refs") or {}).items():
            _, secret = self._keys.resolve_secret(str(ref_id))
            env[str(key)] = secret
            secret_values.append(secret)
        return env, secret_values

    def _build_http_headers(self, server: dict[str, Any]) -> tuple[dict[str, str], list[str]]:
        headers: dict[str, str] = {}
        secret_values: list[str] = []
        for key, value in dict(server.get("headers") or {}).items():
            if str(value) != "***":
                headers[str(key)] = str(value)
        for key, ref_id in dict(server.get("header_key_refs") or {}).items():
            _, secret = self._keys.resolve_secret(str(ref_id))
            headers[str(key)] = secret
            secret_values.append(secret)
        return headers, secret_values

    @staticmethod
    def _resolve_command(command: str) -> str:
        value = command.strip()
        if not value:
            raise MCPRunnerError("PTA-MCP-RUNNER-COMMAND", "MCP stdio command is missing.")
        candidate = Path(value).expanduser()
        if candidate.is_absolute():
            if not candidate.is_file():
                raise MCPRunnerError("PTA-MCP-RUNNER-COMMAND", "MCP stdio command does not exist.")
            return str(candidate.resolve())
        resolved = shutil.which(value)
        if not resolved:
            raise MCPRunnerError("PTA-MCP-RUNNER-COMMAND", "MCP stdio command was not found on the sanitized PATH.")
        return resolved

    @staticmethod
    def _resolve_cwd(cwd: str) -> str | None:
        value = cwd.strip()
        if not value:
            return None
        path = Path(value).expanduser()
        if not path.is_absolute() or not path.is_dir():
            raise MCPRunnerError("PTA-MCP-RUNNER-CWD", "MCP stdio cwd must be an existing absolute directory.")
        return str(path.resolve())

    def _validate_http_url(self, url: str) -> str:
        value = url.strip()
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
            raise MCPRunnerError("PTA-MCP-RUNNER-URL", "MCP URL must be an HTTP(S) URL without embedded credentials.")
        if parsed.scheme == "http" and parsed.hostname not in {"127.0.0.1", "localhost", "::1"} and not self._settings.mcp_allow_insecure_remote_http:
            raise MCPRunnerError("PTA-MCP-RUNNER-URL", "Remote MCP servers require HTTPS; plain HTTP is limited to loopback.")
        return value

    @staticmethod
    def _timeout(server: dict[str, Any]) -> float:
        return float(max(1, min(int(server.get("timeout_seconds") or 30), 600)))

    @staticmethod
    def _redact_text(value: str, secret_values: list[str]) -> str:
        redacted = value
        for secret in secret_values:
            if secret:
                redacted = redacted.replace(secret, "[redacted-secret]")
        return redacted

    @classmethod
    def _redact_value(cls, value: Any, secret_values: list[str]) -> Any:
        if isinstance(value, str):
            return cls._redact_text(value, secret_values)
        if isinstance(value, list):
            return [cls._redact_value(item, secret_values) for item in value]
        if isinstance(value, dict):
            return {str(key): cls._redact_value(item, secret_values) for key, item in value.items()}
        return value

    @staticmethod
    def _terminate_process_tree(process: subprocess.Popen[str]) -> None:
        if process.poll() is not None:
            return
        try:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=5,
                    check=False,
                )
            else:
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                except ProcessLookupError:
                    return
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
        except (OSError, subprocess.SubprocessError):
            try:
                process.kill()
            except OSError:
                return
        try:
            process.wait(timeout=2)
        except subprocess.SubprocessError:
            return

"""Generic ACP stdio sidecar transport.

The adapter intentionally knows nothing about Core AI identity, memory, Rooms, or
provider accounts. It only speaks line-oriented JSON-RPC to an explicitly
configured executable and normalizes safe events for the Private AI Terminal.
"""

from __future__ import annotations

import hashlib
import json
import os
import queue
import signal
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path, PureWindowsPath
from typing import Any, Callable
from uuid import uuid4

from private_ai_terminal.cli.contracts import (
    CLI_PROTOCOL_VERSION,
    CliEvent,
    CliChangeFile,
    CliChangeSet,
    CliEventType,
    CliPermissionDecision,
    CliPermissionRequest,
    CliRunMode,
    CliRunRequest,
    CliStopReason,
)
from private_ai_terminal.cli.policy import is_protected_path

_SAFE_ENV_NAMES = {
    "PATH",
    "HOME",
    "USER",
    "USERNAME",
    "USERPROFILE",
    "TEMP",
    "TMP",
    "TMPDIR",
    "SYSTEMROOT",
    "SYSTEMDRIVE",
    "PROGRAMDATA",
    "LOCALAPPDATA",
    "APPDATA",
    "WINDIR",
    "COMSPEC",
    "PATHEXT",
    "LANG",
    "LC_ALL",
    "TERM",
}
_SECRET_NAME_FRAGMENTS = ("TOKEN", "SECRET", "PASSWORD", "API_KEY", "PRIVATE_KEY", "CREDENTIAL")


@dataclass(frozen=True, slots=True)
class AcpSidecarConfig:
    command: tuple[str, ...]
    workspace_root: str
    sidecar_workspace_root: str | None = None
    preferred_auth_method: str | None = None
    request_timeout_seconds: float = 60.0
    shutdown_grace_seconds: float = 3.0
    extra_env: dict[str, str] = field(default_factory=dict)
    client_type: str = "private-ai-terminal"
    client_version: str = "0.1"

    def __post_init__(self) -> None:
        if not self.command:
            raise ValueError("ACP sidecar command must not be empty.")
        if not Path(self.workspace_root).is_absolute():
            raise ValueError("ACP sidecar workspace_root must be absolute.")
        if self.sidecar_workspace_root is not None:
            is_posix_absolute = self.sidecar_workspace_root.startswith("/")
            is_windows_absolute = PureWindowsPath(self.sidecar_workspace_root).is_absolute()
            if not (is_posix_absolute or is_windows_absolute):
                raise ValueError("ACP sidecar sidecar_workspace_root must be absolute.")
        if self.request_timeout_seconds <= 0:
            raise ValueError("ACP sidecar timeout must be positive.")
        for name in self.extra_env:
            upper = name.upper()
            if any(fragment in upper for fragment in _SECRET_NAME_FRAGMENTS):
                raise ValueError("Secret-like environment names cannot be injected into the sidecar adapter.")


@dataclass(slots=True)
class AcpSidecarResult:
    run_id: str
    status: str
    stop_reason: str | None
    final_text: str
    events: list[dict[str, Any]]
    process_exit_code: int | None
    forced_kill: bool
    process_group_isolated: bool
    process_tree_cleanup_attempted: bool
    stderr_lines: list[str]
    initialize_ok: bool
    authenticate_ok: bool
    session_new_ok: bool
    prompt_ok: bool
    selected_auth_method: str | None
    provider_session_id: str | None = None
    change_set: dict[str, Any] | None = None
    runtime_kind: str = "acp_sidecar"
    error_code: str | None = None
    error_message: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.run_id,
            "protocol_version": CLI_PROTOCOL_VERSION,
            "runtime_kind": self.runtime_kind,
            "status": self.status,
            "stop_reason": self.stop_reason,
            "final_text": self.final_text,
            "event_count": len(self.events),
            "process_exit_code": self.process_exit_code,
            "forced_kill": self.forced_kill,
            "process_group_isolated": self.process_group_isolated,
            "process_tree_cleanup_attempted": self.process_tree_cleanup_attempted,
            "initialize_ok": self.initialize_ok,
            "authenticate_ok": self.authenticate_ok,
            "session_new_ok": self.session_new_ok,
            "prompt_ok": self.prompt_ok,
            "selected_auth_method": self.selected_auth_method,
            "provider_session_id": self.provider_session_id,
            "change_set": self.change_set,
            "error_code": self.error_code,
            "error_message": self.error_message,
        }


PermissionHandler = Callable[[CliPermissionRequest], CliPermissionDecision]


class AcpSidecarClient:
    """One-process ACP client with strict environment and process cleanup."""

    def __init__(self, config: AcpSidecarConfig, permission_handler: PermissionHandler) -> None:
        self._config = config
        self._permission_handler = permission_handler
        self._process: subprocess.Popen[str] | None = None
        self._messages: queue.Queue[dict[str, Any]] = queue.Queue()
        self._stderr_lines: list[str] = []
        self._events: list[CliEvent] = []
        self._text_chunks: list[str] = []
        self._request_id = 0
        self._session_id: str | None = None
        self._cancel_sent = False
        self._reader_threads: list[threading.Thread] = []
        self._runtime_environment: tempfile.TemporaryDirectory[str] | None = None
        self._process_group_isolated = False
        self._process_tree_cleanup_attempted = False
        self._state_lock = threading.RLock()

    def execute(
        self,
        request: CliRunRequest,
        *,
        cancel_event: threading.Event | None = None,
        run_id: str | None = None,
    ) -> AcpSidecarResult:
        run_id = run_id or uuid4().hex
        initialize_ok = False
        authenticate_ok = False
        session_new_ok = False
        prompt_ok = False
        selected_auth_method: str | None = None
        stop_reason: str | None = None
        status = "starting"
        forced_kill = False
        error_code: str | None = None
        error_message: str | None = None
        change_set: dict[str, Any] | None = None

        try:
            self._start_process(run_id)
            status = "running"
            self._emit(
                run_id,
                CliEventType.RUN_STARTED,
                {"task": request.task, "mode": request.mode.value, "workspace_root": request.workspace_root},
            )

            init = self._request(
                run_id,
                "initialize",
                {
                    "protocolVersion": 1,
                    "clientCapabilities": {
                        "fs": {"readTextFile": False, "writeTextFile": False},
                        "terminal": False,
                    },
                    "_meta": {
                        "clientType": self._config.client_type,
                        "clientVersion": self._config.client_version,
                        "nonInteractive": True,
                    },
                },
                cancel_event=cancel_event,
            )
            initialize_ok = "result" in init
            if not initialize_ok:
                raise RuntimeError(f"ACP initialize failed: {self._safe_error(init)}")
            init_result = init.get("result") or {}
            self._emit(run_id, CliEventType.CAPABILITY_SNAPSHOT, self._capability_snapshot(init_result))
            self._emit(
                run_id,
                CliEventType.RUNTIME_CHECKPOINT,
                {"phase": "initialize_complete", "durable_state_owned_by_backend": True},
            )

            selected_auth_method = self._select_auth_method(init_result)
            if selected_auth_method is None:
                authenticate_ok = True
            else:
                auth = self._request(
                    run_id,
                    "authenticate",
                    {"methodId": selected_auth_method, "_meta": {"headless": True}},
                    cancel_event=cancel_event,
                )
                authenticate_ok = "result" in auth
                if not authenticate_ok:
                    raise RuntimeError(f"ACP authenticate failed: {self._safe_error(auth)}")

            session = self._request(
                run_id,
                "session/new",
                {
                    "cwd": self._config.sidecar_workspace_root or request.workspace_root,
                    "mcpServers": [],
                    "_meta": {
                        "rules": (
                            "Operate only inside the authorized workspace. Do not read secrets, databases, "
                            "private notebooks, or paths outside the workspace. Every tool action requires "
                            "the backend permission response."
                        )
                    },
                },
                cancel_event=cancel_event,
            )
            self._session_id = str((session.get("result") or {}).get("sessionId") or "")
            session_new_ok = bool(self._session_id)
            if not session_new_ok:
                raise RuntimeError(f"ACP session/new failed: {self._safe_error(session)}")
            self._emit(
                run_id,
                CliEventType.RUNTIME_CHECKPOINT,
                {
                    "phase": "session_created",
                    "provider_session_id_sha256": hashlib.sha256(self._session_id.encode("utf-8")).hexdigest(),
                },
            )

            prompt_id = self._send_request(
                "session/prompt",
                {
                    "sessionId": self._session_id,
                    "prompt": [{"type": "text", "text": self._prompt_text(request, run_id)}],
                    "_meta": {
                        "promptId": f"pta-{run_id}",
                        "runMode": request.mode.value,
                    },
                },
            )
            prompt_response = self._wait_response(
                run_id,
                prompt_id,
                cancel_event=cancel_event,
                session_id=self._session_id,
            )
            if "result" in prompt_response:
                prompt_ok = True
                change_set = self._extract_change_set(run_id, request)
                if change_set is not None:
                    self._emit(run_id, CliEventType.CHANGE_SET_PROPOSED, change_set)
                stop_reason = str((prompt_response.get("result") or {}).get("stopReason") or "end_turn")
                if stop_reason == CliStopReason.CANCELLED.value:
                    status = "cancelled"
                    self._emit(run_id, CliEventType.RUN_CANCELLED, {"stop_reason": stop_reason})
                else:
                    status = "completed"
                    self._emit(run_id, CliEventType.RUN_COMPLETED, {"stop_reason": stop_reason})
            else:
                raise RuntimeError(f"ACP session/prompt failed: {self._safe_error(prompt_response)}")
        except TimeoutError as exc:
            self.request_cancel()
            if self._process is not None and self._process.poll() is None:
                self._terminate_process_tree(self._process, force=False)
            status = "failed"
            stop_reason = CliStopReason.TIMEOUT.value
            error_code = "PTA-CLI-TIMEOUT-0408"
            error_message = str(exc)
            self._emit(run_id, CliEventType.RUN_FAILED, {"stop_reason": stop_reason, "error_code": error_code})
        except Exception as exc:  # transport boundary must return a structured failure
            status = "failed"
            stop_reason = CliStopReason.ERROR.value
            error_code = "PTA-CLI-SIDECAR-0502"
            error_message = str(exc)
            self._emit(run_id, CliEventType.RUN_FAILED, {"stop_reason": stop_reason, "error_code": error_code})
        finally:
            process_exit_code, forced_kill = self._close_process(run_id)

        return AcpSidecarResult(
            run_id=run_id,
            status=status,
            stop_reason=stop_reason,
            final_text=self.current_text(),
            events=self.current_events(),
            process_exit_code=process_exit_code,
            forced_kill=forced_kill,
            process_group_isolated=self._process_group_isolated,
            process_tree_cleanup_attempted=self._process_tree_cleanup_attempted,
            stderr_lines=list(self._stderr_lines),
            initialize_ok=initialize_ok,
            authenticate_ok=authenticate_ok,
            session_new_ok=session_new_ok,
            prompt_ok=prompt_ok,
            selected_auth_method=selected_auth_method,
            provider_session_id=self._session_id,
            change_set=change_set,
            error_code=error_code,
            error_message=error_message,
        )

    def _prompt_text(self, request: CliRunRequest, run_id: str) -> str:
        if request.orchestrator is None:
            return request.task
        return request.orchestrator.to_prompt(request_id=f"pta-{run_id}")

    def _extract_change_set(self, run_id: str, request: CliRunRequest) -> dict[str, Any] | None:
        if request.mode != CliRunMode.PROPOSE_CHANGE:
            return None
        try:
            value = json.loads(self.current_text())
        except json.JSONDecodeError:
            return None
        if not isinstance(value, dict) or value.get("kind") != "change_set_proposal":
            return None
        relative_path = str(value.get("relative_path") or request.proposed_relative_path).replace("\\", "/")
        unified_diff = str(value.get("unified_diff") or "")
        if not unified_diff or len(unified_diff.encode("utf-8")) > 1_048_576:
            raise RuntimeError("Sidecar returned an invalid or oversized change-set proposal.")
        if is_protected_path(relative_path):
            raise RuntimeError("Sidecar returned a Change Set for a protected path.")
        self._validate_single_file_diff(relative_path, unified_diff)
        root = Path(request.workspace_root).resolve()
        candidate = (root / relative_path).resolve()
        try:
            candidate.relative_to(root)
        except ValueError as exc:
            raise RuntimeError("Sidecar change-set proposal escaped the authorized workspace.") from exc
        before_sha256 = hashlib.sha256(candidate.read_bytes()).hexdigest() if candidate.is_file() else None
        operation = "modify" if candidate.is_file() else "add"
        change_file = CliChangeFile(
            relative_path=relative_path,
            operation=operation,
            before_sha256=before_sha256,
            after_sha256=None,
            unified_diff=unified_diff,
        )
        change_set = CliChangeSet(
            id=uuid4().hex,
            run_id=run_id,
            status="proposed",
            files=(change_file,),
            unified_diff=unified_diff,
            metadata={
                "requires_backend_review": True,
                "applied_to_workspace": False,
                "formal_target_modified": False,
                "source": "external_orchestrator_sidecar",
            },
        )
        return change_set.to_dict()

    def _validate_single_file_diff(self, relative_path: str, unified_diff: str) -> None:
        headers = [line[4:].strip() for line in unified_diff.splitlines() if line.startswith(("--- ", "+++ "))]
        if len(headers) != 2:
            raise RuntimeError("M33 accepts exactly one unified-diff file pair per Change Set proposal.")
        normalized_target = relative_path.replace("\\", "/").lstrip("./")
        normalized_headers = []
        for header in headers:
            name = header.split("\t", 1)[0].replace("\\", "/")
            if name == "/dev/null":
                normalized_headers.append(name)
                continue
            if name.startswith(("a/", "b/")):
                name = name[2:]
            normalized_headers.append(name.lstrip("./"))
        for name in normalized_headers:
            if name != "/dev/null" and name != normalized_target:
                raise RuntimeError("Unified-diff headers do not match the proposed relative path.")

    def _start_process(self, run_id: str) -> None:
        self._runtime_environment = tempfile.TemporaryDirectory(prefix="pta-cli-sidecar-runtime-")
        env = build_sanitized_sidecar_env(
            self._config.extra_env,
            runtime_root=self._runtime_environment.name,
        )
        process_options: dict[str, Any] = {}
        if os.name == "nt":
            creation_flag = int(getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
            if creation_flag:
                process_options["creationflags"] = creation_flag
                self._process_group_isolated = True
        else:
            process_options["start_new_session"] = True
            self._process_group_isolated = True
        self._process = subprocess.Popen(
            list(self._config.command),
            cwd=self._config.workspace_root,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            shell=False,
            **process_options,
        )
        self._emit(
            run_id,
            CliEventType.PROCESS_STARTED,
            {
                "pid": self._process.pid,
                "executable": Path(self._config.command[0]).name,
                "argument_count": max(0, len(self._config.command) - 1),
                "shell": False,
                "process_group_isolated": self._process_group_isolated,
                "cleanup_strategy": "process_tree_then_direct_process",
            },
        )
        assert self._process.stdout is not None
        assert self._process.stderr is not None
        stdout_thread = threading.Thread(target=self._read_stdout, args=(self._process.stdout,), daemon=True)
        stderr_thread = threading.Thread(target=self._read_stderr, args=(self._process.stderr,), daemon=True)
        stdout_thread.start()
        stderr_thread.start()
        self._reader_threads.extend([stdout_thread, stderr_thread])

    def _read_stdout(self, stream: Any) -> None:
        for line in stream:
            stripped = line.strip()
            if not stripped:
                continue
            try:
                message = json.loads(stripped)
            except json.JSONDecodeError:
                continue
            if isinstance(message, dict):
                self._messages.put(message)

    def _read_stderr(self, stream: Any) -> None:
        for line in stream:
            stripped = line.rstrip("\r\n")
            if stripped:
                self._stderr_lines.append(stripped[:4000])

    def _send(self, message: dict[str, Any]) -> None:
        if self._process is None or self._process.stdin is None:
            raise RuntimeError("ACP sidecar process is not running.")
        self._process.stdin.write(json.dumps(message, ensure_ascii=False, separators=(",", ":")) + "\n")
        self._process.stdin.flush()

    def _send_request(self, method: str, params: dict[str, Any]) -> int:
        self._request_id += 1
        self._send({"jsonrpc": "2.0", "id": self._request_id, "method": method, "params": params})
        return self._request_id

    def _request(
        self,
        run_id: str,
        method: str,
        params: dict[str, Any],
        *,
        cancel_event: threading.Event | None,
    ) -> dict[str, Any]:
        request_id = self._send_request(method, params)
        return self._wait_response(run_id, request_id, cancel_event=cancel_event, session_id=self._session_id)

    def _wait_response(
        self,
        run_id: str,
        request_id: int,
        *,
        cancel_event: threading.Event | None,
        session_id: str | None,
    ) -> dict[str, Any]:
        deadline = time.monotonic() + self._config.request_timeout_seconds
        while time.monotonic() < deadline:
            self._maybe_send_cancel(session_id, cancel_event)
            if self._process is not None and self._process.poll() is not None and self._messages.empty():
                raise RuntimeError(f"ACP sidecar exited before response: {self._process.returncode}")
            try:
                message = self._messages.get(timeout=0.05)
            except queue.Empty:
                continue
            if message.get("id") == request_id and "method" not in message:
                return message
            self._handle_incoming(run_id, message)
        raise TimeoutError(f"ACP request timed out after {self._config.request_timeout_seconds:.1f}s")

    def _maybe_send_cancel(self, session_id: str | None, cancel_event: threading.Event | None) -> None:
        if cancel_event is None or not cancel_event.is_set() or self._cancel_sent or not session_id:
            return
        self._send({"jsonrpc": "2.0", "method": "session/cancel", "params": {"sessionId": session_id}})
        self._cancel_sent = True

    def _handle_incoming(self, run_id: str, message: dict[str, Any]) -> None:
        method = message.get("method")
        if method == "session/update":
            self._map_session_update(run_id, message.get("params") or {})
            return
        if method == "session/request_permission" and "id" in message:
            self._handle_permission_request(run_id, message)

    def _handle_permission_request(self, run_id: str, message: dict[str, Any]) -> None:
        params = message.get("params") or {}
        meta = params.get("_meta") or {}
        operation = str(meta.get("operation") or "command.execute")
        relative_path = meta.get("relativePath")
        request = CliPermissionRequest(
            run_id=run_id,
            resource_type=str(meta.get("resourceType") or "cli_tool"),
            operation=operation,
            workspace_root=self._config.workspace_root,
            relative_path=str(relative_path) if relative_path is not None else None,
            reason=str(meta.get("reason") or "ACP sidecar requested a tool permission."),
            metadata={"acp_request_id": str(message.get("id"))},
        )
        self._emit(run_id, CliEventType.PERMISSION_REQUESTED, request.to_dict())
        decision = self._permission_handler(request)
        option_id = self._select_permission_option(params.get("options") or [], decision)
        if option_id is None:
            decision = CliPermissionDecision.DENY
            option_id = self._select_permission_option(params.get("options") or [], decision)
        if option_id is None:
            self._send(
                {
                    "jsonrpc": "2.0",
                    "id": message["id"],
                    "error": {"code": -32003, "message": "No compatible single-use permission option."},
                }
            )
        else:
            self._send(
                {
                    "jsonrpc": "2.0",
                    "id": message["id"],
                    "result": {"outcome": {"outcome": "selected", "optionId": option_id}},
                }
            )
        self._emit(run_id, CliEventType.PERMISSION_RESOLVED, {"decision": decision.value})

    def _select_permission_option(self, options: list[Any], decision: CliPermissionDecision) -> str | None:
        desired_kinds = (
            {"allow_once"}
            if decision == CliPermissionDecision.ALLOW_ONCE
            else {"reject_once", "deny", "reject"}
        )
        for option in options:
            if not isinstance(option, dict):
                continue
            kind = str(option.get("kind") or "").lower()
            if kind in desired_kinds and option.get("optionId") is not None:
                return str(option["optionId"])
        return None

    def _map_session_update(self, run_id: str, params: dict[str, Any]) -> None:
        update = params.get("update") or {}
        kind = str(update.get("sessionUpdate") or update.get("type") or "")
        content = update.get("content") or {}
        text = str(content.get("text") or update.get("text") or "")
        if kind == "agent_thought_chunk":
            if text:
                self._emit(run_id, CliEventType.AGENT_THOUGHT_DELTA, {"text": text})
        elif kind == "agent_message_chunk":
            if text:
                with self._state_lock:
                    self._text_chunks.append(text)
                self._emit(run_id, CliEventType.AGENT_MESSAGE_DELTA, {"text": text})
        elif kind == "tool_call":
            self._emit(run_id, CliEventType.TOOL_CALL_STARTED, self._safe_payload(update))
        elif kind == "tool_call_update":
            self._emit(run_id, CliEventType.TOOL_CALL_UPDATED, self._safe_payload(update))
        elif kind == "available_commands_update":
            self._emit(run_id, CliEventType.CAPABILITY_SNAPSHOT, self._safe_payload(update))

    def _select_auth_method(self, init_result: dict[str, Any]) -> str | None:
        methods = init_result.get("authMethods") or []
        ids = [str(item.get("id")) for item in methods if isinstance(item, dict) and item.get("id")]
        if not ids:
            return None
        preferred = self._config.preferred_auth_method
        if preferred is not None:
            if preferred not in ids:
                raise RuntimeError(f"Configured ACP authentication method is unavailable: {preferred}")
            return preferred
        default_id = str((init_result.get("_meta") or {}).get("defaultAuthMethodId") or "")
        if default_id in ids:
            return default_id
        if "none" in ids:
            return "none"
        raise RuntimeError("ACP sidecar requires authentication, but no method was explicitly configured.")

    def _capability_snapshot(self, init_result: dict[str, Any]) -> dict[str, Any]:
        return {
            "protocol_version": CLI_PROTOCOL_VERSION,
            "runtime_kind": "acp_sidecar",
            "agent_capabilities": self._safe_payload(init_result.get("agentCapabilities") or {}),
            "auth_required": bool(init_result.get("authMethods")),
            "backend_controls_permissions": True,
            "shell_process": False,
        }

    def _emit(self, run_id: str, event_type: CliEventType, payload: dict[str, Any]) -> None:
        with self._state_lock:
            self._events.append(
                CliEvent(
                    protocol_version=CLI_PROTOCOL_VERSION,
                    run_id=run_id,
                    sequence=len(self._events) + 1,
                    event_type=event_type,
                    payload=self._safe_payload(payload),
                )
            )

    def current_events(self) -> list[dict[str, Any]]:
        with self._state_lock:
            return [event.to_dict() for event in self._events]

    def current_text(self) -> str:
        with self._state_lock:
            return "".join(self._text_chunks)

    def request_cancel(self) -> None:
        process = self._process
        if process is None or process.poll() is not None:
            return
        if self._session_id and not self._cancel_sent:
            try:
                self._send({"jsonrpc": "2.0", "method": "session/cancel", "params": {"sessionId": self._session_id}})
                self._cancel_sent = True
            except (OSError, RuntimeError):
                pass

    def _close_process(self, run_id: str) -> tuple[int | None, bool]:
        process = self._process
        if process is None:
            self._cleanup_runtime_environment()
            return None, False
        forced = False
        try:
            if process.stdin is not None:
                process.stdin.close()
        except OSError as exc:
            self._stderr_lines.append(f"stdin_close_error:{type(exc).__name__}")
        try:
            process.wait(timeout=self._config.shutdown_grace_seconds)
        except subprocess.TimeoutExpired:
            self._terminate_process_tree(process, force=False)
            try:
                process.wait(timeout=self._config.shutdown_grace_seconds)
            except subprocess.TimeoutExpired:
                forced = True
                self._terminate_process_tree(process, force=True)
                try:
                    process.wait(timeout=self._config.shutdown_grace_seconds)
                except subprocess.TimeoutExpired:
                    self._stderr_lines.append("process_tree_force_wait_timeout")
                    try:
                        process.kill()
                    except OSError as exc:
                        self._stderr_lines.append(f"direct_kill_error:{type(exc).__name__}")
                    try:
                        process.wait(timeout=self._config.shutdown_grace_seconds)
                    except subprocess.TimeoutExpired:
                        self._stderr_lines.append("direct_kill_wait_timeout")
        for thread in self._reader_threads:
            thread.join(timeout=self._config.shutdown_grace_seconds)
        for stream_name, stream in (("stdout", process.stdout), ("stderr", process.stderr)):
            if stream is None:
                continue
            try:
                stream.close()
            except OSError as exc:
                self._stderr_lines.append(f"{stream_name}_close_error:{type(exc).__name__}")
        self._emit(
            run_id,
            CliEventType.PROCESS_EXITED,
            {
                "exit_code": process.returncode,
                "forced_kill": forced,
                "process_group_isolated": self._process_group_isolated,
                "process_tree_cleanup_attempted": self._process_tree_cleanup_attempted,
            },
        )
        self._process = None
        self._cleanup_runtime_environment()
        return process.returncode, forced


    def _terminate_process_tree(self, process: subprocess.Popen[str], *, force: bool) -> None:
        """Terminate the isolated process tree without invoking a command shell."""

        self._process_tree_cleanup_attempted = True
        if process.poll() is not None:
            return
        try:
            if self._process_group_isolated and os.name != "nt":
                process_group = os.getpgid(process.pid)
                os.killpg(process_group, signal.SIGKILL if force else signal.SIGTERM)
                return
            if self._process_group_isolated and os.name == "nt":
                if not force:
                    ctrl_break = getattr(signal, "CTRL_BREAK_EVENT", None)
                    if ctrl_break is not None:
                        process.send_signal(ctrl_break)
                        return
                    process.terminate()
                    return
                subprocess.run(
                    ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=max(1.0, self._config.shutdown_grace_seconds),
                    check=False,
                    shell=False,
                )
                return
            if force:
                process.kill()
            else:
                process.terminate()
        except (OSError, subprocess.SubprocessError) as exc:
            self._stderr_lines.append(
                f"process_tree_cleanup_error:{type(exc).__name__}:force={str(force).lower()}"
            )
            try:
                if force:
                    process.kill()
                else:
                    process.terminate()
            except OSError as fallback_exc:
                self._stderr_lines.append(
                    f"direct_process_cleanup_error:{type(fallback_exc).__name__}:force={str(force).lower()}"
                )

    def _cleanup_runtime_environment(self) -> None:
        runtime_environment = self._runtime_environment
        self._runtime_environment = None
        if runtime_environment is None:
            return
        try:
            runtime_environment.cleanup()
        except OSError as exc:
            self._stderr_lines.append(f"runtime_env_cleanup_error:{type(exc).__name__}")

    def _safe_payload(self, value: Any) -> Any:
        if isinstance(value, dict):
            output: dict[str, Any] = {}
            for key, item in value.items():
                upper = str(key).upper()
                if any(fragment in upper for fragment in _SECRET_NAME_FRAGMENTS):
                    output[str(key)] = "<redacted>"
                elif str(key).lower() in {"auth", "authorization", "cookie"}:
                    output[str(key)] = "<redacted>"
                else:
                    output[str(key)] = self._safe_payload(item)
            return output
        if isinstance(value, list):
            return [self._safe_payload(item) for item in value]
        if isinstance(value, str):
            return value[:16000]
        return value

    def _safe_error(self, message: dict[str, Any]) -> str:
        return json.dumps(self._safe_payload(message.get("error") or message), ensure_ascii=False)[:2000]


def build_sanitized_sidecar_env(
    extra_env: dict[str, str] | None = None,
    *,
    runtime_root: str | Path | None = None,
) -> dict[str, str]:
    """Build a minimal provider-neutral environment for a sidecar process.

    A dedicated runtime root keeps interpreter and OS cache writes outside the
    authorized project workspace. Provider credentials are never inherited.
    """

    env = {name: value for name, value in os.environ.items() if name.upper() in _SAFE_ENV_NAMES}

    system_root = env.get("SYSTEMROOT") or env.get("WINDIR")
    if system_root:
        env.setdefault("SYSTEMROOT", system_root)
        env.setdefault("WINDIR", system_root)
        drive = os.path.splitdrive(system_root)[0]
        if drive:
            env.setdefault("SYSTEMDRIVE", drive)

    if runtime_root is not None:
        root = Path(runtime_root).resolve()
        directories = {
            "HOME": root / "home",
            "USERPROFILE": root / "home",
            "APPDATA": root / "appdata" / "roaming",
            "LOCALAPPDATA": root / "appdata" / "local",
            "PROGRAMDATA": root / "programdata",
            "TEMP": root / "temp",
            "TMP": root / "temp",
            "TMPDIR": root / "temp",
            "XDG_CACHE_HOME": root / "xdg" / "cache",
            "XDG_CONFIG_HOME": root / "xdg" / "config",
            "XDG_DATA_HOME": root / "xdg" / "data",
        }
        for name, directory in directories.items():
            directory.mkdir(parents=True, exist_ok=True)
            env[name] = str(directory)

    env.update(extra_env or {})
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONNOUSERSITE"] = "1"
    env["PTA_CLI_PARENT"] = "private-ai-terminal"
    return env

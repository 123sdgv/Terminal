"""Interactive terminal application over the backend-owned CLI contracts."""

from __future__ import annotations

import io
import os
from pathlib import Path
import sys
import time
from typing import Any, TextIO

from private_ai_terminal.tui.client import TuiApiError, TuiBackendClient
from private_ai_terminal.tui.input import HELP_TEXT, TuiCommand, parse_command
from private_ai_terminal.tui.render import TerminalRenderer, safe_text
from private_ai_terminal.tui.state import TuiState

_TERMINAL_TASK_STATUSES = {"completed", "cancelled", "failed", "rejected"}
_MAX_PATCH_BYTES = 1_048_576


class TuiApplication:
    """Own the terminal loop while leaving all authority in the backend."""

    def __init__(
        self,
        client: TuiBackendClient,
        *,
        input_stream: TextIO | None = None,
        output_stream: TextIO | None = None,
        renderer: TerminalRenderer | None = None,
        sleep_fn=time.sleep,
    ) -> None:
        self.client = client
        self.input_stream = input_stream or sys.stdin
        self.output_stream = output_stream or sys.stdout
        encoding = str(getattr(self.output_stream, "encoding", "") or "").lower()
        unicode_symbols = "utf" in encoding or isinstance(self.output_stream, io.StringIO)
        color = bool(getattr(self.output_stream, "isatty", lambda: False)()) and "NO_COLOR" not in os.environ
        self.renderer = renderer or TerminalRenderer(color=color, unicode_symbols=unicode_symbols)
        self.sleep_fn = sleep_fn
        self.state = TuiState(base_url=client.base_url)
        self._clear_requested = True

    def bootstrap(self) -> bool:
        self.state.clear_feedback()
        try:
            self.state.context = self.client.bootstrap()
            self.state.connected = True
            self.state.doctor = self.client.doctor()
            self.state.notice = "Trusted local session established; cookie value remains outside TUI state."
            return True
        except (TuiApiError, ValueError) as exc:
            self._capture_error(exc)
            return False

    def run(self) -> int:
        self.bootstrap()
        try:
            while not self.state.should_exit:
                self._render()
                try:
                    line = self._read_line("pta> ")
                    self.execute_line(line)
                except (EOFError, KeyboardInterrupt):
                    self.state.notice = "Exit requested; active Runtime shutdown will be requested."
                    self.state.should_exit = True
        finally:
            self._shutdown_active_session()
            self._render(final=True)
        return 0 if self.state.error is None else 1

    def execute_line(self, line: str) -> None:
        self.state.clear_feedback()
        try:
            command = parse_command(line)
            self.execute(command)
        except (TuiApiError, ValueError, OSError) as exc:
            self._capture_error(exc)

    def execute(self, command: TuiCommand) -> None:
        handlers = {
            "help": self._help,
            "quit": self._quit,
            "clear": self._clear,
            "connect": self._connect,
            "status": self._status,
            "doctor": self._doctor,
            "readiness": self._readiness,
            "scope": self._scope,
            "conversations": self._conversations,
            "models": self._models,
            "sessions": self._sessions,
            "tasks": self._tasks,
            "conversation": self._conversation,
            "model": self._model,
            "turn": self._turn,
            "project": self._project,
            "workspace": self._workspace,
            "runtime": self._runtime,
            "describe": self._describe,
            "list": self._list_workspace,
            "read": self._read_file,
            "patch": self._patch,
            "long-running": self._long_running,
            "task": self._task,
            "events": self._events,
            "watch": self._watch,
            "confirm": self._confirm,
            "reject": self._reject,
            "cancel": self._cancel,
            "grant-result": self._grant_result,
            "revoke-result": self._revoke_result,
            "change": self._change,
            "review": self._review,
            "reject-change": self._reject_change,
            "apply-change": self._apply_change,
            "end": self._end,
        }
        handler = handlers[command.name]
        handler(command.args)

    def _help(self, args: tuple[str, ...]) -> None:
        self._require_count(args, 0, "help")
        self.state.show_help = not self.state.show_help
        self.state.notice = "Help opened." if self.state.show_help else "Help closed."

    def _quit(self, args: tuple[str, ...]) -> None:
        self._require_count(args, 0, "quit")
        self.state.should_exit = True
        self.state.notice = "Safe exit requested."

    def _clear(self, args: tuple[str, ...]) -> None:
        self._require_count(args, 0, "clear")
        self.state.show_help = False
        self._clear_requested = True
        self.state.notice = "Screen cleared."

    def _connect(self, args: tuple[str, ...]) -> None:
        if len(args) > 1:
            raise ValueError("Usage: connect [url]")
        if args and args[0].rstrip("/") != self.client.base_url:
            raise ValueError("Changing the backend URL requires restarting the TUI with --base-url.")
        self.bootstrap()

    def _status(self, args: tuple[str, ...]) -> None:
        self._require_count(args, 0, "status")
        if self.state.connected:
            self.state.context = self.client.get_context()
        self.state.notice = "Status refreshed."

    def _doctor(self, args: tuple[str, ...]) -> None:
        active = False
        remaining: list[str] = []
        for item in args:
            if item == "--active":
                active = True
            else:
                remaining.append(item)
        if len(remaining) > 1:
            raise ValueError("Usage: doctor [workspace] [--active]")
        workspace = remaining[0] if remaining else self.state.selection.workspace_root or None
        self.state.doctor = self.client.doctor(workspace, active=active)
        status = (self.state.doctor.get("cli_doctor") or {}).get("status") or "unknown"
        self.state.notice = f"Doctor completed with status {status}; it is not an authority grant."

    def _readiness(self, args: tuple[str, ...]) -> None:
        if len(args) > 1:
            raise ValueError("Usage: readiness [workspace]")
        workspace = args[0] if args else self.state.selection.workspace_root
        if not workspace:
            raise ValueError("Select a workspace before requesting readiness.")
        self.state.readiness = self.client.readiness(workspace)
        report = self.state.readiness.get("cli_runtime_readiness") or {}
        self.state.notice = (
            f"Readiness {report.get('status', 'unknown')} persisted as {report.get('id', 'unavailable')}; "
            "it grants no authority."
        )

    def _scope(self, args: tuple[str, ...]) -> None:
        self._require_count(args, 1, "scope root|SPACE_ID")
        if args[0].lower() == "root":
            self.state.context = self.client.return_to_root()
        else:
            self.state.context = self.client.switch_scope(args[0])
        self.state.notice = f"Active scope is now {self.state.scope_type} / {self.state.active_space_id}."

    def _conversations(self, args: tuple[str, ...]) -> None:
        self._require_count(args, 0, "conversations")
        self.state.conversations = self.client.list_conversations()
        self.state.events = [
            {
                "sequence": index,
                "event_name": "conversation",
                "status": item.get("status") or "active",
                "payload": {
                    "message": f"{item.get('id')}  {item.get('title') or '(untitled)'}  space={item.get('space_id')}"
                },
            }
            for index, item in enumerate(self.state.conversations, start=1)
        ]
        self.state.notice = f"Loaded {len(self.state.conversations)} visible conversations."

    def _models(self, args: tuple[str, ...]) -> None:
        self._require_count(args, 0, "models")
        self.state.models = self.client.list_models()
        self.state.events = [
            {
                "sequence": index,
                "event_name": "model_instance",
                "status": "enabled" if item.get("enabled", True) else "disabled",
                "payload": {
                    "message": f"{item.get('id')}  {item.get('user_display_name') or item.get('upstream_model_id')}"
                },
            }
            for index, item in enumerate(self.state.models, start=1)
        ]
        self.state.notice = f"Loaded {len(self.state.models)} model instances."

    def _sessions(self, args: tuple[str, ...]) -> None:
        self._require_count(args, 0, "sessions")
        self.state.sessions = self.client.list_sessions()
        self.state.events = [
            {
                "sequence": index,
                "event_name": "cli_session",
                "status": item.get("status") or "unknown",
                "payload": {"message": f"{item.get('id')}  {item.get('workspace_root')}"},
            }
            for index, item in enumerate(self.state.sessions, start=1)
        ]
        self.state.notice = f"Loaded {len(self.state.sessions)} durable sessions."

    def _tasks(self, args: tuple[str, ...]) -> None:
        self._require_count(args, 0, "tasks")
        self.state.tasks = self.client.list_tasks()
        self.state.events = [
            {
                "sequence": index,
                "event_name": "orchestrator_task",
                "status": item.get("status") or "unknown",
                "payload": {"message": f"{item.get('id')}  {item.get('action')}"},
            }
            for index, item in enumerate(self.state.tasks, start=1)
        ]
        self.state.notice = f"Loaded {len(self.state.tasks)} durable tasks."

    def _conversation(self, args: tuple[str, ...]) -> None:
        self._require_count(args, 1, "conversation ID")
        self.state.selection.conversation_id = args[0]
        self.state.notice = f"Conversation selected: {args[0]}"

    def _model(self, args: tuple[str, ...]) -> None:
        self._require_count(args, 1, "model ID")
        self.state.selection.model_instance_id = args[0]
        self.state.notice = f"Model selected: {args[0]}"

    def _turn(self, args: tuple[str, ...]) -> None:
        self._require_count(args, 1, "turn ID|none")
        self.state.selection.turn_id = "" if args[0].lower() == "none" else args[0]
        self.state.notice = f"Turn selected: {self.state.selection.turn_id or 'none'}"

    def _project(self, args: tuple[str, ...]) -> None:
        self._require_count(args, 1, "project ID|none")
        self.state.selection.project_id = "" if args[0].lower() == "none" else args[0]
        self.state.notice = f"Project selected: {self.state.selection.project_id or 'none'}"

    def _workspace(self, args: tuple[str, ...]) -> None:
        self._require_count(args, 1, "workspace PATH")
        self.state.selection.workspace_root = str(Path(args[0]).expanduser())
        self.state.notice = "Workspace selected. The backend will resolve and validate the path."

    def _runtime(self, args: tuple[str, ...]) -> None:
        self._require_count(args, 1, "runtime fake|acp_sidecar")
        if args[0] not in {"fake", "acp_sidecar"}:
            raise ValueError("Runtime must be fake or acp_sidecar.")
        self.state.selection.runtime_kind = args[0]
        self.state.notice = f"Runtime selected: {args[0]}"

    def _describe(self, args: tuple[str, ...]) -> None:
        summary = " ".join(args).strip() or "Describe the controlled terminal runtime."
        self._create_action("describe", summary)

    def _list_workspace(self, args: tuple[str, ...]) -> None:
        if len(args) > 1:
            raise ValueError("Usage: list [MAX_ENTRIES]")
        max_entries = int(args[0]) if args else 200
        if not 1 <= max_entries <= 5000:
            raise ValueError("MAX_ENTRIES must be between 1 and 5000.")
        self._create_action(
            "list_workspace",
            "List the authorized workspace.",
            max_entries=max_entries,
        )

    def _read_file(self, args: tuple[str, ...]) -> None:
        self._require_count(args, 1, "read RELATIVE_PATH")
        self._create_action(
            "read_file",
            f"Read the authorized relative path {args[0]}.",
            relative_path=args[0],
            max_bytes=1_048_576,
        )

    def _patch(self, args: tuple[str, ...]) -> None:
        self._require_count(args, 2, "patch RELATIVE_PATH FILE")
        diff_path = Path(args[1]).expanduser().resolve()
        if not diff_path.is_file():
            raise ValueError("The unified diff file does not exist.")
        if diff_path.stat().st_size > _MAX_PATCH_BYTES:
            raise ValueError("The unified diff exceeds the 1 MiB TUI safety limit.")
        unified_diff = diff_path.read_text(encoding="utf-8")
        self._create_action(
            "propose_patch",
            f"Propose a reviewed patch for {args[0]}.",
            relative_path=args[0],
            unified_diff=unified_diff,
        )

    def _long_running(self, args: tuple[str, ...]) -> None:
        summary = " ".join(args).strip() or "Start a cancellable long-running controlled action."
        self._create_action("long_running", summary)

    def _task(self, args: tuple[str, ...]) -> None:
        self._require_count(args, 1, "task ID")
        bundle = self.client.get_task(args[0])
        self.state.absorb_task_bundle(bundle)
        self._hydrate_active_records()
        self.state.notice = f"Task selected: {args[0]}"

    def _events(self, args: tuple[str, ...]) -> None:
        self._require_count(args, 0, "events")
        self._refresh_active_run()
        self.state.notice = f"Loaded {len(self.state.events)} ordered events."

    def _watch(self, args: tuple[str, ...]) -> None:
        if len(args) > 1:
            raise ValueError("Usage: watch [SECONDS]")
        duration = float(args[0]) if args else 5.0
        if not 0.1 <= duration <= 60.0:
            raise ValueError("Watch duration must be between 0.1 and 60 seconds.")
        if not self.state.active_run:
            raise ValueError("No active run is selected.")
        deadline = time.monotonic() + duration
        while time.monotonic() < deadline:
            self._refresh_active_run()
            if self.state.run_is_terminal or self.state.run_status == "awaiting_confirmation":
                break
            self.sleep_fn(min(0.25, max(0.0, deadline - time.monotonic())))
        self.state.notice = f"Watch ended with run status {self.state.run_status}."

    def _confirm(self, args: tuple[str, ...]) -> None:
        self._require_count(args, 0, "confirm")
        task_id = self._active_task_id()
        self.state.absorb_task_bundle(self.client.confirm_task(task_id))
        self._hydrate_active_records()
        self.state.notice = "Task confirmation submitted."

    def _reject(self, args: tuple[str, ...]) -> None:
        self._require_count(args, 0, "reject")
        task_id = self._active_task_id()
        self.state.absorb_task_bundle(self.client.reject_task(task_id))
        self._hydrate_active_records()
        self.state.notice = "Task rejected."

    def _cancel(self, args: tuple[str, ...]) -> None:
        self._require_count(args, 0, "cancel")
        if self.state.active_task and self.state.active_task.get("id"):
            bundle = self.client.cancel_task(str(self.state.active_task["id"]))
            self.state.absorb_task_bundle(bundle)
        elif self.state.active_run and self.state.active_run.get("id"):
            self.state.absorb_run_bundle(self.client.cancel_run(str(self.state.active_run["id"])))
        else:
            raise ValueError("No active task or run is selected.")
        self._hydrate_active_records()
        self.state.notice = "Cancellation requested; process cleanup remains backend-owned."

    def _grant_result(self, args: tuple[str, ...]) -> None:
        self._require_count(args, 0, "grant-result")
        task_id = self._active_task_id()
        bundle = self.client.grant_result_context(task_id)
        task = bundle.get("cli_orchestrator_task")
        if isinstance(task, dict):
            self.state.active_task = dict(task)
        self.state.notice = "Trusted CLI result explicitly granted to context by the backend."

    def _revoke_result(self, args: tuple[str, ...]) -> None:
        self._require_count(args, 0, "revoke-result")
        task_id = self._active_task_id()
        bundle = self.client.revoke_result_context(task_id)
        task = bundle.get("cli_orchestrator_task")
        if isinstance(task, dict):
            self.state.active_task = dict(task)
        self.state.notice = "CLI result-context grant revoked by the backend."

    def _change(self, args: tuple[str, ...]) -> None:
        self._require_count(args, 0, "change")
        change_id = self._active_change_set_id()
        self._absorb_change_bundle(self.client.get_change_set(change_id))
        self.state.notice = "Change Set refreshed."

    def _review(self, args: tuple[str, ...]) -> None:
        self._require_count(args, 1, "review FILE_ID[,FILE_ID]")
        file_ids = [item.strip() for item in args[0].split(",") if item.strip()]
        if not file_ids:
            raise ValueError("At least one Change Set file ID is required.")
        change_id = self._active_change_set_id()
        self._absorb_change_bundle(self.client.review_change_set(change_id, file_ids))
        self.state.notice = "Selected Change Set files reviewed; Pending Change remains authoritative."

    def _reject_change(self, args: tuple[str, ...]) -> None:
        change_id = self._active_change_set_id()
        reason = " ".join(args).strip()
        self._absorb_change_bundle(self.client.reject_change_set(change_id, reason))
        self.state.notice = "Change Set rejected."

    def _apply_change(self, args: tuple[str, ...]) -> None:
        self._require_count(args, 0, "apply-change")
        change_id = self._active_change_set_id()
        self.client.apply_change_set(change_id)
        self._absorb_change_bundle(self.client.get_change_set(change_id))
        self.state.notice = "Change Set apply request completed through the backend transaction boundary."

    def _end(self, args: tuple[str, ...]) -> None:
        self._require_count(args, 0, "end")
        session_id = self._active_session_id()
        bundle = self.client.end_session(session_id)
        session = bundle.get("cli_session")
        if isinstance(session, dict):
            self.state.active_session = dict(session)
        self.state.notice = "CLI session ended and Runtime shutdown requested."

    def _create_action(self, action: str, summary: str, **action_fields: Any) -> None:
        selection = self.state.selection
        if not selection.conversation_id:
            raise ValueError("Select a conversation before starting a controlled action.")
        if not selection.model_instance_id:
            raise ValueError("Select a model instance before starting a controlled action.")
        scope_type = self.state.scope_type
        payload: dict[str, Any] = {
            "conversation_id": selection.conversation_id,
            "model_instance_id": selection.model_instance_id,
            "task_summary": summary,
            "action": action,
            "runtime_kind": selection.runtime_kind,
            "requested_sources": ["system_identity", "messages"],
            "required_sources": ["system_identity", "messages"],
            **action_fields,
        }
        if selection.workspace_root:
            payload["workspace_root"] = selection.workspace_root
        if scope_type == "root_chat":
            if not selection.workspace_root:
                raise ValueError("Root scope requires an explicitly selected workspace.")
            payload["user_confirmed_workspace"] = True
        if selection.turn_id:
            payload["turn_id"] = selection.turn_id
        if selection.project_id:
            payload["project_id"] = selection.project_id
        bundle = self.client.create_task(payload)
        self.state.absorb_task_bundle(bundle)
        self._hydrate_active_records()
        manifest = self.state.manifest
        if not manifest.get("manifest_sha256") or not manifest.get("tui_contract"):
            raise TuiApiError(
                "PTA-TUI-MANIFEST-1001",
                "The backend did not return a backend-owned TUI manifest.",
                409,
            )
        self.state.notice = (
            f"Structured action {action} created under profile {self.state.profile}; "
            "manifest and Reflection grant no authority."
        )

    def _hydrate_active_records(self) -> None:
        task = self.state.active_task or {}
        session_id = task.get("cli_session_id")
        run_id = task.get("cli_run_id")
        if session_id:
            session_bundle = self.client.get_session(str(session_id))
            session = session_bundle.get("cli_session")
            if isinstance(session, dict):
                self.state.active_session = dict(session)
        if run_id:
            self.state.absorb_run_bundle(self.client.get_run(str(run_id)))

    def _refresh_active_run(self) -> None:
        if not self.state.active_run or not self.state.active_run.get("id"):
            task = self.state.active_task or {}
            run_id = task.get("cli_run_id")
            if not run_id:
                raise ValueError("No active run is selected.")
        else:
            run_id = self.state.active_run["id"]
        self.state.absorb_run_bundle(self.client.get_run(str(run_id)))

    def _absorb_change_bundle(self, bundle: dict[str, Any]) -> None:
        change_set = bundle.get("cli_change_set") or bundle.get("change_set")
        if isinstance(change_set, dict):
            self.state.active_change_set = dict(change_set)
        files = bundle.get("cli_change_files") or bundle.get("change_files")
        if isinstance(files, list):
            self.state.change_files = [dict(item) for item in files if isinstance(item, dict)]

    def _active_task_id(self) -> str:
        if not self.state.active_task or not self.state.active_task.get("id"):
            raise ValueError("No active orchestrator task is selected.")
        return str(self.state.active_task["id"])

    def _active_session_id(self) -> str:
        if self.state.active_session and self.state.active_session.get("id"):
            return str(self.state.active_session["id"])
        if self.state.active_task and self.state.active_task.get("cli_session_id"):
            return str(self.state.active_task["cli_session_id"])
        raise ValueError("No active CLI session is selected.")

    def _active_change_set_id(self) -> str:
        if not self.state.active_change_set or not self.state.active_change_set.get("id"):
            raise ValueError("No active Change Set is selected.")
        return str(self.state.active_change_set["id"])

    def _shutdown_active_session(self) -> None:
        try:
            session_id = self._active_session_id()
        except ValueError:
            return
        status = str((self.state.active_session or {}).get("status") or "")
        if status not in {"ended", "failed"}:
            try:
                self.client.end_session(session_id)
                self.state.notice = "Exit shutdown request completed."
            except TuiApiError as exc:
                self._capture_error(exc)

    def _capture_error(self, exc: Exception) -> None:
        if isinstance(exc, TuiApiError):
            self.state.set_error(
                code=exc.code,
                message=safe_text(exc.message),
                request_id=exc.request_id,
                recovery=exc.recovery,
            )
        else:
            self.state.set_error(
                code="PTA-TUI-INPUT-0400",
                message=safe_text(str(exc)),
                recovery={
                    "recoverable": True,
                    "retry_allowed": True,
                    "recommended_action": "Correct the structured command and retry.",
                    "authority_grant": False,
                },
            )

    def _render(self, *, final: bool = False) -> None:
        prefix = self.renderer.clear_sequence if self._clear_requested else "\x1b[H"
        self._clear_requested = False
        screen = self.renderer.render(self.state)
        self._write_output(prefix + screen + "\n")
        if final:
            self._write_output("TUI session closed.\n")
        self.output_stream.flush()

    def _write_output(self, text: str) -> None:
        try:
            self.output_stream.write(text)
        except UnicodeEncodeError:
            encoding = str(getattr(self.output_stream, "encoding", "") or "ascii")
            degraded = text.encode(encoding, errors="replace").decode(encoding)
            self.output_stream.write(degraded)

    def _read_line(self, prompt: str) -> str:
        self._write_output(prompt)
        self.output_stream.flush()
        line = self.input_stream.readline()
        if line == "":
            raise EOFError
        return line.rstrip("\r\n")

    @staticmethod
    def _require_count(args: tuple[str, ...], count: int, usage: str) -> None:
        if len(args) != count:
            raise ValueError(f"Usage: {usage}")

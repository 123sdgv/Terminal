"""State model for the terminal interface."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

_TERMINAL_RUN_STATUSES = {"completed", "cancelled", "failed", "rejected"}


@dataclass(slots=True)
class TuiSelection:
    """User-selected identifiers used to build structured backend actions."""

    workspace_root: str = ""
    conversation_id: str = ""
    model_instance_id: str = ""
    turn_id: str = ""
    project_id: str = ""
    runtime_kind: str = "acp_sidecar"


@dataclass(slots=True)
class TuiState:
    """All displayable TUI state; cookie values never enter this object."""

    base_url: str
    connected: bool = False
    context: dict[str, Any] = field(default_factory=dict)
    doctor: dict[str, Any] = field(default_factory=dict)
    readiness: dict[str, Any] = field(default_factory=dict)
    selection: TuiSelection = field(default_factory=TuiSelection)
    conversations: list[dict[str, Any]] = field(default_factory=list)
    models: list[dict[str, Any]] = field(default_factory=list)
    sessions: list[dict[str, Any]] = field(default_factory=list)
    tasks: list[dict[str, Any]] = field(default_factory=list)
    active_task: dict[str, Any] | None = None
    active_session: dict[str, Any] | None = None
    active_run: dict[str, Any] | None = None
    active_change_set: dict[str, Any] | None = None
    change_files: list[dict[str, Any]] = field(default_factory=list)
    events: list[dict[str, Any]] = field(default_factory=list)
    reflection_preflight: dict[str, Any] = field(default_factory=dict)
    notice: str = ""
    error: dict[str, Any] | None = None
    show_help: bool = False
    should_exit: bool = False

    @property
    def request_context(self) -> dict[str, Any]:
        value = self.context.get("request_context")
        return dict(value) if isinstance(value, dict) else {}

    @property
    def scope_type(self) -> str:
        return str(self.request_context.get("scope_type") or "unknown")

    @property
    def active_space_id(self) -> str:
        return str(self.request_context.get("active_space_id") or "unavailable")

    @property
    def manifest(self) -> dict[str, Any]:
        if not self.active_session:
            return {}
        value = self.active_session.get("capability_manifest")
        return dict(value) if isinstance(value, dict) else {}

    @property
    def manifest_hash(self) -> str:
        return str(self.manifest.get("manifest_sha256") or "unavailable")

    @property
    def tui_contract(self) -> dict[str, Any]:
        value = self.manifest.get("tui_contract")
        return dict(value) if isinstance(value, dict) else {}

    @property
    def profile(self) -> str:
        return str(self.tui_contract.get("profile") or "legacy_cli")

    @property
    def run_status(self) -> str:
        if not self.active_run:
            return "idle"
        return str(self.active_run.get("status") or "unknown")

    @property
    def run_is_terminal(self) -> bool:
        return self.run_status in _TERMINAL_RUN_STATUSES

    def set_error(
        self,
        *,
        code: str,
        message: str,
        request_id: str = "unavailable",
        recovery: dict[str, Any] | None = None,
    ) -> None:
        self.error = {
            "code": code,
            "message": message,
            "request_id": request_id,
            "recovery": dict(recovery or {}),
        }
        self.notice = ""

    def clear_feedback(self) -> None:
        self.notice = ""
        self.error = None

    def absorb_task_bundle(self, bundle: dict[str, Any]) -> None:
        task = bundle.get("cli_orchestrator_task")
        if isinstance(task, dict):
            self.active_task = dict(task)
        runtime = bundle.get("cli_runtime")
        if isinstance(runtime, dict):
            run = runtime.get("cli_run")
            if isinstance(run, dict):
                self.active_run = dict(run)
            events = runtime.get("cli_events")
            if isinstance(events, list):
                self.events = [dict(item) for item in events if isinstance(item, dict)]
            change_set = runtime.get("cli_change_set")
            self.active_change_set = dict(change_set) if isinstance(change_set, dict) else None
            change_files = runtime.get("cli_change_files")
            if isinstance(change_files, list):
                self.change_files = [dict(item) for item in change_files if isinstance(item, dict)]
        preflight = bundle.get("reflection_preflight")
        if isinstance(preflight, dict):
            self.reflection_preflight = dict(preflight)

    def absorb_run_bundle(self, bundle: dict[str, Any]) -> None:
        run = bundle.get("cli_run")
        if isinstance(run, dict):
            self.active_run = dict(run)
        events = bundle.get("cli_events")
        if isinstance(events, list):
            self.events = [dict(item) for item in events if isinstance(item, dict)]
        change_set = bundle.get("cli_change_set")
        self.active_change_set = dict(change_set) if isinstance(change_set, dict) else None
        files = bundle.get("cli_change_files")
        if isinstance(files, list):
            self.change_files = [dict(item) for item in files if isinstance(item, dict)]

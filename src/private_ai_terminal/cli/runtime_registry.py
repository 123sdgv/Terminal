"""In-process runtime registry for active CLI sessions.

Durable facts live in SQLite. This registry only holds live subprocess or fake
runtime handles that cannot survive a backend restart.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.cli.acp_runtime import AcpSidecarRuntime
from private_ai_terminal.cli.acp_sidecar import AcpSidecarConfig
from private_ai_terminal.cli.fake_runtime import FakeCliRuntime
from private_ai_terminal.cli.policy import DefaultCliPermissionKernel
from private_ai_terminal.cli.wsl_bridge import build_wsl_engine_launch


class CliRuntimeRegistry:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._runtimes: dict[tuple[str, str], Any] = {}

    def get_or_create_fake(self, *, database_path: Path, session_id: str, workspace_root: str) -> FakeCliRuntime:
        key = (str(database_path.resolve()), session_id)
        with self._lock:
            runtime = self._runtimes.get(key)
            if runtime is None:
                runtime = FakeCliRuntime(DefaultCliPermissionKernel(workspace_root))
                self._runtimes[key] = runtime
            if not isinstance(runtime, FakeCliRuntime):
                raise RuntimeError("CLI session runtime kind changed while active.")
            return runtime

    def get_or_create_acp(
        self,
        *,
        settings: Settings,
        session_id: str,
        workspace_root: str,
    ) -> AcpSidecarRuntime:
        key = (str(settings.database_path.resolve()), session_id)
        with self._lock:
            runtime = self._runtimes.get(key)
            if runtime is None:
                plan = build_wsl_engine_launch(settings, workspace_root)
                runtime = AcpSidecarRuntime(
                    AcpSidecarConfig(
                        command=plan.command,
                        workspace_root=plan.host_workspace_root,
                        sidecar_workspace_root=plan.sidecar_workspace_root,
                        preferred_auth_method=settings.cli_sidecar_auth_method,
                        request_timeout_seconds=settings.cli_sidecar_timeout_seconds,
                        client_version=settings.app_version,
                    ),
                    DefaultCliPermissionKernel(plan.host_workspace_root),
                )
                self._runtimes[key] = runtime
            if not isinstance(runtime, AcpSidecarRuntime):
                raise RuntimeError("CLI session runtime kind changed while active.")
            return runtime

    def get(self, *, database_path: Path, session_id: str) -> Any | None:
        key = (str(database_path.resolve()), session_id)
        with self._lock:
            return self._runtimes.get(key)

    def drop(self, *, database_path: Path, session_id: str) -> None:
        key = (str(database_path.resolve()), session_id)
        with self._lock:
            runtime = self._runtimes.pop(key, None)
        shutdown = getattr(runtime, "shutdown", None)
        if callable(shutdown):
            shutdown()

    def count(self, *, database_path: Path | None = None) -> int:
        prefix = str(database_path.resolve()) if database_path is not None else None
        with self._lock:
            if prefix is None:
                return len(self._runtimes)
            return sum(1 for key in self._runtimes if key[0] == prefix)

    def session_ids(self, *, database_path: Path) -> set[str]:
        prefix = str(database_path.resolve())
        with self._lock:
            return {session_id for database_key, session_id in self._runtimes if database_key == prefix}

    def shutdown_all(self, *, database_path: Path | None = None) -> dict[str, int]:
        prefix = str(database_path.resolve()) if database_path is not None else None
        with self._lock:
            selected = [
                (key, runtime)
                for key, runtime in self._runtimes.items()
                if prefix is None or key[0] == prefix
            ]
            for key, _ in selected:
                self._runtimes.pop(key, None)
        attempted = 0
        failed = 0
        for _, runtime in selected:
            attempted += 1
            shutdown = getattr(runtime, "shutdown", None)
            if not callable(shutdown):
                continue
            try:
                shutdown()
            except Exception:
                failed += 1
        return {"attempted": attempted, "failed": failed, "remaining": self.count(database_path=database_path)}


GLOBAL_CLI_RUNTIME_REGISTRY = CliRuntimeRegistry()

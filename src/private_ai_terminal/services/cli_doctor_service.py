"""Product-level diagnostics for the controlled CLI runtime."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.cli.runtime_registry import GLOBAL_CLI_RUNTIME_REGISTRY
from private_ai_terminal.db.common import utc_now
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.services.cli_runtime_readiness_service import CliRuntimeReadinessService
from private_ai_terminal.services.database_service import DatabaseService


def _collect_pages(fetch: Callable[[int], list[dict[str, Any]]]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    offset = 0
    while True:
        page = fetch(offset)
        items.extend(page)
        if len(page) < 500:
            return items
        offset += len(page)


class CliDoctorService:
    """Build a read-only, non-authoritative CLI health report."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def inspect(self, *, workspace_root: str | None = None) -> dict[str, Any]:
        checks: list[dict[str, Any]] = []
        database = DatabaseService(self._settings).status()
        sidecar_selected = self._settings.cli_runtime_kind == "acp_sidecar"
        explicit_command = bool(self._settings.cli_sidecar_command.strip())
        managed_wsl_required = sidecar_selected and not explicit_command

        self._check(
            checks,
            "database.latest",
            bool(database.get("database_exists") and database.get("is_latest")),
            "Database schema is current." if database.get("is_latest") else "Database is missing or not current.",
            "Run the approved database status or upgrade gate before starting the production CLI.",
        )

        project_root = Path(__file__).resolve().parents[3]
        project_python = project_root / ".venv" / "Scripts" / "python.exe"
        launcher = project_root / "start_backend.ps1"
        self._check(
            checks,
            "launcher.project_python",
            project_python.is_file(),
            "The project virtual-environment Python executable is present."
            if project_python.is_file()
            else "The project virtual-environment Python executable is missing.",
            "Restore the sealed project .venv before using the Windows launcher.",
        )
        launcher_contract_ok = False
        if launcher.is_file():
            try:
                source = launcher.read_text(encoding="utf-8-sig")
                launcher_contract_ok = (
                    ".venv\\Scripts\\python.exe" in source
                    and "private_ai_terminal.cli.launcher" in source
                    and "py -3" not in source
                    and "--reload" not in source
                )
            except OSError:
                launcher_contract_ok = False
        self._check(
            checks,
            "launcher.windows_contract",
            launcher_contract_ok,
            "The Windows launcher uses the project interpreter and delegates mode selection."
            if launcher_contract_ok
            else "The Windows launcher contract is missing or unsafe.",
            "Restore the sealed ASCII-only start_backend.ps1 launcher.",
        )

        production_opt_in = not self._settings.is_production or self._settings.cli_sidecar_production_enabled
        self._check(
            checks,
            "production.sidecar_opt_in",
            production_opt_in,
            "Production Sidecar activation is explicitly allowed."
            if production_opt_in
            else "Production Sidecar activation is disabled.",
            "Enable the production Sidecar only after a passing readiness attestation.",
        )
        real_sidecar_allowed = not sidecar_selected or self._settings.cli_allow_real_sidecar
        self._check(
            checks,
            "runtime.real_sidecar_opt_in",
            real_sidecar_allowed,
            "The selected runtime kind is allowed."
            if real_sidecar_allowed
            else "The real Sidecar runtime is not allowed.",
            "Set the explicit real-Sidecar opt-in only after doctor and readiness checks pass.",
        )

        wsl_configured = bool(
            self._settings.cli_wsl_distribution.strip()
            and self._settings.cli_wsl_user.strip()
            and self._settings.cli_wsl_engine_path.strip()
        )
        self._check(
            checks,
            "wsl.configuration",
            not managed_wsl_required or wsl_configured,
            "Managed WSL launch configuration is present."
            if wsl_configured
            else "Managed WSL launch configuration is incomplete.",
            "Configure the managed WSL distribution, user, and engine path.",
            mandatory=managed_wsl_required,
        )
        expected_hashes = bool(
            self._settings.cli_grok_expected_source_rev
            and self._settings.cli_grok_expected_binary_sha256
        )
        self._check(
            checks,
            "grok.expected_hashes",
            not managed_wsl_required or expected_hashes,
            "Expected source revision and binary SHA256 are configured."
            if expected_hashes
            else "Expected source revision or binary SHA256 is missing.",
            "Restore the sealed Grok source revision and binary SHA256 values.",
            mandatory=managed_wsl_required,
        )

        active_sessions: list[dict[str, Any]] = []
        transient_runs: list[dict[str, Any]] = []
        if database.get("database_exists") and database.get("is_latest"):
            with SQLiteUnitOfWork(self._settings.database_path) as uow:
                assert uow.cli_sessions is not None
                assert uow.cli_runs is not None
                active_sessions = _collect_pages(
                    lambda offset: uow.cli_sessions.list(status="active", limit=500, offset=offset)
                )
                for status in ("created", "starting", "running", "awaiting_confirmation"):
                    transient_runs.extend(
                        _collect_pages(
                            lambda offset, status=status: uow.cli_runs.list(
                                status=status, limit=500, offset=offset
                            )
                        )
                    )
                uow.commit()
        durable_session_ids = {str(item["id"]) for item in active_sessions}
        live_session_ids = GLOBAL_CLI_RUNTIME_REGISTRY.session_ids(
            database_path=self._settings.database_path
        )
        orphaned_durable = durable_session_ids - live_session_ids
        unbound_live = live_session_ids - durable_session_ids
        durable_consistent = not orphaned_durable and not unbound_live
        self._check(
            checks,
            "runtime.durable_live_consistency",
            durable_consistent,
            "Durable CLI records exactly match live runtime handles."
            if durable_consistent
            else "Durable CLI records and live runtime handles are inconsistent.",
            "Restart the backend once to run fail-closed reconciliation, then create a new session.",
        )

        latest_readiness: dict[str, Any] | None = None
        if database.get("database_exists") and database.get("is_latest"):
            reports = CliRuntimeReadinessService(self._settings).list(limit=1, offset=0)
            if reports:
                latest_readiness = reports[0]
        readiness_exists = not sidecar_selected or latest_readiness is not None
        self._check(
            checks,
            "readiness.latest_report",
            readiness_exists,
            "A readiness report is available."
            if latest_readiness is not None
            else ("Readiness is not required for the fake runtime." if not sidecar_selected else "No readiness report is available."),
            "Run the persisted CLI readiness check for the selected workspace.",
            mandatory=sidecar_selected,
        )

        readiness_fresh = True
        readiness_ready = True
        readiness_matches = True
        if sidecar_selected and latest_readiness is not None:
            readiness_fresh = str(latest_readiness["expires_at"]) > utc_now()
            readiness_ready = bool(
                latest_readiness.get("status") == "ready"
                and latest_readiness.get("activation_allowed")
            )
            if workspace_root:
                resolved_workspace = str(Path(workspace_root).expanduser().resolve())
                readiness_matches = bool(
                    latest_readiness.get("workspace_root") == resolved_workspace
                    and latest_readiness.get("config_sha256")
                    == CliRuntimeReadinessService(self._settings).configuration_sha256(
                        resolved_workspace
                    )
                )
        self._check(
            checks,
            "readiness.fresh",
            readiness_fresh,
            "The latest readiness report is still fresh."
            if readiness_fresh
            else "The latest readiness report has expired.",
            "Create a new readiness attestation before production activation.",
            mandatory=sidecar_selected,
        )
        self._check(
            checks,
            "readiness.activation_allowed",
            readiness_ready,
            "The latest readiness report permits activation."
            if readiness_ready
            else "The latest readiness report does not permit activation.",
            "Review failed readiness checks and create a new passing attestation.",
            mandatory=sidecar_selected,
        )
        self._check(
            checks,
            "readiness.workspace_config_match",
            readiness_matches,
            "The latest report matches the requested workspace and current configuration."
            if readiness_matches
            else "The latest report does not match the requested workspace or configuration.",
            "Create a new readiness attestation for the exact workspace and current configuration.",
            mandatory=sidecar_selected and bool(workspace_root),
        )

        reflection_enabled = self._settings.cli_reflection_preflight_enabled
        self._check(
            checks,
            "reflection.preflight_enabled",
            reflection_enabled,
            "Approved-only Reflection preflight is enabled."
            if reflection_enabled
            else "Reflection preflight is disabled.",
            "Enable Reflection preflight before final production activation.",
            mandatory=self._settings.is_production,
        )

        mandatory_failures = [
            item for item in checks if item["mandatory"] and item["status"] == "fail"
        ]
        advisory_failures = [
            item for item in checks if not item["mandatory"] and item["status"] == "warn"
        ]
        status = "blocked" if mandatory_failures else ("degraded" if advisory_failures else "ready")
        readiness_summary = None
        if latest_readiness is not None:
            readiness_summary = {
                "id": latest_readiness.get("id"),
                "status": latest_readiness.get("status"),
                "activation_allowed": bool(latest_readiness.get("activation_allowed")),
                "created_at": latest_readiness.get("created_at"),
                "expires_at": latest_readiness.get("expires_at"),
                "config_sha256": latest_readiness.get("config_sha256"),
                "launch_plan_sha256": latest_readiness.get("launch_plan_sha256"),
            }
        return {
            "cli_doctor": {
                "contract": "v42-cli-doctor-v1",
                "status": status,
                "checks": checks,
                "database": database,
                "runtime_kind": self._settings.cli_runtime_kind,
                "live_runtime_handles": len(live_session_ids),
                "active_sessions": len(active_sessions),
                "transient_runs": len(transient_runs),
                "orphaned_active_sessions": len(orphaned_durable),
                "unbound_live_handles": len(unbound_live),
                "latest_readiness_report": readiness_summary,
                "workspace_requested": bool(workspace_root),
                "authority_grant": False,
                "formal_write_performed": False,
            }
        }

    @staticmethod
    def _check(
        checks: list[dict[str, Any]],
        check_id: str,
        passed: bool,
        message: str,
        recommended_action: str,
        *,
        mandatory: bool = True,
    ) -> None:
        checks.append(
            {
                "id": check_id,
                "status": "pass" if passed else ("fail" if mandatory else "warn"),
                "mandatory": mandatory,
                "message": message,
                "recommended_action": recommended_action,
                "authority_grant": False,
            }
        )

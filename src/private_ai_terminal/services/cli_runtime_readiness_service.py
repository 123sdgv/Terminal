"""V42 EXEC-01 production-readiness gate for the provider-neutral CLI sidecar."""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.cli.acp_sidecar import AcpSidecarClient, AcpSidecarConfig, build_sanitized_sidecar_env
from private_ai_terminal.cli.contracts import CliOrchestratorAction, CliOrchestratorRequest, CliRunRequest
from private_ai_terminal.cli.policy import DefaultCliPermissionKernel
from private_ai_terminal.cli.wsl_bridge import WslEngineLaunchPlan, build_wsl_engine_launch
from private_ai_terminal.db.common import utc_now
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.services.grok_build_runtime_service import GrokBuildRuntimeAttestationService

_SECRET_FRAGMENTS = ("TOKEN", "SECRET", "PASSWORD", "API_KEY", "PRIVATE_KEY", "CREDENTIAL")
_REQUIRED_WSL_GUARDS = {
    "PTA_ENGINE_PROVIDER_MODE=external_orchestrator",
    "PTA_ENGINE_DIRECT_MODEL_CALLS=0",
    "PTA_ENGINE_UPSTREAM_AUTH=0",
    "PTA_ENGINE_TELEMETRY=0",
    "PTA_ENGINE_AUTO_UPDATE=0",
    "PTA_ENGINE_CLOUD_SESSIONS=0",
}


def _readiness_recovery(
    recommended_action: str,
    *,
    retry_allowed: bool = True,
    doctor_check: str = "sidecar.readiness",
    next_endpoint: str = "/api/cli/doctor",
    next_method: str = "GET",
) -> dict[str, Any]:
    """Return a stable, non-authoritative recovery hint for public errors."""

    return {
        "recoverable": True,
        "retry_allowed": retry_allowed,
        "recommended_action": recommended_action,
        "doctor_check": doctor_check,
        "next_endpoint": next_endpoint,
        "next_method": next_method,
        "authority_grant": False,
    }


class CliRuntimeReadinessService:
    """Creates expiring, hash-bound attestations before production activation.

    A readiness report is not an authority grant. It only says that the configured
    launch path, environment boundary, protocol handshake and cleanup contract were
    observed under one exact configuration and workspace root.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def configuration_sha256(self, workspace_root: str | Path) -> str:
        root = str(Path(workspace_root).expanduser().resolve())
        payload = {
            "workspace_root": root,
            "app_version": self._settings.app_version,
            "stage": "V42-BE-GROK-01-R1",
            "app_env": self._settings.app_env,
            "runtime_kind": self._settings.cli_runtime_kind,
            "allow_real_sidecar": self._settings.cli_allow_real_sidecar,
            "production_enabled": self._settings.cli_sidecar_production_enabled,
            "allow_explicit_in_production": self._settings.cli_allow_explicit_sidecar_in_production,
            "sidecar_command_sha256": self._hash_text(self._settings.cli_sidecar_command.strip()),
            "auth_method": self._settings.cli_sidecar_auth_method,
            "request_timeout_seconds": self._settings.cli_sidecar_timeout_seconds,
            "wsl_distribution": self._settings.cli_wsl_distribution,
            "wsl_user": self._settings.cli_wsl_user,
            "wsl_engine_path": self._settings.cli_wsl_engine_path,
            "wsl_path_sha256": self._hash_text(self._settings.cli_wsl_path),
            "grok_expected_source_rev": self._settings.cli_grok_expected_source_rev,
            "grok_expected_binary_sha256": self._settings.cli_grok_expected_binary_sha256,
            "grok_attestation_timeout_seconds": self._settings.cli_grok_attestation_timeout_seconds,
        }
        return self._hash_json(payload)

    def evaluate(
        self,
        workspace_root: str | Path,
        *,
        execute_protocol_probe: bool = True,
        request_id: str | None = None,
        persist: bool = True,
    ) -> dict[str, Any]:
        root = Path(workspace_root).expanduser().resolve()
        checks: list[dict[str, Any]] = []

        def add(key: str, passed: bool, *, mandatory: bool = True, reason: str, detail: Any = None) -> None:
            item: dict[str, Any] = {
                "key": key,
                "passed": bool(passed),
                "mandatory": bool(mandatory),
                "reason_code": reason,
            }
            if detail is not None:
                item["detail"] = self._safe_detail(detail)
            checks.append(item)

        add(
            "workspace.exists",
            root.exists() and root.is_dir(),
            reason="workspace_ready" if root.exists() and root.is_dir() else "workspace_missing",
            detail={"workspace_root": str(root)},
        )
        add(
            "workspace.not_symlink",
            root.exists() and not root.is_symlink(),
            reason="workspace_direct" if root.exists() and not root.is_symlink() else "workspace_symlink_rejected",
        )

        plan: WslEngineLaunchPlan | None = None
        grok_attestation: dict[str, Any] | None = None
        try:
            plan = build_wsl_engine_launch(self._settings, root)
            add("launch.plan", True, reason="launch_plan_valid", detail=plan.to_public_dict())
        except (RuntimeError, ValueError) as exc:
            add("launch.plan", False, reason="launch_plan_invalid", detail={"error": str(exc)})

        if plan is None:
            launch_plan_sha256 = self._hash_text("invalid-launch-plan")
        else:
            launch_plan_sha256 = self._launch_plan_sha256(plan)
            if plan.transport == "explicit_command":
                explicit_allowed = not self._settings.is_production or self._settings.cli_allow_explicit_sidecar_in_production
                add(
                    "launch.explicit_command_policy",
                    explicit_allowed,
                    reason=(
                        "explicit_command_allowed_for_nonproduction"
                        if explicit_allowed and not self._settings.is_production
                        else "explicit_command_explicitly_allowed_in_production"
                        if explicit_allowed
                        else "explicit_command_blocked_in_production"
                    ),
                )
                executable = self._resolve_executable(plan.command[0])
                add(
                    "launch.executable",
                    executable is not None,
                    reason="executable_resolved" if executable else "executable_missing",
                    detail={"executable_name": Path(plan.command[0]).name},
                )
                source_files = self._command_source_files(plan.command)
                add(
                    "launch.command_sources",
                    bool(source_files),
                    mandatory=False,
                    reason="command_sources_attested" if source_files else "no_file_arguments_to_attest",
                    detail=source_files,
                )
            else:
                guards = set(plan.command)
                missing = sorted(_REQUIRED_WSL_GUARDS - guards)
                add(
                    "launch.wsl_guard_environment",
                    not missing,
                    reason="wsl_guards_present" if not missing else "wsl_guards_missing",
                    detail={"missing": missing},
                )
                add(
                    "launch.wsl_process_wrapper",
                    "/usr/bin/setsid" in plan.command and "--wait" in plan.command,
                    reason="wsl_setsid_wait_enabled",
                )
                add(
                    "launch.wsl_workspace_mapping",
                    plan.sidecar_workspace_root.startswith("/mnt/") and ".." not in Path(plan.sidecar_workspace_root).parts,
                    reason="wsl_workspace_mapping_safe",
                    detail={"mapping_sha256": self._hash_text(plan.sidecar_workspace_root)},
                )
                grok_attestation = GrokBuildRuntimeAttestationService(self._settings).attest(
                    str(root), plan=plan
                )["grok_build_runtime_attestation"]
                add(
                    "grok_build.sealed_fork",
                    bool(grok_attestation["verified"]),
                    reason=(
                        "grok_build_runtime_verified"
                        if grok_attestation["verified"]
                        else "grok_build_runtime_blocked"
                    ),
                    detail={
                        "policy_version": grok_attestation["policy_version"],
                        "attestation_sha256": grok_attestation["attestation_sha256"],
                        "status": grok_attestation["status"],
                        "checks": grok_attestation["checks"],
                        "evidence": grok_attestation["evidence"],
                    },
                )
            if plan.transport == "explicit_command":
                add(
                    "grok_build.sealed_fork",
                    True,
                    mandatory=False,
                    reason="not_applicable_explicit_command",
                    detail={"transport": plan.transport},
                )

        with tempfile.TemporaryDirectory(prefix="pta-cli-readiness-env-") as temp_dir:
            env = build_sanitized_sidecar_env(runtime_root=temp_dir)
            secret_names = sorted(
                name for name in env if any(fragment in name.upper() for fragment in _SECRET_FRAGMENTS)
            )
            add(
                "environment.no_secret_names",
                not secret_names,
                reason="secret_environment_blocked" if not secret_names else "secret_environment_present",
                detail={"secret_like_names": secret_names},
            )
            runtime_root = Path(temp_dir).resolve()
            try:
                runtime_root.relative_to(root)
                outside_workspace = False
            except ValueError:
                outside_workspace = True
            add(
                "environment.runtime_root_outside_workspace",
                outside_workspace,
                reason="runtime_root_isolated" if outside_workspace else "runtime_root_inside_workspace",
            )
            add(
                "environment.no_user_site",
                env.get("PYTHONNOUSERSITE") == "1" and env.get("PYTHONDONTWRITEBYTECODE") == "1",
                reason="python_environment_hardened",
            )

        add(
            "activation.backend_opt_in",
            self._settings.cli_allow_real_sidecar,
            mandatory=False,
            reason="backend_opted_in" if self._settings.cli_allow_real_sidecar else "backend_default_off",
        )
        production_opt_in = not self._settings.is_production or self._settings.cli_sidecar_production_enabled
        add(
            "activation.production_opt_in",
            production_opt_in,
            mandatory=False,
            reason=(
                "not_production"
                if not self._settings.is_production
                else "production_opted_in"
                if production_opt_in
                else "production_default_off"
            ),
        )

        probe_passed = not execute_protocol_probe
        probe_detail: dict[str, Any] = {"executed": False}
        if execute_protocol_probe and plan is not None and all(
            item["passed"] for item in checks if item["mandatory"]
        ):
            probe_passed, probe_detail = self._run_protocol_probe(plan)
            add(
                "protocol.describe_probe",
                probe_passed,
                reason="protocol_probe_passed" if probe_passed else "protocol_probe_failed",
                detail=probe_detail,
            )
        elif execute_protocol_probe:
            add(
                "protocol.describe_probe",
                False,
                reason="protocol_probe_skipped_due_to_static_failure",
                detail=probe_detail,
            )
        else:
            add(
                "protocol.describe_probe",
                True,
                mandatory=False,
                reason="protocol_probe_not_requested",
                detail=probe_detail,
            )

        mandatory_passed = all(item["passed"] for item in checks if item["mandatory"])
        activation_allowed = bool(
            mandatory_passed
            and self._settings.cli_allow_real_sidecar
            and production_opt_in
            and (probe_passed or not execute_protocol_probe)
        )
        status = "ready" if activation_allowed else ("safe_baseline" if mandatory_passed else "blocked")
        expires_at = (
            datetime.now(UTC) + timedelta(seconds=self._settings.cli_readiness_ttl_seconds)
        ).isoformat(timespec="microseconds").replace("+00:00", "Z")
        config_sha256 = self.configuration_sha256(root)
        metadata = {
            "stage": "V42-BE-GROK-01-R1",
            "protocol_probe_executed": execute_protocol_probe,
            "report_is_authority_grant": False,
            "grok_build_policy_version": (
                grok_attestation["policy_version"] if grok_attestation is not None else None
            ),
            "grok_build_attestation_sha256": (
                grok_attestation["attestation_sha256"] if grok_attestation is not None else None
            ),
            "created_by": "CliRuntimeReadinessService",
            "persisted": persist,
        }
        if not persist:
            report = {
                "id": None,
                "workspace_root": str(root),
                "runtime_kind": "acp_sidecar",
                "transport": plan.transport if plan is not None else "unresolved",
                "status": status,
                "activation_allowed": activation_allowed,
                "config_sha256": config_sha256,
                "launch_plan_sha256": launch_plan_sha256,
                "checks": checks,
                "created_at": utc_now(),
                "expires_at": expires_at,
                "metadata": metadata,
            }
            return {"cli_runtime_readiness": report}

        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.cli_runtime_readiness is not None
            assert uow.audit_logs is not None
            report = uow.cli_runtime_readiness.create(
                workspace_root=str(root),
                transport=plan.transport if plan is not None else "unresolved",
                status=status,
                activation_allowed=activation_allowed,
                config_sha256=config_sha256,
                launch_plan_sha256=launch_plan_sha256,
                checks=checks,
                expires_at=expires_at,
                metadata=metadata,
            )
            uow.audit_logs.insert_event(
                log_type="tool_log",
                action_type="cli.runtime.readiness.evaluate",
                event_name="cli.runtime.readiness.evaluated.v1",
                actor_type="system",
                target_type="cli_runtime_readiness_reports",
                target_id=str(report["id"]),
                risk_level="green",
                decision="allow" if activation_allowed else "deny",
                privacy_level="redacted_snapshot",
                status="success" if status != "blocked" else "blocked",
                reason="CLI Sidecar readiness was evaluated without granting runtime authority.",
                request_id=request_id,
                input_data={"workspace_root_sha256": self._hash_text(str(root))},
                output_data={
                    "status": status,
                    "activation_allowed": activation_allowed,
                    "config_sha256": config_sha256,
                    "launch_plan_sha256": launch_plan_sha256,
                    "grok_build_attestation_sha256": (
                        grok_attestation["attestation_sha256"] if grok_attestation is not None else None
                    ),
                },
            )
            uow.commit()
        return {"cli_runtime_readiness": report}

    def require_activation(self, workspace_root: str | Path, *, request_id: str | None = None) -> dict[str, Any]:
        root = str(Path(workspace_root).expanduser().resolve())
        if not self._settings.cli_allow_real_sidecar:
            raise AppError(
                "PTA-CLI-SIDECAR-0403",
                "Real ACP sidecar execution is disabled by default.",
                403,
                recovery=_readiness_recovery(
                    "Run the CLI doctor and enable real Sidecar execution only after all mandatory checks pass.",
                    retry_allowed=False,
                    doctor_check="runtime.real_sidecar_opt_in",
                ),
            )

        if not self._settings.is_production:
            report = self.evaluate(root, execute_protocol_probe=False, request_id=request_id)[
                "cli_runtime_readiness"
            ]
            if not report["activation_allowed"]:
                raise AppError(
                    "PTA-CLI-READINESS-0409",
                    "CLI Sidecar static readiness checks failed.",
                    409,
                    recovery=_readiness_recovery(
                        "Review the failed doctor checks, correct the local configuration, and run readiness again."
                    ),
                )
            return report

        if not self._settings.cli_sidecar_production_enabled:
            raise AppError(
                "PTA-CLI-PRODUCTION-0403",
                "Production CLI Sidecar activation is disabled until an explicit production opt-in and passing readiness attestation exist.",
                403,
                recovery=_readiness_recovery(
                    "Complete a passing readiness attestation, then enable the explicit production opt-in.",
                    retry_allowed=False,
                    doctor_check="runtime.production_opt_in",
                    next_endpoint="/api/cli/readiness/check",
                    next_method="POST",
                ),
            )
        config_sha256 = self.configuration_sha256(root)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.cli_runtime_readiness is not None
            report = uow.cli_runtime_readiness.latest_matching(
                workspace_root=root,
                config_sha256=config_sha256,
            )
            uow.commit()
        if report is None:
            raise AppError(
                "PTA-CLI-READINESS-0428",
                "No matching CLI Sidecar readiness attestation exists for this workspace and configuration.",
                428,
                recovery=_readiness_recovery(
                    "Create a fresh readiness attestation for the exact workspace and current configuration.",
                    next_endpoint="/api/cli/readiness/check",
                    next_method="POST",
                ),
            )
        if report["expires_at"] <= utc_now():
            raise AppError(
                "PTA-CLI-READINESS-0410",
                "The CLI Sidecar readiness attestation has expired.",
                409,
                recovery=_readiness_recovery(
                    "Run a fresh readiness attestation before starting another production Sidecar session.",
                    doctor_check="sidecar.attestation_freshness",
                    next_endpoint="/api/cli/readiness/check",
                    next_method="POST",
                ),
            )
        try:
            current_plan = build_wsl_engine_launch(self._settings, root)
        except (RuntimeError, ValueError) as exc:
            raise AppError(
                "PTA-CLI-READINESS-0409",
                f"The CLI launch plan is no longer valid: {exc}",
                409,
                recovery=_readiness_recovery(
                    "Correct the WSL or Sidecar launch configuration, then run the CLI doctor and readiness checks again.",
                    doctor_check="launch.plan",
                ),
            ) from exc
        if self._launch_plan_sha256(current_plan) != report["launch_plan_sha256"]:
            raise AppError(
                "PTA-CLI-READINESS-0412",
                "The CLI Sidecar command source or launch mapping changed after the readiness attestation.",
                409,
                recovery=_readiness_recovery(
                    "Review the launch mapping change and create a new readiness attestation for the current configuration.",
                    doctor_check="launch.plan_hash",
                    next_endpoint="/api/cli/readiness/check",
                    next_method="POST",
                ),
            )
        if current_plan.transport == "wsl_stdio":
            current_grok = GrokBuildRuntimeAttestationService(self._settings).require_verified(
                root, plan=current_plan
            )
            sealed_sha256 = report["metadata"].get("grok_build_attestation_sha256")
            if not sealed_sha256 or current_grok["attestation_sha256"] != sealed_sha256:
                raise AppError(
                    "PTA-GROK-RUNTIME-0412",
                    "The managed Grok Build fork changed after the readiness attestation.",
                    409,
                    recovery=_readiness_recovery(
                        "Re-verify the managed Grok Build fork and create a new readiness attestation before activation.",
                        doctor_check="grok_build.attestation_hash",
                        next_endpoint="/api/cli/readiness/check",
                        next_method="POST",
                    ),
                )
        if report["status"] != "ready" or not report["activation_allowed"]:
            raise AppError(
                "PTA-CLI-READINESS-0409",
                "The CLI Sidecar readiness attestation does not permit activation.",
                409,
                recovery=_readiness_recovery(
                    "Review the blocked readiness checks and create a new passing attestation.",
                    next_endpoint="/api/cli/readiness/check",
                    next_method="POST",
                ),
            )
        return report

    def get(self, report_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.cli_runtime_readiness is not None
            try:
                report = uow.cli_runtime_readiness.require(report_id)
            except KeyError as exc:
                raise AppError("PTA-CLI-READINESS-0404", "CLI runtime readiness report was not found.", 404) from exc
            uow.commit()
        return {"cli_runtime_readiness": report}

    def list(self, *, limit: int = 100, offset: int = 0) -> list[dict[str, Any]]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.cli_runtime_readiness is not None
            reports = uow.cli_runtime_readiness.list(limit=limit, offset=offset)
            uow.commit()
        return reports

    def _run_protocol_probe(self, plan: WslEngineLaunchPlan) -> tuple[bool, dict[str, Any]]:
        config = AcpSidecarConfig(
            command=plan.command,
            workspace_root=plan.host_workspace_root,
            sidecar_workspace_root=plan.sidecar_workspace_root,
            preferred_auth_method=self._settings.cli_sidecar_auth_method,
            request_timeout_seconds=self._settings.cli_readiness_probe_timeout_seconds,
            shutdown_grace_seconds=min(3.0, self._settings.cli_readiness_probe_timeout_seconds),
            client_version=self._settings.app_version,
        )
        client = AcpSidecarClient(config, DefaultCliPermissionKernel(plan.host_workspace_root).decide)
        result = client.execute(
            CliRunRequest(
                task="Readiness describe probe",
                workspace_root=plan.host_workspace_root,
                orchestrator=CliOrchestratorRequest(action=CliOrchestratorAction.DESCRIBE),
                metadata={"readiness_probe": True},
            )
        )
        descriptor: dict[str, Any] = {}
        try:
            value = json.loads(result.final_text)
            if isinstance(value, dict):
                nested = value.get("descriptor")
                descriptor = nested if isinstance(nested, dict) else value
        except json.JSONDecodeError:
            descriptor = {}
        features = descriptor.get("features") if isinstance(descriptor.get("features"), dict) else {}
        provider_mode = str(descriptor.get("provider_mode") or "")
        direct_calls = descriptor.get("direct_model_calls")
        if direct_calls is None:
            direct_calls = features.get("direct_model_calls")
        upstream_flags_safe = all(
            features.get(name) is False
            for name in ("upstream_auth", "telemetry", "auto_update", "cloud_sessions")
        )
        passed = bool(
            result.status == "completed"
            and result.initialize_ok
            and result.session_new_ok
            and result.prompt_ok
            and result.selected_auth_method in {None, "none"}
            and descriptor.get("engine_id") == "terminal_cli_engine"
            and descriptor.get("protocol_version") == "pta.cli.v1"
            and descriptor.get("orchestrator_prompt_schema") == "pta.cli.orchestrator.v1"
            and provider_mode == "external_orchestrator"
            and features.get("acp_stdio") is True
            and features.get("external_orchestrator_entry") is True
            and features.get("checkpoint") is True
            and direct_calls is False
            and upstream_flags_safe
        )
        return passed, {
            "executed": True,
            "status": result.status,
            "stop_reason": result.stop_reason,
            "initialize_ok": result.initialize_ok,
            "authenticate_ok": result.authenticate_ok,
            "session_new_ok": result.session_new_ok,
            "prompt_ok": result.prompt_ok,
            "selected_auth_method": result.selected_auth_method,
            "engine_id": descriptor.get("engine_id"),
            "protocol_version": descriptor.get("protocol_version"),
            "orchestrator_prompt_schema": descriptor.get("orchestrator_prompt_schema"),
            "provider_mode": provider_mode or None,
            "direct_model_calls": direct_calls,
            "upstream_flags_safe": upstream_flags_safe,
            "checkpoint_supported": features.get("checkpoint"),
            "process_exit_code": result.process_exit_code,
            "forced_kill": result.forced_kill,
            "process_group_isolated": result.process_group_isolated,
            "process_tree_cleanup_attempted": result.process_tree_cleanup_attempted,
            "error_code": result.error_code,
            "error_message": result.error_message,
        }

    def _resolve_executable(self, value: str) -> Path | None:
        candidate = Path(value)
        if candidate.is_absolute() and candidate.is_file():
            return candidate.resolve()
        resolved = shutil.which(value)
        return Path(resolved).resolve() if resolved else None

    def _command_source_files(self, command: tuple[str, ...]) -> list[dict[str, Any]]:
        output: list[dict[str, Any]] = []
        for argument in command:
            path = Path(argument)
            if not path.is_file():
                continue
            resolved = path.resolve()
            output.append(
                {
                    "name": resolved.name,
                    "size_bytes": resolved.stat().st_size,
                    "sha256": self._hash_file(resolved),
                }
            )
        return output[:8]

    def _launch_plan_sha256(self, plan: WslEngineLaunchPlan) -> str:
        payload = {
            "public": plan.to_public_dict(),
            "command_sha256": self._hash_json(list(plan.command)),
            "command_source_files": self._command_source_files(plan.command),
            "workspace_mapping_sha256": self._hash_text(
                f"{plan.host_workspace_root}\n{plan.sidecar_workspace_root}"
            ),
        }
        return self._hash_json(payload)

    def _safe_detail(self, value: Any) -> Any:
        if isinstance(value, dict):
            output: dict[str, Any] = {}
            for key, item in value.items():
                upper = str(key).upper()
                if any(fragment in upper for fragment in _SECRET_FRAGMENTS):
                    output[str(key)] = "<redacted>"
                elif str(key).lower() in {"command", "args", "environment", "env"}:
                    output[str(key)] = "<redacted>"
                else:
                    output[str(key)] = self._safe_detail(item)
            return output
        if isinstance(value, list):
            return [self._safe_detail(item) for item in value]
        if isinstance(value, str):
            return value[:2000]
        return value

    def _hash_text(self, value: str) -> str:
        return hashlib.sha256(value.encode("utf-8")).hexdigest()

    def _hash_json(self, value: Any) -> str:
        text = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return self._hash_text(text)

    def _hash_file(self, path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

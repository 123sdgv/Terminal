"""V42-BE-GROK-01 fork provenance and provider-neutral runtime attestation."""

from __future__ import annotations

import re
from pathlib import PurePosixPath
from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.cli.contracts import CLI_ORCHESTRATOR_PROTOCOL_VERSION, CLI_PROTOCOL_VERSION
from private_ai_terminal.cli.grok_build import (
    GROK_BUILD_ALLOWED_ACTIONS,
    GROK_BUILD_ATTESTATION_POLICY_VERSION,
    GROK_BUILD_BINARY_NAME,
    GROK_BUILD_ENGINE_ID,
    GROK_BUILD_PROVIDER_MODE,
    GROK_BUILD_REQUIRED_FALSE_FIELDS,
    GrokBuildEvidenceReader,
    WslGrokBuildEvidenceReader,
    hash_json,
)
from private_ai_terminal.cli.wsl_bridge import WslEngineLaunchPlan, build_wsl_engine_launch
from private_ai_terminal.domain.errors import AppError

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_SOURCE_REV_RE = re.compile(r"^[0-9a-f]{40}$")


class GrokBuildRuntimeAttestationService:
    """Verifies that the managed WSL executable is the sealed provider-neutral fork.

    This service never grants TUI authority and never starts an agent task.  It only
    verifies immutable fork evidence and returns a digest that the existing CLI
    readiness report can bind and re-check immediately before activation.
    """

    def __init__(self, settings: Settings, evidence_reader: GrokBuildEvidenceReader | None = None) -> None:
        self._settings = settings
        self._evidence_reader = evidence_reader or WslGrokBuildEvidenceReader(settings)

    def contract(self) -> dict[str, Any]:
        return {
            "stage": "V42-BE-GROK-01-R1",
            "policy_version": GROK_BUILD_ATTESTATION_POLICY_VERSION,
            "engine_id": GROK_BUILD_ENGINE_ID,
            "protocol_version": CLI_PROTOCOL_VERSION,
            "orchestrator_prompt_schema": CLI_ORCHESTRATOR_PROTOCOL_VERSION,
            "provider_mode": GROK_BUILD_PROVIDER_MODE,
            "accepted_orchestrator_actions": list(GROK_BUILD_ALLOWED_ACTIONS),
            "required_false_policy_fields": list(GROK_BUILD_REQUIRED_FALSE_FIELDS),
            "expected_source_rev": self._settings.cli_grok_expected_source_rev or None,
            "expected_binary_sha256": self._settings.cli_grok_expected_binary_sha256 or None,
            "authority_grant": False,
            "starts_runtime": False,
            "direct_model_calls": False,
            "arbitrary_shell_execution": False,
            "network_access": False,
            "direct_workspace_write": False,
            "final_tui_appearance": False,
            "concrete_room": False,
        }

    def attest(
        self,
        workspace_root: str,
        *,
        plan: WslEngineLaunchPlan | None = None,
    ) -> dict[str, Any]:
        try:
            launch = plan or build_wsl_engine_launch(self._settings, workspace_root)
        except (RuntimeError, ValueError, OSError) as exc:
            return {
                "grok_build_runtime_attestation": {
                    **self.contract(),
                    "status": "blocked",
                    "verified": False,
                    "transport": "unresolved",
                    "reason_code": "launch_plan_invalid",
                    "attestation_sha256": None,
                    "checks": [
                        {
                            "key": "launch.plan",
                            "passed": False,
                            "reason_code": "launch_plan_invalid",
                            "detail": {"error": str(exc)[:500]},
                        }
                    ],
                    "evidence": None,
                }
            }
        if launch.transport != "wsl_stdio":
            return {
                "grok_build_runtime_attestation": {
                    **self.contract(),
                    "status": "not_applicable",
                    "verified": False,
                    "transport": launch.transport,
                    "reason_code": "managed_wsl_runtime_not_selected",
                    "attestation_sha256": None,
                    "checks": [],
                    "evidence": None,
                }
            }

        try:
            evidence = self._evidence_reader.read(launch)
        except (RuntimeError, ValueError, OSError) as exc:
            return {
                "grok_build_runtime_attestation": {
                    **self.contract(),
                    "status": "blocked",
                    "verified": False,
                    "transport": launch.transport,
                    "reason_code": "evidence_collection_failed",
                    "attestation_sha256": None,
                    "checks": [
                        {
                            "key": "evidence.collection",
                            "passed": False,
                            "reason_code": "evidence_collection_failed",
                            "detail": {"error": str(exc)[:500]},
                        }
                    ],
                    "evidence": None,
                }
            }

        checks: list[dict[str, Any]] = []

        def add(key: str, passed: bool, reason: str, detail: Any = None) -> None:
            item: dict[str, Any] = {"key": key, "passed": bool(passed), "reason_code": reason}
            if detail is not None:
                item["detail"] = detail
            checks.append(item)

        policy = evidence.policy
        expected_engine_path = PurePosixPath(evidence.engine_root) / str(
            policy.get("provider_neutral_stdio_binary") or ""
        )
        add(
            "engine.path_binding",
            PurePosixPath(evidence.engine_path) == expected_engine_path
            and PurePosixPath(evidence.engine_path).name == GROK_BUILD_BINARY_NAME
            and evidence.engine_path == launch.engine_path,
            "engine_path_bound" if PurePosixPath(evidence.engine_path) == expected_engine_path else "engine_path_mismatch",
            {
                "binary_name": PurePosixPath(evidence.engine_path).name,
                "configured_engine_path_matches": evidence.engine_path == launch.engine_path,
            },
        )
        add(
            "engine.identity",
            policy.get("engine_id") == GROK_BUILD_ENGINE_ID,
            "engine_identity_verified" if policy.get("engine_id") == GROK_BUILD_ENGINE_ID else "engine_identity_mismatch",
        )
        add(
            "engine.protocol",
            policy.get("protocol_version") == CLI_PROTOCOL_VERSION
            and policy.get("orchestrator_prompt_schema") == CLI_ORCHESTRATOR_PROTOCOL_VERSION,
            "protocol_contract_verified",
            {
                "protocol_version": policy.get("protocol_version"),
                "orchestrator_prompt_schema": policy.get("orchestrator_prompt_schema"),
            },
        )
        add(
            "engine.external_orchestrator",
            policy.get("provider_mode") == GROK_BUILD_PROVIDER_MODE
            and policy.get("external_orchestrator_entry") is True,
            "external_orchestrator_verified",
        )
        unsafe_enabled = sorted(name for name in GROK_BUILD_REQUIRED_FALSE_FIELDS if policy.get(name) is not False)
        add(
            "engine.unsafe_features_disabled",
            not unsafe_enabled,
            "unsafe_features_disabled" if not unsafe_enabled else "unsafe_feature_enabled",
            {"unsafe_or_missing_fields": unsafe_enabled},
        )
        accepted = policy.get("accepted_orchestrator_actions")
        accepted_set = set(accepted) if isinstance(accepted, list) and all(isinstance(v, str) for v in accepted) else set()
        expected_set = set(GROK_BUILD_ALLOWED_ACTIONS)
        add(
            "engine.action_surface",
            accepted_set == expected_set,
            "action_surface_exact" if accepted_set == expected_set else "action_surface_mismatch",
            {"accepted_actions": sorted(accepted_set), "expected_actions": sorted(expected_set)},
        )
        add(
            "engine.source_revision",
            evidence.source_rev == evidence.baseline_source_rev and bool(_SOURCE_REV_RE.fullmatch(evidence.source_rev)),
            "source_revision_matches_upstream_baseline"
            if evidence.source_rev == evidence.baseline_source_rev
            else "source_revision_mismatch",
            {"source_rev": evidence.source_rev, "baseline_source_rev": evidence.baseline_source_rev},
        )
        expected_rev = self._settings.cli_grok_expected_source_rev
        add(
            "engine.sealed_source_revision",
            not expected_rev or evidence.source_rev == expected_rev,
            "sealed_source_revision_matches" if not expected_rev or evidence.source_rev == expected_rev else "sealed_source_revision_mismatch",
            {"expected_source_rev": expected_rev or None, "actual_source_rev": evidence.source_rev},
        )
        expected_binary = self._settings.cli_grok_expected_binary_sha256
        add(
            "engine.sealed_binary",
            bool(_SHA256_RE.fullmatch(evidence.binary_sha256))
            and (not expected_binary or evidence.binary_sha256 == expected_binary),
            "sealed_binary_matches"
            if not expected_binary or evidence.binary_sha256 == expected_binary
            else "sealed_binary_mismatch",
            {
                "expected_binary_sha256": expected_binary or None,
                "actual_binary_sha256": evidence.binary_sha256,
                "binary_size_bytes": evidence.binary_size_bytes,
            },
        )
        add(
            "engine.evidence_hashes",
            all(
                _SHA256_RE.fullmatch(value)
                for value in (
                    evidence.source_rev_sha256,
                    evidence.engine_policy_sha256,
                    evidence.upstream_baseline_sha256,
                )
            ),
            "evidence_hashes_valid",
        )

        verified = all(item["passed"] for item in checks)
        public_evidence = evidence.to_public_dict()
        attestation_payload = {
            "policy_version": GROK_BUILD_ATTESTATION_POLICY_VERSION,
            "transport": launch.transport,
            "distribution": launch.distribution,
            "user": launch.user,
            "evidence": public_evidence,
            "checks": checks,
        }
        return {
            "grok_build_runtime_attestation": {
                **self.contract(),
                "status": "verified" if verified else "blocked",
                "verified": verified,
                "transport": launch.transport,
                "reason_code": "grok_build_runtime_verified" if verified else "grok_build_runtime_blocked",
                "attestation_sha256": hash_json(attestation_payload),
                "checks": checks,
                "evidence": public_evidence,
            }
        }

    def require_verified(self, workspace_root: str, *, plan: WslEngineLaunchPlan | None = None) -> dict[str, Any]:
        attestation = self.attest(workspace_root, plan=plan)["grok_build_runtime_attestation"]
        if not attestation["verified"]:
            raise AppError(
                "PTA-GROK-RUNTIME-0409",
                "The managed Grok Build runtime did not pass the sealed fork provenance contract.",
                409,
                details={
                    "reason_code": attestation["reason_code"],
                    "checks": attestation["checks"],
                },
            )
        return attestation

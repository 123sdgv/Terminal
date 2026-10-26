from __future__ import annotations

import hashlib
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.cli.contracts import CLI_ORCHESTRATOR_PROTOCOL_VERSION, CLI_PROTOCOL_VERSION
from private_ai_terminal.cli.grok_build import (
    GROK_BUILD_ALLOWED_ACTIONS,
    GROK_BUILD_ATTESTATION_POLICY_VERSION,
    GROK_BUILD_REQUIRED_FALSE_FIELDS,
    GrokBuildEvidence,
)
from private_ai_terminal.cli.wsl_bridge import WslEngineLaunchPlan
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.grok_build_runtime_service import GrokBuildRuntimeAttestationService

SOURCE_REV = "c5c4ce03436b4bb2cec43d3feaa27dee0109bf37"
BINARY_SHA256 = "b641bf6397db1a89064b1e4814a17134f874e9b4598f431ef288a2b5b8e3841c"
ENGINE_ROOT = "/home/administrator/work/terminal_cli_engine"
ENGINE_PATH = f"{ENGINE_ROOT}/target/debug/terminal-cli-engine-stdio"


def sha(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def settings(tmp_path: Path) -> Settings:
    value = Settings(
        app_env="test",
        data_dir=tmp_path / "data",
        cli_runtime_kind="acp_sidecar",
        cli_allow_real_sidecar=False,
        cli_wsl_engine_path=ENGINE_PATH,
        cli_grok_expected_source_rev=SOURCE_REV,
        cli_grok_expected_binary_sha256=BINARY_SHA256,
    )
    DatabaseService(value).upgrade()
    return value


def launch_plan(tmp_path: Path) -> WslEngineLaunchPlan:
    workspace = tmp_path / "workspace"
    workspace.mkdir(exist_ok=True)
    return WslEngineLaunchPlan(
        command=(
            "wsl.exe",
            "-d",
            "Ubuntu-E",
            "-u",
            "administrator",
            "--",
            "/usr/bin/env",
            "PTA_ENGINE_PROVIDER_MODE=external_orchestrator",
            "PTA_ENGINE_DIRECT_MODEL_CALLS=0",
            "PTA_ENGINE_UPSTREAM_AUTH=0",
            "PTA_ENGINE_TELEMETRY=0",
            "PTA_ENGINE_AUTO_UPDATE=0",
            "PTA_ENGINE_CLOUD_SESSIONS=0",
            "/usr/bin/setsid",
            "--wait",
            ENGINE_PATH,
        ),
        host_workspace_root=str(workspace.resolve()),
        sidecar_workspace_root="/mnt/d/workspace",
        distribution="Ubuntu-E",
        user="administrator",
        engine_path=ENGINE_PATH,
        transport="wsl_stdio",
    )


def safe_policy() -> dict:
    policy = {
        "engine_id": "terminal_cli_engine",
        "protocol_version": CLI_PROTOCOL_VERSION,
        "provider_mode": "external_orchestrator",
        "orchestrator_prompt_schema": CLI_ORCHESTRATOR_PROTOCOL_VERSION,
        "external_orchestrator_entry": True,
        "provider_neutral_stdio_binary": "target/debug/terminal-cli-engine-stdio",
        "accepted_orchestrator_actions": list(GROK_BUILD_ALLOWED_ACTIONS),
        "upstream_compatibility_requires_explicit_test_grant": True,
    }
    for field in GROK_BUILD_REQUIRED_FALSE_FIELDS:
        policy[field] = False
    return policy


def evidence(*, policy: dict | None = None, source_rev: str = SOURCE_REV, binary_sha256: str = BINARY_SHA256) -> GrokBuildEvidence:
    return GrokBuildEvidence(
        engine_root=ENGINE_ROOT,
        engine_path=ENGINE_PATH,
        binary_size_bytes=12_345_678,
        binary_sha256=binary_sha256,
        source_rev=source_rev,
        source_rev_sha256=sha(source_rev + "\n"),
        engine_policy_sha256=sha("policy"),
        upstream_baseline_sha256=sha("baseline"),
        baseline_source_rev=SOURCE_REV,
        baseline_upstream_binary_sha256=sha("upstream-binary"),
        policy=policy or safe_policy(),
    )


class StaticEvidenceReader:
    def __init__(self, value: GrokBuildEvidence) -> None:
        self.value = value
        self.calls = 0

    def read(self, plan: WslEngineLaunchPlan) -> GrokBuildEvidence:
        self.calls += 1
        assert plan.transport == "wsl_stdio"
        return self.value


def test_grok01_contract_is_backend_only_and_non_authoritative(tmp_path: Path) -> None:
    contract = GrokBuildRuntimeAttestationService(
        settings(tmp_path), StaticEvidenceReader(evidence())
    ).contract()
    assert contract["stage"] == "V42-BE-GROK-01-R1"
    assert contract["policy_version"] == GROK_BUILD_ATTESTATION_POLICY_VERSION
    assert contract["authority_grant"] is False
    assert contract["starts_runtime"] is False
    assert contract["direct_model_calls"] is False
    assert contract["arbitrary_shell_execution"] is False
    assert contract["network_access"] is False
    assert contract["direct_workspace_write"] is False
    assert contract["final_tui_appearance"] is False
    assert contract["concrete_room"] is False


def test_grok01_valid_fork_evidence_is_hash_bound(tmp_path: Path) -> None:
    reader = StaticEvidenceReader(evidence())
    result = GrokBuildRuntimeAttestationService(settings(tmp_path), reader).attest(
        str(tmp_path), plan=launch_plan(tmp_path)
    )["grok_build_runtime_attestation"]
    assert reader.calls == 1
    assert result["status"] == "verified"
    assert result["verified"] is True
    assert len(result["attestation_sha256"]) == 64
    checks = {item["key"]: item for item in result["checks"]}
    assert all(item["passed"] for item in checks.values())
    assert checks["engine.action_surface"]["detail"]["accepted_actions"] == sorted(
        GROK_BUILD_ALLOWED_ACTIONS
    )
    assert result["evidence"]["binary_sha256"] == BINARY_SHA256
    assert result["evidence"]["source_rev"] == SOURCE_REV


def test_grok01_rejects_reenabled_upstream_or_shell_features(tmp_path: Path) -> None:
    unsafe = safe_policy()
    unsafe["direct_model_calls"] = True
    unsafe["arbitrary_shell_execution"] = True
    result = GrokBuildRuntimeAttestationService(
        settings(tmp_path), StaticEvidenceReader(evidence(policy=unsafe))
    ).attest(str(tmp_path), plan=launch_plan(tmp_path))["grok_build_runtime_attestation"]
    assert result["verified"] is False
    check = next(item for item in result["checks"] if item["key"] == "engine.unsafe_features_disabled")
    assert check["passed"] is False
    assert check["detail"]["unsafe_or_missing_fields"] == [
        "arbitrary_shell_execution",
        "direct_model_calls",
    ]


def test_grok01_rejects_action_surface_expansion(tmp_path: Path) -> None:
    expanded = safe_policy()
    expanded["accepted_orchestrator_actions"] = list(GROK_BUILD_ALLOWED_ACTIONS) + ["command.execute"]
    result = GrokBuildRuntimeAttestationService(
        settings(tmp_path), StaticEvidenceReader(evidence(policy=expanded))
    ).attest(str(tmp_path), plan=launch_plan(tmp_path))["grok_build_runtime_attestation"]
    check = next(item for item in result["checks"] if item["key"] == "engine.action_surface")
    assert result["verified"] is False
    assert check["passed"] is False
    assert "command.execute" in check["detail"]["accepted_actions"]


def test_grok01_rejects_source_or_binary_drift(tmp_path: Path) -> None:
    changed_source = "0" * 40
    changed_binary = "1" * 64
    result = GrokBuildRuntimeAttestationService(
        settings(tmp_path),
        StaticEvidenceReader(evidence(source_rev=changed_source, binary_sha256=changed_binary)),
    ).attest(str(tmp_path), plan=launch_plan(tmp_path))["grok_build_runtime_attestation"]
    checks = {item["key"]: item for item in result["checks"]}
    assert result["verified"] is False
    assert checks["engine.source_revision"]["passed"] is False
    assert checks["engine.sealed_source_revision"]["passed"] is False
    assert checks["engine.sealed_binary"]["passed"] is False


def test_grok01_require_verified_fails_closed(tmp_path: Path) -> None:
    unsafe = safe_policy()
    unsafe["network_access"] = True
    service = GrokBuildRuntimeAttestationService(
        settings(tmp_path), StaticEvidenceReader(evidence(policy=unsafe))
    )
    with pytest.raises(AppError) as error:
        service.require_verified(str(tmp_path), plan=launch_plan(tmp_path))
    assert error.value.code == "PTA-GROK-RUNTIME-0409"
    assert error.value.status_code == 409


def test_grok01_explicit_test_sidecar_is_not_misrepresented_as_grok_build(tmp_path: Path) -> None:
    plan = WslEngineLaunchPlan(
        command=("python", "mock.py"),
        host_workspace_root=str(tmp_path.resolve()),
        sidecar_workspace_root=str(tmp_path.resolve()),
        distribution=None,
        user=None,
        engine_path="mock.py",
        transport="explicit_command",
    )
    reader = StaticEvidenceReader(evidence())
    result = GrokBuildRuntimeAttestationService(settings(tmp_path), reader).attest(
        str(tmp_path), plan=plan
    )["grok_build_runtime_attestation"]
    assert result["status"] == "not_applicable"
    assert result["verified"] is False
    assert result["reason_code"] == "managed_wsl_runtime_not_selected"
    assert reader.calls == 0


def test_grok01_api_exposes_contract_without_starting_runtime(tmp_path: Path) -> None:
    client = TestClient(create_app(settings(tmp_path)))
    response = client.get("/api/cli/grok-build/contract")
    assert response.status_code == 200
    contract = response.json()["grok_build_runtime_contract"]
    assert contract["policy_version"] == GROK_BUILD_ATTESTATION_POLICY_VERSION
    assert contract["starts_runtime"] is False
    assert contract["authority_grant"] is False


def test_grok01_attestation_api_fails_closed_when_managed_wsl_is_unavailable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from private_ai_terminal.services import grok_build_runtime_service as runtime_module

    def unavailable_launch_plan(*_args: object, **_kwargs: object) -> WslEngineLaunchPlan:
        raise RuntimeError("managed WSL runtime unavailable for contract test")

    monkeypatch.setattr(runtime_module, "build_wsl_engine_launch", unavailable_launch_plan)
    value = Settings(app_env="test", data_dir=tmp_path / "data")
    DatabaseService(value).upgrade()
    client = TestClient(create_app(value))
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    response = client.post(
        "/api/cli/grok-build/attest",
        json={"workspace_root": str(workspace), "execute_protocol_probe": False},
    )
    assert response.status_code == 200
    attestation = response.json()["grok_build_runtime_attestation"]
    assert attestation["verified"] is False
    assert attestation["status"] == "blocked"
    assert attestation["reason_code"] == "launch_plan_invalid"


def _verified_attestation(digest: str = "a" * 64) -> dict:
    return {
        "stage": "V42-BE-GROK-01-R1",
        "policy_version": GROK_BUILD_ATTESTATION_POLICY_VERSION,
        "status": "verified",
        "verified": True,
        "transport": "wsl_stdio",
        "reason_code": "grok_build_runtime_verified",
        "attestation_sha256": digest,
        "checks": [{"key": "engine.identity", "passed": True, "reason_code": "ok"}],
        "evidence": {"binary_sha256": BINARY_SHA256, "source_rev": SOURCE_REV},
    }


def test_grok01_cli_readiness_binds_managed_fork_attestation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from private_ai_terminal.services import cli_runtime_readiness_service as readiness_module

    value = Settings(
        app_env="test",
        data_dir=tmp_path / "data",
        cli_runtime_kind="acp_sidecar",
        cli_allow_real_sidecar=True,
        cli_wsl_engine_path=ENGINE_PATH,
        cli_grok_expected_source_rev=SOURCE_REV,
        cli_grok_expected_binary_sha256=BINARY_SHA256,
    )
    DatabaseService(value).upgrade()
    plan = launch_plan(tmp_path)
    monkeypatch.setattr(readiness_module, "build_wsl_engine_launch", lambda settings, root: plan)

    class FakeAttestationService:
        def __init__(self, settings: Settings) -> None:
            self.settings = settings

        def attest(self, workspace_root: str, *, plan: WslEngineLaunchPlan | None = None) -> dict:
            return {"grok_build_runtime_attestation": _verified_attestation()}

    monkeypatch.setattr(readiness_module, "GrokBuildRuntimeAttestationService", FakeAttestationService)
    report = readiness_module.CliRuntimeReadinessService(value).evaluate(
        plan.host_workspace_root, execute_protocol_probe=False
    )["cli_runtime_readiness"]
    assert report["status"] == "ready"
    assert report["activation_allowed"] is True
    assert report["metadata"]["grok_build_attestation_sha256"] == "a" * 64
    checks = {item["key"]: item for item in report["checks"]}
    assert checks["grok_build.sealed_fork"]["passed"] is True


def test_grok01_production_rechecks_fork_before_activation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from private_ai_terminal.services import cli_runtime_readiness_service as readiness_module

    value = Settings(
        app_env="production",
        data_dir=tmp_path / "data",
        cli_runtime_kind="acp_sidecar",
        cli_allow_real_sidecar=True,
        cli_sidecar_production_enabled=True,
        cli_wsl_engine_path=ENGINE_PATH,
        cli_grok_expected_source_rev=SOURCE_REV,
        cli_grok_expected_binary_sha256=BINARY_SHA256,
    )
    DatabaseService(value).upgrade()
    plan = launch_plan(tmp_path)
    monkeypatch.setattr(readiness_module, "build_wsl_engine_launch", lambda settings, root: plan)

    class InitialAttestationService:
        def __init__(self, settings: Settings) -> None:
            self.settings = settings

        def attest(self, workspace_root: str, *, plan: WslEngineLaunchPlan | None = None) -> dict:
            return {"grok_build_runtime_attestation": _verified_attestation("a" * 64)}

        def require_verified(self, workspace_root: str, *, plan: WslEngineLaunchPlan | None = None) -> dict:
            return _verified_attestation("b" * 64)

    monkeypatch.setattr(readiness_module, "GrokBuildRuntimeAttestationService", InitialAttestationService)
    service = readiness_module.CliRuntimeReadinessService(value)
    report = service.evaluate(plan.host_workspace_root, execute_protocol_probe=False)["cli_runtime_readiness"]
    assert report["status"] == "ready"
    with pytest.raises(AppError) as error:
        service.require_activation(plan.host_workspace_root)
    assert error.value.code == "PTA-GROK-RUNTIME-0412"

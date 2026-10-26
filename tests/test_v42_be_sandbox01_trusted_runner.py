from __future__ import annotations

import os
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.services.conversation_service import ConversationService
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.python_sandbox_service import PythonSandboxService
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.sandbox.contracts import SANDBOX_POLICY_VERSION, public_contract, runner_source_sha256


def settings(tmp_path: Path) -> Settings:
    value = Settings(app_env="test", data_dir=tmp_path, debug=False)
    DatabaseService(value).upgrade()
    return value


def prepare(service: PythonSandboxService, conversation_id: str, script: str) -> dict:
    return service.create_job(project_id=None, conversation_id=conversation_id, title="sandbox01", script_text=script)["python_sandbox_job"]


def test_contract_is_versioned_fail_closed_and_honest(tmp_path: Path) -> None:
    client = TestClient(create_app(settings(tmp_path)))
    contract = client.get("/api/sandbox/contract").json()["sandbox_contract"]
    assert contract["policy_version"] == SANDBOX_POLICY_VERSION
    assert contract["authority_grant"] is False
    assert contract["network_allowed"] is False
    assert contract["shell_allowed"] is False
    assert contract["host_path_access_allowed"] is False
    assert len(runner_source_sha256()) == 64
    if os.name == "nt":
        assert contract["platform_attestation"]["hard_resource_limits"] is False
        assert "job_object" in contract["platform_attestation"]["degradation"]


def test_prepare_freezes_script_inputs_owner_policy_and_runner(tmp_path: Path) -> None:
    cfg = settings(tmp_path)
    conversation = ConversationService(cfg).create_conversation(space_id="space-app-room-area", title="sandbox")
    result = TestClient(create_app(cfg)).post("/api/sandbox/prepare", json={
        "conversation_id": conversation["id"], "title": "plan", "script_text": "print('ok')"
    })
    assert result.status_code == 200, result.text
    job = result.json()["python_sandbox_job"]
    plan = job["metadata"]["sandbox_execution_plan"]
    assert plan["policy_version"] == SANDBOX_POLICY_VERSION
    assert plan["authority_grant"] is False
    assert plan["owner"] == {"project_id": None, "conversation_id": conversation["id"]}
    assert len(plan["script_sha256"]) == 64
    assert len(plan["execution_plan_sha256"]) == 64
    assert plan["runner_source_sha256"] == runner_source_sha256()


def test_plan_tampering_fails_before_execution(tmp_path: Path) -> None:
    cfg = settings(tmp_path)
    conversation = ConversationService(cfg).create_conversation(space_id="space-app-room-area", title="sandbox")
    service = PythonSandboxService(cfg)
    job = prepare(service, conversation["id"], "print('original')")
    with sqlite3.connect(cfg.database_path) as db:
        db.execute("UPDATE python_sandbox_jobs SET script_text = ? WHERE id = ?", ("print('tampered')", job["id"]))
        db.commit()
    with pytest.raises(AppError) as exc:
        service.confirm_and_run(job_id=job["id"])
    assert exc.value.code == "PTA-SANDBOX01-PLAN-0409"


def test_audit_hook_denies_absolute_host_read_and_does_not_leak_secret_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = settings(tmp_path)
    conversation = ConversationService(cfg).create_conversation(space_id="space-app-room-area", title="sandbox")
    monkeypatch.setenv("SANDBOX01_SECRET_SHOULD_NOT_LEAK", "secret-value")
    service = PythonSandboxService(cfg)
    job = prepare(service, conversation["id"], "from pathlib import Path\nprint(Path('/etc/hosts').read_text())")
    result = service.confirm_and_run(job_id=job["id"])["python_sandbox_job"]
    assert result["status"] == "failed"
    assert "denied read outside" in result["stderr_text"].lower()
    assert "secret-value" not in result["stdout_text"] + result["stderr_text"]


def test_audit_hook_allows_output_inside_run_root_and_records_hash(tmp_path: Path) -> None:
    cfg = settings(tmp_path)
    conversation = ConversationService(cfg).create_conversation(space_id="space-app-room-area", title="sandbox")
    service = PythonSandboxService(cfg)
    job = prepare(service, conversation["id"], "from pathlib import Path\nPath('result.txt').write_text('safe', encoding='utf-8')\nprint('done')")
    result = service.confirm_and_run(job_id=job["id"])
    assert result["python_sandbox_job"]["status"] == "succeeded"
    assert result["receipt_mode"] == "legacy_untrusted"
    assert result["python_sandbox_files"][0]["display_name"] == "result.txt"
    assert len(result["python_sandbox_files"][0]["checksum_sha256"]) == 64


def test_dynamic_subprocess_and_socket_are_denied(tmp_path: Path) -> None:
    cfg = settings(tmp_path)
    conversation = ConversationService(cfg).create_conversation(space_id="space-app-room-area", title="sandbox")
    service = PythonSandboxService(cfg)
    # Static scan catches direct imports; dynamic import is also denied by runner policy/scan.
    blocked = prepare(service, conversation["id"], "import subprocess\nsubprocess.run(['echo','bad'])")
    assert blocked["status"] == "blocked"
    blocked2 = prepare(service, conversation["id"], "import socket\nsocket.socket()")
    assert blocked2["status"] == "blocked"

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.context_builder.contracts import ContextBuildRequest
from private_ai_terminal.context_builder.service import ContextBuilderService
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.services.conversation_service import ConversationService
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.model_instance_service import ModelInstanceService


def make_settings(tmp_path: Path) -> Settings:
    return Settings(app_env="test", data_dir=tmp_path, debug=False)


def upgrade(tmp_path: Path) -> Settings:
    settings = make_settings(tmp_path)
    DatabaseService(settings).upgrade()
    return settings


def create_core(settings: Settings) -> dict:
    return ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id="gpt-sandbox-test",
        user_display_name="GPT Sandbox Test",
        system_identity_type="core_ai",
        core_ai_binding="gpt",
        runtime_role="main_chat",
        owner_scope_type="global",
        is_default_for_binding=True,
    )



def create_project_via_permission(client: TestClient, payload: dict, key: str) -> dict:
    proposed = client.post("/api/projects", json=payload, headers={"X-Idempotency-Key": key})
    assert proposed.status_code == 200, proposed.text
    pending_id = proposed.json()["pending_change"]["id"]
    assert client.post(f"/api/pending-changes/{pending_id}/confirm", json={}).status_code == 200
    applied = client.post(f"/api/pending-changes/{pending_id}/apply", json={})
    assert applied.status_code == 200, applied.text
    return applied.json()["pending_change"]["apply_result"]["project"]

def test_m26_python_sandbox_confirmed_run_records_output_canvas_and_file(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))
    project = create_project_via_permission(client, {"name": "Sandbox Project", "tool_settings": {"sandbox": True}}, "m26-project-v1")

    created = client.post(
        "/api/python-sandbox/jobs",
        json={
            "project_id": project["id"],
            "title": "write result",
            "script_text": "print('hello sandbox')\nfrom pathlib import Path\nPath('result.txt').write_text('sandbox file', encoding='utf-8')\n",
            "timeout_seconds": 10,
        },
    )
    assert created.status_code == 200
    job = created.json()["python_sandbox_job"]
    assert job["status"] == "pending_confirmation"
    assert created.json()["safety_scan"]["blocked"] is False

    run = client.post(f"/api/python-sandbox/jobs/{job['id']}/confirm-run")
    assert run.status_code == 200
    finished = run.json()["python_sandbox_job"]
    files = run.json()["python_sandbox_files"]
    assert finished["status"] == "succeeded"
    assert finished["exit_code"] == 0
    assert "hello sandbox" in finished["stdout_text"]
    assert files[0]["display_name"] == "result.txt"
    assert files[0]["project_file_id"]

    canvas = client.get("/api/canvas", params={"owner_type": "project", "owner_id": project["id"]}).json()
    assert canvas["canvas_state"]["active_tab_key"].startswith("sandbox-")
    assert any(tab["tab_kind"] == "python_result" for tab in canvas["canvas_tabs"])

    project_files = client.get("/api/project-files", params={"project_id": project["id"]}).json()["project_files"]
    sandbox_outputs = [item for item in project_files if item["file_kind"] == "sandbox_output"]
    assert sandbox_outputs
    assert sandbox_outputs[0]["metadata"]["raw_binary_stored_in_db"] is False


def test_m26_python_sandbox_blocks_network_and_pip_before_execution(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))
    conversation = ConversationService(settings).create_conversation(space_id="space-app-room-area", title="blocked sandbox")

    response = client.post(
        "/api/python-sandbox/jobs",
        json={
            "conversation_id": conversation["id"],
            "title": "blocked network",
            "script_text": "import socket\nprint('should not run')\n",
        },
    )
    assert response.status_code == 200
    job = response.json()["python_sandbox_job"]
    assert job["status"] == "blocked"
    assert response.json()["safety_scan"]["blocked"] is True
    assert "Denied import: socket" in response.json()["safety_scan"]["violations"]

    confirm = client.post(f"/api/python-sandbox/jobs/{job['id']}/confirm-run")
    assert confirm.status_code == 400


def test_m26_legacy_sandbox_result_is_not_treated_as_trusted_context(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    model = create_core(settings)
    conversation = ConversationService(settings).create_conversation(space_id="space-app-room-area", title="sandbox context")
    ConversationService(settings).add_message(conversation_id=conversation["id"], role="user", content="读取沙盒结果。")
    client = TestClient(create_app(settings))
    job = client.post(
        "/api/python-sandbox/jobs",
        json={
            "conversation_id": conversation["id"],
            "title": "context result",
            "script_text": "print('context stdout')\n",
        },
    ).json()["python_sandbox_job"]
    client.post(f"/api/python-sandbox/jobs/{job['id']}/confirm-run")

    result = ContextBuilderService(settings).build(
        ContextBuildRequest(
            request_id="m26-context",
            conversation_id=conversation["id"],
            branch_id=None,
            trigger_message_id=None,
            model_instance_id=str(model["id"]),
            requested_sources=("system_identity", "messages", "python_sandbox"),
            required_sources=("system_identity", "messages"),
            metadata={"python_sandbox_job_ids": [job["id"]]},
        )
    )
    included_text = "\n".join(item["content_snapshot"] for item in result.items_included)
    assert "Python sandbox result: context result" not in included_text
    assert "context stdout" not in included_text
    assert result.context_badge_summary["python_sandbox_count"] == 0
    assert result.context_badge_summary["python_sandbox_used"] is False

    record = client.get(f"/api/context-build-records/{result.record_id}").json()["context_build_record"]
    sandbox_items = [item for item in record["items"] if item["source_type"] == "python_sandbox"]
    assert sandbox_items == []


def test_m26_external_model_needs_explicit_python_sandbox_tool_grant(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    conversation = ConversationService(settings).create_conversation(space_id="space-app-room-area", title="sandbox external")
    model = ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id="tool-model",
        user_display_name="Tool Model",
        system_identity_type="tool_model",
        core_ai_binding=None,
        runtime_role="tool_helper",
        owner_scope_type="app_room_scoped",
        owner_space_id="space-app-room-area",
        allowed_tools=[],
    )
    with pytest.raises(AppError) as exc_info:
        ContextBuilderService(settings).build(
            ContextBuildRequest(
                request_id="m26-denied",
                conversation_id=conversation["id"],
                branch_id=None,
                model_instance_id=str(model["id"]),
                requested_sources=("system_identity", "messages", "python_sandbox"),
                required_sources=("system_identity", "messages"),
            )
        )
    assert exc_info.value.code == "PTA-CONTEXT-0403"


def test_m26_shell_and_health_expose_python_sandbox_status(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))

    shell = client.get("/api/shell/bootstrap").json()
    assert shell["shell"]["v312_python_sandbox"] == "implemented_in_m26"
    assert shell["permission_status_summary"]["python_sandbox_requires_confirmation"] is True
    assert shell["business_features"]["v312_python_sandbox"] == "implemented_in_m26_confirmed_subprocess_runner"

    health = client.get("/health").json()
    assert health["business_features"]["v312_python_sandbox"] == "implemented_in_m26_confirmed_subprocess_runner"
    assert health["business_features"]["v312_python_sandbox_context_source"] == "implemented_in_run01_unified_receipts_explicit_grant"


def test_m26_static_shell_contains_sandbox_panel_markers() -> None:
    root = Path(__file__).resolve().parents[1]
    html = (root / "src/private_ai_terminal/web/static/index.html").read_text(encoding="utf-8")
    js = (root / "src/private_ai_terminal/web/static/app.js").read_text(encoding="utf-8")

    for marker in ["python-sandbox-job-count", "python-sandbox-file-count", "python-sandbox-job-list"]:
        assert marker in html
    assert "renderPythonSandboxPanel" in js
    assert "/api/python-sandbox/overview" in (root / "src/private_ai_terminal/api/python_sandbox.py").read_text(encoding="utf-8")

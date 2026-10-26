from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.cli.contracts import CliOrchestratorAction
from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.services.conversation_service import ConversationService
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.model_instance_service import ModelInstanceService
from private_ai_terminal.services.tui_capability_manifest_service import (
    TUI_MANIFEST_POLICY_VERSION,
    TuiCapabilityManifestService,
)


def make_settings(tmp_path: Path) -> Settings:
    settings = Settings(app_env="test", data_dir=tmp_path / "data", cli_runtime_kind="fake")
    DatabaseService(settings).upgrade()
    return settings


def create_core_model(settings: Settings) -> dict:
    return ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id="gpt-tui01",
        user_display_name="TUI01 Core",
        system_identity_type="core_ai",
        core_ai_binding="gpt",
        runtime_role="main_chat",
        owner_scope_type="global",
        is_default_for_binding=True,
    )


def add_conversation(settings: Settings, *, space_id: str, title: str) -> dict:
    conversation = ConversationService(settings).create_conversation(space_id=space_id, title=title)
    ConversationService(settings).add_message(
        conversation_id=str(conversation["id"]), role="user", content="Inspect only the authorized workspace."
    )
    return conversation


def create_task(
    client: TestClient,
    *,
    conversation: dict,
    model: dict,
    workspace: Path,
    action: str = "describe",
    project_id: str | None = None,
    user_confirmed_workspace: bool = False,
) -> dict:
    payload = {
        "conversation_id": conversation["id"],
        "model_instance_id": model["id"],
        "task_summary": "Inspect only the authorized workspace.",
        "action": action,
        "workspace_root": str(workspace),
        "runtime_kind": "fake",
        "user_confirmed_workspace": user_confirmed_workspace,
    }
    if project_id is not None:
        payload["project_id"] = project_id
    response = client.post("/api/cli-orchestrator/tasks", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def session_manifest(client: TestClient, task_bundle: dict) -> dict:
    session_id = task_bundle["cli_orchestrator_task"]["cli_session_id"]
    response = client.get(f"/api/cli/sessions/{session_id}")
    assert response.status_code == 200, response.text
    return response.json()["cli_session"]["capability_manifest"]


def test_tui01_overview_and_root_scope_manifest_are_backend_owned(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    client = TestClient(create_app(settings))
    overview = client.get("/api/cli-orchestrator/overview")
    assert overview.status_code == 200
    assert overview.json()["tui_manifest_policy_version"] == TUI_MANIFEST_POLICY_VERSION
    assert overview.json()["tui_contract"]["same_runtime_different_scope_manifest"] is True
    assert overview.json()["tui_contract"]["final_tui_appearance"] is False

    model = create_core_model(settings)
    conversation = add_conversation(settings, space_id="space-core-gpt-mainline", title="Root TUI")
    workspace = tmp_path / "root-workspace"
    workspace.mkdir()
    bundle = create_task(
        client,
        conversation=conversation,
        model=model,
        workspace=workspace,
        action="propose_patch",
        user_confirmed_workspace=True,
    )
    manifest = session_manifest(client, bundle)
    contract = manifest["tui_contract"]
    assert manifest["manifest_policy_version"] == TUI_MANIFEST_POLICY_VERSION
    assert contract["profile"] == "root_tui"
    assert contract["scope_type"] == "root_chat"
    assert contract["scope_capabilities"]["room.create"] == "control_plane_route_only"
    assert contract["scope_capabilities"]["command.execute_confirmed"] == "unavailable_in_tui01"
    assert contract["runtime_operations"] == [
        "workspace.list",
        "workspace.patch_propose",
        "workspace.read",
    ]
    assert manifest["allowed_operations"] == contract["runtime_operations"]
    assert contract["authority_grant"] is False
    assert contract["command_execution_enabled"] is False
    assert contract["direct_workspace_write_enabled"] is False
    TuiCapabilityManifestService().verify_session_manifest(manifest)


def test_room_and_project_use_distinct_restricted_profiles(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    model = create_core_model(settings)
    room_workspace = tmp_path / "room-workspace"
    room_workspace.mkdir()
    project_workspace = tmp_path / "project-workspace"
    project_workspace.mkdir()
    with SQLiteUnitOfWork(settings.database_path) as uow:
        assert uow.spaces is not None
        assert uow.projects is not None
        assert uow.project_conversation_links is not None
        room_id = uow.spaces.create(
            parent_id="space-app-room-area",
            space_type="app_room",
            app_type="tui01-room",
            name="TUI01 Room",
            metadata={"cli_workspace_root": str(room_workspace.resolve())},
        )
        project = uow.projects.create(
            name="TUI01 Project",
            default_space_id=room_id,
            tool_settings={"cli_workspace_root": str(project_workspace.resolve())},
        )
        uow.commit()
    room_conversation = add_conversation(settings, space_id=room_id, title="Room TUI")
    project_conversation = add_conversation(settings, space_id=room_id, title="Project TUI")
    with SQLiteUnitOfWork(settings.database_path) as uow:
        assert uow.project_conversation_links is not None
        uow.project_conversation_links.link(
            project_id=str(project["id"]), conversation_id=str(project_conversation["id"])
        )
        uow.commit()

    client = TestClient(create_app(settings))
    room_bundle = create_task(
        client, conversation=room_conversation, model=model, workspace=room_workspace, action="describe"
    )
    project_bundle = create_task(
        client,
        conversation=project_conversation,
        model=model,
        workspace=project_workspace,
        action="propose_patch",
        project_id=str(project["id"]),
    )
    room_manifest = session_manifest(client, room_bundle)
    project_manifest = session_manifest(client, project_bundle)
    room_contract = room_manifest["tui_contract"]
    project_contract = project_manifest["tui_contract"]

    assert room_contract["profile"] == "room_tui_restricted"
    assert room_contract["workspace_binding_source"] == "room_binding"
    assert "room.create" in room_contract["denied_capabilities"]
    assert "global_skill.install" in room_contract["denied_capabilities"]
    assert room_contract["other_room_content_forwarded"] is False
    assert project_contract["profile"] == "project_tui_restricted"
    assert project_contract["workspace_binding_source"] == "project_binding"
    assert project_contract["project_id"] == project["id"]
    assert "capability.bind" in project_contract["denied_capabilities"]
    assert room_manifest["manifest_sha256"] != project_manifest["manifest_sha256"]
    TuiCapabilityManifestService().verify_session_manifest(room_manifest)
    TuiCapabilityManifestService().verify_session_manifest(project_manifest)


def test_public_cli_session_payload_cannot_forge_tui_contract(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    client = TestClient(create_app(settings))
    workspace = tmp_path / "legacy-cli"
    workspace.mkdir()
    response = client.post(
        "/api/cli/sessions",
        json={
            "workspace_root": str(workspace),
            "caller_space_id": "space-root",
            "runtime_kind": "fake",
            "capability_manifest": {
                "manifest_policy_version": "forged",
                "manifest_sha256": "0" * 64,
                "tui_contract": {"authority_grant": True, "command_execution_enabled": True},
                "allowed_operations": ["workspace.list", "workspace.read"],
            },
        },
    )
    assert response.status_code == 200, response.text
    manifest = response.json()["cli_session"]["capability_manifest"]
    assert "manifest_policy_version" not in manifest
    assert "manifest_sha256" not in manifest
    assert "tui_contract" not in manifest
    assert "manifest_policy_version" not in manifest["caller_extensions"]
    assert "tui_contract" not in manifest["caller_extensions"]


def test_tampered_tui_manifest_is_rejected_before_runtime_execution(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    client = TestClient(create_app(settings))
    model = create_core_model(settings)
    conversation = add_conversation(settings, space_id="space-core-gpt-mainline", title="Tamper")
    workspace = tmp_path / "tamper-workspace"
    workspace.mkdir()
    bundle = create_task(
        client,
        conversation=conversation,
        model=model,
        workspace=workspace,
        user_confirmed_workspace=True,
    )
    session_id = str(bundle["cli_orchestrator_task"]["cli_session_id"])
    with SQLiteUnitOfWork(settings.database_path) as uow:
        row = uow.connection.execute(
            "SELECT capability_manifest_json FROM cli_sessions WHERE id = ?", (session_id,)
        ).fetchone()
        assert row is not None
        manifest = json.loads(str(row["capability_manifest_json"]))
        manifest["tui_contract"]["command_execution_enabled"] = True
        uow.connection.execute(
            "UPDATE cli_sessions SET capability_manifest_json = ? WHERE id = ?",
            (json.dumps(manifest, sort_keys=True), session_id),
        )
        uow.commit()
    response = client.post(
        f"/api/cli/sessions/{session_id}/runs",
        json={"task": "This must not execute.", "mode": "read_only"},
    )
    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "PTA-TUI-MANIFEST-1001"


def test_rehashed_policy_relaxation_is_rejected(tmp_path: Path) -> None:
    service = TuiCapabilityManifestService()
    overlay = service.build_overlay(
        scope_type="room",
        workspace_root=str(tmp_path),
        workspace_binding_source="room_binding",
        action=CliOrchestratorAction.DESCRIBE,
    )
    contract = dict(overlay["tui_contract"])
    contract["denied_capabilities"] = []
    overlay["tui_contract"] = contract
    overlay["manifest_sha256"] = service._digest(TUI_MANIFEST_POLICY_VERSION, contract)
    manifest = {
        "workspace_root": str(tmp_path),
        "allowed_operations": ["workspace.list", "workspace.read"],
        "formal_write_mode": "change_set_then_pending_change",
        **overlay,
    }
    try:
        service.verify_session_manifest(manifest)
    except Exception as error:
        assert getattr(error, "code", None) == "PTA-TUI-MANIFEST-1001"
    else:
        raise AssertionError("A rehashed, policy-relaxed TUI manifest was accepted")


def test_rehashed_scope_binding_source_change_is_rejected(tmp_path: Path) -> None:
    service = TuiCapabilityManifestService()
    overlay = service.build_overlay(
        scope_type="room",
        workspace_root=str(tmp_path),
        workspace_binding_source="room_binding",
        action=CliOrchestratorAction.DESCRIBE,
    )
    contract = dict(overlay["tui_contract"])
    contract["workspace_binding_source"] = "user_confirmed"
    overlay["tui_contract"] = contract
    overlay["manifest_sha256"] = service._digest(TUI_MANIFEST_POLICY_VERSION, contract)
    manifest = {
        "workspace_root": str(tmp_path),
        "allowed_operations": ["workspace.list", "workspace.read"],
        "formal_write_mode": "change_set_then_pending_change",
        **overlay,
    }
    try:
        service.verify_session_manifest(manifest)
    except Exception as error:
        assert getattr(error, "code", None) == "PTA-TUI-MANIFEST-1001"
    else:
        raise AssertionError("A rehashed cross-scope binding source was accepted")

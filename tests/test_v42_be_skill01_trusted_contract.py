from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.context_builder.contracts import ContextBuildRequest
from private_ai_terminal.context_builder.service import ContextBuilderService
from private_ai_terminal.db.connection import close_quietly, connect_sqlite
from private_ai_terminal.db.migration_runner import MigrationRunner
from private_ai_terminal.services.conversation_service import ConversationService
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.model_instance_service import ModelInstanceService

LATEST = "20260801_0039_v42_worldbook_contracts"
PREVIOUS = "20260801_0038_v42_skill_contracts"


def make_settings(tmp_path: Path, *, development: bool = False) -> Settings:
    settings = Settings(
        app_env="development" if development else "test",
        data_dir=tmp_path / "data",
        debug=False,
        local_session_secret="skill01-" + "local-session-material-0001",
    )
    DatabaseService(settings).upgrade()
    return settings


def make_client(tmp_path: Path) -> tuple[Settings, TestClient]:
    settings = make_settings(tmp_path, development=True)
    client = TestClient(create_app(settings))
    assert client.get("/").status_code == 200
    return settings, client


def apply_pending(client: TestClient, response, *, result_key: str) -> dict[str, Any]:
    assert response.status_code == 200, response.text
    pending_id = response.json()["pending_change"]["id"]
    confirmed = client.post(f"/api/pending-changes/{pending_id}/confirm", json={})
    assert confirmed.status_code == 200, confirmed.text
    applied = client.post(f"/api/pending-changes/{pending_id}/apply", json={})
    assert applied.status_code == 200, applied.text
    return applied.json()["pending_change"]["apply_result"][result_key]


def create_room(client: TestClient, name: str) -> dict[str, Any]:
    proposal = client.post(
        "/api/spaces",
        headers={"X-Idempotency-Key": f"skill01-room:{name}"},
        json={"parent_id": "space-app-room-area", "space_type": "app_room", "name": name},
    )
    return apply_pending(client, proposal, result_key="space")


def create_core(settings: Settings, *, upstream: str = "skill01-core", allowed_tools: list[str] | None = None) -> dict[str, Any]:
    return ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id=upstream,
        user_display_name="SKILL01 Core",
        system_identity_type="core_ai" if allowed_tools is None else "room_external_model",
        core_ai_binding="gpt" if allowed_tools is None else None,
        runtime_role="main_chat",
        owner_scope_type="global",
        is_default_for_binding=allowed_tools is None,
        allowed_tools=allowed_tools or [],
    )


def create_skill(client: TestClient, *, key: str = "research_brief") -> dict[str, Any]:
    proposal = client.post(
        "/api/skills/definitions",
        headers={"X-Idempotency-Key": f"skill01:create:{key}"},
        json={
            "skill_key": key,
            "display_name": "Research brief",
            "description": "Prepare a bounded research brief workflow.",
            "prompt_template": "Prepare a brief about {topic} for {audience}.",
            "input_schema": {
                "required": ["topic", "audience"],
                "optional": [],
                "additional_properties": False,
            },
            "steps": [
                {
                    "step_key": "frame",
                    "step_kind": "instruction",
                    "instruction_template": "Define the question about {topic}.",
                    "required": True,
                },
                {
                    "step_key": "read_files",
                    "step_kind": "capability",
                    "capability_key": "project_files",
                    "instruction_template": "Read only explicitly authorized project files for {topic}.",
                    "required": True,
                },
            ],
            "metadata": {"test": "skill01"},
        },
    )
    return apply_pending(client, proposal, result_key="skill_definition")


def mount_capability(client: TestClient, *, space_id: str, capability_key: str, idem: str) -> dict[str, Any]:
    proposal = client.post(
        f"/api/capabilities/spaces/{space_id}/bindings",
        headers={"X-Idempotency-Key": idem},
        json={"capability_key": capability_key, "binding_policy": {"source": "skill01-test"}},
    )
    return apply_pending(client, proposal, result_key="binding")


def mount_skill(client: TestClient, *, space_id: str, skill_key: str, idem: str) -> dict[str, Any]:
    proposal = client.post(
        f"/api/skills/spaces/{space_id}/bindings",
        headers={"X-Idempotency-Key": idem},
        json={"skill_key": skill_key, "binding_policy": {"source": "skill01-test"}},
    )
    return apply_pending(client, proposal, result_key="skill_binding")


def select(client: TestClient, *, space_id: str, turn_id: str, keys: list[str]) -> None:
    response = client.put(
        f"/api/capabilities/turns/{turn_id}/selection",
        json={"space_id": space_id, "capability_keys": keys},
    )
    assert response.status_code == 200, response.text


def test_skill01_migration_is_latest_reversible_and_marks_runtime_available(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    assert DatabaseService(settings).status()["current_version"] == LATEST
    connection = connect_sqlite(settings.database_path)
    try:
        tables = {row["name"] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        registry = connection.execute(
            "SELECT lifecycle_state, enabled, metadata_json FROM capability_registry WHERE capability_key='skill_runtime'"
        ).fetchone()
    finally:
        close_quietly(connection)
    assert {"skill_definitions", "skill_versions", "space_skill_bindings", "skill_runs"} <= tables
    assert registry["lifecycle_state"] == "available"
    assert registry["enabled"] == 1
    metadata = json.loads(registry["metadata_json"])
    assert metadata["skill01_versioned_contracts"] == 1
    assert metadata["arbitrary_command_execution"] == 0
    assert metadata["step_capabilities_revalidated"] == 1

    runner = MigrationRunner(settings.database_path)
    assert runner.downgrade_latest_for_restore_drill() == LATEST
    assert runner.status()["current_version"] == PREVIOUS
    assert runner.upgrade() == [LATEST]


def test_skill_definition_and_binding_are_formal_writes_and_root_does_not_inherit_to_room(tmp_path: Path) -> None:
    _, client = make_client(tmp_path)
    skill = create_skill(client)
    assert skill["skill_key"] == "research_brief"
    assert skill["active_version"]["version_number"] == 1
    assert len(skill["active_version"]["contract_hash"]) == 64

    room = create_room(client, "Skill Isolation Room")
    mount_skill(client, space_id="space-root", skill_key="research_brief", idem="skill01:bind-root")
    room_bindings = client.get(f"/api/skills/spaces/{room['id']}/bindings")
    assert room_bindings.status_code == 200, room_bindings.text
    assert room_bindings.json()["skill_bindings"] == []

    assert client.post("/api/session/context/switch", json={"space_id": room["id"]}).status_code == 200
    denied = client.post(
        "/api/skills/definitions",
        headers={"X-Idempotency-Key": "skill01:room-create-denied"},
        json={
            "skill_key": "room_owned_global",
            "display_name": "Denied",
            "prompt_template": "Denied",
            "input_schema": {"required": [], "optional": [], "additional_properties": False},
            "steps": [],
        },
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "PTA-SKILL-SCOPE-0403"


def test_prepare_run_rechecks_runtime_and_every_step_capability(tmp_path: Path) -> None:
    settings, client = make_client(tmp_path)
    model = create_core(settings)
    create_skill(client)
    mount_skill(client, space_id="space-root", skill_key="research_brief", idem="skill01:bind-prepare")
    mount_capability(client, space_id="space-root", capability_key="skill_runtime", idem="skill01:cap-runtime")
    select(client, space_id="space-root", turn_id="skill-turn-blocked", keys=["skill_runtime"])

    blocked = client.post(
        "/api/skills/runs/prepare",
        json={
            "skill_key": "research_brief",
            "space_id": "space-root",
            "turn_id": "skill-turn-blocked",
            "model_instance_id": model["id"],
            "inputs": {"topic": "capability boundaries", "audience": "developers"},
        },
    )
    assert blocked.status_code == 409, blocked.text
    payload = blocked.json()["error"]
    assert payload["code"] == "PTA-SKILL-STEP-0409"
    assert payload["details"]["blocked_steps"][0]["capability_key"] == "project_files"


def test_successful_prepare_freezes_plan_but_does_not_execute_steps_or_auto_grant_context(tmp_path: Path) -> None:
    settings, client = make_client(tmp_path)
    model = create_core(settings)
    create_skill(client)
    mount_skill(client, space_id="space-root", skill_key="research_brief", idem="skill01:bind-success")
    mount_capability(client, space_id="space-root", capability_key="skill_runtime", idem="skill01:runtime-success")
    mount_capability(client, space_id="space-root", capability_key="project_files", idem="skill01:files-success")
    select(
        client,
        space_id="space-root",
        turn_id="skill-turn-ok",
        keys=["skill_runtime", "project_files"],
    )
    response = client.post(
        "/api/skills/runs/prepare",
        json={
            "skill_key": "research_brief",
            "space_id": "space-root",
            "turn_id": "skill-turn-ok",
            "model_instance_id": model["id"],
            "inputs": {"topic": "capability boundaries", "audience": "developers"},
        },
    )
    assert response.status_code == 200, response.text
    bundle = response.json()
    run = bundle["skill_run"]
    receipt = bundle["capability_invocation"]
    frozen = bundle["capability_context_result"]
    assert run["status"] == "prepared"
    assert run["execution_mode"] == "contract_only"
    assert run["tool_execution_count"] == 0
    assert receipt["status"] == "succeeded"
    assert frozen["context_status"] == "available"
    assert "Prepare a brief about capability boundaries for developers." in run["rendered_prompt_text"]
    assert all(step["status"] == "ready" for step in run["step_plan"])
    assert all(step.get("invocation_id") is None for step in run["step_plan"])

    conversation = ConversationService(settings).create_conversation(space_id="space-root", title="skill context")
    before = ContextBuilderService(settings).build(
        ContextBuildRequest(
            request_id="skill01-context-before",
            conversation_id=str(conversation["id"]),
            branch_id=None,
            model_instance_id=str(model["id"]),
            space_id="space-root",
            turn_id="skill-turn-ok",
            requested_sources=("system_identity", "messages", "tool_results"),
            required_sources=("system_identity",),
            metadata={"capability_result_ids": [frozen["id"]]},
        )
    )
    assert not [item for item in before.items_included if item["source_type"] == "tool_results"]

    granted = client.post(f"/api/capabilities/context-results/{frozen['id']}/grant")
    assert granted.status_code == 200, granted.text
    after = ContextBuilderService(settings).build(
        ContextBuildRequest(
            request_id="skill01-context-after",
            conversation_id=str(conversation["id"]),
            branch_id=None,
            model_instance_id=str(model["id"]),
            space_id="space-root",
            turn_id="skill-turn-ok",
            requested_sources=("system_identity", "messages", "tool_results"),
            required_sources=("system_identity",),
            metadata={"capability_result_ids": [frozen["id"]]},
        )
    )
    items = [item for item in after.items_included if item["source_type"] == "tool_results"]
    assert len(items) == 1
    assert "Skill workflow contract" in items[0]["content_snapshot"]
    assert items[0]["metadata"]["capability_key"] == "skill_runtime"


def test_external_model_must_be_allowed_each_step_capability(tmp_path: Path) -> None:
    settings, client = make_client(tmp_path)
    model = create_core(settings, upstream="skill01-external", allowed_tools=["skill_runtime"])
    create_skill(client)
    mount_skill(client, space_id="space-root", skill_key="research_brief", idem="skill01:bind-external")
    mount_capability(client, space_id="space-root", capability_key="skill_runtime", idem="skill01:runtime-external")
    mount_capability(client, space_id="space-root", capability_key="project_files", idem="skill01:files-external")
    select(client, space_id="space-root", turn_id="skill-turn-external", keys=["skill_runtime", "project_files"])
    response = client.post(
        "/api/skills/runs/prepare",
        json={
            "skill_key": "research_brief",
            "space_id": "space-root",
            "turn_id": "skill-turn-external",
            "model_instance_id": model["id"],
            "inputs": {"topic": "external model scope", "audience": "reviewers"},
        },
    )
    assert response.status_code == 409
    assert response.json()["error"]["details"]["blocked_steps"][0]["denial_reasons"] == ["model_not_granted"]


def test_skill_contract_rejects_arbitrary_execution_fields_and_unsafe_templates(tmp_path: Path) -> None:
    _, client = make_client(tmp_path)
    command = client.post(
        "/api/skills/definitions",
        headers={"X-Idempotency-Key": "skill01:reject-command"},
        json={
            "skill_key": "unsafe_command",
            "display_name": "Unsafe",
            "prompt_template": "Do work",
            "input_schema": {"required": [], "optional": [], "additional_properties": False},
            "steps": [
                {
                    "step_key": "shell",
                    "step_kind": "capability",
                    "capability_key": "cli_runtime",
                    "instruction_template": "Do not execute",
                    "command": "rm -rf /",
                }
            ],
        },
    )
    assert command.status_code == 422

    unsafe = client.post(
        "/api/skills/definitions",
        headers={"X-Idempotency-Key": "skill01:reject-template"},
        json={
            "skill_key": "unsafe_template",
            "display_name": "Unsafe template",
            "prompt_template": "Read {topic.__class__}",
            "input_schema": {"required": ["topic"], "optional": [], "additional_properties": False},
            "steps": [],
        },
    )
    assert unsafe.status_code == 400
    assert unsafe.json()["error"]["code"] == "PTA-SKILL-TEMPLATE-1001"


def test_new_versions_are_immutable_and_space_binding_can_pin_an_older_contract(tmp_path: Path) -> None:
    settings, client = make_client(tmp_path)
    model = create_core(settings, upstream="skill01-version-pin")
    created = create_skill(client, key="versioned_brief")
    version_one_id = created["active_version"]["id"]

    pinned = client.post(
        "/api/skills/spaces/space-root/bindings",
        headers={"X-Idempotency-Key": "skill01:pin-v1"},
        json={"skill_key": "versioned_brief", "version_number": 1},
    )
    binding = apply_pending(client, pinned, result_key="skill_binding")
    assert binding["skill_version_id"] == version_one_id
    assert binding["version_number"] == 1

    version_two = client.post(
        "/api/skills/definitions/versioned_brief/versions",
        headers={"X-Idempotency-Key": "skill01:add-v2"},
        json={
            "prompt_template": "Prepare the revised v2 brief about {topic} for {audience}.",
            "input_schema": {
                "required": ["topic", "audience"],
                "optional": [],
                "additional_properties": False,
            },
            "steps": [
                {
                    "step_key": "frame_v2",
                    "step_kind": "instruction",
                    "instruction_template": "Use the revised v2 framing for {topic}.",
                    "required": True,
                }
            ],
            "metadata": {"revision": 2},
        },
    )
    updated = apply_pending(client, version_two, result_key="skill_definition")
    assert updated["active_version"]["version_number"] == 2
    assert updated["active_version"]["id"] != version_one_id

    listed = client.get("/api/skills/spaces/space-root/bindings")
    assert listed.status_code == 200, listed.text
    persisted = listed.json()["skill_bindings"][0]
    assert persisted["skill_version_id"] == version_one_id
    assert persisted["version_number"] == 1

    mount_capability(client, space_id="space-root", capability_key="skill_runtime", idem="skill01:pin-runtime")
    mount_capability(client, space_id="space-root", capability_key="project_files", idem="skill01:pin-files")
    select(client, space_id="space-root", turn_id="skill-version-pin-turn", keys=["skill_runtime", "project_files"])
    prepared = client.post(
        "/api/skills/runs/prepare",
        json={
            "skill_key": "versioned_brief",
            "space_id": "space-root",
            "turn_id": "skill-version-pin-turn",
            "model_instance_id": model["id"],
            "inputs": {"topic": "version pinning", "audience": "reviewers"},
        },
    )
    assert prepared.status_code == 200, prepared.text
    run = prepared.json()["skill_run"]
    assert run["version_number"] == 1
    assert "Prepare a brief about version pinning for reviewers." in run["rendered_prompt_text"]
    assert "revised v2" not in run["rendered_prompt_text"]

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.context_builder.contracts import ContextBuildRequest
from private_ai_terminal.context_builder.service import ContextBuilderService
from private_ai_terminal.db.connection import close_quietly, connect_sqlite
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.services.capability_result_service import CapabilityResultService
from private_ai_terminal.services.capability_service import CapabilityService
from private_ai_terminal.services.conversation_service import ConversationService
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.model_instance_service import ModelInstanceService

LATEST = "20260801_0039_v42_worldbook_contracts"


def make_settings(tmp_path: Path) -> Settings:
    settings = Settings(
        app_env="development",
        data_dir=tmp_path,
        debug=False,
        **{"local_session_secret": "ctx01-local-session-signing-material-0001"},
    )
    DatabaseService(settings).upgrade()
    return settings


def apply_pending(client: TestClient, response, *, result_key: str) -> dict:
    assert response.status_code == 200, response.text
    pending_id = response.json()["pending_change"]["id"]
    confirmed = client.post(f"/api/pending-changes/{pending_id}/confirm", json={})
    assert confirmed.status_code == 200, confirmed.text
    applied = client.post(f"/api/pending-changes/{pending_id}/apply", json={})
    assert applied.status_code == 200, applied.text
    return applied.json()["pending_change"]["apply_result"][result_key]


def mount_and_select(client: TestClient, *, capability_key: str, turn_id: str) -> None:
    proposal = client.post(
        "/api/capabilities/spaces/space-root/bindings",
        headers={"X-Idempotency-Key": f"ctx01-mount:{capability_key}"},
        json={"capability_key": capability_key, "binding_policy": {"source": "ctx01-test"}},
    )
    apply_pending(client, proposal, result_key="binding")
    selected = client.put(
        f"/api/capabilities/turns/{turn_id}/selection",
        json={"space_id": "space-root", "capability_keys": [capability_key]},
    )
    assert selected.status_code == 200, selected.text


def create_core(settings: Settings) -> dict:
    return ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id="ctx01-core",
        user_display_name="CTX01 Core",
        system_identity_type="core_ai",
        core_ai_binding="gpt",
        runtime_role="main_chat",
        owner_scope_type="global",
    )


def create_conversation(settings: Settings) -> dict:
    conversation = ConversationService(settings).create_conversation(space_id="space-root", title="CTX01")
    ConversationService(settings).add_message(
        conversation_id=str(conversation["id"]), role="user", content="Use the explicitly granted tool result."
    )
    return conversation


def create_frozen_result(
    settings: Settings,
    *,
    model_id: str,
    turn_id: str,
    content: str = "Frozen capability result body.",
) -> dict:
    invocation = CapabilityService(settings).start_invocation(
        capability_key="project_files",
        space_id="space-root",
        turn_id=turn_id,
        model_instance_id=model_id,
        actor_type="system",
        input_data={"operation": "read", "item_count": 1},
    )
    CapabilityService(settings).finish_invocation(
        str(invocation["id"]),
        status="succeeded",
        output_data={"status": "ok", "result_count": 1},
    )
    return CapabilityResultService(settings).register_result(
        invocation_id=str(invocation["id"]),
        source_type="project_file_snapshot",
        source_id="file-version-ctx01",
        source_version_id="v1",
        context_text=content,
        context={"display_name": "ctx01.txt", "send_granularity": "summary"},
    )


def test_ctx01_migration_creates_unified_result_table(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    assert DatabaseService(settings).status()["current_version"] == LATEST
    connection = connect_sqlite(settings.database_path)
    try:
        tables = {row["name"] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        close_quietly(connection)
    assert "capability_context_results" in tables


def test_ctx01_result_requires_succeeded_invocation_and_is_immutable(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    client = TestClient(create_app(settings))
    assert client.get("/").status_code == 200
    model = create_core(settings)
    mount_and_select(client, capability_key="project_files", turn_id="turn-immutable")
    invocation = CapabilityService(settings).start_invocation(
        capability_key="project_files",
        space_id="space-root",
        turn_id="turn-immutable",
        model_instance_id=str(model["id"]),
    )
    with pytest.raises(AppError) as running_error:
        CapabilityResultService(settings).register_result(
            invocation_id=str(invocation["id"]),
            source_type="project_file_snapshot",
            source_id="file-1",
            context_text="not finished",
        )
    assert running_error.value.code == "PTA-CTX-RESULT-0409"
    CapabilityService(settings).finish_invocation(str(invocation["id"]), status="succeeded")
    first = CapabilityResultService(settings).register_result(
        invocation_id=str(invocation["id"]),
        source_type="project_file_snapshot",
        source_id="file-1",
        context_text="frozen",
    )
    same = CapabilityResultService(settings).register_result(
        invocation_id=str(invocation["id"]),
        source_type="project_file_snapshot",
        source_id="file-1",
        context_text="frozen",
    )
    assert same["id"] == first["id"]
    with pytest.raises(AppError) as changed_error:
        CapabilityResultService(settings).register_result(
            invocation_id=str(invocation["id"]),
            source_type="project_file_snapshot",
            source_id="file-1",
            context_text="changed after freeze",
        )
    assert changed_error.value.code == "PTA-CTX-RESULT-0409"


def test_ctx01_context_requires_explicit_id_grant_same_space_turn_and_model(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    client = TestClient(create_app(settings))
    assert client.get("/").status_code == 200
    model = create_core(settings)
    conversation = create_conversation(settings)
    turn_id = "turn-context-result"
    mount_and_select(client, capability_key="project_files", turn_id=turn_id)
    result = create_frozen_result(settings, model_id=str(model["id"]), turn_id=turn_id)

    def build(*, selected_ids: list[str], selected_turn: str, selected_model: str | None = None):
        return ContextBuilderService(settings).build(
            ContextBuildRequest(
                request_id=f"ctx01-build:{selected_turn}:{len(selected_ids)}",
                conversation_id=str(conversation["id"]),
                branch_id=None,
                model_instance_id=selected_model or str(model["id"]),
                space_id="space-root",
                turn_id=selected_turn,
                requested_sources=("system_identity", "messages", "tool_results"),
                required_sources=("system_identity", "messages"),
                metadata={"capability_result_ids": selected_ids},
            )
        )

    assert build(selected_ids=[str(result["id"])], selected_turn=turn_id).context_badge_summary["tool_result_count"] == 0
    granted = client.post(f"/api/capabilities/results/{result['id']}/grant-context")
    assert granted.status_code == 200, granted.text
    assert granted.json()["capability_context_result"]["context_status"] == "granted"

    no_selection = build(selected_ids=[], selected_turn=turn_id)
    assert no_selection.context_badge_summary["tool_result_count"] == 0
    wrong_turn = build(selected_ids=[str(result["id"])], selected_turn="other-turn")
    assert wrong_turn.context_badge_summary["tool_result_count"] == 0

    included = build(selected_ids=[str(result["id"])], selected_turn=turn_id)
    tool_items = [item for item in included.items_included if item["source_type"] == "tool_results"]
    assert len(tool_items) == 1
    assert tool_items[0]["content_snapshot"] == "Frozen capability result body."
    assert tool_items[0]["metadata"]["explicit_result_selection"] is True
    assert tool_items[0]["metadata"]["context_status"] == "granted"
    assert tool_items[0]["metadata"]["invocation_status"] == "succeeded"
    assert tool_items[0]["metadata"]["permission_grant"] is False

    other_model = create_core(settings)
    wrong_model = build(
        selected_ids=[str(result["id"])], selected_turn=turn_id, selected_model=str(other_model["id"])
    )
    assert wrong_model.context_badge_summary["tool_result_count"] == 0

    revoked = client.post(f"/api/capabilities/results/{result['id']}/revoke-context")
    assert revoked.status_code == 200, revoked.text
    assert build(selected_ids=[str(result["id"])], selected_turn=turn_id).context_badge_summary["tool_result_count"] == 0


def test_ctx01_context_receipt_is_frozen_in_ctx_record(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    client = TestClient(create_app(settings))
    assert client.get("/").status_code == 200
    model = create_core(settings)
    conversation = create_conversation(settings)
    turn_id = "turn-record"
    mount_and_select(client, capability_key="project_files", turn_id=turn_id)
    result = create_frozen_result(settings, model_id=str(model["id"]), turn_id=turn_id, content="Receipt snapshot.")
    assert client.post(f"/api/capabilities/results/{result['id']}/grant-context").status_code == 200
    build = ContextBuilderService(settings).build(
        ContextBuildRequest(
            request_id="ctx01-record",
            conversation_id=str(conversation["id"]),
            branch_id=None,
            model_instance_id=str(model["id"]),
            space_id="space-root",
            turn_id=turn_id,
            requested_sources=("system_identity", "messages", "tool_results"),
            required_sources=("system_identity", "messages"),
            metadata={"capability_result_ids": [result["id"]]},
        )
    )
    record = ContextBuilderService(settings).get_internal_record(build.record_id)
    assert record["snapshot"]["turn_id"] == turn_id
    item = next(item for item in record["items"] if item["source_type"] == "tool_results")
    assert item["content_snapshot"] == "Receipt snapshot."
    assert item["metadata"]["capability_context_result_id"] == result["id"]
    assert item["metadata"]["context_hash"] == result["context_hash"]

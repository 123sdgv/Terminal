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


def upgrade(tmp_path: Path) -> Settings:
    settings = Settings(app_env="test", data_dir=tmp_path, debug=False)
    DatabaseService(settings).upgrade()
    return settings


def create_core(settings: Settings, binding: str = "gpt") -> dict:
    return ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id=f"{binding}-alive-test",
        user_display_name=f"{binding.upper()} Alive Test",
        system_identity_type="core_ai",
        core_ai_binding=binding,
        runtime_role="main_chat",
        owner_scope_type="global",
        is_default_for_binding=True,
    )


def test_m30_signal_edge_and_activation_are_explainable_not_permission_grants(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))
    first = client.post(
        "/api/memory/cards/candidates",
        json={
            "owner_scope": "public_core",
            "title": "First alive memory",
            "summary": "First memory summary.",
            "content": "First memory details.",
        },
    ).json()["memory_card"]
    second = client.post(
        "/api/memory/cards/candidates",
        json={
            "owner_scope": "public_core",
            "title": "Second alive memory",
            "summary": "Second memory summary.",
            "content": "Second memory details.",
        },
    ).json()["memory_card"]

    patched = client.patch(
        f"/api/memory-cards/{first['id']}/signal",
        json={
            "signal_importance": 8,
            "signal_valence": 0.4,
            "signal_arousal": 0.7,
            "signal_emotion_tags": ["focused"],
            "memory_life_state": "active",
            "anchor_flag": True,
            "why_remembered": "User marked it as a stable project anchor.",
        },
    )
    assert patched.status_code == 200
    assert patched.json()["memory_card"]["signal_importance"] == 8
    assert patched.json()["memory_card"]["anchor_flag"] is True

    edge_response = client.post(
        "/api/memory-edges",
        json={
            "source_memory_id": first["id"],
            "target_memory_id": second["id"],
            "edge_type": "semantic",
            "weight": 2.0,
            "source_layer": "space_memory",
            "target_layer": "space_memory",
            "created_reason": "The two memories discuss the same local project.",
        },
    )
    assert edge_response.status_code == 200
    edge = edge_response.json()["memory_edge"]
    assert edge["metadata"]["permission_grant"] is False

    reinforced = client.post(f"/api/memory-edges/{edge['id']}/reinforce")
    assert reinforced.json()["memory_edge"]["reinforcement_count"] == 1
    assert reinforced.json()["memory_edge"]["weight"] > edge["weight"]

    activation = client.post(
        "/api/memory-activation-logs",
        json={
            "memory_id": first["id"],
            "activation_type": "shown_as_candidate",
            "sent_granularity": "summary",
            "recall_reason": {"reason": "manual debug panel"},
        },
    ).json()["memory_activation_log"]
    assert activation["recall_reason"]["activation_is_truth_signal"] is False

    overview = client.get("/api/alive-memory/overview").json()
    assert overview["counts"]["memory_edges"] == 1
    assert overview["counts"]["memory_activation_logs"] == 1
    assert overview["boundaries"]["edges_grant_permissions"] is False


def test_m30_context_builder_includes_state_digest_and_core_private_corridor_notes(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    model = create_core(settings, "gpt")
    conversation = ConversationService(settings).create_conversation(space_id="space-app-room-area", title="alive context")
    ConversationService(settings).add_message(conversation_id=conversation["id"], role="user", content="继续这个项目。")
    client = TestClient(create_app(settings))
    digest = client.post(
        "/api/state-digests",
        json={
            "digest_type": "space_state",
            "owner_type": "space",
            "owner_id": "space-app-room-area",
            "title": "Space working state",
            "content_text": "This room is currently testing minimal alive memory.",
            "source_snapshot": {"source_count": 1},
        },
    ).json()["state_digest"]
    note = client.post(
        "/api/corridor-notes",
        json={
            "core_ai_binding": "gpt",
            "note_text": "Remember that the next window should continue from M30 minimal alive memory.",
            "importance": 7,
        },
    ).json()["corridor_note"]

    result = ContextBuilderService(settings).build(
        ContextBuildRequest(
            request_id="m30-alive-context",
            conversation_id=conversation["id"],
            branch_id=None,
            model_instance_id=str(model["id"]),
            requested_sources=("system_identity", "messages", "state_digest", "corridor_notes"),
            required_sources=("system_identity", "messages"),
            metadata={"state_digest_ids": [digest["id"]], "corridor_note_ids": [note["id"]]},
        )
    )
    text = "\n".join(item["content_snapshot"] for item in result.items_included)
    assert "State digest: Space working state" in text
    assert "derived context, not a formal fact" in text
    assert "Corridor note for gpt" in text
    assert result.context_badge_summary["state_digest_count"] == 1
    assert result.context_badge_summary["corridor_note_count"] == 1
    assert result.context_badge_summary["alive_memory_used"] is True

    record = client.get(f"/api/context-build-records/{result.record_id}").json()["context_build_record"]
    digest_items = [item for item in record["items"] if item["source_type"] == "state_digest"]
    corridor_items = [item for item in record["items"] if item["source_type"] == "corridor_notes"]
    assert digest_items[0]["metadata"]["derived_not_fact"] is True
    assert corridor_items[0]["metadata"]["core_private"] is True


def test_m30_non_core_model_cannot_read_corridor_notes(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    conversation = ConversationService(settings).create_conversation(space_id="space-app-room-area", title="corridor denied")
    model = ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id="external-alive-test",
        user_display_name="External Alive Test",
        system_identity_type="room_external_model",
        core_ai_binding=None,
        runtime_role="creative_assistant",
        owner_scope_type="app_room_scoped",
        owner_space_id="space-app-room-area",
        allowed_tools=["state_digest"],
    )
    client = TestClient(create_app(settings))
    client.post(
        "/api/corridor-notes",
        json={"core_ai_binding": "gpt", "note_text": "Private GPT corridor only."},
    )
    with pytest.raises(AppError) as exc_info:
        ContextBuilderService(settings).build(
            ContextBuildRequest(
                request_id="m30-corridor-denied",
                conversation_id=conversation["id"],
                branch_id=None,
                model_instance_id=str(model["id"]),
                requested_sources=("system_identity", "messages", "corridor_notes"),
                required_sources=("system_identity", "messages"),
            )
        )
    assert exc_info.value.code == "PTA-CONTEXT-0403"


def test_m30_shell_and_health_expose_alive_memory_status(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))
    health = client.get("/health").json()
    assert health["business_features"]["v311_alive_memory_minimal"] == "implemented_in_m30"
    shell = client.get("/api/shell/bootstrap").json()
    assert shell["shell"]["v311_alive_memory_minimal"] == "implemented_in_m30"
    assert shell["permission_status_summary"]["memory_edges_grant_permissions"] is False

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.context_builder.contracts import ContextBuildRequest
from private_ai_terminal.context_builder.service import ContextBuilderService
from private_ai_terminal.db.connection import close_quietly, connect_sqlite
from private_ai_terminal.services.conversation_service import ConversationService
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.memory_service import MemoryService
from private_ai_terminal.services.model_instance_service import ModelInstanceService
from private_ai_terminal.services.pending_change_service import PendingChangeService
from private_ai_terminal.services.public_memory_service import PublicMemoryService
from private_ai_terminal.services.space_service import SpaceService

LATEST_M12 = "20260801_0039_v42_worldbook_contracts"


def make_settings(tmp_path: Path) -> Settings:
    return Settings(app_env="test", data_dir=tmp_path, debug=False)


def upgrade(tmp_path: Path) -> Settings:
    settings = make_settings(tmp_path)
    DatabaseService(settings).upgrade()
    return settings


def create_model(settings: Settings, *, identity_type: str = "core_ai", core: str | None = "gpt", runtime_role: str | None = None) -> dict:
    return ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id=f"{core or identity_type}-fake",
        user_display_name=f"{identity_type} model",
        system_identity_type=identity_type,
        core_ai_binding=core if identity_type == "core_ai" else None,
        runtime_role=runtime_role or ("main_chat" if identity_type == "core_ai" else "creative_assistant"),
        owner_scope_type="global" if identity_type == "core_ai" else "app_room_scoped",
        owner_space_id=None if identity_type == "core_ai" else "space-app-room-area",
        is_default_for_binding=identity_type == "core_ai",
    )


def create_scope(settings: Settings, *, memory_mode: int = 3) -> str:
    app_room = SpaceService(settings).create_space(
        parent_id="space-app-room-area",
        space_type="app_room",
        name="M12 Public Memory Room",
        default_memory_mode=memory_mode,
    )
    return str(app_room["id"])


def create_active_public_memory(settings: Settings, *, title: str = "BGE public memory", summary: str = "BGE retrieves stable project facts", content: str = "Full public content about BGE and public core memory.") -> dict:
    candidate = PublicMemoryService(settings).create_candidate(
        title=title,
        summary=summary,
        content=content,
        tags=["m12", "public"],
        created_by_actor_type="core_ai",
    )["memory_card"]
    proposed = PublicMemoryService(settings).propose_activate(card_id=candidate["id"])
    pending_id = proposed["pending_change"]["id"]
    pending = PendingChangeService(settings)
    pending.confirm_change(pending_change_id=pending_id)
    applied = pending.apply_change(pending_change_id=pending_id)
    assert applied["pending_change"]["status"] == "applied"
    return MemoryService(settings).get_card(candidate["id"])


def test_m12_migration_adds_public_core_tables_and_bge_config(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    assert DatabaseService(settings).status()["current_version"] == LATEST_M12
    connection = connect_sqlite(settings.database_path)
    try:
        tables = {row["name"] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        model = connection.execute("SELECT * FROM embedding_models WHERE is_default = 1").fetchone()
    finally:
        close_quietly(connection)
    assert {"embedding_models", "public_memory_chunks", "public_memory_embeddings"}.issubset(tables)
    assert model["model_key"] == "bge-small-zh-v1.5"
    assert model["provider_name"] == "ollama"
    assert model["provider_model_id"] == "qllama/bge-small-zh-v1.5:latest"


def test_public_core_candidate_does_not_enter_context_until_confirmed_active(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    model = create_model(settings)
    space_id = create_scope(settings, memory_mode=3)
    conversation = ConversationService(settings).create_conversation(space_id=space_id, title="candidate public")
    ConversationService(settings).add_message(conversation_id=conversation["id"], role="user", content="BGE public memory")
    candidate = PublicMemoryService(settings).create_candidate(
        title="Candidate Public Core",
        summary="Candidate summary must not appear",
        content="Candidate full content must not appear",
        created_by_actor_type="core_ai",
    )["memory_card"]

    before = ContextBuilderService(settings).build(
        ContextBuildRequest(
            request_id="m12-candidate-before",
            conversation_id=conversation["id"],
            branch_id=None,
            model_instance_id=model["id"],
            requested_sources=("system_identity", "messages", "public_core_memory"),
            required_sources=("system_identity", "messages"),
            metadata={"memory_mode": 3, "public_memory_query": "Candidate Public Core"},
        )
    )
    assert before.context_badge_summary["public_memory_count"] == 0

    proposed = PublicMemoryService(settings).propose_activate(card_id=candidate["id"])
    pending = PendingChangeService(settings)
    pending.confirm_change(pending_change_id=proposed["pending_change"]["id"])
    pending.apply_change(pending_change_id=proposed["pending_change"]["id"])

    after = ContextBuilderService(settings).build(
        ContextBuildRequest(
            request_id="m12-candidate-after",
            conversation_id=conversation["id"],
            branch_id=None,
            model_instance_id=model["id"],
            requested_sources=("system_identity", "messages", "public_core_memory"),
            required_sources=("system_identity", "messages"),
            metadata={"memory_mode": 3, "public_memory_query": "Candidate Public Core"},
        )
    )
    public_items = [item for item in after.items_included if item["source_type"] == "public_core_memory"]
    assert len(public_items) == 1
    assert public_items[0]["source_id"] == candidate["id"]
    assert public_items[0]["metadata"]["delivery_mode"] == "summary_only"
    assert public_items[0]["metadata"]["degraded"] is True
    assert "Candidate full content must not appear" not in public_items[0]["content_snapshot"]


def test_core_ai_can_retrieve_public_core_memory_but_external_and_compression_are_denied(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    card = create_active_public_memory(settings, title="Core AI Reads", summary="Only core AI can retrieve this")
    core = create_model(settings, identity_type="core_ai", core="gpt")
    external = create_model(settings, identity_type="room_external_model", core=None)
    compression = create_model(settings, identity_type="compression_worker", core=None, runtime_role="system_organizer")
    service = PublicMemoryService(settings)

    allowed = service.retrieve_for_context(query="Only core AI", model_instance_id=core["id"], memory_mode=3, request_id="m12-core-allowed")
    assert allowed["results"][0]["memory_card_id"] == card["id"]
    assert allowed["results"][0]["score"] > 0

    client = TestClient(create_app(settings))
    external_response = client.post("/api/public-memory/retrieve", json={"model_instance_id": external["id"], "query": "Only core AI", "memory_mode": 3})
    compression_response = client.post("/api/public-memory/retrieve", json={"model_instance_id": compression["id"], "query": "Only core AI", "memory_mode": 3})
    assert external_response.status_code == 403
    assert compression_response.status_code == 403


def test_context_builder_records_public_core_score_chunk_and_snapshot_survives_archive(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    card = create_active_public_memory(settings, title="Snapshot Public", summary="Archive should not remove old context", content="Old public core chunk remains in context snapshot.")
    model = create_model(settings)
    space_id = create_scope(settings, memory_mode=3)
    conversation = ConversationService(settings).create_conversation(space_id=space_id, title="snapshot")
    ConversationService(settings).add_message(conversation_id=conversation["id"], role="user", content="Snapshot Public")
    client = TestClient(create_app(settings))

    response = client.post(
        "/api/context-builds",
        json={
            "conversation_id": conversation["id"],
            "model_instance_id": model["id"],
            "requested_sources": ["system_identity", "messages", "public_core_memory"],
            "required_sources": ["system_identity", "messages"],
            "metadata": {"memory_mode": 3, "public_memory_query": "Snapshot Public"},
        },
    )
    assert response.status_code == 200
    record_id = response.json()["context_build_record_id"]
    item = next(item for item in response.json()["items_included"] if item["source_type"] == "public_core_memory")
    assert item["metadata"]["chunk_id"]
    assert item["metadata"]["retrieval_score"] > 0
    assert item["metadata"]["embedding_model_key"] == "bge-small-zh-v1.5"

    proposed = PublicMemoryService(settings).propose_archive(card_id=card["id"], reason="test archive")
    pending = PendingChangeService(settings)
    pending.confirm_change(pending_change_id=proposed["pending_change"]["id"])
    pending.apply_change(pending_change_id=proposed["pending_change"]["id"])

    new_response = client.post(
        "/api/context-builds",
        json={
            "conversation_id": conversation["id"],
            "model_instance_id": model["id"],
            "requested_sources": ["system_identity", "messages", "public_core_memory"],
            "required_sources": ["system_identity", "messages"],
            "metadata": {"memory_mode": 3, "public_memory_query": "Snapshot Public"},
        },
    )
    assert new_response.status_code == 200
    assert all(item["source_id"] != card["id"] for item in new_response.json()["items_included"] if item["source_type"] == "public_core_memory")

    old_record = client.get(f"/api/context-build-records/{record_id}").json()["context_build_record"]
    assert any(item["source_id"] == card["id"] for item in old_record["items"])


def test_public_core_promotion_stays_candidate_and_requires_second_activation(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    space_id = create_scope(settings, memory_mode=2)
    local = MemoryService(settings).create_candidate(
        owner_scope="app_room",
        owner_space_id=space_id,
        title="Promote Local",
        summary="Local active summary",
        content="Local content",
        created_by_actor_type="core_ai",
    )
    proposed_local = MemoryService(settings).propose_activate(card_id=local["id"])
    pending = PendingChangeService(settings)
    pending.confirm_change(pending_change_id=proposed_local["pending_change"]["id"])
    pending.apply_change(pending_change_id=proposed_local["pending_change"]["id"])

    proposed_promote = MemoryService(settings).propose_promote(card_id=local["id"])
    pending.confirm_change(pending_change_id=proposed_promote["pending_change"]["id"])
    applied = pending.apply_change(pending_change_id=proposed_promote["pending_change"]["id"])
    promoted_id = applied["pending_change"]["apply_result"]["promoted_memory_card_id"]
    promoted = MemoryService(settings).get_card(promoted_id)

    assert promoted["owner_scope"] == "public_core"
    assert promoted["status"] == "candidate"
    assert promoted["visibility"] == "public_core_shell"
    connection = connect_sqlite(settings.database_path)
    try:
        chunks = connection.execute("SELECT COUNT(*) AS count FROM public_memory_chunks WHERE memory_card_id = ?", (promoted_id,)).fetchone()["count"]
    finally:
        close_quietly(connection)
    assert chunks == 0


def test_public_core_update_rebuilds_new_version_without_deleting_old_chunks(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    card = create_active_public_memory(settings, title="Versioned Public", summary="old summary", content="old content")
    connection = connect_sqlite(settings.database_path)
    try:
        old_chunks = connection.execute("SELECT id, memory_card_version, status FROM public_memory_chunks WHERE memory_card_id = ?", (card["id"],)).fetchall()
    finally:
        close_quietly(connection)
    assert old_chunks

    proposed = PublicMemoryService(settings).propose_update(card_id=card["id"], summary="new summary", content="new content")
    pending = PendingChangeService(settings)
    pending.confirm_change(pending_change_id=proposed["pending_change"]["id"])
    pending.apply_change(pending_change_id=proposed["pending_change"]["id"])

    connection = connect_sqlite(settings.database_path)
    try:
        chunks = connection.execute("SELECT memory_card_version, status FROM public_memory_chunks WHERE memory_card_id = ?", (card["id"],)).fetchall()
    finally:
        close_quietly(connection)
    versions = {row["memory_card_version"] for row in chunks}
    statuses = {row["status"] for row in chunks}
    assert {1, 2}.issubset(versions)
    assert "stale" in statuses
    assert "active" in statuses


def test_health_and_public_memory_api_report_m12(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))
    health = client.get("/health").json()
    assert health["components"]["database"]["database_schema"] == LATEST_M12
    assert health["business_features"]["public_core_memory"] == "implemented_in_m12"
    models = client.get("/api/public-memory/embedding-models")
    assert models.status_code == 200
    assert models.json()["embedding_models"][0]["model_key"] == "bge-small-zh-v1.5"

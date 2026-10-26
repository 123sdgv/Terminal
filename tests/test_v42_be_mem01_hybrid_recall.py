from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.context_builder.contracts import ContextBuildRequest
from private_ai_terminal.context_builder.service import ContextBuilderService
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.services.conversation_service import ConversationService
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.memory_recall_service import MemoryRecallService
from private_ai_terminal.services.memory_service import MemoryService
from private_ai_terminal.services.model_instance_service import ModelInstanceService
from private_ai_terminal.services.space_service import SpaceService


def upgrade(tmp_path: Path) -> Settings:
    settings = Settings(app_env="test", data_dir=tmp_path, debug=False)
    DatabaseService(settings).upgrade()
    return settings


def create_core(settings: Settings, binding: str = "gpt") -> dict:
    return ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id=f"{binding}-mem01",
        user_display_name=f"{binding.upper()} MEM01",
        system_identity_type="core_ai",
        core_ai_binding=binding,
        runtime_role="main_chat",
        owner_scope_type="global",
        is_default_for_binding=True,
    )


def create_room_scope(settings: Settings, name: str) -> dict[str, str]:
    spaces = SpaceService(settings)
    room = spaces.create_space(parent_id="space-app-room-area", space_type="app_room", name=name, default_memory_mode=3)
    cabinet = spaces.create_space(parent_id=room["id"], space_type="cabinet", name=f"{name} Cabinet", default_memory_mode=3)
    obj = spaces.create_space(parent_id=cabinet["id"], space_type="object", name=f"{name} Object", default_memory_mode=3)
    return {"room": room["id"], "cabinet": cabinet["id"], "object": obj["id"]}


def activate_local(settings: Settings, scope: dict[str, str], *, title: str, summary: str, content: str = "", tags: list[str] | None = None) -> dict:
    memory = MemoryService(settings)
    card = memory.create_candidate(
        owner_scope="object",
        owner_object_id=scope["object"],
        title=title,
        summary=summary,
        content=content,
        tags=tags or [],
    )
    with SQLiteUnitOfWork(settings.database_path) as uow:
        assert uow.memories is not None
        card = uow.memories.set_status(card["id"], status="active")
        uow.commit()
    return card


def apply_pending(client: TestClient, response, *, result_key: str) -> dict:
    assert response.status_code == 200, response.text
    pending = response.json()["pending_change"]
    assert pending["status"] == "awaiting_confirmation"
    pending_id = pending["id"]
    confirmed = client.post(f"/api/pending-changes/{pending_id}/confirm", json={})
    assert confirmed.status_code == 200, confirmed.text
    applied = client.post(f"/api/pending-changes/{pending_id}/apply", json={})
    assert applied.status_code == 200, applied.text
    return applied.json()["pending_change"]["apply_result"][result_key]


def test_mem01_migration_creates_recall_debug_future_hook_and_versioned_config(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    with SQLiteUnitOfWork(settings.database_path) as uow:
        rows = uow.connection.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        tables = {row[0] for row in rows}
        version = uow.connection.execute("SELECT version FROM schema_migrations ORDER BY version DESC LIMIT 1").fetchone()[0]
        config = uow.connection.execute("SELECT version_label, is_active FROM memory_recall_configs").fetchone()
        uow.commit()
    assert version == "20260801_0039_v42_worldbook_contracts"
    assert {"memory_recall_configs", "memory_recall_runs", "memory_recall_candidates", "future_hooks"}.issubset(tables)
    assert tuple(config) == ("mem-recall-v1", 1)


def test_mem01_latest_migration_is_stable_when_applied_timestamps_tie(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    with SQLiteUnitOfWork(settings.database_path) as uow:
        uow.connection.execute(
            "UPDATE schema_migrations SET applied_at = ?",
            ("2026-07-31T00:00:00.000000Z",),
        )
        uow.commit()
    status = DatabaseService(settings).status()
    assert status["current_version"] == "20260801_0039_v42_worldbook_contracts"
    assert status["latest_version"] == "20260801_0039_v42_worldbook_contracts"
    assert status["is_latest"] is True


def test_hybrid_recall_persists_full_scoring_breakdown_and_ranking(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    model = create_core(settings)
    scope = create_room_scope(settings, "Recall Room")
    best = activate_local(settings, scope, title="SQLite migration safety", summary="Back up before every migration", tags=["sqlite", "backup"])
    activate_local(settings, scope, title="Unrelated cooking note", summary="Make soup")
    result = MemoryRecallService(settings).recall(
        query="sqlite backup migration",
        model_instance_id=model["id"],
        space_id=scope["object"],
        object_id=scope["object"],
        memory_mode=3,
        limit=5,
    )
    assert result["results"][0]["memory_card_id"] == best["id"]
    assert result["config_version"] == "mem-recall-v1"
    breakdown = result["results"][0]["scoring_breakdown"]
    assert set(breakdown) >= {"semantic_score", "keyword_score", "emotion_score", "recency_score", "importance_score", "activation_score", "edge_score", "manual_boost", "decay_penalty", "permission_result", "final_score", "not_sent_reason"}
    assert result["results"][0]["rank"] == 1


def test_permission_filter_runs_before_scoring_and_room_cannot_see_other_room(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    model = create_core(settings)
    room_a = create_room_scope(settings, "Room A")
    room_b = create_room_scope(settings, "Room B")
    secret = activate_local(settings, room_b, title="ULTRA_MATCH_SECRET", summary="sqlite backup migration exact match")
    visible = activate_local(settings, room_a, title="Visible", summary="sqlite note")
    result = MemoryRecallService(settings).recall(
        query="ULTRA_MATCH_SECRET sqlite backup migration",
        model_instance_id=model["id"],
        space_id=room_a["object"],
        object_id=room_a["object"],
        memory_mode=3,
        limit=10,
    )
    ids = [item["memory_card_id"] for item in result["results"]]
    assert visible["id"] in ids
    assert secret["id"] not in ids
    assert "ULTRA_MATCH_SECRET" not in str(result)


def test_external_model_cannot_read_public_core_even_with_manual_boost(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    scope = create_room_scope(settings, "External Room")
    external = ModelInstanceService(settings).create_model_instance(
        provider_name="fake", api_base_url="http://fake.local", upstream_model_id="external-mem01",
        user_display_name="External MEM01", system_identity_type="room_external_model", core_ai_binding=None,
        runtime_role="creative_assistant", owner_scope_type="app_room_scoped", owner_space_id=scope["room"],
        allowed_memory_layers=["object_memory"],
    )
    public = MemoryService(settings).create_candidate(owner_scope="public_core", title="PUBLIC_SECRET_TITLE", summary="PUBLIC_SECRET_SUMMARY")
    with SQLiteUnitOfWork(settings.database_path) as uow:
        assert uow.memories is not None
        uow.memories.set_status(public["id"], status="active")
        uow.commit()
    result = MemoryRecallService(settings).recall(
        query="PUBLIC_SECRET_TITLE",
        model_instance_id=external["id"],
        space_id=scope["object"], object_id=scope["object"], memory_mode=3,
        manual_memory_ids=[public["id"]], limit=10,
    )
    assert result["results"] == []
    assert "PUBLIC_SECRET" not in str(result)
    assert result["denied_counts"]["public_core_memory"] >= 1


def test_manual_selection_ranks_first_but_still_requires_permission(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    model = create_core(settings)
    scope = create_room_scope(settings, "Manual Room")
    high = activate_local(settings, scope, title="Strong exact match", summary="alpha beta gamma")
    manual = activate_local(settings, scope, title="Weak", summary="other")
    result = MemoryRecallService(settings).recall(
        query="alpha beta gamma", model_instance_id=model["id"], space_id=scope["object"], object_id=scope["object"],
        memory_mode=3, manual_memory_ids=[manual["id"]], limit=10,
    )
    assert result["results"][0]["memory_card_id"] == manual["id"]
    assert result["results"][0]["scoring_breakdown"]["manual_boost"] > 0
    assert any(item["memory_card_id"] == high["id"] for item in result["results"])


def test_write_time_top3_is_bounded_summary_only_and_does_not_create_edges(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    model = create_core(settings)
    scope = create_room_scope(settings, "Association Room")
    for idx in range(5):
        activate_local(settings, scope, title=f"Project migration {idx}", summary="sqlite backup rollback", content=f"FULL_SECRET_{idx}")
    new_card = activate_local(settings, scope, title="New migration", summary="sqlite backup rollback")
    result = MemoryRecallService(settings).associate_on_write(
        memory_card_id=new_card["id"], model_instance_id=model["id"], space_id=scope["object"], object_id=scope["object"]
    )
    assert len(result["association_candidates"]) == 3
    assert all("content" not in item for item in result["association_candidates"])
    assert "FULL_SECRET" not in str(result)
    with SQLiteUnitOfWork(settings.database_path) as uow:
        edge_count = uow.connection.execute("SELECT COUNT(*) FROM memory_edges").fetchone()[0]
        activation_count = uow.connection.execute("SELECT COUNT(*) FROM memory_activation_logs WHERE activation_type='associated_on_write'").fetchone()[0]
        uow.commit()
    assert edge_count == 0
    assert activation_count == 3


def test_context_builder_persists_recall_reason_scoring_and_activation(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    model = create_core(settings)
    scope = create_room_scope(settings, "Context Recall Room")
    card = activate_local(settings, scope, title="Context target", summary="remember sqlite rollback")
    conversation = ConversationService(settings).create_conversation(space_id=scope["object"], title="mem recall")
    ConversationService(settings).add_message(conversation_id=conversation["id"], role="user", content="Please remember sqlite rollback")
    built = ContextBuilderService(settings).build(ContextBuildRequest(
        request_id="mem01-context", conversation_id=conversation["id"], branch_id=None, model_instance_id=model["id"],
        requested_sources=("system_identity", "messages", "space_memory", "object_memory"),
        required_sources=("system_identity", "messages"), metadata={"memory_mode": 3},
    ))
    item = next(item for item in built.items_included if item.get("source_id") == card["id"])
    assert item["metadata"]["recall_run_id"]
    assert item["metadata"]["scoring_breakdown"]["final_score"] >= 0
    with SQLiteUnitOfWork(settings.database_path) as uow:
        run = uow.connection.execute("SELECT context_build_record_id FROM memory_recall_runs WHERE id=?", (item["metadata"]["recall_run_id"],)).fetchone()
        activation = uow.connection.execute("SELECT COUNT(*) FROM memory_activation_logs WHERE memory_id=? AND activation_type='sent_to_context'", (card["id"],)).fetchone()[0]
        uow.commit()
    assert run[0] == built.record_id
    assert activation == 1


def test_no_embedding_degradation_is_explicit_in_recall_and_ctx(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    model = create_core(settings)
    scope = create_room_scope(settings, "Degraded Room")
    activate_local(settings, scope, title="Fallback title", summary="keyword fallback")
    result = MemoryRecallService(settings).recall(query="fallback", model_instance_id=model["id"], space_id=scope["object"], object_id=scope["object"], memory_mode=3)
    assert result["degraded"] is True
    assert "embedding" in result["degradation_reasons"]
    assert result["results"][0]["used_degradation_chain"] is True


def test_timeline_digest_manual_update_source_view_stale_and_suppressed(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))
    created = client.post(
        "/api/memory-timeline/digests",
        headers={"X-Idempotency-Key": "mem01-timeline-create"},
        json={
            "digest_type": "timeline_daily", "owner_type": "space", "owner_id": "space-root",
            "title": "Daily", "content_text": "Today changed capability registry.",
            "source_snapshot": {"memory_ids": ["m1"], "event_ids": ["e1"]},
        },
    )
    with SQLiteUnitOfWork(settings.database_path) as uow:
        assert uow.connection.execute("SELECT COUNT(*) FROM state_digests WHERE digest_type='timeline_daily'").fetchone()[0] == 0
        uow.commit()
    digest = apply_pending(client, created, result_key="timeline_digest")
    source = client.get(f"/api/memory-timeline/digests/{digest['id']}/source").json()
    assert source["source_snapshot"]["memory_ids"] == ["m1"]
    updated_response = client.patch(
        f"/api/memory-timeline/digests/{digest['id']}",
        headers={"X-Idempotency-Key": "mem01-timeline-update"},
        json={"content_text": "Updated daily", "status": "stale"},
    )
    assert MemoryRecallService(settings).get_timeline_digest(digest["id"])["status"] == "active"
    updated = apply_pending(client, updated_response, result_key="timeline_digest")
    assert updated["status"] == "stale"
    suppressed_response = client.post(
        f"/api/memory-timeline/digests/{digest['id']}/suppress",
        headers={"X-Idempotency-Key": "mem01-timeline-suppress"},
    )
    suppressed = apply_pending(client, suppressed_response, result_key="timeline_digest")
    assert suppressed["status"] == "archived"


def test_future_hook_trigger_only_returns_candidate_and_never_claims_external_action(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))
    due = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
    created_response = client.post(
        "/api/memory-future-hooks",
        headers={"X-Idempotency-Key": "mem01-hook-create"},
        json={
            "owner_type": "space", "owner_id": "space-root", "title": "Review migration", "description": "Check rollback logs",
            "trigger_type": "datetime", "trigger_at": due,
        },
    )
    with SQLiteUnitOfWork(settings.database_path) as uow:
        assert uow.connection.execute("SELECT COUNT(*) FROM future_hooks").fetchone()[0] == 0
        uow.commit()
    hook = apply_pending(client, created_response, result_key="future_hook")
    trigger_response = client.post(
        f"/api/memory-future-hooks/{hook['id']}/trigger-candidate",
        headers={"X-Idempotency-Key": "mem01-hook-trigger"},
    )
    assert MemoryRecallService(settings).get_future_hook(hook["id"])["status"] == "candidate"
    triggered = apply_pending(client, trigger_response, result_key="reminder_candidate")
    assert triggered["future_hook_id"] == hook["id"]
    assert triggered["external_action_executed"] is False
    assert MemoryRecallService(settings).get_future_hook(hook["id"])["status"] == "triggered_candidate"


def test_future_hook_not_due_is_not_triggered(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))
    future = (datetime.now(timezone.utc) + timedelta(days=3)).isoformat()
    created = client.post(
        "/api/memory-future-hooks",
        headers={"X-Idempotency-Key": "mem01-hook-future-create"},
        json={"owner_type": "space", "owner_id": "space-root", "title": "Later", "trigger_type": "datetime", "trigger_at": future},
    )
    hook = apply_pending(client, created, result_key="future_hook")
    response = client.post(
        f"/api/memory-future-hooks/{hook['id']}/trigger-candidate",
        headers={"X-Idempotency-Key": "mem01-hook-future-trigger"},
    )
    assert response.status_code == 409


def test_decay_recalculation_changes_life_state_without_deleting_card(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    model = create_core(settings)
    scope = create_room_scope(settings, "Decay Room")
    card = activate_local(settings, scope, title="Old low importance", summary="old")
    with SQLiteUnitOfWork(settings.database_path) as uow:
        uow.connection.execute("UPDATE memory_cards SET signal_importance=0, created_at=?, updated_at=?, activation_count=0 WHERE id=?", ((datetime.now(timezone.utc)-timedelta(days=800)).isoformat(), (datetime.now(timezone.utc)-timedelta(days=800)).isoformat(), card["id"]))
        uow.commit()
    result = MemoryRecallService(settings).recalculate_decay(memory_card_id=card["id"], as_of=datetime.now(timezone.utc).isoformat(), decay_rate=0.02)
    assert result["memory_card"]["memory_life_state"] in {"fading", "archived"}
    assert MemoryService(settings).get_card(card["id"])["status"] == "active"


def test_protected_memory_does_not_auto_archive_but_permission_still_applies(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    scope = create_room_scope(settings, "Protected Room")
    card = activate_local(settings, scope, title="Protected", summary="old")
    with SQLiteUnitOfWork(settings.database_path) as uow:
        uow.connection.execute("UPDATE memory_cards SET protected_flag=1, signal_importance=0, created_at=?, updated_at=? WHERE id=?", ((datetime.now(timezone.utc)-timedelta(days=2000)).isoformat(), (datetime.now(timezone.utc)-timedelta(days=2000)).isoformat(), card["id"]))
        uow.commit()
    result = MemoryRecallService(settings).recalculate_decay(memory_card_id=card["id"], as_of=datetime.now(timezone.utc).isoformat(), decay_rate=0.05)
    assert result["memory_card"]["memory_life_state"] == "protected"


def test_dont_surface_hidden_for_blank_query_but_available_for_explicit_search(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    model = create_core(settings)
    scope = create_room_scope(settings, "Dont Surface Room")
    card = activate_local(settings, scope, title="Explicit needle", summary="needle")
    with SQLiteUnitOfWork(settings.database_path) as uow:
        uow.connection.execute("UPDATE memory_cards SET dont_surface=1 WHERE id=?", (card["id"],))
        uow.commit()
    passive = MemoryRecallService(settings).recall(query="", model_instance_id=model["id"], space_id=scope["object"], object_id=scope["object"], memory_mode=3)
    explicit = MemoryRecallService(settings).recall(query="Explicit needle", model_instance_id=model["id"], space_id=scope["object"], object_id=scope["object"], memory_mode=3)
    assert card["id"] not in [x["memory_card_id"] for x in passive["results"]]
    assert card["id"] in [x["memory_card_id"] for x in explicit["results"]]


def test_archived_life_state_only_returns_on_explicit_search(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    model = create_core(settings)
    scope = create_room_scope(settings, "Archived Room")
    card = activate_local(settings, scope, title="Archived needle", summary="needle")
    with SQLiteUnitOfWork(settings.database_path) as uow:
        uow.connection.execute("UPDATE memory_cards SET memory_life_state='archived' WHERE id=?", (card["id"],))
        uow.commit()
    passive = MemoryRecallService(settings).recall(query="", model_instance_id=model["id"], space_id=scope["object"], object_id=scope["object"], memory_mode=3)
    explicit = MemoryRecallService(settings).recall(query="Archived needle", model_instance_id=model["id"], space_id=scope["object"], object_id=scope["object"], memory_mode=3, include_archived=True)
    assert card["id"] not in [x["memory_card_id"] for x in passive["results"]]
    assert card["id"] in [x["memory_card_id"] for x in explicit["results"]]


def test_memory_debug_endpoint_explains_sent_and_not_sent_candidates(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    model = create_core(settings)
    scope = create_room_scope(settings, "Debug Room")
    activate_local(settings, scope, title="First debug", summary="debug target")
    activate_local(settings, scope, title="Second debug", summary="debug target")
    result = MemoryRecallService(settings).recall(query="debug target", model_instance_id=model["id"], space_id=scope["object"], object_id=scope["object"], memory_mode=3, limit=1)
    client = TestClient(create_app(settings))
    debug = client.get(f"/api/memory-debug/recall-runs/{result['recall_run_id']}")
    assert debug.status_code == 200
    payload = debug.json()
    assert payload["recall_run"]["config_version"] == "mem-recall-v1"
    assert any(item["sent"] for item in payload["candidates"])
    assert any(item["not_sent_reason"] == "below_limit" for item in payload["candidates"])


def test_recall_config_is_versioned_and_new_version_does_not_rewrite_old_run(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    model = create_core(settings)
    scope = create_room_scope(settings, "Config Room")
    activate_local(settings, scope, title="Config", summary="version")
    first = MemoryRecallService(settings).recall(query="version", model_instance_id=model["id"], space_id=scope["object"], object_id=scope["object"], memory_mode=3)
    second_config = MemoryRecallService(settings).create_scoring_config(version_label="mem-recall-v2", weights={"keyword_score": 1.0}, activate=True)
    second = MemoryRecallService(settings).recall(query="version", model_instance_id=model["id"], space_id=scope["object"], object_id=scope["object"], memory_mode=3)
    assert first["config_version"] == "mem-recall-v1"
    assert second["config_version"] == second_config["version_label"]
    debug = MemoryRecallService(settings).get_recall_run(first["recall_run_id"])
    assert debug["recall_run"]["config_version"] == "mem-recall-v1"


def test_core_ai_hybrid_recall_can_rank_public_core_but_returns_summary_only(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    model = create_core(settings)
    public = MemoryService(settings).create_candidate(
        owner_scope="public_core",
        title="Public migration rule",
        summary="Always create a consistent backup before migration",
        content="PUBLIC_FULL_BODY_MUST_NOT_BE_RETURNED_BY_STAGE_ONE",
        tags=["migration", "backup"],
    )
    with SQLiteUnitOfWork(settings.database_path) as uow:
        assert uow.memories is not None
        uow.memories.set_status(public["id"], status="active")
        uow.commit()
    result = MemoryRecallService(settings).recall(
        query="migration backup",
        model_instance_id=model["id"],
        space_id="space-root",
        object_id=None,
        memory_mode=3,
        limit=5,
    )
    matched = next(item for item in result["results"] if item["memory_card_id"] == public["id"])
    assert matched["source_layer"] == "public_core_memory"
    assert matched["delivery_granularity"] == "summary"
    assert "PUBLIC_FULL_BODY" not in str(result)


def make_development_client(tmp_path: Path) -> tuple[Settings, TestClient]:
    settings = Settings(
        app_env="development",
        data_dir=tmp_path,
        debug=False,
        **{"local_session_secret": "v42-mem01-scope-test-signing-material-0001"},
    )
    DatabaseService(settings).upgrade()
    client = TestClient(create_app(settings))
    assert client.get("/").status_code == 200
    return settings, client


def test_mem01_id_routes_enforce_room_scope_before_read_or_mutation(tmp_path: Path) -> None:
    settings, client = make_development_client(tmp_path)
    model = create_core(settings)
    room_a = create_room_scope(settings, "MEM01 Scope A")
    room_b = create_room_scope(settings, "MEM01 Scope B")
    secret_card = activate_local(
        settings,
        room_b,
        title="ROOM_B_SECRET_CARD",
        summary="must not be visible from room A",
    )
    service = MemoryRecallService(settings)
    digest = service.create_timeline_digest(
        digest_type="timeline_daily",
        owner_type="space",
        owner_id=room_b["object"],
        title="ROOM_B_SECRET_DIGEST",
        content_text="ROOM_B_SECRET_DIGEST_BODY",
        source_snapshot={"secret": "ROOM_B_SOURCE_SECRET"},
    )["timeline_digest"]
    hook = service.create_future_hook(
        owner_type="space",
        owner_id=room_b["object"],
        title="ROOM_B_SECRET_HOOK",
        description="ROOM_B_SECRET_HOOK_BODY",
        trigger_type="manual",
    )["future_hook"]

    switched = client.post("/api/session/context/switch", json={"space_id": room_a["object"]})
    assert switched.status_code == 200, switched.text

    source = client.get(f"/api/memory-timeline/digests/{digest['id']}/source")
    assert source.status_code == 404
    assert "ROOM_B" not in source.text

    update = client.patch(
        f"/api/memory-timeline/digests/{digest['id']}",
        headers={"X-Idempotency-Key": "cross-room-digest-update"},
        json={"content_text": "cross-room overwrite"},
    )
    assert update.status_code == 403

    decay = client.post(
        f"/api/memory-cards/{secret_card['id']}/decay/recalculate",
        headers={"X-Idempotency-Key": "cross-room-decay"},
        json={},
    )
    assert decay.status_code == 403

    association = client.post(
        f"/api/memory-cards/{secret_card['id']}/associations/top3",
        json={
            "model_instance_id": model["id"],
            "space_id": room_a["object"],
            "object_id": room_a["object"],
        },
    )
    assert association.status_code == 404
    assert "ROOM_B" not in association.text

    listed = client.get(
        "/api/memory-future-hooks",
        params={"owner_type": "space", "owner_id": room_b["object"]},
    )
    assert listed.status_code == 404
    assert "ROOM_B" not in listed.text

    unscoped_list = client.get("/api/memory-future-hooks")
    assert unscoped_list.status_code == 400

    triggered = client.post(
        f"/api/memory-future-hooks/{hook['id']}/trigger-candidate",
        headers={"X-Idempotency-Key": "cross-room-hook-trigger"},
    )
    assert triggered.status_code == 403
    assert "ROOM_B" not in triggered.text

    global_hook = client.post(
        "/api/memory-future-hooks",
        headers={"X-Idempotency-Key": "cross-room-global-hook"},
        json={
            "owner_type": "global",
            "owner_id": "global",
            "title": "forbidden global hook",
            "trigger_type": "manual",
        },
    )
    assert global_hook.status_code == 403

    room_b_external = ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id="room-b-external-api",
        user_display_name="Room B external API",
        system_identity_type="room_external_model",
        core_ai_binding=None,
        runtime_role="creative_assistant",
        owner_scope_type="app_room_scoped",
        owner_space_id=room_b["room"],
        allowed_memory_layers=["object_memory"],
        allowed_object_ids=[room_b["object"]],
    )
    wrong_model = client.post(
        "/api/memory-recall/hybrid",
        json={
            "model_instance_id": room_b_external["id"],
            "query": "ROOM_B_SECRET",
            "space_id": room_a["object"],
            "object_id": room_a["object"],
            "memory_mode": 3,
        },
    )
    assert wrong_model.status_code == 403
    assert "ROOM_B_SECRET_CARD" not in wrong_model.text

    with SQLiteUnitOfWork(settings.database_path) as uow:
        assert uow.alive_memory is not None
        assert uow.memory_recall is not None
        unchanged_digest = uow.alive_memory.require_state_digest(str(digest["id"]))
        unchanged_hook = uow.memory_recall.require_future_hook(str(hook["id"]))
        unchanged_card = uow.alive_memory.require_memory_card(str(secret_card["id"]))
        uow.commit()
    assert unchanged_digest["content_text"] == "ROOM_B_SECRET_DIGEST_BODY"
    assert unchanged_hook["status"] == "candidate"
    assert unchanged_card["memory_life_state"] == "active"


def test_external_model_recall_requires_its_persisted_room_and_memory_layers(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    room_a = create_room_scope(settings, "External Scope A")
    room_b = create_room_scope(settings, "External Scope B")
    visible = activate_local(settings, room_a, title="Allowed local", summary="alpha local memory")
    activate_local(settings, room_b, title="Other room", summary="alpha secret memory")
    no_layers = ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id="external-no-layers",
        user_display_name="External no layers",
        system_identity_type="room_external_model",
        core_ai_binding=None,
        runtime_role="creative_assistant",
        owner_scope_type="app_room_scoped",
        owner_space_id=room_a["room"],
        allowed_memory_layers=[],
    )
    no_result = MemoryRecallService(settings).recall(
        query="alpha",
        model_instance_id=no_layers["id"],
        space_id=room_a["object"],
        object_id=room_a["object"],
        memory_mode=3,
    )
    assert no_result["results"] == []

    allowed = ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id="external-object-memory",
        user_display_name="External object memory",
        system_identity_type="room_external_model",
        core_ai_binding=None,
        runtime_role="creative_assistant",
        owner_scope_type="app_room_scoped",
        owner_space_id=room_a["room"],
        allowed_memory_layers=["object_memory"],
        allowed_object_ids=[room_a["object"]],
    )
    result = MemoryRecallService(settings).recall(
        query="alpha",
        model_instance_id=allowed["id"],
        space_id=room_a["object"],
        object_id=room_a["object"],
        memory_mode=3,
    )
    assert [item["memory_card_id"] for item in result["results"]] == [visible["id"]]

    from private_ai_terminal.domain.errors import AppError

    try:
        MemoryRecallService(settings).recall(
            query="alpha",
            model_instance_id=allowed["id"],
            space_id=room_b["object"],
            object_id=room_b["object"],
            memory_mode=3,
        )
    except AppError as exc:
        assert exc.status_code == 403
    else:
        raise AssertionError("Cross-room external-model recall must be rejected.")


def test_migration_0030_to_0031_preserves_existing_memory_and_is_reversible(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    from private_ai_terminal.db.connection import close_quietly, connect_sqlite
    from private_ai_terminal.db.migration_runner import MigrationRunner
    import hashlib
    import json

    runner = MigrationRunner(settings.database_path)
    assert runner.downgrade_latest_for_restore_drill() == "20260801_0039_v42_worldbook_contracts"
    assert runner.downgrade_latest_for_restore_drill() == "20260801_0038_v42_skill_contracts"
    assert runner.downgrade_latest_for_restore_drill() == "20260731_0037_v42_trusted_media_provider"
    assert runner.downgrade_latest_for_restore_drill() == "20260731_0036_v42_trusted_mcp_runner"
    assert runner.downgrade_latest_for_restore_drill() == "20260731_0035_v42_trusted_search_provider"
    assert runner.downgrade_latest_for_restore_drill() == "20260731_0034_v42_cli_runtime_readiness"
    assert runner.downgrade_latest_for_restore_drill() == "20260731_0033_v42_trusted_runtime_results"
    assert runner.downgrade_latest_for_restore_drill() == "20260731_0032_v42_capability_context_results"
    assert runner.downgrade_latest_for_restore_drill() == "20260731_0031_v42_memory_recall"
    migration_scope = create_room_scope(settings, "MEM01 Migration Room")
    card = MemoryService(settings).create_candidate(
        owner_scope="object",
        owner_object_id=migration_scope["object"],
        title="MEM01_MIGRATION_SENTINEL",
        summary="preserve existing memory across 0030 to 0031",
        content="MEM01_MIGRATION_BODY_SENTINEL",
    )
    with SQLiteUnitOfWork(settings.database_path) as uow:
        assert uow.memories is not None
        uow.memories.set_status(card["id"], status="active")
        before = [dict(row) for row in uow.connection.execute(
            "SELECT id, owner_scope, owner_space_id, title, summary, content, status FROM memory_cards ORDER BY id"
        )]
        uow.commit()
    before_hash = hashlib.sha256(json.dumps(before, sort_keys=True, ensure_ascii=False).encode()).hexdigest()

    assert runner.upgrade() == [
        "20260731_0031_v42_memory_recall",
        "20260731_0032_v42_capability_context_results",
        "20260731_0033_v42_trusted_runtime_results",
        "20260731_0034_v42_cli_runtime_readiness",
        "20260731_0035_v42_trusted_search_provider",
        "20260731_0036_v42_trusted_mcp_runner",
        "20260731_0037_v42_trusted_media_provider",
        "20260801_0038_v42_skill_contracts",
        "20260801_0039_v42_worldbook_contracts",
    ]
    connection = connect_sqlite(settings.database_path)
    try:
        after = [dict(row) for row in connection.execute(
            "SELECT id, owner_scope, owner_space_id, title, summary, content, status FROM memory_cards ORDER BY id"
        )]
        tables = {row["name"] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        close_quietly(connection)
    after_hash = hashlib.sha256(json.dumps(after, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    assert after_hash == before_hash
    assert {"memory_recall_configs", "memory_recall_runs", "memory_recall_candidates", "future_hooks"}.issubset(tables)

    assert runner.downgrade_latest_for_restore_drill() == "20260801_0039_v42_worldbook_contracts"
    assert runner.downgrade_latest_for_restore_drill() == "20260801_0038_v42_skill_contracts"
    assert runner.downgrade_latest_for_restore_drill() == "20260731_0037_v42_trusted_media_provider"
    assert runner.downgrade_latest_for_restore_drill() == "20260731_0036_v42_trusted_mcp_runner"
    assert runner.downgrade_latest_for_restore_drill() == "20260731_0035_v42_trusted_search_provider"
    assert runner.downgrade_latest_for_restore_drill() == "20260731_0034_v42_cli_runtime_readiness"
    assert runner.downgrade_latest_for_restore_drill() == "20260731_0033_v42_trusted_runtime_results"
    assert runner.downgrade_latest_for_restore_drill() == "20260731_0032_v42_capability_context_results"
    assert runner.downgrade_latest_for_restore_drill() == "20260731_0031_v42_memory_recall"
    connection = connect_sqlite(settings.database_path)
    try:
        restored = [dict(row) for row in connection.execute(
            "SELECT id, owner_scope, owner_space_id, title, summary, content, status FROM memory_cards ORDER BY id"
        )]
        tables = {row["name"] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        close_quietly(connection)
    restored_hash = hashlib.sha256(json.dumps(restored, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    assert restored_hash == before_hash
    assert "memory_recall_runs" not in tables
    assert "capability_registry" in tables


def test_decay_api_uses_perm01_pending_idempotency_and_does_not_mutate_before_apply(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))
    scope = create_room_scope(settings, "Decay Pending Room")
    card = activate_local(settings, scope, title="Pending old memory", summary="old")
    old_time = (datetime.now(timezone.utc) - timedelta(days=900)).isoformat()
    with SQLiteUnitOfWork(settings.database_path) as uow:
        uow.connection.execute(
            "UPDATE memory_cards SET signal_importance=0, created_at=?, updated_at=?, activation_count=0 WHERE id=?",
            (old_time, old_time, card["id"]),
        )
        before = uow.alive_memory.require_memory_card(card["id"])
        uow.commit()
    as_of = datetime.now(timezone.utc).isoformat()
    response = client.post(
        f"/api/memory-cards/{card['id']}/decay/recalculate",
        headers={"X-Idempotency-Key": "mem01-decay-pending"},
        json={"as_of": as_of, "decay_rate": 0.02},
    )
    assert response.status_code == 200, response.text
    pending_id = response.json()["pending_change"]["id"]
    replay = client.post(
        f"/api/memory-cards/{card['id']}/decay/recalculate",
        headers={"X-Idempotency-Key": "mem01-decay-pending"},
        json={"as_of": as_of, "decay_rate": 0.02},
    )
    assert replay.status_code == 200, replay.text
    assert replay.json()["pending_change"]["id"] == pending_id
    assert MemoryService(settings).get_card(card["id"])["memory_life_state"] == before["memory_life_state"]
    assert client.post(f"/api/pending-changes/{pending_id}/confirm", json={}).status_code == 200
    applied = client.post(f"/api/pending-changes/{pending_id}/apply", json={})
    assert applied.status_code == 200, applied.text
    result = applied.json()["pending_change"]["apply_result"]["memory_card"]
    assert result["memory_life_state"] in {"fading", "archived"}
    assert MemoryService(settings).get_card(card["id"])["status"] == "active"

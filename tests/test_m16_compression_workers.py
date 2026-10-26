from __future__ import annotations

import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.context_builder.contracts import ContextBuildRequest
from private_ai_terminal.context_builder.service import ContextBuilderService
from private_ai_terminal.db.connection import close_quietly, connect_sqlite
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.services.compression_worker_service import CompressionWorkerService
from private_ai_terminal.services.conversation_service import ConversationService
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.model_instance_service import ModelInstanceService

LATEST_M16 = "20260801_0039_v42_worldbook_contracts"


def make_settings(tmp_path: Path) -> Settings:
    return Settings(app_env="test", data_dir=tmp_path, debug=False)


def upgrade(tmp_path: Path) -> Settings:
    settings = make_settings(tmp_path)
    DatabaseService(settings).upgrade()
    return settings


def create_compression_model(settings: Settings, *, upstream: str = "qwen-local-summary", runtime_role: str = "search_compressor") -> dict:
    return ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id=upstream,
        user_display_name="system organizer",
        system_identity_type="compression_worker",
        core_ai_binding=None,
        runtime_role=runtime_role,
        owner_scope_type="tool_scoped",
        max_context_messages=40,
    )


def create_config(settings: Settings, model_id: str, *, task_type: str = "search_result_compression", runtime_role: str = "search_compressor", timeout_seconds: float = 25.0) -> dict:
    return CompressionWorkerService(settings).create_config(
        model_instance_id=model_id,
        config_key=f"{runtime_role}-{task_type}-{timeout_seconds}",
        name="default compression slot",
        runtime_role=runtime_role,
        task_type=task_type,
        timeout_seconds=timeout_seconds,
        fallback_strategy="skip_compression",
    )


def search_output(*, sources: list[str] | None = None) -> str:
    return json.dumps(
        {
            "compressed_context_for_main_model": "Source-backed concise context.",
            "key_facts": ["fact from search"],
            "sources_used": sources or ["s1", "s2"],
            "duplicate_sources": [],
            "uncertain_or_conflicting": [],
            "missing_info": [],
            "warnings": [],
        }
    )


def test_m16_migration_adds_compression_tables_and_roles(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    assert DatabaseService(settings).status()["current_version"] == LATEST_M16
    connection = connect_sqlite(settings.database_path)
    try:
        tables = {row["name"] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        close_quietly(connection)
    assert {"local_compression_configs", "compression_task_records"}.issubset(tables)
    model = create_compression_model(settings, runtime_role="chat_short_summary")
    assert model["system_identity_type"] == "compression_worker"
    assert model["core_ai_binding"] is None


def test_compression_worker_identity_never_inherits_core_permissions_from_model_name(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    model = create_compression_model(settings, upstream="claude-4.5-haiku", runtime_role="search_compressor")
    capabilities = ModelInstanceService(settings).calculate_capabilities(model["id"])["capabilities"]
    assert capabilities["can_act_as_compression_worker"] is True
    assert capabilities["can_enter_core_mainline"] is False
    assert capabilities["can_read_public_core_long_term_memory"] is False
    assert capabilities["can_read_own_core_private_notebook"] is False
    assert capabilities["can_decide_permissions"] is False
    assert capabilities["can_decide_risk_level"] is False
    assert capabilities["can_decide_final_fact"] is False


def test_search_compression_success_and_repair_once_are_logged(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    model = create_compression_model(settings)
    config = create_config(settings, model["id"])
    raw = "prefix " + search_output() + " suffix"
    result = CompressionWorkerService(settings).run_task(
        config_id=config["id"],
        input_payload={"results": ["a"], "source_refs": ["s1", "s2"]},
        source_refs=["s1", "s2"],
        raw_output_text=raw,
    )
    task = result["compression_task"]
    assert task["status"] == "repaired"
    assert task["repair_attempts"] == 1
    assert task["downgraded"] is False
    assert task["saved_token_estimate"] >= 0
    connection = connect_sqlite(settings.database_path)
    try:
        rows = connection.execute("SELECT action_type FROM logs WHERE target_id = ?", (task["id"],)).fetchall()
    finally:
        close_quietly(connection)
    assert "compression_json_repair" in {row["action_type"] for row in rows}


def test_malicious_active_memory_and_raw_export_flag_are_downgraded(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    model = create_compression_model(settings, runtime_role="memory_candidate_generator")
    config = create_config(
        settings,
        model["id"],
        task_type="memory_candidate_generation",
        runtime_role="memory_candidate_generator",
    )
    active = json.dumps({"candidate_memory": {"title": "bad", "summary": "bad", "status": "active"}})
    active_result = CompressionWorkerService(settings).run_task(config_id=config["id"], input_payload={"text": "x"}, raw_output_text=active)
    assert active_result["compression_task"]["downgraded"] is True
    assert active_result["compression_task"]["downgrade_reason"] == "active_memory_forbidden"

    raw_export = json.dumps({"candidate_memory": {"title": "bad", "summary": "bad", "status": "candidate"}, "must_not_export_raw": False})
    raw_result = CompressionWorkerService(settings).run_task(config_id=config["id"], input_payload={"text": "x"}, raw_output_text=raw_export)
    assert raw_result["compression_task"]["downgraded"] is True
    assert raw_result["compression_task"]["downgrade_reason"] == "raw_export_flag_forbidden"


def test_think_output_timeout_and_missing_sources_are_downgraded(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    model = create_compression_model(settings)
    config = create_config(settings, model["id"], timeout_seconds=0.05)

    think = CompressionWorkerService(settings).run_task(
        config_id=config["id"],
        input_payload={"results": ["a"]},
        source_refs=["s1", "s2"],
        raw_output_text="<think>hidden</think>" + search_output(),
    )
    assert think["compression_task"]["downgraded"] is True
    assert think["compression_task"]["downgrade_reason"] == "think_output_forbidden"

    missing = CompressionWorkerService(settings).run_task(
        config_id=config["id"],
        input_payload={"results": ["a"]},
        source_refs=["s1", "s2"],
        raw_output_text=search_output(sources=["s1"]),
    )
    assert missing["compression_task"]["downgraded"] is True
    assert missing["compression_task"]["validation_report_json"]["reliable"] is False

    def slow() -> str:
        time.sleep(0.2)
        return search_output()

    timeout = CompressionWorkerService(settings).run_task(
        config_id=config["id"],
        input_payload={"results": ["a"]},
        source_refs=["s1", "s2"],
        provider_call=slow,
    )
    assert timeout["compression_task"]["status"] == "timeout"
    assert timeout["compression_task"]["downgrade_reason"] == "timeout"


def test_compression_worker_cannot_read_public_memory_or_private_notebook(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    model = create_compression_model(settings)
    conversation = ConversationService(settings).create_conversation(space_id="space-app-room-area", title="m16 denied")
    ConversationService(settings).add_message(conversation_id=conversation["id"], role="user", content="compress me")
    with pytest.raises(AppError) as exc_info:
        ContextBuilderService(settings).build(
            ContextBuildRequest(
                request_id="m16-worker-denied",
                conversation_id=conversation["id"],
                branch_id=None,
                model_instance_id=model["id"],
                requested_sources=("system_identity", "messages", "public_core_memory", "private_notebook"),
                required_sources=("system_identity", "messages"),
                metadata={"memory_mode": 3},
            )
        )
    assert exc_info.value.code == "PTA-CONTEXT-0403"


def test_context_badge_displays_compression_tokens_and_downgrade_state(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    core = ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id="gpt-core",
        user_display_name="GPT",
        system_identity_type="core_ai",
        core_ai_binding="gpt",
        runtime_role="main_chat",
        owner_scope_type="global",
        is_default_for_binding=True,
    )
    conversation = ConversationService(settings).create_conversation(space_id="space-app-room-area", title="compression badge")
    ConversationService(settings).add_message(conversation_id=conversation["id"], role="user", content="answer with compressed context")
    result = ContextBuilderService(settings).build(
        ContextBuildRequest(
            request_id="m16-compression-badge",
            conversation_id=conversation["id"],
            branch_id=None,
            model_instance_id=core["id"],
            requested_sources=("system_identity", "messages", "compression_layer"),
            required_sources=("system_identity", "messages"),
            metadata={
                "compression_layer": {
                    "compression_task_record_id": "task-x",
                    "compressed_context_for_main_model": "Compressed prior context.",
                    "input_token_estimate": 120,
                    "output_token_estimate": 40,
                    "saved_token_estimate": 80,
                    "downgraded": False,
                    "downgrade_reason": "",
                }
            },
        )
    )
    badge = result.context_badge_summary
    assert badge["compression_used"] is True
    assert badge["compression_input_tokens"] == 120
    assert badge["compression_output_tokens"] == 40
    assert badge["compression_saved_tokens"] == 80
    assert badge["compression_downgraded"] is False


def test_compression_worker_api_routes(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    model = create_compression_model(settings, upstream="chatgpt-mini", runtime_role="title_generator")
    client = TestClient(create_app(settings))
    created = client.post(
        "/api/compression-workers/configs",
        json={
            "model_instance_id": model["id"],
            "config_key": "title-mini",
            "name": "Title mini",
            "runtime_role": "title_generator",
            "task_type": "title_generation",
        },
        headers={"X-Idempotency-Key": "m16-compression-config-v1"},
    )
    assert created.status_code == 200
    pending_id = created.json()["pending_change"]["id"]
    assert client.get("/api/compression-workers/configs").json()["compression_configs"] == []
    assert client.post(f"/api/pending-changes/{pending_id}/confirm", json={}).status_code == 200
    applied = client.post(f"/api/pending-changes/{pending_id}/apply", json={})
    assert applied.status_code == 200, applied.text
    config_id = applied.json()["pending_change"]["apply_result"]["compression_config"]["id"]
    run = client.post(
        f"/api/compression-workers/configs/{config_id}/run",
        json={"input_payload": {"text": "hello"}, "raw_output_text": json.dumps({"title": "Hello"})},
    )
    assert run.status_code == 200
    assert run.json()["compression_task"]["status"] == "success"

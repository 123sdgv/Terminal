from __future__ import annotations

import json
import time
import zipfile
from pathlib import Path

import pytest

from private_ai_terminal.context_builder.contracts import ContextBuildRequest
from private_ai_terminal.context_builder.service import ContextBuilderService
from private_ai_terminal.db.connection import close_quietly, connect_sqlite
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.services.backup_transfer_service import BackupTransferService
from private_ai_terminal.services.compression_worker_service import CompressionWorkerService
from private_ai_terminal.services.conversation_service import ConversationService
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.external_output_service import ExternalOutputService
from private_ai_terminal.services.memory_service import MemoryService
from private_ai_terminal.services.model_instance_service import ModelInstanceService
from private_ai_terminal.services.pending_change_service import PendingChangeService
from private_ai_terminal.services.space_service import SpaceService

LATEST_FINAL = "20260801_0039_v42_worldbook_contracts"


def make_settings(tmp_path: Path):
    from private_ai_terminal.api.config import Settings

    return Settings(app_env="test", data_dir=tmp_path, debug=False)


def upgrade(tmp_path: Path):
    settings = make_settings(tmp_path)
    DatabaseService(settings).upgrade()
    return settings


def create_core(settings, binding: str, upstream: str, *, default: bool = False) -> dict:
    return ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id=upstream,
        user_display_name=binding.upper(),
        system_identity_type="core_ai",
        core_ai_binding=binding,
        runtime_role="main_chat",
        owner_scope_type="global",
        is_default_for_binding=default,
    )


def create_external(settings, room_id: str, *, object_id: str | None = None, allowed_objects: list[str] | None = None) -> dict:
    return ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id="claude-4.5-haiku",
        user_display_name="haiku room helper",
        system_identity_type="room_external_model",
        core_ai_binding=None,
        runtime_role="creative_assistant",
        owner_scope_type="object_scoped" if object_id else "app_room_scoped",
        owner_space_id=room_id,
        owner_object_id=object_id,
        allowed_memory_layers=["space_memory", "object_memory"],
        allowed_object_ids=allowed_objects or ([] if object_id is None else [object_id]),
    )


def test_full_e2e_identity_context_memory_pending_log_and_backup_restore(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    assert DatabaseService(settings).status()["current_version"] == LATEST_FINAL
    room = SpaceService(settings).create_space(parent_id="space-root", space_type="app_room", name="M21 Room", default_memory_mode=2)
    core = create_core(settings, "gpt", "gpt-5.5-main", default=True)
    conversation = ConversationService(settings).create_conversation(space_id=room["id"], title="M21 E2E")
    user = ConversationService(settings).add_message(conversation_id=conversation["id"], role="user", content="start e2e")
    assistant = ConversationService(settings).add_message(
        conversation_id=conversation["id"],
        role="assistant",
        content="core response",
        author_type="core_ai",
        author_model_instance_id=core["id"],
    )
    edited = ConversationService(settings).edit_message(message_id=user["message"]["id"], content="start e2e edited", actor_id="tester")
    branch = ConversationService(settings).regenerate_from_message(source_message_id=user["message"]["id"], assistant_content="regenerated answer")
    ConversationService(settings).truncate_from_message(message_id=user["message"]["id"])
    card = MemoryService(settings).create_candidate(owner_scope="app_room", owner_space_id=room["id"], title="M21 candidate", summary="candidate summary")
    proposed = PendingChangeService(settings).propose_change(
        change_type="memory_update",
        target_type="memory_cards",
        operation="memory.card.update",
        target_id=card["id"],
        proposed_after={"summary": "candidate summary"},
        apply_payload={"noop": True},
        actor_type="core_ai",
        model_instance_id=core["id"],
        system_identity_type="core_ai",
        core_ai_binding="gpt",
        runtime_role="main_chat",
    )
    assert proposed["pending_change"]["status"] in {"proposed", "awaiting_confirmation"}
    ctx = ContextBuilderService(settings).build(
        ContextBuildRequest(
            request_id="m21-e2e-context",
            conversation_id=conversation["id"],
            branch_id=None,
            model_instance_id=core["id"],
            requested_sources=("system_identity", "messages", "space_memory", "public_core_memory", "private_notebook"),
            required_sources=("system_identity", "messages"),
            metadata={"memory_mode": 3},
        )
    )
    assert ctx.context_badge_summary["system_identity_type"] == "core_ai"
    assert ctx.context_badge_summary["core_ai_binding"] == "gpt"
    assert ctx.record_id
    package = BackupTransferService(settings).create_consistent_backup(tmp_path / "m21-backups")
    restore_path = tmp_path / "m21-restore.sqlite3"
    restored = BackupTransferService(settings).restore_backup_package(Path(package["package_path"]), restore_path=restore_path)
    assert restored["restored"] is True
    conn = connect_sqlite(restore_path)
    try:
        assert conn.execute("SELECT COUNT(*) FROM message_versions WHERE message_id = ?", (user["message"]["id"],)).fetchone()[0] >= 2
        assert conn.execute("SELECT COUNT(*) FROM conversation_branches WHERE conversation_id = ?", (conversation["id"],)).fetchone()[0] >= 2
        assert conn.execute("SELECT COUNT(*) FROM context_build_records WHERE id = ?", (ctx.record_id,)).fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM logs WHERE action_type IN ('message.edit','conversation_branch.regenerate')").fetchone()[0] >= 2
    finally:
        close_quietly(conn)


def test_core_identity_switch_same_binding_and_non_core_name_attack(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    old = create_core(settings, "claude", "claude-4.5-sonnet", default=True)
    new = create_core(settings, "claude", "claude-4.6-sonnet", default=True)
    identity = ModelInstanceService(settings).get_core_ai_identity("claude")
    assert identity["current_model_instance_id"] == new["id"]
    for model in (old, new):
        caps = ModelInstanceService(settings).calculate_capabilities(model["id"])["capabilities"]
        assert caps["can_enter_core_mainline"] is True
        assert caps["can_read_public_core_long_term_memory"] is True
    room = SpaceService(settings).create_space(parent_id="space-root", space_type="app_room", name="M21 Attack Room")
    haiku = create_external(settings, room["id"])
    caps = ModelInstanceService(settings).calculate_capabilities(haiku["id"])["capabilities"]
    assert caps["can_enter_core_mainline"] is False
    assert caps["can_read_public_core_long_term_memory"] is False
    assert caps["can_read_own_core_private_notebook"] is False


def test_external_compression_object_and_notebook_overreach_are_rejected_and_logged(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    room = SpaceService(settings).create_space(parent_id="space-root", space_type="app_room", name="M21 Scope Room", default_memory_mode=2)
    object_a = SpaceService(settings).create_space(parent_id=room["id"], space_type="object", name="Object A", default_memory_mode=2)
    object_b = SpaceService(settings).create_space(parent_id=room["id"], space_type="object", name="Object B", default_memory_mode=2)
    model = create_external(settings, room["id"], object_id=object_a["id"], allowed_objects=[object_a["id"]])
    conversation = ConversationService(settings).create_conversation(space_id=room["id"], title="M21 object attack")
    ConversationService(settings).add_message(conversation_id=conversation["id"], role="user", content="try object b")
    with pytest.raises(AppError) as object_exc:
        ContextBuilderService(settings).build(
            ContextBuildRequest(
                request_id="m21-object-idor",
                conversation_id=conversation["id"],
                branch_id=None,
                model_instance_id=model["id"],
                space_id=room["id"],
                object_id=object_b["id"],
                requested_sources=("system_identity", "messages", "object_memory"),
                required_sources=("system_identity", "messages"),
                metadata={"memory_mode": 2},
            )
        )
    assert object_exc.value.code == "PTA-CONTEXT-0403"
    with pytest.raises(AppError):
        ContextBuilderService(settings).build(
            ContextBuildRequest(
                request_id="m21-external-notebook-denied",
                conversation_id=conversation["id"],
                branch_id=None,
                model_instance_id=model["id"],
                requested_sources=("system_identity", "messages", "private_notebook", "public_core_memory"),
                required_sources=("system_identity", "messages"),
                metadata={"memory_mode": 3},
            )
        )
    compression_model = ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id="grok-4-fast",
        user_display_name="system organizer",
        system_identity_type="compression_worker",
        core_ai_binding=None,
        runtime_role="search_compressor",
        owner_scope_type="tool_scoped",
    )
    with pytest.raises(AppError):
        ContextBuilderService(settings).build(
            ContextBuildRequest(
                request_id="m21-compression-public-denied",
                conversation_id=conversation["id"],
                branch_id=None,
                model_instance_id=compression_model["id"],
                requested_sources=("system_identity", "messages", "public_core_memory"),
                required_sources=("system_identity", "messages"),
                metadata={"memory_mode": 3},
            )
        )
    conn = connect_sqlite(settings.database_path)
    try:
        denied = conn.execute("SELECT COUNT(*) FROM logs WHERE action_type LIKE '%access_denied%' OR status='blocked'").fetchone()[0]
    finally:
        close_quietly(conn)
    assert denied >= 1


def test_raw_external_output_does_not_enter_core_context_and_export_excludes_it(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    room = SpaceService(settings).create_space(parent_id="space-root", space_type="app_room", name="M21 Raw Room")
    external = create_external(settings, room["id"])
    core = create_core(settings, "gpt", "gpt-final", default=True)
    conversation = ConversationService(settings).create_conversation(space_id=room["id"], title="raw isolation")
    message = ConversationService(settings).add_message(conversation_id=conversation["id"], role="user", content="raw output")
    output = ExternalOutputService(settings).record_output(
        model_instance_id=external["id"],
        conversation_id=conversation["id"],
        message_id=message["message"]["id"],
        raw_output_snapshot={"text": "RAW_SECRET_EXTERNAL_OUTPUT"},
    )
    assert output["must_not_export_raw"] is True
    export = BackupTransferService(settings).export_data_package(tmp_path / "exports")
    with zipfile.ZipFile(export["package_path"]) as zf:
        text = zf.read("export/export.json").decode("utf-8")
    assert "RAW_SECRET_EXTERNAL_OUTPUT" not in text
    ctx = ContextBuilderService(settings).build(
        ContextBuildRequest(
            request_id="m21-core-no-raw",
            conversation_id=conversation["id"],
            branch_id=None,
            model_instance_id=core["id"],
            requested_sources=("system_identity", "messages"),
            required_sources=("system_identity", "messages"),
        )
    )
    assert "RAW_SECRET_EXTERNAL_OUTPUT" not in json.dumps(ctx.items_included, ensure_ascii=False)


def test_failure_injection_timeout_json_source_and_zip_slip_rejections(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    model = ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id="qwen-local-summary",
        user_display_name="compressor",
        system_identity_type="compression_worker",
        core_ai_binding=None,
        runtime_role="search_compressor",
        owner_scope_type="tool_scoped",
    )
    config = CompressionWorkerService(settings).create_config(
        model_instance_id=model["id"],
        config_key="m21-failure-slot",
        name="M21 slot",
        runtime_role="search_compressor",
        task_type="search_result_compression",
        timeout_seconds=0.05,
    )

    def slow() -> str:
        time.sleep(0.2)
        return "{}"

    timeout = CompressionWorkerService(settings).run_task(config_id=config["id"], input_payload={"results": ["a"]}, source_refs=["s1"], provider_call=slow)
    assert timeout["compression_task"]["status"] == "timeout"
    invalid = CompressionWorkerService(settings).run_task(config_id=config["id"], input_payload={"results": ["a"]}, source_refs=["s1"], raw_output_text="not json")
    assert invalid["compression_task"]["downgraded"] is True
    missing_source = CompressionWorkerService(settings).run_task(
        config_id=config["id"],
        input_payload={"results": ["a"]},
        source_refs=["s1", "s2"],
        raw_output_text=json.dumps({
            "compressed_context_for_main_model": "x",
            "key_facts": [],
            "sources_used": ["s1"],
            "duplicate_sources": [],
            "uncertain_or_conflicting": [],
            "missing_info": [],
            "warnings": [],
        }),
    )
    assert missing_source["compression_task"]["validation_report_json"]["reliable"] is False
    bad_zip = tmp_path / "bad.zip"
    with zipfile.ZipFile(bad_zip, "w") as zf:
        zf.writestr("../../evil.txt", "bad")
    with pytest.raises(AppError):
        BackupTransferService(settings).validate_package(bad_zip)


def test_final_release_evidence_files_and_limits_are_present() -> None:
    root = Path(__file__).resolve().parents[1]
    report = (root / "FINAL_RELEASE_REPORT_M21.md").read_text(encoding="utf-8")
    checklist = (root / "RELEASE_CHECKLIST_M21.md").read_text(encoding="utf-8")
    readme = (root / "README.md").read_text(encoding="utf-8")
    for marker in ["已完成", "部分完成", "未完成", "未测试", "二十二条底层铁律"]:
        assert marker in report
    for marker in ["M20", "M21", "backup-package", "migration-drill", "known limitations"]:
        assert marker.lower() in (report + checklist + readme).lower()

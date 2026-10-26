from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.connection import close_quietly, connect_sqlite
from private_ai_terminal.db.migration_runner import MigrationRunner
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.space_service import SpaceService


def make_settings(tmp_path: Path) -> Settings:
    return Settings(app_env="test", data_dir=tmp_path, debug=False)


def count_rows(database_path: Path, table: str) -> int:
    connection = connect_sqlite(database_path)
    try:
        return int(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
    finally:
        close_quietly(connection)


def find_child(node: dict, name: str) -> dict:
    for child in node["children"]:
        if child["name"] == name:
            return child
    raise AssertionError(f"missing child {name}")


def test_m03_migration_seeds_root_core_memory_app_room_areas(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)

    applied = DatabaseService(settings).upgrade()

    assert applied == [
        "20260625_0001_m02_base_persistence",
        "20260625_0002_m03_space_tree_settings_prompts",
        "20260625_0003_m04_model_instances_core_ai_identities",
        "20260625_0004_m05_provider_gateway_api_keys",
        "20260625_0005_m06_conversations_messages_versions_branches",
        "20260625_0006_m07_audit_policy_pending_changes",
        "20260625_0007_m08_core_ai_invocation_isolation",
        "20260625_0008_m09_context_builder_records",
        "20260625_0009_m11_space_object_memory_cards",
        "20260626_0010_m12_public_core_memory",
        "20260626_0011_m13_private_notebooks",
        "20260626_0012_m14_reference_bridges",
        "20260626_0013_m15_external_api_scopes",
        "20260626_0014_m16_compression_workers",
        "20260626_0015_m20_backup_import_export",
        "20260629_0016_m23_provider_role_registry",
        "20260629_0017_m25_projects_files_canvas",
        "20260629_0018_m26_python_sandbox",
        "20260629_0019_m27_search_evidence",
        "20260629_0020_m28_media_voice",
        "20260629_0021_m30_alive_memory",
        "20260629_0022_m29_mcp_compat",
        "20260723_0023_m31_cli_runtime",
        "20260723_0024_m35_cli_orchestrator",
        "20260728_0025_v42_artifact_archive",
        "20260728_0026_v42_reference_bridge_packages",
        "20260728_0027_v42_retention_purge",
        "20260730_0028_v42_notebook_access",
        "20260730_0029_v42_permission_kernel",
        "20260730_0030_v42_capability_registry",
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
    tree = SpaceService(settings).tree()
    assert len(tree) == 1
    root = tree[0]
    assert root["id"] == "space-root"
    assert root["space_type"] == "root"
    assert find_child(root, "核心 AI 区")["space_type"] == "core_ai_area"
    assert find_child(root, "公共核心长期记忆")["space_type"] == "public_core_memory_space"
    assert find_child(root, "应用房间区")["app_type"] == "app_room_area"
    core_area = find_child(root, "核心 AI 区")
    seeded_core_names = {child["name"] for child in core_area["children"]}
    assert {"Gemini 主线", "GPT 主线", "Claude 主线", "Grok 主线"}.issubset(seeded_core_names)
    assert {"Gemini 私人 Notebook", "GPT 私人 Notebook", "Claude 私人 Notebook", "Grok 私人 Notebook"}.issubset(seeded_core_names)


def test_create_move_sort_archive_restore_space_and_persist_after_reopen(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    DatabaseService(settings).upgrade()
    service = SpaceService(settings)

    room = service.create_space(parent_id="space-app-room-area", space_type="app_room", name="测试房间", app_type="test_room")
    cabinet = service.create_space(parent_id=room["id"], space_type="cabinet", name="资料柜", sort_order=30)
    character = service.create_space(parent_id=cabinet["id"], space_type="character", name="角色 A")
    moved = service.move_space(space_id=character["id"], new_parent_id=room["id"], sort_order=5)
    assert moved["parent_id"] == room["id"]
    assert moved["sort_order"] == 5
    resorted = service.reorder_space(space_id=cabinet["id"], sort_order=1)
    assert resorted["sort_order"] == 1
    archived = service.archive_space(space_id=character["id"])
    assert archived["is_archived"] is True
    assert count_rows(settings.database_path, "spaces") >= 16
    restored = service.restore_space(space_id=character["id"])
    assert restored["is_archived"] is False

    reopened_service = SpaceService(settings)
    reopened = reopened_service.get_space(character["id"])
    assert reopened["parent_id"] == room["id"]
    assert reopened["is_archived"] is False

    with SQLiteUnitOfWork(settings.database_path) as uow:
        assert uow.connection is not None
        log_count = uow.connection.execute("SELECT COUNT(*) FROM logs WHERE action_type LIKE 'space.%'").fetchone()[0]
        uow.commit()
    assert log_count >= 6


def test_cannot_move_space_under_self_or_descendant(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    DatabaseService(settings).upgrade()
    service = SpaceService(settings)
    room = service.create_space(parent_id="space-app-room-area", space_type="app_room", name="循环测试房间")
    cabinet = service.create_space(parent_id=room["id"], space_type="cabinet", name="循环柜")
    item = service.create_space(parent_id=cabinet["id"], space_type="document", name="循环文档")

    with pytest.raises(AppError) as self_error:
        service.move_space(space_id=cabinet["id"], new_parent_id=cabinet["id"])
    assert self_error.value.code == "PTA-SPACE-1001"

    with pytest.raises(AppError) as descendant_error:
        service.move_space(space_id=room["id"], new_parent_id=item["id"])
    assert descendant_error.value.code == "PTA-SPACE-1002"


def test_illegal_type_and_parent_combinations_are_rejected(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    DatabaseService(settings).upgrade()
    service = SpaceService(settings)
    room = service.create_space(parent_id="space-app-room-area", space_type="app_room", name="层级测试房间")

    with pytest.raises(AppError) as invalid_type:
        service.create_space(parent_id=room["id"], space_type="bad_type", name="坏类型")
    assert invalid_type.value.code == "PTA-SPACE-1000"

    with pytest.raises(AppError) as invalid_parent:
        service.create_space(parent_id=room["id"], space_type="core_ai_mainline", name="伪 Claude 主线")
    assert invalid_parent.value.code == "PTA-SPACE-1011"

    with pytest.raises(AppError) as missing_binding:
        service.create_space(parent_id="space-core-ai-area", space_type="core_ai_private_notebook", name="无绑定本子")
    assert missing_binding.value.code == "PTA-SPACE-1012"


def test_archive_does_not_physical_delete_or_cascade(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    DatabaseService(settings).upgrade()
    service = SpaceService(settings)
    room = service.create_space(parent_id="space-app-room-area", space_type="app_room", name="归档房间")
    cabinet = service.create_space(parent_id=room["id"], space_type="cabinet", name="仍存在的柜子")

    before_count = count_rows(settings.database_path, "spaces")
    service.archive_space(space_id=room["id"])
    after_count = count_rows(settings.database_path, "spaces")
    child_after_parent_archive = service.get_space(cabinet["id"])

    assert after_count == before_count
    assert child_after_parent_archive["is_archived"] is False
    with pytest.raises(AppError) as restore_child_blocked:
        service.archive_space(space_id=cabinet["id"])
        service.restore_space(space_id=cabinet["id"])
    assert restore_child_blocked.value.code == "PTA-SPACE-1007"


def test_space_api_exposes_permission_gated_tree_mutations_and_errors(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    DatabaseService(settings).upgrade()
    client = TestClient(create_app(settings))

    proposed_create = client.post(
        "/api/spaces",
        json={"parent_id": "space-app-room-area", "space_type": "app_room", "name": "API 房间"},
        headers={"X-Idempotency-Key": "m03-space-create-api-room-v1"},
    )
    assert proposed_create.status_code == 200
    assert all(node["name"] != "API 房间" for node in client.get("/api/spaces/tree").json()["spaces"])
    create_pending_id = proposed_create.json()["pending_change"]["id"]
    assert client.post(f"/api/pending-changes/{create_pending_id}/confirm", json={}).status_code == 200
    applied_create = client.post(f"/api/pending-changes/{create_pending_id}/apply", json={})
    assert applied_create.status_code == 200
    room_id = applied_create.json()["pending_change"]["apply_result"]["space"]["id"]

    proposed_sort = client.patch(
        f"/api/spaces/{room_id}/sort",
        json={"sort_order": 2},
        headers={"X-Idempotency-Key": "m03-space-sort-api-room-v1"},
    )
    assert proposed_sort.status_code == 200
    assert client.get(f"/api/spaces/{room_id}").json()["space"]["sort_order"] != 2
    sort_pending_id = proposed_sort.json()["pending_change"]["id"]
    assert client.post(f"/api/pending-changes/{sort_pending_id}/confirm", json={}).status_code == 200
    applied_sort = client.post(f"/api/pending-changes/{sort_pending_id}/apply", json={})
    assert applied_sort.status_code == 200
    assert applied_sort.json()["pending_change"]["apply_result"]["space"]["sort_order"] == 2

    tree = client.get("/api/spaces/tree")
    assert tree.status_code == 200
    assert tree.json()["spaces"][0]["id"] == "space-root"

    rejected = client.post(
        "/api/spaces",
        json={"parent_id": room_id, "space_type": "core_ai_mainline", "name": "非法主线"},
        headers={"X-Idempotency-Key": "m03-space-invalid-mainline-v1"},
    )
    assert rejected.status_code == 400
    assert rejected.json()["error"]["code"] == "PTA-SPACE-1011"

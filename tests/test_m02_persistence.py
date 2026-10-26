from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path

import pytest

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.common import utc_now
from private_ai_terminal.db.connection import close_quietly, connect_sqlite
from private_ai_terminal.db.errors import DatabaseBusyError, MigrationError
from private_ai_terminal.db.migration_runner import MigrationRunner
from private_ai_terminal.db.migration_types import Migration
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.services.database_service import DatabaseService


def settings_for(tmp_path: Path) -> Settings:
    return Settings(app_env="test", data_dir=tmp_path, debug=False)


def table_names(database_path: Path) -> set[str]:
    connection = connect_sqlite(database_path)
    try:
        rows = connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"
        ).fetchall()
        return {str(row["name"]) for row in rows}
    finally:
        close_quietly(connection)


def test_empty_database_upgrades_to_latest_schema(tmp_path: Path) -> None:
    database_path = tmp_path / "app.sqlite3"
    runner = MigrationRunner(database_path)

    applied = runner.upgrade()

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
    assert runner.status()["is_latest"] is True
    assert {
        "schema_migrations",
        "settings",
        "prompts",
        "prompt_versions",
        "logs",
        "backups",
        "spaces",
        "model_instances",
        "core_ai_identities",
        "api_key_refs",
        "provider_invocation_records",
        "conversations",
        "conversation_branches",
        "messages",
        "message_versions",
        "message_token_stats",
        "policy_decisions",
        "pending_changes",
        "permission_confirmations",
        "core_ai_invocation_records",
        "third_person_summary_slots",
        "context_build_records",
        "context_build_record_items",
        "context_source_status_records",
        "memory_cards",
        "memory_links",
        "embedding_models",
        "public_memory_chunks",
        "public_memory_embeddings",
        "private_notebooks",
        "private_notebook_databases",
        "private_notebook_pages",
        "private_notebook_blocks",
        "private_notebook_decorations",
        "reference_bridges",
        "local_compression_configs",
        "compression_task_records",
        "backup_package_manifests",
        "data_transfer_records",
        "provider_groups",
        "provider_configs",
        "model_role_slots",
        "model_role_assignments",
        "projects",
        "project_conversation_links",
        "project_files",
        "canvas_states",
        "canvas_tabs",
        "python_sandbox_jobs",
        "python_sandbox_files",
        "search_tool_configs",
        "search_runs",
        "search_evidence_items",
        "media_tool_configs",
        "media_assets",
        "media_tasks",
        "cli_sessions",
        "cli_runs",
        "cli_events",
        "cli_change_sets",
        "cli_change_files",
    }.issubset(table_names(database_path))


def test_repeated_upgrade_preserves_existing_data(tmp_path: Path) -> None:
    database_path = tmp_path / "app.sqlite3"
    MigrationRunner(database_path).upgrade()

    with SQLiteUnitOfWork(database_path) as uow:
        assert uow.settings is not None
        setting_id = uow.settings.set_value("theme", {"mode": "dark"})
        uow.commit()

    applied_again = MigrationRunner(database_path).upgrade()

    with SQLiteUnitOfWork(database_path) as uow:
        assert uow.settings is not None
        assert uow.settings.get_value("theme") == {"mode": "dark"}
        uow.commit()
    assert applied_again == []
    assert setting_id


def test_migration_failure_rolls_back_partial_schema(tmp_path: Path) -> None:
    database_path = tmp_path / "broken.sqlite3"
    failing_migration = Migration(
        version="20990101_0001_failing",
        name="failing migration",
        upgrade_sql="""
        CREATE TABLE should_not_remain (id TEXT PRIMARY KEY);
        INSERT INTO missing_table(id) VALUES ('x');
        """,
    )
    runner = MigrationRunner(database_path, migrations=[failing_migration])

    with pytest.raises(MigrationError):
        runner.upgrade()

    assert "should_not_remain" not in table_names(database_path)
    connection = connect_sqlite(database_path)
    try:
        rows = connection.execute("SELECT version FROM schema_migrations").fetchall()
        assert rows == []
    finally:
        close_quietly(connection)


def test_foreign_keys_are_enabled_and_invalid_prompt_version_is_rejected(tmp_path: Path) -> None:
    database_path = tmp_path / "app.sqlite3"
    MigrationRunner(database_path).upgrade()
    connection = connect_sqlite(database_path)
    try:
        assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """
                INSERT INTO prompt_versions(
                    id, prompt_id, version_number, content, content_text_count,
                    created_at, updated_at
                )
                VALUES (?, ?, 1, ?, 4, ?, ?)
                """,
                ("version-x", "missing-prompt", "body", utc_now(), utc_now()),
            )
            connection.execute("COMMIT")
    finally:
        if connection.in_transaction:
            connection.execute("ROLLBACK")
        close_quietly(connection)


def test_unit_of_work_rolls_back_uncommitted_or_failed_writes(tmp_path: Path) -> None:
    database_path = tmp_path / "app.sqlite3"
    MigrationRunner(database_path).upgrade()

    with pytest.raises(RuntimeError):
        with SQLiteUnitOfWork(database_path) as uow:
            assert uow.settings is not None
            uow.settings.set_value("not_committed", {"value": 1})

    with pytest.raises(ValueError):
        with SQLiteUnitOfWork(database_path) as uow:
            assert uow.settings is not None
            uow.settings.set_value("failed", {"value": 2})
            raise ValueError("force rollback")

    with SQLiteUnitOfWork(database_path) as uow:
        assert uow.settings is not None
        assert uow.settings.get_value("not_committed") is None
        assert uow.settings.get_value("failed") is None
        uow.commit()


def test_json_utc_timestamp_and_soft_archive_rules(tmp_path: Path) -> None:
    database_path = tmp_path / "app.sqlite3"
    MigrationRunner(database_path).upgrade()

    with SQLiteUnitOfWork(database_path) as uow:
        assert uow.settings is not None
        setting_id = uow.settings.set_value("json_rule", {"items": [1, 2], "enabled": True})
        uow.settings.archive(setting_id)
        uow.commit()

    connection = connect_sqlite(database_path)
    try:
        row = connection.execute("SELECT * FROM settings WHERE id = ?", (setting_id,)).fetchone()
        assert row["is_archived"] == 1
        assert str(row["created_at"]).endswith("Z")
        assert str(row["updated_at"]).endswith("Z")
        assert str(row["archived_at"]).endswith("Z")
        assert connection.execute("SELECT json_valid(value_json) FROM settings WHERE id = ?", (setting_id,)).fetchone()[0] == 1
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                """
                INSERT INTO settings(id, key, value_json, created_at, updated_at, metadata_json)
                VALUES ('bad-json', 'bad', '{', ?, ?, '{}')
                """,
                (utc_now(), utc_now()),
            )
    finally:
        close_quietly(connection)


def test_basic_concurrent_write_handling_reports_busy_database(tmp_path: Path) -> None:
    database_path = tmp_path / "app.sqlite3"
    MigrationRunner(database_path).upgrade()
    first = connect_sqlite(database_path, timeout_seconds=1.0)
    first.execute("BEGIN IMMEDIATE")
    errors: list[Exception] = []

    def second_writer() -> None:
        try:
            with SQLiteUnitOfWork(database_path, timeout_seconds=0.05) as uow:
                assert uow.settings is not None
                uow.settings.set_value("writer", {"ok": True})
                uow.commit()
        except Exception as exc:
            errors.append(exc)

    thread = threading.Thread(target=second_writer)
    thread.start()
    thread.join(timeout=2.0)
    first.execute("ROLLBACK")
    close_quietly(first)

    assert errors
    assert isinstance(errors[0], DatabaseBusyError)


def test_backup_snapshot_and_restore_drill(tmp_path: Path) -> None:
    settings = settings_for(tmp_path)
    service = DatabaseService(settings)
    service.upgrade()
    with SQLiteUnitOfWork(settings.database_path) as uow:
        assert uow.settings is not None
        uow.settings.set_value("restore_marker", {"version": 1})
        uow.commit()

    snapshot = service.create_backup_snapshot(tmp_path / "snapshots", reason="test snapshot")
    with SQLiteUnitOfWork(settings.database_path) as uow:
        assert uow.settings is not None
        uow.settings.set_value("restore_marker", {"version": 2})
        uow.commit()
    restored = service.restore_snapshot_to_path(Path(snapshot["backup_path"]), tmp_path / "restored" / "copy.sqlite3")

    with SQLiteUnitOfWork(Path(restored["restore_path"])) as uow:
        assert uow.settings is not None
        assert uow.settings.get_value("restore_marker") == {"version": 1}
        uow.commit()


def test_reversible_migration_downgrade_is_available_for_isolated_drill(tmp_path: Path) -> None:
    database_path = tmp_path / "app.sqlite3"
    runner = MigrationRunner(database_path)
    runner.upgrade()

    downgraded = runner.downgrade_latest_for_restore_drill()

    assert downgraded == "20260801_0039_v42_worldbook_contracts"
    names = table_names(database_path)
    assert "cli_runtime_readiness_reports" in names
    assert "capability_context_results" in names
    connection = connect_sqlite(database_path)
    try:
        session_columns = {row["name"] for row in connection.execute("PRAGMA table_info(cli_sessions)")}
        search_columns = {row["name"] for row in connection.execute("PRAGMA table_info(search_runs)")}
        mcp_server_columns = {row["name"] for row in connection.execute("PRAGMA table_info(mcp_servers)")}
        mcp_invocation_columns = {row["name"] for row in connection.execute("PRAGMA table_info(mcp_tool_invocations)")}
        media_task_columns = {row["name"] for row in connection.execute("PRAGMA table_info(media_tasks)")}
        sandbox_columns = {row["name"] for row in connection.execute("PRAGMA table_info(python_sandbox_jobs)")}
        cli_columns = {row["name"] for row in connection.execute("PRAGMA table_info(cli_runs)")}
    finally:
        close_quietly(connection)
    assert "readiness_report_id" in session_columns
    assert "execution_mode" in search_columns
    assert "capability_context_result_id" in search_columns
    assert "env_key_refs_json" in mcp_server_columns
    assert "execution_mode" in mcp_invocation_columns
    assert "execution_mode" in media_task_columns
    assert "worldbook_entries" not in names
    assert "worldbook_versions" not in names
    assert "skill_definitions" in names
    assert "skill_versions" in names
    assert "space_skill_bindings" in names
    assert "skill_runs" in names
    assert "capability_invocation_id" in sandbox_columns
    assert "capability_context_result_id" in sandbox_columns
    assert "capability_invocation_id" in cli_columns
    assert "capability_context_result_id" in cli_columns
    assert runner.downgrade_latest_for_restore_drill() == "20260801_0038_v42_skill_contracts"
    names = table_names(database_path)
    assert "skill_definitions" not in names
    assert "skill_versions" not in names
    assert "space_skill_bindings" not in names
    assert "skill_runs" not in names
    assert runner.downgrade_latest_for_restore_drill() == "20260731_0037_v42_trusted_media_provider"
    connection = connect_sqlite(database_path)
    try:
        media_task_columns = {row["name"] for row in connection.execute("PRAGMA table_info(media_tasks)")}
    finally:
        close_quietly(connection)
    assert "execution_mode" not in media_task_columns
    assert runner.downgrade_latest_for_restore_drill() == "20260731_0036_v42_trusted_mcp_runner"
    assert runner.downgrade_latest_for_restore_drill() == "20260731_0035_v42_trusted_search_provider"
    connection = connect_sqlite(database_path)
    try:
        search_columns = {row["name"] for row in connection.execute("PRAGMA table_info(search_runs)")}
    finally:
        close_quietly(connection)
    assert "execution_mode" not in search_columns
    assert runner.downgrade_latest_for_restore_drill() == "20260731_0034_v42_cli_runtime_readiness"
    names = table_names(database_path)
    assert "cli_runtime_readiness_reports" not in names
    assert runner.downgrade_latest_for_restore_drill() == "20260731_0033_v42_trusted_runtime_results"
    connection = connect_sqlite(database_path)
    try:
        sandbox_columns = {row["name"] for row in connection.execute("PRAGMA table_info(python_sandbox_jobs)")}
        cli_columns = {row["name"] for row in connection.execute("PRAGMA table_info(cli_runs)")}
    finally:
        close_quietly(connection)
    assert "capability_invocation_id" not in sandbox_columns
    assert "capability_context_result_id" not in sandbox_columns
    assert "capability_invocation_id" not in cli_columns
    assert "capability_context_result_id" not in cli_columns
    assert "memory_recall_configs" in names
    assert "memory_recall_runs" in names
    assert "memory_recall_candidates" in names
    assert "future_hooks" in names
    assert "capability_registry" in names
    assert "space_capability_bindings" in names
    assert "turn_capability_selections" in names
    assert "capability_invocations" in names
    assert "capability_effective_snapshots" in names
    assert "pending_action_items" in names
    assert "permission_confirmation_items" in names
    assert "pending_execution_reviews" in names
    assert "write_command_receipts" in names
    assert "notebook_access_requests" in names
    assert "notebook_access_grants" in names
    assert "notebook_read_sessions" in names

    assert runner.downgrade_latest_for_restore_drill() == "20260731_0032_v42_capability_context_results"
    names = table_names(database_path)
    assert "capability_context_results" not in names
    assert "memory_recall_configs" in names

    assert runner.downgrade_latest_for_restore_drill() == "20260731_0031_v42_memory_recall"
    names = table_names(database_path)
    assert "memory_recall_configs" not in names
    assert "memory_recall_runs" not in names
    assert "memory_recall_candidates" not in names
    assert "future_hooks" not in names
    assert "capability_registry" in names

    assert runner.downgrade_latest_for_restore_drill() == "20260730_0030_v42_capability_registry"
    names = table_names(database_path)
    assert "capability_registry" not in names
    assert "space_capability_bindings" not in names
    assert "turn_capability_selections" not in names
    assert "capability_invocations" not in names
    assert "capability_effective_snapshots" not in names
    assert "pending_action_items" in names
    assert "permission_confirmation_items" in names
    assert "pending_execution_reviews" in names
    assert "write_command_receipts" in names

    assert runner.downgrade_latest_for_restore_drill() == "20260730_0029_v42_permission_kernel"
    names = table_names(database_path)
    assert "pending_action_items" not in names
    assert "permission_confirmation_items" not in names
    assert "pending_execution_reviews" not in names
    assert "write_command_receipts" not in names
    assert "notebook_access_requests" in names
    assert "notebook_access_grants" in names
    assert "notebook_read_sessions" in names

    assert runner.downgrade_latest_for_restore_drill() == "20260730_0028_v42_notebook_access"
    names = table_names(database_path)
    assert "conversation_artifacts" in names
    assert "artifact_versions" in names
    assert "retention_review_jobs" in names
    assert "reference_bridge_sessions" in names
    assert "reference_bridge_selections" in names
    assert "reference_bridge_packages" in names
    assert "reference_bridge_package_items" in names
    assert "purge_transactions" in names
    assert "notebook_access_requests" not in names
    assert "notebook_access_grants" not in names
    assert "notebook_read_sessions" not in names
    assert "purge_transaction_items" in names
    assert "cli_orchestrator_tasks" in names
    assert "cli_sessions" in names
    assert "cli_runs" in names
    assert "cli_events" in names
    assert "cli_change_sets" in names
    assert "cli_change_files" in names
    assert "mcp_servers" in names
    assert "mcp_server_tools" in names
    assert "mcp_tool_invocations" in names
    assert "corridor_notes" in names
    assert "state_digests" in names
    assert "memory_edges" in names
    assert "media_tool_configs" in names
    assert "media_assets" in names
    assert "media_tasks" in names
    assert "search_runs" in names
    assert "search_evidence_items" in names
    assert "search_tool_configs" in names
    assert "python_sandbox_jobs" in names
    assert "python_sandbox_files" in names
    assert "projects" in names
    assert "project_files" in names
    assert "canvas_states" in names
    assert "canvas_tabs" in names
    assert "provider_groups" in names
    assert "provider_configs" in names
    assert "model_role_slots" in names
    assert "model_role_assignments" in names
    assert "backup_package_manifests" in names
    assert "data_transfer_records" in names
    assert "local_compression_configs" in names
    assert "compression_task_records" in names
    assert "external_api_configs" in names
    assert "external_model_outputs" in names
    assert "reference_bridges" in names
    assert "private_notebooks" in names
    assert "private_notebook_pages" in names
    assert "public_memory_embeddings" in names
    assert "public_memory_chunks" in names
    assert "embedding_models" in names
    assert "memory_cards" in names
    assert "context_build_records" in names
    assert "core_ai_invocation_records" in names
    assert "pending_changes" in names
    assert "policy_decisions" in names
    assert "permission_confirmations" in names
    assert "conversations" in names
    assert "messages" in names
    assert "message_versions" in names
    assert "model_instances" in names
    assert "core_ai_identities" in names
    assert runner.status()["current_version"] == "20260728_0027_v42_retention_purge"


def test_prompt_repository_creates_versions_without_overwriting_old_content(tmp_path: Path) -> None:
    database_path = tmp_path / "app.sqlite3"
    MigrationRunner(database_path).upgrade()

    with SQLiteUnitOfWork(database_path) as uow:
        assert uow.prompts is not None
        prompt_id, first_version_id = uow.prompts.create_prompt(
            prompt_key="system.default",
            title="Default system prompt",
            content="first content",
        )
        second_version_id = uow.prompts.add_version(prompt_id, "second content", change_reason="test change")
        uow.commit()

    connection = connect_sqlite(database_path)
    try:
        rows = connection.execute(
            "SELECT id, content, is_current FROM prompt_versions WHERE prompt_id = ? ORDER BY version_number",
            (prompt_id,),
        ).fetchall()
        assert [row["id"] for row in rows] == [first_version_id, second_version_id]
        assert [row["content"] for row in rows] == ["first content", "second content"]
        assert [row["is_current"] for row in rows] == [0, 1]
    finally:
        close_quietly(connection)

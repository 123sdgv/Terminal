"""M20 backup, export/import, and restore audit records."""

from __future__ import annotations

from private_ai_terminal.db.migration_types import Migration

UPGRADE_SQL = """
CREATE TABLE backup_package_manifests (
    id TEXT PRIMARY KEY,
    package_kind TEXT NOT NULL CHECK (package_kind IN ('consistent_backup', 'data_export', 'restore_package', 'import_package')),
    package_path TEXT NOT NULL,
    manifest_hash TEXT NOT NULL,
    manifest_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(manifest_json)),
    app_version TEXT NOT NULL DEFAULT '',
    migration_version TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'created' CHECK (status IN ('created', 'verified', 'rejected', 'restored', 'imported', 'failed')),
    verified_at TEXT,
    error_message TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json))
);

CREATE INDEX backup_package_manifests_kind_status_idx
ON backup_package_manifests(package_kind, status, created_at);

CREATE TABLE data_transfer_records (
    id TEXT PRIMARY KEY,
    operation TEXT NOT NULL CHECK (operation IN ('backup_create', 'backup_validate', 'restore_preflight', 'restore_apply', 'export_create', 'import_preflight', 'import_apply', 'migration_drill')),
    package_path TEXT NOT NULL DEFAULT '',
    source_database_path TEXT NOT NULL DEFAULT '',
    target_database_path TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL CHECK (status IN ('started', 'success', 'rejected', 'failed', 'rolled_back')),
    scope_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(scope_json)),
    manifest_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(manifest_json)),
    id_map_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(id_map_json)),
    preflight_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(preflight_json)),
    rollback_snapshot_path TEXT NOT NULL DEFAULT '',
    error_message TEXT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json))
);

CREATE INDEX data_transfer_records_operation_idx
ON data_transfer_records(operation, status, started_at);

CREATE INDEX data_transfer_records_package_idx
ON data_transfer_records(package_path);
"""

DOWNGRADE_SQL = """
DROP INDEX IF EXISTS data_transfer_records_package_idx;
DROP INDEX IF EXISTS data_transfer_records_operation_idx;
DROP TABLE IF EXISTS data_transfer_records;
DROP INDEX IF EXISTS backup_package_manifests_kind_status_idx;
DROP TABLE IF EXISTS backup_package_manifests;
"""

MIGRATION = Migration(
    version="20260626_0015_m20_backup_import_export",
    name="M20 backup import export and restore records",
    upgrade_sql=UPGRADE_SQL,
    downgrade_sql=DOWNGRADE_SQL,
)

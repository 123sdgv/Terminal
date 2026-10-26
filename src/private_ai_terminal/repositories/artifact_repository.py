"""Persistence for v4.2 immutable Artifacts and conversation archives."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta
from typing import Any

from private_ai_terminal.db.common import from_json_text, new_id, to_json_text, utc_now
from private_ai_terminal.repositories.base import ensure_json_serializable

_ARTIFACT_JSON_FIELDS = {"metadata_json"}
_VERSION_JSON_FIELDS = {"metadata_json"}
_SOURCE_JSON_FIELDS = {"metadata_json"}
_LINK_JSON_FIELDS = {"metadata_json"}
_RETENTION_JSON_FIELDS = {"metadata_json"}
_REVIEW_JSON_FIELDS = {"review_snapshot_json", "metadata_json"}
_FILE_JSON_FIELDS = {"metadata_json"}
_PURGE_JSON_FIELDS = {"purge_summary_json", "metadata_json"}
_PURGE_ITEM_JSON_FIELDS = {"metadata_json"}


def _row(row: sqlite3.Row | None, json_fields: set[str]) -> dict[str, Any] | None:
    if row is None:
        return None
    data = dict(row)
    for field in json_fields:
        if field in data:
            key = field.removesuffix("_json")
            data[key] = from_json_text(data.pop(field) or "{}")
    return data


class FileRepository:
    """Internal file registry. Public APIs never expose ``storage_ref``."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(
        self,
        *,
        owner_space_id: str,
        owner_project_id: str | None = None,
        original_filename: str = "",
        mime_type: str = "application/octet-stream",
        size_bytes: int = 0,
        checksum_sha256: str = "",
        storage_ref: str = "",
        storage_status: str = "registered",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        file_id = new_id()
        now = utc_now()
        self._connection.execute(
            """
            INSERT INTO files(
                id, owner_space_id, owner_project_id, original_filename, mime_type,
                size_bytes, checksum_sha256, storage_ref, storage_status,
                created_at, updated_at, metadata_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                file_id,
                owner_space_id,
                owner_project_id,
                original_filename,
                mime_type,
                size_bytes,
                checksum_sha256,
                storage_ref,
                storage_status,
                now,
                now,
                to_json_text(metadata or {}),
            ),
        )
        return self.require(file_id)

    def get(self, file_id: str) -> dict[str, Any] | None:
        return _row(
            self._connection.execute("SELECT * FROM files WHERE id = ?", (file_id,)).fetchone(),
            _FILE_JSON_FIELDS,
        )

    def require(self, file_id: str) -> dict[str, Any]:
        result = self.get(file_id)
        if result is None:
            raise KeyError(file_id)
        return result

    def mark_purged(self, file_id: str) -> dict[str, Any]:
        now = utc_now()
        self._connection.execute(
            """
            UPDATE files
            SET storage_ref = '', storage_status = 'purged', size_bytes = 0,
                checksum_sha256 = '', updated_at = ?
            WHERE id = ?
            """,
            (now, file_id),
        )
        return self.require(file_id)

    def active_version_reference_count(self, file_id: str) -> int:
        row = self._connection.execute(
            """
            SELECT COUNT(*) AS count
            FROM artifact_versions v
            JOIN conversation_artifacts a ON a.id = v.artifact_id
            WHERE v.file_id = ? AND a.lifecycle_status <> 'purged'
            """,
            (file_id,),
        ).fetchone()
        return int(row['count'])


class ArtifactRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create_artifact(
        self,
        *,
        request_id: str,
        idempotency_key: str,
        conversation_id: str,
        space_id: str,
        artifact_type: str,
        display_name: str,
        origin_type: str,
        project_id: str | None = None,
        created_by_model_instance_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        artifact_id = new_id()
        now = utc_now()
        self._connection.execute(
            """
            INSERT INTO conversation_artifacts(
                id, request_id, idempotency_key, conversation_id, space_id, project_id, artifact_type, display_name,
                origin_type, created_by_model_instance_id, active_version_id,
                lifecycle_status, created_at, updated_at, metadata_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, 'active', ?, ?, ?)
            """,
            (
                artifact_id,
                request_id,
                idempotency_key,
                conversation_id,
                space_id,
                project_id,
                artifact_type,
                display_name.strip(),
                origin_type,
                created_by_model_instance_id,
                now,
                now,
                to_json_text(metadata or {}),
            ),
        )
        self._connection.execute(
            """
            INSERT INTO artifact_retention_state(artifact_id, state, review_after, updated_at, metadata_json)
            VALUES (?, 'active', ?, ?, '{}')
            """,
            (
                artifact_id,
                (datetime.now(UTC) + timedelta(days=180)).isoformat(timespec='microseconds').replace('+00:00', 'Z'),
                now,
            ),
        )
        return self.require_artifact(artifact_id)

    def get_artifact(self, artifact_id: str) -> dict[str, Any] | None:
        return _row(
            self._connection.execute(
                "SELECT * FROM conversation_artifacts WHERE id = ?",
                (artifact_id,),
            ).fetchone(),
            _ARTIFACT_JSON_FIELDS,
        )

    def require_artifact(self, artifact_id: str) -> dict[str, Any]:
        artifact = self.get_artifact(artifact_id)
        if artifact is None:
            raise KeyError(artifact_id)
        return artifact

    def get_artifact_by_idempotency_key(self, idempotency_key: str) -> dict[str, Any] | None:
        return _row(
            self._connection.execute(
                "SELECT * FROM conversation_artifacts WHERE idempotency_key = ?",
                (idempotency_key,),
            ).fetchone(),
            _ARTIFACT_JSON_FIELDS,
        )

    def list_artifacts(
        self,
        *,
        conversation_id: str,
        artifact_type: str | None = None,
        version_status: str | None = None,
        include_purged: bool = False,
        limit: int = 200,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        clauses = ["a.conversation_id = ?"]
        params: list[Any] = [conversation_id]
        if artifact_type:
            clauses.append("a.artifact_type = ?")
            params.append(artifact_type)
        if not include_purged:
            clauses.append("a.lifecycle_status <> 'purged'")
        if version_status:
            clauses.append("v.status = ?")
            params.append(version_status)
        params.extend([max(1, min(int(limit), 500)), max(0, int(offset))])
        rows = self._connection.execute(
            f"""
            SELECT
                a.*,
                v.version_number AS active_version_number,
                v.status AS active_version_status,
                v.mime_type AS active_mime_type,
                v.size_bytes AS active_size_bytes,
                v.checksum_sha256 AS active_checksum_sha256,
                v.created_at AS active_version_created_at,
                r.state AS retention_state,
                r.review_after AS retention_review_after
            FROM conversation_artifacts a
            LEFT JOIN artifact_versions v ON v.id = a.active_version_id
            LEFT JOIN artifact_retention_state r ON r.artifact_id = a.id
            WHERE {' AND '.join(clauses)}
            ORDER BY a.created_at DESC, a.id DESC
            LIMIT ? OFFSET ?
            """,
            params,
        ).fetchall()
        result: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["metadata"] = from_json_text(item.pop("metadata_json") or "{}")
            result.append(item)
        return result

    def add_version(
        self,
        *,
        request_id: str,
        idempotency_key: str,
        artifact_id: str,
        content_text: str,
        preview_text: str,
        status: str,
        original_filename: str,
        mime_type: str,
        size_bytes: int,
        checksum_sha256: str,
        file_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        artifact = self.require_artifact(artifact_id)
        if artifact["lifecycle_status"] == "purged":
            raise ValueError("purged")
        row = self._connection.execute(
            "SELECT COALESCE(MAX(version_number), 0) AS max_version FROM artifact_versions WHERE artifact_id = ?",
            (artifact_id,),
        ).fetchone()
        version_number = int(row["max_version"]) + 1
        version_id = new_id()
        now = utc_now()
        self._connection.execute(
            """
            INSERT INTO artifact_versions(
                id, request_id, idempotency_key, artifact_id, version_number, file_id, original_filename, mime_type,
                size_bytes, checksum_sha256, content_text, preview_text, status,
                created_at, metadata_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                version_id,
                request_id,
                idempotency_key,
                artifact_id,
                version_number,
                file_id,
                original_filename,
                mime_type,
                size_bytes,
                checksum_sha256,
                content_text,
                preview_text,
                status,
                now,
                to_json_text(metadata or {}),
            ),
        )
        self._connection.execute(
            "UPDATE conversation_artifacts SET active_version_id = ?, updated_at = ? WHERE id = ?",
            (version_id, now, artifact_id),
        )
        return self.require_version(version_id)

    def get_version(self, version_id: str) -> dict[str, Any] | None:
        return _row(
            self._connection.execute("SELECT * FROM artifact_versions WHERE id = ?", (version_id,)).fetchone(),
            _VERSION_JSON_FIELDS,
        )

    def require_version(self, version_id: str) -> dict[str, Any]:
        version = self.get_version(version_id)
        if version is None:
            raise KeyError(version_id)
        return version

    def get_version_by_idempotency_key(self, idempotency_key: str) -> dict[str, Any] | None:
        return _row(
            self._connection.execute(
                "SELECT * FROM artifact_versions WHERE idempotency_key = ?",
                (idempotency_key,),
            ).fetchone(),
            _VERSION_JSON_FIELDS,
        )

    def list_versions(self, artifact_id: str) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            "SELECT * FROM artifact_versions WHERE artifact_id = ? ORDER BY version_number",
            (artifact_id,),
        ).fetchall()
        return [_row(row, _VERSION_JSON_FIELDS) for row in rows]  # type: ignore[list-item]

    def add_source(
        self,
        *,
        artifact_version_id: str,
        source_type: str,
        source_id: str | None = None,
        source_version_id: str | None = None,
        source_snapshot_hash: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        source_id_pk = new_id()
        self._connection.execute(
            """
            INSERT INTO artifact_sources(
                id, artifact_version_id, source_type, source_id, source_version_id,
                source_snapshot_hash, created_at, metadata_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                source_id_pk,
                artifact_version_id,
                source_type,
                source_id,
                source_version_id,
                source_snapshot_hash,
                utc_now(),
                to_json_text(metadata or {}),
            ),
        )
        return _row(
            self._connection.execute("SELECT * FROM artifact_sources WHERE id = ?", (source_id_pk,)).fetchone(),
            _SOURCE_JSON_FIELDS,
        )  # type: ignore[return-value]

    def list_sources(self, artifact_version_id: str) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            "SELECT * FROM artifact_sources WHERE artifact_version_id = ? ORDER BY created_at, id",
            (artifact_version_id,),
        ).fetchall()
        return [_row(row, _SOURCE_JSON_FIELDS) for row in rows]  # type: ignore[list-item]

    def link_message(
        self,
        *,
        artifact_version_id: str,
        message_id: str,
        message_version_id: str,
        link_type: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        link_id = new_id()
        self._connection.execute(
            """
            INSERT INTO artifact_message_links(
                id, artifact_version_id, message_id, message_version_id,
                link_type, created_at, metadata_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                link_id,
                artifact_version_id,
                message_id,
                message_version_id,
                link_type,
                utc_now(),
                to_json_text(metadata or {}),
            ),
        )
        return _row(
            self._connection.execute("SELECT * FROM artifact_message_links WHERE id = ?", (link_id,)).fetchone(),
            _LINK_JSON_FIELDS,
        )  # type: ignore[return-value]

    def list_message_links(self, artifact_version_id: str) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            """
            SELECT l.*, m.conversation_id, m.role, mv.content AS message_content,
                   mv.version_number AS message_version_number
            FROM artifact_message_links l
            JOIN messages m ON m.id = l.message_id
            JOIN message_versions mv ON mv.id = l.message_version_id
            WHERE l.artifact_version_id = ?
            ORDER BY l.created_at, l.id
            """,
            (artifact_version_id,),
        ).fetchall()
        result: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["metadata"] = from_json_text(item.pop("metadata_json") or "{}")
            result.append(item)
        return result

    def link_context(
        self,
        *,
        artifact_version_id: str,
        context_build_record_id: str,
        link_type: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        link_id = new_id()
        self._connection.execute(
            """
            INSERT INTO artifact_ctx_links(
                id, artifact_version_id, context_build_record_id, link_type,
                created_at, metadata_json
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                link_id,
                artifact_version_id,
                context_build_record_id,
                link_type,
                utc_now(),
                to_json_text(metadata or {}),
            ),
        )
        return _row(
            self._connection.execute("SELECT * FROM artifact_ctx_links WHERE id = ?", (link_id,)).fetchone(),
            _LINK_JSON_FIELDS,
        )  # type: ignore[return-value]

    def list_context_links(self, artifact_version_id: str) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            "SELECT * FROM artifact_ctx_links WHERE artifact_version_id = ? ORDER BY created_at, id",
            (artifact_version_id,),
        ).fetchall()
        return [_row(row, _LINK_JSON_FIELDS) for row in rows]  # type: ignore[list-item]

    def get_retention(self, artifact_id: str) -> dict[str, Any] | None:
        return _row(
            self._connection.execute(
                "SELECT * FROM artifact_retention_state WHERE artifact_id = ?",
                (artifact_id,),
            ).fetchone(),
            _RETENTION_JSON_FIELDS,
        )

    def set_retention_review_after(self, artifact_id: str, *, review_after: str | None) -> dict[str, Any]:
        self._connection.execute(
            """
            UPDATE artifact_retention_state
            SET review_after = ?, updated_at = ?
            WHERE artifact_id = ?
            """,
            (review_after, utc_now(), artifact_id),
        )
        result = self.get_retention(artifact_id)
        if result is None:
            raise KeyError(artifact_id)
        return result

    def purge_artifact_content(self, artifact_id: str) -> dict[str, Any]:
        artifact = self.require_artifact(artifact_id)
        versions = self.list_versions(artifact_id)
        now = utc_now()
        empty_hash = __import__('hashlib').sha256(b'').hexdigest()
        file_ids = sorted({str(item['file_id']) for item in versions if item.get('file_id')})
        for version in versions:
            self._connection.execute(
                """
                UPDATE artifact_versions
                SET file_id = NULL, content_text = '', preview_text = '', size_bytes = 0,
                    checksum_sha256 = ?
                WHERE id = ?
                """,
                (empty_hash, str(version['id'])),
            )
        self._connection.execute(
            """
            UPDATE conversation_artifacts
            SET active_version_id = NULL, lifecycle_status = 'purged', updated_at = ?
            WHERE id = ?
            """,
            (now, artifact_id),
        )
        self._connection.execute(
            """
            UPDATE artifact_retention_state
            SET state = 'purged', purged_at = COALESCE(purged_at, ?), updated_at = ?
            WHERE artifact_id = ?
            """,
            (now, now, artifact_id),
        )
        return {
            'artifact': self.require_artifact(artifact_id),
            'version_ids': [str(item['id']) for item in versions],
            'file_ids': file_ids,
            'after_hash': empty_hash,
        }


class RetentionReviewRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(
        self,
        *,
        request_id: str,
        idempotency_key: str,
        conversation_id: str,
        artifact_count: int,
        total_size_bytes: int,
        review_snapshot: dict[str, Any],
        review_snapshot_hash: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(review_snapshot)
        ensure_json_serializable(metadata or {})
        review_id = new_id()
        now = utc_now()
        self._connection.execute(
            """
            INSERT INTO retention_review_jobs(
                id, request_id, idempotency_key, conversation_id, status, artifact_count, total_size_bytes,
                review_snapshot_json, review_snapshot_hash, created_at, updated_at,
                metadata_json
            ) VALUES (?, ?, ?, ?, 'prepared', ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                review_id,
                request_id,
                idempotency_key,
                conversation_id,
                artifact_count,
                total_size_bytes,
                to_json_text(review_snapshot),
                review_snapshot_hash,
                now,
                now,
                to_json_text(metadata or {}),
            ),
        )
        return self.require(review_id)

    def get(self, review_id: str) -> dict[str, Any] | None:
        return _row(
            self._connection.execute("SELECT * FROM retention_review_jobs WHERE id = ?", (review_id,)).fetchone(),
            _REVIEW_JSON_FIELDS,
        )

    def require(self, review_id: str) -> dict[str, Any]:
        result = self.get(review_id)
        if result is None:
            raise KeyError(review_id)
        return result

    def get_by_idempotency_key(self, idempotency_key: str) -> dict[str, Any] | None:
        return _row(
            self._connection.execute(
                "SELECT * FROM retention_review_jobs WHERE idempotency_key = ?",
                (idempotency_key,),
            ).fetchone(),
            _REVIEW_JSON_FIELDS,
        )

    def list_for_conversation(self, conversation_id: str, *, limit: int = 50) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            """
            SELECT * FROM retention_review_jobs
            WHERE conversation_id = ?
            ORDER BY created_at DESC, id DESC
            LIMIT ?
            """,
            (conversation_id, max(1, min(int(limit), 200))),
        ).fetchall()
        return [_row(row, _REVIEW_JSON_FIELDS) for row in rows]  # type: ignore[list-item]

    def mark_reviewed(self, review_id: str) -> dict[str, Any]:
        now = utc_now()
        self._connection.execute(
            """
            UPDATE retention_review_jobs
            SET status = 'reviewed', reviewed_at = COALESCE(reviewed_at, ?), updated_at = ?
            WHERE id = ? AND status IN ('prepared', 'reviewed')
            """,
            (now, now, review_id),
        )
        return self.require(review_id)

    def mark_purge_pending(self, review_id: str) -> dict[str, Any]:
        now = utc_now()
        self._connection.execute(
            """
            UPDATE retention_review_jobs
            SET status = 'purge_pending', updated_at = ?
            WHERE id = ? AND status IN ('reviewed', 'purge_pending')
            """,
            (now, review_id),
        )
        return self.require(review_id)

    def mark_completed(self, review_id: str) -> dict[str, Any]:
        now = utc_now()
        self._connection.execute(
            """
            UPDATE retention_review_jobs
            SET status = 'completed', updated_at = ?
            WHERE id = ? AND status IN ('purge_pending', 'completed')
            """,
            (now, review_id),
        )
        return self.require(review_id)

    def mark_failed(self, review_id: str) -> dict[str, Any]:
        now = utc_now()
        self._connection.execute(
            "UPDATE retention_review_jobs SET status = 'failed', updated_at = ? WHERE id = ?",
            (now, review_id),
        )
        return self.require(review_id)


class PurgeTransactionRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(
        self,
        *,
        request_id: str,
        idempotency_key: str,
        retention_review_job_id: str,
        conversation_id: str,
        review_snapshot_hash: str,
        artifact_count: int,
        total_size_bytes: int,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        transaction_id = new_id()
        now = utc_now()
        self._connection.execute(
            """
            INSERT INTO purge_transactions(
                id, request_id, idempotency_key, retention_review_job_id, conversation_id,
                status, review_snapshot_hash, artifact_count, total_size_bytes,
                purge_summary_json, error_summary, created_at, updated_at, metadata_json
            ) VALUES (?, ?, ?, ?, ?, 'prepared', ?, ?, ?, '{}', '', ?, ?, ?)
            """,
            (
                transaction_id, request_id, idempotency_key, retention_review_job_id, conversation_id,
                review_snapshot_hash, artifact_count, total_size_bytes, now, now, to_json_text(metadata or {}),
            ),
        )
        return self.require(transaction_id)

    def get(self, transaction_id: str) -> dict[str, Any] | None:
        return _row(
            self._connection.execute(
                "SELECT * FROM purge_transactions WHERE id = ?", (transaction_id,)
            ).fetchone(),
            _PURGE_JSON_FIELDS,
        )

    def require(self, transaction_id: str) -> dict[str, Any]:
        result = self.get(transaction_id)
        if result is None:
            raise KeyError(transaction_id)
        return result

    def get_by_idempotency_key(self, idempotency_key: str) -> dict[str, Any] | None:
        return _row(
            self._connection.execute(
                "SELECT * FROM purge_transactions WHERE idempotency_key = ?", (idempotency_key,)
            ).fetchone(),
            _PURGE_JSON_FIELDS,
        )

    def add_item(
        self,
        *,
        purge_transaction_id: str,
        item_type: str,
        item_id: str,
        action: str,
        before_hash: str = '',
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        item_pk = new_id()
        self._connection.execute(
            """
            INSERT INTO purge_transaction_items(
                id, purge_transaction_id, item_type, item_id, action, status, before_hash,
                after_hash, error_summary, created_at, metadata_json
            ) VALUES (?, ?, ?, ?, ?, 'pending', ?, '', '', ?, ?)
            """,
            (item_pk, purge_transaction_id, item_type, item_id, action, before_hash, utc_now(), to_json_text(metadata or {})),
        )
        return self.require_item(item_pk)

    def get_item(self, item_id: str) -> dict[str, Any] | None:
        return _row(
            self._connection.execute(
                "SELECT * FROM purge_transaction_items WHERE id = ?", (item_id,)
            ).fetchone(),
            _PURGE_ITEM_JSON_FIELDS,
        )

    def require_item(self, item_id: str) -> dict[str, Any]:
        result = self.get_item(item_id)
        if result is None:
            raise KeyError(item_id)
        return result

    def list_items(self, transaction_id: str) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            """
            SELECT * FROM purge_transaction_items
            WHERE purge_transaction_id = ?
            ORDER BY created_at, id
            """,
            (transaction_id,),
        ).fetchall()
        return [_row(row, _PURGE_ITEM_JSON_FIELDS) for row in rows]  # type: ignore[list-item]

    def complete_item(self, item_id: str, *, after_hash: str) -> dict[str, Any]:
        now = utc_now()
        self._connection.execute(
            """
            UPDATE purge_transaction_items
            SET status = 'completed', after_hash = ?, completed_at = ?
            WHERE id = ?
            """,
            (after_hash, now, item_id),
        )
        return self.require_item(item_id)

    def complete(
        self, transaction_id: str, *, purge_summary: dict[str, Any]
    ) -> dict[str, Any]:
        ensure_json_serializable(purge_summary)
        now = utc_now()
        self._connection.execute(
            """
            UPDATE purge_transactions
            SET status = 'completed', purge_summary_json = ?, approved_at = COALESCE(approved_at, ?),
                completed_at = ?, updated_at = ?, error_summary = ''
            WHERE id = ? AND status IN ('prepared', 'completed')
            """,
            (to_json_text(purge_summary), now, now, now, transaction_id),
        )
        return self.require(transaction_id)

    def fail(self, transaction_id: str, *, error_summary: str) -> dict[str, Any]:
        now = utc_now()
        self._connection.execute(
            """
            UPDATE purge_transactions
            SET status = 'failed', error_summary = ?, updated_at = ?
            WHERE id = ? AND status <> 'completed'
            """,
            (error_summary[:1000], now, transaction_id),
        )
        return self.require(transaction_id)

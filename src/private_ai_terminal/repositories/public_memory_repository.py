"""Repositories for M12 Public Core long-term memory chunks and embeddings."""

from __future__ import annotations

import hashlib
import sqlite3
from typing import Any

from private_ai_terminal.db.common import from_json_text, new_id, to_json_text, utc_now
from private_ai_terminal.repositories.base import ensure_json_serializable

EMBEDDING_MODEL_JSON_COLUMNS = {"metadata_json": "metadata"}
CHUNK_JSON_COLUMNS = {"source_snapshot_json": "source_snapshot", "metadata_json": "metadata"}
EMBEDDING_JSON_COLUMNS = {"vector_json": "vector", "metadata_json": "metadata"}


class PublicMemoryRepository:
    """Persists public-core chunks and embedding metadata without deleting history."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def list_embedding_models(self) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            """
            SELECT * FROM embedding_models
            ORDER BY is_default DESC, model_key, created_at
            """
        ).fetchall()
        return [self._row_embedding_model(row) for row in rows]

    def get_default_embedding_model(self) -> dict[str, Any] | None:
        row = self._connection.execute(
            """
            SELECT * FROM embedding_models
            WHERE is_default = 1 AND status != 'disabled'
            ORDER BY updated_at DESC
            LIMIT 1
            """
        ).fetchone()
        return self._row_embedding_model(row) if row is not None else None

    def get_embedding_model(self, embedding_model_id: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM embedding_models WHERE id = ?", (embedding_model_id,)).fetchone()
        return self._row_embedding_model(row) if row is not None else None

    def mark_existing_embeddings_stale(self, *, chunk_id: str | None = None, memory_card_id: str | None = None) -> None:
        now = utc_now()
        if chunk_id is not None:
            self._connection.execute(
                """
                UPDATE public_memory_embeddings
                SET status = CASE WHEN status = 'ready' THEN 'stale' ELSE status END,
                    is_current = 0,
                    updated_at = ?
                WHERE chunk_id = ? AND is_current = 1
                """,
                (now, chunk_id),
            )
            return
        if memory_card_id is not None:
            self._connection.execute(
                """
                UPDATE public_memory_embeddings
                SET status = CASE WHEN status = 'ready' THEN 'stale' ELSE status END,
                    is_current = 0,
                    updated_at = ?
                WHERE memory_card_id = ? AND is_current = 1
                """,
                (now, memory_card_id),
            )

    def mark_chunks_status(self, *, memory_card_id: str, status: str) -> int:
        now = utc_now()
        cursor = self._connection.execute(
            """
            UPDATE public_memory_chunks
            SET status = ?, updated_at = ?, archived_at = CASE WHEN ? = 'archived' THEN COALESCE(archived_at, ?) ELSE archived_at END
            WHERE memory_card_id = ? AND status = 'active'
            """,
            (status, now, status, now, memory_card_id),
        )
        self.mark_existing_embeddings_stale(memory_card_id=memory_card_id)
        return int(cursor.rowcount or 0)

    def create_chunks_for_card(
        self,
        *,
        card: dict[str, Any],
        pending_change_id: str | None = None,
        embedding_model: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        if str(card.get("owner_scope")) != "public_core":
            raise ValueError("public_memory_chunks can only be created for public_core memory cards")
        self.mark_chunks_status(memory_card_id=str(card["id"]), status="stale")
        chunks: list[dict[str, Any]] = []
        title = str(card.get("title") or "").strip()
        summary = str(card.get("summary") or "").strip()
        content = str(card.get("content") or "").strip()
        title_summary = f"Title: {title}\nSummary: {summary}".strip()
        chunks.append(
            self.create_chunk(
                memory_card_id=str(card["id"]),
                memory_card_version=int(card.get("version") or 1),
                chunk_index=0,
                chunk_type="title_summary",
                title_snapshot=title,
                summary_snapshot=summary,
                content_snapshot=title_summary,
                source_snapshot=self._source_snapshot(card),
                pending_change_id=pending_change_id,
                metadata={"delivery_preference": "summary_only", "m12_chunk_kind": "title_summary"},
            )
        )
        if content:
            chunks.append(
                self.create_chunk(
                    memory_card_id=str(card["id"]),
                    memory_card_version=int(card.get("version") or 1),
                    chunk_index=1,
                    chunk_type="content",
                    title_snapshot=title,
                    summary_snapshot=summary,
                    content_snapshot=content,
                    source_snapshot=self._source_snapshot(card),
                    pending_change_id=pending_change_id,
                    metadata={"delivery_preference": "chunk", "m12_chunk_kind": "content"},
                )
            )
        if embedding_model is not None:
            for chunk in chunks:
                self.create_embedding_placeholder(chunk=chunk, embedding_model=embedding_model)
        return chunks

    def create_chunk(
        self,
        *,
        memory_card_id: str,
        memory_card_version: int,
        chunk_index: int,
        chunk_type: str,
        title_snapshot: str,
        summary_snapshot: str,
        content_snapshot: str,
        source_snapshot: dict[str, Any],
        pending_change_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(source_snapshot)
        ensure_json_serializable(metadata or {})
        now = utc_now()
        chunk_id = new_id()
        content_hash = self._hash_text(content_snapshot)
        self._connection.execute(
            """
            INSERT INTO public_memory_chunks(
                id, memory_card_id, memory_card_version, chunk_index, chunk_type,
                title_snapshot, summary_snapshot, content_snapshot, content_hash,
                token_estimate, status, source_snapshot_json, created_via_pending_change_id,
                created_at, updated_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?, ?)
            """,
            (
                chunk_id,
                memory_card_id,
                memory_card_version,
                chunk_index,
                chunk_type,
                title_snapshot,
                summary_snapshot,
                content_snapshot,
                content_hash,
                self._estimate_tokens(content_snapshot),
                to_json_text(source_snapshot),
                pending_change_id,
                now,
                now,
                to_json_text(metadata or {}),
            ),
        )
        return self.require_chunk(chunk_id)

    def require_chunk(self, chunk_id: str) -> dict[str, Any]:
        row = self._connection.execute("SELECT * FROM public_memory_chunks WHERE id = ?", (chunk_id,)).fetchone()
        if row is None:
            raise KeyError(chunk_id)
        return self._row_chunk(row)

    def list_active_chunks(self, *, limit: int = 1000) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            """
            SELECT
                chunks.*,
                cards.title AS card_title,
                cards.summary AS card_summary,
                cards.content AS card_content,
                cards.card_type AS card_type,
                cards.tags_json AS card_tags_json,
                cards.visibility AS card_visibility,
                cards.priority AS card_priority,
                cards.status AS card_status,
                cards.version AS card_version
            FROM public_memory_chunks AS chunks
            JOIN memory_cards AS cards ON cards.id = chunks.memory_card_id
            WHERE cards.owner_scope = 'public_core'
              AND cards.status = 'active'
              AND chunks.status = 'active'
            ORDER BY cards.priority DESC, chunks.chunk_index ASC, chunks.updated_at DESC
            LIMIT ?
            """,
            (max(1, min(limit, 5000)),),
        ).fetchall()
        return [self._row_chunk_with_card(row) for row in rows]

    def list_chunks_for_card(self, memory_card_id: str) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            """
            SELECT * FROM public_memory_chunks
            WHERE memory_card_id = ?
            ORDER BY memory_card_version DESC, chunk_index ASC, created_at ASC
            """,
            (memory_card_id,),
        ).fetchall()
        return [self._row_chunk(row) for row in rows]

    def create_embedding_placeholder(self, *, chunk: dict[str, Any], embedding_model: dict[str, Any]) -> dict[str, Any]:
        self.mark_existing_embeddings_stale(chunk_id=str(chunk["id"]))
        now = utc_now()
        embedding_id = new_id()
        self._connection.execute(
            """
            INSERT INTO public_memory_embeddings(
                id, chunk_id, memory_card_id, embedding_model_id, embedding_model_key,
                embedding_model_version, dimension, vector_json, vector_hash, content_hash,
                score_norm, status, is_current, generated_at, error_code, error_message,
                created_at, updated_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, NULL, '', ?, ?, 'unavailable', 1, NULL, ?, ?, ?, ?, ?)
            """,
            (
                embedding_id,
                str(chunk["id"]),
                str(chunk["memory_card_id"]),
                str(embedding_model["id"]),
                str(embedding_model["model_key"]),
                str(embedding_model["version_label"]),
                embedding_model.get("dimension"),
                str(chunk["content_hash"]),
                str(embedding_model.get("distance_metric") or "cosine"),
                "PTA-PUBLIC-MEMORY-EMBEDDING-UNAVAILABLE",
                "Embedding vector has not been generated; retrieval must degrade explicitly.",
                now,
                now,
                to_json_text({"placeholder": True, "no_fake_vector_results": True}),
            ),
        )
        return self.require_embedding(embedding_id)

    def upsert_ready_embedding(
        self,
        *,
        chunk: dict[str, Any],
        embedding_model: dict[str, Any],
        vector: list[float],
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(vector)
        ensure_json_serializable(metadata or {})
        self.mark_existing_embeddings_stale(chunk_id=str(chunk["id"]))
        now = utc_now()
        vector_hash = self._hash_text(to_json_text(vector))
        embedding_id = new_id()
        self._connection.execute(
            """
            INSERT INTO public_memory_embeddings(
                id, chunk_id, memory_card_id, embedding_model_id, embedding_model_key,
                embedding_model_version, dimension, vector_json, vector_hash, content_hash,
                score_norm, status, is_current, generated_at, created_at, updated_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ready', 1, ?, ?, ?, ?)
            """,
            (
                embedding_id,
                str(chunk["id"]),
                str(chunk["memory_card_id"]),
                str(embedding_model["id"]),
                str(embedding_model["model_key"]),
                str(embedding_model["version_label"]),
                len(vector),
                to_json_text(vector),
                vector_hash,
                str(chunk["content_hash"]),
                str(embedding_model.get("distance_metric") or "cosine"),
                now,
                now,
                now,
                to_json_text(metadata or {}),
            ),
        )
        return self.require_embedding(embedding_id)

    def require_embedding(self, embedding_id: str) -> dict[str, Any]:
        row = self._connection.execute("SELECT * FROM public_memory_embeddings WHERE id = ?", (embedding_id,)).fetchone()
        if row is None:
            raise KeyError(embedding_id)
        return self._row_embedding(row)

    def ready_embedding_count(self, *, embedding_model_id: str | None = None) -> int:
        if embedding_model_id:
            row = self._connection.execute(
                """
                SELECT COUNT(*) AS count FROM public_memory_embeddings
                WHERE embedding_model_id = ? AND is_current = 1 AND status = 'ready'
                """,
                (embedding_model_id,),
            ).fetchone()
        else:
            row = self._connection.execute(
                """
                SELECT COUNT(*) AS count FROM public_memory_embeddings
                WHERE is_current = 1 AND status = 'ready'
                """
            ).fetchone()
        return int(row["count"] if row else 0)

    def _source_snapshot(self, card: dict[str, Any]) -> dict[str, Any]:
        return {
            "memory_card_id": card.get("id"),
            "memory_card_version": card.get("version"),
            "owner_scope": card.get("owner_scope"),
            "status": card.get("status"),
            "title": card.get("title"),
            "summary": card.get("summary"),
            "tags": card.get("tags") or [],
            "created_via_pending_change_id": card.get("created_via_pending_change_id"),
        }

    def _row_embedding_model(self, row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        item["is_default"] = bool(item["is_default"])
        item["metadata"] = from_json_text(item.pop("metadata_json"))
        return item

    def _row_chunk(self, row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        item["source_snapshot"] = from_json_text(item.pop("source_snapshot_json"))
        item["metadata"] = from_json_text(item.pop("metadata_json"))
        return item

    def _row_chunk_with_card(self, row: sqlite3.Row) -> dict[str, Any]:
        item = self._row_chunk(row)
        item["memory_card"] = {
            "id": item["memory_card_id"],
            "title": item.pop("card_title"),
            "summary": item.pop("card_summary"),
            "content": item.pop("card_content"),
            "card_type": item.pop("card_type"),
            "tags": from_json_text(item.pop("card_tags_json")),
            "visibility": item.pop("card_visibility"),
            "priority": item.pop("card_priority"),
            "status": item.pop("card_status"),
            "version": item.pop("card_version"),
            "owner_scope": "public_core",
        }
        return item

    def _row_embedding(self, row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        item["is_current"] = bool(item["is_current"])
        vector = item.pop("vector_json")
        item["vector"] = from_json_text(vector) if vector else None
        item["metadata"] = from_json_text(item.pop("metadata_json"))
        return item

    def _estimate_tokens(self, content: str) -> int:
        if not content:
            return 0
        return max(1, (len(content) + 3) // 4)

    def _hash_text(self, content: str) -> str:
        return hashlib.sha256(content.encode("utf-8")).hexdigest()

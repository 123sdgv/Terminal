"""Repository for M13 Core AI private notebooks."""

from __future__ import annotations

import sqlite3
from typing import Any

from private_ai_terminal.db.common import from_json_text, new_id, to_json_text, utc_now
from private_ai_terminal.repositories.base import ensure_json_serializable

NOTEBOOK_JSON_FIELDS = {"metadata_json"}
DATABASE_JSON_FIELDS = {"layout_json", "schema_json", "metadata_json"}
PAGE_JSON_FIELDS = {"layout_json", "decoration_json", "metadata_json"}
BLOCK_JSON_FIELDS = {"layout_json", "decoration_json", "metadata_json"}
DECORATION_JSON_FIELDS = {"value_json", "metadata_json"}


class PrivateNotebookRepository:
    """Persists private notebooks, pages, blocks, and decorations."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def ensure_core_notebooks(self) -> None:
        """Restore the four empty Core AI notebook containers when debug cleanup removed them.

        M13 originally seeds these rows during migration. Older round5 reset scripts could
        delete the rows after that migration had already been marked as applied, leaving
        the Notebook drawer permanently empty. This repair is idempotent and recreates
        only the four containers; it does not seed pages, blocks, or demo content.
        """
        identities = self._connection.execute(
            """
            SELECT id, core_ai_type, display_name, private_notebook_space_id
            FROM core_ai_identities
            WHERE is_active = 1
            ORDER BY CASE core_ai_type
                WHEN 'gemini' THEN 10
                WHEN 'claude' THEN 20
                WHEN 'grok' THEN 30
                ELSE 40
            END
            """
        ).fetchall()
        icons = {"gemini": "◇", "claude": "◈", "grok": "◉", "gpt": "◆"}
        sort_orders = {"gemini": 10, "claude": 20, "grok": 30, "gpt": 40}
        now = utc_now()
        for identity in identities:
            core_type = str(identity["core_ai_type"])
            existing = self._connection.execute(
                "SELECT id, status FROM private_notebooks WHERE core_ai_type = ?",
                (core_type,),
            ).fetchone()
            if existing is not None:
                if existing["status"] != "active":
                    self._connection.execute(
                        "UPDATE private_notebooks SET status = 'active', updated_at = ? WHERE id = ?",
                        (now, existing["id"]),
                    )
                continue
            self._connection.execute(
                """
                INSERT INTO private_notebooks(
                    id, core_ai_type, core_ai_identity_id, space_id, title, icon, cover,
                    root_page_id, status, sort_order, created_at, updated_at, metadata_json
                )
                VALUES (?, ?, ?, ?, ?, ?, '', NULL, 'active', ?, ?, ?, ?)
                """,
                (
                    f"private-notebook-{core_type}",
                    core_type,
                    identity["id"],
                    identity["private_notebook_space_id"],
                    f"{identity['display_name']} 私人 Notebook",
                    icons.get(core_type, ""),
                    sort_orders.get(core_type, 100),
                    now,
                    now,
                    to_json_text({
                        "repaired_by": "frontend_rewrite_stage2",
                        "empty_container_only": True,
                        "identity_gate": "explicit_core_ai_binding",
                    }),
                ),
            )

    def list_notebooks(self, *, core_ai_type: str | None = None) -> list[dict[str, Any]]:
        params: list[Any] = []
        where = "WHERE status = 'active'"
        if core_ai_type is not None:
            where += " AND core_ai_type = ?"
            params.append(core_ai_type)
        rows = self._connection.execute(
            f"""
            SELECT * FROM private_notebooks
            {where}
            ORDER BY sort_order, core_ai_type
            """,
            params,
        ).fetchall()
        return [self._row_notebook(row) for row in rows]

    def get_notebook(self, notebook_id: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM private_notebooks WHERE id = ?", (notebook_id,)).fetchone()
        return self._row_notebook(row) if row is not None else None

    def get_notebook_by_core(self, core_ai_type: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            "SELECT * FROM private_notebooks WHERE core_ai_type = ? AND status = 'active'",
            (core_ai_type,),
        ).fetchone()
        return self._row_notebook(row) if row is not None else None

    def require_notebook(self, notebook_id: str) -> dict[str, Any]:
        notebook = self.get_notebook(notebook_id)
        if notebook is None:
            raise KeyError(notebook_id)
        return notebook

    def list_databases(self, notebook_id: str) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            """
            SELECT * FROM private_notebook_databases
            WHERE notebook_id = ? AND is_archived = 0
            ORDER BY sort_order, title
            """,
            (notebook_id,),
        ).fetchall()
        return [self._row_database(row) for row in rows]

    def list_pages(self, notebook_id: str, *, include_archived: bool = False) -> list[dict[str, Any]]:
        status_clause = "" if include_archived else "AND status = 'active'"
        rows = self._connection.execute(
            f"""
            SELECT * FROM private_notebook_pages
            WHERE notebook_id = ? {status_clause}
            ORDER BY sort_order, title
            """,
            (notebook_id,),
        ).fetchall()
        return [self._row_page(row) for row in rows]

    def get_page(self, page_id: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM private_notebook_pages WHERE id = ?", (page_id,)).fetchone()
        return self._row_page(row) if row is not None else None

    def require_page(self, page_id: str) -> dict[str, Any]:
        page = self.get_page(page_id)
        if page is None:
            raise KeyError(page_id)
        return page

    def create_page(
        self,
        *,
        notebook_id: str,
        database_id: str | None = None,
        parent_page_id: str | None = None,
        page_key: str = "",
        page_type: str = "note",
        title: str,
        summary: str = "",
        importance: str = "normal",
        icon: str = "",
        cover: str = "",
        sort_order: int | None = None,
        layout: dict[str, Any] | None = None,
        decoration: dict[str, Any] | None = None,
        created_by_actor_type: str = "system",
        created_by_model_instance_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        for value in (layout or {}, decoration or {}, metadata or {}):
            ensure_json_serializable(value)
        notebook = self.require_notebook(notebook_id)
        now = utc_now()
        page_id = new_id()
        resolved_key = page_key.strip() or page_id
        resolved_sort = self.next_page_sort_order(notebook_id) if sort_order is None else sort_order
        self._connection.execute(
            """
            INSERT INTO private_notebook_pages(
                id, notebook_id, database_id, parent_page_id, page_key, page_type, title, summary,
                importance, visibility, status, icon, cover, sort_order, is_collapsed, layout_json,
                decoration_json, created_by_actor_type, created_by_model_instance_id,
                last_modified_by_actor_type, last_modified_by_model_instance_id,
                created_at, updated_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'private', 'active', ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                page_id,
                notebook_id,
                database_id,
                parent_page_id,
                resolved_key,
                page_type,
                title,
                summary,
                importance,
                icon,
                cover,
                resolved_sort,
                to_json_text(layout or {}),
                to_json_text(decoration or {}),
                created_by_actor_type,
                created_by_model_instance_id,
                created_by_actor_type,
                created_by_model_instance_id,
                now,
                now,
                to_json_text({"core_ai_type": notebook["core_ai_type"], **(metadata or {})}),
            ),
        )
        return self.require_page(page_id)

    def update_page_content(
        self,
        page_id: str,
        *,
        title: str | None = None,
        summary: str | None = None,
        importance: str | None = None,
        last_modified_by_actor_type: str = "system",
        last_modified_by_model_instance_id: str | None = None,
    ) -> dict[str, Any]:
        assignments = ["updated_at = ?", "last_modified_by_actor_type = ?", "last_modified_by_model_instance_id = ?"]
        params: list[Any] = [utc_now(), last_modified_by_actor_type, last_modified_by_model_instance_id]
        if title is not None:
            assignments.append("title = ?")
            params.append(title)
        if summary is not None:
            assignments.append("summary = ?")
            params.append(summary)
        if importance is not None:
            assignments.append("importance = ?")
            params.append(importance)
        params.append(page_id)
        self._connection.execute(
            f"UPDATE private_notebook_pages SET {', '.join(assignments)} WHERE id = ?",
            params,
        )
        return self.require_page(page_id)

    def update_page_decoration(
        self,
        page_id: str,
        *,
        icon: str | None = None,
        cover: str | None = None,
        sort_order: int | None = None,
        is_collapsed: bool | None = None,
        layout: dict[str, Any] | None = None,
        decoration: dict[str, Any] | None = None,
        last_modified_by_actor_type: str = "system",
        last_modified_by_model_instance_id: str | None = None,
    ) -> dict[str, Any]:
        for value in (layout or {}, decoration or {}):
            ensure_json_serializable(value)
        assignments = ["updated_at = ?", "last_modified_by_actor_type = ?", "last_modified_by_model_instance_id = ?"]
        params: list[Any] = [utc_now(), last_modified_by_actor_type, last_modified_by_model_instance_id]
        if icon is not None:
            assignments.append("icon = ?")
            params.append(icon)
        if cover is not None:
            assignments.append("cover = ?")
            params.append(cover)
        if sort_order is not None:
            assignments.append("sort_order = ?")
            params.append(sort_order)
        if is_collapsed is not None:
            assignments.append("is_collapsed = ?")
            params.append(int(is_collapsed))
        if layout is not None:
            assignments.append("layout_json = ?")
            params.append(to_json_text(layout))
        if decoration is not None:
            assignments.append("decoration_json = ?")
            params.append(to_json_text(decoration))
        params.append(page_id)
        self._connection.execute(
            f"UPDATE private_notebook_pages SET {', '.join(assignments)} WHERE id = ?",
            params,
        )
        return self.require_page(page_id)

    def archive_page(self, page_id: str, *, pending_change_id: str | None = None) -> dict[str, Any]:
        now = utc_now()
        self._connection.execute(
            """
            UPDATE private_notebook_pages
            SET status = 'archived', archived_at = COALESCE(archived_at, ?),
                updated_at = ?, created_via_pending_change_id = COALESCE(created_via_pending_change_id, ?)
            WHERE id = ? AND status != 'archived'
            """,
            (now, now, pending_change_id, page_id),
        )
        return self.require_page(page_id)

    def list_blocks(self, page_id: str, *, include_archived: bool = False) -> list[dict[str, Any]]:
        status_clause = "" if include_archived else "AND status = 'active'"
        rows = self._connection.execute(
            f"""
            SELECT * FROM private_notebook_blocks
            WHERE page_id = ? {status_clause}
            ORDER BY sort_order, id
            """,
            (page_id,),
        ).fetchall()
        return [self._row_block(row) for row in rows]

    def get_block(self, block_id: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM private_notebook_blocks WHERE id = ?", (block_id,)).fetchone()
        return self._row_block(row) if row is not None else None

    def require_block(self, block_id: str) -> dict[str, Any]:
        block = self.get_block(block_id)
        if block is None:
            raise KeyError(block_id)
        return block

    def create_block(
        self,
        *,
        notebook_id: str,
        page_id: str,
        parent_block_id: str | None = None,
        block_type: str = "paragraph",
        content: str = "",
        summary: str = "",
        sort_order: int | None = None,
        importance: str = "normal",
        layout: dict[str, Any] | None = None,
        decoration: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        for value in (layout or {}, decoration or {}, metadata or {}):
            ensure_json_serializable(value)
        now = utc_now()
        block_id = new_id()
        resolved_sort = self.next_block_sort_order(page_id) if sort_order is None else sort_order
        self._connection.execute(
            """
            INSERT INTO private_notebook_blocks(
                id, notebook_id, page_id, parent_block_id, block_type, content, summary,
                sort_order, is_collapsed, status, importance, layout_json, decoration_json,
                created_at, updated_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, 'active', ?, ?, ?, ?, ?, ?)
            """,
            (
                block_id,
                notebook_id,
                page_id,
                parent_block_id,
                block_type,
                content,
                summary,
                resolved_sort,
                importance,
                to_json_text(layout or {}),
                to_json_text(decoration or {}),
                now,
                now,
                to_json_text(metadata or {}),
            ),
        )
        return self.require_block(block_id)

    def update_block(
        self,
        block_id: str,
        *,
        content: str | None = None,
        summary: str | None = None,
        importance: str | None = None,
        is_collapsed: bool | None = None,
        sort_order: int | None = None,
        layout: dict[str, Any] | None = None,
        decoration: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        for value in (layout or {}, decoration or {}):
            ensure_json_serializable(value)
        assignments = ["updated_at = ?"]
        params: list[Any] = [utc_now()]
        if content is not None:
            assignments.append("content = ?")
            params.append(content)
        if summary is not None:
            assignments.append("summary = ?")
            params.append(summary)
        if importance is not None:
            assignments.append("importance = ?")
            params.append(importance)
        if is_collapsed is not None:
            assignments.append("is_collapsed = ?")
            params.append(int(is_collapsed))
        if sort_order is not None:
            assignments.append("sort_order = ?")
            params.append(sort_order)
        if layout is not None:
            assignments.append("layout_json = ?")
            params.append(to_json_text(layout))
        if decoration is not None:
            assignments.append("decoration_json = ?")
            params.append(to_json_text(decoration))
        params.append(block_id)
        self._connection.execute(
            f"UPDATE private_notebook_blocks SET {', '.join(assignments)} WHERE id = ?",
            params,
        )
        return self.require_block(block_id)

    def create_decoration(
        self,
        *,
        notebook_id: str,
        target_type: str,
        target_id: str,
        decoration_type: str,
        value: dict[str, Any],
        page_id: str | None = None,
        block_id: str | None = None,
        applied_by_actor_type: str = "system",
        applied_by_model_instance_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        for item in (value, metadata or {}):
            ensure_json_serializable(item)
        now = utc_now()
        decoration_id = new_id()
        self._connection.execute(
            """
            INSERT INTO private_notebook_decorations(
                id, notebook_id, page_id, block_id, target_type, target_id, decoration_type,
                value_json, status, applied_by_actor_type, applied_by_model_instance_id,
                created_at, updated_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'applied', ?, ?, ?, ?, ?)
            """,
            (
                decoration_id,
                notebook_id,
                page_id,
                block_id,
                target_type,
                target_id,
                decoration_type,
                to_json_text(value),
                applied_by_actor_type,
                applied_by_model_instance_id,
                now,
                now,
                to_json_text(metadata or {}),
            ),
        )
        return self._row_decoration(
            self._connection.execute(
                "SELECT * FROM private_notebook_decorations WHERE id = ?",
                (decoration_id,),
            ).fetchone()
        )

    def list_decorations(self, *, target_type: str, target_id: str) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            """
            SELECT * FROM private_notebook_decorations
            WHERE target_type = ? AND target_id = ? AND status = 'applied'
            ORDER BY created_at DESC, id DESC
            """,
            (target_type, target_id),
        ).fetchall()
        return [self._row_decoration(row) for row in rows]

    def context_items_for_core(self, *, core_ai_type: str, query: str, limit: int = 3) -> list[dict[str, Any]]:
        notebook = self.get_notebook_by_core(core_ai_type)
        if notebook is None:
            return []
        pages = self._candidate_pages(str(notebook["id"]), query=query, limit=limit)
        results: list[dict[str, Any]] = []
        for page in pages:
            blocks = self.list_blocks(str(page["id"]))[:2]
            results.append({"notebook": notebook, "page": page, "blocks": blocks})
        return results

    def _candidate_pages(self, notebook_id: str, *, query: str, limit: int) -> list[dict[str, Any]]:
        words = [word.lower() for word in query.split() if len(word.strip()) >= 2]
        pages = self.list_pages(notebook_id)
        if not words:
            return pages[: max(1, min(limit, 10))]
        scored: list[tuple[int, dict[str, Any]]] = []
        for page in pages:
            haystack = f"{page['title']} {page['summary']}".lower()
            score = sum(1 for word in words if word in haystack)
            if score > 0:
                scored.append((score, page))
        scored.sort(key=lambda item: (-item[0], int(item[1].get("sort_order") or 0)))
        return [page for _, page in scored[: max(1, min(limit, 10))]]

    def next_page_sort_order(self, notebook_id: str) -> int:
        row = self._connection.execute(
            "SELECT COALESCE(MAX(sort_order), 0) AS max_sort FROM private_notebook_pages WHERE notebook_id = ?",
            (notebook_id,),
        ).fetchone()
        return int(row["max_sort"]) + 10

    def next_block_sort_order(self, page_id: str) -> int:
        row = self._connection.execute(
            "SELECT COALESCE(MAX(sort_order), 0) AS max_sort FROM private_notebook_blocks WHERE page_id = ?",
            (page_id,),
        ).fetchone()
        return int(row["max_sort"]) + 10

    def _row_notebook(self, row: sqlite3.Row) -> dict[str, Any]:
        return self._decode_json_fields(row, NOTEBOOK_JSON_FIELDS)

    def _row_database(self, row: sqlite3.Row) -> dict[str, Any]:
        item = self._decode_json_fields(row, DATABASE_JSON_FIELDS)
        item["is_archived"] = bool(item["is_archived"])
        return item

    def _row_page(self, row: sqlite3.Row) -> dict[str, Any]:
        item = self._decode_json_fields(row, PAGE_JSON_FIELDS)
        item["is_collapsed"] = bool(item["is_collapsed"])
        return item

    def _row_block(self, row: sqlite3.Row) -> dict[str, Any]:
        item = self._decode_json_fields(row, BLOCK_JSON_FIELDS)
        item["is_collapsed"] = bool(item["is_collapsed"])
        return item

    def _row_decoration(self, row: sqlite3.Row) -> dict[str, Any]:
        return self._decode_json_fields(row, DECORATION_JSON_FIELDS)

    def _decode_json_fields(self, row: sqlite3.Row, fields: set[str]) -> dict[str, Any]:
        item = dict(row)
        for field in fields:
            item[field] = from_json_text(str(item[field]))
        return item

"""Reset pre-production test data while preserving provider credentials.

This script is intentionally explicit. It clears old conversations, projects,
MCP rows, memory rows, Notebook rows, media/search/resource rows, and pending
items that can make the frontend show stale test names. It keeps API key refs,
model instances, core AI identities, spaces, settings, and migrations.
"""

from __future__ import annotations

import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from private_ai_terminal.api.config import load_settings  # noqa: E402
from private_ai_terminal.services.database_service import DatabaseService  # noqa: E402


CLEAR_TABLES = [
    "mcp_tool_invocations",
    "mcp_server_tools",
    "mcp_connection_diagnostics",
    "mcp_config_imports",
    "mcp_servers",
    "search_evidence_items",
    "search_runs",
    "search_tool_configs",
    "media_tasks",
    "media_assets",
    "media_tool_configs",
    "python_sandbox_files",
    "python_sandbox_jobs",
    "canvas_tabs",
    "canvas_states",
    "project_files",
    "project_conversation_links",
    "projects",
    "reference_bridges",
    "third_person_summary_slots",
    "state_digests",
    "context_build_record_items",
    "context_source_status_records",
    "context_build_records",
    "core_ai_invocation_records",
    "message_token_stats",
    "message_versions",
    "messages",
    "conversation_branches",
    "conversations",
    "pending_changes",
    "permission_confirmations",
    "policy_decisions",
    "public_memory_embeddings",
    "public_memory_chunks",
    "memory_activation_logs",
    "memory_links",
    "memory_edges",
    "memory_cards",
    "private_notebook_blocks",
    "private_notebook_pages",
    "private_notebook_databases",
    "private_notebook_decorations",
    "private_notebooks",
    "external_model_outputs",
    "compression_task_records",
    "corridor_notes",

    "tool_calls",
    "sandbox_runs",
    "model_switch_summaries",
    "world_book_entries",
    "system_logs",
]


def table_exists(connection: sqlite3.Connection, table: str) -> bool:
    row = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table,),
    ).fetchone()
    return row is not None


def main() -> None:
    settings = load_settings()
    DatabaseService(settings).upgrade()
    db_path = settings.database_path
    if not db_path.exists():
        print({"reset": False, "reason": "database_not_found", "database": str(db_path)})
        return

    backup_dir = db_path.parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_path = backup_dir / f"{db_path.stem}-before-debug-reset-{stamp}.sqlite3"
    shutil.copy2(db_path, backup_path)

    deleted: dict[str, int] = {}
    connection = sqlite3.connect(db_path)
    try:
      connection.execute("PRAGMA foreign_keys = OFF")
      with connection:
          for table in CLEAR_TABLES:
              if not table_exists(connection, table):
                  continue
              count = connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
              connection.execute(f"DELETE FROM {table}")
              deleted[table] = int(count)
      connection.execute("PRAGMA foreign_keys = ON")
      connection.execute("VACUUM")
    finally:
      connection.close()

    print({"reset": True, "database": str(db_path), "backup": str(backup_path), "deleted": deleted})


if __name__ == "__main__":
    main()

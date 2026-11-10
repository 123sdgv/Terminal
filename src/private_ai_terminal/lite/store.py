"""SQLite storage for the lite chat UI.

One small file, ``<data_dir>/lite_chat.sqlite3``, separate from the main
database. Every method opens and closes its own connection so it is safe to
call from any worker thread (streaming responses hop between threads).
"""

from __future__ import annotations

import base64
import json
import sqlite3
import sys
import time
import uuid
from pathlib import Path
from typing import Any

_SCHEMA = """
CREATE TABLE IF NOT EXISTS providers(
  id TEXT PRIMARY KEY, name TEXT NOT NULL, base_url TEXT NOT NULL,
  key_blob TEXT NOT NULL DEFAULT '', key_mode TEXT NOT NULL DEFAULT 'none',
  models TEXT NOT NULL DEFAULT '[]', created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS ais(
  id TEXT PRIMARY KEY, name TEXT NOT NULL, persona TEXT NOT NULL DEFAULT '',
  provider_id TEXT, model TEXT NOT NULL DEFAULT '', created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS chats(
  id TEXT PRIMARY KEY, ai_id TEXT NOT NULL, title TEXT NOT NULL DEFAULT '',
  pinned INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS messages(
  id TEXT PRIMARY KEY, chat_id TEXT NOT NULL, role TEXT NOT NULL,
  content TEXT NOT NULL, created_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS idx_messages_chat ON messages(chat_id, created_at);
CREATE TABLE IF NOT EXISTS memories(
  id TEXT PRIMARY KEY, ai_id TEXT, content TEXT NOT NULL, created_at REAL NOT NULL);
"""


def _new_id() -> str:
    return uuid.uuid4().hex


def protect_key(secret: str) -> tuple[str, str]:
    """Return (blob, mode). Windows: encrypted for the current user (DPAPI)."""
    if not secret:
        return "", "none"
    if sys.platform == "win32":
        try:
            from private_ai_terminal.services.api_key_service import _dpapi_protect

            return base64.b64encode(_dpapi_protect(secret.encode("utf-8"))).decode("ascii"), "dpapi"
        except Exception:  # fall back so the app stays usable
            pass
    return secret, "plain"


def reveal_key(blob: str, mode: str) -> str:
    if mode == "dpapi":
        from private_ai_terminal.services.api_key_service import _dpapi_unprotect

        return _dpapi_unprotect(base64.b64decode(blob)).decode("utf-8")
    return blob if mode == "plain" else ""


class LiteStore:
    def __init__(self, data_dir: Path) -> None:
        self.path = Path(data_dir) / "lite_chat.sqlite3"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as conn:
            conn.executescript(_SCHEMA)

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    def _all(self, sql: str, args: tuple = ()) -> list[dict[str, Any]]:
        conn = self._conn()
        try:
            return [dict(row) for row in conn.execute(sql, args).fetchall()]
        finally:
            conn.close()

    def _one(self, sql: str, args: tuple = ()) -> dict[str, Any] | None:
        rows = self._all(sql, args)
        return rows[0] if rows else None

    def _run(self, *statements: tuple[str, tuple]) -> None:
        conn = self._conn()
        try:
            with conn:
                for sql, args in statements:
                    conn.execute(sql, args)
        finally:
            conn.close()

    # ---- providers -------------------------------------------------------
    @staticmethod
    def _public_provider(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": row["id"],
            "name": row["name"],
            "base_url": row["base_url"],
            "has_key": row["key_mode"] != "none",
            "key_mode": row["key_mode"],
            "models": json.loads(row["models"] or "[]"),
        }

    def providers(self) -> list[dict[str, Any]]:
        return [self._public_provider(r) for r in self._all("SELECT * FROM providers ORDER BY created_at")]

    def provider_secret(self, provider_id: str) -> dict[str, Any] | None:
        row = self._one("SELECT * FROM providers WHERE id=?", (provider_id,))
        if row is None:
            return None
        return {"base_url": row["base_url"], "api_key": reveal_key(row["key_blob"], row["key_mode"])}

    def save_provider(self, provider_id: str | None, *, name: str, base_url: str, api_key: str | None, models: list[str] | None) -> dict[str, Any]:
        existing = self._one("SELECT * FROM providers WHERE id=?", (provider_id,)) if provider_id else None
        if existing is None:
            provider_id = _new_id()
            blob, mode = protect_key(api_key or "")
            self._run((
                "INSERT INTO providers(id,name,base_url,key_blob,key_mode,models,created_at) VALUES(?,?,?,?,?,?,?)",
                (provider_id, name, base_url, blob, mode, json.dumps(models or []), time.time()),
            ))
        else:
            blob, mode = (existing["key_blob"], existing["key_mode"]) if api_key is None else protect_key(api_key)
            kept_models = existing["models"] if models is None else json.dumps(models)
            self._run((
                "UPDATE providers SET name=?, base_url=?, key_blob=?, key_mode=?, models=? WHERE id=?",
                (name, base_url, blob, mode, kept_models, provider_id),
            ))
        return self._public_provider(self._one("SELECT * FROM providers WHERE id=?", (provider_id,)))  # type: ignore[arg-type]

    def delete_provider(self, provider_id: str) -> None:
        self._run(
            ("DELETE FROM providers WHERE id=?", (provider_id,)),
            ("UPDATE ais SET provider_id=NULL WHERE provider_id=?", (provider_id,)),
        )

    # ---- AIs -------------------------------------------------------------
    def ais(self) -> list[dict[str, Any]]:
        return self._all("SELECT * FROM ais ORDER BY created_at")

    def ai(self, ai_id: str) -> dict[str, Any] | None:
        return self._one("SELECT * FROM ais WHERE id=?", (ai_id,))

    def save_ai(self, ai_id: str | None, *, name: str, persona: str, provider_id: str | None, model: str) -> dict[str, Any]:
        if ai_id and self.ai(ai_id):
            self._run((
                "UPDATE ais SET name=?, persona=?, provider_id=?, model=? WHERE id=?",
                (name, persona, provider_id, model, ai_id),
            ))
        else:
            ai_id = _new_id()
            self._run((
                "INSERT INTO ais(id,name,persona,provider_id,model,created_at) VALUES(?,?,?,?,?,?)",
                (ai_id, name, persona, provider_id, model, time.time()),
            ))
        return self.ai(ai_id)  # type: ignore[return-value]

    def delete_ai(self, ai_id: str) -> None:
        self._run(
            ("DELETE FROM messages WHERE chat_id IN (SELECT id FROM chats WHERE ai_id=?)", (ai_id,)),
            ("DELETE FROM chats WHERE ai_id=?", (ai_id,)),
            ("DELETE FROM memories WHERE ai_id=?", (ai_id,)),
            ("DELETE FROM ais WHERE id=?", (ai_id,)),
        )

    # ---- chats and messages ---------------------------------------------
    def chats(self) -> list[dict[str, Any]]:
        return self._all("SELECT * FROM chats ORDER BY pinned DESC, updated_at DESC")

    def chat(self, chat_id: str) -> dict[str, Any] | None:
        return self._one("SELECT * FROM chats WHERE id=?", (chat_id,))

    def create_chat(self, ai_id: str) -> dict[str, Any]:
        chat_id, now = _new_id(), time.time()
        self._run(("INSERT INTO chats(id,ai_id,title,pinned,created_at,updated_at) VALUES(?,?,?,?,?,?)", (chat_id, ai_id, "", 0, now, now)))
        return self.chat(chat_id)  # type: ignore[return-value]

    def update_chat(self, chat_id: str, *, title: str | None = None, pinned: bool | None = None) -> dict[str, Any] | None:
        if title is not None:
            self._run(("UPDATE chats SET title=? WHERE id=?", (title, chat_id)))
        if pinned is not None:
            self._run(("UPDATE chats SET pinned=? WHERE id=?", (1 if pinned else 0, chat_id)))
        return self.chat(chat_id)

    def delete_chat(self, chat_id: str) -> None:
        self._run(("DELETE FROM messages WHERE chat_id=?", (chat_id,)), ("DELETE FROM chats WHERE id=?", (chat_id,)))

    def messages(self, chat_id: str) -> list[dict[str, Any]]:
        return self._all("SELECT * FROM messages WHERE chat_id=? ORDER BY created_at, rowid", (chat_id,))

    def message(self, message_id: str) -> dict[str, Any] | None:
        return self._one("SELECT * FROM messages WHERE id=?", (message_id,))

    def add_message(self, chat_id: str, role: str, content: str) -> dict[str, Any]:
        message_id, now = _new_id(), time.time()
        self._run(
            ("INSERT INTO messages(id,chat_id,role,content,created_at) VALUES(?,?,?,?,?)", (message_id, chat_id, role, content, now)),
            ("UPDATE chats SET updated_at=? WHERE id=?", (now, chat_id)),
        )
        return self.message(message_id)  # type: ignore[return-value]

    def delete_message(self, message_id: str) -> None:
        self._run(("DELETE FROM messages WHERE id=?", (message_id,)))

    # ---- memory notes (ai_id NULL = shared by every AI) -------------------
    def memories(self, ai_id: str | None) -> list[dict[str, Any]]:
        if ai_id is None:
            return self._all("SELECT * FROM memories WHERE ai_id IS NULL ORDER BY created_at")
        return self._all("SELECT * FROM memories WHERE ai_id=? ORDER BY created_at", (ai_id,))

    def add_memory(self, ai_id: str | None, content: str) -> dict[str, Any]:
        memory_id = _new_id()
        self._run(("INSERT INTO memories(id,ai_id,content,created_at) VALUES(?,?,?,?)", (memory_id, ai_id, content, time.time())))
        return self._one("SELECT * FROM memories WHERE id=?", (memory_id,))  # type: ignore[return-value]

    def update_memory(self, memory_id: str, content: str) -> None:
        self._run(("UPDATE memories SET content=? WHERE id=?", (content, memory_id)))

    def delete_memory(self, memory_id: str) -> None:
        self._run(("DELETE FROM memories WHERE id=?", (memory_id,)))

"""M05 API key reference service with local secure-store fallback semantics."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.common import new_id
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError


class LocalSecretStore:
    """Stores secret bytes outside business tables under an opaque storage reference."""

    PREFIX = "local_file:v1:"

    def __init__(self, root_dir: Path) -> None:
        self._root_dir = root_dir

    def put(self, secret_value: str) -> str:
        if not secret_value or not secret_value.strip():
            raise AppError("PTA-KEY-1000", "API key value cannot be empty.", 400)
        try:
            self._root_dir.mkdir(parents=True, exist_ok=True)
            filename = f"{new_id()}.key"
            path = self._root_dir / filename
            path.write_text(secret_value, encoding="utf-8")
            try:
                os.chmod(path, 0o600)
            except OSError:
                # Windows may ignore POSIX permissions; the storage reference remains explicit.
                _chmod_error_ignored = True
        except OSError as exc:
            raise AppError(
                "PTA-KEY-0503",
                "Local secure key storage is unavailable. Configure the key again after fixing storage permissions.",
                503,
            ) from exc
        return f"{self.PREFIX}{filename}"

    def get(self, storage_ref: str) -> str:
        if not storage_ref.startswith(self.PREFIX):
            raise AppError("PTA-KEY-1003", "Unsupported API key storage reference.", 400)
        filename = storage_ref.removeprefix(self.PREFIX)
        if "/" in filename or "\\" in filename or not filename.endswith(".key"):
            raise AppError("PTA-KEY-1004", "Invalid API key storage reference.", 400)
        path = self._root_dir / filename
        try:
            value = path.read_text(encoding="utf-8")
        except FileNotFoundError as exc:
            raise AppError("PTA-KEY-0404", "API key secret is missing from local secure storage.", 404) from exc
        except OSError as exc:
            raise AppError("PTA-KEY-0503", "Local secure key storage is unavailable.", 503) from exc
        if not value.strip():
            raise AppError("PTA-KEY-1005", "Stored API key secret is empty.", 400)
        return value


class ApiKeyService:
    """Creates and resolves secret references without exposing secret values in responses."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._store = LocalSecretStore(settings.data_dir / "secure_store" / "api_keys")

    def create_api_key_ref(
        self,
        *,
        provider_name: str,
        key_alias: str,
        secret_value: str,
        actor_id: str | None = None,
        request_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        storage_ref = self._store.put(secret_value)
        fingerprint = hashlib.sha256(secret_value.encode("utf-8")).hexdigest()[:12]
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.api_key_refs is not None
            assert uow.logs is not None
            key_ref_id = uow.api_key_refs.create(
                provider_name=provider_name.strip(),
                key_alias=key_alias.strip(),
                storage_ref=storage_ref,
                storage_backend="local_file",
                metadata={**(metadata or {}), "secret_fingerprint": fingerprint},
            )
            record = self._require_ref_inside_uow(uow, key_ref_id)
            uow.logs.insert(
                log_type="mutation_log",
                action_type="api_key_ref.create",
                actor_type="user" if actor_id else "system",
                actor_id=actor_id,
                target_type="api_key_refs",
                target_id=key_ref_id,
                risk_level="yellow",
                after=self._public_ref(record),
                request_id=request_id,
                metadata={"secret_present_in_log": False},
            )
            uow.commit()
        return self._public_ref(record)

    def get_api_key_ref(self, key_ref_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            record = self._require_ref_inside_uow(uow, key_ref_id)
            uow.commit()
        return self._public_ref(record)

    def list_api_key_refs(self, *, include_inactive: bool = False, provider_name: str | None = None) -> list[dict[str, Any]]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.api_key_refs is not None
            rows = uow.api_key_refs.list(include_inactive=include_inactive, provider_name=provider_name)
            uow.commit()
        return [self._public_ref(row) for row in rows]

    def set_active(
        self,
        *,
        key_ref_id: str,
        is_active: bool,
        actor_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            before = self._require_ref_inside_uow(uow, key_ref_id)
            assert uow.api_key_refs is not None
            assert uow.logs is not None
            uow.api_key_refs.set_active(key_ref_id, is_active=is_active)
            after = self._require_ref_inside_uow(uow, key_ref_id)
            uow.logs.insert(
                log_type="mutation_log",
                action_type="api_key_ref.activate" if is_active else "api_key_ref.deactivate",
                actor_type="user" if actor_id else "system",
                actor_id=actor_id,
                target_type="api_key_refs",
                target_id=key_ref_id,
                risk_level="yellow",
                before=self._public_ref(before),
                after=self._public_ref(after),
                request_id=request_id,
            )
            uow.commit()
        return self._public_ref(after)

    def resolve_secret(self, key_ref_id: str) -> tuple[dict[str, Any], str]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            record = self._require_ref_inside_uow(uow, key_ref_id)
            uow.commit()
        if not record["is_active"]:
            raise AppError("PTA-KEY-1006", "API key reference is inactive.", 400)
        return record, self._store.get(str(record["storage_ref"]))

    def _require_ref_inside_uow(self, uow: SQLiteUnitOfWork, key_ref_id: str) -> dict[str, Any]:
        assert uow.api_key_refs is not None
        record = uow.api_key_refs.get(key_ref_id)
        if record is None:
            raise AppError("PTA-KEY-0404", "API key reference not found.", 404)
        return record

    def _public_ref(self, record: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": record["id"],
            "provider_name": record["provider_name"],
            "key_alias": record["key_alias"],
            "storage_backend": record["storage_backend"],
            "storage_ref": "[redacted-storage-ref]",
            "is_active": bool(record["is_active"]),
            "last_verified_at": record["last_verified_at"],
            "created_at": record["created_at"],
            "updated_at": record["updated_at"],
            "metadata": {k: v for k, v in dict(record.get("metadata") or {}).items() if k != "storage_ref"},
        }

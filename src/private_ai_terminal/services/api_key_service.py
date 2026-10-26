"""Secure API-key reference service.

KEY-01 keeps secret material outside SQLite, logs, Pending payloads, CTX, and
public API responses.  Production Windows uses CurrentUser DPAPI.  Tests use an
explicit process-memory backend so CI never pretends to validate Windows DPAPI.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import secrets
import sqlite3
import sys
import threading
from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.common import new_id
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError

_PUBLIC_STORAGE_REF = "[redacted-storage-ref]"
_DPAPI_PREFIX = "dpapi-user:"
_TEST_PREFIX = "test-memory:"
_ENTROPY = b"PrivateAITerminal-v42-key01-current-user"


@dataclass(slots=True)
class _StageRecord:
    secret: str
    fingerprint: str
    idempotency_scope: str
    idempotency_key: str


class _PendingSecretStage:
    """Process-local volatile staging for secrets awaiting PERM confirmation."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._records: dict[str, _StageRecord] = {}
        self._by_idempotency: dict[tuple[str, str, str], str] = {}

    def stage(self, *, idempotency_scope: str, idempotency_key: str, secret: str) -> dict[str, Any]:
        fingerprint = hashlib.sha256(secret.encode("utf-8")).hexdigest()
        exact_key = (idempotency_scope, idempotency_key, fingerprint)
        with self._lock:
            existing = self._by_idempotency.get(exact_key)
            if existing is not None and existing in self._records:
                return {"stage_handle": existing, "fingerprint": fingerprint, "new": False}
            handle = secrets.token_urlsafe(32)
            self._records[handle] = _StageRecord(
                secret=secret,
                fingerprint=fingerprint,
                idempotency_scope=idempotency_scope,
                idempotency_key=idempotency_key,
            )
            self._by_idempotency[exact_key] = handle
            return {"stage_handle": handle, "fingerprint": fingerprint, "new": True}

    def peek(self, handle: str) -> _StageRecord:
        with self._lock:
            record = self._records.get(handle)
            if record is None:
                raise AppError("PTA-KEY-STAGE-0410", "Pending credential material is no longer available.", 410)
            return record

    def discard(self, handle: str) -> None:
        with self._lock:
            record = self._records.pop(handle, None)
            if record is not None:
                key = (record.idempotency_scope, record.idempotency_key, record.fingerprint)
                if self._by_idempotency.get(key) == handle:
                    self._by_idempotency.pop(key, None)


_STAGE = _PendingSecretStage()
_TEST_SECRET_LOCK = threading.RLock()
_TEST_SECRETS: dict[tuple[str, str], str] = {}


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_byte))]


def _blob_from_bytes(value: bytes) -> tuple[_DATA_BLOB, Any]:
    if not value:
        buffer = ctypes.create_string_buffer(b"\x00", 1)
        return _DATA_BLOB(0, ctypes.cast(buffer, ctypes.POINTER(ctypes.c_byte))), buffer
    buffer = ctypes.create_string_buffer(value, len(value))
    return _DATA_BLOB(len(value), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_byte))), buffer


def _dpapi_protect(value: bytes) -> bytes:
    if sys.platform != "win32":
        raise AppError("PTA-KEY-DPAPI-0501", "Windows DPAPI is unavailable on this operating system.", 500)
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    in_blob, in_buffer = _blob_from_bytes(value)
    entropy_blob, entropy_buffer = _blob_from_bytes(_ENTROPY)
    out_blob = _DATA_BLOB()
    ok = crypt32.CryptProtectData(
        ctypes.byref(in_blob),
        "Private AI Terminal API credential",
        ctypes.byref(entropy_blob),
        None,
        None,
        0x01,  # CRYPTPROTECT_UI_FORBIDDEN
        ctypes.byref(out_blob),
    )
    _ = (in_buffer, entropy_buffer)
    if not ok:
        raise AppError("PTA-KEY-DPAPI-0502", "Windows DPAPI encryption failed.", 500)
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)


def _dpapi_unprotect(value: bytes) -> bytes:
    if sys.platform != "win32":
        raise AppError("PTA-KEY-DPAPI-0501", "Windows DPAPI is unavailable on this operating system.", 500)
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    in_blob, in_buffer = _blob_from_bytes(value)
    entropy_blob, entropy_buffer = _blob_from_bytes(_ENTROPY)
    out_blob = _DATA_BLOB()
    description = ctypes.c_wchar_p()
    ok = crypt32.CryptUnprotectData(
        ctypes.byref(in_blob),
        ctypes.byref(description),
        ctypes.byref(entropy_blob),
        None,
        None,
        0x01,
        ctypes.byref(out_blob),
    )
    _ = (in_buffer, entropy_buffer)
    if not ok:
        raise AppError("PTA-KEY-DPAPI-0503", "Windows DPAPI decryption failed.", 500)
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        if description:
            kernel32.LocalFree(description)
        kernel32.LocalFree(out_blob.pbData)


class ApiKeyService:
    """Creates and resolves opaque credential references without secret logging."""

    _stage = _STAGE

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    @property
    def credential_store_path(self) -> Path:
        return self._settings.credential_store_path

    def stage_pending_secret(
        self,
        *,
        idempotency_scope: str,
        idempotency_key: str,
        secret_value: str,
    ) -> dict[str, Any]:
        secret = self._validate_secret(secret_value)
        return self._stage.stage(
            idempotency_scope=idempotency_scope,
            idempotency_key=idempotency_key,
            secret=secret,
        )

    def discard_pending_stage(self, stage_handle: str) -> None:
        self._stage.discard(stage_handle)

    def create_api_key_ref(
        self,
        *,
        provider_name: str,
        key_alias: str,
        secret_value: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        provider = provider_name.strip()
        alias = key_alias.strip()
        if not provider:
            raise AppError("PTA-KEY-1001", "Provider name cannot be empty.", 400)
        if not alias:
            raise AppError("PTA-KEY-1002", "API key alias cannot be empty.", 400)
        secret = self._validate_secret(secret_value)
        key_ref_id = new_id()
        storage_ref = self._write_secret(key_ref_id, secret)
        try:
            with SQLiteUnitOfWork(self._settings.database_path) as uow:
                assert uow.api_key_refs is not None
                uow.api_key_refs.create(
                    provider_name=provider,
                    key_alias=alias,
                    storage_ref=storage_ref,
                    storage_backend="local_file",
                    metadata=self._safe_metadata(metadata, protection=self._protection_label()),
                    key_ref_id=key_ref_id,
                )
                record = uow.api_key_refs.get(key_ref_id)
                uow.commit()
        except sqlite3.IntegrityError as exc:
            self._delete_storage_ref(storage_ref)
            raise AppError("PTA-KEY-0409", "An active API key with this provider and alias already exists.", 409) from exc
        except Exception:
            self._delete_storage_ref(storage_ref)
            raise
        assert record is not None
        return self._public_record(record)

    def list_api_key_refs(
        self,
        *,
        include_inactive: bool = False,
        provider_name: str | None = None,
    ) -> list[dict[str, Any]]:
        provider = provider_name.strip() if provider_name is not None else None
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.api_key_refs is not None
            rows = uow.api_key_refs.list(include_inactive=include_inactive, provider_name=provider)
            uow.commit()
        return [self._public_record(row) for row in rows]

    def get_api_key_ref(self, key_ref_id: str) -> dict[str, Any]:
        return self._public_record(self._require_record(key_ref_id))

    def set_active(self, key_ref_id: str, *, is_active: bool) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.api_key_refs is not None
            if uow.api_key_refs.get(key_ref_id) is None:
                raise AppError("PTA-KEY-0404", "API key reference not found.", 404)
            uow.api_key_refs.set_active(key_ref_id, is_active=is_active)
            record = uow.api_key_refs.get(key_ref_id)
            uow.commit()
        assert record is not None
        return self._public_record(record)

    def resolve_secret(self, key_ref_id: str) -> tuple[dict[str, Any], str]:
        record = self._require_record(key_ref_id)
        if not bool(record["is_active"]):
            raise AppError("PTA-KEY-1004", "API key reference is inactive.", 409)
        storage_ref = str(record["storage_ref"])
        if storage_ref.startswith(_DPAPI_PREFIX):
            secret = self._read_dpapi(storage_ref)
        elif storage_ref.startswith(_TEST_PREFIX):
            secret = self._read_test_secret(storage_ref)
        else:
            secret, storage_ref = self._migrate_legacy_secret(record)
            record = self._require_record(key_ref_id)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.api_key_refs is not None
            uow.api_key_refs.mark_verified(key_ref_id)
            uow.commit()
        return self._public_record(record), secret

    def apply_pending_item(
        self,
        uow: SQLiteUnitOfWork,
        pending: dict[str, Any],
        item: dict[str, Any],
    ) -> dict[str, Any]:
        _ = pending
        assert uow.api_key_refs is not None
        action_type = str(item.get("action_type") or "")
        payload = dict(item.get("apply_payload") or {})
        if action_type == "api_key_ref.create":
            stage_handle = str(payload.get("stage_handle") or "")
            staged = self._stage.peek(stage_handle)
            key_ref_id = new_id()
            storage_ref = self._write_secret(key_ref_id, staged.secret)
            try:
                uow.api_key_refs.create(
                    provider_name=str(payload.get("provider_name") or "").strip(),
                    key_alias=str(payload.get("key_alias") or "").strip(),
                    storage_ref=storage_ref,
                    storage_backend="local_file",
                    metadata=self._safe_metadata(payload.get("metadata"), protection=self._protection_label()),
                    key_ref_id=key_ref_id,
                )
            except sqlite3.IntegrityError as exc:
                self._delete_storage_ref(storage_ref)
                raise AppError("PTA-KEY-0409", "An active API key with this provider and alias already exists.", 409) from exc
            record = uow.api_key_refs.get(key_ref_id)
            assert record is not None
            return {
                "applied": True,
                "api_key_ref": self._public_record(record),
                "secret_persisted_in_pending": False,
                "_perm_internal_hooks": {
                    "rollback": [{"kind": "delete_storage_ref", "storage_ref": storage_ref}],
                    "post_commit": [{"kind": "discard_stage", "stage_handle": stage_handle}],
                },
            }
        key_ref_id = str(payload.get("key_ref_id") or item.get("target_id") or "")
        if action_type == "api_key_ref.activate":
            uow.api_key_refs.set_active(key_ref_id, is_active=True)
        elif action_type == "api_key_ref.deactivate":
            uow.api_key_refs.set_active(key_ref_id, is_active=False)
        else:
            raise AppError("PTA-KEY-1005", "Unsupported API key pending action.", 400)
        record = uow.api_key_refs.get(key_ref_id)
        if record is None:
            raise AppError("PTA-KEY-0404", "API key reference not found.", 404)
        return {"applied": True, "api_key_ref": self._public_record(record)}

    def cleanup_pending_hook(self, hook: dict[str, Any], *, phase: str) -> None:
        kind = str(hook.get("kind") or "")
        if phase == "rollback" and kind == "delete_storage_ref":
            self._delete_storage_ref(str(hook.get("storage_ref") or ""))
        elif phase == "post_commit" and kind == "discard_stage":
            self.discard_pending_stage(str(hook.get("stage_handle") or ""))

    def dpapi_probe(self) -> dict[str, Any]:
        """Perform a real Windows CurrentUser DPAPI round-trip without persistence."""
        if sys.platform != "win32":
            raise AppError("PTA-KEY-DPAPI-0501", "Windows DPAPI is unavailable on this operating system.", 500)
        sentinel = secrets.token_urlsafe(48).encode("utf-8")
        protected = _dpapi_protect(sentinel)
        if sentinel in protected:
            raise AppError("PTA-KEY-DPAPI-0504", "DPAPI output unexpectedly contains plaintext.", 500)
        restored = _dpapi_unprotect(protected)
        if restored != sentinel:
            raise AppError("PTA-KEY-DPAPI-0505", "DPAPI round-trip did not restore the original value.", 500)
        return {
            "ok": True,
            "backend": "windows_dpapi_current_user",
            "ciphertext_bytes": len(protected),
            "plaintext_present": False,
        }

    def _require_record(self, key_ref_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.api_key_refs is not None
            record = uow.api_key_refs.get(key_ref_id)
            uow.commit()
        if record is None:
            raise AppError("PTA-KEY-0404", "API key reference not found.", 404)
        return record

    def _write_secret(self, key_ref_id: str, secret: str) -> str:
        backend = self._selected_backend()
        if backend == "test_memory":
            storage_ref = f"{_TEST_PREFIX}{key_ref_id}"
            with _TEST_SECRET_LOCK:
                _TEST_SECRETS[(str(self._settings.data_dir.resolve()), key_ref_id)] = secret
            return storage_ref
        if backend != "windows_dpapi":
            raise AppError("PTA-KEY-SECURE-0501", "No approved secure credential backend is available.", 500)
        protected = _dpapi_protect(secret.encode("utf-8"))
        store = self.credential_store_path
        store.mkdir(parents=True, exist_ok=True)
        target = store / f"{key_ref_id}.dpapi"
        temp = store / f".{key_ref_id}.{secrets.token_hex(8)}.tmp"
        try:
            with temp.open("xb") as handle:
                handle.write(protected)
                handle.flush()
                os.fsync(handle.fileno())
            try:
                os.chmod(temp, 0o600)
            except OSError:
                pass
            os.replace(temp, target)
        finally:
            if temp.exists():
                temp.unlink(missing_ok=True)
        return f"{_DPAPI_PREFIX}{key_ref_id}"

    def _read_dpapi(self, storage_ref: str) -> str:
        key_ref_id = self._parse_storage_id(storage_ref, _DPAPI_PREFIX)
        target = self._safe_store_file(key_ref_id, suffix=".dpapi")
        if not target.is_file():
            raise AppError("PTA-KEY-0404", "Encrypted credential file not found.", 404)
        try:
            raw = target.read_bytes()
            return _dpapi_unprotect(raw).decode("utf-8")
        except UnicodeDecodeError as exc:
            raise AppError("PTA-KEY-DPAPI-0506", "Encrypted credential payload is invalid.", 500) from exc

    def _read_test_secret(self, storage_ref: str) -> str:
        if self._selected_backend() != "test_memory":
            raise AppError("PTA-KEY-SECURE-0502", "Test credential references are unavailable in this runtime.", 500)
        key_ref_id = self._parse_storage_id(storage_ref, _TEST_PREFIX)
        with _TEST_SECRET_LOCK:
            value = _TEST_SECRETS.get((str(self._settings.data_dir.resolve()), key_ref_id))
        if value is None:
            raise AppError("PTA-KEY-0404", "Test credential material is no longer available.", 404)
        return value

    def _migrate_legacy_secret(self, record: dict[str, Any]) -> tuple[str, str]:
        legacy_path = self._safe_legacy_path(str(record["storage_ref"]))
        if not legacy_path.is_file():
            raise AppError("PTA-KEY-0404", "Legacy credential file not found.", 404)
        try:
            secret = legacy_path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            raise AppError("PTA-KEY-LEGACY-0501", "Legacy credential file could not be read safely.", 500) from exc
        secret = self._validate_secret(secret)
        new_ref = self._write_secret(str(record["id"]), secret)
        try:
            with SQLiteUnitOfWork(self._settings.database_path) as uow:
                assert uow.api_key_refs is not None
                metadata = dict(record.get("metadata_json") or {})
                metadata.update({
                    "credential_protection": self._protection_label(),
                    "legacy_plaintext_migrated": True,
                })
                uow.api_key_refs.update_storage(
                    str(record["id"]),
                    storage_ref=new_ref,
                    storage_backend="local_file",
                    metadata=metadata,
                    verified=True,
                )
                uow.commit()
        except Exception:
            self._delete_storage_ref(new_ref)
            raise
        try:
            legacy_path.unlink()
        except OSError:
            # The database now references only the secure store.  A failure to remove
            # the old file is surfaced so the operator can clean it deliberately.
            raise AppError("PTA-KEY-LEGACY-0502", "Legacy plaintext credential could not be deleted after migration.", 500)
        return secret, new_ref

    def _delete_storage_ref(self, storage_ref: str) -> None:
        if storage_ref.startswith(_DPAPI_PREFIX):
            key_ref_id = self._parse_storage_id(storage_ref, _DPAPI_PREFIX)
            self._safe_store_file(key_ref_id, suffix=".dpapi").unlink(missing_ok=True)
        elif storage_ref.startswith(_TEST_PREFIX):
            key_ref_id = self._parse_storage_id(storage_ref, _TEST_PREFIX)
            with _TEST_SECRET_LOCK:
                _TEST_SECRETS.pop((str(self._settings.data_dir.resolve()), key_ref_id), None)

    def _safe_store_file(self, key_ref_id: str, *, suffix: str) -> Path:
        if not key_ref_id or any(ch not in "0123456789abcdef" for ch in key_ref_id.lower()) or len(key_ref_id) > 64:
            raise AppError("PTA-KEY-PATH-0400", "Credential storage reference is invalid.", 400)
        root = self.credential_store_path.resolve()
        candidate = (root / f"{key_ref_id}{suffix}").resolve()
        if candidate.parent != root:
            raise AppError("PTA-KEY-PATH-0400", "Credential storage reference escapes the secure store.", 400)
        return candidate

    def _safe_legacy_path(self, storage_ref: str) -> Path:
        raw = storage_ref.strip()
        if not raw or raw.startswith((_DPAPI_PREFIX, _TEST_PREFIX)):
            raise AppError("PTA-KEY-PATH-0400", "Legacy credential storage reference is invalid.", 400)
        path = Path(raw)
        candidate = path.resolve() if path.is_absolute() else (self._settings.data_dir / path).resolve()
        allowed_root = self._settings.data_dir.resolve()
        try:
            candidate.relative_to(allowed_root)
        except ValueError as exc:
            raise AppError("PTA-KEY-PATH-0400", "Legacy credential reference escapes the data directory.", 400) from exc
        return candidate

    @staticmethod
    def _parse_storage_id(storage_ref: str, prefix: str) -> str:
        if not storage_ref.startswith(prefix):
            raise AppError("PTA-KEY-PATH-0400", "Credential storage reference is invalid.", 400)
        value = storage_ref[len(prefix):]
        if not value or "/" in value or "\\" in value or ".." in value:
            raise AppError("PTA-KEY-PATH-0400", "Credential storage reference is invalid.", 400)
        return value

    def _selected_backend(self) -> str:
        configured = self._settings.credential_store_backend
        if configured == "test_memory":
            if self._settings.app_env != "test":
                raise AppError("PTA-KEY-SECURE-0503", "The test credential backend is allowed only in test mode.", 500)
            return "test_memory"
        if configured == "windows_dpapi":
            if sys.platform != "win32":
                raise AppError("PTA-KEY-DPAPI-0501", "Windows DPAPI is unavailable on this operating system.", 500)
            return "windows_dpapi"
        if configured != "auto":
            raise AppError("PTA-KEY-SECURE-0504", "Unknown credential-store backend.", 500)
        if self._settings.app_env == "test":
            return "test_memory"
        if sys.platform == "win32":
            return "windows_dpapi"
        raise AppError("PTA-KEY-SECURE-0501", "Production credentials require Windows DPAPI in this release.", 500)

    def _protection_label(self) -> str:
        backend = self._selected_backend()
        return "test_process_memory" if backend == "test_memory" else "windows_dpapi_current_user"

    @staticmethod
    def _validate_secret(value: str) -> str:
        if not isinstance(value, str):
            raise AppError("PTA-KEY-1003", "API key secret must be text.", 400)
        secret = value.strip()
        if len(secret) < 8:
            raise AppError("PTA-KEY-1003", "API key secret is too short.", 400)
        if "\x00" in secret or "\r" in secret or "\n" in secret:
            raise AppError("PTA-KEY-1003", "API key secret contains invalid control characters.", 400)
        return secret

    @staticmethod
    def _safe_metadata(metadata: Any, *, protection: str) -> dict[str, Any]:
        clean = dict(metadata or {})
        for key in list(clean):
            lowered = str(key).lower()
            if any(marker in lowered for marker in ("secret", "token", "password", "api_key", "private_key")):
                clean.pop(key, None)
        clean.update({
            "credential_protection": protection,
            "secret_stored_in_database": False,
            "secret_logged": False,
        })
        return clean

    @staticmethod
    def _public_record(record: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": record["id"],
            "provider_name": record["provider_name"],
            "key_alias": record["key_alias"],
            "storage_ref": _PUBLIC_STORAGE_REF,
            "storage_backend": "secure_credential_store",
            "is_active": bool(record["is_active"]),
            "last_verified_at": record.get("last_verified_at"),
            "created_at": record.get("created_at"),
            "updated_at": record.get("updated_at"),
            "metadata": dict(record.get("metadata_json") or {}),
        }

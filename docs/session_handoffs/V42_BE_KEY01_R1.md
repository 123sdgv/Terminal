# V42-BE-KEY-01-R1 — Windows secure credential store

## Scope

- API key plaintext is not stored in SQLite, ordinary logs, Pending payloads, CTX, Artifact data, or public API responses.
- Production Windows uses CurrentUser DPAPI with UI disabled.
- Test mode uses an explicit process-memory backend and never claims to validate Windows DPAPI.
- Non-Windows production fails closed in this release.
- Existing legacy plaintext references are read only for controlled lazy migration to the secure backend, then the plaintext file is deleted.
- Database schema remains `20260731_0031_v42_memory_recall`; this stage does not create a migration.

## Formal acceptance

- `WINDOWS_DPAPI_PROBE_OK`
- `V42_BE_KEY01_R1_PRECHECK_OK`
- `V42_BE_KEY01_R1_APPLY_OK`
- `V42_BE_KEY01_R1_VERIFY_OK`
- all project test files pass individually; one platform-opposite contract test may be skipped.

## Boundaries

No frontend, WSL source, Sidecar, Notebook content, chat content, Room data, or `ext4.vhdx` is modified.

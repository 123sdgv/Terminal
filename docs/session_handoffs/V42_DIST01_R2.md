# V42-DIST-01-R2 handoff

## Baseline

- Parent baseline: `POST-GUI-FINAL01`
- Parent transaction: `20260802_164714_67bffa9a9cef`
- Parent managed source: `473`
- Parent managed SHA256:
  `7e6ff2b93a566321784d06149ec9fc89f875886266af057a9ba9486f9a1544b1`

## Scope

This stage adds installation, first-run initialization, product doctor,
consistent backup, offline restore, launcher and release packaging operations.
It does not add a database migration and does not modify either WSL repository.

The clean installer never invokes `py -3`. It resolves `python.exe` only when a
new `.venv` must be created, requires Python 3.11 or newer, and uses the project
`.venv\Scripts\python.exe` for installation and every product operation.

## Security properties

- `.env` is created only when absent and is never included in release media.
- Local-session and Notebook secrets are generated with `secrets.token_urlsafe`
  and are not returned in command output.
- Release media excludes `.git`, `.venv`, caches, SQLite runtime files and all
  data content except `data/.gitkeep`.
- Offline installation prefers a bundled wheelhouse with `--no-index`.
- Backup uses SQLite online backup.
- Restore validates package hashes, requires explicit confirmation, refuses a
  live local listener and creates a safety backup before overwrite.
- Release manifests are deterministic and detect missing, changed and unsafe
  paths.
- GUI, TUI, Permission Kernel, Pending Change, Reflection and WSL boundaries are
  unchanged.

## Candidate paths

Additions:

```text
src/private_ai_terminal/distribution/__init__.py
src/private_ai_terminal/distribution/launcher.py
src/private_ai_terminal/distribution/manifest.py
src/private_ai_terminal/distribution/service.py
scripts/build_distribution.py
install_private_ai_terminal.ps1
first_run_private_ai_terminal.ps1
backup_private_ai_terminal.ps1
restore_private_ai_terminal.ps1
launch_private_ai_terminal.ps1
docs/distribution/V42_DIST01_OPERATIONS.md
docs/session_handoffs/V42_DIST01_R1.md
tests/test_v42_dist01.py
```

Minimal updates cover `.env.example`, `pyproject.toml`, legacy Stage 2 wrappers,
README, module registry and project state.

## R2 correction

R1 transaction `20260803_060416_15c9794f1f8d` was not retained and ended as
`rolled_back_after_failure`. Its Windows full verification found that the test
fixture used `sqlite3.Connection` as a context manager and incorrectly assumed
that leaving the context closed the connection. Python commits or rolls back
that context but does not close the connection, so Windows correctly retained
the SQLite WAL file lock and the restore service failed closed with
`PTA-DIST-RESTORE-1004`.

R2 changes only the test fixture to close that connection explicitly before
calling offline restore. It does not retry locked files, delete a live WAL,
weaken the stopped-application requirement, or change the distribution runtime
implementation.

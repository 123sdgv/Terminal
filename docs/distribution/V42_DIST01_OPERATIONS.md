# V42-DIST-01 operations

## Trust boundary

Distribution operations do not create a second authority layer. The backend
continues to own identity, scope manifests, Permission Kernel decisions,
Pending Change, Change Set application, Reflection approval, audit, backup
validation, and database migration.

The Windows wrappers are ASCII-only. They never use `py -3`. A clean
installation may use an explicitly resolved `python.exe` only to create the
project `.venv`; every later operation uses `.venv\Scripts\python.exe`.

## Install and first run

From an extracted release directory, run:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\install_private_ai_terminal.ps1"
```

The installer:

1. creates `.venv` with Python 3.11 or newer when required;
2. installs only from the bundled offline `wheelhouse` when present;
3. creates `.env` from `.env.example` without overwriting an existing file;
4. generates local-session and Notebook secrets without printing them;
5. creates runtime directories;
6. upgrades the SQLite schema through the existing migration runner.

Start the graphical product with:

```powershell
.\launch_private_ai_terminal.ps1
```

The launcher remains loopback-only and uses the sealed GUI launcher.

## Installation doctor

```powershell
.\.venv\Scripts\python.exe -m private_ai_terminal.distribution.launcher --project-root . doctor
```

Doctor reports installation readiness, `.env`, data directory, database,
current migration, project Python, loopback binding, and controlled Runtime
configuration. It does not grant execution or write authority.

## Backup

```powershell
.\backup_private_ai_terminal.ps1
```

The command uses SQLite online backup through `BackupTransferService`, writes a
checksum-protected consistent backup package, and does not copy a live SQLite
file by hand.

## Restore

Preflight only:

```powershell
.\restore_private_ai_terminal.ps1 -PackagePath "D:\path\backup.zip"
```

Apply while the GUI and backend are stopped:

```powershell
.\restore_private_ai_terminal.ps1 -PackagePath "D:\path\backup.zip" -Apply
```

Restore validates package paths and hashes, refuses non-backup packages,
requires explicit current-database confirmation, refuses while the local
listener is active, and creates a safety backup before overwrite.

## Release build

From a verified source checkout:

```powershell
.\.venv\Scripts\python.exe scripts\build_distribution.py --output-dir "D:\release-output"
```

The release builder copies only portable source, excludes `.env`, `.venv`,
SQLite runtime files, caches and version-control metadata, builds a Windows
wheelhouse with the active project interpreter, writes a file manifest, and
creates a deterministic ZIP.

The release package must be validated on a clean Windows account before final
acceptance.

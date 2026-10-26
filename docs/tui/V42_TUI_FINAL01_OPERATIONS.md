# V42 TUI FINAL01 Operations

## Authority and scope

The terminal interface is a direct loopback-only client for the backend-owned CLI and
Orchestrator APIs. It does not read SQLite, launch a shell, contact remote
hosts, follow redirects, use environment proxies, invent a Capability Manifest, or apply workspace changes directly.

The TUI displays these backend facts without turning them into permissions:

- trusted local-session scope;
- doctor and readiness status;
- immutable TUI manifest policy and SHA256;
- approved-only Reflection preflight summary;
- Permission Kernel and Runtime events;
- Change Set and Pending Change state.

## Start order on Windows

Open one PowerShell window for the backend:

```powershell
.\start_backend.ps1 -Mode production
```

Open a second PowerShell window for the terminal interface:

```powershell
.\start_tui.ps1
```

Both wrappers use only the formal project's:

```text
.\.venv\Scripts\python.exe
```

The Python launcher command `py -3` is not used.

## First use

The client automatically requests `/` to establish the signed HttpOnly local
session, then reads `/api/session/context`. The cookie value stays inside the
standard-library cookie jar and is never copied into TUI state or output.

Typical Root flow:

```text
conversations
conversation <conversation-id>
models
model <model-instance-id>
turn <turn-id>
workspace D:\path\to\authorized-workspace
runtime acp_sidecar
doctor --active
readiness
describe
list 200
read relative/path.txt
```

A trusted CLI result remains unavailable to Context Builder until the active
completed task is explicitly bound to the selected Turn and granted:

```text
grant-result
revoke-result
```

Refreshing a completed task preserves an existing granted or revoked state; it
does not silently reset the user's result-context decision. The Room and
Project flows use the current trusted scope and the backend's persisted
workspace binding. A Project action additionally selects:

```text
project <project-id>
```

## Patch review

A patch command accepts a user-selected UTF-8 unified-diff file:

```text
patch relative/path.py D:\review\proposal.diff
```

The Runtime can only propose the patch. The terminal then requires the existing
review and application boundaries:

```text
confirm
change
review <change-file-id>
apply-change
```

`review` explicitly confirms the linked Pending Change selection. `apply-change`
still performs baseline hash validation, snapshotting, atomic write, post-write
hash verification, and rollback through the backend service.

## Recovery

- `doctor` is static and non-authoritative.
- `doctor --active` performs a live protocol probe but does not persist readiness.
- `readiness` persists the activation attestation but does not grant permission.
- `events` refreshes the ordered event stream.
- `watch 5` performs bounded polling.
- `cancel` requests backend-owned cancellation and process-tree cleanup.
- `end` closes the active session.
- `quit`, EOF, and Ctrl+C request session shutdown before exit.
- Unquoted Windows backslashes are preserved; quoted paths remain supported.
- Non-UTF output streams degrade unsupported characters instead of aborting.

When the backend reports a recovery contract, the TUI displays the public
recommended action without exposing credentials, cookies, or protected file
contents.

## Explicit exclusions

The final TUI does not provide:

- arbitrary Shell or command execution;
- direct database access;
- direct WSL process launch;
- direct workspace writes;
- external-host HTTP access;
- automatic Reflection approval;
- automatic result-context grant;
- a graphical desktop/web presentation.

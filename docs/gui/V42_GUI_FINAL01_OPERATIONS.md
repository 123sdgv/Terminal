# V42 GUI FINAL01 Operations

## Start

From the formal project root in Windows PowerShell:

```powershell
.\start_gui.ps1
```

The wrapper is ASCII-only and invokes the formal project interpreter at
`.venv\Scripts\python.exe`. It never uses `py -3`.

Optional arguments:

```powershell
.\start_gui.ps1 --no-browser
.\start_gui.ps1 --port 8010
.\start_gui.ps1 --access-log
```

Only loopback hosts are accepted. The launcher never enables Uvicorn reload.

## Product surfaces

The left navigation retains Chat, Projects, Settings and MCP, and adds
**执行工作台**. `Ctrl+K` opens the command palette.

The command center exposes only structured actions:

- `describe`
- `list_workspace`
- `read_file`
- `propose_patch`
- `long_running`

There is no raw Shell input. Browser code talks only to the local backend
through `web/static/modules/api.js`.

## Trust boundaries

- Loading `/` establishes the signed local session through an HttpOnly Cookie.
- Doctor and readiness are evidence, not permission.
- Workspace confirmation is explicit and still revalidated by the backend.
- Scope and capability manifest values are server-owned.
- Reflection shows approved lesson identifiers and a constraint hash only.
- Patch proposals remain unchanged until task confirmation, file review,
  Pending Change confirmation and hash-verified apply.
- CLI results do not enter model context without an explicit grant.
- The GUI does not read the formal project, WSL repositories or storage layer
  directly.
- The GUI launcher opens no external network endpoint.

## Exit and recovery

Stop the launcher with `Ctrl+C`. The FastAPI lifespan cleanup remains
responsible for Runtime registry shutdown. After a backend restart, the startup
reconciliation service fails stale durable/live records closed and the command
center displays the backend recovery error.

## Packaging

`pyproject.toml` includes both top-level static assets and
`web/static/modules/*.js`, so wheel installations retain the shared API,
terminal controller, state, icon and UI modules.

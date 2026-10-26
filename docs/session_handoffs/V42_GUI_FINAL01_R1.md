# V42-GUI-FINAL-01-R1 Candidate Handoff

## Authority

- Input acceptance milestone: `POST-TUI-FINAL01`
- Source baseline expected after TUI seal:
  - Windows managed files: `466`
  - managed SHA256:
    `9b477421c497efc5132acb367194d8c25226978f24edaad460f0a8d38a2a978e`
- Database migration: none
- WSL source changes: none
- Arbitrary Shell: forbidden

The independent POST-TUI snapshot reassembly remains pending until snapshot
part010 is available. Candidate work was reconstructed from the independently
verified POST-CLI snapshot plus the exact retained TUI R2 transaction payload.

## Candidate scope

The existing formal static frontend is promoted into the graphical local command
center. It retains chat, project, provider, memory, notebook, bridge, MCP,
Canvas and backup surfaces and adds:

- polished adaptive product shell;
- command palette and theme selection;
- CLI Doctor and readiness status cards;
- workspace and runtime binding;
- structured actions and ordered event console;
- session and task history;
- backend-owned scope manifest display;
- approved-only Reflection summary;
- Change Set selection, confirmation, rejection and apply;
- explicit CLI result-context grant/revoke;
- production-safe loopback GUI launcher.

## Files

Expected additions:

```text
src/private_ai_terminal/gui/__init__.py
src/private_ai_terminal/gui/launcher.py
src/private_ai_terminal/web/static/modules/terminal.js
start_gui.ps1
docs/gui/V42_GUI_FINAL01_OPERATIONS.md
docs/session_handoffs/V42_GUI_FINAL01_R1.md
tests/test_v42_gui_final01.py
```

Expected modifications:

```text
README.md
frontend/README.md
pyproject.toml
src/private_ai_terminal/web/static/index.html
src/private_ai_terminal/web/static/styles.css
src/private_ai_terminal/web/static/app.js
src/private_ai_terminal/web/static/modules/api.js
src/private_ai_terminal/web/static/modules/state.js
docs/module_registry.md
docs/project_state.md
```

## Authority boundary

The GUI is a presentation client. It does not own identity, scope, permission,
Reflection approval, readiness, Runtime, Pending Change, audit or formal file
write decisions. All network calls remain relative loopback API calls through
the shared frontend API module.

# V42-TUI-FINAL-01-R2 Handoff

## Input authority

- Acceptance milestone: `POST-CLI-E2E01`
- Inherited source baseline: `POST-CLI-FINAL01`
- Retained source transaction: `20260802_115551_ff2836ec19e5`
- Windows managed source before this candidate: `454`
- Managed SHA256 before this candidate:
  `92c372dbeacc3aecbff6277f4d71f6dde14c7e9af3e7259698e09b1fe1c8b639`

## Candidate scope

Adds a standard-library terminal client with:

- loopback-only direct HTTP, redirect rejection, and trusted local-session bootstrap;
- Root / Room / Project scope display;
- backend-owned TUI manifest display and enforcement expectation;
- doctor and readiness controls;
- conversation, model, Turn, workspace, project, session, and task selection;
- structured `describe`, `list_workspace`, `read_file`, `propose_patch`, and
  `long_running` actions;
- ordered event transcript, bounded watch, cancellation, and safe exit;
- Change Set review, rejection, Pending Change confirmation, and application;
- approved-only Reflection preflight summary without lesson content forwarding;
- Windows-path parsing, narrow-console, and non-UTF output degradation;
- explicit trusted CLI result-context grant and revoke without Cookie or result leakage;
- public recovery rendering with local secret redaction.

No database migration and no WSL source change are introduced.

## Compatibility correction

The sealed Fake Runtime emitted a `diff --git` metadata line even though the
formal single-file application parser intentionally rejects all metadata before
its `---` / `+++` headers. The TUI integration test exposed that a Fake Runtime
patch could be proposed and reviewed but not applied. R2 retains that
unsupported metadata line. The patch content, permission decision, Change Set,
Pending Change, hash verification, snapshot, and rollback boundaries are
unchanged.

The TUI's real result-context test also exposed an existing orchestrator sync
defect: refreshing a completed task reset an already `granted` or `revoked`
result to `available`. R2 preserves those explicit terminal states while the
underlying trusted result remains valid. This is a state-consistency correction,
not a new permission or automatic grant.


## R1 retirement and R2 correction

R1 was installed only inside the formal transaction and failed its first Windows
full Verify in `tests/test_v42_tui_final01.py`. The test fixture used
`Path.write_text("...\n")`; Windows translated the fixture bytes to CRLF while
the stored unified diff intentionally described LF bytes. The backend correctly
failed closed with `PTA-CLI-CHANGE-CONFLICT-1001`, and the transaction restored
the exact `POST-CLI-FINAL01` source fingerprint.

R2 changes only that test fixture to `write_bytes(...)` and byte-exact assertions.
It does not relax raw-byte hash revalidation, normalize formal workspace files,
or change TUI, backend, permission, Pending Change, database, or WSL behavior.

## Safety declaration

- no `py -3`;
- `start_tui.ps1` uses `.venv\Scripts\python.exe` and an ASCII-only wrapper;
- no arbitrary Shell mode;
- no `subprocess` use in the TUI package;
- no direct SQLite or repository imports in the TUI package;
- HTTP base URLs must resolve exclusively to loopback addresses; environment proxies and redirects are disabled;
- cookies are held only by the standard-library cookie jar;
- Runtime, manifest, Reflection, readiness, and doctor records never become
  authority grants;
- formal changes remain backend-owned Change Set / Pending Change operations.

## Required formal gate

The candidate must still pass Windows format/static/compile/full pytest,
specialty smoke, real rollback to POST-CLI-FINAL01, retained reinstall, and a
new three-layer `POST-TUI-FINAL01` seal before it becomes authoritative.

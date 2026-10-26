# V42-BE-MEM-01-R2

- Purpose: repair nondeterministic message ordering when multiple messages share the same timestamp on Windows.
- Root cause: `ORDER BY created_at, id` used random UUID text as a tie-breaker, so model-switch summary selection could observe a later user message before the source Core AI reply.
- Fix: message lists use SQLite insertion order (`rowid`) only as the tie-breaker for equal timestamps.
- Regression: adds a forced same-timestamp/UUID-reordering test and retains the original M24 model-switch tests.
- Database version remains `20260731_0031_v42_memory_recall`; no schema migration.
- Frontend and production Sidecar are unchanged.

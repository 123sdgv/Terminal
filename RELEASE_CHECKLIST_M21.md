# M21 Release Checklist

- [x] M20 backup-package command exists and creates SQLite plus manifest packages.
- [x] M20 export-package command creates redacted data export packages.
- [x] M20 migration-drill command performs backup, restore, export, and empty-instance import drills.
- [x] M21 E2E covers Space, core model, chat, edit, branch, context record, memory candidate, pending change, log, backup restore.
- [x] M21 overreach tests cover external model, compression_worker, Object-scope IDOR, public memory, private Notebook, raw-output export isolation, zip-slip, timeout, illegal JSON, and source-loss downgrade.
- [x] README documents final local commands.

known limitations: room business apps are not expanded here; cloud sync, MCP, Skill, PWA, and autonomous Agent work are out of scope for this local release baseline.

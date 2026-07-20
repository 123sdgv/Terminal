# M21 Final Release Report

## 已完成

M00-M16 and M20-M21 local kernel closure are complete for the local baseline. The latest migration is `20260626_0015_m20_backup_import_export`. The system has explicit core identity binding, Space/Conversation/Message Version/Branch persistence, audit and pending-change gates, Context Builder records, Space/Object memory, public core memory boundaries, private Notebooks, Reference Bridge, room external model isolation, compression worker downgrade rules, backup/export/import/restore commands, and final integration/security tests.

## 部分完成

Terminal Shell is a minimum local shell and Context Badge viewer, not the final polished user experience. Room apps such as Creative Desk, HTML workshop, and personal planning agent can be built later on top of the kernel. Vector retrieval remains conservative when ready vectors are unavailable.

## 未完成

Cloud sync, multi-device conflict merge, MCP room, Skill room, PWA/mobile packaging, complex room business flows, and autonomous Agent expansion are intentionally not implemented in this release line.

## 未测试

Real third-party provider outages, real external API billing/rate-limit behavior, non-Windows clean-machine installation, and large production-size data directories require later manual validation. Local fake-provider, timeout, invalid JSON, zip-slip, restore, import, and privilege-boundary tests are automated.

## 二十二条底层铁律 evidence

1. Core AI identity is explicit: tested by core identity switch and name-spoofing rejection.
2. Upstream model names do not grant identity: tested with Claude/Grok-named non-core models.
3. External models do not read public core memory: tested through Context Builder denial.
4. External models do not read any private Notebook: tested through Context Builder denial.
5. Compression workers are not core AI: tested through capability calculation and denied sources.
6. Compression workers do not decide final facts: tested by downgrade/service-only path.
7. Formal writes go through Pending Change: tested by pending-change proposal path.
8. Message edits preserve versions: tested by restored message version count.
9. Regeneration preserves branches: tested by restored branch count.
10. Context is built by Context Builder: tested by immutable context record presence.
11. Context records survive backup restore: tested by restored context_build_records.
12. Reference/bridge style access remains authorization-scoped through existing M14 tests.
13. Raw external output is quarantined: tested by raw export exclusion and core context absence.
14. must_not_export_raw content is excluded from data exports.
15. API keys are not included in redacted exports.
16. zip-slip and malicious package paths are rejected.
17. Restore over current database requires explicit overwrite.
18. Failed restore uses rollback policy.
19. Local migration drill records real backup, restore, export, and empty import evidence.
20. UI/API cannot be trusted for authorization: tested by forged object_id overreach rejection.
21. Provider failure paths are degraded: tested by timeout, invalid JSON, and missing source downgrade.
22. Final report separates 已完成, 部分完成, 未完成, 未测试 without claiming untested features are complete.

## Evidence commands

```powershell
python scripts\db_manage.py status --data-dir D:\Terminal\data
python scripts\db_manage.py migration-drill --data-dir D:\Terminal\data --drill-dir D:\Terminal\data\restore_drills
python -m pytest tests\test_m20_backup_import_export.py -q
python -m pytest tests\test_m21_final_integration_security.py -q
python -m pytest -q
python -m compileall -q src tests scripts
python -m unittest discover -s tests -p "test_*.py"
```

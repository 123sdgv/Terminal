# v4 rollback to stable step3

This patch restores the stable step3 backend adapter state after the full-connect patch caused UI behavioral regressions.

It restores:
- backend_adapter_v3.js
- v4_frontend_backend_adapter.html referencing backend_adapter_v3.js
- conversation list/view backend fixes
- original project workspace backend files

It does not modify database data.

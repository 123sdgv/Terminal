# Frontend boundary

The formal graphical interface is served from
`src/private_ai_terminal/web/static/` by the loopback FastAPI application.

This directory remains reserved for a future compiled frontend only. It is not a
second runtime entry and must not bypass the shared `modules/api.js` network
boundary.

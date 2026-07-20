# v4 Project Flicker Fix

This patch only updates `backend_adapter_v3.js`.

It fixes the visual flicker when opening a project page by temporarily hiding the project tab/content area while the legacy delayed tab-repair code settles. It does not change backend APIs, project data, Canvas, upload behavior, settings, or provider UI.

# Private AI Terminal clean restore package

This package restores the original backend/kernel project snapshot from the clean handoff zip.

Contents:

- `private-ai-terminal-current/` — clean original project folder, without the newly generated React frontend folder.
- No `.env` secrets are included. Keep your local `.env` separately if you need it.

Suggested Windows restore steps:

```powershell
cd D:\Terminal
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
Rename-Item .\project .\project-bad-frontend-$stamp
New-Item -ItemType Directory .\project | Out-Null
Copy-Item -Recurse .\private-ai-terminal-current .\project\private-ai-terminal-current
```

Or simpler: extract `private-ai-terminal-current` to a safe folder and use it as the clean project root.

Do not delete your old folder until you confirm the clean project runs.

# Windows launch

The historical Stage 2 names now delegate to the final V42 distribution
wrappers.

Install or initialize:

```powershell
.\install_private_ai_terminal.ps1
```

Launch the graphical product:

```powershell
.\launch_private_ai_terminal.ps1
```

The compatibility batch files `setup_stage2_windows.bat` and
`start_stage2_windows.bat` call those PowerShell wrappers. No supported script
uses `py -3`.

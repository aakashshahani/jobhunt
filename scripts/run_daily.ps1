# Daily runner for the sourcing engine (Windows).
# Register with Task Scheduler to run every morning:
#
#   schtasks /Create /SC DAILY /ST 08:00 /TN "JobHunt" ^
#     /TR "powershell -NoProfile -ExecutionPolicy Bypass -File C:\Users\aakas\OneDrive\Desktop\job-hunt\scripts\run_daily.ps1"
#
# Then work through output/report.md with Claude through the jobhunt MCP server
# (search_jobs -> record_fit -> keyword_gap -> build_resume).

# not "Stop": PowerShell 5.1 turns every line a native program writes to stderr (each
# logging warning) into an error, which would kill the run at the first warning
$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$log = Join-Path $root "data\run.log"
$py = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) { $py = "python" }   # fallback
$env:PYTHONIOENCODING = "utf-8"
"`n===== $(Get-Date -Format s) =====" | Out-File -Append -Encoding utf8 $log
# cmd does the redirect, so stderr goes to the log as plain text
& cmd /c "`"`"$py`" run.py >> `"$log`" 2>&1`""
$code = $LASTEXITCODE
"exit code $code" | Out-File -Append -Encoding utf8 $log
exit $code

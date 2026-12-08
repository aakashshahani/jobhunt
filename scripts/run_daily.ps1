# Daily runner for the sourcing engine (Windows).
# Register with Task Scheduler to run every morning:
#
#   schtasks /Create /SC DAILY /ST 08:00 /TN "JobHunt" ^
#     /TR "powershell -NoProfile -ExecutionPolicy Bypass -File C:\Users\aakas\OneDrive\Desktop\job-hunt\scripts\run_daily.ps1"
#
# Then `python -m jobhunt.prepare --top 10` (or schedule it too) to tailor
# resumes + draft outreach for the morning's best new jobs.

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$log = Join-Path $root "data\run.log"
$py = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) { $py = "python" }   # fallback
"`n===== $(Get-Date -Format s) =====" | Out-File -Append -Encoding utf8 $log
& $py run.py 2>&1 | Out-File -Append -Encoding utf8 $log

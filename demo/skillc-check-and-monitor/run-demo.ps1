# Start the skillc check-and-monitor demo on this machine and open it in the browser.
# Uses the repository's .venv Python if there is one, else "python" on PATH.
# Extra arguments go to app.py, for example: .\run-demo.ps1 --port 8772
$py = Join-Path $PSScriptRoot '..\..\.venv\Scripts\python.exe'
if (-not (Test-Path $py)) { $py = 'python' }
& $py (Join-Path $PSScriptRoot 'app.py') @args
exit $LASTEXITCODE

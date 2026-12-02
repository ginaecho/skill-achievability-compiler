@echo off
rem Start the skillc check-and-monitor demo on this machine and open it in the browser.
rem Uses the repository's .venv Python if there is one, else "python" on PATH.
rem Extra arguments go to app.py, for example: run-demo.cmd --port 8772
setlocal
set "HERE=%~dp0"
set "PY=%HERE%..\..\.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" "%HERE%app.py" %*
endlocal

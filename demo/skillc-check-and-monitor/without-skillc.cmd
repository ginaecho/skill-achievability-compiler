@echo off
rem Run the case WITHOUT skillc in this terminal: python live_cli.py without-skillc [arguments].
rem Examples: without-skillc --case skill-creator   without-skillc --recorded
rem It does not allow model calls by itself: set SKILLC_ALLOW_MODEL_CALLS=1 in this terminal first.
setlocal
set "HERE=%~dp0"
set "PY=%HERE%..\..\.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" "%HERE%live_cli.py" without-skillc %*
endlocal & exit /b %errorlevel%

@echo off
rem Run the case WITH skillc in this terminal: python live_cli.py with-skillc [arguments].
rem Examples: with-skillc --case skill-creator      with-skillc --recorded
rem           with-skillc compact                   with-skillc check <pack file>
rem It does not allow model calls by itself: set SKILLC_ALLOW_MODEL_CALLS=1 in this terminal first.
setlocal
set "HERE=%~dp0"
set "PY=%HERE%..\..\.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" "%HERE%live_cli.py" with-skillc %*
endlocal & exit /b %errorlevel%

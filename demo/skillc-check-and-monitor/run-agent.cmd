@echo off
rem Run the agent on the case in this terminal: python live_cli.py run-agent [arguments].
rem The agent (claude-opus-5.5) gets the skill and the request and does the task in the container.
rem Examples: run-agent --model claude-opus-5.5 --case command-development
rem           run-agent --case skill-creator --recorded      run-agent --show-prompt --recorded
rem It does not allow model calls by itself: set SKILLC_ALLOW_MODEL_CALLS=1 in this terminal first.
setlocal
set "HERE=%~dp0"
set "PY=%HERE%..\..\.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" "%HERE%live_cli.py" run-agent %*
endlocal & exit /b %errorlevel%

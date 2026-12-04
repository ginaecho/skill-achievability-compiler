@echo off
rem Open the two terminal windows of the Live run tab ("With skillc" and "Without skillc")
rem against a demo server that is already running on this machine. Starts no run and calls
rem no model: the windows only follow the server's next (or current) run.
rem Usage: run-live-terminals.cmd [port]     (default port 8771)
setlocal
set "HERE=%~dp0"
set "PORT=%~1"
if "%PORT%"=="" set "PORT=8771"
echo %PORT%| findstr /r "^[0-9][0-9]*$" >nul || (echo The port must be a number. & exit /b 2)
set "PY=%HERE%..\..\.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
set "VIEW=%HERE%live_terminal.py"
where wt >nul 2>nul
if %errorlevel%==0 (
  wt -w new --maximized new-tab --title "With skillc" --suppressApplicationTitle "%PY%" "%VIEW%" --lane skillc --port %PORT% ; split-pane -V --title "Without skillc" --suppressApplicationTitle "%PY%" "%VIEW%" --lane alone --port %PORT%
) else (
  start "With skillc" "%PY%" "%VIEW%" --lane skillc --port %PORT% --place left
  start "Without skillc" "%PY%" "%VIEW%" --lane alone --port %PORT% --place right
)
endlocal

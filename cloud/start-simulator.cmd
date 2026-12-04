@echo off
setlocal
rem Reuse the same Python environment as the independent Windows services.
set "APP_PY=%LOCALAPPDATA%\FactoryMonitorRuntime\venv\Scripts\python.exe"
if not exist "%APP_PY%" set "APP_PY=python"
if /i "%~1"=="--stop" (
  "%APP_PY%" "%~dp0simulator.py" --stop
  exit /b
)
"%APP_PY%" "%~dp0start_windows.py"
if errorlevel 1 (
  pause
  exit /b 1
)
start "" "http://127.0.0.1:8080/"
"%APP_PY%" "%~dp0simulator.py" %*
if errorlevel 1 pause

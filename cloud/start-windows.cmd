@echo off
setlocal
rem Prefer the dependency environment created for this project on this PC.
set "APP_PY=%LOCALAPPDATA%\FactoryMonitorRuntime\venv\Scripts\python.exe"
if not exist "%APP_PY%" set "APP_PY=python"
"%APP_PY%" "%~dp0start_windows.py"
if errorlevel 1 (
  pause
  exit /b 1
)
start "" "http://127.0.0.1:8080/"

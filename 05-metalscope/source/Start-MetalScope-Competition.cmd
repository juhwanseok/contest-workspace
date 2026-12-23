@echo off
set "APP_ROOT=%~dp0"
if not exist "%APP_ROOT%.venv-stress\Scripts\pythonw.exe" (
  echo Create the Python environment using README.md first.
  pause
  exit /b 1
)
start "" "%APP_ROOT%.venv-stress\Scripts\pythonw.exe" "%APP_ROOT%metal_stress\desktop\app.py" --selective-recheck --factory

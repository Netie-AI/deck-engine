@echo off
setlocal
set "HERE=%~dp0"
set "ROOT=%HERE%..\..\..\"
set "PY=%ROOT%.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=D:\Projects\deck-engine\.venv\Scripts\python.exe"
if not exist "%PY%" (
  echo Python for deck-engine was not found. Use the repo venv.
  exit /b 1
)
"%PY%" -m deck_engine.studio.dsh_plugin.install install
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" exit /b %RC%
echo.
echo Installed. Quit DeepSeek Harness and open it again.
echo Company content still uses the intranet model. Web search stays off on that lane.
exit /b 0

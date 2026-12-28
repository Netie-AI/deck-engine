@echo off
setlocal EnableExtensions
cd /d "%~dp0"
set "HERE=%~dp0"
for %%I in ("%HERE%..\..\..\") do set "ROOT=%%~fI"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
set "PYTHONPATH=%ROOT%"

if defined NETIEDECK_EXE if exist "%NETIEDECK_EXE%" goto :exe
if exist "%HERE%NetieDeck.exe" (
  set "NETIEDECK_EXE=%HERE%NetieDeck.exe"
  goto :exe
)
goto :py

:exe
"%NETIEDECK_EXE%" --dsh-install %*
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" exit /b %RC%
echo.
echo Installed. Quit DeepSeek Harness and open it again.
echo Company content still uses the intranet model. Web search stays off on that lane.
exit /b 0

:py
set "PY="
if exist "%ROOT%\.venv\Scripts\python.exe" set "PY=%ROOT%\.venv\Scripts\python.exe"
if not defined PY if exist "%ROOT%\..\deck-engine\.venv\Scripts\python.exe" (
  for %%I in ("%ROOT%\..\deck-engine\.venv\Scripts\python.exe") do set "PY=%%~fI"
)
if not defined PY set "PY=python"
cd /d "%ROOT%"
"%PY%" -c "import deck_engine.studio.dsh_plugin.mcp"
if errorlevel 1 (
  echo This Python cannot import deck_engine. Use the .venv of the main checkout.
  echo Tried: %PY%
  echo Root: %ROOT%
  exit /b 1
)
"%PY%" -m deck_engine.studio.dsh_plugin.install install %*
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" exit /b %RC%
echo.
echo Installed. Quit DeepSeek Harness and open it again.
echo Company content still uses the intranet model. Web search stays off on that lane.
exit /b 0

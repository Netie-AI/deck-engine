@echo off
setlocal EnableExtensions
cd /d "%~dp0"
set "HERE=%~dp0"
for %%I in ("%HERE%..\..\..\") do set "ROOT=%%~fI"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
set "PYTHONPATH=%ROOT%"

if defined NETIEDECK_EXE if exist "%NETIEDECK_EXE%" goto :exe
if exist "%HERE%DeckStudio.exe" (
  set "NETIEDECK_EXE=%HERE%DeckStudio.exe"
  goto :exe
)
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
cd /d "%ROOT%"
set "PY="
set "PROBE=import pypdfium2, pptx, fastapi; from deck_engine.studio.work import desk; from deck_engine.studio.dsh_plugin import mcp; mcp.handle({'jsonrpc':'2.0','id':1,'method':'initialize','params':{}})"
if defined DECK_ENGINE_PYTHON (
  "%DECK_ENGINE_PYTHON%" -c "%PROBE%"
  if not errorlevel 1 set "PY=%DECK_ENGINE_PYTHON%"
)
if not defined PY if exist "%ROOT%\.venv\Scripts\python.exe" (
  "%ROOT%\.venv\Scripts\python.exe" -c "%PROBE%"
  if not errorlevel 1 set "PY=%ROOT%\.venv\Scripts\python.exe"
)
if not defined PY if exist "%ROOT%\..\deck-engine\.venv\Scripts\python.exe" (
  for %%I in ("%ROOT%\..\deck-engine\.venv\Scripts\python.exe") do set "CAND=%%~fI"
  "%CAND%" -c "%PROBE%"
  if not errorlevel 1 set "PY=%CAND%"
)
if not defined PY (
  python -c "%PROBE%"
  if not errorlevel 1 set "PY=python"
)
if not defined PY (
  echo This Python cannot run deck_build. Need pypdfium2, python-pptx and fastapi.
  echo Use the .venv of the main checkout or set DECK_ENGINE_PYTHON.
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

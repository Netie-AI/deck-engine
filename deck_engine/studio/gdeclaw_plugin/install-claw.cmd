@echo off
setlocal
set "PY=%ProgramFiles%\GDEClaw\python.exe"
if not exist "%PY%" set "PY=%ProgramFiles%\GDEClaw\python.exe"
if not exist "%PY%" (
  echo GDE Claw is not installed. Install GDE Claw, then double-click this again.
  exit /b 1
)
"%PY%" "%~dp0install_claw.py"
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" exit /b %RC%
echo.
echo Installed. Quit GDE Claw and open it again, then press Deck.
echo The company model still needs VPN the first time. Run the probe after that.
exit /b 0

@echo off
rem Deck Studio: starts the local app and opens it in the browser.
rem Put one key in %USERPROFILE%\.deck-studio\.env: ASCEND_API_KEY (intranet Ascend Model Plaza, for company content), DEEPSEEK_API_KEY or OPENVAULT_KEY. See docs\QUICKSTART-zh.md.
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo First run: creating .venv and installing requirements. This takes a few minutes.
  py -3.13 -m venv .venv || goto :err
  .venv\Scripts\python.exe -m pip install -r requirements.txt || goto :err
)
.venv\Scripts\python.exe -m deck_engine studio --open %*
goto :eof
:err
echo.
echo Setup failed. Install Python 3.13 from python.org, then run this file again.
pause

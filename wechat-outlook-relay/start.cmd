@echo off
chcp 65001 >nul
setlocal
set "PYTHONUTF8=1"
cd /d "%~dp0"
if not exist "settings.json" (
  echo Copy settings.example.json to settings.json and set sender and recipient.
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  py -3.13 -m venv ".venv" || goto :failed
)
".venv\Scripts\python.exe" -c "import qrcode, win32com.client, win32crypt" >nul 2>nul
if errorlevel 1 (
  ".venv\Scripts\python.exe" -m pip --isolated install --index-url https://pypi.org/simple --disable-pip-version-check --only-binary=:all: -r requirements-windows.txt || goto :failed
)
".venv\Scripts\python.exe" -I -u relay.py %*
if errorlevel 1 goto :failed
pause
exit /b 0
:failed
echo Relay stopped. Review the message above.
pause
exit /b 1

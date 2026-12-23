@echo off
setlocal
rem ============================================================
rem  WorkSafeCenter - client installer launcher (double-click).
rem  Runs install_client.ps1 with ExecutionPolicy Bypass.
rem  PowerShell 5.1 is built into Windows 10/11 - nothing to
rem  install separately. The installer creates a desktop
rem  shortcut and a notification task; it needs the server URL.
rem ============================================================
cd /d "%~dp0"
set "SERVER_URL=%~1"
if "%SERVER_URL%"=="" set /p SERVER_URL=Enter server URL, e.g. http://192.168.1.10:
if "%SERVER_URL%"=="" (
    echo No server URL entered - installation cancelled.
    echo Usage: install_client.cmd [URL]   or double-click and type the URL.
    pause
    exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_client.ps1" -ServerUrl "%SERVER_URL%"
echo.
pause
endlocal
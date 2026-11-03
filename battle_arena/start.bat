@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
title Battle Arena Launcher
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\start_web.ps1" %*
set "EXIT_CODE=%ERRORLEVEL%"
if not "%EXIT_CODE%"=="0" (
  echo.
  echo Startup failed. See the messages above.
  pause
)
exit /b %EXIT_CODE%

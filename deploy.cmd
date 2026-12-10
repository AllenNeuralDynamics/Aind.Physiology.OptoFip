@echo off
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\deploy.ps1"
set "code=%errorlevel%"
if not "%code%"=="0" (
    echo.
    echo Failed with exit code %code%. See the messages above.
    pause
)
exit /b %code%

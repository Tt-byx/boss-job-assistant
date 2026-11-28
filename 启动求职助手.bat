@echo off
chcp 65001 >nul
title BOSS Job Assistant
cd /d "%~dp0"

echo ==================================================
echo   BOSS Job Assistant
echo   Web UI : http://127.0.0.1:8765
echo   Close this window to stop the service.
echo ==================================================
echo.

python web\app.py --port 8765 --open
set EXITCODE=%errorlevel%

echo.
if not "%EXITCODE%"=="0" goto failed
echo   Service stopped.
goto end

:failed
echo   [ERROR] python exited with code %EXITCODE%
echo.
echo   Run it manually to see the real error:
echo     cd /d "%CD%"
echo     python web\app.py --port 8765
echo.

:end
echo.
echo   Press any key to close this window.
pause >nul
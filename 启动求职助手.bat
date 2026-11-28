@echo off
chcp 65001 >nul
title BOSS 求职助手
cd /d "%~dp0"

echo ================================================
echo   BOSS 求职助手
echo   - 启动后会自动打开浏览器 http://127.0.0.1:8765
echo   - 关闭这个窗口 = 停止服务
echo ================================================
echo.

python web\app.py --port 8765 --open

echo.
echo 服务已停止。按任意键关闭窗口。
pause >nul
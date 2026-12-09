@echo off
chcp 65001 >nul
cd /d "%~dp0"
title GEO 工作台

rem 用到 PATH 里的 python；没有就用 py 启动器
set "PYEXE=python"
where python >nul 2>nul || set "PYEXE=py -3"

echo.
echo   GEO 工作台正在启动，浏览器会自动打开 http://127.0.0.1:8765/
echo   关闭这个窗口即停止服务。
echo.

%PYEXE% -m geo serve --port 8765 --open

echo.
echo   服务已停止。按任意键关闭窗口。
pause >nul
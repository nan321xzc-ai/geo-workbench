@echo off
chcp 65001 >nul
cd /d "%~dp0"
title GEO 工作台（演示模式）

set "PYEXE=python"
where python >nul 2>nul || set "PYEXE=py -3"

echo.
echo   GEO 工作台正在以演示模式启动：同一局域网的同事也能打开。
echo   下面会打印两个密码：
echo     管理密码 —— 只给自己，完整权限
echo     访客密码 —— 发给同事，只能看，按钮不会执行，Key 也看不到
echo   演示结束直接关掉这个窗口，服务和密码就都失效了。
echo.

%PYEXE% -m geo serve --port 8765 --host 0.0.0.0 --guest-password auto --open

echo.
echo   服务已停止。按任意键关闭窗口。
pause >nul
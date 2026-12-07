@echo off
chcp 65001 >nul
cd /d "%~dp0"

rem 以管理员权限重新启动（游戏是管理员进程时必需）
echo 正在请求管理员权限...
powershell -Command "Start-Process cmd -ArgumentList '/c cd /d \"%~dp0\" && 启动.bat' -Verb RunAs"

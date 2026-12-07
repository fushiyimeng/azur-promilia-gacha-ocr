@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ============================================
echo   蓝色星原抽卡记录采集工具
echo ============================================
echo.

rem 检查 Python
python --version >nul 2>&1
if errorlevel 1 (
    echo [错误] 没有找到 Python，请先安装 Python 3.10+
    echo 下载地址: https://www.python.org/downloads/
    pause
    exit /b 1
)

rem 安装依赖（已装过会很快跳过）
echo 检查依赖...
python -m pip install -r requirements.txt -q
if errorlevel 1 (
    echo [警告] 依赖安装可能失败，继续尝试运行...
)

echo.
echo 请先把游戏的「历史记录」页面打开并置于最前
echo.
pause

python main.py

echo.
echo 运行结束，结果在 by_pool 目录
pause

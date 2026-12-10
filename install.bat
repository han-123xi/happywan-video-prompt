@echo off
chcp 65001 >nul
python "%~dp0install.py" %*
if %errorlevel% neq 0 (
    echo.
    echo [ERROR] 安装失败。请确认已安装 Python 3.9+ 并已加入 PATH。
    pause
    exit /b 1
)
echo.
echo 安装完成。按任意键关闭。
pause

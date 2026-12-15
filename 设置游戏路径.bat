@echo off
chcp 65001 >nul
cd /d "%~dp0"
if exist "%~dp0runtime\python\python.exe" (
    "%~dp0runtime\python\python.exe" "%~dp0设置游戏路径.py" %*
    if errorlevel 1 pause
    exit /b
)
py -3 "%~dp0设置游戏路径.py" %*
if errorlevel 9009 (
    python "%~dp0设置游戏路径.py" %*
)
if errorlevel 1 pause

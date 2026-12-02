@echo off
chcp 936 >nul
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\pythonw.exe" goto noenv
".venv\Scripts\python.exe" -c "import ok" >nul 2>nul
if errorlevel 1 goto nodeps

start "" ".venv\Scripts\pythonw.exe" "main.py"
exit /b 0

:noenv
echo [错误] 还没有安装运行环境。
echo 请先双击「安装.cmd」，或按 README 的安装步骤操作。
pause
exit /b 1

:nodeps
echo [错误] 虚拟环境里缺少依赖（import ok 失败）。
echo 请先双击「安装.cmd」重新安装依赖。
pause
exit /b 1

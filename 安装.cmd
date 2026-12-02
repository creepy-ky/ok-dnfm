@echo off
chcp 936 >nul
setlocal
cd /d "%~dp0"
echo [ok-dnfm] 正在准备运行环境...

where py >nul 2>nul
if errorlevel 1 goto nopy
py -3.12 -V >nul 2>nul
if errorlevel 1 goto nopy312

if not exist ".venv\Scripts\python.exe" (
  echo [ok-dnfm] 创建虚拟环境 .venv ...
  py -3.12 -m venv .venv
  if errorlevel 1 goto failed
)

echo [ok-dnfm] 升级 pip ...
".venv\Scripts\python.exe" -m pip install --index-url https://pypi.org/simple/ --upgrade pip

echo [ok-dnfm] 安装依赖（首次可能需要几分钟）...
".venv\Scripts\python.exe" -m pip install --index-url https://pypi.org/simple/ --no-deps --upgrade -r requirements.txt
if errorlevel 1 goto failed

".venv\Scripts\python.exe" -c "import ok, cv2, numpy, PySide6; print('[ok-dnfm] 依赖检查通过')"
if errorlevel 1 goto failed

echo.
echo [ok-dnfm] 安装完成，现在可以双击「启动.cmd」了。
pause
exit /b 0

:nopy
echo [错误] 没有找到 py 启动器，请先安装 Python 3.12（安装时勾选 py launcher）。
pause
exit /b 1

:nopy312
echo [错误] 没有找到 Python 3.12，请先安装 3.12 版本。
pause
exit /b 1

:failed
echo [错误] 安装失败，请把上面的报错发给我。
pause
exit /b 1

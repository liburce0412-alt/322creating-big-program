@echo off
setlocal
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
title CampusAI 自动活动时间线
if defined VIRTUAL_ENV (
    set "CAMPUS_PY=%VIRTUAL_ENV%\Scripts\python.exe"
) else (
    set "CAMPUS_PY=%~dp0.venv\Scripts\python.exe"
)
if not exist "%CAMPUS_PY%" (
    where py >nul 2>nul
    if errorlevel 1 (
        python -m venv "%~dp0.venv"
    ) else (
        py -3.13 -V >nul 2>nul
        if errorlevel 1 (py -3 -m venv "%~dp0.venv") else (py -3.13 -m venv "%~dp0.venv")
    )
    if errorlevel 1 goto failed
    set "CAMPUS_PY=%~dp0.venv\Scripts\python.exe"
)
"%CAMPUS_PY%" -c "import sys; sys.exit(sys.version_info < (3,10))"
if errorlevel 1 (
    echo 请使用 Python 3.10 或更新版本，推荐 3.13。
    goto failed
)
"%CAMPUS_PY%" -c "import flask,jwt,requests" >nul 2>nul
if errorlevel 1 (
    echo 正在为校园达人安装后端依赖...
    "%CAMPUS_PY%" -m pip --disable-pip-version-check install -r "%~dp0backend\requirements.txt"
    if errorlevel 1 goto failed
)
if not defined CAMPUS_PORT set CAMPUS_PORT=5000
echo Windows 客户端服务地址 http://127.0.0.1:%CAMPUS_PORT%
echo 手机客户端请填写这台电脑的局域网地址和端口 %CAMPUS_PORT%。
"%CAMPUS_PY%" -X utf8 -B "%~dp0backend\app.py"
exit /b %errorlevel%
:failed
echo 校园达人启动失败。请检查上面的 Python 或依赖安装错误。
pause
exit /b 1

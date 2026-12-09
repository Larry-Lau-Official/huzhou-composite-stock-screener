@echo off
cd /d "%~dp0"
title 胡诌复合选股
echo.
echo 胡诌复合选股
echo 浏览器将打开 http://127.0.0.1:8765/
echo 关闭本窗口即停止服务。
echo.
if not exist ".venv\Scripts\python.exe" (
  echo 正在准备本项目的运行环境，首次需要几分钟...
  where python >nul 2>&1
  if errorlevel 1 (
    py -3 -m venv .venv
  ) else (
    python -m venv .venv
  )
)
if not exist ".venv\Scripts\python.exe" (
  echo 创建运行环境失败。请先安装 Python 3.10 或更高版本。
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -c "import baostock,openpyxl" >nul 2>&1
if errorlevel 1 (
  echo 正在安装依赖...
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
)
".venv\Scripts\python.exe" -c "import baostock,openpyxl" >nul 2>&1
if errorlevel 1 (
  echo 依赖安装失败。请检查网络后重新双击本脚本。
  pause
  exit /b 1
)
".venv\Scripts\python.exe" app.py
if errorlevel 1 (
  echo.
  echo 启动失败。
  pause
)

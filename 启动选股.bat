@echo off
chcp 65001 >nul
cd /d "%~dp0"
title 胡诌复合选股
echo.
echo 胡诌复合选股
echo 浏览器将打开 http://127.0.0.1:8765/
echo 关闭本窗口即停止服务。
echo.
where python >nul 2>&1
if %errorlevel%==0 (
  python app.py
) else (
  py -3 app.py
)
if errorlevel 1 (
  echo.
  echo 启动失败。请先在这个文件夹打开终端，执行：
  echo python -m pip install -r requirements.txt
  echo.
  pause
)
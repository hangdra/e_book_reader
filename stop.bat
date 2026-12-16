@echo off
rem 停止 ebook-library 后台服务（读取 run\server.pid）
rem
rem 用法：stop.bat
rem 先确认目标进程命令行包含 server.py，再结束进程；10 秒后仍未退出则强制结束。

setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"

set "PID_FILE=%~dp0run\server.pid"
set "STATE_FILE=%~dp0run\server.json"

if not exist "%PID_FILE%" (
  echo 没有找到 PID 文件，服务可能没有在运行。
  if exist "%STATE_FILE%" del /q "%STATE_FILE%" >nul 2>nul
  exit /b 0
)

set "PID="
for /f "usebackq tokens=*" %%i in ("%PID_FILE%") do set "PID=%%i"
if not defined PID (
  echo PID 文件是空的，已清理。
  del /q "%PID_FILE%" >nul 2>nul
  if exist "%STATE_FILE%" del /q "%STATE_FILE%" >nul 2>nul
  exit /b 0
)

rem 防止 PID 被系统复用后误杀无关进程
powershell -NoProfile -Command "if (-not (Get-Process -Id %PID% -ErrorAction SilentlyContinue)) { exit 1 }; $c = (Get-CimInstance Win32_Process -Filter 'ProcessId=%PID%').CommandLine; if ($c -and $c -like '*server.py*') { exit 0 } else { exit 2 }"
set "CHECK=%ERRORLEVEL%"

if "%CHECK%"=="1" (
  echo 进程 %PID% 已不存在，清理 PID 文件。
  del /q "%PID_FILE%" >nul 2>nul
  if exist "%STATE_FILE%" del /q "%STATE_FILE%" >nul 2>nul
  exit /b 0
)
if not "%CHECK%"=="0" (
  echo 进程 %PID% 看起来不是书库服务，不执行停止。
  echo 如确认要清理，请手动删除 "%PID_FILE%"。
  exit /b 1
)

echo 正在停止书库服务（PID %PID%）...
taskkill /PID %PID% /T >nul 2>&1

for /l %%i in (1,1,25) do (
  tasklist /FI "PID eq %PID%" 2>nul | find "%PID%" >nul
  if errorlevel 1 goto :stopped
  timeout /t 1 /nobreak >nul
)

echo 10 秒内没有退出，强制结束。
taskkill /PID %PID% /T /F >nul 2>&1
timeout /t 1 /nobreak >nul

:stopped
del /q "%PID_FILE%" >nul 2>nul
if exist "%STATE_FILE%" del /q "%STATE_FILE%" >nul 2>nul
echo 已停止。
exit /b 0

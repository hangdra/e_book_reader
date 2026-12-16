@echo off
rem 启动 ebook-library（Windows 前台运行，Ctrl+C 或关闭窗口停止）
rem
rem 用法：
rem   start.bat                     # 0.0.0.0:8000，数据目录 .\data
rem   start.bat --port 8123          # 换端口
rem   start.bat --host 127.0.0.1     # 只允许本机访问
rem   start.bat --data-dir D:\Books   # 换数据目录
rem   start.bat --open               # 启动后打开管理页
rem
rem 也可以用环境变量：HOST / PORT / DATA_DIR / PYTHON / LOG_LEVEL

setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"

rem 与 start.sh 保持一致的环境变量别名（server.py 读取 EBOOK_*）
if defined HOST if not defined EBOOK_HOST set "EBOOK_HOST=%HOST%"
if defined PORT if not defined EBOOK_PORT set "EBOOK_PORT=%PORT%"
if defined DATA_DIR if not defined EBOOK_DATA_DIR set "EBOOK_DATA_DIR=%DATA_DIR%"
if defined LOG_LEVEL if not defined EBOOK_LOG_LEVEL set "EBOOK_LOG_LEVEL=%LOG_LEVEL%"
set "PYTHONUTF8=1"

set "PYEXE="
set "PYARGS="

if defined PYTHON (
  set "PYEXE=%PYTHON%"
  goto :verify_python
)

where py >nul 2>nul
if not errorlevel 1 (
  py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 8) else 1)" >nul 2>nul
  if not errorlevel 1 (
    set "PYEXE=py"
    set "PYARGS=-3"
    goto :python_ready
  )
)

where python >nul 2>nul
if not errorlevel 1 (
  python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 8) else 1)" >nul 2>nul
  if not errorlevel 1 (
    set "PYEXE=python"
    goto :python_ready
  )
)

echo 找不到可用的 Python 3.8+。
echo 请安装 Python 3（安装时勾选 "Add Python to PATH"），然后重新运行 start.bat。
echo 也可以用环境变量指定解释器，例如：
echo   set PYTHON=C:\Python311\python.exe
exit /b 1

:verify_python
"%PYEXE%" %PYARGS% -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 8) else 1)" >nul 2>nul
if errorlevel 1 (
  echo 环境变量 PYTHON 指向的不是可用的 Python 3.8+：%PYTHON%
  exit /b 1
)

:python_ready
rem Windows 下默认就是前台运行；为兼容 start.sh 的用法，忽略 --foreground
set "SERVER_ARGS="
:parse_args
if "%~1"=="" goto :args_ready
if /i "%~1"=="--foreground" goto :next_arg
set "SERVER_ARGS=%SERVER_ARGS% %1"
:next_arg
shift
goto :parse_args

:args_ready
echo 正在启动 ebook-library（前台运行）...
echo 按 Ctrl+C 或关闭本窗口即可停止服务。
echo.
"%PYEXE%" %PYARGS% "%~dp0server.py" %SERVER_ARGS%
set "CODE=%ERRORLEVEL%"
echo.
if not "%CODE%"=="0" (
  echo 服务已退出，退出码：%CODE%
  pause
)
exit /b %CODE%

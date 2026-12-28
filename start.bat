@echo off
rem  配电网本体模型构建与知识推理系统 - 一键启动（单窗口）
rem  服务直接运行在本窗口内，日志实时可见；关闭本窗口或按 Ctrl+C 即停止。
rem  本文件编码为 GBK（代码页 936），请勿以 UTF-8 另存，否则中文提示会乱码。
chcp 936 >nul 2>&1
setlocal EnableExtensions
set "ROOT=%~dp0"
cd /d "%ROOT%"

set "PORT=8000"
set "PY=%ROOT%.venv\Scripts\python.exe"
set "APP=%ROOT%run_server.py"
set "URL=http://127.0.0.1:%PORT%/"

title 配电网推理服务 %PORT%

echo ============================================================
echo   配电网本体模型构建与知识推理系统 - 一键启动
echo ============================================================
echo.

if not exist "%PY%" goto no_venv
if not exist "%APP%" goto no_app

call :is_running
if "%RUNNING%"=="1" goto already

echo   工作台   : %URL%
echo   接口文档 : %URL%docs
echo   健康检查 : %URL%api/health
echo.
echo   服务直接运行在本窗口中，日志实时可见。
echo   停止服务 : 按 Ctrl+C，或直接关闭本窗口（也可双击 stop.bat）。
echo.
echo   [提示] 服务就绪后自动用默认浏览器打开工作台页面；
echo          如需禁止，启动前设置环境变量 AI_MEET_NO_BROWSER=1。
echo.

if not defined AI_MEET_NO_BROWSER call :open_browser_when_ready

"%PY%" "%APP%" --host 127.0.0.1 --port %PORT%
set "RC=%ERRORLEVEL%"

echo.
echo [已退出] 服务进程已结束（退出码 %RC%）。
echo           主动停服可能显示退出码 1；若启动失败，请向上翻看本窗口的报错信息。
echo.
pause >nul
endlocal & exit /b %RC%

:already
echo [提示] 端口 %PORT% 已有服务在监听，无需重复启动。
echo        如需重启，请先运行 stop.bat。
echo.
if not defined AI_MEET_NO_BROWSER start "" "%URL%"
ping -n 4 127.0.0.1 >nul
endlocal
exit /b 0

:open_browser_when_ready
rem 在同一控制台内静默等待端口就绪后打开浏览器，不新增窗口。
set "PS=powershell"
where pwsh >nul 2>&1 && set "PS=pwsh"
set "WAITER=$u='%URL%';for($i=0;$i -lt 40;$i++){try{$r=Invoke-WebRequest -Uri $u -UseBasicParsing -TimeoutSec 2;if($r.StatusCode -ge 200){Start-Process $u;break}}catch{};Start-Sleep -Milliseconds 500}"
start "" /b "%PS%" -NoProfile -ExecutionPolicy Bypass -Command "%WAITER%" >nul 2>&1
goto :eof

:no_venv
echo [错误] 未找到虚拟环境解释器：
echo        %PY%
echo        请先按 README 的「环境安装」步骤创建 .venv 并安装依赖。
echo.
pause
endlocal
exit /b 1

:no_app
echo [错误] 未找到服务入口脚本：%APP%
echo.
pause
endlocal
exit /b 1

:is_running
set "RUNNING=0"
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /C:"LISTENING" ^| findstr /R /C:":%PORT% "') do set "RUNNING=1"
goto :eof

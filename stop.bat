@echo off
rem  配电网本体模型构建与知识推理系统 - 一键停止
rem  本文件编码为 GBK（代码页 936），请勿以 UTF-8 另存，否则中文提示会乱码。
chcp 936 >nul 2>&1
setlocal EnableExtensions
cd /d "%~dp0"

set "PORT=8000"

echo ============================================================
echo   配电网本体模型构建与知识推理系统 - 一键停止
echo ============================================================
echo.

set "COUNT=0"
set "SEEN="
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /C:"LISTENING" ^| findstr /R /C:":%PORT% "') do call :kill %%P

if "%COUNT%"=="0" goto not_running

ping -n 3 127.0.0.1 >nul
call :is_running
if "%RUNNING%"=="1" goto still_listening

echo [完成] 端口 %PORT% 已释放，服务已停止。
ping -n 4 127.0.0.1 >nul
endlocal
exit /b 0

:still_listening
echo [警告] 仍有进程在监听端口 %PORT%，请以管理员身份重新运行本脚本，
echo        或手动执行：netstat -ano ^| findstr ":%PORT% " 后 taskkill /F /PID ^<进程号^>
ping -n 6 127.0.0.1 >nul
endlocal
exit /b 1

:not_running
echo [提示] 端口 %PORT% 上没有正在运行的服务。
ping -n 3 127.0.0.1 >nul
endlocal
exit /b 0

:kill
set "TPID=%~1"
if "%TPID%"=="" goto :eof
echo %SEEN% | findstr /C:" %TPID% " >nul
if not errorlevel 1 goto :eof
set "SEEN=%SEEN%%TPID% "
echo 正在结束进程 PID %TPID% ...
taskkill /F /T /PID %TPID%
if errorlevel 1 (
    echo [警告] 结束 PID %TPID% 失败，请以管理员身份重试。
) else (
    set /a COUNT+=1
    echo [完成] 已结束 PID %TPID%
)
echo.
goto :eof

:is_running
set "RUNNING=0"
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /C:"LISTENING" ^| findstr /R /C:":%PORT% "') do set "RUNNING=1"
goto :eof

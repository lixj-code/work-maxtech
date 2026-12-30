@echo off
if "%~1"=="__utf8" goto :run
chcp 65001 >nul
cmd /c ""%~f0" __utf8"
exit /b %errorlevel%

:run
setlocal EnableExtensions

rem work-maxtech 一键启动脚本（Windows 双击运行）
rem 后端 8000 端口 / 前端 5173 端口，分别在新窗口启动，稍后自动打开浏览器。

set "ROOT=%~dp0"
set "BACKEND_DIR=%ROOT%backend"
set "FRONTEND_DIR=%ROOT%frontend"
set "BACKEND_PORT=8000"
set "FRONTEND_PORT=5173"
set "URL=http://localhost:%FRONTEND_PORT%"

echo ============================================================
echo   work-maxtech 一键启动（后端 %BACKEND_PORT% / 前端 %FRONTEND_PORT%）
echo ============================================================
echo.

call :is_port_in_use %BACKEND_PORT%
if errorlevel 1 (
  echo [后端] 端口 %BACKEND_PORT% 空闲，正在新窗口启动后端...
  start "maxtech 后端" /D "%BACKEND_DIR%" cmd /k "chcp 65001 >nul && uv run uvicorn maxtech_backend.main:app --port %BACKEND_PORT% --reload"
) else (
  echo [后端] 端口 %BACKEND_PORT% 已被占用，可能已在运行，跳过启动。
)

call :is_port_in_use %FRONTEND_PORT%
if errorlevel 1 (
  echo [前端] 端口 %FRONTEND_PORT% 空闲，正在新窗口启动前端...
  start "maxtech 前端" /D "%FRONTEND_DIR%" cmd /k "chcp 65001 >nul && call pnpm install && call pnpm dev || (echo. & echo [前端] pnpm install 或 pnpm dev 失败，请检查上面的错误信息。 & pause)"
) else (
  echo [前端] 端口 %FRONTEND_PORT% 已被占用，可能已在运行，跳过启动。
)

echo.
echo 等待几秒后自动打开浏览器：%URL%
ping -n 6 127.0.0.1 >nul
start "" "%URL%"
echo.
echo 已打开浏览器。停止服务：关闭新开的两个命令行窗口，或在窗口内按 Ctrl+C。
echo 本窗口可关闭。
endlocal
exit /b 0

:is_port_in_use
rem 端口被占用返回 0，空闲返回 1
netstat -ano 2>nul | findstr /C:":%~1 " | findstr /C:"LISTENING" >nul
if errorlevel 1 exit /b 1
exit /b 0

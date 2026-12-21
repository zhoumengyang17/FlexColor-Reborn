@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
if "%FCR_PORT%"=="" set FCR_PORT=8765
python -m fcr serve --port %FCR_PORT%
if errorlevel 1 pause
endlocal
@echo off
setlocal
chcp 65001 >nul
if exist "%~dp0.venv\Scripts\python.exe" (
    "%~dp0.venv\Scripts\python.exe" "%~dp0..\run.py" %*
) else (
    py -3.12 "%~dp0..\run.py" %*
)
exit /b %errorlevel%

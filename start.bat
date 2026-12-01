@echo off
chcp 65001 >nul
title Windows 11 Remote File Server
cd /d "%~dp0"

echo ======================================================================
echo   Starting Windows 11 Remote File ^& Media Access Platform
echo ======================================================================
echo.

where python >nul 2>nul
if %ERRORLEVEL% NEQ 0 (
    echo [ERROR] Python was not found in your system PATH.
    echo Please install Python 3.10+ from https://python.org
    pause
    exit /b 1
)

echo Checking dependencies...
python -m pip install -q -r requirements.txt

echo.
echo Launching server...
python run.py

pause

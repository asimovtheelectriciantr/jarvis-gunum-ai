@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv (echo Once kur.bat calistirin. & pause & exit /b 1)
call .venv\Scripts\activate.bat
python -m jarvis %*
if errorlevel 1 pause

@echo off
rem Builds the OLD PySide6 app (src/). The new app (ytd/) and its installer: build_installer.bat
echo Building the old PySide6 app. For the new app and its installer run build_installer.bat.
setlocal
cd /d "%~dp0"

rem Virtual environment holding the dependencies:
rem   1. %BUILD_VENV% if set
rem   2. D:\ClaudeData\youtube-downloader\venv if it exists
rem   3. .venv in this folder (created and filled from requirements.txt if missing)
if not defined BUILD_VENV (
    if exist "D:\ClaudeData\youtube-downloader\venv\Scripts\python.exe" (
        set "BUILD_VENV=D:\ClaudeData\youtube-downloader\venv"
    ) else (
        set "BUILD_VENV=%~dp0.venv"
    )
)

if not exist "%BUILD_VENV%\Scripts\python.exe" (
    echo Creating virtual environment in %BUILD_VENV% ...
    python -m venv "%BUILD_VENV%" || goto :fail
    "%BUILD_VENV%\Scripts\python.exe" -m pip install -r requirements.txt || goto :fail
)

"%BUILD_VENV%\Scripts\python.exe" build_exe.py || goto :fail
echo.
echo Build finished: %~dp0build
exit /b 0

:fail
echo.
echo Build failed.
exit /b 1

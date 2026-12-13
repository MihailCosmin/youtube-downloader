@echo off
rem Builds the app and its Windows installer. To publish a release run release.bat.
rem Needs Node 22 and Rust.
rem Result: src-tauri\target\release\bundle\nsis\Youtube Downloader_<version>_x64-setup.exe
setlocal
cd /d "%~dp0"

rem Rust installed on D (rustup with CARGO_HOME/RUSTUP_HOME there) when it is not on PATH
where cargo >nul 2>nul || if exist "D:\ClaudeData\rust\cargo\bin\cargo.exe" (
    set "CARGO_HOME=D:\ClaudeData\rust\cargo"
    set "RUSTUP_HOME=D:\ClaudeData\rust\rustup"
    set "PATH=D:\ClaudeData\rust\cargo\bin;%PATH%"
)

where npm >nul 2>nul || (echo npm not found: install Node.js 22 & goto :fail)
where cargo >nul 2>nul || (echo cargo not found: install Rust from https://rustup.rs & goto :fail)

if not exist node_modules (
    call npm install || goto :fail
)
if not exist src-tauri\binaries\yt-dlp.exe (
    call npm run binaries || goto :fail
)

call npm run tauri build -- --bundles nsis || goto :fail
echo.
echo Installer:
dir /b "src-tauri\target\release\bundle\nsis\*-setup.exe"
echo in %~dp0src-tauri\target\release\bundle\nsis
exit /b 0

:fail
echo.
echo Build failed.
exit /b 1

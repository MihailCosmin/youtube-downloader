@echo off
rem Builds the Windows installer and the Linux packages (.deb, .rpm, .AppImage, built in WSL), signs
rem them and publishes them as a GitHub release. Needs the signing key and a gh login; see
rem docs\releasing.md. Options are passed on, for example: release.bat --dry-run
setlocal
cd /d "%~dp0"

rem Rust installed on D (rustup with CARGO_HOME/RUSTUP_HOME there) when it is not on PATH
where cargo >nul 2>nul || if exist "D:\ClaudeData\rust\cargo\bin\cargo.exe" (
    set "CARGO_HOME=D:\ClaudeData\rust\cargo"
    set "RUSTUP_HOME=D:\ClaudeData\rust\rustup"
    set "PATH=D:\ClaudeData\rust\cargo\bin;%PATH%"
)

where node >nul 2>nul || (echo Node.js 22 not found & exit /b 1)
where cargo >nul 2>nul || (echo cargo not found: install Rust from https://rustup.rs & exit /b 1)
node scripts\release.mjs %*

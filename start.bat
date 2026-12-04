@echo off
cd /d "%~dp0"

where uv >nul 2>nul
if errorlevel 1 (
    echo uv not found. Install it: https://docs.astral.sh/uv/
    pause
    exit /b 1
)

echo Starting Chromatica. Stop with Ctrl+C or close this window.
uv run chromatica %*

if errorlevel 1 (
    echo.
    echo Chromatica exited with an error, see above.
    pause
)

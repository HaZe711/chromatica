@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"

rem ===== Settings =====
rem Strips are managed in the UI (page "Ленты"); they are found by MAC even if the IP changes.
rem Addresses below are only added if they are not in the list yet; it can be left empty.
rem Append @FPS to override frame rate, e.g. 192.168.0.101@20
set WLED= 192.168.0.100 192.168.0.101 192.168.0.102 192.168.0.103
rem EFFECT is only the default for newly added strips.
set EFFECT=scroll
rem ====================

where uv >nul 2>nul
if errorlevel 1 (
    echo uv not found. Install it: https://docs.astral.sh/uv/
    pause
    exit /b 1
)

set ARGS=--effect %EFFECT%
for %%i in (%WLED%) do set ARGS=!ARGS! --wled %%i

echo Starting Chromatica. Stop with Ctrl+C or close this window.
uv run chromatica %ARGS% %*

if errorlevel 1 (
    echo.
    echo Chromatica exited with an error, see above.
    pause
)

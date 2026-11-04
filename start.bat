@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"

rem ===== Settings =====
rem WLED strip addresses separated by spaces, e.g.: set WLED=192.168.0.50 192.168.0.51
rem LED count is read from WLED. Append @FPS to override frame rate, e.g. 192.168.0.101@20
rem Leave empty for browser preview only.
set WLED= 192.168.0.100 192.168.0.101 192.168.0.102 192.168.0.103
rem EFFECT is only the default for strips without saved settings (settings.json).
set EFFECT=scroll
set BRIGHTNESS=1.0
rem ====================

where uv >nul 2>nul
if errorlevel 1 (
    echo uv not found. Install it: https://docs.astral.sh/uv/
    pause
    exit /b 1
)

set ARGS=--effect %EFFECT% --brightness %BRIGHTNESS%
for %%i in (%WLED%) do set ARGS=!ARGS! --wled %%i

echo Starting Chromatica. Stop with Ctrl+C or close this window.
uv run chromatica %ARGS% %*

if errorlevel 1 (
    echo.
    echo Chromatica exited with an error, see above.
    pause
)

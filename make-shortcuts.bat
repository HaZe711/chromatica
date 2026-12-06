@echo off
rem Creates "Chromatica" and "Chromatica TV" shortcuts with the app icon on the desktop.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\make_shortcuts.ps1"
pause

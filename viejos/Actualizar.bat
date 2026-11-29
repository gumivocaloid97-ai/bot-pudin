@echo off
title Actualizar Bot Pudin
chcp 65001 >nul
cd /d "%~dp0.."
echo.
echo   Bajando la version nueva desde GitHub...
echo.
if exist "runtime\python.exe" (
  "runtime\python.exe" actualizar.py forzar
) else (
  python actualizar.py forzar
)
echo.
echo   Listo. Ahora abri Pudin.bat
timeout /t 10 >nul

@echo off
title Empaquetar registros - Bot Pudin
chcp 65001 >nul
cd /d "%~dp0.."
echo.
echo   Junto todos los registros en un solo archivo...
echo.
if exist "runtime\python.exe" (
  "runtime\python.exe" empaquetar_registros.py
) else (
  python empaquetar_registros.py
)
echo.
if exist "registros.zip" (
  echo   Arrastra "registros.zip" al chat y ya esta.
  start "" explorer /select,"%CD%\registros.zip"
) else (
  echo   No pude armar el zip. Mira el mensaje de arriba.
)
timeout /t 12 >nul

@echo off
title Empaquetar registros - Bot Pudin
chcp 65001 >nul
cd /d "%~dp0"
echo.
echo   Junto todos los registros en un solo archivo...
echo.
powershell -NoProfile -ExecutionPolicy Bypass -Command "$a = @('bot.log','supervisor.log','arranques.txt','crasheo.txt','panel.log','diagnostico.txt','version.txt') | Where-Object { Test-Path $_ }; if (-not $a) { Write-Host '  Todavia no hay ningun registro.'; exit }; Compress-Archive -Path $a -DestinationPath 'registros.zip' -Force; Write-Host ('  Listo: ' + (Resolve-Path 'registros.zip'))"
echo.
echo   Arrastra "registros.zip" al chat y ya esta.
echo.
start "" explorer /select,"%~dp0registros.zip"
timeout /t 8 >nul

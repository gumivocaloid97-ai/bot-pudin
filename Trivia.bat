@echo off
cd /d "%~dp0"
if not exist token_trivia.txt (
  echo.
  echo Falta token_trivia.txt en esta carpeta.
  echo Pega ahi el token del bot "Trivia Pudin" y volve a ejecutar.
  echo.
  pause
  exit /b 1
)
echo Arrancando el bot de trivia...
runtime\python.exe trivia_bot.py
pause

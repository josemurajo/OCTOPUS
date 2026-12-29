@echo off
rem OCTOPUS Zero-Touch - quita el agente de este equipo (las copias del servidor NO se borran)
cd /d "%~dp0"
if not exist "%~dp0instalar_windows.ps1" (
  echo.
  echo   PRIMERO DESCOMPRIME ESTE ARCHIVO: clic derecho en el .zip, "Extraer todo", y abre
  echo   DESINSTALAR desde la carpeta que se crea.
  echo.
  pause
  exit /b 1
)
fltmc >nul 2>&1
if %errorlevel% neq 0 (
  set "OCT_BAT=%~f0"
  powershell -NoProfile -Command "Start-Process -FilePath $env:OCT_BAT -Verb RunAs"
  exit /b
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0instalar_windows.ps1" -Desinstalar
echo.
pause

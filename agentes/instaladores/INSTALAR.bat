@echo off
rem OCTOPUS Zero-Touch - instala el agente en este equipo (pide permisos de administrador)
cd /d "%~dp0"
if not exist "%~dp0instalar_windows.ps1" (
  echo.
  echo   ==========================================================================
  echo    PRIMERO DESCOMPRIME ESTE ARCHIVO
  echo    Clic derecho en el .zip, "Extraer todo", y abre INSTALAR desde la carpeta
  echo    que se crea. Desde dentro del .zip no se puede instalar.
  echo   ==========================================================================
  echo.
  pause
  exit /b 1
)
rem (fltmc funciona aunque el servicio "Servidor" de Windows este parado; net session no)
fltmc >nul 2>&1
if %errorlevel% neq 0 (
  echo Pidiendo permisos de administrador...
  set "OCT_BAT=%~f0"
  powershell -NoProfile -Command "Start-Process -FilePath $env:OCT_BAT -Verb RunAs"
  exit /b
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0instalar_windows.ps1"
echo.
pause

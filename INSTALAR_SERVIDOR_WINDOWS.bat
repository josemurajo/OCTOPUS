@echo off
rem OCTOPUS - instala (o actualiza) el servidor OCTOPUS en este Windows. Sin WSL2 ni Docker.
rem Windows pide permiso de administrador una vez; lo demas lo hace solo.
cd /d "%~dp0"
if not exist "%~dp0instalar_servidor_windows.ps1" (
  echo.
  echo   PRIMERO DESCOMPRIME ESTE ARCHIVO: clic derecho en el .zip, "Extraer todo", y abre este
  echo   archivo desde la carpeta que se crea. Desde dentro del .zip no se puede instalar.
  echo.
  pause
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0instalar_servidor_windows.ps1"

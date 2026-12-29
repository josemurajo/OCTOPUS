@echo off
rem OCTOPUS - QUITAR LA FRASE DE PASO DE TU CLAVE DE FIRMA (solo Jose, en su PC, una sola vez).
rem Despues, FIRMAR_VERSION.bat firma con doble clic sin pedir nada.
rem OJO: a partir de ahi, cualquiera que use tu cuenta de Windows podria firmar. Tu cuenta de Windows debe tener contrasena.
title OCTOPUS - firmar sin frase de paso
powershell -NoProfile -ExecutionPolicy Bypass -Command "$s=[IO.File]::ReadAllText('%~f0'); $i=$s.LastIndexOf('#'+'PS1'); iex $s.Substring($i)"
set RC=%ERRORLEVEL%
pause
exit /b %RC%
#PS1
$clave = if ($env:OCTOPUS_CLAVE_PUBLICAR) { $env:OCTOPUS_CLAVE_PUBLICAR } else { "$env:USERPROFILE\.ssh\octopus_publicar" }
function Mal($t) { Write-Host ""; Write-Host "  NO SE HA CAMBIADO NADA: $t" -ForegroundColor Red; exit 1 }
if (-not (Test-Path $clave)) { Mal "no encuentro tu clave en $clave" }
$sk = @("$env:ProgramFiles\Git\usr\bin\ssh-keygen.exe", "${env:ProgramFiles(x86)}\Git\usr\bin\ssh-keygen.exe",
        "$env:LOCALAPPDATA\Programs\Git\usr\bin\ssh-keygen.exe") | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
if (-not $sk) { $c = Get-Command ssh-keygen -ErrorAction SilentlyContinue; if ($c) { $sk = $c.Source } }
if (-not $sk) { Mal "falta ssh-keygen (Git for Windows)" }
Copy-Item $clave "$clave.con_frase" -Force
Write-Host ""
Write-Host "  Escribe tu frase de paso ACTUAL (no se ve) y pulsa Enter. Solo esta vez." -ForegroundColor Cyan
& $sk -p -f $clave -N '""'
if ($LASTEXITCODE -ne 0) { Copy-Item "$clave.con_frase" $clave -Force; Mal "la frase no era correcta" }
Write-Host ""
Write-Host "  Listo. Desde ahora FIRMAR_VERSION.bat firma con doble clic, sin escribir nada." -ForegroundColor Green
Write-Host "  (Guarde una copia con frase en $clave.con_frase por si quieres volver atras.)"

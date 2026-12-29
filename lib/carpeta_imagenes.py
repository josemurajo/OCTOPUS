#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 José Murillo Rajo · OCTOPUS Zero-Touch (ver LICENSE y NOTICE)
"""
OCTOPUS - Carpeta compartida EN EL SERVIDOR (Windows) para guardar las imágenes de disco de los equipos.

Por qué: la imagen la hace el agente como SYSTEM, y en una red de casa (sin dominio) Windows no deja que SYSTEM de
un PC escriba en una carpeta compartida de otro sin un usuario y una contraseña. Antes OCTOPUS no los pedía y la
imagen «a una carpeta de red» fallaba siempre en casa (revisión del 29/12/2026).

Con un botón en el panel, el servidor (que funciona como SYSTEM) deja todo listo:
  - un usuario solo para esto (octopus_imagen), con contraseña aleatoria larga, oculto en la pantalla de inicio;
  - la carpeta <instalación>\\imagenes, que solo puede usar ese usuario (y SYSTEM/Administradores);
  - la carpeta compartida OCTOPUS_imagenes, solo para ese usuario;
  - el cortafuegos: compartir archivos (puerto 445) solo desde la red de casa.
La contraseña no la ve nadie: se guarda cifrada y el panel se la pasa al agente al hacer la imagen.
"""
from __future__ import annotations

import os
import secrets
import shutil
import string
import subprocess
from pathlib import Path

USUARIO = "octopus_imagen"
RECURSO = "OCTOPUS_imagenes"
REGLA = "OCTOPUS imagenes de disco (445)"


def disponible() -> tuple[bool, str]:
    if os.name != "nt":
        return False, "Solo cuando el servidor OCTOPUS está en un Windows."
    try:
        import ctypes
        if not ctypes.windll.shell32.IsUserAnAdmin():
            return False, "El servidor no funciona como administrador."
    except Exception:
        return False, "No se puede comprobar el sistema."
    return True, ""


def _run(cmd: list[str], ocultar: str = "", env: dict | None = None) -> tuple[int, str]:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=120, creationflags=0x08000000,
                           stdin=subprocess.DEVNULL, env={**os.environ, **env} if env else None)
        salida = ((r.stdout or "") + "\n" + (r.stderr or "")).strip()
        return r.returncode, salida.replace(ocultar, "***") if ocultar else salida
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, str(exc)


def clave_nueva() -> str:
    letras = string.ascii_letters + string.digits
    # letras, números y signos de todos los tipos (cumple cualquier directiva de contraseñas de Windows)
    return "".join(secrets.choice(letras) for _ in range(28)) + "-" + secrets.choice("ABCDEFGH") + \
        secrets.choice("abcdefgh") + secrets.choice("23456789")


def carpeta(base: Path) -> Path:
    return Path(base) / "imagenes"


def espacio_libre_gb(base: Path) -> float:
    try:
        return shutil.disk_usage(str(base)).free / 1024 ** 3
    except OSError:
        return 0.0


def preparar(base: Path, ip: str) -> dict:
    """Lo deja todo listo (o lo repara). Devuelve {ok, destino, usuario, clave, mensaje}. Se puede repetir."""
    ok, motivo = disponible()
    if not ok:
        return {"ok": False, "mensaje": motivo}
    clave = clave_nueva()
    # con PowerShell y la contraseña por una variable de entorno: «net user» pregunta (S/N) si tiene más de 14 letras
    # y se quedaba esperando (visto en las pruebas de Windows); así tampoco sale en la lista de procesos
    ps = (f"$c = ConvertTo-SecureString $env:OCTOPUS_CLAVE_IMG -AsPlainText -Force; "
          f"$u = Get-LocalUser -Name '{USUARIO}' -ErrorAction SilentlyContinue; "
          f"if ($u) {{ Set-LocalUser -Name '{USUARIO}' -Password $c -PasswordNeverExpires $true "
          f"-AccountNeverExpires -Description 'OCTOPUS: solo para guardar imagenes de disco'; Enable-LocalUser '{USUARIO}' }} "
          f"else {{ New-LocalUser -Name '{USUARIO}' -Password $c -PasswordNeverExpires -AccountNeverExpires "
          f"-UserMayNotChangePassword -Description 'OCTOPUS: solo para guardar imagenes de disco' | Out-Null }}")
    c, s = _run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], clave, {"OCTOPUS_CLAVE_IMG": clave})
    if c != 0:
        return {"ok": False, "mensaje": "No se pudo crear el usuario de las imágenes: " + s[-300:]}
    # que no salga en la pantalla de inicio de Windows (no es una persona)
    _run(["reg", "add", r"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon\SpecialAccounts\UserList",
          "/v", USUARIO, "/t", "REG_DWORD", "/d", "0", "/f"])
    dest = carpeta(base)
    dest.mkdir(parents=True, exist_ok=True)
    c, s = _run(["icacls", str(dest), "/inheritance:r", "/grant:r", "*S-1-5-18:(OI)(CI)F", "*S-1-5-32-544:(OI)(CI)F",
                 f"{USUARIO}:(OI)(CI)M", "/C", "/Q"])
    if c != 0:
        return {"ok": False, "mensaje": "No se pudieron poner los permisos de la carpeta: " + s[-300:]}
    _run(["net", "share", RECURSO, "/delete", "/y"])
    c, s = _run(["net", "share", f"{RECURSO}={dest}", f"/GRANT:{USUARIO},CHANGE",
                 "/REMARK:OCTOPUS - imagenes de disco de los equipos"])
    if c != 0:
        return {"ok": False, "mensaje": "No se pudo compartir la carpeta: " + s[-300:]}
    ps = (f"$n='{REGLA}'; if (Get-NetFirewallRule -DisplayName $n -EA SilentlyContinue) "
          f"{{ Set-NetFirewallRule -DisplayName $n -Enabled True -Profile Any -RemoteAddress LocalSubnet }} else "
          f"{{ New-NetFirewallRule -DisplayName $n -Direction Inbound -Protocol TCP -LocalPort 445 -Action Allow "
          f"-Profile Any -RemoteAddress LocalSubnet | Out-Null }}")
    c, s = _run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps])
    if c != 0:
        return {"ok": False, "mensaje": "No se pudo abrir el cortafuegos para la carpeta: " + s[-300:]}
    return {"ok": True, "destino": f"\\\\{ip}\\{RECURSO}", "usuario": f"{os.environ.get('COMPUTERNAME') or ip}\\{USUARIO}", "clave": clave,
            "carpeta": str(dest), "mensaje": "Listo"}


def estado(base: Path) -> dict:
    """¿Está preparada? (para enseñarlo en el panel)."""
    if os.name != "nt":
        return {"lista": False}
    c, _ = _run(["net", "share", RECURSO])
    return {"lista": c == 0 and carpeta(base).is_dir(), "libre_gb": round(espacio_libre_gb(base), 1)}

#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 José Murillo Rajo · OCTOPUS Zero-Touch (ver LICENSE y NOTICE)
"""
OCTOPUS - Que las carpetas del servidor en Windows sean SOLO del sistema y de los administradores.

Visto en el servidor de pruebas (29/12/2026): instalado en D:\\OCTOPUS, la carpeta heredaba los permisos de D:\\
(«Usuarios autentificados: Modificar»). Cualquier cuenta del PC (o un virus que entre con ella) podía:
  - cambiar el código de OCTOPUS, que funciona como SYSTEM → hacerse con todo el equipo;
  - leer las contraseñas de los almacenes y del panel (carpeta datos);
  - BORRAR LAS COPIAS (boveda), que es justo lo que un ransomware intenta primero.
En ProgramData (la carpeta por defecto) pasa algo parecido: cualquier usuario puede leer y crear archivos.

Al arrancar, el servidor (que funciona como SYSTEM) mira sus carpetas y, si alguien más que SYSTEM y Administradores
tiene permisos, deja solo a esos dos (sin heredar de la carpeta de arriba). No toca nada en Linux/Mac (allí ya se
usan permisos 700) ni en discos sin permisos (FAT32/exFAT) ni en carpetas de red.
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

SID_SYSTEM = "S-1-5-18"
SID_ADMINS = "S-1-5-32-544"
PERMITIDOS = {SID_SYSTEM, SID_ADMINS}

_PS_LEER = (
    "$a = Get-Acl -LiteralPath $env:OCTOPUS_RUTA_ACL; "
    "$r = @($a.Access | ForEach-Object { try { $_.IdentityReference.Translate("
    "[Security.Principal.SecurityIdentifier]).Value } catch { $_.IdentityReference.Value } }); "
    "@{ protegida = $a.AreAccessRulesProtected; sids = $r } | ConvertTo-Json -Compress"
)


def _sin_ventana() -> int:
    return 0x08000000 if os.name == "nt" else 0   # CREATE_NO_WINDOW


def leer(ruta: Path) -> dict | None:
    """{'protegida': bool, 'sids': [...]} o None si no se puede leer (disco sin permisos, no existe...)."""
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _PS_LEER],
                           capture_output=True, text=True, timeout=60, creationflags=_sin_ventana(),
                           env={**os.environ, "OCTOPUS_RUTA_ACL": str(ruta)})
        if r.returncode != 0 or not r.stdout.strip():
            return None
        d = json.loads(r.stdout)
        sids = d.get("sids") or []
        return {"protegida": bool(d.get("protegida")), "sids": [sids] if isinstance(sids, str) else list(sids)}
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def hace_falta(estado: dict) -> bool:
    return not estado["protegida"] or any(s not in PERMITIDOS for s in estado["sids"])


def cerrar(ruta: Path) -> bool:
    """Deja la carpeta (y lo que hereda dentro) solo para SYSTEM y Administradores."""
    cmd = ["icacls", str(ruta), "/inheritance:r",
           "/grant:r", f"*{SID_SYSTEM}:(OI)(CI)F", f"*{SID_ADMINS}:(OI)(CI)F",
           "/remove:g", "*S-1-5-11", "*S-1-5-32-545", "*S-1-1-0", "*S-1-5-4", "*S-1-3-0", "/C", "/Q"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=1800, creationflags=_sin_ventana())
        return r.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def soy_admin() -> bool:
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def proteger(rutas, log=print) -> list[str]:
    """Cierra las carpetas que lo necesiten. Devuelve las que ha cerrado. Solo Windows y solo como administrador."""
    if os.name != "nt" or not soy_admin():
        return []
    cerradas = []
    vistas = set()
    for ruta in rutas:
        try:
            ruta = Path(ruta).resolve()
        except OSError:
            continue
        clave = str(ruta).lower()
        if clave in vistas or str(ruta).startswith("\\\\") or not ruta.is_dir():
            continue
        vistas.add(clave)
        if any(clave.startswith(v + "\\") for v in vistas if v != clave):
            continue                        # ya está dentro de una carpeta cerrada (hereda de ella)
        estado = leer(ruta)
        if estado is None or not hace_falta(estado):
            continue
        if cerrar(ruta):
            cerradas.append(str(ruta))
            log(f"Seguridad: la carpeta {ruta} la podían cambiar otros usuarios del equipo; "
                f"ahora es solo del sistema y de los administradores")
        else:
            log(f"AVISO: no se pudieron cerrar los permisos de {ruta}")
    return cerradas

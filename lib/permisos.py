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

Al arrancar, el servidor (que funciona como SYSTEM) mira sus carpetas y las deja así (sin heredar de la de arriba):
  - todo (programa, contraseñas, certificados, copias): SOLO SYSTEM y Administradores;
  - los registros (datos\\logs): los demás usuarios pueden LEERLOS (para ver qué pasa sin ser administrador). No toca nada en Linux/Mac (allí ya se
usan permisos 700) ni en discos sin permisos (FAT32/exFAT) ni en carpetas de red.
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

SID_SYSTEM = "S-1-5-18"
SID_ADMINS = "S-1-5-32-544"
SID_USUARIOS = "S-1-5-32-545"
PERMITIDOS = {SID_SYSTEM, SID_ADMINS}
# lo que permite cambiar algo: escribir, añadir, borrar, cambiar permisos o dueño (y sus formas «genéricas»)
_ESCRIBIR = 0x2 | 0x4 | 0x10 | 0x40 | 0x100 | 0x10000 | 0x40000 | 0x80000 | 0x10000000 | 0x40000000

_PS_LEER = (
    "[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false); $a = Get-Acl -LiteralPath $env:OCTOPUS_RUTA_ACL; "
    "$r = @($a.Access | ForEach-Object { $s = try { $_.IdentityReference.Translate("
    "[Security.Principal.SecurityIdentifier]).Value } catch { $_.IdentityReference.Value }; "
    "@{ sid = $s; derechos = [int64]$_.FileSystemRights; tipo = [string]$_.AccessControlType } }); "
    "@{ protegida = $a.AreAccessRulesProtected; reglas = $r } | ConvertTo-Json -Compress -Depth 4"
)


def _sin_ventana() -> int:
    return 0x08000000 if os.name == "nt" else 0   # CREATE_NO_WINDOW


def leer(ruta: Path) -> dict | None:
    """{'protegida': bool, 'reglas': [{'sid', 'derechos', 'tipo'}]} o None si no se puede leer (FAT32, no existe...)."""
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _PS_LEER],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
                           creationflags=_sin_ventana(),
                           env={**os.environ, "OCTOPUS_RUTA_ACL": str(ruta)})
        if r.returncode != 0 or not r.stdout.strip():
            return None
        d = json.loads(r.stdout)
        reglas = d.get("reglas") or []
        reglas = [reglas] if isinstance(reglas, dict) else list(reglas)
        return {"protegida": bool(d.get("protegida")),
                "reglas": [{"sid": str(x.get("sid")), "derechos": int(x.get("derechos") or 0) & 0xFFFFFFFF,
                            "tipo": str(x.get("tipo") or "Allow")} for x in reglas]}
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def hace_falta(estado: dict, lectura: bool = False) -> bool:
    """¿Hay que cerrarla? Sí si hereda de arriba, o si alguien que no es SYSTEM/Administradores puede cambiar algo
    (o leer, en las carpetas de datos y copias)."""
    if not estado["protegida"]:
        return True
    for regla in estado["reglas"]:
        if regla["tipo"] != "Allow" or regla["sid"] in PERMITIDOS:
            continue
        if lectura and regla["sid"] == SID_USUARIOS and not regla["derechos"] & _ESCRIBIR:
            continue                         # los usuarios pueden leer el programa y los registros, nada más
        return True
    return False


def cerrar(ruta: Path, lectura: bool = False) -> bool:
    """Solo SYSTEM y Administradores (y, con lectura=True, los usuarios pueden leer)."""
    cmd = ["icacls", str(ruta), "/inheritance:r",
           "/grant:r", f"*{SID_SYSTEM}:(OI)(CI)F", f"*{SID_ADMINS}:(OI)(CI)F"]
    cmd += [f"*{SID_USUARIOS}:(OI)(CI)RX"] if lectura else []
    cmd += ["/remove:g", "*S-1-5-11", "*S-1-1-0", "*S-1-5-4", "*S-1-3-0"] + ([] if lectura else [f"*{SID_USUARIOS}"])
    try:
        r = subprocess.run(cmd + ["/C", "/Q"], capture_output=True, text=True, errors="replace", timeout=1800,
                           creationflags=_sin_ventana())
        return r.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def quitar(ruta: Path, sid: str) -> None:
    objetivo = f"*{sid}" if sid.startswith("S-1-") else sid
    try:
        subprocess.run(["icacls", str(ruta), "/remove:g", objetivo, "/C", "/Q"], capture_output=True, text=True, errors="replace",
                       timeout=1800, creationflags=_sin_ventana())
    except (OSError, subprocess.TimeoutExpired):
        pass


def soy_admin() -> bool:
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def proteger(rutas, log=print) -> list[str]:
    """rutas: [(ruta, lectura_para_usuarios)], de la de fuera a las de dentro. Cierra las que lo necesiten y devuelve
    las que ha cerrado. Solo Windows y solo como administrador (el servidor funciona como SYSTEM)."""
    if os.name != "nt" or not soy_admin():
        return []
    cerradas, vistas = [], set()
    for item in rutas:
        ruta, lectura = (item if isinstance(item, tuple) else (item, False))
        try:
            ruta = Path(ruta).resolve()
        except OSError:
            continue
        clave = str(ruta).lower()
        if clave in vistas or str(ruta).startswith("\\\\") or not ruta.is_dir():
            continue
        vistas.add(clave)
        estado = leer(ruta)
        if estado is None or not hace_falta(estado, lectura):
            continue
        ok = cerrar(ruta, lectura)
        if ok:
            # quien tenga permiso PUESTO a mano en esa carpeta (no heredado) también sobra (p. ej. su creador)
            despues = leer(ruta) or {"protegida": True, "reglas": []}
            sobran = {r["sid"] for r in despues["reglas"] if r["sid"] not in PERMITIDOS
                      and not (lectura and r["sid"] == SID_USUARIOS and not r["derechos"] & _ESCRIBIR)}
            for sid in sobran:
                quitar(ruta, sid)
            ok = not hace_falta(leer(ruta) or despues, lectura)
        if ok:
            cerradas.append(str(ruta))
            log(f"Seguridad: {ruta} la podian cambiar otros usuarios del equipo; ahora "
                + ("solo la leen" if lectura else "es solo del sistema y de los administradores"))
        else:
            log(f"AVISO: no se pudieron cerrar los permisos de {ruta}")
    return cerradas


def rutas_servidor(base: Path, datos: Path, bovedas) -> list:
    """Las carpetas del servidor y cómo deben quedar (en este orden: de fuera a dentro)."""
    # TODO lo de dentro (programa, .env con las contraseñas, ansible, data, version_anterior…) solo para SYSTEM y
    # Administradores: lo que se crea después lo hereda así (revisión de Antigravity, 29/12/2026: con «leer» para los
    # usuarios en la carpeta principal, el .env con las contraseñas quedaba a la vista). Solo los registros se leen.
    r = [(base, False), (base / "data", False), (datos, False), (datos / "logs", True),
         (base / "version_anterior", False), (base / "sistemas", False)]
    return r + [(b, False) for b in bovedas]

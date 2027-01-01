#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 José Murillo Rajo · OCTOPUS Zero-Touch (ver LICENSE y NOTICE)
"""
OCTOPUS - COPIA «IMAGEN DE DISCO» de Windows (lo usa el agente, zerotouch_agent.py).

Para el día en que el ordenador ni arranca (disco roto, Windows estropeado): una imagen de TODO lo necesario para
arrancar (Windows, programas, ajustes y archivos de esas unidades), hecha con la herramienta que ya trae Windows
(wbadmin, la «Copia de seguridad de Windows 7»). Va a un disco USB/otro disco (E:) o a una carpeta de red (\\\\NAS\\copias).

Recuperar el equipo entero NO necesita OCTOPUS (por eso es tan útil cuando todo ha fallado):
  arrancar con un USB de instalación de Windows (gratis: herramienta de Microsoft «Media Creation Tool»)
  → Siguiente → «Reparar el equipo» → Solucionar problemas → «Recuperación de imagen del sistema» → elegir la imagen.

Antes de empezar mira si la persona está usando el ordenador a fondo (modo discreto): si es así, lo deja para luego.
Solo Windows (en Linux y Mac no hay una herramienta equivalente que venga con el sistema).
"""
from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess

SYSTEM = platform.system().lower()
_RE_DESTINO = re.compile(r"^(?:[A-Za-z]:\\?|\\\\[^\\/:*?\"<>|\s][^\\/:*?\"<>|]*\\[^\\/:*?\"<>|]+(?:\\[^\\/:*?\"<>|]+)*\\?)$")
_RE_VERSION = re.compile(r"(\d{1,2}/\d{1,2}/\d{4}-\d{1,2}:\d{2})")


def _wbadmin() -> str | None:
    if SYSTEM != "windows":
        return None
    w = shutil.which("wbadmin") or os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "wbadmin.exe")
    return w if os.path.exists(w) else None


def disponible() -> tuple[bool, str]:
    if SYSTEM != "windows":
        return False, "La imagen de disco solo se hace en Windows (con su propia herramienta)."
    if not _wbadmin():
        return False, ("Este Windows no tiene la herramienta de imágenes (wbadmin). En Windows Server: añade la "
                       "característica «Copias de seguridad de Windows Server».")
    return True, ""


def destino_valido(destino: str) -> str | None:
    """'E:' / 'E:\\' (otro disco o un USB) o '\\\\servidor\\carpeta' (red). Devuelve la forma que entiende wbadmin."""
    d = (destino or "").strip()
    if not _RE_DESTINO.match(d):
        return None
    return d[:2].upper() if re.match(r"^[A-Za-z]:", d) else d.rstrip("\\")


def _run(cmd, timeout):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, errors="replace",
                              creationflags=0x08000000 if SYSTEM == "windows" else 0)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return subprocess.CompletedProcess(cmd, 1, "", str(exc))


def _es_este_equipo(dest: str) -> bool:
    """¿La carpeta de red \\\\equipo\\carpeta está en este mismo ordenador? (el servidor de casa)"""
    import socket
    nombre = dest.lstrip("\\").split("\\")[0].lower()
    if nombre in ("localhost", "127.0.0.1", socket.gethostname().lower()):
        return True
    try:
        mias = {ai[4][0] for ai in socket.getaddrinfo(socket.gethostname(), None)}
        suyas = {ai[4][0] for ai in socket.getaddrinfo(nombre, None)}
        return bool(mias & suyas)
    except OSError:
        return False


def conectar(dest: str, usuario: str | None, clave: str | None) -> str:
    """Carpeta de red con usuario y contraseña: el agente es SYSTEM y, en una red de casa (sin dominio), Windows no le
    deja entrar en la carpeta de otro PC sin ellos (visto el 29/12/2026: sin esto la imagen a red fallaba siempre).
    Devuelve '' si todo bien o el motivo del fallo (sin la contraseña)."""
    if not dest.startswith("\\\\") or not usuario or SYSTEM != "windows":
        return ""
    _run(["net", "use", dest, "/delete", "/y"], timeout=60)
    r = _run(["net", "use", dest, clave or "", f"/user:{usuario}", "/persistent:no"], timeout=120)
    if r.returncode != 0:
        texto = ((r.stdout or "") + " " + (r.stderr or "")).replace(clave or "\0", "***").strip()
        return ("No se puede entrar en la carpeta de red " + dest + " con su usuario: " + texto[-300:] +
                " (¿está encendido el servidor? Si cambiaste algo, pulsa otra vez «Guardarla en el servidor OCTOPUS»)")
    return ""


def desconectar(dest: str, usuario: str | None) -> None:
    if dest.startswith("\\\\") and usuario and SYSTEM == "windows":
        _run(["net", "use", dest, "/delete", "/y"], timeout=60)


def ocupado() -> str:
    """Motivo si la persona está usando el ordenador a fondo (entonces la imagen se deja para luego)."""
    try:
        import time
        import octopus_discreto as d
        p = d._Procesador()
        p.medir(None)
        time.sleep(3)
        cpu = p.medir(None)
        enchufado, bat = d.medir_bateria()
        # la gráfica con el contador en inglés de Windows (con typeperf, en un Windows en español no se medía)
        try:
            gpu = d._PdhGrafica().medir() if SYSTEM == "windows" else d.medir_grafica()
        except Exception:
            gpu = None
        estado, motivo = d.decidir(cpu, gpu, enchufado, bat)
        return motivo if estado != "libre" else ""
    except Exception:
        return ""


def hacer(destino: str, incluir: str | None = None, mirar_si_ocupado: bool = True,
          usuario: str | None = None, clave: str | None = None) -> dict:
    """Hace la imagen. incluir=None: todo lo necesario para arrancar Windows (-allCritical)."""
    ok, motivo = disponible()
    if not ok:
        return {"status": "error", "message": motivo}
    dest = destino_valido(destino)
    if not dest:
        return {"status": "error", "message": "El destino tiene que ser otra unidad (por ejemplo E:) o una carpeta de "
                                              "red (\\\\NAS\\copias)."}
    sistema = os.environ.get("SystemDrive", "C:").upper()
    if dest.upper() == sistema and not incluir:
        return {"status": "error", "message": "La imagen no puede guardarse en el mismo disco del sistema (si se "
                                              "rompe, se pierde todo a la vez). Conecta un disco USB."}
    if dest.startswith("\\\\") and _es_este_equipo(dest):
        return {"status": "error", "message": "La imagen de este ordenador no puede guardarse en una carpeta de él "
                                              "mismo (si se rompe, se pierde todo a la vez). Usa un disco USB."}
    if mirar_si_ocupado:
        m = ocupado()
        if m:
            return {"status": "pospuesta", "message": f"Se deja para luego para no molestar ({m})."}
    fallo = conectar(dest, usuario, clave)
    if fallo:
        return {"status": "error", "message": fallo}
    cmd = [_wbadmin(), "start", "backup", f"-backupTarget:{dest}", "-quiet"]
    cmd += [f"-include:{incluir}"] if incluir else ["-allCritical"]
    try:
        r = _run(cmd, timeout=12 * 3600)
        lista = versiones(dest) if r.returncode == 0 else []
    finally:
        desconectar(dest, usuario)
    if r.returncode != 0:
        texto = (r.stdout + "\n" + r.stderr).strip()
        return {"status": "error", "message": texto[-800:] or "wbadmin falló"}
    return {"status": "success", "destino": dest, "versiones": lista[:5]}


def fecha_local(version: str) -> str:
    """wbadmin da la hora en UTC y a la americana (12/31/2026-21:39): para la persona, 31/12/2026 22:39."""
    from datetime import datetime, timezone
    try:
        dt = datetime.strptime(str(version).strip(), "%m/%d/%Y-%H:%M").replace(tzinfo=timezone.utc)
        return dt.astimezone().strftime("%d/%m/%Y %H:%M")
    except ValueError:
        return str(version)


def _maquina() -> str:
    import socket
    return os.environ.get("COMPUTERNAME") or socket.gethostname()


def versiones(destino: str, usuario: str | None = None, clave: str | None = None) -> list[str]:
    """Las imágenes de ESTE equipo en ese destino (la más nueva primero), como las da Windows (MM/DD/AAAA-HH:MM, UTC).
    Con -machine: en una carpeta compartida por varios equipos, sin él se mezclan (revisión 14 de Antigravity)."""
    dest = destino_valido(destino)
    if not dest or not _wbadmin():
        return []
    cmd = [_wbadmin(), "get", "versions", f"-backupTarget:{dest}", f"-machine:{_maquina()}"]
    if usuario:
        if conectar(dest, usuario, clave):
            return []
        try:
            r = _run(cmd, timeout=300)
        finally:
            desconectar(dest, usuario)
    else:
        r = _run(cmd, timeout=300)
    vistas = list(dict.fromkeys(_RE_VERSION.findall(r.stdout or "")))
    return list(reversed(vistas))


COMO_RECUPERAR = [
    "Si Windows todavía arranca, no hace falta pendrive: mantén pulsada la tecla Mayúsculas mientras haces clic en "
    "Inicio → Encendido → Reiniciar, y suéltala cuando salga la pantalla azul.",
    "Si ni arranca (o el disco es nuevo): arranca desde un USB de instalación de Windows (gratis: en otro PC, busca "
    "«Media Creation Tool» de Microsoft), pulsando F12, F9, F8 o Esc al encender → Siguiente → «Reparar el equipo».",
    "Si la imagen está en un disco USB, conéctalo. Si está en el servidor OCTOPUS (carpeta de red), conecta el PC por "
    "cable a la red de casa: Windows te pedirá la carpeta, el usuario y la contraseña que salen en esta página.",
    "En la pantalla azul: Solucionar problemas → Opciones avanzadas → «Ver más opciones de recuperación» → "
    "«Recuperación de imagen del sistema» → elige la imagen más reciente → Siguiente.",
    "Al terminar, el ordenador queda como estaba el día de la imagen. Lo posterior, recupéralo con OCTOPUS.",
]

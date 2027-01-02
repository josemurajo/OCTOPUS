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


def _run(cmd: list[str], ocultar: str = "", env: dict | None = None, timeout: int = 120) -> tuple[int, str]:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=timeout, creationflags=0x08000000,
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


# Monta el disco de la imagen en SOLO LECTURA (sin letra, en una carpeta), lee de verdad el núcleo de Windows, su
# registro y unos archivos de usuario (huella SHA-256) y lo desmonta siempre. Viene en Windows Home y Pro.
_PS_COMPROBAR_VHDX = r"""
$ErrorActionPreference = 'Stop'
$vhdx = $env:OCTOPUS_VHDX
$mnt  = $env:OCTOPUS_MNT
$img  = $null
try {
    $img  = Mount-DiskImage -ImagePath $vhdx -Access ReadOnly -NoDriveLetter -PassThru
    $disk = Get-DiskImage -ImagePath $vhdx | Get-Disk
    $okWin = $false; $salud = ''; $items = @()
    foreach ($p in @(Get-Partition -DiskNumber $disk.Number | Where-Object { $_.Size -gt 50MB })) {
        $vol = $p | Get-Volume -ErrorAction SilentlyContinue
        if (-not $vol -or $vol.FileSystem -ne 'NTFS') { continue }
        New-Item -ItemType Directory -Path $mnt -Force | Out-Null
        Add-PartitionAccessPath -DiskNumber $p.DiskNumber -PartitionNumber $p.PartitionNumber -AccessPath $mnt
        try {
            $k = Join-Path $mnt 'Windows\System32\ntoskrnl.exe'
            $rs = Join-Path $mnt 'Windows\System32\config\SYSTEM'
            $rw = Join-Path $mnt 'Windows\System32\config\SOFTWARE'
            if ((Test-Path $k) -and (Test-Path $rs) -and (Test-Path $rw)) {
                $okWin = $true; $salud = [string]$vol.HealthStatus
                foreach ($f in @($k, $rs)) {
                    $h = (Get-FileHash -LiteralPath $f -Algorithm SHA256).Hash.Substring(0, 12).ToLower()
                    $items += "$((Split-Path $f -Leaf)) ($h)"
                }
                $usr = Join-Path $mnt 'Users'
                if (Test-Path $usr) {
                    foreach ($m in @(Get-ChildItem -LiteralPath $usr -File -Recurse -Depth 3 -ErrorAction SilentlyContinue |
                            Where-Object { $_.Length -gt 0 -and $_.Length -lt 50MB -and $_.Name -notmatch '^(NTUSER|desktop\.ini)' } |
                            Select-Object -First 3)) {
                        $h = (Get-FileHash -LiteralPath $m.FullName -Algorithm SHA256).Hash.Substring(0, 12).ToLower()
                        $items += "$($m.Name) ($h)"
                    }
                }
            }
        } finally {
            Remove-PartitionAccessPath -DiskNumber $p.DiskNumber -PartitionNumber $p.PartitionNumber -AccessPath $mnt -ErrorAction SilentlyContinue
        }
        if ($okWin) { break }
    }
    @{ ok = $okWin; salud = $salud; comprobados = $items } | ConvertTo-Json -Compress
} finally {
    if ($img) { Dismount-DiskImage -ImagePath $vhdx -ErrorAction SilentlyContinue | Out-Null }
    if (Test-Path $mnt) { Remove-Item -LiteralPath $mnt -Force -ErrorAction SilentlyContinue }
}
"""


def leer_log_recuperacion(base: Path, hostname: str, run_id: str, maquina: str = "") -> dict:
    """Lo que va escribiendo el equipo desde su menú de recuperación (agentes/octopus_recuperar_imagen.py) en la
    carpeta de las imágenes: «OCTOPUS_ESTADO=<orden> WINRE_INICIO / RESTAURANDO / OK / ERROR motivo»."""
    import re as _re
    dir_img = carpeta(base)
    candidatos = []
    for nombre in (maquina, hostname):
        n = (nombre or "").strip()
        if n and n.lower() not in [c.lower() for c in candidatos]:
            candidatos.append(n)
    f = None
    for nombre in candidatos:
        p = dir_img / f"octopus_recuperacion_{nombre}.log"
        if p.is_file():
            f = p
            break
    if f is None and dir_img.is_dir():
        objetivos = {f"octopus_recuperacion_{c.lower()}.log" for c in candidatos}
        f = next((p for p in dir_img.iterdir() if p.is_file() and p.name.lower() in objetivos), None)
    if f is None:
        return {}
    try:
        texto = f.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {}
    estado, detalle, empezo_restaurar = "", "", False
    for linea in texto.splitlines():
        m = _re.match(rf"^OCTOPUS_ESTADO={_re.escape(run_id)}\s+(\S+)(?:\s+(.*))?$", linea.strip())
        if m:
            estado, detalle = m.group(1), (m.group(2) or "").strip()
            if estado.upper() == "RESTAURANDO":
                empezo_restaurar = True
    return {"estado": estado, "detalle": detalle, "empezo_restaurar": empezo_restaurar,
            "cola": "\n".join(texto.splitlines()[-15:])} if estado else {}


def leer_specs(ruta):
    """True si BackupSpecs.xml se lee; si no, el motivo. Windows no siempre lo escribe como dice su cabecera (UTF-16,
    o letras como «ñ» en la codificación de Windows): se prueban esas antes de darlo por dañado. Pasó con la imagen
    real del portátil el 02/01/2027 («not well-formed (invalid token)»), que Windows sí daba por buena."""
    import re
    import xml.etree.ElementTree as ET
    try:
        datos = Path(ruta).read_bytes()
    except OSError as exc:
        return str(exc)
    if not datos.strip(b"\x00 \r\n\t"):
        return "está vacío"
    try:
        ET.fromstring(datos)
        return True
    except ET.ParseError as exc:
        primero = exc
    for cod in ("utf-16", "utf-8-sig", "cp1252", "latin-1"):
        try:
            texto = datos.decode(cod)
        except (UnicodeDecodeError, LookupError):
            continue
        texto = re.sub(r"^\ufeff?\s*<\?xml[^>]*\?>", "", texto.lstrip("\ufeff")).replace("\x00", "")
        try:
            ET.fromstring(texto)
            return True
        except ET.ParseError:
            continue
    pos = getattr(primero, "position", (1, 0))
    linea = datos.split(b"\n")[pos[0] - 1] if pos[0] - 1 < len(datos.split(b"\n")) else b""
    trozo = linea[max(0, pos[1] - 20):pos[1] + 20]
    return f"{primero} (cerca de: {trozo!r})"


def comprobar_imagen(base: Path, hostname: str) -> dict:
    """Comprueba en este servidor que la imagen de `hostname` sirve de verdad (no solo que «el archivo existe»): su
    estructura (catálogo, BackupSpecs.xml) y su disco montado en solo lectura, leyendo Windows y unos archivos
    (revisión 14 de Antigravity). Funciona con el equipo apagado. Nunca escribe en la imagen."""
    ok, motivo = disponible()
    if not ok:
        return {"ok": False, "mensaje": motivo}
    raiz = carpeta(base) / "WindowsImageBackup"
    equipo = next((p for p in raiz.iterdir() if p.is_dir() and p.name.lower() == hostname.lower()), None) \
        if raiz.is_dir() else None
    if not equipo:
        return {"ok": False, "mensaje": f"No hay ninguna imagen de {hostname} en la carpeta del servidor."}
    if not (equipo / "Catalog" / "GlobalCatalog").is_file():
        return {"ok": False, "mensaje": "Falta el catálogo de la imagen: Windows no la reconocería."}
    backups = sorted((p for p in equipo.iterdir() if p.is_dir() and p.name.startswith("Backup ")),
                     key=lambda p: p.name, reverse=True)
    if not backups:
        return {"ok": False, "mensaje": "No hay ninguna imagen completa dentro de la carpeta."}
    ult = backups[0]
    specs = leer_specs(ult / "BackupSpecs.xml")
    if specs is not True:
        return {"ok": False, "mensaje": f"La descripción de la imagen (BackupSpecs.xml) falta o está dañada: {specs}"}
    discos = sorted(ult.glob("*.vhd*"), key=lambda p: p.stat().st_size, reverse=True)
    if not discos or discos[0].stat().st_size < 100 * 1024 ** 2:
        return {"ok": False, "mensaje": "No está el disco de Windows dentro de la imagen."}
    import json
    import tempfile
    mnt = Path(tempfile.gettempdir()) / f"octopus_vhdx_{os.getpid()}"
    c, s = _run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _PS_COMPROBAR_VHDX],
                env={"OCTOPUS_VHDX": str(discos[0]), "OCTOPUS_MNT": str(mnt)}, timeout=900)
    if c != 0:
        return {"ok": False, "mensaje": "No se pudo abrir el disco de la imagen (en solo lectura): " + s[-300:]}
    try:
        d = json.loads(s.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"ok": False, "mensaje": "Respuesta rara al abrir el disco de la imagen: " + s[-200:]}
    if not d.get("ok"):
        return {"ok": False, "mensaje": "El disco de la imagen se abre, pero no tiene Windows dentro."}
    gb = round(sum(p.stat().st_size for p in discos) / 1024 ** 3, 1)
    comp = [str(x) for x in (d.get("comprobados") or [])]
    return {"ok": True, "carpeta": ult.name, "tamano_gb": gb, "comprobados": comp,
            "mensaje": f"Imagen sana ({gb} GB): Windows y los archivos se leen bien. Comprobados: {', '.join(comp[:5])}."}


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

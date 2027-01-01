#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026-2027 José Murillo Rajo · OCTOPUS Zero-Touch (ver LICENSE y NOTICE)
"""
OCTOPUS - Catálogo de sistemas operativos oficiales y caché local del servidor (Fase 3, Encargo 18).

Por qué existe:
  - El instalador de OCTOPUS en GitHub NO incluye imágenes de sistemas (pesarían gigabytes) ni redistribuye ISOs de
    Microsoft (prohibido por licencia).
  - En su lugar, lleva un catálogo JSON pequeño (`lib/catalogo_sistemas.json`) con enlaces oficiales y la huella
    SHA-256 oficial (o la URL oficial donde el fabricante publica su SHA256SUMS).
  - Las imágenes Linux se descargan SOLO bajo demanda, con permiso de un administrador, verificando el SHA-256 antes
    de moverlas a la caché `<instalación>/sistemas/`.
  - Las ISOs de Windows las baja la persona de Microsoft y las pone en OCTOPUS una sola vez; OCTOPUS comprueba que
    contienen `sources\\install.wim` o `sources\\install.esd` antes de guardarlas en la caché.
  - La carpeta `<instalación>/sistemas/` queda cerrada solo para SYSTEM y Administradores (lib/permisos.py en Windows,
    0700 en Linux/Mac) para que ningún usuario o malware pueda envenenar una imagen antes de desplegarla.

En la Fase 3 NO se formatea ni borra ningún disco: solo catálogo, caché, validación y filtros de compatibilidad.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import struct
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

CATALOGO_DEFECTO = Path(__file__).resolve().with_name("catalogo_sistemas.json")
_RE_ID = re.compile(r"^[a-z0-9][a-z0-9._-]{1,40}$")
_RE_SHA256 = re.compile(r"^[0-9a-fA-F]{64}$")
MAX_ISO_BYTES = 12 * 1024 ** 3      # 12 GB tope razonable para una ISO / imagen de sistema
MAX_SUMS_BYTES = 2 * 1024 * 1024    # 2 MB tope para el archivo SHA256SUMS del fabricante
BLOQUE_IO = 256 * 1024


def cargar_catalogo(ruta: Path | None = None) -> list[dict]:
    """Carga el catálogo JSON de sistemas compatibles con OCTOPUS."""
    p = Path(ruta) if ruta else CATALOGO_DEFECTO
    datos = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(datos, list):
        raise ValueError("El catálogo de sistemas debe ser una lista JSON.")
    salida = []
    for item in datos:
        if not isinstance(item, dict) or not _RE_ID.fullmatch(str(item.get("id") or "")):
            continue
        salida.append(dict(item))
    return salida


def buscar_sistema(sistema_id: str, catalogo: list[dict] | None = None) -> dict | None:
    sid = (sistema_id or "").strip()
    if not _RE_ID.fullmatch(sid):
        return None
    lista = catalogo if catalogo is not None else cargar_catalogo()
    return next((x for x in lista if x.get("id") == sid), None)


def carpeta_cache(base: Path) -> Path:
    return Path(base) / "sistemas"


def proteger_cache(base: Path) -> Path:
    """Crea `<base>/sistemas/` si no existe y cierra sus permisos (solo SYSTEM y Administradores en Windows;
    0700 en Linux/Mac)."""
    dir_sis = carpeta_cache(base)
    dir_sis.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        try:
            import permisos as _perm
            _perm.proteger([(dir_sis, False)], log=lambda *_: None)
        except Exception:
            pass
    else:
        try:
            os.chmod(dir_sis, 0o700)
        except OSError:
            pass
    return dir_sis


def _dir_sistema(base: Path, sistema_id: str) -> Path:
    if not _RE_ID.fullmatch(sistema_id or ""):
        raise ValueError("Identificador de sistema no válido.")
    raiz = carpeta_cache(base).resolve()
    dest = (raiz / sistema_id).resolve()
    if dest.parent != raiz:
        raise ValueError("Ruta fuera de la caché de sistemas.")
    return dest


def espacio_libre_gb(base: Path) -> float:
    p = Path(base)
    while not p.exists() and p != p.parent:
        p = p.parent
    try:
        return shutil.disk_usage(str(p)).free / (1024 ** 3)
    except OSError:
        return 0.0


def _formato_tamano(n_bytes: int) -> str:
    n = max(0, int(n_bytes or 0))
    if n >= 1024 ** 3:
        return f"{n / (1024 ** 3):.2f} GB"
    if n >= 1024 ** 2:
        return f"{n / (1024 ** 2):.1f} MB"
    if n >= 1024:
        return f"{n / 1024:.0f} KB"
    return f"{n} B"


def _url_permitida(url: str, permitir_http_local: bool = False) -> bool:
    try:
        u = urllib.parse.urlparse((url or "").strip())
    except ValueError:
        return False
    if u.scheme == "https" and u.netloc:
        return True
    if permitir_http_local and u.scheme == "http" and u.hostname in ("127.0.0.1", "localhost", "::1"):
        return True
    return False


# -------------------------------------------------------------------------------- huellas SHA-256 del fabricante
def extraer_sha256_de_sums(texto: str, archivo: str) -> str:
    """Extrae la huella SHA-256 (64 hex) para `archivo` desde SHA256SUMS (GNU), CHECKSUM (Fedora/BSD) o una sola línea."""
    objetivo = Path(archivo or "").name.lower()
    lineas = [l.strip() for l in (texto or "").splitlines() if l.strip() and not l.strip().startswith("#")]
    if len(lineas) == 1 and _RE_SHA256.fullmatch(lineas[0]):
        return lineas[0].lower()
    for linea in lineas:
        # Formato GNU: "<64hex>  archivo" o "<64hex> *./archivo"
        m = re.match(r"^([0-9a-fA-F]{64})\s+[\*\s]*(.+)$", linea)
        if m:
            h, nombre = m.group(1).lower(), m.group(2).strip().lstrip("*").strip()
            if not objetivo or Path(nombre).name.lower() == objetivo:
                return h
        # Formato BSD / Fedora: "SHA256 (archivo) = <64hex>"
        m2 = re.match(r"^SHA256\s*\((.+?)\)\s*=\s*([0-9a-fA-F]{64})$", linea, re.I)
        if m2:
            nombre, h = m2.group(1).strip(), m2.group(2).lower()
            if not objetivo or Path(nombre).name.lower() == objetivo:
                return h
    return ""


def _obtener_sha256_oficial(item: dict, permitir_http_local: bool = False) -> tuple[str, str]:
    """Devuelve (sha256_esperado, error). Siempre exige una huella SHA-256 de 64 hex."""
    fijo = (item.get("sha256") or "").strip()
    if _RE_SHA256.fullmatch(fijo):
        return fijo.lower(), ""
    url_sums = (item.get("sha256_url") or "").strip()
    if not url_sums:
        return "", "Este sistema no tiene huella SHA-256 oficial ni enlace de comprobación en el catálogo."
    if not _url_permitida(url_sums, permitir_http_local):
        return "", "La URL de la huella SHA-256 no es HTTPS oficial."
    try:
        req = urllib.request.Request(url_sums, headers={"User-Agent": "OCTOPUS-ZeroTouch/3"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            datos = resp.read(MAX_SUMS_BYTES + 1)
        if len(datos) > MAX_SUMS_BYTES:
            return "", "El archivo de huellas SHA-256 del fabricante es demasiado grande."
        texto = datos.decode("utf-8", errors="replace")
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        return "", f"No se pudo descargar la huella SHA-256 oficial del fabricante: {exc}"
    archivo = (item.get("archivo_sha256") or Path(urllib.parse.urlparse(item.get("url", "")).path).name).strip()
    h = extraer_sha256_de_sums(texto, archivo)
    if not h:
        return "", f"No se encontró la huella SHA-256 de «{archivo}» en el archivo oficial del fabricante."
    return h, ""


def _nombre_seguro(nombre: str, defecto: str) -> str:
    limpio = re.sub(r"[^A-Za-z0-9._-]", "_", Path(nombre or "").name).strip("._")
    return limpio[:120] if limpio else defecto


def _escribir_meta(dir_sis: Path, meta: dict) -> None:
    tmp = dir_sis / f".meta_{secrets.token_hex(4)}.tmp"
    tmp.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, dir_sis / "meta.json")


def descargar(base: Path, sistema_id: str, catalogo: list[dict] | None = None,
              progreso_cb=None, permitir_http_local: bool = False) -> dict:
    """Descarga bajo demanda una imagen oficial del catálogo a `<base>/sistemas/<id>/`, verificando su huella
    SHA-256 antes de moverla a la caché definitiva. Si la huella no coincide, borra el archivo temporal."""
    item = buscar_sistema(sistema_id, catalogo)
    if not item:
        return {"ok": False, "mensaje": f"Sistema desconocido: {sistema_id}."}
    if not item.get("descarga_auto"):
        return {"ok": False, "mensaje": f"«{item['nombre']}» no se descarga solo: bájalo de la web oficial y súbelo aquí."}
    url = (item.get("url") or "").strip()
    if not _url_permitida(url, permitir_http_local):
        return {"ok": False, "mensaje": "La URL de descarga no es HTTPS oficial."}

    necesario_gb = max(0.2, float(item.get("tamano_aprox_mb") or 0) / 1024.0 * 1.15)
    libre = espacio_libre_gb(base)
    if libre and libre < necesario_gb:
        return {"ok": False, "mensaje": f"No hay bastante espacio libre en el servidor ({libre:.1f} GB libres; "
                                        f"hacen falta al menos {necesario_gb:.1f} GB)."}

    if progreso_cb:
        progreso_cb(0, 0, "Consultando la huella SHA-256 oficial del fabricante…")
    esperado, err = _obtener_sha256_oficial(item, permitir_http_local=permitir_http_local)
    if err:
        return {"ok": False, "mensaje": err}

    proteger_cache(base)
    dir_sis = _dir_sistema(base, sistema_id)
    dir_sis.mkdir(parents=True, exist_ok=True)
    nombre_arch = _nombre_seguro(
        item.get("archivo_sha256") or urllib.parse.urlparse(url).path,
        f"{sistema_id}.img",
    )
    tmp_arch = dir_sis / f".descarga_{secrets.token_hex(6)}.tmp"
    final_arch = dir_sis / nombre_arch

    hasher = hashlib.sha256()
    hechos = 0
    total = 0
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "OCTOPUS-ZeroTouch/3"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            try:
                total = int(resp.headers.get("Content-Length") or 0)
            except ValueError:
                total = 0
            if total > MAX_ISO_BYTES:
                return {"ok": False, "mensaje": "El archivo supera el tamaño máximo permitido (12 GB)."}
            with open(tmp_arch, "wb") as fh:
                while True:
                    trozo = resp.read(BLOQUE_IO)
                    if not trozo:
                        break
                    hechos += len(trozo)
                    if hechos > MAX_ISO_BYTES:
                        raise ValueError("El archivo supera el tamaño máximo permitido (12 GB).")
                    fh.write(trozo)
                    hasher.update(trozo)
                    if progreso_cb:
                        progreso_cb(hechos, total, f"Descargando {item['nombre']}…")
        calculado = hasher.hexdigest().lower()
        if not hmac.compare_digest(calculado, esperado.lower()):
            try:
                tmp_arch.unlink()
            except OSError:
                pass
            return {"ok": False, "mensaje": "La huella SHA-256 no coincide con la oficial del fabricante: "
                                            "el archivo se ha borrado por seguridad."}
        # Limpiar archivos antiguos de esa misma entrada de caché (si cambió el nombre de versión)
        for viejo in dir_sis.iterdir():
            if viejo.is_file() and viejo not in (tmp_arch, final_arch) and not viejo.name.startswith(".meta_"):
                try:
                    viejo.unlink()
                except OSError:
                    pass
        os.replace(tmp_arch, final_arch)
        meta = {
            "id": sistema_id,
            "nombre": item["nombre"],
            "familia": item.get("familia", "linux"),
            "tipo": item.get("tipo", "iso"),
            "archivo": nombre_arch,
            "tamano_bytes": hechos,
            "sha256": calculado,
            "origen": "oficial",
            "url": url,
            "fecha_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        _escribir_meta(dir_sis, meta)
        proteger_cache(base)
        return {"ok": True, "meta": meta,
                "mensaje": f"{item['nombre']} descargado y comprobado ({_formato_tamano(hechos)}, SHA-256 {calculado[:12]})."}
    except Exception as exc:
        try:
            if tmp_arch.exists():
                tmp_arch.unlink()
        except OSError:
            pass
        return {"ok": False, "mensaje": f"No se pudo completar la descarga: {exc}"}


# -------------------------------------------------------------------------------- validación ISO oficial Windows
def _leer_entradas_iso9660(fh, lba: int, tamano: int, joliet: bool = False) -> list[tuple[str, bool, int, int]]:
    """Lee las entradas de un directorio ISO-9660 / Joliet: [(nombre_lower, es_dir, lba, size)]."""
    if tamano <= 0 or tamano > 16 * 1024 * 1024:
        return []
    fh.seek(lba * 2048)
    datos = fh.read(tamano)
    entradas = []
    pos = 0
    while pos < len(datos):
        rec_len = datos[pos]
        if rec_len == 0:
            # Siguiente sector de 2048 bytes
            sig = ((pos // 2048) + 1) * 2048
            if sig <= pos or sig >= len(datos):
                break
            pos = sig
            continue
        if pos + rec_len > len(datos) or rec_len < 34:
            break
        rec = datos[pos:pos + rec_len]
        ext_lba = struct.unpack("<I", rec[2:6])[0]
        ext_size = struct.unpack("<I", rec[10:14])[0]
        flags = rec[25]
        name_len = rec[32]
        raw_name = rec[33:33 + name_len]
        if raw_name not in (b"\x00", b"\x01"):
            try:
                nombre = raw_name.decode("utf-16-be", errors="ignore") if joliet else raw_name.decode("latin-1", errors="ignore")
            except Exception:
                nombre = ""
            nombre = nombre.split(";", 1)[0].rstrip(".").strip().lower()
            if nombre:
                entradas.append((nombre, bool(flags & 0x02), ext_lba, ext_size))
        pos += rec_len
    return entradas


def _buscar_install_en_iso9660(ruta_iso: Path) -> tuple[bool, bool, str]:
    """Devuelve (tiene_firma_iso, encontrado, detalle) leyendo ISO-9660 / Joliet en Python puro."""
    try:
        with open(ruta_iso, "rb") as fh:
            firma_iso = False
            es_udf = False
            raices = []
            # Revisar descriptores de volumen a partir del sector 16 (32 KiB)
            for sector in range(16, 48):
                fh.seek(sector * 2048)
                buf = fh.read(2048)
                if len(buf) < 2048:
                    break
                ident = buf[1:6]
                if ident == b"CD001":
                    firma_iso = True
                    vtype = buf[0]
                    if vtype in (1, 2):   # Primary (1) o Supplementary/Joliet (2)
                        esc = buf[88:91]
                        joliet = (vtype == 2) and esc in (b"%/@", b"%/C", b"%/E")
                        root_rec = buf[156:190]
                        if len(root_rec) >= 34:
                            r_lba = struct.unpack("<I", root_rec[2:6])[0]
                            r_size = struct.unpack("<I", root_rec[10:14])[0]
                            raices.append((r_lba, r_size, joliet))
                    elif vtype == 255:
                        # Seguimos unos sectores por si hay descriptores BEA01/NSR02/NSR03 (UDF) justo detrás
                        pass
                elif ident in (b"BEA01", b"NSR02", b"NSR03", b"TEA01"):
                    es_udf = True
            for r_lba, r_size, joliet in raices:
                for nombre, es_dir, s_lba, s_size in _leer_entradas_iso9660(fh, r_lba, r_size, joliet):
                    if es_dir and nombre == "sources":
                        for f_nom, f_dir, _f_lba, f_size in _leer_entradas_iso9660(fh, s_lba, s_size, joliet):
                            if not f_dir and f_nom in ("install.wim", "install.esd") and f_size > 0:
                                return True, True, f"sources\\{f_nom}"
            return (firma_iso or es_udf), False, ("udf" if es_udf else "")
    except OSError:
        return False, False, ""


def _buscar_install_con_herramientas(ruta_iso: Path) -> str:
    """Para ISOs UDF oficiales de Microsoft (donde el puente ISO-9660 solo trae README.TXT): usa 7z/bsdtar/isoinfo o
    en Windows Mount-DiskImage en solo lectura. Devuelve 'sources\\install.wim'|'sources\\install.esd' o ''."""
    objetivos = {"sources/install.wim", "sources/install.esd"}
    for bin_name, args in (
        ("7z", ["7z", "l", "-ba", str(ruta_iso)]),
        ("7zz", ["7zz", "l", "-ba", str(ruta_iso)]),
        ("bsdtar", ["bsdtar", "-tf", str(ruta_iso)]),
        ("isoinfo", ["isoinfo", "-f", "-i", str(ruta_iso)]),
    ):
        if not shutil.which(bin_name):
            continue
        try:
            r = subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=90,
                               stdin=subprocess.DEVNULL, creationflags=0x08000000 if os.name == "nt" else 0)
            if r.returncode != 0:
                continue
            for linea in (r.stdout or "").splitlines():
                norm = linea.replace("\\", "/").lower()
                for obj in objetivos:
                    if obj in norm:
                        return obj.replace("/", "\\")
        except (OSError, subprocess.SubprocessError):
            continue

    if os.name == "nt":
        ps = (
            "$ErrorActionPreference='Stop'; $img=$null; try { "
            "$img = Mount-DiskImage -ImagePath $env:OCTOPUS_ISO -Access ReadOnly -PassThru; "
            "$vol = ($img | Get-Volume | Select-Object -First 1); "
            "if ($vol -and $vol.DriveLetter) { "
            "  $d = $vol.DriveLetter + ':'; "
            "  if (Test-Path \"$d\\sources\\install.wim\") { Write-Output 'sources\\install.wim' } "
            "  elseif (Test-Path \"$d\\sources\\install.esd\") { Write-Output 'sources\\install.esd' } "
            "} } finally { if ($img) { Dismount-DiskImage -ImagePath $env:OCTOPUS_ISO -ErrorAction SilentlyContinue | Out-Null } }"
        )
        try:
            r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                               capture_output=True, text=True, errors="replace", timeout=120,
                               stdin=subprocess.DEVNULL, creationflags=0x08000000,
                               env={**os.environ, "OCTOPUS_ISO": str(ruta_iso)})
            for linea in (r.stdout or "").splitlines():
                limpia = linea.strip().lower()
                if limpia in ("sources\\install.wim", "sources\\install.esd"):
                    return limpia
        except (OSError, subprocess.SubprocessError):
            pass
    return ""


def validar_iso_windows(ruta_iso: Path) -> tuple[bool, str]:
    """Comprueba que `ruta_iso` es una ISO oficial de Windows válida (con `sources\\install.wim` o `sources\\install.esd`)."""
    p = Path(ruta_iso)
    if not p.is_file():
        return False, "No se encuentra el archivo ISO indicado."
    try:
        tam = p.stat().st_size
    except OSError as exc:
        return False, f"No se puede leer la ISO: {exc}"
    if tam < 36 * 1024:
        return False, "El archivo es demasiado pequeño para ser una imagen ISO de Windows."
    if tam > MAX_ISO_BYTES:
        return False, "El archivo supera el límite permitido (12 GB)."

    es_iso, encontrado, detalle = _buscar_install_en_iso9660(p)
    if not es_iso:
        return False, "Este archivo no es una imagen ISO válida (falta la cabecera ISO-9660/UDF)."
    if encontrado:
        return True, f"ISO de Windows válida ({detalle} encontrado)."

    herr = _buscar_install_con_herramientas(p)
    if herr:
        return True, f"ISO de Windows válida ({herr} encontrado)."

    return False, ("Esta ISO no parece una imagen oficial de instalación de Windows "
                   "(no se encontró sources\\install.wim ni sources\\install.esd).")


def importar_iso_windows(base: Path, sistema_id: str, ruta_origen: Path, catalogo: list[dict] | None = None,
                         mover: bool = False, progreso_cb=None) -> dict:
    """Valida una ISO oficial de Windows (`sources\\install.wim` o `.esd`) y la guarda en `<base>/sistemas/<id>/`
    calculando su SHA-256 y cerrando permisos con `lib/permisos.py`."""
    item = buscar_sistema(sistema_id, catalogo)
    if not item or item.get("familia") != "windows":
        return {"ok": False, "mensaje": "Elige Windows 10 o Windows 11 para guardar una ISO de Windows."}
    origen = Path(ruta_origen)
    ok_val, msg_val = validar_iso_windows(origen)
    if not ok_val:
        return {"ok": False, "mensaje": msg_val}

    tam = origen.stat().st_size
    if not mover:
        libre_gb = espacio_libre_gb(base)
        necesario_gb = (tam / (1024 ** 3)) + 0.5
        if libre_gb and libre_gb < necesario_gb:
            return {"ok": False, "mensaje": f"No hay sitio libre en el servidor ({libre_gb:.1f} GB libres; "
                                            f"la ISO ocupa {tam / (1024 ** 3):.1f} GB)."}

    proteger_cache(base)
    dir_sis = _dir_sistema(base, sistema_id)
    dir_sis.mkdir(parents=True, exist_ok=True)
    nombre_arch = f"{sistema_id}.iso"
    final_arch = dir_sis / nombre_arch
    tmp_arch = dir_sis / f".iso_{secrets.token_hex(6)}.tmp"
    hasher = hashlib.sha256()
    hechos = 0
    try:
        if mover and origen.resolve().parent == dir_sis.resolve():
            # Ya está en el directorio destino (p. ej. subida por trozos): solo calcular SHA-256 y renombrar
            with open(origen, "rb") as src:
                while True:
                    b = src.read(BLOQUE_IO)
                    if not b:
                        break
                    hasher.update(b)
                    hechos += len(b)
                    if progreso_cb:
                        progreso_cb(hechos, tam, "Calculando huella SHA-256…")
            os.replace(origen, final_arch)
        else:
            with open(origen, "rb") as src, open(tmp_arch, "wb") as dst:
                while True:
                    b = src.read(BLOQUE_IO)
                    if not b:
                        break
                    dst.write(b)
                    hasher.update(b)
                    hechos += len(b)
                    if progreso_cb:
                        progreso_cb(hechos, tam, f"Copiando {item['nombre']} a la caché…")
            os.replace(tmp_arch, final_arch)
            if mover:
                try:
                    origen.unlink()
                except OSError:
                    pass
        calculado = hasher.hexdigest().lower()
        meta = {
            "id": sistema_id,
            "nombre": item["nombre"],
            "familia": "windows",
            "tipo": "iso_usuario",
            "archivo": nombre_arch,
            "tamano_bytes": hechos,
            "sha256": calculado,
            "origen": "usuario",
            "validacion": msg_val,
            "fecha_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        _escribir_meta(dir_sis, meta)
        proteger_cache(base)
        return {"ok": True, "meta": meta,
                "mensaje": f"{item['nombre']} guardada en caché ({_formato_tamano(hechos)}). {msg_val}"}
    except Exception as exc:
        try:
            if tmp_arch.exists():
                tmp_arch.unlink()
        except OSError:
            pass
        return {"ok": False, "mensaje": f"No se pudo guardar la ISO en la caché: {exc}"}


# -------------------------------------------------------------------------------- gestor de caché
def estado_cache(base: Path, catalogo: list[dict] | None = None) -> dict:
    """Devuelve qué sistemas hay guardados en `<base>/sistemas/`, cuánto ocupan y cuánto queda libre."""
    dir_sis = carpeta_cache(base)
    cat_map = {x["id"]: x for x in (catalogo if catalogo is not None else cargar_catalogo())}
    items = []
    por_id = {}
    total = 0
    if dir_sis.is_dir():
        for sub in sorted(dir_sis.iterdir(), key=lambda p: p.name):
            if not sub.is_dir() or not _RE_ID.fullmatch(sub.name):
                continue
            meta_f = sub / "meta.json"
            if not meta_f.is_file():
                continue
            try:
                meta = json.loads(meta_f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            arch = sub / str(meta.get("archivo") or "")
            if not arch.is_file():
                continue
            try:
                tam = arch.stat().st_size
            except OSError:
                continue
            sid = sub.name
            cat = cat_map.get(sid, {})
            info = {
                "id": sid,
                "nombre": meta.get("nombre") or cat.get("nombre") or sid,
                "familia": meta.get("familia") or cat.get("familia") or "",
                "tipo": meta.get("tipo") or cat.get("tipo") or "",
                "archivo": arch.name,
                "ruta": str(arch),
                "tamano_bytes": tam,
                "tamano_texto": _formato_tamano(tam),
                "sha256": str(meta.get("sha256") or ""),
                "sha256_corto": str(meta.get("sha256") or "")[:12],
                "origen": meta.get("origen") or "oficial",
                "fecha_utc": meta.get("fecha_utc") or "",
            }
            items.append(info)
            por_id[sid] = info
            total += tam
    return {
        "carpeta": str(dir_sis),
        "items": items,
        "por_id": por_id,
        "total_bytes": total,
        "total_texto": _formato_tamano(total),
        "libre_gb": round(espacio_libre_gb(base), 1),
    }


def borrar_de_cache(base: Path, sistema_id: str, catalogo: list[dict] | None = None) -> tuple[bool, str]:
    """Borra un sistema concreto de `<base>/sistemas/<sistema_id>` con comprobación estricta de ruta."""
    if not _RE_ID.fullmatch(sistema_id or ""):
        return False, "Identificador de sistema no válido."
    try:
        dir_sis = _dir_sistema(base, sistema_id)
    except ValueError as exc:
        return False, str(exc)
    if not dir_sis.is_dir():
        return False, "Ese sistema no está en la caché."
    try:
        shutil.rmtree(dir_sis)
        return True, "Sistema borrado de la caché del servidor."
    except OSError as exc:
        return False, f"No se pudo borrar de la caché: {exc}"


# -------------------------------------------------------------------------------- compatibilidad por equipo
def _capacidades_de(info_reinstalar: dict, so_equipo: str) -> dict:
    """Extrae las capacidades reales del hardware desde la respuesta de `octopus_reinstalar.py` (con respaldo para
    agentes de versiones anteriores que aún no envían el bloque `capacidades`)."""
    so = (so_equipo or "").lower()
    cap = info_reinstalar.get("capacidades") if isinstance(info_reinstalar, dict) else None
    destinos = (info_reinstalar.get("destinos") or {}) if isinstance(info_reinstalar, dict) else {}
    if isinstance(cap, dict) and cap:
        return {
            "so": cap.get("so") or so,
            "uefi": bool(cap.get("uefi")),
            "tpm2": bool(cap.get("tpm2")),
            "secure_boot": bool(cap.get("secure_boot")),
            "ram_gb": float(cap.get("ram_gb") or 0),
            "win11": bool(cap.get("win11")),
            "arquitectura": str(cap.get("arquitectura") or "").lower(),
            "puede_linux": "linux" in destinos,
            "puede_windows": "windows" in destinos,
            "puede_macos": "macos" in destinos,
        }
    # Respaldo leyendo `destinos` (agentes 3.1.6-3.1.13 antes de actualizarse)
    txt_win = str(destinos.get("windows") or "")
    puede_win = "windows" in destinos
    puede_lin = "linux" in destinos
    puede_mac = "macos" in destinos or so == "macos"
    win11 = puede_win and txt_win.startswith("Windows 11")
    return {
        "so": so,
        "uefi": bool(puede_win or puede_lin or puede_mac),
        "tpm2": win11,
        "secure_boot": win11,
        "ram_gb": 4.0 if win11 else (2.0 if (puede_win or puede_lin) else 0.0),
        "win11": win11,
        "arquitectura": "arm64" if (so == "macos" and "Apple" in str((info_reinstalar or {}).get("no_se_puede", {}).get("windows", ""))) else "x86_64",
        "puede_linux": puede_lin,
        "puede_windows": puede_win,
        "puede_macos": puede_mac,
    }


def _motivo_incompatible(item: dict, cap: dict, info_reinstalar: dict) -> str:
    """Devuelve '' si `item` es compatible con este equipo, o el motivo en español claro si NO lo es."""
    fam = item.get("familia")
    no_puede = (info_reinstalar or {}).get("no_se_puede") or {}
    if cap["so"] == "macos" or (cap["puede_macos"] and not cap["puede_linux"] and not cap["puede_windows"]):
        return str(no_puede.get(fam) or "En un Mac solo se puede reinstalar macOS (no Windows ni Linux a distancia).")
    if not cap["uefi"]:
        return "Este equipo arranca en BIOS antigua (Legacy): necesita UEFI."
    req = item.get("requisitos") or {}
    if fam == "linux" and not cap["puede_linux"]:
        return str(no_puede.get("linux") or "Este equipo no admite Linux a distancia.")
    if fam == "windows" and not cap["puede_windows"]:
        return str(no_puede.get("windows") or "Este equipo no admite Windows a distancia.")
    if item["id"] == "windows-11" and not cap["win11"]:
        faltan = []
        if not cap["tpm2"]:
            faltan.append("chip TPM 2.0")
        if not cap["secure_boot"]:
            faltan.append("Secure Boot encendido")
        if cap["ram_gb"] < float(req.get("ram_gb") or 4):
            faltan.append("4 GB de memoria")
        return "No cumple requisitos de Windows 11" + (f" (falta: {', '.join(faltan)})." if faltan else ".")
    if req.get("ram_gb") and cap["ram_gb"] and cap["ram_gb"] < float(req["ram_gb"]):
        return f"Necesita al menos {req['ram_gb']} GB de memoria."
    arqs = [a.lower() for a in (item.get("arquitecturas") or [])]
    if arqs and cap["arquitectura"] and cap["arquitectura"] not in arqs:
        return f"Solo para arquitectura {', '.join(arqs)} (este equipo es {cap['arquitectura']})."
    return ""


def compatibles_para_equipo(info_reinstalar: dict | None, so_equipo: str, cache: dict | None = None,
                            modelos_linux: list[dict] | None = None, tiene_imagen_win: bool = False,
                            catalogo: list[dict] | None = None) -> dict:
    """Devuelve los dos bloques de opciones para `templates/reinstalar.html`:
      - `nuevos`: sistemas oficiales del catálogo compatibles con ESTE equipo (con su estado de caché)
      - `no_compatibles`: sistemas descartados con el motivo claro
      - `copias_propias`: copias/imágenes propias compatibles (imagen de disco Windows, modelos Linux con copia completa)
      - `solo_macos`: texto informativo si el equipo es un Mac (macOS nunca se ofrece fuera de un Mac)
    """
    cat = catalogo if catalogo is not None else cargar_catalogo()
    por_id = (cache or {}).get("por_id") or {}
    info = info_reinstalar or {}
    so = (so_equipo or "").lower()
    nuevos, no_comp, copias_propias = [], [], []
    solo_macos = ""

    if info and info.get("status", "success") == "success" and (info.get("destinos") or info.get("no_se_puede") or info.get("capacidades")):
        cap = _capacidades_de(info, so)
        if cap["so"] == "macos" or (cap["puede_macos"] and not cap["puede_linux"] and not cap["puede_windows"]):
            solo_macos = str((info.get("destinos") or {}).get("macos") or "Reinstalar macOS desde el propio Mac.")
        for item in cat:
            motivo = _motivo_incompatible(item, cap, info)
            if motivo:
                no_comp.append({"id": item["id"], "nombre": item["nombre"], "familia": item["familia"], "motivo": motivo})
            else:
                en_c = por_id.get(item["id"])
                nuevos.append({**item, "en_cache": bool(en_c), "cache": en_c})
        # macOS siempre explicado en descartados en equipos que no son Mac
        if cap["so"] != "macos" and not cap["puede_macos"]:
            no_comp.append({
                "id": "macos", "nombre": "macOS", "familia": "macos",
                "motivo": str((info.get("no_se_puede") or {}).get("macos")
                              or "macOS solo se puede poner en un Mac (lo dice la licencia de Apple)."),
            })
        # Bloque 2: copias propias compatibles con este equipo
        if so == "windows":
            copias_propias.append({
                "tipo": "imagen_windows",
                "titulo": "Su propia imagen de disco de Windows",
                "disponible": bool(tiene_imagen_win),
                "texto": ("Ya tienes imagen de disco configurada: puedes volver a dejarlo exacto como ese día "
                          "desde «Imagen de disco» (sin formatear a mano)."
                          if tiene_imagen_win else
                          "Activa y haz una imagen de disco en «Imagen de disco» para poder volver a dejar este "
                          "Windows exactamente como hoy."),
            })
        if cap["puede_linux"]:
            for m in (modelos_linux or []):
                copias_propias.append({
                    "tipo": "modelo_linux",
                    "id": m.get("id"),
                    "titulo": f"Copia completa de «{m.get('hostname')}» (Linux)",
                    "fecha": m.get("fecha") or "",
                    "disponible": True,
                    "texto": (f"Última copia completa: {m.get('fecha')}. " if m.get("fecha") else "")
                             + "Se podrá volcar entera en este equipo y traer después tus archivos (fase 4).",
                })
    else:
        # Equipo apagado o sin comprobación aún: no ofrecer botones incompatibles a ciegas
        if so == "windows":
            copias_propias.append({
                "tipo": "imagen_windows",
                "titulo": "Su propia imagen de disco de Windows",
                "disponible": bool(tiene_imagen_win),
                "texto": "Enciende el equipo para comprobar su hardware, o entra en «Imagen de disco».",
            })
    return {"nuevos": nuevos, "no_compatibles": no_comp, "copias_propias": copias_propias, "solo_macos": solo_macos}

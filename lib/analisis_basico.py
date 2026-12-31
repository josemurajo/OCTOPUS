# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 José Murillo Rajo · OCTOPUS Zero-Touch (ver LICENSE y NOTICE)
"""Análisis estático seguro en Python puro (solo lectura de bytes, nunca ejecuta nada)."""
from __future__ import annotations

import hashlib
import io
import ipaddress
import math
import os
import re
import struct
import tarfile
import zipfile
from datetime import datetime, timezone

RANSOM_EXT = {".locked", ".encrypted", ".enc", ".crypt", ".crypted", ".crypto", ".lockbit", ".ryk", ".wncry",
              ".wnry", ".cerber", ".locky", ".djvu", ".conti", ".phobos", ".makop", ".ransom", ".akira", ".royal"}
NOTE_WORDS = ("decrypt", "ransom", "recover", "readme", "restore_files", "how_to", "rescate")
SCRIPT_EXT = {".ps1", ".vbs", ".js", ".jse", ".bat", ".cmd", ".hta", ".sh", ".py", ".scr", ".lnk", ".wsf", ".jar"}
EXEC_EXT = {".exe", ".dll", ".sys", ".com", ".msi", ".so", ".elf", ".bin"}
IMPORTS_SOSPECHOSOS = {
    "VirtualAllocEx", "WriteProcessMemory", "CreateRemoteThread", "NtUnmapViewOfSection",
    "SetWindowsHookExA", "SetWindowsHookExW", "CryptEncrypt", "CryptGenKey", "BCryptEncrypt",
    "URLDownloadToFileA", "URLDownloadToFileW", "WinExec", "ShellExecuteA", "ShellExecuteW",
    "IsDebuggerPresent", "CheckRemoteDebuggerPresent", "OpenProcessToken", "AdjustTokenPrivileges",
}

MAX_ZIP_ENTRADAS = 2000
MAX_ZIP_DESCOMPRIMIDO = 500 * 1024 * 1024
MAX_ZIP_RATIO = 100.0


def entropia(data: bytes) -> float:
    if not data:
        return 0.0
    c = [0] * 256
    for b in data:
        c[b] += 1
    n = len(data)
    return -sum(x / n * math.log2(x / n) for x in c if x)


def detectar_tipo_magic(data: bytes) -> str:
    if data.startswith(b"MZ"):
        return "Ejecutable Windows (PE / MZ)"
    if data.startswith(b"\x7fELF"):
        return "Ejecutable Linux (ELF)"
    if data.startswith(b"\x4c\x00\x00\x00\x01\x14\x02\x00"):
        return "Acceso directo de Windows (.lnk)"
    if data.startswith(b"%PDF-"):
        return "Documento PDF"
    if data.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        return "Documento Office clásico (OLE2)"
    if data.startswith(b"PK\x03\x04"):
        return "Archivo ZIP / Office OOXML"
    if data.startswith(b"7z\xbc\xaf\x27\x1c"):
        return "Archivo 7-Zip"
    if data.startswith(b"\x1f\x8b"):
        return "Archivo GZIP"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "Imagen PNG"
    if data.startswith(b"\xff\xd8\xff"):
        return "Imagen JPEG"
    return "Datos / texto"


def inspeccionar_lnk(data: bytes) -> str:
    """Extrae cadenas legibles de un .lnk (Windows Shell Link) sin ejecutarlo."""
    if not data.startswith(b"\x4c\x00\x00\x00\x01\x14\x02\x00"):
        return ""
    partes = []
    for m in re.finditer(rb"(?:[\x20-\x7e]\x00){5,260}", data):
        s = m.group(0).decode("utf-16le", "ignore").strip()
        if any(k in s.lower() for k in ("powershell", "cmd", "mshta", "wscript", "cscript", "http", ".exe", ".bat", ".ps1", "\\")):
            partes.append(s)
    for m in re.finditer(rb"[\x20-\x7e]{6,260}", data):
        s = m.group(0).decode("ascii", "ignore").strip()
        if any(k in s.lower() for k in ("powershell", "cmd", "mshta", "http", ".exe", ":\\")):
            partes.append(s)
    return " | ".join(dict.fromkeys(partes))[:500]


def inspeccionar_pdf(data: bytes) -> list[str]:
    if not data.startswith(b"%PDF-"):
        return []
    hallazgos = []
    for etiqueta, desc in ((b"/JavaScript", "contiene JavaScript"), (b"/JS", "contiene /JS"),
                           (b"/OpenAction", "acción automática al abrir (/OpenAction)"),
                           (b"/AA", "acción adicional (/AA)"), (b"/Launch", "intenta lanzar un programa (/Launch)"),
                           (b"/EmbeddedFile", "contiene archivo incrustado (/EmbeddedFile)")):
        n = data.count(etiqueta)
        if n:
            hallazgos.append(f"{desc} ({n})")
    return hallazgos


def inspeccionar_comprimido(data: bytes, nombre: str) -> dict | None:
    """Lista contenido de ZIP o TAR desde memoria con límites estrictos anti-bomba (nunca extrae a disco)."""
    bio = io.BytesIO(data)
    if zipfile.is_zipfile(bio):
        bio.seek(0)
        entradas, total_uncomp, sospechosos, bomba = 0, 0, [], False
        try:
            with zipfile.ZipFile(bio, "r") as zf:
                for info in zf.infolist():
                    entradas += 1
                    total_uncomp += max(0, info.file_size)
                    ratio = (info.file_size / info.compress_size) if info.compress_size > 0 else 0
                    if entradas > MAX_ZIP_ENTRADAS or total_uncomp > MAX_ZIP_DESCOMPRIMIDO or (info.file_size > 1_000_000 and ratio > MAX_ZIP_RATIO):
                        bomba = True
                        break
                    ext = os.path.splitext(info.filename.lower())[1]
                    if ext in (EXEC_EXT | SCRIPT_EXT) or ".." in info.filename:
                        sospechosos.append(info.filename[:180])
        except Exception:
            return {"formato": "zip", "entradas": entradas, "tamano_descomprimido": total_uncomp,
                    "bomba_descompresion": bomba, "sospechosos": ["zip dañado o cifrado"]}
        return {"formato": "zip", "entradas": entradas, "tamano_descomprimido": total_uncomp,
                "bomba_descompresion": bomba, "sospechosos": sospechosos[:50]}
    if nombre.lower().endswith((".tar", ".tar.gz", ".tgz", ".tar.bz2")):
        bio.seek(0)
        entradas, total_uncomp, sospechosos, bomba = 0, 0, [], False
        try:
            with tarfile.open(fileobj=bio, mode="r:*") as tf:
                for m in tf:
                    entradas += 1
                    total_uncomp += max(0, m.size)
                    if entradas > MAX_ZIP_ENTRADAS or total_uncomp > MAX_ZIP_DESCOMPRIMIDO:
                        bomba = True
                        break
                    ext = os.path.splitext(m.name.lower())[1]
                    if ext in (EXEC_EXT | SCRIPT_EXT) or ".." in m.name or m.name.startswith("/"):
                        sospechosos.append(m.name[:180])
        except Exception:
            return None
        return {"formato": "tar", "entradas": entradas, "tamano_descomprimido": total_uncomp,
                "bomba_descompresion": bomba, "sospechosos": sospechosos[:50]}
    return None


def inspeccionar_pe(data: bytes) -> dict | None:
    if not data.startswith(b"MZ") or len(data) < 64:
        return None
    try:
        import pefile
        pe = pefile.PE(data=data, fast_load=False)
        try:
            ts = pe.FILE_HEADER.TimeDateStamp
            compilado = datetime.fromtimestamp(ts, tz=timezone.utc).isoformat().replace("+00:00", "Z") if ts else ""
            secciones = [{"nombre": s.Name.rstrip(b"\x00").decode("ascii", "replace"),
                          "tamano": s.SizeOfRawData, "entropia": round(s.get_entropy(), 2)} for s in pe.sections[:20]]
            imp_sosp = []
            if hasattr(pe, "DIRECTORY_ENTRY_IMPORT"):
                for entry in pe.DIRECTORY_ENTRY_IMPORT:
                    for imp in entry.imports:
                        nom = (imp.name or b"").decode("ascii", "ignore")
                        if nom in IMPORTS_SOSPECHOSOS:
                            imp_sosp.append(nom)
            sec_dir = pe.OPTIONAL_HEADER.DATA_DIRECTORY[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_SECURITY"]]
            return {"imphash": pe.get_imphash() or "", "compilado_utc": compilado,
                    "firmado": bool(sec_dir.VirtualAddress and sec_dir.Size),
                    "imports_sospechosos": sorted(set(imp_sosp))[:40], "secciones": secciones}
        finally:
            pe.close()
    except Exception:
        # Respaldo mínimo en Python puro (sin pefile): lee cabecera PE y secciones
        try:
            off = struct.unpack_from("<I", data, 0x3C)[0]
            if data[off:off + 4] != b"PE\x00\x00":
                return None
            num_sec = struct.unpack_from("<H", data, off + 6)[0]
            ts = struct.unpack_from("<I", data, off + 8)[0]
            opt_sz = struct.unpack_from("<H", data, off + 20)[0]
            sec_off = off + 24 + opt_sz
            secciones = []
            for i in range(min(num_sec, 16)):
                so = sec_off + i * 40
                if so + 40 > len(data):
                    break
                nom = data[so:so + 8].rstrip(b"\x00").decode("ascii", "replace")
                raw_sz, raw_ptr = struct.unpack_from("<II", data, so + 16)
                ent = round(entropia(data[raw_ptr:raw_ptr + min(raw_sz, 262144)]), 2) if raw_sz else 0.0
                secciones.append({"nombre": nom, "tamano": raw_sz, "entropia": ent})
            compilado = datetime.fromtimestamp(ts, tz=timezone.utc).isoformat().replace("+00:00", "Z") if ts else ""
            return {"imphash": "", "compilado_utc": compilado, "firmado": False,
                    "imports_sospechosos": [], "secciones": secciones}
        except Exception:
            return None


def extraer_strings_e_iocs(data: bytes) -> tuple[list[str], dict]:
    muestra = data[:4 * 1024 * 1024]  # tope 4 MB para regex seguras
    ascii_s = [m.decode("ascii", "ignore") for m in re.findall(rb"[\x20-\x7e]{5,200}", muestra)[:600]]
    utf16_s = [m.decode("utf-16le", "ignore") for m in re.findall(rb"(?:[\x20-\x7e]\x00){5,200}", muestra)[:300]]
    todas = list(dict.fromkeys(ascii_s + utf16_s))
    texto = "\n".join(todas)

    ips = []
    for ip in re.findall(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", texto):
        try:
            o = ipaddress.ip_address(ip)
            if not (o.is_private or o.is_loopback or o.is_reserved or o.is_multicast):
                ips.append(ip)
        except ValueError:
            pass
    urls = re.findall(r"https?://[^\s\"'<>]{6,220}", texto)
    onions = re.findall(r"\b[a-z2-7]{16,56}\.onion\b", texto, re.I)
    correos = re.findall(r"\b[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{2,120}\.[A-Za-z]{2,12}\b", texto)
    carteras = (re.findall(r"\b(?:bc1[ac-hj-np-z02-9]{25,59}|[13][a-km-zA-HJ-NP-Z1-9]{25,34})\b", texto)
                + re.findall(r"\b4[0-9AB][1-9A-HJ-NP-Za-km-z]{93}\b", texto))
    iocs = {
        "ips": list(dict.fromkeys(ips))[:50],
        "urls": list(dict.fromkeys(urls))[:50],
        "onions": list(dict.fromkeys(onions))[:20],
        "correos": list(dict.fromkeys(correos))[:30],
        "carteras": list(dict.fromkeys(carteras))[:20],
    }
    return todas[:200], iocs


def analizar_bytes(data: bytes, nombre: str = "muestra") -> dict:
    """Análisis estático completo en memoria sobre los bytes de un archivo."""
    nom_l = os.path.basename(nombre).lower()
    ext = os.path.splitext(nom_l)[1]
    tipo = detectar_tipo_magic(data)
    ent = round(entropia(data[:131072]), 3)
    motivos: list[str] = []

    if ext in RANSOM_EXT:
        motivos.append("extensión típica de ransomware")
    if any(w in nom_l for w in NOTE_WORDS) and ext in (".txt", ".html", ".hta", ".url"):
        motivos.append("posible nota de rescate")
    if data.startswith((b"MZ", b"\x7fELF")):
        motivos.append("programa ejecutable")
    elif ext in EXEC_EXT:
        motivos.append("extensión de ejecutable")
    if ext in SCRIPT_EXT:
        motivos.append("script o acceso directo")
    partes = nom_l.split(".")
    if len(partes) > 2 and "." + partes[-1] in (EXEC_EXT | SCRIPT_EXT):
        motivos.append("doble extensión (engaño típico)")
    comprimido_tipo = any(k in tipo.lower() for k in ("zip", "7-zip", "gzip", "png", "jpeg", "pdf"))
    if ent > 7.5 and not comprimido_tipo and len(data) > 256:
        motivos.append(f"alta entropía ({ent}: cifrado o empaquetado)")

    pe = inspeccionar_pe(data)
    if pe:
        if any(s["entropia"] > 7.2 and s["tamano"] > 4096 for s in pe["secciones"]):
            motivos.append("ejecutable con sección empaquetada/cifrada")
        if len(pe["imports_sospechosos"]) >= 2:
            motivos.append("imports típicos de inyección o cifrado: " + ", ".join(pe["imports_sospechosos"][:4]))
    lnk = inspeccionar_lnk(data)
    if lnk:
        motivos.append("acceso directo (.lnk) apunta a comando/script")
    pdf = inspeccionar_pdf(data)
    if pdf:
        motivos.append("PDF con elementos activos: " + ", ".join(pdf[:3]))
    arch = inspeccionar_comprimido(data, nombre)
    if arch and arch.get("bomba_descompresion"):
        motivos.append("posible bomba de descompresión (análisis detenido por seguridad)")
    elif arch and arch.get("sospechosos"):
        motivos.append(f"comprimido contiene {len(arch['sospechosos'])} archivo(s) ejecutables/scripts")

    strings, iocs = extraer_strings_e_iocs(data)
    if ext in SCRIPT_EXT or not data.startswith((b"MZ", b"\x7fELF")):
        # descargar de internet y ejecutar sin guardar: lo típico de un cargador (en la prueba de ataque del 31/12
        # un IEX(...DownloadString(...)) salía solo como riesgo «medio»)
        muestra_l = data[:262144].lower()
        if re.search(rb"(iex|invoke-expression)\b.{0,80}(downloadstring|downloaddata|invoke-webrequest|iwr\b|net\.webclient)", muestra_l) \
                or re.search(rb"(downloadstring|invoke-webrequest|net\.webclient).{0,200}\|\s*(iex|invoke-expression)\b", muestra_l) \
                or re.search(rb"-e(nc|ncodedcommand)?\s+[a-z0-9+/=]{40,}", muestra_l):
            motivos.append("descarga algo de internet y lo ejecuta (típico de un cargador de virus)")
    if iocs["onions"] or iocs["carteras"]:
        motivos.append("contiene direcciones .onion o carteras de criptomoneda")

    hexd = "\n".join(f"{i:08x}: {data[i:i+16].hex(' ')}" for i in range(0, min(len(data), 768), 16))
    riesgo = "alto" if (len(motivos) >= 2 or iocs["onions"] or (arch and arch.get("bomba_descompresion"))) else ("medio" if motivos else "bajo")
    return {
        "sha256": hashlib.sha256(data).hexdigest(),
        "sha1": hashlib.sha1(data).hexdigest(),
        "md5": hashlib.md5(data).hexdigest(),
        "tamano": len(data),
        "tipo": tipo,
        "entropia": ent,
        "sospechoso": bool(motivos),
        "nivel_riesgo": riesgo,
        "motivos": motivos,
        "yara": [],
        "clamav": "",
        "oletools": [],
        "lnk": lnk,
        "pdf": pdf,
        "pe": pe,
        "comprimido": arch,
        "capa": [],
        "strings": strings,
        "hex": hexd,
        "iocs": iocs,
        "herramientas": ["analisis_basico"],
    }

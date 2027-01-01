#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026-2027 José Murillo Rajo · OCTOPUS Zero-Touch (ver LICENSE y NOTICE)
"""Catálogo de sistemas operativos y caché del servidor (Fase 3, Encargo 18):
  - catálogo JSON (Linux oficiales con SHA-256 oficial; Windows sin descarga automática desde GitHub);
  - descarga bajo demanda verificando SHA-256 (acepta buena, descarta y borra si no coincide);
  - validación de ISO oficial de Windows (`sources\\install.wim` / `sources\\install.esd`);
  - caché protegida (`lib/permisos.py`) y gestor (listar, tamaño, borrar, bloqueo de path traversal);
  - filtrado por compatibilidad real según `agentes/octopus_reinstalar.py` (sin Windows 11 sin TPM 2.0, sin macOS
    fuera de un Mac, sin botones en BIOS antigua);
  - pruebas HTTP contra el panel cuando Flask está instalado (CI de GitHub).
"""
import hashlib
import http.server
import json
import os
import re
import shutil
import struct
import sys
import tempfile
import threading
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "lib"))
sys.path.insert(0, str(RAIZ / "agentes"))
import catalogo_sistemas as cs  # noqa: E402
import octopus_reinstalar as ore  # noqa: E402
import permisos as perm  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass
FALLOS = []


def chk(cond, nombre, extra=""):
    print(("PASS " if cond else "FAIL ") + nombre, "" if cond else extra)
    if not cond:
        FALLOS.append(nombre)


def _rec_iso(nombre: bytes, lba: int, tam: int, es_dir: bool) -> bytes:
    """Construye un registro de directorio ISO-9660 mínimo y válido."""
    rec_len = 33 + len(nombre) + (1 if len(nombre) % 2 == 0 else 0)
    b = bytearray(rec_len)
    b[0] = rec_len
    struct.pack_into("<I", b, 2, lba)
    struct.pack_into(">I", b, 6, lba)
    struct.pack_into("<I", b, 10, tam)
    struct.pack_into(">I", b, 14, tam)
    b[25] = 0x02 if es_dir else 0x00
    struct.pack_into("<H", b, 28, 1)
    struct.pack_into(">H", b, 30, 1)
    b[32] = len(nombre)
    b[33:33 + len(nombre)] = nombre
    return bytes(b)


def crear_iso_prueba(ruta: Path, archivo_en_sources: str | None = "INSTALL.WIM") -> None:
    """Genera una imagen ISO-9660 real pequeña (~42 KiB) con o sin `sources\\install.wim` / `.esd`."""
    sectores = [bytearray(2048) for _ in range(22)]
    # Sector 16: Primary Volume Descriptor
    pvd = sectores[16]
    pvd[0] = 1
    pvd[1:6] = b"CD001"
    pvd[6] = 1
    pvd[40:48] = b"WIN_TEST"
    struct.pack_into("<I", pvd, 80, len(sectores))
    struct.pack_into(">I", pvd, 84, len(sectores))
    struct.pack_into("<H", pvd, 128, 2048)
    struct.pack_into(">H", pvd, 132, 2048)
    # Root directory en sector 18
    root_rec = _rec_iso(b"\x00", 18, 2048, True)
    pvd[156:156 + len(root_rec)] = root_rec
    # Sector 17: Volume Descriptor Set Terminator
    sectores[17][0] = 255
    sectores[17][1:6] = b"CD001"
    sectores[17][6] = 1
    # Sector 18: directorio raíz (., .., y SOURCES o README.TXT)
    root_dir = _rec_iso(b"\x00", 18, 2048, True) + _rec_iso(b"\x01", 18, 2048, True)
    if archivo_en_sources:
        root_dir += _rec_iso(b"SOURCES", 19, 2048, True)
        src_dir = (_rec_iso(b"\x00", 19, 2048, True) + _rec_iso(b"\x01", 19, 2048, True)
                   + _rec_iso(f"{archivo_en_sources};1".encode("ascii"), 20, 64, False))
        sectores[19][:len(src_dir)] = src_dir
        sectores[20][:64] = b"MSWIM\x00\x00\x00" + b"X" * 56
    else:
        root_dir += _rec_iso(b"README.TXT;1", 20, 16, False)
        sectores[20][:16] = b"SOLO UNA PRUEBA\n"
    sectores[18][:len(root_dir)] = root_dir
    ruta.write_bytes(b"".join(sectores))


tmp = Path(tempfile.mkdtemp(prefix="oct_catsis_"))
try:
    # 1. Catálogo JSON oficial y parsing de huellas SHA-256
    cat = cs.cargar_catalogo()
    ids = {x["id"] for x in cat}
    chk({"ubuntu-24.04", "debian-12", "fedora-41", "linuxmint-22", "windows-11", "windows-10"} <= ids,
        "catálogo JSON contiene Linux oficiales (apt/dnf) y Windows 10/11", sorted(ids))
    win_auto = [x["id"] for x in cat if x["familia"] == "windows" and x.get("descarga_auto")]
    lin_mal = [x["id"] for x in cat if x["familia"] == "linux"
               and (not x["url"].startswith("https://") or not x.get("sha256_url", "").startswith("https://"))]
    chk(not win_auto and not lin_mal,
        "Windows nunca se redistribuye ni baja solo; todos los Linux usan HTTPS oficial + SHA-256 oficial",
        [win_auto, lin_mal])

    h_ej = "a" * 64
    h_ej2 = "b" * 64
    chk(cs.extraer_sha256_de_sums(f"{h_ej} *ubuntu-24.04.img\n{h_ej2}  otra.img\n", "ubuntu-24.04.img") == h_ej,
        "parsea SHA256SUMS formato GNU")
    chk(cs.extraer_sha256_de_sums(f"# Fedora\nSHA256 (Fedora-41.iso) = {h_ej2}\n", "Fedora-41.iso") == h_ej2,
        "parsea CHECKSUM formato Fedora/BSD")
    chk(cs.extraer_sha256_de_sums(h_ej + "\n", "cualquiera.iso") == h_ej,
        "parsea archivo con una sola huella SHA-256")

    # 2. Carpeta sistemas/ incluida en permisos.rutas_servidor() (SYSTEM + Admins en Windows)
    rutas_p = perm.rutas_servidor(tmp, tmp / "datos", [])
    chk((tmp / "sistemas", False) in rutas_p,
        "permisos.rutas_servidor protege <instalación>/sistemas (solo SYSTEM y Administradores)", rutas_p)

    # 3. Descarga bajo demanda con servidor HTTP local (buena huella vs huella manipulada)
    datos_ok = b"IMAGEN_LINUX_DE_PRUEBA_OCTOPUS" * 512
    sha_ok = hashlib.sha256(datos_ok).hexdigest()
    sha_mal = ("0" if sha_ok[0] != "0" else "1") + sha_ok[1:]

    class _Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/linux.img":
                self.send_response(200)
                self.send_header("Content-Length", str(len(datos_ok)))
                self.end_headers()
                self.wfile.write(datos_ok)
            elif self.path == "/SHA256SUMS":
                cuerpo = f"{sha_ok} *linux.img\n".encode("utf-8")
                self.send_response(200)
                self.end_headers()
                self.wfile.write(cuerpo)
            elif self.path == "/SHA256SUMS_MAL":
                cuerpo = f"{sha_mal} *linux.img\n".encode("utf-8")
                self.send_response(200)
                self.end_headers()
                self.wfile.write(cuerpo)
            else:
                self.send_response(404)
                self.end_headers()

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    puerto = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        cat_local = [
            {"id": "linux-ok", "nombre": "Linux Prueba", "familia": "linux", "tipo": "imagen_nube",
             "descarga_auto": True, "url": f"http://127.0.0.1:{puerto}/linux.img",
             "sha256": "", "sha256_url": f"http://127.0.0.1:{puerto}/SHA256SUMS",
             "archivo_sha256": "linux.img", "tamano_aprox_mb": 1},
            {"id": "linux-mal", "nombre": "Linux Alterado", "familia": "linux", "tipo": "imagen_nube",
             "descarga_auto": True, "url": f"http://127.0.0.1:{puerto}/linux.img",
             "sha256": "", "sha256_url": f"http://127.0.0.1:{puerto}/SHA256SUMS_MAL",
             "archivo_sha256": "linux.img", "tamano_aprox_mb": 1},
        ]
        # Sin permitir_http_local, rechaza HTTP plano
        r_http = cs.descargar(tmp, "linux-ok", catalogo=cat_local, permitir_http_local=False)
        chk(not r_http["ok"] and "HTTPS" in r_http["mensaje"],
            "descargar rechaza URLs que no sean HTTPS", r_http)

        # Descarga válida con SHA-256 coincidente
        progreso = []
        r_ok = cs.descargar(tmp, "linux-ok", catalogo=cat_local,
                            progreso_cb=lambda h, t, m: progreso.append((h, t)),
                            permitir_http_local=True)
        ec1 = cs.estado_cache(tmp, catalogo=cat_local)
        chk(r_ok["ok"] and "linux-ok" in ec1["por_id"] and ec1["por_id"]["linux-ok"]["sha256"] == sha_ok
            and ec1["total_bytes"] == len(datos_ok) and len(progreso) >= 2,
            "descarga bajo demanda verifica SHA-256 oficial y guarda en <base>/sistemas/", [r_ok, ec1])

        # Descarga con SHA-256 erróneo: se borra el temporal y NO entra en la caché
        r_mal = cs.descargar(tmp, "linux-mal", catalogo=cat_local, permitir_http_local=True)
        ec2 = cs.estado_cache(tmp, catalogo=cat_local)
        tmps_mal = list((tmp / "sistemas" / "linux-mal").glob("*")) if (tmp / "sistemas" / "linux-mal").exists() else []
        chk(not r_mal["ok"] and "SHA-256" in r_mal["mensaje"] and "linux-mal" not in ec2["por_id"] and not tmps_mal,
            "si la huella SHA-256 no coincide, borra el archivo y no ensucia la caché", [r_mal, tmps_mal])

        # Windows no se puede descargar automáticamente
        r_win = cs.descargar(tmp, "windows-11")
        chk(not r_win["ok"], "descargar rechaza sistemas Windows (descarga_auto=False)", r_win)
    finally:
        srv.shutdown()
        srv.server_close()

    # 4. Validación e importación de ISOs oficiales de Windows (install.wim / install.esd / inválida / falsa)
    iso_wim = tmp / "win11_ok.iso"
    iso_esd = tmp / "win10_esd.iso"
    iso_sin = tmp / "solo_readme.iso"
    iso_falsa = tmp / "falsa.iso"
    crear_iso_prueba(iso_wim, "INSTALL.WIM")
    crear_iso_prueba(iso_esd, "INSTALL.ESD")
    crear_iso_prueba(iso_sin, None)
    iso_falsa.write_bytes(b"NO ES UNA ISO" * 4000)

    v1, m1 = cs.validar_iso_windows(iso_wim)
    v2, m2 = cs.validar_iso_windows(iso_esd)
    v3, m3 = cs.validar_iso_windows(iso_sin)
    v4, m4 = cs.validar_iso_windows(iso_falsa)
    chk(v1 and "install.wim" in m1.lower(), "valida ISO oficial de Windows con sources\\install.wim", m1)
    chk(v2 and "install.esd" in m2.lower(), "valida ISO oficial de Windows con sources\\install.esd", m2)
    chk(not v3 and "install.wim" in m3.lower(), "rechaza ISO sin sources\\install.wim ni install.esd", m3)
    chk(not v4 and "ISO válida" in m4, "rechaza archivo que no es una imagen ISO", m4)

    imp_ok = cs.importar_iso_windows(tmp, "windows-11", iso_wim)
    imp_esd = cs.importar_iso_windows(tmp, "windows-10", iso_esd)
    imp_bad = cs.importar_iso_windows(tmp, "windows-11", iso_sin)
    ec_w = cs.estado_cache(tmp)
    chk(imp_ok["ok"] and imp_esd["ok"] and not imp_bad["ok"]
        and "windows-11" in ec_w["por_id"] and "windows-10" in ec_w["por_id"],
        "importar_iso_windows guarda ISOs válidas en caché y rechaza inválidas", [imp_ok, imp_bad])

    # 5. Gestor de caché: borrado seguro + rechazo de path traversal
    ok_tr, _ = cs.borrar_de_cache(tmp, "../windows-11")
    ok_del, _ = cs.borrar_de_cache(tmp, "windows-11")
    ec_tras = cs.estado_cache(tmp)
    chk(not ok_tr and ok_del and "windows-11" not in ec_tras["por_id"] and "windows-10" in ec_tras["por_id"],
        "borrar_de_cache bloquea rutas raras (../) y borra limpiamente la entrada pedida", ec_tras)

    # 6. Compatibilidad por hardware según octopus_reinstalar.evaluar()
    GB = ore.GB
    pc_base = {"uefi": True, "secure_boot": True, "tpm": True, "tpm_version": "2.0", "libre": 100 * GB,
               "ram": 8 * GB, "bateria": True, "enchufado": True, "cable": True, "esp": 0.25 * GB,
               "arquitectura": "x86_64"}
    modelos = [{"id": 9, "hostname": "ubuntu-modelo", "fecha": "01/01/2027 10:00"}]

    # 6a. HP 650 sin TPM 2.0: NO sale Windows 11 ni macOS; SÍ salen Linux y Windows 10 + copias propias
    ev_hp = ore.evaluar(dict(pc_base, tpm=False, tpm_version=""), "windows")
    op_hp = cs.compatibles_para_equipo(ev_hp, "windows", ec_tras, modelos_linux=modelos, tiene_imagen_win=True)
    ids_hp = {x["id"] for x in op_hp["nuevos"]}
    chk("windows-11" not in ids_hp and "windows-10" in ids_hp and "ubuntu-24.04" in ids_hp
        and any(x["id"] == "windows-11" and "TPM" in x["motivo"] for x in op_hp["no_compatibles"])
        and any(x["id"] == "macos" for x in op_hp["no_compatibles"])
        and any(c["tipo"] == "imagen_windows" and c["disponible"] for c in op_hp["copias_propias"])
        and any(c["tipo"] == "modelo_linux" and "ubuntu-modelo" in c["titulo"] for c in op_hp["copias_propias"]),
        "HP 650 sin TPM 2.0: oculta Windows 11 y macOS; ofrece Linux, Windows 10 y copias propias",
        [ids_hp, op_hp["no_compatibles"]])

    # 6b. PC moderno con TPM 2.0 + Secure Boot + 8 GB: SÍ sale Windows 11 y NO macOS
    ev_mod = ore.evaluar(pc_base, "windows")
    op_mod = cs.compatibles_para_equipo(ev_mod, "windows", ec_tras)
    ids_mod = {x["id"] for x in op_mod["nuevos"]}
    chk("windows-11" in ids_mod and "windows-10" in ids_mod and "ubuntu-24.04" in ids_mod
        and not any(x["familia"] == "macos" for x in op_mod["nuevos"]),
        "PC con TPM 2.0 + Secure Boot: incluye Windows 11, Windows 10 y Linux (nunca macOS)", ids_mod)

    # 6c. PC con BIOS antigua (Legacy): ningún botón de sistema nuevo
    ev_bios = ore.evaluar(dict(pc_base, uefi=False), "windows")
    op_bios = cs.compatibles_para_equipo(ev_bios, "windows", ec_tras)
    chk(not op_bios["nuevos"], "PC con BIOS antigua: no muestra botones de instalación a distancia", op_bios)

    # 6d. Mac con chip de Apple: solo aviso de macOS, NINGÚN botón de Windows/Linux
    ev_mac = ore.evaluar({"chip": "apple", "libre": 100 * GB, "ram": 16 * GB, "bateria": True,
                          "enchufado": True, "arquitectura": "arm64"}, "darwin")
    op_mac = cs.compatibles_para_equipo(ev_mac, "macos", ec_tras)
    chk(not op_mac["nuevos"] and "macOS" in op_mac["solo_macos"],
        "Mac con chip Apple: no ofrece Windows ni Linux y enseña el aviso de macOS", op_mac)

    # 6e. Compatibilidad hacia atrás con agente sin clave `capacidades` (solo `destinos`)
    ev_viejo = {k: v for k, v in ev_hp.items() if k != "capacidades"}
    op_viejo = cs.compatibles_para_equipo(ev_viejo, "windows", ec_tras)
    chk("windows-11" not in {x["id"] for x in op_viejo["nuevos"]} and "windows-10" in {x["id"] for x in op_viejo["nuevos"]},
        "agente sin bloque `capacidades`: sigue ocultando Windows 11 en un equipo sin TPM 2.0")

    # 7. Pruebas HTTP con el panel Flask (en CI de GitHub con requirements.txt)
    import importlib.util
    _hay_flask = importlib.util.find_spec("flask") is not None

    if _hay_flask:
        tmp_p = tmp / "panel"
        tmp_p.mkdir()
        os.environ.update(DB_PATH=str(tmp_p / "p.db"), OCTOPUS_DATA=str(tmp_p / "data"),
                          ADMIN_PASSWORD="ClaveInicialDePrueba-123", PANEL_HTTPS="0",
                          OCTOPUS_BOVEDA_DIR=str(tmp_p / "boveda"))
        import admin_panel as ap
        import ordenes as ord_m
        ap.app.config.update(TESTING=True)
        orig_base = ap.BASE_DIR
        ap.BASE_DIR = str(tmp_p)
        with ap.get_db_connection() as c:
            c.execute("UPDATE users SET must_change_password = 0 WHERE username = 'admin'")
            c.execute("INSERT INTO users (username, email, password_hash, role, must_change_password) "
                      "VALUES ('visor', 'visor@octopus.local', ?, 'lectura', 0)",
                      (ap.hash_password("ClaveVisor-2027!"),))
            cur = c.execute("INSERT INTO systems (hostname, ip_address, os_family, status, notes, last_seen_ts) "
                            "VALUES ('HP650', '192.168.1.50', 'windows', 'online', ?, ?)",
                            (json.dumps({"imagen": {"activa": True, "destino": r"\\192.168.1.34\OCTOPUS_imagenes"}}),
                             time.time()))
            sid = cur.lastrowid
        ap.config_manager.set_config("modo_uso", "empresa", 1)
        ap.config_manager.set_config("dosfa", False, 1)
        ap.config_manager.set_config("reinstalar_sistema", True, 1)

        def _tok(html):
            m = re.search(r'name="csrf_token" value="([^"]+)"', html)
            if not m:
                m = re.search(r'name="csrf-token" content="([^"]+)"', html)
            return m.group(1) if m else ""

        orig_pedir = ord_m.pedir
        orig_est = ap.agentes.estado_equipo
        ord_m.pedir = lambda host, met, ruta, *a, **k: dict(ev_hp, status="success")
        ap.agentes.estado_equipo = lambda rw, **k: {"online": True, "nivel": "ok", "texto": "Al día",
                                                    "copias": [], "ultima": None, "info": {}}
        try:
            cl = ap.app.test_client()
            cl.post("/login", data={"csrf_token": _tok(cl.get("/login").get_data(as_text=True)),
                                    "username": "admin", "password": "ClaveInicialDePrueba-123"})
            html_r = cl.get(f"/equipos/{sid}/reinstalar").get_data(as_text=True)
            chk("1. Instalar un sistema nuevo (oficial)" in html_r
                and "2. Usar una copia tuya ya hecha" in html_r
                and "Caché de sistemas en este servidor" in html_r
                and "Ubuntu 24.04 LTS" in html_r
                and "Windows 10 (ISO oficial de Microsoft)" in html_r
                and "Poner la ISO de Windows 11" not in html_r,
                "panel reinstalar.html: enseña los 2 bloques + caché y oculta Windows 11 en HP 650 sin TPM 2.0")

            # Subida por trozos de ISO válida (2 trozos) -> entra en caché
            tk = _tok(html_r)
            raw_iso = iso_esd.read_bytes()
            mitad = len(raw_iso) // 2
            uid_up = "0123456789abcdef01234567"
            r_c1 = cl.post(f"/sistemas/cache/windows-iso/trozo?sistema_id=windows-10&upload_id={uid_up}"
                           f"&offset=0&total={len(raw_iso)}&final=0",
                           data=raw_iso[:mitad], headers={"X-CSRF-Token": tk})
            r_c2 = cl.post(f"/sistemas/cache/windows-iso/trozo?sistema_id=windows-10&upload_id={uid_up}"
                           f"&offset={mitad}&total={len(raw_iso)}&final=1",
                           data=raw_iso[mitad:], headers={"X-CSRF-Token": tk})
            ec_p = cs.estado_cache(tmp_p)
            chk(r_c1.status_code == 200 and r_c2.status_code == 200 and "windows-10" in ec_p["por_id"],
                "panel subida por trozos: acepta ISO válida de Windows y la guarda en caché",
                [r_c1.status_code, r_c2.status_code, r_c2.get_data(as_text=True)])

            # Subida por trozos de archivo falso -> 400 y sin rastro
            raw_bad = iso_falsa.read_bytes()
            r_cb = cl.post(f"/sistemas/cache/windows-iso/trozo?sistema_id=windows-11&upload_id=fedcba9876543210fedcba98"
                           f"&offset=0&total={len(raw_bad)}&final=1",
                           data=raw_bad, headers={"X-CSRF-Token": tk})
            chk(r_cb.status_code == 400 and "windows-11" not in cs.estado_cache(tmp_p)["por_id"],
                "panel subida por trozos: rechaza archivo falso y limpia el temporal", r_cb.status_code)

            # Rol «Solo ver» no puede borrar de la caché (@role_required redirige a /inicio o devuelve 403)
            cl_v = ap.app.test_client()
            cl_v.post("/login", data={"csrf_token": _tok(cl_v.get("/login").get_data(as_text=True)),
                                      "username": "visor", "password": "ClaveVisor-2027!"})
            tk_v = _tok(cl_v.get(f"/equipos/{sid}/reinstalar").get_data(as_text=True))
            r_no = cl_v.post("/sistemas/cache/borrar", data={"csrf_token": tk_v, "sistema_id": "windows-10"})
            chk(r_no.status_code in (302, 403) and "windows-10" in cs.estado_cache(tmp_p)["por_id"],
                "seguridad: un usuario de solo lectura NO puede borrar ni modificar la caché", r_no.status_code)

            # Admin borra de la caché
            cl.post("/sistemas/cache/borrar", data={"csrf_token": tk, "sistema_id": "windows-10",
                                                    "volver": f"/equipos/{sid}/reinstalar"})
            chk("windows-10" not in cs.estado_cache(tmp_p)["por_id"],
                "panel gestor de caché: el administrador borra la imagen y libera el espacio")
        finally:
            ap.BASE_DIR = orig_base
            ord_m.pedir = orig_pedir
            ap.agentes.estado_equipo = orig_est
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("FALLOS:", ", ".join(FALLOS) if FALLOS else "ninguno")
sys.exit(1 if FALLOS else 0)

#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026-2027 José Murillo Rajo · OCTOPUS Zero-Touch (ver LICENSE y NOTICE)
"""«Buscar equipos en la red» (Fase 2, Encargo 17):
  - ocultar ya protegidos por defecto («Ver N ya protegidos») y nunca seleccionarlos ni darlos de alta;
  - botones «Seleccionar todos / Ninguno / Solo los que tienen SSH»;
  - «Mismo usuario y contraseña para todos» vs por grupos, y contraseñas SOLO en memoria (nunca en SQLite ni logs);
  - contraseña vacía en Windows permitida solo si el servidor tiene clave SSH propia (con aviso claro);
  - selector «Solo instalar OCTOPUS» / «Instalar y desplegar» preparado sin ejecutar nada destructivo.
"""
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "lib"))
import alta_grupo as ag  # noqa: E402
import instalacion_remota as ir  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass
FALLOS = []


def chk(cond, nombre, extra=""):
    print(("PASS " if cond else "FAIL ") + nombre, "" if cond else extra)
    if not cond:
        FALLOS.append(nombre)


tmp = Path(tempfile.mkdtemp(prefix="oct_buscar_"))
orig_clave = ir.CLAVE
try:
    # 1. que_falta() y clave SSH en Windows / Linux
    eq_win_ssh = {"nombre": "pc-win", "ip": "192.168.1.20", "so": "windows", "ssh": True}
    eq_win_no = {"nombre": "pc-win2", "ip": "192.168.1.21", "so": "windows", "ssh": False}
    eq_lin_ssh = {"nombre": "srv-lin", "ip": "192.168.1.30", "so": "linux", "ssh": True}

    chk("Dado de alta" in ag.que_falta(eq_lin_ssh, "", "secreta"),
        "sin usuario: queda dado de alta pendiente de instalar")
    chk(ag.que_falta(eq_lin_ssh, "admin", "", tiene_clave_ssh=False) == "",
        "Linux con contraseña vacía se permite (intenta clave del servidor)")
    m_sin = ag.que_falta(eq_win_ssh, "Admin", "", tiene_clave_ssh=False)
    chk("Dado de alta" in m_sin and "clave SSH" in m_sin and "Windows" in m_sin,
        "Windows con contraseña vacía y sin clave SSH del servidor avisa y no lanza", m_sin)
    chk(ag.que_falta(eq_win_ssh, "Admin", "", tiene_clave_ssh=True) == "",
        "Windows con contraseña vacía SÍ se acepta si el servidor tiene clave SSH propia")
    m_no_ssh = ag.que_falta(eq_win_no, "Admin", "Clave123!", tiene_clave_ssh=True)
    chk("OpenSSH" in m_no_ssh, "Windows sin SSH avisa de OpenSSH", m_no_ssh)

    av_lin = ag.aviso_windows_clave_vacia([eq_lin_ssh], True)
    av_win_si = ag.aviso_windows_clave_vacia([eq_win_ssh], True)
    av_win_no = ag.aviso_windows_clave_vacia([eq_win_ssh], False)
    chk(av_lin == "" and "bloquea" in av_win_si and "autorizada" in av_win_si
        and "aún no tiene clave SSH" in av_win_no,
        "aviso claro de contraseña vacía en Windows (con y sin clave del servidor)",
        [av_lin, av_win_si, av_win_no])

    # 2. instalacion_remota.tiene_clave_servidor() e instalar_windows() con clave SSH
    ir.CLAVE = tmp / "ssh" / "octopus_ed25519"
    chk(not ir.tiene_clave_servidor(), "tiene_clave_servidor es False si no hay par de claves")
    ok_no, msg_no = ir.instalar_windows("pc-win", "192.168.1.20", "Admin", "", b"ZIP", lambda t: None, lambda: False)
    chk(not ok_no and "clave SSH" in msg_no, "instalar_windows sin contraseña ni clave falla con aviso claro", msg_no)

    ir.CLAVE.parent.mkdir(parents=True, exist_ok=True)
    ir.CLAVE.write_text("PRIV", encoding="utf-8")
    Path(str(ir.CLAVE) + ".pub").write_text("ssh-ed25519 AAA TEST\n", encoding="utf-8")
    chk(ir.tiene_clave_servidor(), "tiene_clave_servidor es True cuando existen privada y pública")

    usadas = []
    orig_con = ir._Conexion

    class _FakeCon:
        def __init__(self, ip, usuario, password=None, usar_clave=False):
            usadas.append((ip, usuario, password, usar_clave))

        def ejecutar(self, cmd, entrada="", timeout=60):
            if "ADMIN=" in cmd:
                return 0, "ADMIN=True\n"
            return 0, "OK\n"

        def subir(self, datos, remoto, modo=0o600):
            pass

        def cerrar(self):
            pass

    ir._Conexion = _FakeCon
    try:
        ok_k, msg_k = ir.instalar_windows("pc-win", "192.168.1.20", "Admin", "", b"ZIP", lambda t: None, lambda: True)
        chk(ok_k and usadas == [("192.168.1.20", "Admin", "", True)] and "clave SSH" in msg_k,
            "instalar_windows con contraseña vacía usa la clave SSH del servidor", [ok_k, msg_k, usadas])
    finally:
        ir._Conexion = orig_con

    # 3. Plantilla templates/buscar.html tiene todos los controles de la Fase 2
    tpl = (RAIZ / "templates" / "buscar.html").read_text(encoding="utf-8")
    for trozo, desc in (
        ("fila-ya-protegido", "oculta ya protegidos por defecto"),
        ("btn-ver-protegidos", "botón «Ver N ya protegidos»"),
        ("btn-sel-todos", "botón «Seleccionar todos»"),
        ("btn-sel-ninguno", "botón «Ninguno»"),
        ("btn-sel-ssh", "botón «Solo los que tienen SSH»"),
        ("mismo-para-todos", "casilla «Mismo usuario y contraseña para todos»"),
        ("Déjala vacía para entrar con la clave SSH del servidor", "ayuda de contraseña vacía"),
        ("Solo instalar OCTOPUS", "opción «Solo instalar OCTOPUS»"),
        ('value="instalar_y_desplegar" disabled', "opción «Instalar y desplegar» preparada y deshabilitada"),
    ):
        chk(trozo in tpl, f"buscar.html: {desc}")

    # 4. Pruebas de rutas reales del panel (cuando Flask está instalado, p. ej. en CI de GitHub)
    import importlib.util
    _hay_flask = importlib.util.find_spec("flask") is not None

    if _hay_flask:
        tmp_p = tmp / "panel"
        tmp_p.mkdir()
        os.environ.update(DB_PATH=str(tmp_p / "p.db"), OCTOPUS_DATA=str(tmp_p / "data"),
                          ADMIN_PASSWORD="ClaveInicialDePrueba-123", PANEL_HTTPS="0",
                          OCTOPUS_BOVEDA_DIR=str(tmp_p / "boveda"))
        import admin_panel as ap
        import descubrir
        ap.app.config.update(TESTING=True)
        with ap.get_db_connection() as c:
            c.execute("UPDATE users SET must_change_password = 0 WHERE username = 'admin'")
        ap.config_manager.set_config("modo_uso", "empresa", 1)
        ap.config_manager.set_config("dosfa", False, 1)
        ap.config_manager.set_config("buscar_equipos", True, 1)

        def _tok(html):
            m = re.search(r'name="csrf_token" value="([^"]+)"', html)
            if not m:
                m = re.search(r'name="csrf-token" content="([^"]+)"', html)
            return m.group(1) if m else ""

        cl = ap.app.test_client()
        cl.post("/login", data={"csrf_token": _tok(cl.get("/login").get_data(as_text=True)),
                                "username": "admin", "password": "ClaveInicialDePrueba-123"})

        # Simular una búsqueda terminada con 2 nuevos (distinto grupo) + 1 ya protegido
        eid = "scan_fase2"
        descubrir.ESCANEOS[eid] = {
            "id": eid, "redes": ["192.168.1.0/24"], "estado": "hecho", "inicio": time.time() - 3,
            "fin": time.time(), "total": 10, "hechos": 10, "grupos": {}, "trabajos": [],
            "encontrados": [
                {"ip": "192.168.1.10", "nombre": "pc-ofi", "so": "windows", "sistema": "Windows", "ssh": True, "ya_tiene": ""},
                {"ip": "192.168.1.11", "nombre": "srv-web", "so": "linux", "sistema": "Linux", "ssh": True, "ya_tiene": ""},
                {"ip": "192.168.1.12", "nombre": "ya-esta", "so": "linux", "sistema": "Linux", "ssh": True, "ya_tiene": "ya-esta"},
            ],
        }
        r2 = cl.get(f"/equipos/buscar/{eid}")
        h2 = r2.get_data(as_text=True)
        chk("Ver 1 ya protegidos" in h2 and 'class="fila-ya-protegido" style="display:none' in h2
            and "Solo los que tienen SSH" in h2,
            "panel paso 2: oculta los ya protegidos y enseña controles de selección")

        # POST paso 2 intentando colar también el ya protegido -> el servidor lo ignora
        cl.post(f"/equipos/buscar/{eid}", data={
            "csrf_token": _tok(h2),
            "usar_192.168.1.10": "on", "nombre_192.168.1.10": "pc-ofi", "so_192.168.1.10": "windows", "grupo_192.168.1.10": "Oficina",
            "usar_192.168.1.11": "on", "nombre_192.168.1.11": "srv-web", "so_192.168.1.11": "linux", "grupo_192.168.1.11": "Servidores",
            "usar_192.168.1.12": "on", "nombre_192.168.1.12": "ya-esta", "so_192.168.1.12": "linux", "grupo_192.168.1.12": "Servidores",
        })
        grps = descubrir.ver(eid)["grupos"]
        chk(set(grps) == {"Oficina", "Servidores"}
            and all(q["ip"] != "192.168.1.12" for v in grps.values() for q in v),
            "panel paso 2 POST: nunca mete un equipo ya protegido aunque manipulen el formulario", grps)

        # Paso 3: «Mismo usuario y contraseña para todos» aplica a ambos grupos y la contraseña NO queda en BD ni logs
        r3 = cl.get(f"/equipos/buscar/{eid}/credenciales")
        h3 = r3.get_data(as_text=True)
        chk("Mismo usuario y contraseña para todos" in h3
            and "Déjala vacía para entrar con la clave SSH del servidor" in h3,
            "panel paso 3: enseña casilla única y ayuda de clave SSH")

        lanzados = []
        orig_lanz = ap._lanzar_instalacion_remota
        ap._lanzar_instalacion_remota = lambda sys_r, ip, u, p, sc: (
            lanzados.append((sys_r["hostname"], ip, u, p, sc)) or f"job_{sys_r['hostname']}"
        )
        try:
            clave_secreta = "SuperSecreta_Fase2_Unica!"
            cl.post(f"/equipos/buscar/{eid}/credenciales", data={
                "csrf_token": _tok(h3),
                "mismo_para_todos": "on",
                "usuario_todos": "admin_comun",
                "password_todos": clave_secreta,
                "solo_clave_todos": "on",
                "modo_accion": "instalar_y_desplegar",   # aunque se manipule, solo instala
            })
            chk(len(lanzados) == 2
                and ("pc-ofi", "192.168.1.10", "admin_comun", clave_secreta, False) in lanzados
                and ("srv-web", "192.168.1.11", "admin_comun", clave_secreta, True) in lanzados,
                "panel paso 3 POST: aplica las credenciales únicas a todos los grupos (solo_clave solo en Linux)",
                lanzados)
            # comprobar que la contraseña NO aparece en SQLite ni en el estado de descubrir
            conn = sqlite3.connect(str(tmp_p / "p.db"))
            todo_bd = " ".join(
                str(r) for tbl in ("systems", "audit_logs")
                for r in conn.execute(f"SELECT * FROM {tbl}").fetchall()
            )
            conn.close()
            chk(clave_secreta not in todo_bd and clave_secreta not in repr(descubrir.ver(eid)),
                "seguridad: la contraseña nunca se guarda en SQLite, registros ni estado en memoria")

            # También comprobar modo por grupos (casilla desmarcada) con clave vacía en Windows teniendo clave SSH
            lanzados.clear()
            eid2 = "scan_grupos"
            descubrir.ESCANEOS[eid2] = {
                "id": eid2, "redes": ["192.168.1.0/24"], "estado": "hecho", "inicio": time.time() - 2,
                "fin": time.time(), "total": 5, "hechos": 5, "trabajos": [], "encontrados": [],
                "grupos": {
                    "Oficina": [{"ip": "192.168.1.20", "nombre": "pc-win-clave", "so": "windows", "ssh": True}],
                    "Servidores": [{"ip": "192.168.1.21", "nombre": "srv-clave", "so": "linux", "ssh": True}],
                },
            }
            h3b = cl.get(f"/equipos/buscar/{eid2}/credenciales").get_data(as_text=True)
            cl.post(f"/equipos/buscar/{eid2}/credenciales", data={
                "csrf_token": _tok(h3b),
                "usuario_0": "AdminWin", "password_0": "",
                "usuario_1": "root", "password_1": "",
            })
            chk(len(lanzados) == 2
                and ("pc-win-clave", "192.168.1.20", "AdminWin", "", False) in lanzados
                and ("srv-clave", "192.168.1.21", "root", "", False) in lanzados,
                "panel paso 3 por grupos: acepta contraseña vacía en Windows cuando el servidor tiene clave SSH",
                lanzados)
        finally:
            ap._lanzar_instalacion_remota = orig_lanz
finally:
    ir.CLAVE = orig_clave
    shutil.rmtree(tmp, ignore_errors=True)

print("FALLOS:", ", ".join(FALLOS) if FALLOS else "ninguno")
sys.exit(1 if FALLOS else 0)

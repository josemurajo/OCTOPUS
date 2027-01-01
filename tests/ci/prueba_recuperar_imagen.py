#!/usr/bin/env python3
"""«Recuperar la imagen de disco a distancia» (agentes/octopus_recuperar_imagen.py) SIN tocar el arranque ni
reiniciar nada: el guion de WinRE, la entrada de arranque de un solo uso y la limpieza (revisión 15 de Antigravity)."""
import os
import shutil
import sys
import tempfile
from pathlib import Path
from subprocess import CompletedProcess

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "agentes"))
sys.path.insert(0, str(RAIZ / "lib"))
import octopus_recuperar_imagen as rec  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass
FALLOS = []


def chk(cond, nombre, extra=""):
    print(("PASS " if cond else "FAIL ") + nombre, "" if cond else extra)
    if not cond:
        FALLOS.append(nombre)


p_es = rec.parsear_reagentc("Estado de Windows RE:        Habilitado\nUbicación de Windows RE:     "
                            "\\\\?\\GLOBALROOT\\device\\harddisk0\\partition4\\Recovery\\WindowsRE\n")
p_en = rec.parsear_reagentc("Windows RE status:         Enabled\nWindows RE location:       "
                            "\\\\?\\GLOBALROOT\\device\\harddisk0\\partition4\\Recovery\\WindowsRE\n")
p_off = rec.parsear_reagentc("Estado de Windows RE:        Deshabilitado\n")
chk(p_es["activo"] and p_es["ruta"].endswith(r"\Recovery\WindowsRE") and p_en == p_es and not p_off["activo"],
    "reagentc /info: entiende español, inglés y apagado", [p_es, p_en, p_off])
g = rec.extraer_guid("La entrada {12345678-abcd-ef01-2345-6789abcdef01} se creó correctamente.")
chk(g == "{12345678-abcd-ef01-2345-6789abcdef01}" and rec.extraer_guid("error") == "", "saca el GUID de bcdedit")
ini = rec.generar_winpeshl()
chk("[LaunchApps]" in ini and "cmd.exe, /c X:\\Windows\\System32\\octopus_recuperar.cmd" in ini,
    "winpeshl.ini lanza el guion en vez del menú", ini)

cmd = rec.generar_cmd("12/31/2026-21:39", r"\\192.168.1.34\OCTOPUS_imagenes", "HP650", "run_01",
                      r"PC\octopus_imagen", "clv%123-Aa9")
chk("clv%%123-Aa9" in cmd and "wpeutil InitializeNetwork" in cmd and '-machine:"%OCT_MAQ%"' in cmd
    and cmd.index('findstr /C:"%OCT_VER%"') < cmd.index("wbadmin start sysrecovery")
    and cmd.index("GlobalCatalog") < cmd.index("wbadmin start sysrecovery")
    and "-recreateDisks" not in cmd and "OCTOPUS_ESTADO=%OCT_RUN% OK" in cmd and "wpeutil reboot" in cmd
    and "-quiet" in cmd,
    "guion (red): comprueba la imagen ANTES de borrar, deja su estado en la carpeta y reinicia", cmd[:400])
cmd_usb = rec.generar_cmd("12/31/2026-21:39", "E:", "HP650", "run_02", recrear_discos=True)
chk("for %%d in (C D E" in cmd_usb and "-recreateDisks" in cmd_usb and "net use" not in cmd_usb,
    "guion (disco USB): busca la letra en WinRE", cmd_usb[:300])
cmd_inv = rec.generar_cmd("12/31/2026-21:39", r"\\192.168.1.34\copias", "HP650", "run_03")
chk('net use "\\\\192.168.1.34\\copias" >> %OCT_LOCAL_LOG%' in cmd_inv and "/user:" not in cmd_inv,
    "guion (red sin usuario): net use sin /user vacío", cmd_inv[:400])
malos = 0
for args in (("12/31/2026-21:39 & calc", r"\\1.2.3.4\s", "HP", "run1", "u", "p"),
             ("12/31/2026-21:39", r"\\1.2.3.4\s", "HP", "run1", "u", 'clave"mala'),
             ("12/31/2026-21:39", r"\\1.2.3.4\s", "HP", "run1", "u", "clave\nmal"),
             ("12/31/2026-21:39", r"C:\Windows\System32", "HP", "run1", "", ""),
             ("12/31/2026-21:39", r"\\1.2.3.4\s", "HP & x", "run1", "", ""),
             ("12/31/2026-21:39", r"\\1.2.3.4\s", "HP", "run1", "José", "clave")):
    try:
        rec.generar_cmd(*args)
    except ValueError:
        malos += 1
chk(malos == 6, "no deja colar órdenes ni caracteres no ASCII en versión, destino, usuario, contraseña o nombre", malos)

tmp = Path(tempfile.mkdtemp(prefix="oct_rec_img_"))
try:
    orig = tmp / "orig_re"
    orig.mkdir()
    (orig / "Winre.wim").write_bytes(b"WIM")
    (orig / "boot.sdi").write_bytes(b"SDI")
    rec.SYSTEM = "windows"
    rec.DIR_TEMP = tmp / "OctopusWinRE"
    llamadas = []

    def fake_run(c, timeout=600, ocultar=""):
        llamadas.append(c)
        if c[:2] == ["dism", "/Mount-Wim"]:
            m = next(a.split(":", 1)[1] for a in c if a.startswith("/MountDir:"))
            (Path(m) / "Windows" / "System32" / "boot").mkdir(parents=True, exist_ok=True)
            (Path(m) / "Windows" / "System32" / "boot" / "winload.efi").write_bytes(b"EFI")
        if c[:2] == ["bcdedit", "/create"] and "/device" in c:
            return CompletedProcess(c, 0, "La entrada {11111111-1111-1111-1111-111111111111} se creó.", "")
        if c[:2] == ["bcdedit", "/create"] and "osloader" in c:
            return CompletedProcess(c, 0, "La entrada {22222222-2222-2222-2222-222222222222} se creó.", "")
        return CompletedProcess(c, 0, "", "")

    import octopus_imagen as imi
    rec._run = fake_run
    rec._estado_equipo_para_recuperar = lambda d: {"uefi": True, "enchufado": True, "cable_activo": True,
                                                    "bitlocker": "Off", "libre_gb": 50.0, "winre_activo": True,
                                                    "winre_ruta": str(orig), "es_red": True}
    rec._exportar_drivers_red_terceros = lambda c: False
    imi.versiones = lambda *a, **k: ["12/31/2026-21:39"]
    imi._maquina = lambda: "HP650"
    st = tmp / "estado"
    # sin cargador: no se toca nada
    est_ok = rec._estado_equipo_para_recuperar
    rec._estado_equipo_para_recuperar = lambda d: {**est_ok(d), "enchufado": False}
    r0 = rec.preparar_y_reiniciar(st, "12/31/2026-21:39", r"\\192.168.1.34\OCTOPUS_imagenes", "run_no", "u", "p")
    chk(r0["status"] == "error" and "cargador" in r0["message"] and not llamadas,
        "con batería no se empieza (ni se toca el arranque)", r0)
    rec._estado_equipo_para_recuperar = est_ok
    r_v = rec.preparar_y_reiniciar(st, "01/01/2027-10:00", r"\\192.168.1.34\OCTOPUS_imagenes", "run_no", "u", "p")
    chk(r_v["status"] == "error" and "No se encuentra la imagen" in r_v["message"] and not llamadas,
        "si esa imagen no está, no se toca nada", r_v)
    r = rec.preparar_y_reiniciar(st, "12/31/2026-21:39", r"\\192.168.1.34\OCTOPUS_imagenes", "run_ok", "u", "p")
    txt = [" ".join(c) for c in llamadas]
    chk(r["status"] == "success" and r.get("maquina") == "HP650"
        and any("/bootsequence {22222222-2222-2222-2222-222222222222}" in x for x in txt)
        and not any("{ramdiskoptions}" in x or "{default}" in x or "reagentc" in x for x in txt)
        and any(x.startswith("shutdown /r /t 60") for x in txt)
        and (st / "recuperar_imagen_pendiente.json").is_file(),
        "prepara una entrada de arranque propia de UN solo uso (sin tocar la de Windows) y reinicia", [r, txt])
    (st / "recuperacion_imagen_resultado.txt").write_text("OCTOPUS_ESTADO=run_ok OK\n", encoding="utf-8")
    llamadas.clear()
    res_l = rec.limpiar(st)
    chk(res_l == {"run_id": "run_ok", "estado": "OK", "detalle": ""} and not rec.DIR_TEMP.exists()
        and any("/delete {22222222-2222-2222-2222-222222222222}" in " ".join(c) for c in llamadas)
        and not (st / "recuperar_imagen_pendiente.json").exists(),
        "al volver: quita la entrada de arranque y la carpeta temporal, y lee el resultado", [res_l, llamadas])
    # si bcdedit falla a mitad: se deshace lo hecho y no se reinicia
    llamadas.clear()

    def run_falla(c, timeout=600, ocultar=""):
        if c[:2] == ["bcdedit", "/create"] and "osloader" in c:
            llamadas.append(c)
            return CompletedProcess(c, 1, "", "Acceso denegado")
        return fake_run(c, timeout, ocultar)
    rec._run = run_falla
    rf = rec.preparar_y_reiniciar(st, "12/31/2026-21:39", r"\\192.168.1.34\OCTOPUS_imagenes", "run_f", "u", "p")
    txt = [" ".join(c) for c in llamadas]
    chk(rf["status"] == "error" and any("/delete {11111111-1111-1111-1111-111111111111}" in x for x in txt)
        and not any(x.startswith("shutdown") for x in txt) and not rec.DIR_TEMP.exists(),
        "si algo falla al prepararlo, se deshace y NO se reinicia", [rf, txt])

    # el panel lee el estado que deja el equipo en la carpeta de imágenes del servidor
    import carpeta_imagenes as ci
    base = tmp / "srv"
    (base / "imagenes").mkdir(parents=True)
    (base / "imagenes" / "octopus_recuperacion_HP650.log").write_text(
        "OCTOPUS_ESTADO=otra OK\nOCTOPUS_ESTADO=run_ok WINRE_INICIO\nOCTOPUS_ESTADO=run_ok RESTAURANDO\n"
        "bla bla\nOCTOPUS_ESTADO=run_ok ERROR rc=5\n"
        "OCTOPUS_ESTADO=run_pre WINRE_INICIO\nOCTOPUS_ESTADO=run_pre ERROR version_no_encontrada\n",
        encoding="utf-8")
    lr = ci.leer_log_recuperacion(base, "HP650", "run_ok")
    lr_pre = ci.leer_log_recuperacion(base, "portatil-casa", "run_pre", maquina="hp650")
    chk(lr.get("estado") == "ERROR" and lr.get("detalle") == "rc=5" and lr.get("empezo_restaurar") is True
        and ci.leer_log_recuperacion(base, "HP650", "x") == {},
        "el panel lee en qué va la recuperación (de esta orden, no de otra) y sabe si empezó a restaurar", lr)
    chk(lr_pre.get("estado") == "ERROR" and lr_pre.get("detalle") == "version_no_encontrada"
        and lr_pre.get("empezo_restaurar") is False,
        "encuentra el log por nombre Windows (maquina) sin importar mayúsculas y distingue fallo previo", lr_pre)

    # ordenes.ultimo_latido + doble aprobación en lib/seguridad.py (sin Flask)
    import sqlite3
    import time
    import ordenes as ord_m
    import seguridad as seg_m
    db_u = tmp / "unit.db"
    conn = sqlite3.connect(db_u)
    conn.execute("CREATE TABLE systems (id INTEGER PRIMARY KEY, hostname TEXT, last_seen_ts REAL)")
    t_lat = time.time() - 5
    conn.execute("INSERT INTO systems (hostname, last_seen_ts) VALUES ('HP650', ?)", (t_lat,))
    conn.commit()
    conn.close()
    ord_m.init(str(db_u))
    chk(abs(ord_m.ultimo_latido("hp650") - t_lat) < 0.01 and ord_m.en_linea("HP650"),
        "ordenes.ultimo_latido devuelve la hora exacta del último latido", ord_m.ultimo_latido("hp650"))

    seg_m.init(str(db_u))
    aid = seg_m.pedir(str(db_u), "recuperar_imagen",
                      {"id": 7, "hostname": "HP650", "version": "12/31/2026-21:39"},
                      "Recuperar la imagen de disco (12/31/2026-21:39) de HP650 (borra C:)", 1, "admin1", 24)
    p0, mot0 = seg_m.decidir(str(db_u), aid, 1, "admin1", True)
    p1, mot1 = seg_m.decidir(str(db_u), aid, 2, "admin2", True)
    chk(p0 is None and "otro administrador" in mot0 and p1 is not None
        and p1["accion"] == "recuperar_imagen" and p1["datos"]["version"] == "12/31/2026-21:39",
        "doble aprobación para recuperar_imagen: no deja autoaprobarse y aprueba otro admin", [mot0, p1])

    # pruebas completas con el panel Flask (en CI donde están las dependencias del servidor)
    import importlib.util
    _hay_flask = importlib.util.find_spec("flask") is not None

    if _hay_flask:
        import json as _json
        import re as _re
        tmp_p = tmp / "panel"
        tmp_p.mkdir()
        os.environ.update(DB_PATH=str(tmp_p / "p.db"), OCTOPUS_DATA=str(tmp_p / "data"),
                          ADMIN_PASSWORD="ClaveInicialDePrueba-123", PANEL_HTTPS="0",
                          OCTOPUS_BOVEDA_DIR=str(tmp_p / "boveda"))
        import admin_panel as ap
        ap.app.config.update(TESTING=True)
        orig_base = ap.BASE_DIR
        ap.BASE_DIR = str(tmp_p)
        (tmp_p / "imagenes").mkdir(exist_ok=True)
        # equipo Windows de prueba + segundo administrador
        with ap.get_db_connection() as c:
            c.execute("UPDATE users SET must_change_password = 0 WHERE username = 'admin'")
            c.execute("INSERT INTO users (username, email, password_hash, role, must_change_password) "
                      "VALUES ('admin2', 'admin2@octopus.local', ?, 'admin', 0)",
                      (ap.hash_password("ClaveAdmin2-2027!"),))
            cur = c.execute("INSERT INTO systems (hostname, ip_address, os_family, status, notes, last_seen_ts) "
                            "VALUES ('HP650', '192.168.1.50', 'windows', 'online', ?, ?)",
                            (_json.dumps({"imagen": {"activa": True, "en_servidor": True,
                                                     "destino": r"\\192.168.1.34\OCTOPUS_imagenes"}}),
                             time.time()))
            sid = cur.lastrowid
        ap.config_manager.set_config("modo_uso", "empresa", 1)
        ap.config_manager.set_config("dosfa", False, 1)
        ap.config_manager.set_config("imagen_disco", True, 1)
        ap.config_manager.set_config("doble_aprobacion", True, 1)

        # 1) _sincronizar_recuperacion_imagen: NO da por buena una orden vieja ni un OK sin latido posterior;
        #    sí la cierra cuando llega un latido posterior (o vuelta con mismo run_id) y rota la clave con IP de respaldo
        rotadas = []
        orig_disp = ci.disponible
        orig_prep = ap._preparar_carpeta_imagenes
        orig_pedir = ord_m.pedir
        ci.disponible = lambda: (True, "")
        ap._preparar_carpeta_imagenes = lambda s_id, ip_s: (rotadas.append((s_id, ip_s)) or {"ok": True})
        ord_m.pedir = lambda *a, **k: {"disponible": True, "versiones": ["12/31/2026-21:39"]}
        try:
            row = ap._get_system(sid)
            ap._guardar_recuperacion(sid, {"run_id": "run_nuevo", "version": "12/31/2026-21:39",
                                           "inicio": time.time() - 120, "estado": "reiniciando",
                                           "empezo_restaurar": False, "maquina": "HP650"}, reemplazar=True)
            with ap.get_db_connection() as c:
                c.execute("UPDATE systems SET agent_info = ? WHERE id = ?",
                          (_json.dumps({"recuperacion_imagen": {"run_id": "run_viejo", "estado": "OK", "detalle": ""}}),
                           sid))
            r_ign = ap._sincronizar_recuperacion_imagen(row)
            chk(r_ign.get("estado") == "reiniciando" and not rotadas,
                "panel: ignora un resultado OK de una orden anterior (otro run_id)", [r_ign, rotadas])

            # OK en el log ANTES de un latido nuevo: pasa a reiniciando_vuelta (no da OK falso con latido viejo)
            (tmp_p / "imagenes" / "octopus_recuperacion_HP650.log").write_text(
                "OCTOPUS_ESTADO=run_nuevo WINRE_INICIO\nOCTOPUS_ESTADO=run_nuevo RESTAURANDO\n"
                "OCTOPUS_ESTADO=run_nuevo OK\n", encoding="utf-8")
            with ap.get_db_connection() as c:
                c.execute("UPDATE systems SET last_seen_ts = ? WHERE id = ?", (time.time() - 20, sid))
            ord_m._ultimo_visto.clear()
            r_esp = ap._sincronizar_recuperacion_imagen(row)
            chk(r_esp.get("estado") == "reiniciando_vuelta" and not rotadas,
                "panel: no da OK falso con un latido anterior al reinicio", [r_esp, rotadas])

            # llega latido NUEVO tras ok_desde (simulando panel reiniciado sin hilo vigilante)
            with ap.get_db_connection() as c:
                c.execute("UPDATE systems SET last_seen_ts = ? WHERE id = ?", (time.time() + 5, sid))
            r_ok = ap._sincronizar_recuperacion_imagen(row)
            chk(r_ok.get("estado") == "ok" and rotadas == [(None, "192.168.1.34")],
                "panel: cierra OK al volver tras reinicio del panel y rota contraseña sacando IP de respaldo",
                [r_ok, rotadas])

            # 2) Error antes de RESTAURANDO vs después de RESTAURANDO + aviso OCT-IMG-02 sin JOBS en memoria
            ap._guardar_recuperacion(sid, {"run_id": "run_err", "version": "12/31/2026-21:39",
                                           "inicio": time.time() - 60, "estado": "reiniciando",
                                           "empezo_restaurar": False, "maquina": "HP650"}, reemplazar=True)
            (tmp_p / "imagenes" / "octopus_recuperacion_HP650.log").write_text(
                "OCTOPUS_ESTADO=run_err WINRE_INICIO\nOCTOPUS_ESTADO=run_err ERROR sin_red\n", encoding="utf-8")
            r_err = ap._sincronizar_recuperacion_imagen(row)
            chk(r_err.get("estado") == "error" and "antes de tocar el disco" in r_err.get("detalle", ""),
                "panel: si falló antes de RESTAURANDO avisa que no se tocó el disco", r_err)
            ap.agentes.JOBS.clear()
            row_e = ap._get_system(sid)
            with ap.app.test_request_context():
                avs = ap._avisos([{"sys": row_e, "est": {"nivel": "ok", "texto": "Al día", "ultima": None,
                                                        "copias": [], "online": True, "info": {}}}])
            chk(any(a["codigo"] == "OCT-IMG-02" for a in avs),
                "panel: emite OCT-IMG-02 tras reinicio del servidor si la recuperación acabó en error", avs)

            # 3) Doble aprobación desde el formulario /equipos/<id>/imagen hasta /aprobaciones/<aid>
            lanzados = []
            orig_lanz = ap._lanzar_recuperacion_imagen
            orig_est = ap.agentes.estado_equipo
            ap._lanzar_recuperacion_imagen = lambda rw, v, u, ip="": (lanzados.append((rw["id"], v, u)) or (True, "lanzado"))
            ap.agentes.estado_equipo = lambda rw, **k: {"online": True, "nivel": "ok", "texto": "Al día",
                                                        "copias": [], "ultima": None, "info": {}}
            ap._guardar_recuperacion(sid, {"estado": "ok"}, reemplazar=True)
            try:
                def _tok(html):
                    m = _re.search(r'name="csrf_token" value="([^"]+)"', html)
                    return m.group(1) if m else ""
                cl1 = ap.app.test_client()
                cl1.post("/login", data={"csrf_token": _tok(cl1.get("/login").get_data(as_text=True)),
                                         "username": "admin", "password": "ClaveInicialDePrueba-123"})
                html_img = cl1.get(f"/equipos/{sid}/imagen").get_data(as_text=True)
                chk("Doble aprobación encendida" in html_img,
                    "panel: la pantalla de imagen avisa si la doble aprobación está encendida")
                cl1.post(f"/equipos/{sid}/imagen", data={"csrf_token": _tok(html_img), "accion": "recuperar",
                                                         "confirmar": "HP650", "version": "12/31/2026-21:39"})
                pends = seg_m.pendientes(str(tmp_p / "p.db"))
                chk(not lanzados and len(pends) == 1 and pends[0]["accion"] == "recuperar_imagen",
                    "panel: con doble aprobación encendida NO lanza aún y crea petición pendiente", [lanzados, pends])
                cl2 = ap.app.test_client()
                cl2.post("/login", data={"csrf_token": _tok(cl2.get("/login").get_data(as_text=True)),
                                         "username": "admin2", "password": "ClaveAdmin2-2027!"})
                tk2 = _tok(cl2.get("/ajustes").get_data(as_text=True))
                cl2.post(f"/aprobaciones/{pends[0]['id']}", data={"csrf_token": tk2, "decision": "aprobar"})
                chk(len(lanzados) == 1 and lanzados[0][0] == sid and lanzados[0][1] == "12/31/2026-21:39",
                    "panel: al aprobar el segundo administrador se lanza la recuperación", lanzados)
            finally:
                ap._lanzar_recuperacion_imagen = orig_lanz
                ap.agentes.estado_equipo = orig_est
        finally:
            ap.BASE_DIR = orig_base
            ci.disponible = orig_disp
            ap._preparar_carpeta_imagenes = orig_prep
            ord_m.pedir = orig_pedir
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("FALLOS:", ", ".join(FALLOS) if FALLOS else "ninguno")
sys.exit(1 if FALLOS else 0)

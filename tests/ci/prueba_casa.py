"""Prueba del MODO CASA.

    python tests/ci/prueba_casa.py            el panel con una base de datos nueva (cualquier sistema): «¿casa o
                                              empresa?», ajustes de cada modo, menú, mover las copias de disco...
    python tests/ci/prueba_casa.py nativo     contra el servidor NATIVO ya instalado en Windows o Mac (pruebas de
                                              GitHub y el Espacio aislado de Windows): elegir casa, «Proteger este
                                              ordenador» de verdad, copia, y pasar las copias a otro disco (si lo
                                              hay) y seguir copiando allí sin perder nada.
                                              (en Mac, como root: sudo <python del servidor> ...)
"""
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
FALLOS = []


def chk(c, n, x=""):
    print("PASS" if c else "FAIL", n, str(x)[:300])
    if not c:
        FALLOS.append(n)


def tok(html):
    m = re.search(r'name="csrf_token" value="([^"]+)"', html)
    return m.group(1) if m else ""


# =============================================================================================== 1. panel (unidad)
def unidad():
    tmp = tempfile.mkdtemp()
    os.environ.update(DB_PATH=os.path.join(tmp, "nueva.db"), OCTOPUS_DATA=os.path.join(tmp, "data"),
                      ADMIN_PASSWORD="ClaveInicialDePrueba-123", PANEL_HTTPS="0",
                      OCTOPUS_BOVEDA_DIR=os.path.join(tmp, "boveda"))
    sys.path.insert(0, str(RAIZ / "lib"))
    import admin_panel as a
    import casa
    a.app.config.update(TESTING=True)
    c = a.app.test_client()

    def post(ruta, datos, desde):
        return c.post(ruta, data=dict(datos, csrf_token=tok(c.get(desde).get_data(as_text=True))))

    r = c.post("/login", data={"csrf_token": tok(c.get("/login").get_data(as_text=True)), "username": "admin",
                               "password": "ClaveInicialDePrueba-123"})
    nueva = "OtraClaveSegura-2026!"
    r = post("/cuenta/contrasena", {"actual": "ClaveInicialDePrueba-123", "nueva": nueva, "repetir": nueva},
             "/cuenta/contrasena")
    r = c.get("/inicio")
    chk(r.status_code == 302 and r.headers["Location"].endswith("/bienvenida"),
        "tras cambiar la contraseña, pregunta «¿casa o empresa?»", r.headers.get("Location"))
    t = c.get("/bienvenida").get_data(as_text=True)
    chk("Para casa" in t and "Para una empresa" in t and "máquina aparte" in t, "explica las dos opciones")
    chk(c.get("/ajustes").status_code == 302, "no deja usar el panel hasta elegir")

    r = post("/bienvenida", {"modo": "casa"}, "/bienvenida")
    chk(r.status_code == 302 and r.headers["Location"].endswith("/casa"), "elegir casa lleva a «Tu ordenador»")
    cm = a.config_manager
    chk(cm.get_config("modo_uso") == "casa", "queda guardado el modo casa")
    chk(cm.get_config("dosfa") is False and cm.get_config("informe_mensual") is False and
        cm.get_config("discreto") is True, "ajustes de casa: sin 2FA obligatoria ni informes, discreto encendido")
    t = c.get("/inicio").get_data(as_text=True)
    chk(c.get("/inicio").status_code == 200, "en casa no exige activar el móvil")
    chk("Tu ordenador" in t and "Ordenadores" in t and ">Incidentes" not in t, "menú de casa, más sencillo")
    chk("Proteger este ordenador" in t, "Inicio invita a proteger este ordenador")
    chk(t.count("data-tema-btn") >= 2 and 'html[data-tema="oscuro"]' in t, "botón de modo oscuro arriba a la derecha")
    # en casa también hay varios ordenadores: el barrido de red se ve (antes el modo casa lo apagaba)
    chk(cm.get_config("buscar_equipos") is True and "Buscar los otros ordenadores de casa" in t,
        "en casa, Inicio también ofrece buscar los otros ordenadores de la red")
    t = c.get("/equipos").get_data(as_text=True)
    chk("Buscar equipos en la red" in t, "y en «Ordenadores» está el botón de buscar")
    t = c.get("/equipos/nuevo").get_data(as_text=True)
    chk("Buscar los equipos de mi red" in t, "«Añadir equipo» empieza ofreciendo buscarlo en la red")
    t = c.get("/equipos/nuevo?hostname=PC-SALON&so=windows&ip=192.168.1.40").get_data(as_text=True)
    chk('value="PC-SALON"' in t and 'value="windows" selected' in t and 'value="192.168.1.40"' in t
        and "Buscar los equipos de mi red" not in t, "desde la búsqueda llega con nombre, sistema e IP ya puestos")
    # servidores ya instalados en casa con la versión anterior: se enciende una sola vez al actualizar
    cm.set_config("buscar_equipos", False)
    casa.arreglos_al_actualizar(cm)
    chk(cm.get_config("buscar_equipos") is False, "el arreglo ya hecho no vuelve a tocar lo que elija el usuario")
    cm.set_config("arreglo_315_buscar_equipos", False)
    casa.arreglos_al_actualizar(cm)
    chk(cm.get_config("buscar_equipos") is True, "al actualizar, el modo casa vuelve a tener la búsqueda en la red")
    t = c.get("/casa").get_data(as_text=True)
    chk(c.get("/casa").status_code == 200 and "¿Dónde guardo las copias?" in t or "Docker" in t,
        "la pantalla «Tu ordenador» se abre", t[:200])

    # con este ordenador ya protegido, la pantalla sigue abriéndose
    with a.get_db_connection() as cx:
        cx.execute("INSERT INTO systems (hostname, ip_address, os_family, status, notes) VALUES (?, '127.0.0.1', "
                   "'windows', 'unknown', ?)", (casa.nombre_este_equipo(), json.dumps({"rutas": ["C:/x"]})))
    r = c.get("/casa")
    chk(r.status_code == 200, "«Tu ordenador» con el ordenador ya protegido", r.status_code)
    t = c.get(f"/equipos/{a._este_equipo()['id']}/instalar").get_data(as_text=True)
    chk(t.find("Descargar octopus-") < t.find("Instalar desde aquí") and "<details" in t,
        "Windows: primero el instalador de doble clic; entrar por SSH queda en «Avanzado»")
    # barra de «Copiando…»: con una copia en marcha, se ve la barra y no se puede pedir otra (aunque se pulse mil veces)
    import ordenes as _o
    eq = a._este_equipo()
    _o.guardar_progreso(eq["hostname"], {"tipo": "copia", "fase": "copiando", "porcentaje": 42.3, "inicio": time.time() - 600,
                                         "bytes_hechos": 12 * 1024 ** 3, "bytes_total": 28 * 1024 ** 3,
                                         "archivos_hechos": 1200, "archivos_total": 3000, "segundos_restantes": 1500})
    t = c.get(f"/equipos/{eq['id']}").get_data(as_text=True)
    chk("Copiando… 42 %" in t and "data-progreso-sid" in t and "12,0 de 28,0 GB" in t and "quedan unos 25 min" in t,
        "con una copia en marcha, la ficha enseña la barra con GB y lo que queda")
    chk(f'action="/equipos/{eq["id"]}/copia"' not in t, "y no deja pulsar «Hacer copia ahora»")
    j = c.get(f"/api/equipos/{eq['id']}/progreso").get_json()
    chk(j and j["copiando"] and j["copiando"]["porcentaje"] == 42.3, "la barra se actualiza sola (consulta al panel)", j)
    import agentes as _ag
    antes = len(_ag.trabajos_de(eq["id"], 50))
    for _ in range(5):
        post(f"/equipos/{eq['id']}/copia", {}, f"/equipos/{eq['id']}")
    chk(len(_ag.trabajos_de(eq["id"], 50)) == antes, "pulsar «copia» 5 veces mientras copia no pide ninguna copia más")
    chk("data-progreso-sid" in c.get("/inicio").get_data(as_text=True), "Inicio también enseña la barra")
    # copia rápida: restic aún no ha dicho el porcentaje → barra que se mueve y cuánto lleva, no «0 %» parada
    _o.guardar_progreso(eq["hostname"], {"tipo": "copia", "fase": "preparando", "porcentaje": 0, "inicio": time.time() - 12})
    j = c.get(f"/api/equipos/{eq['id']}/progreso").get_json()["copiando"]
    chk(j["preparando"] and j["etiqueta"].startswith("lleva ") and "Mirando qué ha cambiado" in j["texto"],
        "sin porcentaje todavía: dice que está mirando qué ha cambiado y cuánto lleva", j)
    t = c.get(f"/equipos/{eq['id']}").get_data(as_text=True)
    chk('progreso esperando' in t and "0 %" not in t, "y la barra va y viene en vez de quedarse en 0 %")
    _o.guardar_progreso(eq["hostname"], None)
    chk(c.get(f"/api/equipos/{eq['id']}/progreso").get_json()["copiando"] is None, "al acabar la copia, la barra se va")
    t = c.get("/ajustes").get_data(as_text=True)
    chk("Encendidas (" in t and "Apagadas (" in t and 'class="chip-fun' in t,
        "Ajustes: la tarjeta «Funciones» enseña qué está encendido y qué no")
    # actualizaciones: la página se refresca sola mientras se actualiza y luego dice «Listo»
    import actualizar as _act, json as _json
    _act.DIR.mkdir(parents=True, exist_ok=True)
    (_act.DIR / "pedida").write_text("9.9.9")
    t = c.get("/ajustes").get_data(as_text=True)
    chk('id="act-marcha"' in t and "se actualiza sola" in t, "actualizando: la página avisa de que se refresca sola")
    (_act.DIR / "pedida").unlink()
    (_act.DIR / "resultado.json").write_text(_json.dumps({"ok": True, "detalle": "Actualizado", "fecha": __import__("datetime").datetime.now().astimezone().isoformat()}))
    t = c.get("/ajustes").get_data(as_text=True)
    chk("Listo: ya tienes la versión" in t, "al acabar: «Listo, ya tienes la versión…»")
    (_act.DIR / "resultado.json").unlink()
    chk("sudo bash" not in c.get("/ajustes").get_data(as_text=True) or os.name != "nt", "en Windows no salen comandos de Linux")
    # los agentes se actualizan solos: la huella del servidor y la del agente son la misma cuenta; se actualiza
    # entero, guarda el de antes, no pone archivos rotos y no lo hace a mitad de una copia
    import base64 as _b64, shutil as _sh, tempfile as _tf
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "agentes"))
    import zerotouch_agent as ag
    huella, archivos = a._paquete_agente()
    chk(ag.huella_agente(Path(__file__).resolve().parents[2] / "agentes") == huella, "agente y servidor calculan la misma huella", huella)
    chk(c.post("/api/agente/actualizacion").status_code == 401, "solo un agente de verdad puede pedir el agente nuevo")
    viejo = Path(_tf.mkdtemp())
    for n, b in archivos.items():
        (viejo / n).write_bytes(b.replace(b"AGENT_VERSION", b"AGENT_VERSION_VIEJA", 1) if n == "zerotouch_agent.py" else b)
    paquete = {"huella": huella, "version": "9.9", "archivos": {n: _b64.b64encode(b).decode() for n, b in archivos.items()}}
    ag._https = lambda cfg, ruta, datos, timeout=0: paquete
    ag.leer_progreso = lambda: {"porcentaje": 10}
    chk(ag.actualizar_agente({}, huella, carpeta=viejo, reiniciar=False).startswith("esperando"), "no se actualiza a mitad de una copia")
    ag.leer_progreso = lambda: None
    ag._ultimo_intento_actualizar[0] = 0
    chk(ag.actualizar_agente({}, huella, carpeta=viejo, reiniciar=False) == "actualizado" and ag.huella_agente(viejo) == huella
        and (viejo / "zerotouch_agent.py.anterior").exists(), "se pone al día solo y guarda el de antes")
    chk(ag.actualizar_agente({}, huella, carpeta=viejo, reiniciar=False) == "al día", "si ya está al día, no hace nada")
    roto = dict(paquete, archivos=dict(paquete["archivos"], **{"zerotouch_agent.py": _b64.b64encode(b"def roto(:").decode()}))
    ag._https = lambda cfg, ruta, datos, timeout=0: roto
    (viejo / "octopus_bd.py").write_bytes(b"# distinto\n")
    ag._ultimo_intento_actualizar[0] = 0
    r = ag.actualizar_agente({}, "otra", carpeta=viejo, reiniciar=False)
    chk(r.startswith("no se pudo") and b"def roto" not in (viejo / "zerotouch_agent.py").read_bytes(),
        "si llega un archivo roto, no se pone nada y sigue el de antes", r)
    _sh.rmtree(viejo, ignore_errors=True)
    # un agente antiguo (no conoce un archivo nuevo del agente) también se pone al día: pasó con la 3.1.14, que
    # añadió octopus_recuperar_imagen.py y el portátil se quedaba en «los archivos no han llegado bien» para siempre
    nuevo_arch = next(iter(a.ARCHIVOS_AGENTE_DESDE))
    sub, h_sub = a._archivos_para_agente(archivos, huella, "3.3")
    chk(nuevo_arch not in sub and h_sub != huella and a._archivos_para_agente(archivos, huella, ag.AGENT_VERSION) == (archivos, huella),
        "al agente antiguo se le manda solo lo que conoce; al nuevo, todo")
    viejo = Path(_tf.mkdtemp())
    conocidos = [n for n in ag.ARCHIVOS_AGENTE if n != nuevo_arch]
    for n in conocidos:
        if n in archivos:
            (viejo / n).write_bytes(archivos[n].replace(b"AGENT_VERSION", b"AGENT_VERSION_VIEJA", 1) if n == "zerotouch_agent.py" else archivos[n])
    guardado = ag.ARCHIVOS_AGENTE
    ag.ARCHIVOS_AGENTE = conocidos
    ag._https = lambda cfg, ruta, datos, timeout=0: {"huella": h_sub, "archivos": {n: _b64.b64encode(b).decode() for n, b in sub.items()}}
    ag._ultimo_intento_actualizar[0] = 0
    r = ag.actualizar_agente({}, h_sub, carpeta=viejo, reiniciar=False)
    chk(r == "actualizado", "un agente antiguo se actualiza aunque el nuevo traiga un archivo más", r)
    ag.ARCHIVOS_AGENTE = guardado
    # y el agente nuevo acepta un módulo octopus_*.py que aún no conoce (para el próximo archivo que se añada)
    extra = dict(archivos, **{"octopus_futuro.py": b"X = 1\n"})
    import hashlib as _hl
    hh = _hl.sha256()
    for n in sorted(extra):
        hh.update(n.encode() + b"\0" + extra[n] + b"\0")
    ag._https = lambda cfg, ruta, datos, timeout=0: {"huella": hh.hexdigest()[:16], "archivos": {n: _b64.b64encode(b).decode() for n, b in extra.items()}}
    ag._ultimo_intento_actualizar[0] = 0
    r = ag.actualizar_agente({}, hh.hexdigest()[:16], carpeta=viejo, reiniciar=False)
    chk(r == "actualizado" and (viejo / "octopus_futuro.py").exists(), "el agente acepta un módulo nuevo que aún no conoce", r)
    _sh.rmtree(viejo, ignore_errors=True)
    chk(any(f["clave"] == "actualizar_agentes" and f["defecto"] for f in __import__("funciones").FUNCIONES),
        "«Los equipos se actualizan solos» viene encendida")
    # Ajustes → Funciones: un solo «Guardar cambios» para todo (antes, un botón por función)
    t = c.get("/ajustes/funciones").get_data(as_text=True)
    chk(t.count('type="submit" id="guardar-boton"') == 1 and ">Guardar</button>" not in t and 'onchange="this.form.submit()"' not in t,
        "Funciones: un solo botón «Guardar cambios», sin guardados sueltos")
    vistas = {f"vista__{k}": "1" for k in ("monitorizacion", "buscar_equipos", "icono_usuario")}
    def guardar_juntas(extra):
        return c.post("/ajustes/funciones", data=dict(vistas, todas="1", csrf_token=tok(c.get("/ajustes/funciones").get_data(as_text=True)), **extra))
    antes_icono = cm.get_config("icono_usuario")
    guardar_juntas({"monitorizacion__encendida": "on", "buscar_equipos__encendida": "on",
                    **({"icono_usuario__encendida": "on"} if not antes_icono else {})})
    chk(cm.get_config("monitorizacion") is True and cm.get_config("buscar_equipos") is True
        and cm.get_config("icono_usuario") is (not antes_icono), "varios cambios a la vez, guardados de una")
    guardar_juntas({"buscar_equipos__encendida": "on", **({"icono_usuario__encendida": "on"} if not antes_icono else {}),
                    "monitorizacion__op_procesos": "no-vale"})
    chk(cm.get_config("monitorizacion") is True, "si un valor está mal, no se guarda nada (ni lo demás)")
    guardar_juntas({"buscar_equipos__encendida": "on", **({"icono_usuario__encendida": "on"} if antes_icono else {})})
    chk(cm.get_config("monitorizacion") is False and cm.get_config("icono_usuario") is antes_icono,
        "y apagar también va con el mismo botón")
    # «Reinstalar o cambiar de sistema» (en pruebas): apagada no se abre; encendida, comprueba y no cambia nada
    r = c.get(f"/equipos/{a._este_equipo()['id']}/reinstalar")
    chk(r.status_code == 302, "reinstalar: en pruebas y apagada, no se abre", r.status_code)
    cm.set_config("reinstalar_sistema", True)
    t = c.get(f"/equipos/{a._este_equipo()['id']}/reinstalar").get_data(as_text=True)
    chk("Comprobaciones" in t and "Copia reciente en OCTOPUS" in t and "No borra ni cambia nada" in t,
        "reinstalar: dice qué falta (empezando por la copia) y que de momento solo comprueba")
    cm.set_config("reinstalar_sistema", False)
    # «Pasar a un ordenador nuevo»: la pantalla se abre y propone bien dónde poner cada carpeta
    sid = a._este_equipo()["id"]
    r = c.get(f"/equipos/{sid}/pasar")
    chk(r.status_code == 200 and "Pasar lo de" in r.get_data(as_text=True), "pantalla «Pasar a un ordenador nuevo»",
        r.status_code)
    pd = a.propuesta_destino
    chk(pd(r"C:\Users\pepe\Documents", [r"C:\Users\juan\Desktop"]) == r"C:\Users\juan\Documents"
        and pd("/home/ana/Fotos", ["/home/luis/Documentos"]) == "/home/luis/Fotos"
        and pd(r"C:\Users\pepe\Documents", [r"C:\Users\a\x", r"C:\Users\b\x"]) == r"C:\Users\pepe\Documents"
        and pd(r"D:\Trabajo", [r"C:\Users\juan\Desktop"]) == r"D:\Trabajo",
        "propone la misma carpeta con el usuario del ordenador nuevo (y si duda, la deja igual)")
    chk(pd(r"C:\Users\pepe\Fotos", ["/home/jose"], "linux", "HP650") == "/home/jose/Fotos"
        and pd(r"C:\Users", ["/home/jose"], "linux", "HP650") == "/home/jose/Desde-HP650"
        and pd("/Users/ana/Desktop/X", [r"C:\Users\jose"], "windows", "MAC") == r"C:\Users\jose\Desktop\X"
        and pd("/home/ana", [r"C:\Users\jose"], "windows", "UBU") == r"C:\Users\jose\Desde-UBU"
        and pd(r"C:\Users", [], "windows", "HP") == r"C:\Users"
        and pd(r"C:\Users", ["/Users"], "macos", "HP") == "/Users/Shared/Desde-HP"
        and pd("/Users/ana/Fotos:2026", [r"C:\Users\jose"], "windows", "MAC") == r"C:\Users\jose\Fotos_2026"
        and pd(r"c:\users\pepe\Docs", ["/home/luis"], "linux", "PC") == "/home/luis/Docs",
        "entre sistemas distintos propone la ruta a la manera del nuevo (y lo de todas las personas, aparte)")
    # «Imagen de disco» (solo Windows): apagada se queda en la ficha; encendida, la pantalla se abre y guarda
    r = c.get(f"/equipos/{sid}/imagen")
    chk(r.status_code == 302, "imagen de disco: en pruebas y apagada, no se abre", r.status_code)
    cm.set_config("imagen_disco", True)
    r = c.get(f"/equipos/{sid}/imagen")
    t = r.get_data(as_text=True)
    chk(r.status_code == 200 and "ni arranca" in t and "Recuperación de imagen del sistema" in t,
        "pantalla «Imagen de disco» con los pasos para recuperar", r.status_code)
    r = post(f"/equipos/{sid}/imagen", {"activa": "on", "destino": "C:/no-vale", "dias": "7"}, f"/equipos/{sid}/imagen")
    with a.get_db_connection() as cx:
        notas = json.loads(cx.execute("SELECT notes FROM systems WHERE id=?", (sid,)).fetchone()[0])
    chk("imagen" not in notas, "un destino que no vale no se guarda", notas)
    r = post(f"/equipos/{sid}/imagen", {"activa": "on", "destino": "e:\\", "dias": "3"}, f"/equipos/{sid}/imagen")
    with a.get_db_connection() as cx:
        notas = json.loads(cx.execute("SELECT notes FROM systems WHERE id=?", (sid,)).fetchone()[0])
    chk(notas.get("imagen") == {"activa": True, "destino": "E:", "dias": 3}, "guarda destino E: y cada 3 días", notas)
    import octopus_imagen as oi
    chk(oi.destino_valido("\\\\NAS\\copias\\") == "\\\\NAS\\copias" and oi.destino_valido("C:/x") is None
        and oi.destino_valido("rm -rf") is None and oi.destino_valido("\\\\srv") is None,
        "destino: unidad o carpeta de red, y nada más")
    chk(not a._fun.para_equipo("imagen_disco", "linux")[0], "en Linux no se ofrece")
    # carpeta de red: el agente es SYSTEM y en casa necesita usuario y contraseña (29/12/2026)
    post(f"/equipos/{sid}/imagen", {"activa": "on", "destino": "\\\\192.168.1.34\\OCTOPUS_imagenes", "dias": "7",
                                    "usuario": "PC\\octopus_imagen", "clave": "Secreta-123"}, f"/equipos/{sid}/imagen")
    fila = a._get_system(sid)
    im = a.agentes.notas_equipo(fila).get("imagen") or {}
    chk(im.get("usuario") == "PC\\octopus_imagen" and im.get("clave_cifrada") and "Secreta-123" not in json.dumps(im),
        "carpeta de red: guarda el usuario y la contraseña CIFRADA", im)
    aj = a._ajustes_agente(fila)["imagen"]
    chk(aj["usuario"] == "PC\\octopus_imagen" and aj["clave"] == "Secreta-123", "y se la pasa al agente para entrar", aj)
    post(f"/equipos/{sid}/imagen", {"activa": "on", "destino": "\\\\192.168.1.34\\OCTOPUS_imagenes", "dias": "7",
                                    "usuario": "PC\\octopus_imagen", "clave": ""}, f"/equipos/{sid}/imagen")
    chk(a._ajustes_agente(a._get_system(sid))["imagen"]["clave"] == "Secreta-123",
        "guardar sin escribir otra vez la contraseña no la borra")
    t = c.get(f"/equipos/{sid}/imagen").get_data(as_text=True)
    chk("Carpeta de red: usuario y contraseña" in t and "Secreta-123" in t and "Apúntalos en papel" in t,
        "la página enseña los datos para recuperar desde la carpeta de red")
    with a.get_db_connection() as cx:
        audit = " ".join(r[0] or "" for r in cx.execute("SELECT details FROM audit_logs").fetchall())
    chk("Secreta-123" not in audit, "la contraseña no sale en el registro de auditoría")
    cm.set_config("imagen_disco", False)
    # doble aprobación: un administrador nuevo no puede aprobar lo del que lo creó (empieza como «solo ver»)
    cm.set_config("doble_aprobacion", True)
    post("/ajustes/usuarios/nuevo", {"username": "segundo", "email": "s@x.es", "role": "admin"}, "/ajustes/usuarios")
    post("/ajustes/usuarios/nuevo", {"username": "tercero", "email": "t@x.es", "role": "admin"}, "/ajustes/usuarios")
    with a.get_db_connection() as cx:
        roles = dict(cx.execute("SELECT username, role FROM users WHERE username IN ('segundo','tercero')").fetchall())
    chk(roles == {"segundo": "admin", "tercero": "lectura"},
        "doble aprobación: el primer administrador extra se crea (no hay quien apruebe), el siguiente espera aprobación",
        roles)
    with a.get_db_connection() as cx:
        cx.execute("DELETE FROM users WHERE username IN ('segundo','tercero')")
        cx.execute("DELETE FROM aprobaciones") if cx.execute(
            "SELECT name FROM sqlite_master WHERE name='aprobaciones'").fetchone() else None
    cm.set_config("doble_aprobacion", False)
    # recuperar: la copia tiene que ser de este equipo (todas están en el mismo almacén)
    import agentes as _ag2
    antes = len(_ag2.trabajos_de(sid, 50))
    t = post(f"/equipos/{sid}/restaurar", {"ruta": "C:/x", "copia": "x;rm -rf /"}, f"/equipos/{sid}")
    t2 = post(f"/equipos/{sid}/restaurar", {"ruta": "C:/x", "copia": "deadbeef"}, f"/equipos/{sid}")
    chk(len(_ag2.trabajos_de(sid, 50)) == antes, "recuperar: una copia rara o de otro equipo no se lanza")

    # «Este ordenador solo es para trabajar en la máquina virtual» y la máquina con OCTOPUS dentro
    cm.set_config("copias_vm", True)
    with a.get_db_connection() as cx:
        cx.execute("INSERT INTO systems (hostname, ip_address, os_family, status, notes) VALUES ('ANA-VM', '10.0.0.9', "
                   "'windows', 'unknown', '{}')")
        invitado = cx.execute("SELECT id FROM systems WHERE hostname='ANA-VM'").fetchone()[0]
    chk(a.propuesta_dentro([{"nombre": "ana vm"}, {"nombre": "Otra"}], a._todos_los_equipos(), sid)
        == {"ana vm": invitado, "Otra": None}, "propone el equipo que se llama igual que la máquina virtual")
    r = post(f"/equipos/{sid}/vms", {"accion": "guardar", "activa": "on", "dias": "7", "solo": "on",
                                     "todas": ["Trabajo Ana", "Pruebas"], "incluir": ["Trabajo Ana"],
                                     "dentro_0": str(invitado), "dentro_1": "999"}, f"/equipos/{sid}/vms")
    fila = a._get_system(sid)
    conf = a.agentes.notas_equipo(fila).get("vms")
    chk(conf.get("solo") is True and conf.get("dentro") == {"Trabajo Ana": invitado} and conf.get("excluir") == ["Pruebas"],
        "guarda «solo la máquina virtual» y qué equipo es la máquina por dentro", conf)
    chk(a._ajustes_agente(fila)["vms"]["solo"] is True, "el agente recibe «solo la máquina virtual»")
    # OCTOPUS ve solo las máquinas virtuales y avisa de las que nadie ha elegido (y de las nuevas)
    est_vm = {"info": {"vms": [{"nombre": "Trabajo Ana", "tamano": 2 * 1024 ** 3}, {"nombre": "Pruebas"},
                               {"nombre": "Nueva", "tamano": 5 * 1024 ** 3}]}}
    chk(conf.get("conocidas") == ["Pruebas", "Trabajo Ana"]
        and [v["nombre"] for v in a.vms_sin_elegir(fila, est_vm)] == ["Nueva"]
        and a._ajustes_agente(fila)["vms"]["conocidas"] == ["Pruebas", "Trabajo Ana"],
        "avisa solo de la máquina virtual nueva (las elegidas, marcadas o no, ya no)", conf)
    with a.app.test_request_context():
        av_vm = a._aviso_vms_sin_copia(fila, est_vm, {})
    chk(av_vm and av_vm["codigo"] == "OCT-VM-03" and "Nueva (5.0 GB)" in av_vm["detalle"]
        and f"/equipos/{sid}/vms?elegir=1" in av_vm["elegir"] and av_vm["accion"] == "activar_vms_equipo"
        and av_vm["riesgo"] and not av_vm["auto"],
        "aviso de máquinas virtuales sin copia: botón «Copiar todas» (con permiso) y «Elegir cuáles»", av_vm)
    # guardar con el equipo apagado (no se ven las máquinas) no borra lo elegido; ninguna marcada = no copiar
    post(f"/equipos/{sid}/vms", {"accion": "guardar", "activa": "on", "dias": "1"}, f"/equipos/{sid}/vms")
    conf2 = a.agentes.notas_equipo(a._get_system(sid)).get("vms")
    chk(conf2.get("excluir") == ["Pruebas"] and conf2.get("conocidas") == ["Pruebas", "Trabajo Ana"]
        and conf2.get("dentro") == {"Trabajo Ana": invitado} and conf2.get("dias") == 1,
        "guardar con el equipo apagado conserva qué máquinas se copian", conf2)
    post(f"/equipos/{sid}/vms", {"accion": "guardar", "activa": "on", "dias": "1", "todas": ["Trabajo Ana", "Pruebas"],
                                 "todas_id": ["u-1", "u-2"]}, f"/equipos/{sid}/vms")
    conf3 = a.agentes.notas_equipo(a._get_system(sid)).get("vms")
    chk(conf3.get("activa") is False and conf3.get("conocidas_ids") == ["u-1", "u-2"],
        "desmarcar todas las máquinas = no copiar ninguna (y no fallar cada noche)", conf3)
    post(f"/equipos/{sid}/vms", {"accion": "guardar", "activa": "on", "dias": "7", "solo": "on",     # como estaba
                                 "todas": ["Trabajo Ana", "Pruebas"], "incluir": ["Trabajo Ana"],
                                 "dentro_0": str(invitado)}, f"/equipos/{sid}/vms")
    fila = a._get_system(sid)
    chk(a.agentes.solo_vms(fila) and a.agentes.horas_sin_copia(fila) >= 7 * 24,
        "si se copia cada semana, no avisa de «copia antigua» al día siguiente", a.agentes.horas_sin_copia(fila))
    llamado = {}
    orig = a.agentes._lanzar
    a.agentes._lanzar = lambda system, tipo, *x, **k: llamado.setdefault("tipo", tipo)
    a.agentes.lanzar_copia(fila)
    a.agentes._lanzar = orig
    chk(llamado.get("tipo") == "copia_vms", "«Hacer copia ahora» copia la máquina virtual", llamado)
    t = c.get(f"/equipos/{invitado}").get_data(as_text=True)
    chk("Es la máquina virtual «Trabajo Ana»" in t, "la ficha de la máquina dice de qué ordenador es")
    t = c.get(f"/equipos/{sid}").get_data(as_text=True)
    chk("ANA-VM" in t and "solo es para trabajar en su máquina virtual" in t, "la ficha del ordenador enseña su máquina")
    chk("máquina virtual de" in c.get("/equipos").get_data(as_text=True), "la lista de equipos las enseña juntas")
    cm.set_config("copias_vm", False)
    chk(not a.agentes.solo_vms(fila), "con la función apagada, se vuelve a copiar normal")

    # avisos: todos dicen qué pasa, por qué suele pasar y cómo se arregla; los trabajos fallidos tienen el suyo
    av = a._av
    malos = [c for c, v in av.CATALOGO.items() if not (v.get("por_que") and v.get("causas") and v.get("pasos"))]
    chk(not malos, "cada aviso dice qué pasa, por qué suele pasar y cómo se arregla", malos)
    casos = {("copia", "Copia en curso..."): "OCT-EQ-04", ("copia", "Copia completa del equipo en curso"): "OCT-COMP-01",
             ("copia_bd", ""): "OCT-BD-01", ("recuperacion_bd", ""): "OCT-BD-02", ("copia_vms", ""): "OCT-VM-01",
             ("recuperacion", "Recuperando la máquina virtual X"): "OCT-VM-02", ("imagen", ""): "OCT-IMG-01",
             ("recuperacion", "Pasando lo de PC-1 (copia x)"): "OCT-PASAR-01", ("recuperacion", "Recuperando 3 archivos"): "OCT-REC-01"}
    chk(all(av.codigo_trabajo(t, q) == c for (t, q), c in casos.items()), "cada trabajo fallido tiene su aviso",
        {k: av.codigo_trabajo(*k) for k in casos})
    chk("Por qué suele pasar" in av.texto("OCT-EQ-04", equipo="PC-1"), "el correo/Telegram también dice por qué suele pasar")
    # «Tu caso»: según el motivo real, cuál es la causa y su arreglo primero; el motivo no sale repetido
    f = av.ficha("OCT-EQ-04", equipo="PC-1", detalle="Fatal: unable to save snapshot: no space left on device")
    chk(f["tu_caso"] and "sitio" in f["tu_caso"]["causa"] and f["pasos"][0].startswith("Libera espacio"),
        "«Tu caso»: sin sitio → su arreglo el primero", f)
    chk(not any("no space left" in p for p in f["pasos"]) and "no space left" in f["dato"],
        "el motivo real va aparte, no repetido en los pasos", f["pasos"])
    t = av.texto("OCT-EQ-04", equipo="PC-1", detalle="dial tcp 10.0.0.1:8000: connection refused")
    chk("Tu caso: se perdió la conexión" in t and t.count("connection refused") == 1, "en el correo también, una sola vez", t)
    chk(av.tu_caso("algo rarísimo que no conocemos") is None and av.ficha("OCT-EQ-04", detalle="xyz")["tu_caso"] is None,
        "si el motivo no lo deja claro, no se inventa nada (salen las causas de siempre)")
    a._aa.rendido = lambda c: False
    m = a._aa.mensaje_resultado(dict(av.ficha("OCT-EQ-04", equipo="PC-1", detalle="x"), equipo="PC-1", detalle="x"),
                                False, "repository is already locked by PID 12", "c")
    chk("Tu caso: el almacén de copias estaba bloqueado" in m and m.count("already locked") == 1,
        "«no he podido»: dice tu caso según lo que pasó al repetirlo", m)
    # cada aviso que se puede arreglar tiene su arreglo: solo si no tiene riesgo, o con permiso (botón «Solucionar»)
    fuente = (Path(__file__).resolve().parents[2] / "lib" / "admin_panel.py").read_text(encoding="utf-8")
    sin = [f"{c} ({v['accion']})" for c, v in av.CATALOGO.items() if v.get("accion") and not (
        v["accion"] in a._aa.POLITICA and (f"'{v['accion']}'" in fuente or v["accion"] in av.ACCIONES_SERVIDOR))]
    chk(not sin, "cada «Solucionar» tiene su arreglo y su regla (solo o con permiso)", sin)
    # «¿Seguro?» antes de lo importante (un clic sin querer no hace nada)
    import re as _re
    T = Path(__file__).resolve().parents[2] / "templates"
    deben = {"incidente.html": "Responder ahora", "despliegue.html": "Dar código del despliegue", "rescate.html": "Dar código",
             "explorar.html": ">Recuperar<", "asistente.html": "Recuperar", "arranque_red.html": "encender",
             "pasar.html": "Pasar a", "equipo_nuevo.html": "Conectar e instalar", "casa.html": "Proteger este ordenador",
             "_aviso.html": "Solucionar", "usuarios.html": "usuario_cambiar", "monitor_equipo.html": "Es correcto"}
    faltan = []
    for f, txt in deben.items():
        h = (T / f).read_text(encoding="utf-8")
        forms = [m.group(0) for m in _re.finditer(r"<form\b.*?</form>", h, _re.S) if txt in m.group(0)]
        if not forms or not all("data-confirm" in x for x in forms):
            faltan.append(f)
    chk(not faltan, "lo importante pregunta «¿Seguro?» antes", faltan)
    b_ = (T / "base.html").read_text(encoding="utf-8")
    chk("[data-r=\"no\"]').focus()" in b_ and "Escape" in b_, "en la ventana de «¿Seguro?», el botón elegido es «No»")
    chk("data-confirm-original" in (T / "explorar.html").read_text(encoding="utf-8"),
        "recuperar sustituyendo avisa de que se pierden los cambios")
    peligrosos = [k for k, v in a._aa.POLITICA.items() if v.get("riesgo") and v.get("auto")]
    chk(not peligrosos, "lo que tiene riesgo nunca se hace solo: pide permiso", peligrosos)
    con_arreglo = {c for c, v in av.CATALOGO.items() if v.get("accion")}
    chk({"OCT-COMP-01", "OCT-BD-01", "OCT-VM-01", "OCT-IMG-01", "OCT-NUBE-01", "OCT-RED-01", "OCT-MON-13",
         "OCT-MON-16", "OCT-MON-17", "OCT-MON-18"} <= con_arreglo, "lo nuevo también se arregla con «Solucionar»",
        sorted(con_arreglo))
    t = c.get("/avisos/guia").get_data(as_text=True)
    chk(t.count('class="codigo"') == len(av.CATALOGO) and "Por qué suele pasar" in t, "guía con todos los avisos en el panel")
    t = c.get("/avisos/guia?q=rescate").get_data(as_text=True)
    chk("OCT-RES-02" in t and "OCT-EQ-01" not in t, "la guía se puede buscar")
    import subprocess as _sp
    rr = _sp.run([sys.executable, str(Path(__file__).resolve().parents[2] / "herramientas" / "generar_soluciones.py"),
                  "--comprobar"], capture_output=True, text=True)
    chk(rr.returncode == 0, "SOLUCIONES.md está al día con los avisos", rr.stdout)
    with a.get_db_connection() as cx:
        cx.execute("DELETE FROM systems WHERE id=?", (invitado,))
    with a.get_db_connection() as cx:
        cx.execute("DELETE FROM systems")

    # carpetas personales (con una carpeta de usuarios de mentira)
    usuarios = Path(tmp) / "Users"
    for p in ("ana/Documents", "ana/Pictures", "ana/OneDrive/Documentos", "Public/Documents", "Default/Documents"):
        (usuarios / p).mkdir(parents=True)
    casa.SISTEMA = "windows"
    encontradas = casa.carpetas_personales(str(usuarios))
    casa.SISTEMA = __import__("platform").system().lower()
    chk(any(x.endswith("Documents") and "ana" in x for x in encontradas) and
        not any("Public" in x or "Default" in x for x in encontradas) and
        any("OneDrive" in x for x in encontradas), "carpetas personales: las de cada persona, no las del sistema",
        encontradas)

    # mover las copias a otro disco: se copia todo, se apunta, se reinicia el almacén y no se borra lo viejo
    viejo = Path(os.environ["OCTOPUS_BOVEDA_DIR"]) / "octopus-backups"
    (viejo / "data").mkdir(parents=True)
    (viejo / "config").write_text("repo", encoding="utf-8")
    (viejo / "data" / "pack1").write_bytes(b"x" * 1000)
    otro = Path(tmp) / "USB"
    otro.mkdir()
    env = Path(tmp) / ".env"
    env.write_text("OCTOPUS_IP=1.2.3.4\nOCTOPUS_BOVEDA_DIR=/viejo\n", encoding="utf-8")
    casa.mover_copias(str(otro), env)
    for _ in range(50):
        if (casa.estado().get("mover") or {}).get("fase") in ("hecho", "error"):
            break
        time.sleep(0.1)
    e = casa.estado().get("mover") or {}
    nuevo = otro / "OCTOPUS-copias" / "octopus-backups"
    chk(e.get("fase") == "hecho" and (nuevo / "data" / "pack1").is_file(), "pasa las copias al otro disco", e)
    chk((viejo / "data" / "pack1").is_file(), "no borra las copias viejas")
    chk(str(casa.boveda_actual()) == str(otro / "OCTOPUS-copias"), "el almacén apunta al disco nuevo")
    chk(f"OCTOPUS_BOVEDA_DIR={otro / 'OCTOPUS-copias'}" in env.read_text(encoding="utf-8") and
        "OCTOPUS_IP=1.2.3.4" in env.read_text(encoding="utf-8"), "se apunta también en los ajustes del servidor")
    chk((casa.DATA / "reiniciar_servicios").is_file(), "pide reiniciar el almacén para usar el disco nuevo")

    # disco desconectado: el servidor lo nota y el panel lo dice claro
    sys.path.insert(0, str(RAIZ / "lib"))
    import servidor
    servidor.DATA, servidor.RUTA_ELEGIDA = casa.DATA, casa.DATA / "boveda_ruta.txt"
    servidor.DESCONECTADA = casa.DATA / "boveda_desconectada"
    servidor.RUTA_ELEGIDA.write_text(str(Path(tmp) / "no_existe" / "x" / "OCTOPUS-copias"), encoding="utf-8")
    servidor.boveda_actual()
    chk(servidor.DESCONECTADA.is_file(), "si el disco no está conectado, se apunta")
    chk("Conecta el disco de las copias" in c.get("/inicio").get_data(as_text=True), "Inicio avisa: conecta el disco")
    servidor.RUTA_ELEGIDA.write_text(str(otro / "OCTOPUS-copias"), encoding="utf-8")
    servidor.boveda_actual()
    chk(not servidor.DESCONECTADA.is_file(), "al conectarlo, el aviso se va solo")

    # cambiar a empresa desde Ajustes
    r = post("/ajustes/modo", {"modo": "empresa"}, "/ajustes")
    chk(cm.get_config("modo_uso") == "empresa" and cm.get_config("dosfa") is True, "cambiar a empresa: vuelve la 2FA")
    r = c.get("/acceso-directo/windows")
    chk(r.status_code == 200 and b"[InternetShortcut]" in r.data and b"URL=http" in r.data,
        "empresa: icono de OCTOPUS para el escritorio del PC del jefe (Windows)", r.data[:80])
    r = c.get("/acceso-directo/mac")
    chk(r.status_code == 200 and b"<plist" in r.data, "y para Mac")


# =============================================================================================== 2. Windows de verdad
CLAVE_CASA = "ClaveDeCasa-2026!x"   # solo en máquinas de prueba (GitHub y el Espacio aislado, que se borran)


def nativo():
    import platform
    import requests
    import urllib3
    urllib3.disable_warnings()
    windows = platform.system() == "Windows"
    R = Path(os.environ.get("OCTOPUS_RAIZ", r"C:\ProgramData\OCTOPUS-Servidor" if windows else "/usr/local/octopus-servidor"))
    B = "https://127.0.0.1:8080"
    s = requests.Session()
    s.verify = False
    s.trust_env = False

    def get(p):
        return s.get(B + p, timeout=60)

    def post(p, datos, desde):
        return s.post(B + p, data=dict(datos, csrf_token=tok(get(desde).text)), timeout=60)

    cred = (R / "data" / "CREDENCIALES_INICIALES.txt").read_text(encoding="utf-8")
    inicial = re.search(r"Contrasen?ñ?a[^:]*:\s*(\S+)", cred).group(1)
    s.post(B + "/login", data={"csrf_token": tok(get("/login").text), "username": "admin", "password": inicial})
    nueva = CLAVE_CASA
    post("/cuenta/contrasena", {"actual": inicial, "nueva": nueva, "repetir": nueva}, "/cuenta/contrasena")
    chk(get("/inicio").url.endswith("/bienvenida"), "primera vez: pregunta casa o empresa")
    r = post("/bienvenida", {"modo": "casa"}, "/bienvenida")
    chk(r.url.endswith("/casa") and "Proteger este ordenador" in r.text, "modo casa: pantalla «Tu ordenador»")

    # una carpeta personal de mentira para tener algo que copiar
    perfil = (Path(os.environ.get("SystemDrive", "C:") + "\\Users") if windows else Path("/Users")) / "prueba_casa" / "Documents"
    perfil.mkdir(parents=True, exist_ok=True)
    (perfil / "foto_de_las_vacaciones.txt").write_text("recuerdo importante", encoding="utf-8")
    t = get("/casa").text
    chk(str(perfil) in t, "encuentra las carpetas personales de este ordenador", str(perfil))
    r = post("/casa/proteger", {"carpetas": str(perfil)}, "/casa")
    fase = ""
    for _ in range(120):
        fase = (get("/casa/estado").json().get("proteger") or {}).get("fase")
        if fase in ("hecho", "error"):
            break
        time.sleep(5)
    chk(fase == "hecho", "«Proteger este ordenador» instala el agente aquí mismo", get("/casa/estado").json())
    log = R / "datos" / "logs" / "casa_instalacion.log"
    if fase != "hecho" and log.is_file():
        print(log.read_text(encoding="utf-8", errors="replace")[-3000:])

    sys.path.insert(0, str(R / "lib"))
    os.chdir(R)
    for linea in (R / ".env").read_text(encoding="utf-8").splitlines():
        if "=" in linea and not linea.startswith("#"):
            k, v = linea.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())
    import ordenes
    ordenes.init(str(R / "data" / "admin_panel.db"))
    equipo = (get("/casa/estado").json().get("proteger") or {}).get("equipo", "")   # el nombre con el que se dio de alta

    def pedir(metodo, ruta, datos=None, seg=600):
        return ordenes.pedir(equipo, metodo, ruta, datos, seg)

    for _ in range(90):
        if ordenes.en_linea(equipo):
            break
        time.sleep(2)
    chk(ordenes.en_linea(equipo), "el agente de este ordenador se conecta", equipo)
    r1 = pedir("POST", "/webhook/backup", {}, 1200)
    chk(r1.get("status") == "success", "primera copia en modo casa (vigilada por el modo discreto)", r1)
    chk("discreto" in r1, "la copia dice si fue despacio para no molestar", r1.get("discreto"))
    if windows:
        import subprocess
        estado = Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "Octopus-estado" / "estado.json"
        e = json.loads(estado.read_text(encoding="utf-8")) if estado.is_file() else {}
        chk(e.get("ok") is True and e.get("ultima_copia"), "deja el estado para el icono junto al reloj (sin claves)", e)
        tarea = subprocess.run(["schtasks", "/Query", "/TN", "OCTOPUS Icono"], capture_output=True, text=True)
        chk(tarea.returncode == 0, "en casa se instala el icono «OCTOPUS te protege» (al iniciar sesión)")
        icono = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Octopus" / "octopus_bandeja.ps1"
        t = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(icono), "-Prueba"],
                           capture_output=True, text=True, timeout=60).stdout.strip()
        chk(t.startswith("OK|OCTOPUS te protege. Ultima copia hace"), "el icono dice «te protege» y cuándo fue la copia", t)

    # pasar las copias a otro disco (en GitHub Windows es D:; en Mac, un disco de mentira montado en /Volumes)
    discos = get("/casa/discos").json()
    chk(any(d["sistema"] for d in discos), "lista los discos y sabe cuál es el del sistema", discos)
    preferido = os.environ.get("OCTOPUS_PRUEBA_DISCO", "")
    otro = next((d for d in discos if preferido and d["ruta"].rstrip("/\\") == preferido.rstrip("/\\")), None) \
        or next((d for d in discos if not d["sistema"]), None)
    if not otro:
        print("(este ordenador no tiene otro disco: no se prueba pasar las copias)")
        return
    r = post("/casa/disco", {"disco": otro["ruta"]}, "/casa")
    fase = ""
    for _ in range(60):
        try:
            fase = (get("/casa/estado").json().get("mover") or {}).get("fase")
        except Exception:
            fase = ""   # el panel se está reiniciando
        if fase in ("hecho", "error"):
            break
        time.sleep(3)
    chk(fase == "hecho" and (Path(otro["ruta"]) / "OCTOPUS-copias" / "octopus-backups" / "config").is_file(),
        f"las copias pasan al otro disco ({otro['ruta']})", fase)
    for _ in range(60):   # el almacén se reinicia apuntando al disco nuevo
        try:
            if get("/healthz").status_code == 200:
                break
        except Exception:
            pass
        time.sleep(3)
    time.sleep(10)
    r2 = pedir("POST", "/webhook/backup", {}, 1200)
    chk(r2.get("status") == "success", "después de cambiar de disco, las copias siguen", r2)
    snaps = pedir("GET", "/snapshots", seg=120)
    chk(snaps.get("count", 0) >= 2, "en el disco nuevo están las copias de antes y la nueva", snaps.get("count"))


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] in ("nativo", "windows"):
        nativo()
    else:
        unidad()
    print("FALLOS:", FALLOS or "ninguno")
    sys.exit(1 if FALLOS else 0)

#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 José Murillo Rajo · OCTOPUS Zero-Touch (ver LICENSE y NOTICE)
"""Prueba de «dónde están tus copias, cuánto cuesta y cuánto tarda recuperarlas»:
  - el país (y si es UE) sale bien para cada proveedor, y nunca enseña usuarios ni contraseñas de la dirección;
  - las cuentas de lo que cobra cada nube por sacar datos;
  - la prueba de recuperación de verdad (con restic) mide lo que ocupa el equipo y la velocidad;
  - el panel lo enseña en la ficha del equipo y en Inicio cuando la función está encendida.
Necesita restic en el PATH (en la CI lo pone tests/ci/herramientas.sh)."""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "lib"))
import ubicacion as u  # noqa: E402

F = []


def chk(c, n, x=""):
    print(("PASS " if c else "FAIL ") + n, "" if c else x, flush=True)
    if not c:
        F.append(n)


GB = 1024 ** 3

# 1) dónde está cada uno
casos = [
    ("s3:https://s3.eu-south-2.amazonaws.com/b", "España", True),
    ("s3:https://s3.us-east-1.amazonaws.com/b", "Estados Unidos", False),
    ("s3:https://s3.eu-west-2.amazonaws.com/b", "Reino Unido", False),
    ("s3:https://s3.eu-central-003.backblazeb2.com/b", "Países Bajos", True),
    ("s3:https://cuenta.eu.r2.cloudflarestorage.com/b", "Unión Europea", True),
    ("s3:https://s3.eu-central-1.wasabisys.com/b", "Países Bajos", True),
    ("s3:https://ns.compat.objectstorage.eu-madrid-1.oraclecloud.com/b", "España", True),
    ("s3:https://fra1.digitaloceanspaces.com/b", "Alemania", True),
    ("s3:https://hel1.your-objectstorage.com/b", "Finlandia", True),
    ("sftp:u123@u123.your-storagebox.de:/copias", "Alemania", True),
]
for repo, pais, ue in casos:
    i = u.donde(repo)
    chk(pais in i["lugar"] and i["ue"] is ue, f"{repo.split('//')[-1][:40]} → {pais}", i)
for repo in ("rest:https://192.168.1.20:8000/copias", "rest:https://nas:8000/c", "D:\\Copias", "\\\\NAS\\copias",
             "/mnt/disco", "octopus"):
    chk(u.donde(repo)["en_red"], f"{repo} → en tu red")
i = u.donde("s3:https://s3.amazonaws.com/b")
chk(i["ue"] is None and "región" in i["lugar"], "Amazon sin región: no se inventa el país", i)
i = u.donde("rest:https://pepe:MiClaveSecreta@copias.ejemplo.com:8000/x")
chk("MiClaveSecreta" not in str(i) and "pepe" not in str(i), "nunca enseña usuario ni contraseña de la dirección", i)
chk("fuera de la UE" in u.texto_lugar(u.donde("s3:https://s3.us-east-1.amazonaws.com/b")), "dice «fuera de la UE»")

# 2) lo que cuesta sacar los datos
def coste(repo, gb, guardado=None):
    return u.coste_recuperar(u.donde(repo), gb * GB, (guardado or gb) * GB)


c = coste("s3:https://s3.eu-west-1.amazonaws.com/b", 300)
chk(abs(c["dolares"] - 18) < 0.01 and "0,09" in c["texto"], "Amazon: 300 GB → unos 18 $ (100 GB gratis)", c)
chk(coste("s3:https://s3.eu-west-1.amazonaws.com/b", 80)["gratis"], "Amazon: menos de 100 GB → gratis")
chk(coste("s3:https://c.r2.cloudflarestorage.com/b", 5000)["dolares"] == 0, "Cloudflare R2: nunca cobra")
chk(coste("s3:https://s3.eu-central-003.backblazeb2.com/b", 300)["gratis"], "Backblaze: hasta 3 veces lo guardado, gratis")
c = coste("s3:https://s3.eu-central-003.backblazeb2.com/b", 400, 100)
chk(abs(c["dolares"] - 1.0) < 0.01, "Backblaze: lo que pasa de 3 veces, a 0,01 $/GB", c)
chk(coste("s3:https://s3.eu-central-1.wasabisys.com/b", 300)["gratis"], "Wasabi: sacar lo guardado, gratis")
chk(coste("rest:https://192.168.1.20:8000/c", 900)["dolares"] == 0, "en tu red: sin coste")
c = coste("rest:https://copias.ejemplo.com/x", 300)
chk(c["dolares"] is None and "tarifa" in c["texto"], "proveedor desconocido: no se inventa el precio", c)

# 3) tiempos en palabras
chk(u.tiempo(1500) == "unos 25 minutos" and u.tiempo(3600) == "una hora" and u.tiempo(30) == "menos de 2 minutos",
    "tiempos fáciles de leer", [u.tiempo(1500), u.tiempo(3600), u.tiempo(30)])
chk(u.estimar_recuperacion({"ok": True, "bytes_total": 40 * GB, "velocidad": 80 * 1024 ** 2}).startswith("unos 9 minutos"),
    "40 GB a 80 MB/s → unos 9 minutos")
chk(u.estimar_recuperacion({"ok": False, "bytes_total": 1, "velocidad": 1}) == "", "si la prueba falló, no se estima")

# 4) la prueba de recuperación de verdad mide tamaño y velocidad
tmp = Path(tempfile.mkdtemp())
os.environ.update(OCTOPUS_BOVEDA_DIR=str(tmp / "boveda"), RESTIC_CACHE_DIR=str(tmp / "cache"))
import mantenimiento as m  # noqa: E402

m.PRUEBAS_FILE = tmp / "pruebas.json"
restic = m.restic_bin()
if not shutil.which(restic) and not Path(restic).is_file():
    chk(False, "restic no está instalado (en la CI lo pone tests/ci/herramientas.sh)")
else:
    repo = tmp / "boveda" / "octopus-backups"
    env = {"RESTIC_REPOSITORY": "rest:https://x/octopus-backups", "RESTIC_PASSWORD": "clave-de-prueba-123"}
    e = m.restic_env(str(repo), env["RESTIC_PASSWORD"])
    datos = tmp / "datos"
    datos.mkdir()
    for n in range(6):
        (datos / f"doc{n}.bin").write_bytes(os.urandom(3 * 1024 * 1024))
    (datos / "nota.txt").write_text("hola " * 1000)
    subprocess.run([restic, "init"], env=e, check=True, capture_output=True)
    subprocess.run([restic, "backup", "--host", "PC-PRUEBA", str(datos)], env=e, check=True, capture_output=True)
    r = m.probar_equipo(env, "PC-PRUEBA")
    chk(r["ok"], "la prueba de recuperación sale bien", r)
    chk(r.get("bytes_total", 0) >= 18 * 1024 ** 2, "mide lo que ocupa el equipo entero", r.get("bytes_total"))
    chk(r.get("velocidad", 0) > 0, "mide la velocidad al recuperar", r.get("velocidad"))
    chk(r["total"] >= 5, "recupera suficientes archivos para medir bien", r["total"])
    chk(u.estimar_recuperacion(m.leer_pruebas().get("pc-prueba")) != "", "queda guardado y se puede estimar el tiempo")

# 5) el panel lo enseña (función encendida) y no lo enseña (apagada)
os.environ.update(DB_PATH=str(tmp / "p.db"), OCTOPUS_DATA=str(tmp / "data"), ADMIN_PASSWORD="ClaveInicialDePrueba-123",
                  PANEL_HTTPS="0", OCTOPUS_AUTOARREGLO="no", OCTOPUS_MONITOR_SERVIDOR="no")
import admin_panel as ap  # noqa: E402

ap._aa.ESTADO_FILE = tmp / "autoarreglos.json"
with ap.get_db_connection() as cx:
    cx.execute("INSERT INTO systems (hostname, ip_address, os_family, status, notes) VALUES ('PC-PRUEBA', '10.0.0.5', "
               "'linux', 'online', ?)", ('{"destino": {"tipo": "s3", "modo": "ademas", "donde": '
                                         '"https://s3.us-east-1.amazonaws.com/copias"}}',))
    cx.commit()
    fila = cx.execute("SELECT * FROM systems WHERE hostname='PC-PRUEBA'").fetchone()
prueba = {"ok": True, "bytes_total": 250 * GB, "velocidad": 100 * 1024 ** 2}
ap.config_manager.set_config("donde_y_coste", True)
with ap.app.test_request_context():
    ub = ap._ubicacion_equipo(fila, prueba)
nombres = [x["nombre"] for x in (ub or {}).get("sitios", [])]
chk(nombres == ["Servidor OCTOPUS", "Su destino propio"], "la ficha enseña el servidor y su destino propio", ub)
destino = (ub or {}).get("sitios", [{}, {}])[-1]
chk(destino.get("ue") is False and "unos 14 $" in destino.get("coste", ""), "destino en EE. UU.: fuera de la UE y unos 14 $",
    destino)
chk("minutos" in (ub or {}).get("tiempo", ""), "dice cuánto tardaría recuperarlo entero", ub)
# la página de verdad: ficha del equipo (con la última prueba guardada) e Inicio, sin errores
import re  # noqa: E402

ap.app.config.update(TESTING=True)
cl = ap.app.test_client()


def tok(h):
    x = re.search(r'name="csrf_token" value="([^"]+)"', h)
    return x.group(1) if x else ""


# un servidor que ya tiene equipos queda en «empresa» y, desde 3.1.9, pasar a «casa» no se salta el móvil
# obligatorio: aquí se elige casa antes de entrar, como haría la instalación
ap._casa.aplicar_preset("casa", ap.config_manager)
cl.post("/login", data={"csrf_token": tok(cl.get("/login").get_data(as_text=True)), "username": "admin",
                        "password": "ClaveInicialDePrueba-123"})
nueva = "OtraClaveSegura-2026!"
cl.post("/cuenta/contrasena", data={"csrf_token": tok(cl.get("/cuenta/contrasena").get_data(as_text=True)),
                                    "actual": "ClaveInicialDePrueba-123", "nueva": nueva, "repetir": nueva})
ap.config_manager.set_config("donde_y_coste", True)
m._guardar_prueba("PC-PRUEBA", {"ok": True, "fecha": "2026-12-12T10:00:00+01:00", "detalle": "bien", **prueba})
h = cl.get(f"/equipos/{fila['id']}").get_data(as_text=True)
chk("Dónde están sus copias" in h and "Fuera de la UE" in h and "Recuperarlo entero" in h,
    "la ficha del equipo lo enseña", h[:300] if "Traceback" in h else "")
chk(cl.get("/inicio").status_code == 200, "Inicio se abre bien")
viejo_env = m.leer_env
m.leer_env = lambda: {**viejo_env(), "OFFSITE_RESTIC_REPOSITORY": "s3:https://s3.eu-central-003.backblazeb2.com/copias",
                      "RESTIC_REPOSITORY": "rest:https://x/octopus-backups"}
sem = ap._semaforo_321([])
chk((sem.get("externo") or {}).get("ue") is True and "Países Bajos" in sem["externo"]["lugar"]
    and "sin coste" in sem["externo"]["coste"], "Inicio: el almacén externo dice dónde está y lo que cuesta", sem.get("externo"))
h = cl.get("/inicio").get_data(as_text=True)
chk(cl.get("/inicio").status_code == 200, "Inicio se abre bien con almacén externo")
m.leer_env = viejo_env


def avisos_de(cod):
    with ap.app.test_request_context():
        return [a for a in ap._avisos(ap._equipos_con_estado()) if a["codigo"] == cod]


# 6) OCT-UE-01: copias fuera de la UE; «Lo sé, déjalo así» lo calla, pero un sitio nuevo vuelve a avisar
ue = avisos_de("OCT-UE-01")
chk(len(ue) == 1 and "Destino de PC-PRUEBA: Estados Unidos" in str(ue[0]), "avisa de copias fuera de la UE", ue)
chk(ue and ue[0].get("accion") == "aceptar_fuera_ue" and ap._aa.riesgo("aceptar_fuera_ue")
    and not ap._aa.es_automatica("aceptar_fuera_ue"), "«Lo sé, déjalo así» pide permiso y nunca va solo")
with ap.app.test_request_context():
    msg, cat = ap._ejecutar_arreglo("OCT-UE-01", "aceptar_fuera_ue", None, 1, "admin")
chk(cat == "success" and not avisos_de("OCT-UE-01"), "al aceptarlo, deja de avisar", msg)
m.leer_env = lambda: {**viejo_env(), "OFFSITE_RESTIC_REPOSITORY": "s3:https://s3.us-west-2.amazonaws.com/c"}
chk(len(avisos_de("OCT-UE-01")) == 1, "un sitio nuevo fuera de la UE vuelve a avisar")
m.leer_env = lambda: {**viejo_env(), "OFFSITE_RESTIC_REPOSITORY": "s3:https://s3.eu-south-2.amazonaws.com/c"}
chk(not avisos_de("OCT-UE-01"), "un almacén externo en España no avisa")
m.leer_env = viejo_env

# 7) OCT-EQ-07: la prueba salió bien pero no se pudo medir → aviso con botón «Repetir la prueba» (sin riesgo)
m._guardar_prueba("PC-PRUEBA", {"ok": True, "fecha": "2026-12-12T10:00:00+01:00", "detalle": "bien",
                                "medida_error": "Fatal: unable to create lock in backend: repository is already locked"})
eq7 = avisos_de("OCT-EQ-07")
chk(len(eq7) == 1 and (eq7[0].get("tu_caso") or {}).get("causa"), "avisa si no se pudo medir, con la causa de su caso", eq7)
chk(ap._aa.es_automatica("repetir_prueba") and not ap._aa.riesgo("repetir_prueba"), "repetir la prueba va solo y sin riesgo")
if shutil.which(restic) or Path(restic).is_file():
    os.environ["RESTIC_REPOSITORY"] = "rest:https://x/octopus-backups"
    os.environ["RESTIC_PASSWORD"] = "clave-de-prueba-123"
    m.leer_env = lambda: {**viejo_env(), "RESTIC_REPOSITORY": "rest:https://x/octopus-backups",
                          "RESTIC_PASSWORD": "clave-de-prueba-123"}
    fin = []
    with ap.app.test_request_context():
        msg, cat = ap._ejecutar_arreglo("OCT-EQ-07", "repetir_prueba", fila, 1, "admin",
                                        al_terminar=lambda ok, d: fin.append((ok, d)))
    import time  # noqa: E402
    for _ in range(120):
        if fin:
            break
        time.sleep(0.5)
    chk(fin and fin[0][0], "«Repetir la prueba» mide bien", fin or msg)
    chk(not avisos_de("OCT-EQ-07"), "y el aviso desaparece solo")
    m.leer_env = viejo_env
ap.config_manager.set_config("donde_y_coste", False)
with ap.app.test_request_context():
    chk(ap._ubicacion_equipo(fila, prueba) is None, "con la función apagada no se enseña nada")

print("\nFALLOS:", F if F else "ninguno")
sys.exit(1 if F else 0)

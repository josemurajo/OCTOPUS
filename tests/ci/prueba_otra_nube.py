#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 José Murillo Rajo · OCTOPUS Zero-Touch (ver LICENSE y NOTICE)
"""Prueba del asistente «Levantar un equipo en otra nube o VPS»: dar de alta la máquina nueva (con su túnel si se usa
y las mismas carpetas), comprobar los datos antes de crear nada, y llevar a «traer los datos» cuando se conecta."""
import json
import os
import re
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
TMP = Path(tempfile.mkdtemp())
os.environ.update(OCTOPUS_TUNEL_DIR=str(TMP / "tunel"), DB_PATH=str(TMP / "p.db"), OCTOPUS_DATA=str(TMP / "data"),
                  ADMIN_PASSWORD="ClaveInicialDePrueba-123", PANEL_HTTPS="0", OCTOPUS_AUTOARREGLO="no",
                  OCTOPUS_MONITOR_SERVIDOR="no", OCTOPUS_BOVEDA_DIR=str(TMP / "b"))
sys.path.insert(0, str(RAIZ / "lib"))
import admin_panel as ap  # noqa: E402
import tunel  # noqa: E402

F = []


def chk(c, n, x=""):
    print(("PASS " if c else "FAIL ") + n, "" if c else x, flush=True)
    if not c:
        F.append(n)


ap._aa.ESTADO_FILE = TMP / "autoarreglos.json"
ap.app.config.update(TESTING=True)
with ap.get_db_connection() as cx:
    cx.execute("INSERT INTO systems (hostname, ip_address, os_family, status, notes) VALUES ('web-aws', '', 'linux', "
               "'offline', ?)", (json.dumps({"rutas": ["/srv/web", "/etc/nginx"], "cliente": "Tienda"}),))
    cx.commit()
    viejo = cx.execute("SELECT id FROM systems WHERE hostname='web-aws'").fetchone()[0]
cl = ap.app.test_client()


def tok(h):
    x = re.search(r'name="csrf_token" value="([^"]+)"', h)
    return x.group(1) if x else ""


ap._casa.aplicar_preset("casa", ap.config_manager)   # (con equipos ya dados de alta, «casa» se elige antes de entrar)
cl.post("/login", data={"csrf_token": tok(cl.get("/login").get_data(as_text=True)), "username": "admin",
                        "password": "ClaveInicialDePrueba-123"})
nueva = "OtraClaveSegura-2026!"
cl.post("/cuenta/contrasena", data={"csrf_token": tok(cl.get("/cuenta/contrasena").get_data(as_text=True)),
                                    "actual": "ClaveInicialDePrueba-123", "nueva": nueva, "repetir": nueva})

chk(cl.get(f"/equipos/{viejo}/otra-nube").status_code == 404, "con la función apagada no existe")
chk("Levantar en otra nube" not in cl.get(f"/equipos/{viejo}").get_data(as_text=True), "ni sale el botón en la ficha")
ap.config_manager.set_config("otra_nube", True)
ap.config_manager.set_config("tunel_nube", True)
con_tunel = ap._fun.activa("tunel_nube")   # en servidores Windows/Mac el túnel no está disponible
if con_tunel:
    tunel.alta("web-aws", "nube", "84.20.30.40")
h = cl.get(f"/equipos/{viejo}").get_data(as_text=True)
chk("Levantar en otra nube" in h, "con la función encendida sale el botón en la ficha")
h = cl.get(f"/equipos/{viejo}/otra-nube").get_data(as_text=True)
chk("1 · Crea una máquina nueva" in h and "web-aws-nueva" in h, "el asistente sale con el nombre propuesto")


def alta(**datos):
    return cl.post(f"/equipos/{viejo}/otra-nube", data={"csrf_token": tok(h), **datos},
                   follow_redirects=True).get_data(as_text=True)


def cuantos():
    with ap.get_db_connection() as cx:
        return cx.execute("SELECT COUNT(*) FROM systems").fetchone()[0]


r = alta(hostname="nombre con espacios")
chk("sin espacios" in r and cuantos() == 1, "nombre mal: lo explica y no crea nada")
r = alta(hostname="web-aws")
chk("Ya hay un equipo" in r and cuantos() == 1, "nombre repetido: no")
if con_tunel:
    r = alta(hostname="web-hetzner", modo="nube", direccion="10.0.0.5")
    chk("dirección pública" in r and cuantos() == 1, "túnel con IP privada: lo explica antes de crear nada")
    r = alta(hostname="web-hetzner", modo="nube", direccion="95.216.1.2")
else:
    r = alta(hostname="web-hetzner")
chk("dada de alta" in r and cuantos() == 2, "da de alta la máquina nueva")
with ap.get_db_connection() as cx:
    fila = cx.execute("SELECT * FROM systems WHERE hostname='web-hetzner'").fetchone()
    notas_v = json.loads(cx.execute("SELECT notes FROM systems WHERE id=?", (viejo,)).fetchone()[0])
notas_n = json.loads(fila["notes"])
chk(notas_n["rutas"] == ["/srv/web", "/etc/nginx"] and notas_n["cliente"] == "Tienda" and fila["os_family"] == "linux",
    "con las mismas carpetas, cliente y sistema que la vieja", notas_n)
chk(notas_v.get("nube_nueva") == fila["id"], "la vieja recuerda cuál es su máquina nueva")
if con_tunel:
    f = tunel.ficha("web-hetzner")
    chk(f and f["modo"] == "nube" and f["direccion"] == "95.216.1.2" and f["ip"] != tunel.ficha("web-aws")["ip"],
        "la nueva lleva su propio túnel", f)
h = cl.get(f"/equipos/{viejo}/otra-nube").get_data(as_text=True)
chk("Hecho: web-hetzner" in h and "Esperando a que se conecte" in h, "paso 2 hecho; paso 3 esperando")
chk("Traer los datos a" not in h, "no deja traer datos hasta que se conecta")

# cuando la nueva se conecta, el paso 4 lleva a «traer los datos» ya elegida
real = ap.agentes.estado_equipo
ap.agentes.estado_equipo = lambda row: {**real(row), "online": row["hostname"] == "web-hetzner"}
h = cl.get(f"/equipos/{viejo}/otra-nube").get_data(as_text=True)
chk("Conectada" in h and f"nuevo={fila['id']}" in h, "conectada: el paso 4 lleva a traer los datos", h[-600:])
p = cl.get(f"/equipos/{viejo}/pasar?nuevo={fila['id']}")
chk(p.status_code == 200 and "web-hetzner" in p.get_data(as_text=True), "y «traer los datos» se abre con la nueva elegida")
ap.agentes.estado_equipo = real

print("\nFALLOS:", F if F else "ninguno")
sys.exit(1 if F else 0)

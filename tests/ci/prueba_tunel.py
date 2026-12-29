#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 José Murillo Rajo · OCTOPUS Zero-Touch (ver LICENSE y NOTICE)
"""Prueba de «Equipos en la nube» (túnel WireGuard), sin red de verdad (la de verdad: prueba_tunel_real.sh):
  - claves de WireGuard válidas; cada equipo su dirección; configuraciones correctas en las dos formas;
  - la clave privada del servidor nunca va en el instalador de un equipo;
  - el instalador del equipo lleva octopus.conf y habla con 10.8.0.1;
  - el panel: preparar, quitar, estado y aviso OCT-TUN-01 si el servidor no lo activa."""
import io
import json
import os
import re
import sys
import tempfile
import time
import zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
TMP = Path(tempfile.mkdtemp())
os.environ.update(OCTOPUS_TUNEL_DIR=str(TMP / "tunel"), DB_PATH=str(TMP / "p.db"), OCTOPUS_DATA=str(TMP / "data"),
                  ADMIN_PASSWORD="ClaveInicialDePrueba-123", PANEL_HTTPS="0", OCTOPUS_AUTOARREGLO="no",
                  OCTOPUS_MONITOR_SERVIDOR="no", OCTOPUS_BOVEDA_DIR=str(TMP / "b"), OCTOPUS_ANSIBLE_DIR=str(TMP / "ansible"))
sys.path.insert(0, str(RAIZ / "lib"))
import tunel as t  # noqa: E402

F = []


def chk(c, n, x=""):
    print(("PASS " if c else "FAIL ") + n, "" if c else x, flush=True)
    if not c:
        F.append(n)


# 1) claves
priv, pub = t.claves()
chk(len(__import__("base64").b64decode(priv)) == 32 and t.publica_de(priv) == pub, "claves de WireGuard válidas")

# 2) validaciones
for mal in ("", "192.168.1.5", "10.0.0.1", "127.0.0.1", "nada", "84.1.2.3:51820"):
    chk(not t.direccion_valida(mal), f"rechaza la dirección «{mal}»")
for bien in ("84.12.34.56", "oficina.midominio.com"):
    chk(t.direccion_valida(bien), f"acepta «{bien}»")
try:
    t.alta("VM-1", "oficina")
    chk(False, "sin dirección de la oficina no deja la forma «oficina»")
except ValueError as e:
    chk("oficina" in str(e), "sin dirección de la oficina no deja la forma «oficina»")
try:
    t.alta("VM-1", "nube", "192.168.1.9")
    chk(False, "forma «nube» con IP privada: no")
except ValueError:
    chk(True, "forma «nube» con IP privada: no")

# 3) alta en las dos formas
a = t.alta("VM-Nube", "nube", "203.0.113.10".replace("203.0.113", "84.20.30"))
t.poner_oficina("84.12.34.56")
b = t.alta("VM-Oficina", "oficina")
chk(a["ip"] == "10.8.0.2" and b["ip"] == "10.8.0.3", "cada equipo su dirección (10.8.0.2, 10.8.0.3)", (a["ip"], b["ip"]))
chk(t.alta("VM-Nube", "nube", "84.20.30.11")["ip"] == "10.8.0.2", "rehacerlo mantiene su dirección")
srv = t.conf_servidor()
chk("Address = 10.8.0.1/24" in srv and "ListenPort = 51820" in srv, "servidor: 10.8.0.1 y escucha (hay uno «oficina»)")
chk("Endpoint = 84.20.30.11:51820" in srv and "PersistentKeepalive = 25" in srv, "servidor: llama a la máquina «nube»")
chk(srv.count("[Peer]") == 2, "servidor: dos equipos")
ca, cb = t.conf_equipo("VM-Nube"), t.conf_equipo("vm-oficina")
datos = t.leer()
chk("ListenPort = 51820" in ca and "Endpoint" not in ca, "equipo «nube»: escucha y no llama")
chk("Endpoint = 84.12.34.56:51820" in cb and "ListenPort" not in cb, "equipo «oficina»: llama a la oficina")
chk(datos["servidor"]["privada"] not in ca + cb, "la clave privada del servidor nunca va al equipo")
chk(datos["equipos"]["vm-nube"]["privada"] not in srv, "ni la del equipo en el servidor")
chk((TMP / "tunel" / "pedido").read_text() == t.huella(srv), "deja la petición para el temporizador")
if os.name != "nt":   # en Windows los permisos son de otra forma
    chk(oct(os.stat(TMP / "tunel" / "tunel.json").st_mode)[-3:] == "600", "el archivo de claves solo lo lee el servidor")

# 4) estado: falta aplicar → aplicado → error
e = t.estado()
chk(e["falta_aplicar"] and not e["error"], "recién preparado: falta que el servidor lo active")
(TMP / "tunel" / "aplicado.json").write_text(json.dumps({"huella": t.huella(srv), "ok": True, "detalle": "activo"}))
chk(not t.estado()["falta_aplicar"], "cuando el servidor lo activa, ya no falta")
t.alta("VM-Tres", "nube", "84.20.30.12")
chk(t.estado()["falta_aplicar"], "un equipo nuevo vuelve a pedir que se active")
(TMP / "tunel" / "aplicado.json").write_text(json.dumps({"huella": t.huella(t.conf_servidor()), "ok": False,
                                                          "detalle": "no se ha podido instalar WireGuard"}))
chk("WireGuard" in t.estado()["error"], "si el servidor falla, se sabe por qué")

# 5) config del agente por el túnel
cfg = {"servidor": "192.168.10.10", "panel_url": "https://192.168.10.10:8080",
       "restic_repository": "rest:https://octopus:clave@192.168.10.10:8000/octopus-backups", "otro": "192.168.10.100"}
n = t.config_agente_tunel(cfg)
chk(n["servidor"] == "10.8.0.1" and n["panel_url"] == "https://10.8.0.1:8080"
    and n["restic_repository"] == "rest:https://octopus:clave@10.8.0.1:8000/octopus-backups"
    and n["otro"] == "192.168.10.100", "el agente habla con 10.8.0.1 (sin tocar otras direcciones)", n)

# 6) baja
chk(t.baja("VM-Tres") and not t.ficha("VM-Tres"), "quitar un equipo del túnel")
t.baja("VM-Nube")
t.baja("VM-Oficina")
chk(t.conf_servidor() == "" and (TMP / "tunel" / "pedido").read_text() == "quitar", "sin equipos: pide quitar el túnel")

# 7) panel
(TMP / "ansible").mkdir()
(TMP / "ansible" / "config.json").write_text(json.dumps(cfg))
import admin_panel as ap  # noqa: E402
import alta_equipos  # noqa: E402

ap._aa.ESTADO_FILE = TMP / "autoarreglos.json"
ap.app.config.update(TESTING=True)
with ap.get_db_connection() as cx:
    cx.execute("INSERT INTO systems (hostname, ip_address, os_family, status, notes) VALUES ('VM-AWS', '', 'linux', 'offline', '{}')")
    cx.commit()
    sid = cx.execute("SELECT id FROM systems WHERE hostname='VM-AWS'").fetchone()[0]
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

h = cl.get(f"/equipos/{sid}/instalar").get_data(as_text=True)
chk("¿Este equipo está en la nube?" not in h, "con la función apagada no sale nada")
ap.config_manager.set_config("tunel_nube", True)
import platform  # noqa: E402

if platform.system() in ("Windows", "Darwin"):
    # en un servidor Windows o Mac no hay temporizador que active el túnel: la función dice por qué y no sale
    ok, motivo = ap._fun.disponible("tunel_nube")
    h = cl.get(f"/equipos/{sid}/instalar").get_data(as_text=True)
    chk(not ok and "WireGuard" in motivo and "¿Este equipo está en la nube?" not in h,
        "servidor Windows/Mac: la función no está disponible y dice por qué", (ok, motivo))
    print("\nFALLOS:", F if F else "ninguno")
    sys.exit(1 if F else 0)
h = cl.get(f"/equipos/{sid}/instalar").get_data(as_text=True)
chk("¿Este equipo está en la nube?" in h, "con la función encendida sale la tarjeta")
r = cl.post(f"/equipos/{sid}/nube", data={"csrf_token": tok(h), "modo": "nube", "direccion": "84.20.30.40"},
            follow_redirects=True).get_data(as_text=True)
chk("ya lleva su túnel" in r and t.ficha("VM-AWS"), "preparar el túnel desde el panel")
chk("Activándose" in r, "dice que se está activando")
z = zipfile.ZipFile(io.BytesIO(alta_equipos.paquete("VM-AWS", "linux", ["/home"], "tok")))
cfg_z = json.loads(z.read("config.json"))
chk("octopus.conf" in z.namelist() and cfg_z["servidor"] == "10.8.0.1" and cfg_z["tunel"] is True,
    "el instalador lleva octopus.conf y habla con 10.8.0.1")
chk("UDP 51820" in z.read("LEEME.txt").decode(), "y el LEEME dice qué puerta abrir")
zw = zipfile.ZipFile(io.BytesIO(alta_equipos.paquete("VM-AWS", "windows", ["C:\\Users"], "tok")))
chk("WireGuard" in zw.read("LEEME.txt").decode() and "octopus.conf" in zw.namelist(), "en Windows explica cómo importarlo")

# aviso: no salta enseguida, sí si pasan 15 min o si hay error
def avisos_tun():
    with ap.app.test_request_context():
        return [a for a in ap._avisos(ap._equipos_con_estado()) if a["codigo"] == "OCT-TUN-01"]


chk(not avisos_tun(), "recién preparado no avisa (el servidor tarda unos minutos)")
viejo = time.time() - 20 * 60
os.utime(TMP / "tunel" / "pedido", (viejo, viejo))
chk(len(avisos_tun()) == 1, "si en 15 minutos no se ha activado, aviso OCT-TUN-01")
(TMP / "tunel" / "aplicado.json").write_text(json.dumps({"huella": t.huella(t.conf_servidor()), "ok": True, "detalle": "x"}))
chk(not avisos_tun(), "cuando el servidor lo activa, el aviso se quita")
h = cl.get(f"/equipos/{sid}/instalar").get_data(as_text=True)
chk("Activo en el servidor" in h, "y la tarjeta dice que está activo")
r = cl.post(f"/equipos/{sid}/nube", data={"csrf_token": tok(h), "quitar": "1"}, follow_redirects=True)
chk(not t.ficha("VM-AWS") and "octopus.conf" not in zipfile.ZipFile(io.BytesIO(
    alta_equipos.paquete("VM-AWS", "linux", ["/home"], "tok"))).namelist(), "quitar el túnel: el instalador vuelve a ser normal")
r = cl.post(f"/equipos/{sid}/nube", data={"csrf_token": tok(h), "modo": "oficina", "oficina": "192.168.1.1"},
            follow_redirects=True).get_data(as_text=True)
chk("dirección pública de la oficina" in r and not t.ficha("VM-AWS"), "dirección de la oficina mal: lo explica y no hace nada")

print("\nFALLOS:", F if F else "ninguno")
sys.exit(1 if F else 0)

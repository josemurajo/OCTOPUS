#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 José Murillo Rajo · OCTOPUS Zero-Touch (ver LICENSE y NOTICE)
"""Que el panel no se cuelgue con el disco lento (visto el 30/12/2026: 25 minutos sin contestar y «database is
locked» mientras un equipo subía 37 GB a la cuarentena). Revisión 8 de Antigravity.

- la base de datos en WAL con synchronous=NORMAL (cada «commit» ya no espera al disco);
- las preguntas de los agentes cada 2 s ya no escriben en la base si no hay órdenes;
- muchos hilos a la vez (latidos, órdenes, incidentes) sin «database is locked»;
- el saludo TLS del panel con tiempo corto (no deja el panel entero esperando 5 minutos).
"""
import sqlite3
import sys
import tempfile
import threading
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "lib"))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass

FALLOS = []


def chk(cond, nombre, detalle=""):
    print(("PASS " if cond else "FAIL ") + nombre + ("" if cond else f"  ->  {detalle}"))
    if not cond:
        FALLOS.append(nombre)


import incidentes  # noqa: E402
import ordenes  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="oct_bloqueo_"))
dbf = str(tmp / "panel.db")
with sqlite3.connect(dbf) as c:
    c.executescript("""
        CREATE TABLE systems (id INTEGER PRIMARY KEY, hostname TEXT, ip_address TEXT, os_family TEXT, status TEXT,
                              last_seen TEXT, notes TEXT, agent_info TEXT);
        INSERT INTO systems (id, hostname) VALUES (1, 'PC-1');
    """)
ordenes.init(dbf)
incidentes.init(dbf)

# 1. WAL y synchronous=NORMAL en las conexiones del panel
c = ordenes._db()
chk(c.execute("PRAGMA journal_mode").fetchone()[0] == "wal" and c.execute("PRAGMA synchronous").fetchone()[0] == 1,
    "base de datos en WAL y sin esperar al disco en cada commit (órdenes)")
c.close()
c = incidentes._db()
chk(c.execute("PRAGMA synchronous").fetchone()[0] == 1, "lo mismo en las conexiones de incidentes")
c.close()

# 2. Sin órdenes, preguntar no escribe nada
ordenes.pendientes("PC-1")            # (la primera vez limpia)
c = sqlite3.connect(dbf)
v0 = c.execute("PRAGMA data_version").fetchone()[0]
c2 = sqlite3.connect(dbf)
for _ in range(10):
    ordenes.pendientes("PC-1")
v1 = c.execute("PRAGMA data_version").fetchone()[0]
chk(v0 == v1, "un agente preguntando cada 2 s sin órdenes no escribe en la base", (v0, v1))
c.close()
c2.close()

# y con una orden, se entrega una sola vez
oid = ordenes.encolar("PC-1", "POST", "/webhook/prueba", {"a": 1}, timeout=60)
r1 = ordenes.pendientes("PC-1")
r2 = ordenes.pendientes("PC-1")
chk(len(r1) == 1 and r1[0]["id"] == oid and r2 == [], "una orden se entrega una vez y no se repite", (r1, r2))

# 3. Muchos hilos a la vez: ningún «database is locked»
errores = []


def hilo(n):
    try:
        for i in range(40):
            ordenes.pendientes("PC-1")
            if i % 3 == 0:
                ordenes._ultimo_visto.clear()
                ordenes.latido({"id": 1, "hostname": "PC-1"}, "10.0.0.1", "3.1.10")
            if i % 7 == 0:
                ordenes.encolar("PC-1", "POST", "/webhook/x", {"n": n, "i": i}, timeout=60)
            if i % 5 == 0:
                c = incidentes._db()
                c.execute("SELECT COUNT(*) FROM incidents").fetchone()
                c.close()
    except Exception as exc:          # noqa: BLE001
        errores.append(repr(exc))


t0 = time.time()
hilos = [threading.Thread(target=hilo, args=(n,)) for n in range(24)]
for t in hilos:
    t.start()
for t in hilos:
    t.join()
chk(not errores, f"24 hilos a la vez sin «database is locked» ({time.time() - t0:.1f} s)", errores[:3])

# 4. El saludo TLS del panel no puede dejarlo todo esperando minutos
src = (RAIZ / "lib" / "panel_cheroot.py").read_text(encoding="utf-8")
chk("timeout=300" not in src and "class _SSLCorto" in src and "settimeout(10)" in src,
    "el saludo TLS del panel tiene un tiempo corto (antes 5 minutos)")
# y la ficha del equipo no fuerza a leer las copias en cada recarga automática
panel = (RAIZ / "lib" / "admin_panel.py").read_text(encoding="utf-8")
chk("request.args.get('auto') != '1'" in panel, "las recargas solas de la ficha del equipo no fuerzan leer las copias")

print("FALLOS:", FALLOS or "ninguno")
sys.exit(1 if FALLOS else 0)

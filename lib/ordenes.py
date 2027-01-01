# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 José Murillo Rajo · OCTOPUS Zero-Touch (ver LICENSE y NOTICE)
"""
OCTOPUS Zero-Touch - Cola de ordenes para los agentes.

El servidor nunca entra en los equipos: cada agente pregunta cada pocos segundos por HTTPS
"¿hay algo para mi?", ejecuta lo que haya y devuelve el resultado. Asi funciona con cualquier IP,
detras de cualquier router y sin abrir puertos en los equipos.

La cola vive en la base de datos del panel, de modo que la pueden usar el panel, la respuesta
a incidentes, el mantenimiento y las herramientas de consola a la vez.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import threading
import time
import uuid

DB_FILE = os.environ.get("DB_PATH", "")
SEGUNDOS_EN_LINEA = int(os.environ.get("OCTOPUS_SEGUNDOS_EN_LINEA", "45"))  # sin preguntar en este tiempo = desconectado
INTERVALO_AGENTE = float(os.environ.get("OCTOPUS_INTERVALO_AGENTE", "2"))   # cada cuanto pregunta un agente
_ultimo_visto: dict[str, float] = {}
_lock = threading.Lock()


def init(db_file: str) -> None:
    global DB_FILE
    DB_FILE = db_file
    conn = _db()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS ordenes (
            id TEXT PRIMARY KEY, equipo TEXT NOT NULL, metodo TEXT NOT NULL, ruta TEXT NOT NULL, datos TEXT,
            estado TEXT NOT NULL DEFAULT 'pendiente', resultado TEXT,
            creada REAL NOT NULL, enviada REAL, terminada REAL, caduca REAL NOT NULL);
        CREATE INDEX IF NOT EXISTS ordenes_equipo ON ordenes (equipo, estado);
    """)
    cols = [r[1] for r in conn.execute("PRAGMA table_info(systems)").fetchall()]
    for col, ddl in (("agent_token_hash", "TEXT"), ("agent_version", "TEXT"), ("last_ip", "TEXT"),
                     ("last_seen_ts", "REAL")):
        if cols and col not in cols:
            conn.execute(f"ALTER TABLE systems ADD COLUMN {col} {ddl}")
    conn.commit()
    conn.close()


_wal_puesto: list = []


def _db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_FILE, timeout=30)
    conn.row_factory = sqlite3.Row
    # el modo WAL se queda guardado en la base: basta con ponerlo una vez. Ponerlo en cada conexión (varias veces por
    # segundo con muchos equipos) pedía un bloqueo y en Windows daba «database is locked» (revisión de Antigravity)
    if not _wal_puesto:
        conn.execute("PRAGMA journal_mode=WAL")
        _wal_puesto.append(True)
    conn.execute("PRAGMA synchronous=NORMAL")   # en WAL es seguro, y cada commit ya no espera al disco (revisión 8)
    return conn


# ---------------------------------------------------------------- identidad de los agentes
def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def nuevo_token(equipo: str) -> str:
    """Clave propia del equipo: se guarda solo su huella. Si roban una, solo sirve para ese equipo."""
    token = secrets.token_urlsafe(32)
    conn = _db()
    conn.execute("UPDATE systems SET agent_token_hash = ? WHERE lower(hostname) = lower(?)", (_hash(token), equipo))
    conn.commit()
    conn.close()
    return token


def autenticar(equipo: str, token: str) -> sqlite3.Row | None:
    if not equipo or not token:
        return None
    conn = _db()
    row = conn.execute("SELECT * FROM systems WHERE lower(hostname) = lower(?)", (equipo,)).fetchone()
    conn.close()
    if not row:
        return None
    esperado = row["agent_token_hash"] if "agent_token_hash" in row.keys() else None
    if esperado:
        return row if hmac.compare_digest(_hash(token), esperado) else None
    comun = os.environ.get("OCTOPUS_AGENT_TOKEN", "")  # equipos de versiones anteriores (clave comun)
    return row if comun and hmac.compare_digest(token, comun) else None


def latido(row: sqlite3.Row, ip: str, version: str = "") -> None:
    """Marca el equipo como conectado (se escribe como mucho cada 10 s por equipo)."""
    ahora = time.time()
    with _lock:
        if ahora - _ultimo_visto.get(row["hostname"], 0) < 10:
            return
        _ultimo_visto[row["hostname"]] = ahora
    conn = _db()
    conn.execute("UPDATE systems SET last_seen = datetime('now'), last_seen_ts = ?, last_ip = ?, status = 'online', "
                 "agent_version = COALESCE(NULLIF(?, ''), agent_version) WHERE id = ?",
                 (ahora, ip, version, row["id"]))
    conn.commit()
    conn.close()


def ultimo_latido(equipo: str) -> float:
    """Marca de tiempo (epoch) del último latido recibido del equipo (memoria o BD); 0.0 si nunca ha hablado."""
    objetivo = (equipo or "").lower()
    if not objetivo:
        return 0.0
    ts_mem = 0.0
    with _lock:
        for k, v in _ultimo_visto.items():
            if k.lower() == objetivo and v > ts_mem:
                ts_mem = float(v)
    conn = _db()
    row = conn.execute("SELECT last_seen_ts FROM systems WHERE lower(hostname) = lower(?)", (equipo,)).fetchone()
    conn.close()
    ts_db = float(row["last_seen_ts"] or 0.0) if row else 0.0
    return max(ts_mem, ts_db)


def en_linea(equipo: str) -> bool:
    ahora = time.time()
    objetivo = (equipo or "").lower()
    if not objetivo:
        return False
    with _lock:
        for k, v in _ultimo_visto.items():
            if k.lower() == objetivo and ahora - v < SEGUNDOS_EN_LINEA:
                return True
    conn = _db()
    row = conn.execute("SELECT last_seen_ts FROM systems WHERE lower(hostname) = lower(?)", (equipo,)).fetchone()
    conn.close()
    return bool(row and row["last_seen_ts"] and ahora - row["last_seen_ts"] < SEGUNDOS_EN_LINEA)


# ---------------------------------------------------------------- copia en marcha (barra de progreso)
_progreso: dict[str, tuple[float, dict]] = {}
SEGUNDOS_PROGRESO = 90        # si el agente deja de contarlo en este tiempo, ya no se da por copiando


def guardar_progreso(equipo: str, p) -> None:
    """Lo que el agente cuenta de su copia en marcha (o nada, si no copia). Solo se guardan números sencillos."""
    clave = equipo.lower()
    if not isinstance(p, dict):
        with _lock:
            _progreso.pop(clave, None)
        return
    limpio = {"tipo": str(p.get("tipo") or "copia")[:20], "fase": str(p.get("fase") or "")[:20]}
    for k in ("porcentaje", "inicio"):
        try:
            limpio[k] = float(p.get(k) or 0)
        except (TypeError, ValueError):
            limpio[k] = 0.0
    for k in ("bytes_hechos", "bytes_total", "archivos_hechos", "archivos_total", "segundos_restantes"):
        try:
            limpio[k] = max(0, int(p.get(k) or 0))
        except (TypeError, ValueError):
            limpio[k] = 0
    limpio["porcentaje"] = max(0.0, min(100.0, limpio["porcentaje"]))
    with _lock:
        _progreso[clave] = (time.time(), limpio)


def progreso(equipo: str) -> dict | None:
    """La copia que está haciendo ahora ese equipo (o None)."""
    with _lock:
        v = _progreso.get((equipo or "").lower())
    if not v or time.time() - v[0] > SEGUNDOS_PROGRESO:
        return None
    return dict(v[1])


# ---------------------------------------------------------------- cola
def encolar(equipo: str, metodo: str, ruta: str, datos: dict | None, timeout: float) -> str:
    oid = uuid.uuid4().hex
    ahora = time.time()
    conn = _db()
    conn.execute("INSERT INTO ordenes (id, equipo, metodo, ruta, datos, creada, caduca) VALUES (?,?,?,?,?,?,?)",
                 (oid, equipo.lower(), metodo, ruta, json.dumps(datos or {}), ahora, ahora + timeout))
    conn.commit()
    conn.close()
    return oid


def esperar(oid: str, timeout: float) -> dict | None:
    fin = time.time() + timeout
    pausa = 0.1
    while time.time() < fin:
        conn = _db()
        row = conn.execute("SELECT estado, resultado FROM ordenes WHERE id = ?", (oid,)).fetchone()
        conn.close()
        if row and row["estado"] == "hecha":
            try:
                return json.loads(row["resultado"] or "{}")
            except ValueError:
                return {"status": "error", "message": "Respuesta ilegible del equipo"}
        time.sleep(pausa)
        pausa = min(pausa * 1.5, 1.0)
    conn = _db()
    conn.execute("UPDATE ordenes SET estado = 'caducada' WHERE id = ? AND estado != 'hecha'", (oid,))
    conn.commit()
    conn.close()
    return None


_ultima_limpieza = [0.0]


def pendientes(equipo: str) -> list[dict]:
    """Ordenes para un equipo (se marcan como enviadas para no repetirlas). Cada agente pregunta cada 2 s: si no hay
    nada, ya no se escribe en la base (antes, una escritura cada 2 s por equipo; con el disco lento la bloqueaba;
    revisión 8 de Antigravity). La limpieza de órdenes caducadas y viejas se hace como mucho una vez por minuto."""
    ahora = time.time()
    consulta = ("SELECT id, metodo, ruta, datos FROM ordenes WHERE equipo = ? AND estado = 'pendiente' AND caduca >= ? "
                "ORDER BY creada LIMIT 20")
    limpiar = ahora - _ultima_limpieza[0] >= 60
    conn = _db()
    try:
        rows = conn.execute(consulta, (equipo.lower(), ahora)).fetchall()
        if not rows and not limpiar:
            return []
        conn.execute("BEGIN IMMEDIATE")
        rows = conn.execute(consulta, (equipo.lower(), ahora)).fetchall()     # otra vez, ya con el candado
        if rows:
            conn.executemany("UPDATE ordenes SET estado = 'enviada', enviada = ? WHERE id = ?",
                             [(ahora, r["id"]) for r in rows])
        if limpiar:
            _ultima_limpieza[0] = ahora
            conn.execute("UPDATE ordenes SET estado = 'caducada' WHERE estado = 'pendiente' AND caduca < ?", (ahora,))
            conn.execute("DELETE FROM ordenes WHERE creada < ?", (ahora - 172800,))   # más de 2 días
        conn.commit()
    finally:
        conn.close()
    return [{"id": r["id"], "metodo": r["metodo"], "ruta": r["ruta"], "datos": json.loads(r["datos"] or "{}")}
            for r in rows]


def resultado(equipo: str, oid: str, res: dict) -> bool:
    conn = _db()
    cur = conn.execute("UPDATE ordenes SET estado = 'hecha', resultado = ?, terminada = ? "
                       "WHERE id = ? AND equipo = ?", (json.dumps(res)[:5_000_000], time.time(), oid, equipo.lower()))
    conn.commit()
    conn.close()
    return cur.rowcount == 1


def pedir(equipo: str, metodo: str, ruta: str, datos: dict | None = None, timeout: float = 30) -> dict:
    """Envia una orden y espera la respuesta (o devuelve un error si el equipo no esta conectado)."""
    if not en_linea(equipo):
        return {"status": "error", "message": "El equipo no está conectado ahora mismo", "offline": True}
    oid = encolar(equipo, metodo, ruta, datos, timeout)
    res = esperar(oid, timeout)
    if res is None:
        return {"status": "error", "message": "El equipo no ha respondido a tiempo", "offline": not en_linea(equipo)}
    return res

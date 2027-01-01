# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 José Murillo Rajo · OCTOPUS Zero-Touch (ver LICENSE y NOTICE)
"""
OCTOPUS - Respuesta automatica a incidentes y sala de analisis (sandbox).

Flujo ante un ataque critico en un equipo:
  1. Aislar el equipo (solo puede hablar con el servidor)
  2. Copia forense del estado infectado -> almacen de CUARENTENA (repositorio separado)
  3. Restaurar la ultima copia sana anterior al ataque (y borrar lo que dejo el ataque)
  4. Avisar al usuario del equipo
  5. El equipo sigue aislado hasta que seguridad lo libere (configurable)

Sala de analisis: cada archivo de la copia forense se lee a la memoria y se examina en un proceso aparte, sin
sacarlo nunca al disco (el antivirus lo borraria y se perderia la prueba). Todo queda en la cadena de custodia.
"""
import json
import os
import shutil
import sqlite3
import subprocess
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import agentes

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SANDBOX_ROOT = os.environ.get("OCTOPUS_SANDBOX_DIR") or (
    os.path.join(os.environ["OCTOPUS_DATA"], "sala") if os.environ.get("OCTOPUS_DATA")
    else ("/var/lib/octopus/sandbox" if os.name != "nt" else os.path.join(BASE_DIR, "data", "sala")))
DB_FILE = None  # lo fija init()
_notify = None  # funcion de aviso (correo/Telegram) que pasa el panel


def init(db_file, notify=None):
    global DB_FILE, _notify
    DB_FILE = db_file
    _notify = notify
    import ordenes  # la respuesta habla con los agentes por la cola de ordenes (misma base de datos)
    ordenes.init(db_file)
    conn = _db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS incidents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            system_id INTEGER, hostname TEXT,
            creado TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            detectado TEXT, origen TEXT, severidad TEXT, motivo TEXT, evidencias TEXT,
            estado TEXT DEFAULT 'nuevo', aislado INTEGER DEFAULT 0,
            snapshot_forense TEXT, snapshot_restaurado TEXT,
            pasos TEXT DEFAULT '[]', clave_paquete TEXT, notas TEXT, cerrado TIMESTAMP
        )""")
    conn.commit()
    conn.close()
    import custodia        # cadena de custodia propia (no se borra con la auditoría y no se puede cambiar)
    custodia.init(db_file)
    # las contraseñas de paquetes antiguos estaban en claro: fuera (los paquetes nuevos la guardan cifrada)
    conn = _db()
    conn.execute("UPDATE incidents SET clave_paquete = NULL WHERE clave_paquete IS NOT NULL AND clave_paquete NOT LIKE 'enc:%'")
    conn.commit()
    conn.close()


def _db():
    conn = sqlite3.connect(DB_FILE, timeout=30)
    conn.row_factory = sqlite3.Row
    # con WAL basta con escribir al disco en los puntos de control: cada «commit» ya no espera al disco (con el disco
    # saturado eso dejaba la base bloqueada y el panel colgado; revisión 8 de Antigravity)
    if conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal":
        conn.execute("PRAGMA synchronous=NORMAL")
    return conn


def _env(key, default=""):
    return os.environ.get(key, default)


# ---------------------------------------------------------------------------
# Incidentes
# ---------------------------------------------------------------------------
def obtener(inc_id):
    conn = _db()
    row = conn.execute("SELECT * FROM incidents WHERE id = ?", (inc_id,)).fetchone()
    conn.close()
    if not row:
        return None
    d = dict(row)
    d["pasos"] = json.loads(d.get("pasos") or "[]")
    d["evidencias"] = json.loads(d.get("evidencias") or "[]")
    return d


def listar(limit=100):
    conn = _db()
    rows = conn.execute("SELECT * FROM incidents ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    conn.close()
    out = []
    for r in rows:
        d = dict(r)
        d["pasos"] = json.loads(d.get("pasos") or "[]")
        out.append(d)
    return out


def abiertos():
    conn = _db()
    n = conn.execute("SELECT COUNT(*) FROM incidents WHERE estado NOT IN ('cerrado')").fetchone()[0]
    conn.close()
    return n


def _paso(inc_id, texto, ok=True, detalle="", actor="sistema", objeto=""):
    conn = _db()
    row = conn.execute("SELECT pasos FROM incidents WHERE id = ?", (inc_id,)).fetchone()
    pasos = json.loads(row["pasos"] or "[]") if row else []
    pasos.append({"hora": datetime.now().strftime("%d/%m/%Y %H:%M:%S"),
                  "utc": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
                  "texto": texto, "ok": ok, "detalle": str(detalle)[:500]})
    conn.execute("UPDATE incidents SET pasos = ? WHERE id = ?", (json.dumps(pasos), inc_id))
    conn.commit()
    conn.close()
    # y en la cadena de custodia (con hora UTC exacta y la huella del paso anterior): es lo que va en el acta
    try:
        import custodia
        custodia.registrar(DB_FILE, inc_id, actor, ("OK: " if ok else "FALLO: ") + texto, objeto, str(detalle)[:1000])
    except Exception:
        pass


def ventanas_sospechosas(system_id) -> list:
    """Periodos en los que las copias de un equipo pueden llevar archivos del ataque: desde 2 minutos antes de
    detectarlo hasta que se restauro la copia sana (o se cerro el incidente). Si sigue abierto, hasta ahora."""
    try:
        conn = _db()
        rows = conn.execute("SELECT detectado, estado, cerrado, pasos FROM incidents WHERE system_id = ?",
                            (system_id,)).fetchall()
        conn.close()
    except sqlite3.Error:
        return []
    ventanas = []
    for r in rows:
        ini = agentes.parse_time(r["detectado"])
        if not ini:
            continue
        fin = None
        try:
            for p in json.loads(r["pasos"] or "[]"):
                if str(p.get("texto", "")).startswith("Restaurada la copia sana"):
                    fin = datetime.strptime(p["hora"], "%d/%m/%Y %H:%M:%S").astimezone()
        except (ValueError, TypeError, KeyError):
            pass
        if fin is None and r["estado"] == "cerrado" and r["cerrado"]:
            try:
                fin = datetime.fromisoformat(str(r["cerrado"])[:19]).astimezone()
            except ValueError:
                fin = None
        ventanas.append((ini - timedelta(minutes=2), fin))
    return ventanas


def marcar_copias(system_id, copias: list) -> list:
    """Copia de la lista de copias con 'sospechosa': True en las hechas durante un ataque."""
    ventanas = ventanas_sospechosas(system_id)
    salida = []
    for c in copias:
        c = dict(c)
        t = c.get("time")
        c["sospechosa"] = bool(t and any(t >= ini and (fin is None or t <= fin) for ini, fin in ventanas))
        salida.append(c)
    return salida


def ultima_limpia(copias_marcadas: list):
    """La copia sana mas reciente. Mejor una copia normal de las carpetas (se restaura antes) que una completa."""
    # ni la forense ni la de una máquina virtual, una base de datos o la nube (esas se recuperan en su sitio)
    limpias = [c for c in copias_marcadas if not c.get("sospechosa")
               and not ({"forense", "vm", "bd", "nube"} & set(c.get("tags") or []))]
    return next((c for c in limpias if "completa" not in (c.get("tags") or [])), None) or next(iter(limpias), None)


def _set(inc_id, **campos):
    conn = _db()
    for k, v in campos.items():
        conn.execute(f"UPDATE incidents SET {k} = ? WHERE id = ?", (v, inc_id))
    conn.commit()
    conn.close()


def crear(system, motivo, evidencias=None, detectado=None, origen="agente", severidad="critica",
          auto=True, mantener_aislado=True, contacto="el departamento de seguridad"):
    """Registra el incidente y, si la respuesta automatica esta activa, la lanza en segundo plano."""
    conn = _db()
    # Evitar duplicados: si el equipo ya tiene un incidente abierto de los ultimos 30 min, se reutiliza
    prev = conn.execute("SELECT id FROM incidents WHERE system_id = ? AND estado NOT IN ('cerrado') "
                        "AND creado > datetime('now', '-30 minutes')", (system["id"],)).fetchone()
    if prev:
        conn.close()
        return prev["id"], False
    cur = conn.execute(
        "INSERT INTO incidents (system_id, hostname, detectado, origen, severidad, motivo, evidencias, estado) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (system["id"], system["hostname"], detectado or datetime.now(timezone.utc).isoformat(), origen, severidad,
         motivo, json.dumps(evidencias or []), "respondiendo" if auto else "pendiente"))
    inc_id = cur.lastrowid
    conn.commit()
    conn.close()
    _paso(inc_id, f"Ataque detectado ({origen}): {motivo}", True)
    if _notify:
        try:
            _notify("incidente", f"INCIDENTE #{inc_id} en {system['hostname']}: {motivo}")
        except Exception:
            pass
    if auto:
        threading.Thread(target=responder, args=(inc_id, mantener_aislado, contacto), daemon=True).start()
    return inc_id, True


def _system(inc):
    conn = _db()
    row = conn.execute("SELECT * FROM systems WHERE id = ?", (inc["system_id"],)).fetchone()
    conn.close()
    return row


def responder(inc_id, mantener_aislado=True, contacto="el departamento de seguridad"):
    """Respuesta completa al incidente. Cada paso queda registrado en la linea de tiempo."""
    inc = obtener(inc_id)
    system = _system(inc)
    if not system:
        _paso(inc_id, "El equipo ya no existe en el panel", False)
        return
    _set(inc_id, estado="respondiendo")
    ag = agentes.Agente(agentes.ip_de(system), timeout=30)
    errores = 0

    # 1. Aislar
    r = ag._req("POST", "/webhook/aislamiento", {}, timeout=60)
    ok = r.get("status") == "success"
    errores += 0 if ok else 1
    _set(inc_id, aislado=1 if ok else 0)
    _paso(inc_id, "Equipo aislado de la red (solo puede hablar con el servidor)" if ok else "No se pudo aislar el equipo",
          ok, "" if ok else r.get("message"))

    # 2. Elegir la ultima copia sana anterior al ataque
    detectado = agentes.parse_time(inc["detectado"]) or datetime.now(timezone.utc)
    limite = detectado - timedelta(minutes=2)
    snaps = ag.snapshots()
    sana = None
    # solo copias normales de carpetas (no la de una base de datos, una máquina virtual o la forense)
    especiales = {"forense", "completa", "bd", "vm", "nube", "servidor"}
    for c in sorted(snaps.get("snapshots", []), key=lambda c: c.get("time") or "", reverse=True):
        t = agentes.parse_time(c.get("time"))
        if t and t < limite and not (set(c.get("tags") or []) & especiales):
            sana = c
            break
    # (se elige antes: la copia forense guarda todo lo cambiado desde esa copia, que la restauración va a pisar)
    # 3. Copia forense
    # (con los archivos que señaló el detector: aunque estén fuera de las carpetas protegidas, van en la copia)
    r = ag._req("POST", "/webhook/forense", {"incidente": str(inc_id), "evidencias": inc.get("evidencias") or [],
                                             "desde": (sana or {}).get("time")},
                timeout=3600)
    ok = r.get("status") == "success"
    forense_ok = ok
    errores += 0 if ok else 1
    adq = r.get("adquisicion") or {}
    if ok:
        _set(inc_id, snapshot_forense=r.get("snapshot_id"))
        if adq.get("sha256_manifiesto"):
            _set(inc_id, sha256_manifiesto=str(adq["sha256_manifiesto"])[:64])
    _paso(inc_id, "Copia forense del estado infectado guardada en cuarentena" if ok else "Fallo la copia forense",
          ok, (f"copia {r.get('snapshot_id')}; "
               + (f"manifiesto calculado en el equipo: {adq.get('total_archivos', 0)} archivos con su huella SHA-256"
                  if adq.get("sha256_manifiesto") else "el agente es de una versión anterior (sin manifiesto en el equipo)")
               + ("; algún archivo abierto no se pudo leer" if r.get("parcial") else ""))
          if ok else r.get("message"),
          objeto=(adq.get("sha256_manifiesto") or r.get("snapshot_id") or "") if ok else "")

    if not forense_ok:
        # sin la copia forense, restaurar machacaría para siempre lo que la persona hizo hoy (y si era una falsa
        # alarma, se perdería sin remedio): se para aquí y lo decide una persona (revisión de Antigravity, 29/12/2026)
        errores += 1
        _paso(inc_id, "No se restaura nada solo: sin la copia forense se perderían los cambios de hoy. "
                      "Revísalo y restaura a mano desde el panel si hace falta", False)
    elif agentes.solo_vms(system):
        # «solo la máquina virtual»: sus carpetas no se copian; restaurar una copia vieja de ellas deshacía meses
        # (revisión 12 de Antigravity). La máquina virtual se recupera desde su ficha.
        _paso(inc_id, "Este equipo solo copia sus máquinas virtuales: no se restauran carpetas. Recupera la máquina "
                      "virtual desde la ficha del equipo → «Máquinas virtuales»", True)
    elif not sana:
        errores += 1
        _paso(inc_id, "No hay ninguna copia sana anterior al ataque: no se restaura nada", False)
    else:
        r = ag._req("POST", "/webhook/restaurar-limpio", {"snapshot": sana["id"], "incidente": str(inc_id)}, timeout=3600)
        ok = r.get("status") == "success"
        errores += 0 if ok else 1
        if ok:
            _set(inc_id, snapshot_restaurado=sana["id"])
        fecha = agentes.parse_time(sana.get("time"))
        fecha_txt = fecha.astimezone().strftime("%d/%m/%Y %H:%M") if fecha else sana["id"]
        res_l = [x for x in (r.get("resultados") or []) if isinstance(x, dict)]
        no_puestos = [str(n) for x in res_l for n in (x.get("no_puestos") or [])]
        puestos = sum(int(x.get("puestos") or 0) for x in res_l)
        if not ok and res_l and all(x.get("rapida") for x in res_l) and puestos and no_puestos:
            # casi todo bien: decir cuáles faltan, no «falló» a secas (prueba de ataque del 31/12/2026: 57 bien y 2 no)
            _paso(inc_id, f"Restaurada la copia sana del {fecha_txt}, menos {len(no_puestos)} archivo(s)", False,
                  f"{puestos} archivos devueltos. No se pudieron poner (puede que estén abiertos): "
                  + "; ".join(no_puestos[:10]))
        else:
            _paso(inc_id, f"Restaurada la copia sana del {fecha_txt}" if ok else "Fallo la restauracion de la copia sana",
                  ok, "" if ok else ((r.get("message") or "") + (": " + "; ".join(no_puestos[:10]) if no_puestos else "")
                                     or json.dumps(r.get("resultados"))))

        # 4. Aviso al usuario del equipo
        titulo = "AVISO DE SEGURIDAD - OCTOPUS"
        mensaje = (f"Se ha detectado una amenaza en este equipo y se ha restaurado automaticamente la copia de "
                   f"seguridad del {fecha_txt}.\n\nRevise sus documentos: los cambios posteriores a esa hora "
                   f"pueden no estar.\n\nPongase en contacto con {contacto} antes de seguir trabajando.\n"
                   f"Referencia del incidente: #{inc_id}")
        r = ag._req("POST", "/webhook/aviso", {"titulo": titulo, "mensaje": mensaje}, timeout=60)
        ok = r.get("status") == "success"
        _paso(inc_id, "Aviso mostrado al usuario del equipo" if ok else "No se pudo mostrar el aviso al usuario",
              ok, ", ".join(r.get("donde", [])) if ok else r.get("message"))

    # 5. Mantener aislado o reincorporar
    if not mantener_aislado:
        liberar(inc_id, cerrar=False)
    else:
        _paso(inc_id, "El equipo sigue aislado hasta que seguridad lo revise y pulse «Liberar equipo»", True)
    estado = "contenido" if errores == 0 else "revisar"
    _set(inc_id, estado=estado)
    agentes.invalidar(system["id"])
    if _notify:
        try:
            _notify("incidente", f"Incidente #{inc_id} en {system['hostname']}: respuesta terminada ({estado}).")
        except Exception:
            pass


def liberar(inc_id, cerrar=True, notas="", actor="sistema"):
    inc = obtener(inc_id)
    system = _system(inc)
    if not system:
        return False, "El equipo ya no existe"
    ag = agentes.Agente(agentes.ip_de(system), timeout=30)
    r = ag._req("POST", "/webhook/reincorporacion", {}, timeout=60)
    ag._req("POST", "/webhook/quitar-aviso", {}, timeout=30)
    ok = r.get("status") == "success"
    _paso(inc_id, "Equipo reincorporado a la red" if ok else "No se pudo reincorporar el equipo", ok,
          "" if ok else r.get("message"), actor=actor)
    if ok:
        _set(inc_id, aislado=0)
        if cerrar:
            _set(inc_id, estado="cerrado", cerrado=datetime.now().isoformat(), notas=notas or None)
            _paso(inc_id, "Incidente cerrado", True, notas, actor=actor)
    return ok, r.get("message", "")


# ---------------------------------------------------------------------------
# Sala de analisis (sandbox)
# ---------------------------------------------------------------------------
def sala_dir(inc_id):
    return os.path.join(SANDBOX_ROOT, str(int(inc_id)))


# La sala ya no saca los archivos del ataque al disco del servidor: el antivirus (Defender) los borraba en segundos y
# se perdía la prueba, y un clic sin querer podía abrirlos. Ahora cada archivo se lee de la cuarentena directamente a
# la memoria (restic dump), se examina en un proceso aparte sin red ni permisos y se olvida. En el disco solo queda el
# índice con lo que se ha visto (texto). (Diseño revisado con Antigravity: DISENO_SALA_ANALISIS.md, partes 4 y 5.)
SALA_MAX_ARCHIVOS = 300            # archivos que se examinan uno a uno (los más sospechosos primero)
SALA_MAX_BYTES = 50 * 1024 * 1024  # los más grandes no se leen enteros
SALA_MAX_SEG = 20 * 60             # y como mucho 20 minutos preparando
EXT_INTERES = (".exe", ".dll", ".scr", ".com", ".bat", ".cmd", ".ps1", ".vbs", ".js", ".jse", ".hta", ".lnk", ".wsf",
               ".jar", ".msi", ".sys", ".sh", ".py", ".zip", ".7z", ".rar", ".iso", ".img", ".pdf", ".doc", ".docm",
               ".xls", ".xlsm", ".pptm", ".one", ".url", ".txt", ".html")
_preparando = {}                   # inc_id -> {"hechos": n, "total": n}


def sala_preparada(inc_id):
    return os.path.isfile(os.path.join(sala_dir(inc_id), "indice.json"))


def sala_estado(inc_id):
    """None, o cuántos archivos lleva examinados mientras se prepara."""
    return _preparando.get(int(inc_id))


def _restic_cuarentena_env():
    env = os.environ.copy()
    env["RESTIC_REPOSITORY"] = _env("RESTIC_REPOSITORY_CUARENTENA")
    env["RESTIC_PASSWORD"] = _env("RESTIC_PASSWORD_CUARENTENA") or _env("RESTIC_PASSWORD")
    env["AWS_ACCESS_KEY_ID"] = _env("AWS_ACCESS_KEY_ID")
    env["AWS_SECRET_ACCESS_KEY"] = _env("AWS_SECRET_ACCESS_KEY")
    return env


def _cuarentena():
    """(programa restic, entorno) para leer el almacén de cuarentena: directo del disco si está en este equipo."""
    import mantenimiento as _m
    try:
        repo, pwd = _m.repo_local(dict(os.environ), cuarentena=True)
    except Exception:
        repo, pwd = "", ""
    if repo and os.path.isfile(os.path.join(repo, "config")):
        return _m.restic_bin(), _m.restic_env(repo, pwd or _env("RESTIC_PASSWORD"))
    return _m.restic_bin(), _restic_cuarentena_env()


def _listar_copia(restic, env, snap):
    """Archivos de la copia forense: [{ruta, tamano, mtime}] (sin sacar nada)."""
    r = subprocess.run([restic, "ls", "--json", "--no-lock", snap], env=env, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=1800)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout or "no se pudo leer la copia forense")[-400:])
    salida = []
    for linea in r.stdout.splitlines():
        try:
            d = json.loads(linea)
        except ValueError:
            continue
        if d.get("type") == "file" and d.get("path"):
            salida.append({"ruta": d["path"].lstrip("/"), "tamano": int(d.get("size") or 0),
                           "mtime": str(d.get("mtime") or "")})
    return salida


def _es_artefacto_forense(ruta, inc_id):
    """¿Es lo que recogió el agente en el momento del ataque (procesos, conexiones, manifiesto…)? Van aparte: no son
    muestras del virus y no pueden quedarse fuera por el tope de archivos (revisión 3 de Antigravity, R3-C01)."""
    return f"/forense/{int(inc_id)}/" in ("/" + ruta.replace("\\", "/").lstrip("/")).lower()


def _prioridad(f, evidencias_l, desde):
    """Cuanto más bajo, antes se examina: lo que señaló el detector, lo cambiado durante el ataque, lo ejecutable."""
    ruta_l = f["ruta"].replace("\\", "/").lower()
    nombre = ruta_l.rsplit("/", 1)[-1]
    if ruta_l in evidencias_l:
        return 0
    reciente = bool(desde and f["mtime"][:19] >= desde)
    interes = nombre.endswith(EXT_INTERES) or any(w in nombre for w in ("decrypt", "ransom", "readme", "rescate"))
    if reciente and interes:
        return 2
    if reciente:
        return 3
    if interes:
        return 4
    return 9


def leer_muestra(inc_id, ruta, limite=SALA_MAX_BYTES):
    """Bytes de un archivo de la copia forense, a la memoria (nunca al disco)."""
    import sandbox_cliente as sbx
    inc = obtener(inc_id)
    if not inc or not inc.get("snapshot_forense"):
        raise ValueError("Este incidente no tiene copia forense")
    restic, env = _cuarentena()
    return sbx.leer_de_cuarentena(restic, env, inc["snapshot_forense"], "/" + ruta.lstrip("/"), limite=limite)


def preparar_sala(inc_id, actor="sistema"):
    """Examina la copia forense archivo a archivo, en memoria, y guarda el índice (solo texto)."""
    import sandbox_cliente as sbx
    inc_id = int(inc_id)
    inc = obtener(inc_id)
    if not inc or not inc.get("snapshot_forense"):
        return False, "Este incidente no tiene copia forense"
    if inc_id in _preparando:
        return False, "Ya se está preparando"
    _preparando[inc_id] = {"hechos": 0, "total": 0}
    try:
        restic, env = _cuarentena()
        try:
            archivos = _listar_copia(restic, env, inc["snapshot_forense"])
        except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
            return False, str(exc)
        evidencias = {str(e).replace("\\", "/").lstrip("/").replace(":", "").lower() for e in inc.get("evidencias") or []}
        ini = agentes.parse_time(inc.get("detectado"))
        desde = (ini - timedelta(hours=48)).strftime("%Y-%m-%dT%H:%M:%S") if ini else ""
        forense = [f["ruta"] for f in archivos if _es_artefacto_forense(f["ruta"], inc_id)]
        candidatos = [f for f in archivos if not _es_artefacto_forense(f["ruta"], inc_id)]
        orden = sorted(candidatos, key=lambda f: (_prioridad(f, evidencias, desde), f["ruta"]))
        elegidos = [f for f in orden if _prioridad(f, evidencias, desde) < 9][:SALA_MAX_ARCHIVOS]
        _preparando[inc_id]["total"] = len(elegidos)
        indice_ = []
        tope = time.time() + SALA_MAX_SEG
        for f in elegidos:
            if time.time() > tope:
                break
            item = {"ruta": f["ruta"], "tamano": f["tamano"], "mtime": f["mtime"], "motivos": []}
            try:
                datos = sbx.leer_de_cuarentena(restic, env, inc["snapshot_forense"], "/" + f["ruta"],
                                               limite=SALA_MAX_BYTES)
                res = sbx.analizar_muestra(datos, f["ruta"])
                del datos
                for k in ("sha256", "sha1", "md5", "tipo", "entropia", "motivos", "nivel_riesgo", "iocs", "aislamiento",
                          "lnk", "pdf", "clamav", "yara", "oletools", "comprimido"):
                    item[k] = res.get(k)
                if res.get("pe"):
                    item["pe"] = {k: res["pe"].get(k) for k in ("imphash", "compilado_utc", "firmado", "imports_sospechosos")}
            except ValueError:
                item["motivos"] = ["demasiado grande para examinarlo aquí (más de 50 MB)"]
                item["tipo"] = ""
            except Exception as exc:
                item["motivos"] = [f"no se pudo leer: {str(exc)[:120]}"]
                item["tipo"] = ""
            if f["ruta"].replace("\\", "/").lower() in evidencias:
                item["motivos"] = ["señalado por el detector"] + list(item.get("motivos") or [])
            item["sospechoso"] = bool(item.get("motivos"))
            indice_.append(item)
            _preparando[inc_id]["hechos"] += 1
        indice_.sort(key=lambda x: ({"alto": 0, "medio": 1}.get(x.get("nivel_riesgo"), 2), not x["sospechoso"], x["ruta"]))
        base = sala_dir(inc_id)
        os.makedirs(base, exist_ok=True)
        tmp = os.path.join(base, "indice.json.tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(indice_, fh, indent=1, ensure_ascii=False)
        os.replace(tmp, os.path.join(base, "indice.json"))
        with open(os.path.join(base, "sala.json"), "w", encoding="utf-8") as fh:
            json.dump({"total_en_copia": len(archivos), "examinados": len(indice_), "forense": forense,
                       "fecha_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")}, fh)
        _paso(inc_id, "Sala de análisis preparada (examinado en memoria; nada se ha sacado al disco)", True,
              f"{len(indice_)} archivos examinados de {len(archivos)} que tiene la copia",
              objeto=inc["snapshot_forense"], actor=actor)
        return True, f"{len(indice_)} archivos examinados de {len(archivos)}"
    finally:
        _preparando.pop(inc_id, None)


def _apuntar_error_sala(inc_id, error):
    base = sala_dir(inc_id)
    try:
        if error:
            os.makedirs(base, exist_ok=True)
            with open(os.path.join(base, "error.json"), "w", encoding="utf-8") as fh:
                json.dump({"error": str(error)[:500], "fecha": datetime.now(timezone.utc).isoformat(timespec="seconds")}, fh)
        elif os.path.isfile(os.path.join(base, "error.json")):
            os.remove(os.path.join(base, "error.json"))
    except OSError:
        pass


def error_sala(inc_id):
    """Último fallo al preparar la sala (aviso OCT-SALA-01), o ''."""
    try:
        with open(os.path.join(sala_dir(inc_id), "error.json"), encoding="utf-8") as fh:
            return json.load(fh).get("error", "")
    except (OSError, ValueError):
        return ""


def _preparar_y_apuntar(inc_id, actor="sistema"):
    try:
        ok, msg = preparar_sala(inc_id, actor=actor)
    except Exception as exc:
        ok, msg = False, f"{exc.__class__.__name__}: {exc}"
    if msg != "Ya se está preparando":
        _apuntar_error_sala(inc_id, "" if ok else msg)
        if not ok:
            _paso(inc_id, "No se pudo preparar la sala de análisis", False, msg, actor=actor)


def preparar_sala_fondo(inc_id, actor="sistema"):
    """Lo mismo, sin hacer esperar al panel (tarda unos minutos)."""
    if int(inc_id) in _preparando:
        return False
    threading.Thread(target=_preparar_y_apuntar, args=(int(inc_id), actor), daemon=True).start()
    return True


def resumen_sala(inc_id):
    try:
        with open(os.path.join(sala_dir(inc_id), "sala.json"), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def indice(inc_id):
    try:
        with open(os.path.join(sala_dir(inc_id), "indice.json"), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return []


def ver_archivo(inc_id, ruta, actor="panel"):
    """Examen completo de un archivo de la sala (en memoria): tipo real, contenido, texto, indicadores."""
    import sandbox_cliente as sbx
    if not any(a.get("ruta") == ruta for a in indice(inc_id)):
        raise ValueError("Ese archivo no está en la sala")
    res = sbx.analizar_muestra(leer_muestra(inc_id, ruta), ruta)
    res["ruta"] = ruta
    res["strings"] = "\n".join(res.get("strings") or [])
    res["yara"] = "\n".join(res.get("yara") or []) if isinstance(res.get("yara"), list) else (res.get("yara") or "")
    try:
        import custodia
        custodia.registrar(DB_FILE, int(inc_id), actor, "ARCHIVO_EXAMINADO", res.get("sha256") or "", ruta[:300])
    except Exception:
        pass
    return res


_haciendo_paquete = set()


def paquete_estado(inc_id):
    """{'haciendo': bool, 'sha256_zip', 'sello_ok', 'muestras', 'omitidas', 'error'} del último paquete."""
    d = {}
    try:
        with open(os.path.join(sala_dir(inc_id), "paquete.json"), encoding="utf-8") as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        pass
    d["haciendo"] = int(inc_id) in _haciendo_paquete
    return d


def paquete_policia_fondo(inc_id, actor="panel", guardar_clave=None):
    """Prepara el paquete sin hacer esperar al panel. guardar_clave(clave) la guarda (cifrada). False si ya va."""
    inc_id = int(inc_id)
    if inc_id in _haciendo_paquete:
        return False
    _haciendo_paquete.add(inc_id)

    def trabajo():
        try:
            path, clave = paquete_policia(inc_id, actor=actor)
            if path and guardar_clave:
                guardar_clave(clave)
            elif not path:
                _guardar_estado_paquete(inc_id, {"error": clave})
        except Exception as exc:
            _guardar_estado_paquete(inc_id, {"error": f"{exc.__class__.__name__}: {str(exc)[:200]}"})
        finally:
            _haciendo_paquete.discard(inc_id)
    threading.Thread(target=trabajo, daemon=True).start()
    return True


def _guardar_estado_paquete(inc_id, datos):
    if set(datos) == {"error"}:      # un intento fallido no borra la huella del paquete anterior (sigue ahí)
        previo = paquete_estado(inc_id)
        previo.pop("haciendo", None)
        datos = dict(previo, **datos)
    else:
        datos = dict(datos, error="")
    try:
        os.makedirs(sala_dir(inc_id), exist_ok=True)
        with open(os.path.join(sala_dir(inc_id), "paquete.json"), "w", encoding="utf-8") as fh:
            json.dump(dict(datos, fecha_utc=datetime.now(timezone.utc).isoformat(timespec="seconds")), fh)
    except OSError:
        pass


def paquete_policia(inc_id, actor="panel"):
    """Paquete para denunciar: (ruta del .zip, contraseña de las muestras) o (None, motivo)."""
    import paquete_policia as _pp
    inc = obtener(inc_id)
    if not inc or not inc.get("snapshot_forense"):
        return None, "Este incidente no tiene copia forense"
    import importlib.util
    if importlib.util.find_spec("pyzipper") is None:
        return None, "Falta el componente pyzipper en el servidor (se instala al actualizar OCTOPUS)"
    if not sala_preparada(inc_id):
        ok, msg = preparar_sala(inc_id)
        if not ok:
            _guardar_estado_paquete(inc_id, {"error": msg})
            return None, msg
    analisis = indice(inc_id)
    restic, env = _cuarentena()
    rutas_forense = resumen_sala(inc_id).get("forense")
    if rutas_forense is None:        # sala preparada con una versión anterior
        try:
            rutas_forense = [f["ruta"] for f in _listar_copia(restic, env, inc["snapshot_forense"])
                             if _es_artefacto_forense(f["ruta"], inc_id)]
        except Exception:
            rutas_forense = []
    muestras = [a["ruta"] for a in analisis if a.get("sospechoso") and not _es_artefacto_forense(a["ruta"], inc_id)
                and (a.get("tamano") or 0) <= SALA_MAX_BYTES][:200]
    manifiesto, volatiles = None, []
    for ruta in rutas_forense:
        nom = ruta.replace("\\", "/").rsplit("/", 1)[-1]
        if nom == "MANIFIESTO_ADQUISICION.json":
            try:
                manifiesto = leer_muestra(inc_id, ruta, limite=20 * 1024 * 1024)
            except Exception:
                pass
        elif nom != "MANIFIESTO_ADQUISICION.sha256" and nom.lower().endswith((".txt", ".json")):
            volatiles.append(ruta)
    volatiles = volatiles[:30]
    try:
        ruta_zip, clave, resumen = _pp.generar_paquete_policia(
            DB_FILE, inc, analisis, restic, env, muestras, volatiles, manifiesto, actor, Path(sala_dir(inc_id)))
    except Exception as exc:
        msg = f"No se pudo preparar el paquete ({exc.__class__.__name__}: {str(exc)[:200]})"
        _guardar_estado_paquete(inc_id, {"error": msg})
        return None, msg
    # solo queda el último (cada paquete lleva su propia contraseña: dos a la vez confundían)
    import glob
    for viejo in glob.glob(os.path.join(sala_dir(inc_id), f"incidente_{int(inc_id)}_*_policia.zip")):
        if os.path.abspath(viejo) != os.path.abspath(str(ruta_zip)):
            try:
                os.remove(viejo)
            except OSError:
                pass
    _guardar_estado_paquete(inc_id, {k: resumen.get(k) for k in ("sha256_zip", "sello_ok", "muestras", "omitidas")})
    return str(ruta_zip), clave


def _rmtree(ruta):
    """Como shutil.rmtree, pero también con archivos de solo lectura (Windows: salas de versiones anteriores)."""
    def _quitar_solo_lectura(func, path, _exc):
        try:
            os.chmod(path, 0o700)
            func(path)
        except OSError:
            pass
    if os.path.exists(ruta):
        shutil.rmtree(ruta, onerror=_quitar_solo_lectura)


def borrar_sala(inc_id, actor="sistema"):
    _rmtree(sala_dir(inc_id))
    if EN_CONTENEDOR:   # salas antiguas (antes las muestras se copiaban a un volumen de Docker)
        subprocess.run(["docker", "volume", "rm", "-f", _volumen_sala(inc_id)], capture_output=True, timeout=60)
    _paso(inc_id, "Sala de análisis eliminada del servidor", True, actor=actor)


EN_CONTENEDOR = os.environ.get("OCTOPUS_EN_CONTENEDOR") == "1"


def _volumen_sala(inc_id):
    return f"octopus-sala-{int(inc_id)}"


# ---------------------------------------------------------------------------
# Borrar la amenaza
# ---------------------------------------------------------------------------
def ruta_en_equipo(inc_id, rel):
    """Convierte la ruta de la sala ('home/ana/x.exe' o 'C/Users/ana/x.exe') en la ruta real del equipo."""
    rel = rel.replace("\\", "/").lstrip("/")
    partes = rel.split("/")
    inc = obtener(inc_id)
    system = _system(inc) if inc else None
    es_windows = system is not None and (system["os_family"] or "").lower().startswith("win")
    if es_windows and partes and len(partes[0]) == 1:
        return partes[0].upper() + ":\\" + "\\".join(partes[1:])
    return "/" + rel


def eliminar_amenaza(inc_id, rutas=None, actor="sistema"):
    """Borra del equipo los archivos maliciosos. Sin rutas: los que senalo el detector."""
    inc = obtener(inc_id)
    system = _system(inc) if inc else None
    if not system:
        return False, "El equipo ya no existe"
    rutas = rutas or inc.get("evidencias") or []
    if not rutas:
        return False, "No hay archivos señalados como amenaza"
    r = agentes.Agente(agentes.ip_de(system), timeout=60)._req("POST", "/webhook/eliminar", {"rutas": rutas}, timeout=120)
    borrados = r.get("borrados", [])
    ok = r.get("status") == "success"
    detalle = f"{len(borrados)} borrados, {len(r.get('no_existian', []))} ya no estaban"
    if r.get("rechazados"):
        detalle += f", {len(r['rechazados'])} rechazados"
    _paso(inc_id, "Amenaza eliminada del equipo" if ok else "No se pudo eliminar toda la amenaza", ok,
          detalle if (ok or r.get("borrados") is not None) else r.get("message"), actor=actor,
          objeto="; ".join(str(x) for x in rutas)[:256])
    return ok, detalle if r.get("borrados") is not None else r.get("message", "")


def _volumen_boveda():
    if os.environ.get("OCTOPUS_BOVEDA_DIR"):
        return os.environ["OCTOPUS_BOVEDA_DIR"]
    try:
        nombres = subprocess.run(["docker", "volume", "ls", "-q"], capture_output=True, text=True, errors="replace", timeout=20).stdout.split()
        vol = next(n for n in nombres if n.endswith("boveda_data"))
        return subprocess.run(["docker", "volume", "inspect", "-f", "{{.Mountpoint}}", vol],
                              capture_output=True, text=True, errors="replace", timeout=20).stdout.strip()
    except Exception:
        return ""


def retencion_legal(inc_id, poner, actor="panel"):
    """«Conservar para denuncia o perito»: mientras esté puesta, las pruebas no se pueden destruir."""
    _set(inc_id, retencion_legal=1 if poner else 0)
    _paso(inc_id, "Pruebas marcadas para conservar (denuncia o perito)" if poner
          else "Quitada la marca de conservar las pruebas", True, actor=actor)


def destruir_forense(inc_id, actor="sistema"):
    """Borra la sala y la copia forense de la cuarentena (cuando el caso esta cerrado).
    El almacen es de solo-anadir para los equipos; el borrado se hace desde el propio servidor."""
    inc = obtener(inc_id)
    if not inc:
        return False, "No existe el incidente"
    if inc.get("retencion_legal"):
        # pruebas guardadas para una denuncia o un perito: no se pueden destruir (primero hay que quitar la marca)
        return False, ("Este incidente está marcado como «Conservar para denuncia o perito». Quita antes esa marca "
                       "si de verdad quieres destruir las pruebas.")
    _rmtree(sala_dir(inc_id))
    if EN_CONTENEDOR:
        subprocess.run(["docker", "volume", "rm", "-f", _volumen_sala(inc_id)], capture_output=True, timeout=60)
    snap = inc.get("snapshot_forense")
    if not snap:
        _paso(inc_id, "Sala de análisis eliminada (no había copia forense)", True, actor=actor)
        return True, "Sala eliminada"
    mount = _volumen_boveda()
    repo = os.path.join(mount, "octopus-cuarentena") if mount else ""
    if not repo or not os.path.isdir(repo):
        return False, "No se encuentra el almacén de cuarentena en el servidor"
    env = os.environ.copy()
    env.pop("RESTIC_REPOSITORY", None)
    env["RESTIC_PASSWORD"] = _env("RESTIC_PASSWORD_CUARENTENA") or _env("RESTIC_PASSWORD")
    import mantenimiento as _m
    restic = _m.restic_bin()
    r = subprocess.run([restic, "-r", repo, "forget", snap, "--prune"], env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1800)
    ok = r.returncode == 0
    if ok:
        _set(inc_id, snapshot_forense=None, clave_paquete=None)
    _paso(inc_id, "Copia forense destruida definitivamente" if ok else "No se pudo destruir la copia forense", ok,
          "" if ok else (r.stderr or r.stdout)[-300:], actor=actor, objeto=snap)
    return ok, "Copia forense destruida" if ok else (r.stderr or r.stdout)[-300:]


# ---------------------------------------------------------------------------
# Uso desde la consola del servidor (lo usan las pruebas):
#   python3 incidentes.py ultimo|ver <id>|preparar <id>|liberar <id>|eliminar <id>|limpiar-laboratorio
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import sys
    env_file = os.path.join(BASE_DIR, ".env")
    if os.path.isfile(env_file):
        for raw in open(env_file, encoding="utf-8"):
            if "=" in raw and not raw.lstrip().startswith("#"):
                k, v = raw.strip().split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"'))
    db = os.environ.get("DB_PATH", os.path.join(BASE_DIR, "data", "admin_panel.db"))
    init(db if os.path.isabs(db) else os.path.join(BASE_DIR, db))
    cmd = sys.argv[1] if len(sys.argv) > 1 else "ultimo"
    if cmd == "ultimo":
        lst = listar(1)
        print(json.dumps(lst[0] if lst else {}, default=str))
    elif cmd == "ver":
        print(json.dumps(obtener(int(sys.argv[2])) or {}, default=str))
    elif cmd == "preparar":
        ok, msg = preparar_sala(int(sys.argv[2]))
        print(json.dumps({"ok": ok, "msg": msg, "sospechosos": [a["ruta"] for a in indice(int(sys.argv[2])) if a.get("sospechoso")]}))
    elif cmd == "liberar":
        ok, msg = liberar(int(sys.argv[2]), cerrar=True, notas="cerrado por las pruebas automaticas")
        print(json.dumps({"ok": ok, "msg": msg}))
    elif cmd == "limpiar-laboratorio":
        # Solo para las pruebas: libera y cierra los incidentes que hayan quedado abiertos de ejecuciones anteriores
        conn = _db()
        ids = [r[0] for r in conn.execute("SELECT id FROM incidents WHERE estado != 'cerrado'").fetchall()]
        conn.close()
        res = []
        for i in ids:
            ok, msg = liberar(i, cerrar=True, notas="cerrado al iniciar una nueva bateria de pruebas")
            if not ok:
                _set(i, estado="cerrado", cerrado=datetime.now().isoformat(), notas="cerrado por las pruebas (equipo no accesible)")
            res.append({"id": i, "liberado": ok, "msg": msg})
        print(json.dumps({"ok": True, "cerrados": res}))
    elif cmd == "eliminar":
        ok, msg = eliminar_amenaza(int(sys.argv[2]))
        print(json.dumps({"ok": ok, "msg": msg}))

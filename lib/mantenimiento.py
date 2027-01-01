#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 José Murillo Rajo · OCTOPUS Zero-Touch (ver LICENSE y NOTICE)
"""
OCTOPUS Zero-Touch - Mantenimiento diario del servidor (lo lanza el temporizador octopus-mantenimiento).

  retencion   borra las copias antiguas segun la politica elegida en el panel (por equipo)
  verificar   comprueba la integridad del almacen (y lee una muestra de datos los domingos)
  autocopia   copia de seguridad del PROPIO servidor: base de datos, .env, claves SSH/WireGuard, certificados
              (en el almacen y, si se configura, en un almacen externo OFFSITE_RESTIC_REPOSITORY)
  vigilar     avisa si un equipo lleva demasiado sin copia o si el disco se esta llenando
  probar      prueba de recuperacion: recupera DE VERDAD unos archivos de la ultima copia de cada equipo
              (cada PRUEBA_RECUPERACION_DIAS dias, 7 por defecto).  probar <equipo>  la hace ya
  todo        todo lo anterior (por defecto)
  kit         imprime el kit de recuperacion (claves necesarias para recuperar las copias)

El almacen (rest-server) funciona en modo "solo anadir": los equipos no pueden borrar copias. Por eso
la limpieza se hace aqui, en el servidor, accediendo al repositorio directamente en disco.
"""
from __future__ import annotations

import json
import os
import random
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / "lib"))
ESTADO_FILE = BASE_DIR / "data" / "mantenimiento.json"
PRUEBAS_FILE = BASE_DIR / "data" / "pruebas_recuperacion.json"

POLITICAS = {
    "daily_7": dict(daily=7, weekly=4, monthly=6),
    "daily_30": dict(daily=30, weekly=8, monthly=12),
    "daily_90": dict(daily=90, weekly=26, monthly=24),
    "weekly_4": dict(daily=7, weekly=4, monthly=3),
    "weekly_12": dict(daily=7, weekly=12, monthly=6),
    "monthly_3": dict(daily=7, weekly=4, monthly=3),
    "monthly_12": dict(daily=7, weekly=8, monthly=12),
}


def log(msg: str) -> None:
    print(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {msg}", flush=True)


def leer_env() -> dict:
    env = {}
    f = BASE_DIR / ".env"
    if f.is_file():
        for raw in f.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def db_path(env: dict) -> Path:
    p = env.get("DB_PATH", "./data/admin_panel.db")
    return Path(p) if os.path.isabs(p) else (BASE_DIR / p).resolve()


def _modo_casa() -> bool:
    """¿OCTOPUS vive en el ordenador de una persona? Entonces el mantenimiento tampoco se puede notar."""
    try:
        from config_manager import ConfigManager
        return ConfigManager(str(db_path(leer_env()))).get_config("modo_uso") == "casa"
    except Exception:
        return False


def _discreto():
    try:
        sys.path.insert(0, str(BASE_DIR / "agentes"))
        import octopus_discreto
        return octopus_discreto
    except ImportError:
        return None


def run(cmd, env=None, timeout=6 * 3600):
    # en casa, lo pesado de cada noche (comprobar y limpiar el almacén con restic) va vigilado por el modo discreto:
    # si a esa hora alguien está jugando, va casi parado y no se nota
    if cmd and "restic" in os.path.basename(str(cmd[0])).lower() and _modo_casa() and _discreto():
        return _discreto().ejecutar(list(cmd), env=env, timeout=timeout * 3)
    try:
        return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8" if "restic" in os.path.basename(str(cmd[0] if cmd else "")).lower() else None, errors="replace", env=env, timeout=timeout)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(cmd, 124, "", "tiempo agotado")
    except FileNotFoundError as exc:
        return subprocess.CompletedProcess(cmd, 127, "", str(exc))


def restic_bin() -> str:
    """restic: la carpeta bin de la instalacion (Windows y Mac sin Docker), el PATH o el del contenedor."""
    for carpeta in (os.environ.get("OCTOPUS_BIN"), str(BASE_DIR / "bin")):
        if carpeta:
            for n in ("restic.exe", "restic") if os.name == "nt" else ("restic",):
                if (Path(carpeta) / n).is_file():
                    return str(Path(carpeta) / n)
    return shutil.which("restic") or "/usr/local/bin/restic"


# ---------------------------------------------------------------- acceso al almacen
def volumen_boveda() -> str:
    """Carpeta en disco del volumen del almacen (rest-server)."""
    r = run(["docker", "volume", "ls", "-q"], timeout=30)
    for vol in (r.stdout or "").split():
        if vol.endswith("boveda_data"):
            m = run(["docker", "volume", "inspect", "-f", "{{.Mountpoint}}", vol], timeout=30)
            if m.returncode == 0 and m.stdout.strip():
                return m.stdout.strip()
    return ""


def repo_local(env: dict, cuarentena: bool = False) -> tuple[str, str]:
    """(ruta del repositorio en disco, contrasena). Sin pasar por rest-server (que no deja borrar)."""
    url = env.get("RESTIC_REPOSITORY_CUARENTENA" if cuarentena else "RESTIC_REPOSITORY", "")
    pwd = env.get("RESTIC_PASSWORD_CUARENTENA" if cuarentena else "RESTIC_PASSWORD", "")
    nombre = url.rstrip("/").rsplit("/", 1)[-1] if url else ("octopus-cuarentena" if cuarentena else "octopus-backups")
    base = os.environ.get("OCTOPUS_BOVEDA_DIR") or volumen_boveda()
    if not base:
        return "", pwd
    return os.path.join(base, nombre), pwd


def restic_env(repo: str, pwd: str) -> dict:
    e = dict(os.environ)
    e["RESTIC_REPOSITORY"] = repo
    e["RESTIC_PASSWORD"] = pwd
    e.setdefault("RESTIC_CACHE_DIR", str(Path(os.environ.get("OCTOPUS_DATA", "/var/cache")) / ".cache" / "restic")
                 if os.name == "nt" or os.environ.get("OCTOPUS_NATIVO") else "/var/cache/octopus-restic")
    return e


# ---------------------------------------------------------------- tareas
def politica(env: dict) -> dict:
    nombre = "daily_30"
    try:
        from config_manager import ConfigManager
        nombre = str(ConfigManager(str(db_path(env))).get_config("backup_retention") or nombre).strip('"')
    except Exception:
        pass
    p = dict(POLITICAS.get(nombre, POLITICAS["daily_30"]))
    for clave in ("daily", "weekly", "monthly"):
        v = env.get(f"RETENCION_{clave.upper()}")
        if v and v.isdigit():
            p[clave] = int(v)
    p["nombre"] = nombre
    return p


TAGS_ESPECIALES = {"completa", "bd", "vm", "nube", "servidor", "forense"}


def _json_forget(salida: str | None) -> list:
    """La lista de grupos que devuelve «restic forget --json» (aunque antes haya líneas de aviso)."""
    for linea in reversed((salida or "").strip().splitlines()):
        if linea.lstrip().startswith("["):
            try:
                d = json.loads(linea)
                return d if isinstance(d, list) else []
            except ValueError:
                continue
    return []


def retencion(env: dict) -> dict:
    repo, pwd = repo_local(env)
    if not repo or not os.path.isdir(repo):
        return {"ok": False, "detalle": "No se encuentra el almacen en disco"}
    p = politica(env)
    # cada grupo solo marca lo que sobra (forget) y al final se limpia el almacén UNA vez (prune): limpiar es lo que
    # tarda, y antes se hacía hasta seis veces cada noche
    # las copias normales de carpetas, sin tocar las especiales (bases de datos cada hora, máquinas virtuales, copia
    # completa, nube, servidor, forense), que tienen su propia regla más abajo. Antes esta regla se aplicaba a TODAS
    # y borraba 21 de las 24 copias horarias de cada base de datos (revisión de Antigravity, 29/12/2026): primero se
    # mira qué quitaría (sin quitar nada) y luego se quitan solo las normales.
    cmd = [restic_bin(), "forget", "--group-by", "host,paths", "--keep-last", "3",
           "--keep-daily", str(p["daily"]), "--keep-weekly", str(p["weekly"]), "--keep-monthly", str(p["monthly"]),
           "--dry-run", "--json"]
    r = run(cmd, env=restic_env(repo, pwd))
    if r.returncode != 0:
        if "locked" in (r.stderr or "").lower():
            run([restic_bin(), "unlock"], env=restic_env(repo, pwd), timeout=300)
            r = run(cmd, env=restic_env(repo, pwd))
    borradas = 0
    # primero las copias de BD/VM que un equipo cortó a medias (él no las puede borrar; el servidor sí)
    f_malas = Path(env.get("OCTOPUS_DATA") or os.environ.get("OCTOPUS_DATA") or "/data") / "copias_incompletas.json"
    ids = []
    try:
        malas = json.loads(f_malas.read_text(encoding="utf-8")) if f_malas.is_file() else {}
        ids = sorted({i for lista in malas.values() for i in lista})
        if ids:
            rm = run([restic_bin(), "forget", *ids], env=restic_env(repo, pwd))
            if rm.returncode == 0 or "no matching ID" in (rm.stderr or "") or "not found" in (rm.stderr or "").lower():
                f_malas.unlink(missing_ok=True)
                borradas += len(ids)
    except (OSError, ValueError, AttributeError):
        pass
    if r.returncode == 0:
        quitar = [sn.get("id") for grupo in _json_forget(r.stdout) for sn in (grupo.get("remove") or [])
                  if sn.get("id") and not (set(sn.get("tags") or []) & TAGS_ESPECIALES)
                  and not any(sn["id"].startswith(i[:8]) for i in ids)]
        for i in range(0, len(quitar), 200):
            rq = run([restic_bin(), "forget", *quitar[i:i + 200]], env=restic_env(repo, pwd))
            if rq.returncode != 0:
                r = rq
                break
            borradas += len(quitar[i:i + 200])
    ok = r.returncode == 0
    if ok:
        try:
            borradas += retencion_nube(repo, pwd, p)
        except Exception:
            pass
        # copias completas del equipo (opcionales, ocupan mucho): solo las 2 ultimas y una al mes durante 3 meses
        rc = run([restic_bin(), "forget", "--tag", "completa", "--group-by", "host",
                  "--keep-last", "2", "--keep-monthly", "3", "--json"], env=restic_env(repo, pwd))
        borradas += sum(len(g.get("remove") or []) for g in _json_forget(rc.stdout))
        # bases de datos (pueden ser cada hora): por cada una, las del último día, 14 diarias, 8 semanales y 12 mensuales
        rb = run([restic_bin(), "forget", "--tag", "bd", "--group-by", "host,tags", "--keep-within", "1d",
                  "--keep-daily", "14", "--keep-weekly", "8", "--keep-monthly", "12", "--json"], env=restic_env(repo, pwd))
        borradas += sum(len(g.get("remove") or []) for g in _json_forget(rb.stdout))
        # la copia del propio servidor (una por noche): 14 diarias, 8 semanales y 12 mensuales
        rs = run([restic_bin(), "forget", "--tag", "servidor", "--host", "octopus-servidor", "--group-by", "host",
                  "--keep-daily", "14", "--keep-weekly", "8", "--keep-monthly", "12", "--json"], env=restic_env(repo, pwd))
        borradas += sum(len(g.get("remove") or []) for g in _json_forget(rs.stdout))
        # máquinas virtuales (ocupan mucho): por cada máquina, las 3 últimas, una por semana 4 semanas y una al mes 3 meses
        rv = run([restic_bin(), "forget", "--tag", "vm", "--group-by", "host,tags",
                  "--keep-last", "3", "--keep-weekly", "4", "--keep-monthly", "3", "--json"], env=restic_env(repo, pwd))
        borradas += sum(len(g.get("remove") or []) for g in _json_forget(rv.stdout))
        if borradas:   # solo si se ha quitado alguna copia hay algo que limpiar
            rp = run([restic_bin(), "prune"], env=restic_env(repo, pwd))
            if rp.returncode != 0:
                ok = False
                r = rp
    detalle = (f"Politica {p['nombre']}: {p['daily']} diarias, {p['weekly']} semanales, {p['monthly']} mensuales. "
               f"Copias antiguas borradas: {borradas}") if ok else (r.stderr or r.stdout)[-400:]
    return {"ok": ok, "detalle": detalle}


def verificar(env: dict) -> dict:
    def uno(cuarentena):
        repo, pwd = repo_local(env, cuarentena)
        if not repo or not os.path.isdir(repo):
            return None
        cmd = [restic_bin(), "check"]
        if not cuarentena and datetime.now().weekday() == 6:  # domingos: lee tambien una muestra de los datos
            cmd.append("--read-data-subset=5%")
        r = run(cmd, env=restic_env(repo, pwd))
        return {"repo": os.path.basename(repo), "ok": r.returncode == 0,
                "detalle": "" if r.returncode == 0 else (r.stderr or r.stdout)[-400:]}
    # los dos almacenes (copias y cuarentena) son independientes: se comprueban a la vez
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=2) as ex:
        res = [x for x in ex.map(uno, (False, True)) if x]
    if not res:
        return {"ok": False, "detalle": "No se encuentra el almacen en disco"}
    ok = all(x["ok"] for x in res)
    return {"ok": ok, "detalle": "; ".join(f"{x['repo']}: {'correcto' if x['ok'] else 'ERROR ' + x['detalle']}" for x in res)}


def _copiar_db(origen: Path, destino: Path) -> None:
    src = sqlite3.connect(str(origen))
    dst = sqlite3.connect(str(destino))
    with dst:
        src.backup(dst)
    src.close()
    dst.close()


def autocopia(env: dict) -> dict:
    """Empaqueta lo necesario para reconstruir el servidor y lo guarda con restic."""
    # siempre la MISMA carpeta (dentro de los datos del servidor, que solo leen el sistema y los administradores):
    # con una temporal distinta cada noche, cada copia del servidor era «otra carpeta» y la limpieza no la borraba
    # nunca; y en Windows la temporal la podía leer cualquiera (revisión de Antigravity, 29/12/2026)
    def _vaciar(d):
        # también lo de solo lectura (en Windows rmtree no lo borra y, al día siguiente, «ya existe»)
        def _quitar_solo_lectura(func, ruta, _exc):
            try:
                os.chmod(ruta, 0o700)
                func(ruta)
            except OSError:
                pass
        shutil.rmtree(d, onerror=_quitar_solo_lectura)

    tmp = Path(os.environ.get("OCTOPUS_DATA") or (BASE_DIR / "data")) / "autocopia"
    try:
        if tmp.exists():
            _vaciar(tmp)
        tmp.mkdir(parents=True, exist_ok=True)
    except OSError:              # sin la carpeta de datos (pruebas): una fija en la temporal, siempre la misma
        tmp = Path(tempfile.gettempdir()) / "octopus_autocopia_servidor"
        if tmp.exists():
            _vaciar(tmp)
        tmp.mkdir(parents=True, exist_ok=True)
    os.chmod(tmp, 0o700)
    try:
        dest = tmp / "servidor"
        dest.mkdir(exist_ok=True)
        db = db_path(env)
        if db.is_file():
            _copiar_db(db, dest / db.name)
            # la clave que cifra los códigos del móvil, los destinos, las contraseñas de las bases de datos…:
            # sin ella, al reconstruir el servidor nada de eso se podía abrir
            if (db.parent / "dosfa.key").is_file():
                shutil.copy2(db.parent / "dosfa.key", dest / "dosfa.key")
        for rel in (".env", "install/.env", "ansible/config.json", "ansible/wg", "ansible/equipos.ini", "data/tls",
                    "data/tunel", "data/dosfa.key"):
            src = BASE_DIR / rel
            if src.is_dir():
                shutil.copytree(src, dest / rel, dirs_exist_ok=True)
            elif src.is_file():
                (dest / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dest / rel)
        try:   # la clave con la que el servidor firma los paquetes para la policía (que siga siendo la misma)
            import custodia
            clave_f = custodia.ruta_clave_firma()
            if clave_f.is_file():
                (dest / "forense").mkdir(exist_ok=True)
                shutil.copy2(clave_f, dest / "forense" / clave_f.name)
        except Exception:
            pass
        ssh = Path(os.environ.get("OCTOPUS_DATA", "/data")) / "ssh"   # en el contenedor, la misma que /root/.ssh
        try:
            for f in ssh.glob("octopus_ed25519*"):
                (dest / "ssh").mkdir(exist_ok=True)
                shutil.copy2(f, dest / "ssh" / f.name)
        except OSError:  # sin permiso o sin carpeta: la copia del servidor se hace igual, sin las claves SSH
            pass
        r = run(["docker", "volume", "ls", "-q"], timeout=30)
        for vol in (r.stdout or "").split():
            if vol.endswith("wg_data"):
                m = run(["docker", "volume", "inspect", "-f", "{{.Mountpoint}}", vol], timeout=30).stdout.strip()
                if m and os.path.isdir(m):
                    shutil.copytree(m, dest / "wireguard", dirs_exist_ok=True)
        (dest / "LEEME.txt").write_text(
            "Copia del servidor OCTOPUS. Para reconstruirlo: instala OCTOPUS en un servidor nuevo, para los servicios,\n"
            "copia aqui .env, ansible/, data/ y la base de datos en su sitio, las claves ssh/ en /root/.ssh y wireguard/\n"
            "en el volumen wg_data, y vuelve a ejecutar el instalador. Detalle en PRODUCCION.md.\n", encoding="utf-8")
        destinos = []
        repo, pwd = repo_local(env)
        if repo and os.path.isdir(repo):
            destinos.append(("almacen local", repo, pwd))
        if env.get("OFFSITE_RESTIC_REPOSITORY") and env.get("OFFSITE_RESTIC_PASSWORD"):
            destinos.append(("almacen externo", env["OFFSITE_RESTIC_REPOSITORY"], env["OFFSITE_RESTIC_PASSWORD"]))
        if not destinos:
            return {"ok": False, "detalle": "No hay donde guardar la copia del servidor"}
        partes, ok, local_ok = [], True, False
        for nombre, rp, pw in destinos:
            e = restic_env(rp, pw)
            for k in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "B2_ACCOUNT_ID", "B2_ACCOUNT_KEY"):
                if env.get("OFFSITE_" + k) and nombre == "almacen externo":
                    e[k] = env["OFFSITE_" + k]
            if run([restic_bin(), "cat", "config"], env=e, timeout=300).returncode != 0:
                run([restic_bin(), "init"], env=e, timeout=600)
            copiar_todo = (nombre == "almacen externo" and local_ok and
                           env.get("OFFSITE_COPIAR_EQUIPOS", "si").lower() not in ("no", "0", "false"))
            if copiar_todo:
                # al externo va TODO el almacen (copias de los equipos y la del servidor recien hecha)
                c = copiar_equipos_externo(env, e)
                ok = ok and c["ok"]
                partes.append(f"almacen externo: {c['detalle']}")
                continue
            r = run([restic_bin(), "backup", str(dest), "--host", "octopus-servidor", "--tag", "servidor"], env=e)
            ok = ok and r.returncode == 0
            if nombre == "almacen local":
                local_ok = r.returncode == 0
            partes.append(f"{nombre}: {'correcta' if r.returncode == 0 else 'ERROR ' + (r.stderr or '')[-200:]}")
            if r.returncode == 0 and nombre == "almacen externo":
                run([restic_bin(), "forget", "--prune", "--host", "octopus-servidor", "--keep-daily", "14",
                     "--keep-weekly", "8", "--keep-monthly", "12"], env=e)
        if not env.get("OFFSITE_RESTIC_REPOSITORY"):
            partes.append("sin almacen externo (recomendado: configuralo con " + ("octopus.ps1 ajustes" if os.name == "nt" else "sudo bash octopus.sh ajustes") + " - ver PRODUCCION.md)")
        return {"ok": ok, "detalle": "; ".join(partes)}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def copiar_equipos_externo(env: dict, e_externo: dict) -> dict:
    """Copia al almacen externo las copias de los equipos que aun no esten alli (restic copy solo envia lo
    nuevo) y aplica alli la misma politica de limpieza. Asi, si se pierde el disco del servidor, el historial
    de copias de los equipos sigue en el almacen externo."""
    repo, pwd = repo_local(env)
    if not repo or not os.path.isdir(repo):
        return {"ok": False, "detalle": "no se encuentra el almacen local"}
    e = dict(e_externo)
    e["RESTIC_FROM_REPOSITORY"] = repo
    e["RESTIC_FROM_PASSWORD"] = pwd
    r = run([restic_bin(), "copy"], env=e)
    if r.returncode != 0 and "locked" in (r.stderr or "").lower():
        run([restic_bin(), "unlock"], env=e, timeout=300)
        r = run([restic_bin(), "copy"], env=e)
    if r.returncode != 0:
        return {"ok": False, "detalle": "ERROR " + (r.stderr or r.stdout or "")[-200:]}
    nuevas = sum(1 for l in (r.stdout or "").splitlines() if l.strip().startswith("snapshot") and "saved" in l)
    p = politica(env)
    run([restic_bin(), "forget", "--prune", "--group-by", "host,paths", "--keep-last", "3",
         "--keep-daily", str(p["daily"]), "--keep-weekly", str(p["weekly"]), "--keep-monthly", str(p["monthly"])], env=e)
    return {"ok": True, "detalle": f"todas las copias al dia ({nuevas} nuevas)"}


def vigilar(env: dict) -> dict:
    avisos = []
    base = os.environ.get("OCTOPUS_BOVEDA_DIR") or volumen_boveda()
    uso = None
    if base and os.path.isdir(base):
        du = shutil.disk_usage(base)
        uso = round(du.used * 100 / du.total, 1)
        limite = float(env.get("ALERTA_DISCO_PORCENTAJE", "85"))
        if uso >= limite:
            avisos.append(f"El disco del almacen esta al {uso}% (quedan {du.free // 2**30} GB). Que hacer: amplia el "
                          f"disco del servidor o guarda menos copias antiguas (Ajustes > Programacion de copias)")
    horas = float(env.get("ALERTA_SIN_COPIA_HORAS", "26"))
    repo, pwd = repo_local(env)
    ultimas = {}
    if repo and os.path.isdir(repo):
        r = run([restic_bin(), "snapshots", "--json", "--no-lock"], env=restic_env(repo, pwd), timeout=600)
        try:
            for s in json.loads(r.stdout or "[]"):
                t = datetime.fromisoformat(s["time"][:19]).replace(tzinfo=timezone.utc)
                if s.get("hostname") not in ultimas or t > ultimas[s["hostname"]]:
                    ultimas[s["hostname"]] = t
        except (ValueError, KeyError, TypeError):
            pass
    sin_copia = []
    try:
        conn = sqlite3.connect(str(db_path(env)))
        equipos = list(conn.execute("SELECT hostname, notes FROM systems"))
        conn.close()
    except sqlite3.Error:
        equipos = []
    ahora = datetime.now(timezone.utc)
    for h, notas in equipos:
        # limite propio del equipo (se elige en su ficha del panel) o el general
        limite = horas
        try:
            limite = float((json.loads(notas or "{}") or {}).get("horas_sin_copia") or horas)
        except (ValueError, TypeError, AttributeError):
            pass
        t = ultimas.get(h)
        if t is None or (ahora - t).total_seconds() > limite * 3600:
            sin_copia.append(f"{h} ({'nunca' if t is None else 'hace ' + str(int((ahora - t).total_seconds() // 3600)) + ' h'})")
    if sin_copia:
        avisos.append(f"Equipos sin copia reciente: {', '.join(sin_copia)}. Que hacer: comprueba que estan "
                      f"encendidos y conectados; en el panel, entra en el equipo y pulsa 'Hacer copia ahora'")
    disco_lleno = uso is not None and uso >= float(env.get("ALERTA_DISCO_PORCENTAJE", "85"))
    return {"ok": not avisos, "detalle": "; ".join(avisos) or "Todo en orden", "uso_disco": uso,
            "sin_copia": sin_copia, "disco_lleno": disco_lleno}


# ---------------------------------------------------------------- prueba de recuperacion
def leer_pruebas() -> dict:
    """{equipo_en_minusculas: {ok, fecha, copia, copia_fecha, archivos, total, detalle}}"""
    try:
        return json.loads(PRUEBAS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _guardar_prueba(host: str, res: dict) -> None:
    datos = leer_pruebas()
    datos[host.lower()] = res
    PRUEBAS_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = PRUEBAS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(datos, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(PRUEBAS_FILE)


def probar_equipo(env: dict, host: str, muestra: int = 5) -> dict:
    """Recupera de verdad unos archivos de la ultima copia de `host` en una carpeta temporal del servidor y
    comprueba que salen completos (restic --verify vuelve a leer y comparar cada archivo recuperado)."""
    inicio = time.time()
    res = {"ok": False, "fecha": datetime.now().astimezone().isoformat(timespec="seconds"), "copia": "",
           "copia_fecha": "", "archivos": 0, "total": 0, "detalle": ""}

    def fin(ok: bool, detalle: str, guardar: bool = True) -> dict:
        res.update(ok=ok, detalle=detalle, segundos=round(time.time() - inicio))
        if guardar:  # "aun no hay copias" no es una prueba fallida: no se guarda
            _guardar_prueba(host, res)
        return res

    repo, pwd = repo_local(env)
    if not repo or not os.path.isdir(repo):
        return fin(False, "No se encuentra el almacen en disco")
    e = restic_env(repo, pwd)
    r = run([restic_bin(), "snapshots", "--json", "--no-lock", "--host", host], env=e, timeout=600)
    try:
        copias = [s for s in json.loads(r.stdout or "[]") or []
                  if not {"forense", "completa"} & set(s.get("tags") or [])]
    except ValueError:
        copias = []
    if not copias:
        return fin(False, "Este equipo todavia no tiene copias que probar", guardar=False)
    # mejor una copia de carpetas que la de una máquina virtual (un disco de 30 GB no es «un archivo para probar»)
    normales = [s for s in copias if not {"vm", "bd", "nube"} & set(s.get("tags") or [])]
    solo_vm = not normales
    copias = normales or copias
    ultima = max(copias, key=lambda s: s.get("time") or "")
    res["copia"] = ultima.get("short_id") or ultima.get("id", "")[:8]
    res["copia_fecha"] = ultima.get("time") or ""
    try:
        dia = datetime.fromisoformat(res["copia_fecha"][:19]).replace(tzinfo=timezone.utc).astimezone().strftime("%d/%m/%Y")
    except ValueError:
        dia = res["copia_fecha"][:10]
    r = run([restic_bin(), "ls", "--json", "--no-lock", ultima["id"]], env=e, timeout=1800)
    candidatos = []
    for linea in (r.stdout or "").splitlines():
        try:
            n = json.loads(linea)
        except ValueError:
            continue
        ruta = n.get("path") or ""
        # archivos con datos y de tamano razonable; sin caracteres que restic trataria como comodines
        if n.get("type") == "file" and 0 < (n.get("size") or 0) <= 50 * 2**20 and not any(c in ruta for c in "*?[]\\"):
            candidatos.append((ruta, n["size"]))
    if not candidatos:
        if solo_vm:        # no es un fallo: solo hay discos grandes de máquinas virtuales (revisiones 12 y 13)
            return fin(True, f"Copia de las máquinas virtuales del {dia}: está en el almacén (sus discos son grandes "
                             "y se comprueban al recuperarlas)")
        return fin(False, "La ultima copia no tiene archivos que se puedan probar")
    elegidos = random.sample(candidatos, min(muestra, len(candidatos)))
    # para medir la velocidad de verdad hace falta recuperar algo de tamaño: se añaden archivos hasta unos 64 MB
    resto = [c for c in candidatos if c not in elegidos]
    random.shuffle(resto)
    while resto and sum(t for _, t in elegidos) < 64 * 2**20 and len(elegidos) < muestra + 20:
        elegidos.append(resto.pop())
    res["total"] = len(elegidos)
    tmp = tempfile.mkdtemp(prefix="octopus_prueba_")
    try:
        cmd = [restic_bin(), "restore", ultima["id"], "--no-lock", "--target", tmp, "--verify"]
        for ruta, _ in elegidos:
            cmd += ["--include", ruta]
        t0 = time.time()
        r = run(cmd, env=e, timeout=3600)
        segundos_restore = max(time.time() - t0, 0.5)
        bien = 0
        mal = []
        for ruta, tam in elegidos:
            f = Path(tmp) / ruta.lstrip("/")
            if f.is_file() and f.stat().st_size == tam:
                bien += 1
            else:
                mal.append(ruta)
        res["archivos"] = bien
        if r.returncode != 0 or mal:
            motivo = (r.stderr or r.stdout or "").strip().splitlines()[-1:] or [""]
            return fin(False, f"Se recuperaron {bien} de {len(elegidos)} archivos. "
                              f"Fallaron: {', '.join(mal[:3]) or motivo[0][:200]}")
        # cuánto tardaría recuperar el equipo entero: lo que ocupa esa copia / la velocidad medida (con unos pocos KB,
        # p. ej. el .vbox de una máquina virtual, la medida sale disparatada: no se mide; revisión 13)
        if solo_vm and sum(t for _, t in elegidos) < 5 * 2**20:
            return fin(True, f"Recuperados y comprobados {bien} archivos de la copia del {dia}")
        res["velocidad"] = round(sum(t for _, t in elegidos) / segundos_restore)
        st = run([restic_bin(), "stats", "--json", "--no-lock", "--mode", "restore-size", ultima["id"]],
                 env=e, timeout=1800)
        try:
            res["bytes_total"] = int(json.loads(st.stdout or "{}").get("total_size") or 0)
        except (ValueError, TypeError):
            res["bytes_total"] = 0
        if st.returncode != 0 or not res["bytes_total"]:
            # la prueba ha ido bien, pero no se sabe cuánto tardaría recuperarlo entero (aviso OCT-EQ-07)
            res["medida_error"] = ((st.stderr or st.stdout or "").strip().splitlines() or ["restic no respondió"])[-1][:200]
        return fin(True, f"Recuperados y comprobados {bien} archivos de la copia del {dia}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def prueba_recuperacion(env: dict, forzar: bool = False) -> dict:
    """Prueba cada equipo si su ultima prueba tiene mas de PRUEBA_RECUPERACION_DIAS dias (7 por defecto)."""
    dias = float(env.get("PRUEBA_RECUPERACION_DIAS", "7"))
    try:
        conn = sqlite3.connect(str(db_path(env)))
        equipos = [r[0] for r in conn.execute("SELECT hostname FROM systems ORDER BY hostname")]
        conn.close()
    except sqlite3.Error:
        equipos = []
    previas = leer_pruebas()
    ahora = datetime.now().astimezone()
    partes, fallos, hechas = [], [], 0
    for h in equipos:
        p = previas.get(h.lower())
        if p and not forzar:
            try:
                if (ahora - datetime.fromisoformat(p["fecha"])).total_seconds() < dias * 86400 - 3600:
                    continue
            except (KeyError, ValueError, TypeError):
                pass
        r = probar_equipo(env, h)
        if r["detalle"].startswith("Este equipo todavia no tiene copias"):
            continue
        hechas += 1
        partes.append(f"{h}: {'correcta' if r['ok'] else 'FALLO - ' + r['detalle']}")
        if not r["ok"]:
            fallos.append(h)
    if not hechas:
        return {"ok": True, "detalle": f"No tocaba ninguna prueba (se hacen cada {int(dias)} dias)"}
    return {"ok": not fallos, "detalle": "; ".join(partes)}


def kit(env: dict) -> str:
    """Texto con lo imprescindible para recuperar las copias si se pierde el servidor."""
    return f"""OCTOPUS Zero-Touch - KIT DE RECUPERACION
Generado: {datetime.now():%Y-%m-%d %H:%M}

GUARDA ESTE DOCUMENTO FUERA DEL SERVIDOR (gestor de contrasenas, caja fuerte, papel).
Sin la clave de copias, NADIE puede recuperar las copias de seguridad: ni tu, ni un atacante, ni el soporte.

Clave de las copias (restic) ..... {env.get('RESTIC_PASSWORD', '')}
Clave de la cuarentena ........... {env.get('RESTIC_PASSWORD_CUARENTENA', '')}
Usuario del almacen .............. {env.get('REST_USER', '')}
Contrasena del almacen ........... {env.get('REST_PASSWORD', '')}
Almacen externo .................. {env.get('OFFSITE_RESTIC_REPOSITORY') or '(no configurado)'}
Clave del almacen externo ........ {env.get('OFFSITE_RESTIC_PASSWORD') or '(no configurado)'}

Recuperar archivos sin el servidor OCTOPUS (desde cualquier equipo con restic instalado):
  1. Copia la carpeta del almacen (volumen octopus_boveda, o install_boveda_data si vienes de la v1;
     subcarpeta octopus-backups) o usa el almacen externo.
  2. restic -r <ruta-al-almacen> snapshots              (pide la clave de las copias)
  3. restic -r <ruta-al-almacen> restore latest --host <equipo> --target <carpeta>

Reconstruir el servidor:  sudo bash octopus.sh recuperar-servidor <almacen>  (PRODUCCION.md, "Si se pierde el servidor").
"""


def guardar_estado(resultados: dict) -> None:
    ESTADO_FILE.parent.mkdir(parents=True, exist_ok=True)
    data = {"fecha": datetime.now().astimezone().isoformat(timespec="seconds"), "resultados": resultados,
            "ok": all(r.get("ok") for r in resultados.values())}
    tmp = ESTADO_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(ESTADO_FILE)


def leer_estado() -> dict:
    try:
        return json.loads(ESTADO_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def avisar(env: dict, texto: str) -> None:
    try:
        from config_manager import ConfigManager
        from notifications import NotificationManager
        from telegram_integration import TelegramIntegration
        cm = ConfigManager(str(db_path(env)))
        NotificationManager(cm).send_alert("mantenimiento", texto)
        TelegramIntegration(cm).send_alert("mantenimiento", texto)
    except Exception as exc:
        log(f"No se pudo enviar el aviso: {exc}")


NOMBRES = {"retencion": "Limpieza de copias antiguas", "verificar": "Comprobacion del almacen",
           "autocopia": "Copia del propio servidor", "vigilar": "Vigilancia",
           "probar": "Prueba de recuperacion", "copia_nube": "Copia de la nube (365/Google)", "informe": "Informe mensual",
           "indices": "Indices para buscar al momento"}

# Que hacer cuando falla cada tarea (va en el aviso por correo/Telegram y en el panel)
QUE_HACER = {
    "retencion": "Comprueba que el disco del servidor no esta lleno. Si se repite, avisa al tecnico.",
    "verificar": "El almacen de copias puede estar danado. No borres nada, revisa el disco del servidor y avisa al "
                 "tecnico. Si tienes almacen externo, tus copias siguen alli.",
    "autocopia": "Comprueba el espacio en disco y, si usas almacen externo, la conexion a Internet y sus claves.",
    "probar": "Una copia no se ha podido recuperar bien. Haz una copia nueva de ese equipo y vuelve a probar "
              "desde su ficha en el panel ('Probar recuperacion ahora').",
}


def indices(env: dict) -> dict:
    """Índices de archivos de las últimas copias de cada equipo (buscar y explorar al momento en el panel).
    Si falla no pasa nada: el panel busca como siempre (con restic), solo que más despacio."""
    repo, pwd = repo_local(env)
    if not repo or not os.path.isdir(repo):
        return {"ok": True, "detalle": "No hay almacén en disco: nada que preparar"}
    e = restic_env(repo, pwd)
    r = run([restic_bin(), "snapshots", "--json", "--no-lock"], env=e, timeout=600)
    if r.returncode != 0:
        return {"ok": True, "detalle": "No se ha podido leer la lista de copias: se prepararán al buscar"}
    por_equipo: dict = {}
    for c in sorted(json.loads(r.stdout or "[]") or [], key=lambda c: c.get("time") or "", reverse=True):
        por_equipo.setdefault((c.get("hostname") or "").lower(), []).append(
            {"id": c.get("short_id") or c.get("id", "")[:8], "tags": c.get("tags") or []})
    import indice
    return indice.mantener(por_equipo, restic_bin(), e, subprocess)


def copia_nube(env: dict) -> dict:
    """Copia de Microsoft 365 / Google al almacen, si esta activada y toca (segun la programacion del panel)."""
    try:
        import config_manager, dosfa, copia_nube as _cn, funciones
    except ImportError:
        return {"ok": True, "detalle": "copia de la nube no disponible"}
    db = str(db_path(env))
    cm = config_manager.ConfigManager(db); funciones.usar(cm)
    if not funciones.activa("copia_nube") or not cm.get_config("nube_activa"):
        return {"ok": True, "detalle": "copia de la nube desactivada"}
    cif = cm.get_config("nube_cifrada")
    if not cif:
        return {"ok": True, "detalle": "copia de la nube sin configurar"}
    # cada cuanto
    marca = Path(os.environ.get("OCTOPUS_DATA", "/data")) / "nube" / "ultima.txt"
    try:
        dias = float(cm.get_config("nube_dias") or 1)
        ultima = datetime.fromisoformat(marca.read_text().strip())
        from datetime import timezone as _tz
        if (datetime.now(_tz.utc) - ultima).total_seconds() < dias * 86400 - 3600:
            return {"ok": True, "detalle": "copia de la nube: todavia no toca"}
    except (OSError, ValueError):
        pass
    try:
        cfg = json.loads(dosfa.descifrar(db, cif))
    except Exception as exc:
        return {"ok": False, "detalle": f"no se pudieron leer las credenciales de la nube: {exc}"}
    r = _cn.copiar(env, cfg)
    # «parcial» (un servicio falló) también se avisa: si no, un buzón sin copiar pasaba desapercibido
    return {"ok": r.get("status") == "success",
            "detalle": "; ".join(r.get("pasos", [])[-3:]) or r.get("message", "")}


def retencion_nube(repo, pwd, p):
    rn = run([restic_bin(), "forget", "--tag", "nube", "--host", "octopus-nube",
              "--keep-last", "3", "--keep-daily", str(p["daily"]), "--keep-weekly", str(p["weekly"]),
              "--keep-monthly", str(p["monthly"]), "--json"], env=restic_env(repo, pwd))
    try:
        return sum(len(g.get("remove") or []) for g in _json_forget(rn.stdout))
    except (ValueError, IndexError, AttributeError):
        return 0


def main(argv: list[str]) -> int:
    env = leer_env()
    cmd = argv[1] if len(argv) > 1 else "todo"
    if cmd == "kit":
        print(kit(env))
        return 0
    if cmd == "probar" and len(argv) > 2:
        r = probar_equipo(env, argv[2])
        print(json.dumps(r, ensure_ascii=False))
        return 0 if r["ok"] else 1
    tareas = {"retencion": retencion, "verificar": verificar, "autocopia": autocopia, "vigilar": vigilar,
              "probar": prueba_recuperacion, "copia_nube": copia_nube, "indices": indices}
    elegidas = list(tareas) if cmd == "todo" else [cmd]
    if any(t not in tareas for t in elegidas):
        print(__doc__)
        return 2
    import avisos as _av
    import banderines as _b
    resultados = {}
    _b.marcar("mantenimiento", f"Empieza el mantenimiento ({cmd})")
    for t in elegidas:
        log(f"{NOMBRES[t]}...")
        _b.marcar("mantenimiento", f"{NOMBRES[t]}...")
        inicio = time.time()
        try:
            resultados[t] = tareas[t](env)
        except Exception as exc:  # una tarea no debe impedir las demas
            resultados[t] = {"ok": False, "detalle": f"error inesperado: {exc}"}
        resultados[t]["segundos"] = round(time.time() - inicio)
        if not resultados[t]["ok"]:
            resultados[t]["codigo"] = _av.codigo_mantenimiento(t, resultados[t])
        log(f"  {'OK ' if resultados[t]['ok'] else 'MAL'} {resultados[t]['detalle']}")
        _b.marcar("mantenimiento", f"{NOMBRES[t]}: {resultados[t]['detalle']} ({resultados[t]['segundos']} s)",
                  codigo=resultados[t].get("codigo"), nivel="ok" if resultados[t]["ok"] else "error")
    # versiones nuevas: cada OCTOPUS_ACTUALIZACIONES_DIAS dias (2 por defecto); tambien con el boton del panel
    try:
        dias_act = float(env.get("OCTOPUS_ACTUALIZACIONES_DIAS", "2"))
    except ValueError:
        dias_act = 2
    previa = _av.leer_actualizacion().get("fecha")
    toca_act = True
    if previa:
        try:
            toca_act = (datetime.now().astimezone() - datetime.fromisoformat(previa)).total_seconds() > dias_act * 86400 - 3600
        except ValueError:
            toca_act = True
    if cmd == "todo" and toca_act:
        act = _av.comprobar_actualizacion()
        _b.marcar("mantenimiento", f"Actualizaciones: {act.get('detalle')}",
                  codigo="OCT-ACT-01" if act.get("hay_nueva") else None)
    if cmd == "todo":
        # actualizacion automatica (salvo que este en pausa en Ajustes -> Actualizaciones)
        try:
            import actualizar as _act
            activada = True
            try:
                from config_manager import ConfigManager
                activada = ConfigManager(str(db_path(env))).get_config("actualizar_solo") is not False
            except Exception:
                pass
            # solo de madrugada (el panel se reinicia): si el mantenimiento se lanza de dia, se deja para la noche
            if datetime.now().hour < 7:
                r = _act.pedir_automatica(dict(_av.leer_actualizacion() or {}, casa=_modo_casa()), activada)
            else:
                r = {"pedida": False, "detalle": "no hay versión nueva" if not _av.leer_actualizacion().get("hay_nueva")
                     else "hay versión nueva: si está activada, se instalará sola esta noche"}
            if r["pedida"] or "no hay versión nueva" not in r["detalle"]:
                _b.marcar("actualizacion", f"Automática: {r['detalle']}", nivel="ok" if r["pedida"] else "aviso")
                log(f"Actualizacion automatica: {r['detalle']}")
        except Exception as exc:
            _b.marcar("actualizacion", f"Automática: error inesperado ({exc})", nivel="error")
    if cmd == "todo":
        try:
            import sugerencias
            r = sugerencias.reenviar_pendientes(env)
            if r.get("intentadas"):
                _b.marcar("mantenimiento", f"Sugerencias pendientes: {r['detalle']}")
        except Exception as exc:
            _b.marcar("mantenimiento", f"Sugerencias pendientes: no se pudieron reenviar ({exc})", nivel="aviso")
    # Informe mensual: el dia 1; si no se pudo enviar (sin Internet, correo caido...), se reintenta cada noche
    # hasta el dia 7, para que llegue siempre.
    enviados_f = BASE_DIR / "data" / "informes_enviados.json"
    try:
        enviados = json.loads(enviados_f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        enviados = {}
    if cmd == "todo" and 1 <= datetime.now().day <= 7:
        try:
            import informe
            mes = informe.mes_anterior()
            if mes not in enviados:
                resultados["informe"] = informe.enviar(env, mes)
                if resultados["informe"].get("ok"):
                    enviados[mes] = datetime.now().isoformat(timespec="seconds")
                    enviados_f.write_text(json.dumps(enviados), encoding="utf-8")
                log(f"  Informe mensual: {resultados['informe']['detalle']}")
        except Exception as exc:
            resultados["informe"] = {"ok": False, "detalle": f"error inesperado: {exc}"}
            log(f"  Informe mensual: {resultados['informe']['detalle']}")
    if cmd == "todo":
        guardar_estado(resultados)
    fallos, con_codigo = [], 0
    for k, v in resultados.items():
        if v.get("ok"):
            continue
        if v.get("codigo") or (k == "vigilar" and v.get("sin_copia")):
            # avisos del catalogo: los manda el vigilante del panel (al momento), con su solucion, y arregla solo
            # lo que no tiene riesgo; asi no llegan dos mensajes del mismo problema
            con_codigo += 1
        else:
            fallos.append(f"{NOMBRES[k]}: {v['detalle']}" + (f"\n  Que hacer: {QUE_HACER[k]}" if k in QUE_HACER else ""))
    _b.marcar("mantenimiento", "Mantenimiento terminado " + ("con avisos" if fallos or con_codigo else "sin problemas"),
              nivel="aviso" if fallos or con_codigo else "ok")
    if con_codigo:
        try:
            import autoarreglo
            autoarreglo.despertar()
        except Exception as exc:
            log(f"No se pudo avisar al vigilante: {exc}")
    if fallos:
        avisar(env, "Mantenimiento del servidor OCTOPUS:\n\n" + "\n\n".join(fallos))
    return 0 if not (fallos or con_codigo) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))

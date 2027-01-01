#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 José Murillo Rajo · OCTOPUS Zero-Touch (ver LICENSE y NOTICE)
# Marca de autoría en base64 (se lee con `base64 -d`):
#   T0NUT1BVUyBaZXJvLVRvdWNoIC0gY3JlYWRvIHBvciBKb3PDqSBNdXJpbGxvIFJham8gKGh0dHBzOi8vZ2l0aHViLmNvbS9q
#   b3NlbXVyYWpvL09DVE9QVVMpLCAyMDI2LiBTb2Z0d2FyZSBsaWJyZSBBR1BMLTMuMC1vci1sYXRlcjogZXN0YSBhdHJpYnVj
#   acOzbiBkZWJlIGNvbnNlcnZhcnNlIChMSUNFTlNFLCBzZWNjacOzbiA3LmI7IHZlciBOT1RJQ0UpLg==
"""OCTOPUS Zero-Touch - agente portable (Windows, Linux, macOS).

Pensado para empaquetarse con PyInstaller: el usuario final no instala Python.
"""
from __future__ import annotations

import base64
import fnmatch
import hashlib
import hmac
import http.server
import ipaddress
import json
import threading
import os
import platform
import re
import shutil
import signal
import socket
import socketserver
import stat
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

PORT = int(os.environ.get("OCTOPUS_AGENT_PORT", "9999"))
AGENT_VERSION = "3.4"
SYSTEM = platform.system().lower()


class CandadoCopia:
    """Una sola copia a la vez en el equipo, aunque la pidan dos programas distintos.

    Antes era solo un candado dentro del agente: la copia que lanza el instalador (`--copia`, otro proceso) y la que
    hace el agente al arrancar se ponían a copiar lo mismo a la vez, y cada una frenaba a la otra. Ahora, además, se
    bloquea un archivo pequeño junto al registro: si otro proceso ya lo tiene, esta copia no empieza. El sistema lo
    suelta solo si el proceso se muere, así que nunca se queda atascado."""

    def __init__(self, nombre: str):
        self._hilo = threading.Lock()
        self._nombre = nombre
        self._fh = None

    def ruta(self) -> Path:
        return log_file().parent / self._nombre

    def acquire(self, blocking: bool = False, espera: float = 0) -> bool:
        """espera > 0: si hay otra copia, esperar hasta esos segundos a que acabe (lo que pide el panel no se pierde)."""
        fin = time.monotonic() + espera
        while True:
            if self._coger(blocking):
                return True
            if time.monotonic() >= fin:
                return False
            time.sleep(2)

    def _coger(self, blocking: bool) -> bool:
        if not self._hilo.acquire(blocking=blocking):
            return False
        try:
            fh = open(self.ruta(), "a+b")
        except OSError:
            return True              # sin sitio para el archivo: al menos el candado de dentro del agente
        try:
            if SYSTEM == "windows":
                import msvcrt
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            fh.close()
            self._hilo.release()
            return False
        self._fh = fh
        return True

    def release(self) -> None:
        fh, self._fh = self._fh, None
        if fh is not None:
            try:
                if SYSTEM == "windows":
                    import msvcrt
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
            fh.close()
        self._hilo.release()


_BACKUP_LOCK = CandadoCopia("copia.candado")
ESPERA_ORDEN = 1800   # una copia pedida desde el panel espera hasta 30 min a que acabe la que está en marcha
_BD_LOCK = CandadoCopia("copia_bd.candado")   # las copias de bases de datos van aparte: no esperan a una copia larga


def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def config_candidates() -> list[Path]:
    base = app_dir()
    paths = [
        Path(os.environ["OCTOPUS_CONFIG"]) if os.environ.get("OCTOPUS_CONFIG") else None,
        Path("/etc/octopus/config.json"),
        Path("/Library/Application Support/Octopus/config.json"),
        Path(os.environ.get("PROGRAMDATA", "C:\\ProgramData")) / "Octopus" / "config.json",
        Path(os.environ.get("PROGRAMFILES", "C:\\Program Files")) / "Octopus" / "config.json",
        base / "config.json",
        base.parent / "config.json",
    ]
    return [p for p in paths if p is not None]


def log_file() -> Path:
    if SYSTEM == "windows":
        d = Path(os.environ.get("PROGRAMDATA", "C:\\ProgramData")) / "Octopus"
    elif SYSTEM == "darwin":
        d = Path("/Library/Logs/Octopus")
    else:
        d = Path("/var/log/octopus")
    try:
        d.mkdir(parents=True, exist_ok=True)
        return d / "agent.log"
    except OSError:
        return app_dir() / "zerotouch_agent.log"


def log(message: str) -> None:
    line = f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {message}"
    try:
        with open(log_file(), "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        pass
    try:
        print(line, flush=True)
    except (UnicodeEncodeError, OSError, ValueError, AttributeError):
        # consola de Windows sin UTF-8 (tildes, flechas…): el registro ya está escrito; nunca debe romper nada
        # (visto en el portátil de pruebas: un «→» en un mensaje cortaba la búsqueda del servidor)
        try:
            print(line.encode("ascii", "replace").decode("ascii"), flush=True)
        except Exception:
            pass


def load_config() -> dict:
    for path in config_candidates():
        try:
            if path.is_file():
                with open(path, encoding="utf-8-sig") as fh:
                    data = json.load(fh)
                data["_config_path"] = str(path)
                return data
        except Exception as exc:
            log(f"Config ilegible {path}: {exc}")
    return {
        "ip_cerebro": os.environ.get("OCTOPUS_CEREBRO", "127.0.0.1"),
        "password_restic": os.environ.get("RESTIC_PASSWORD", "CHANGEME"),
        "minio_port": 9000,
        "bucket": "octopus-backups",
        "backup_paths": [],
        "agent_token": os.environ.get("OCTOPUS_AGENT_TOKEN", ""),
    }


def restic_bin() -> str:
    try:
        elegido = load_config().get("restic_bin")
    except Exception:
        elegido = None
    if elegido and Path(elegido).is_file():
        return str(elegido)
    bundled = app_dir() / ("restic.exe" if SYSTEM == "windows" else "restic")
    if not bundled.is_file() and getattr(sys, "_MEIPASS", None):
        bundled = Path(sys._MEIPASS) / bundled.name
    if bundled.is_file():
        return str(bundled)
    found = shutil.which("restic")
    return found or str(bundled)


def destino() -> dict:
    """Destino de copia elegido en el panel para este equipo (vacío = el almacén del servidor OCTOPUS)."""
    d = AJUSTES_SERVIDOR.get("destino")
    return d if isinstance(d, dict) and d.get("repo") and d.get("password") else {}


_red_conectada: dict = {}


def conectar_red(ruta: str, red: dict | None) -> None:
    """Carpeta de red con usuario y contraseña (Windows): el agente es SYSTEM y, en una red de casa, Windows no le deja
    entrar en la carpeta de otro ordenador sin ellos. Se conecta una vez (hasta que se reinicie el equipo)."""
    if SYSTEM != "windows" or not str(ruta).startswith("\\\\") or not isinstance(red, dict) or not red.get("usuario"):
        return
    partes = str(ruta).lstrip("\\").split("\\")
    if len(partes) < 2:
        return
    recurso = "\\\\" + partes[0] + "\\" + partes[1]
    if _red_conectada.get(recurso) == red["usuario"] and os.path.isdir(recurso):
        return
    run_cmd(["net", "use", recurso, "/delete", "/y"], timeout=60)
    r = run_cmd(["net", "use", recurso, str(red.get("clave") or ""), "/user:" + str(red["usuario"]),
                 "/persistent:no"], timeout=120)
    if r.returncode == 0:
        _red_conectada[recurso] = red["usuario"]
    else:
        texto = ((r.stdout or "") + " " + (r.stderr or "")).replace(str(red.get("clave") or "\0"), "***").strip()
        log(f"No se puede entrar en la carpeta de red {recurso} con su usuario: {texto[-200:]}")


def env_destino(d: dict) -> dict:
    """Entorno de restic para copiar DIRECTAMENTE al otro destino (carpeta, S3, otro almacén)."""
    conectar_red(str(d.get("repo") or ""), d.get("red"))
    env = os.environ.copy()
    for k in ("RESTIC_CACERT", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        env.pop(k, None)
    env["RESTIC_REPOSITORY"] = str(d["repo"])
    env["RESTIC_PASSWORD"] = str(d["password"])
    for k, v in (d.get("env") or {}).items():
        env[str(k)] = str(v)
    return env


def restic_env(cfg: dict, central: bool = False) -> dict:
    """Entorno de restic. Si el panel ha elegido otro destino «en lugar de» el servidor, todo va allí (copias,
    listas y recuperaciones); con central=True, siempre al almacén del servidor OCTOPUS."""
    d = destino()
    if d and d.get("modo") == "en_lugar" and not central:
        return env_destino(d)
    env = os.environ.copy()
    ip = cfg.get("ip_cerebro", "127.0.0.1")
    port = cfg.get("minio_port", 9000)
    bucket = cfg.get("bucket", "octopus-backups")
    password = cfg.get("password_restic") or cfg.get("restic_password") or "CHANGEME"
    access = cfg.get("minio_access_key") or "admin"
    secret = cfg.get("minio_secret_key") or password
    env["RESTIC_PASSWORD"] = str(password)
    env["RESTIC_REPOSITORY"] = cfg.get("restic_repository", f"s3:http://{ip}:{port}/{bucket}")
    env["AWS_ACCESS_KEY_ID"] = str(access)
    env["AWS_SECRET_ACCESS_KEY"] = str(secret)
    env["AWS_DEFAULT_REGION"] = cfg.get("aws_region", "us-east-1")
    ca = ca_servidor(cfg)
    if ca:
        env["RESTIC_CACERT"] = ca  # el almacen va por HTTPS con la autoridad propia de OCTOPUS
    return env


def ca_servidor(cfg: dict) -> str | None:
    """Autoridad de certificados de OCTOPUS (viene en la configuracion): el agente solo confia en ella."""
    pem = cfg.get("ca_pem")
    if not pem:
        return None
    ruta = STATE_DIR / "servidor_ca.pem"
    try:
        if not ruta.is_file() or ruta.read_text(encoding="utf-8") != pem:
            STATE_DIR.mkdir(parents=True, exist_ok=True)
            ruta.write_text(pem, encoding="utf-8")
        return str(ruta)
    except OSError:
        return None


def run_cmd(cmd: list[str], env: dict | None = None, timeout: int = 3600) -> subprocess.CompletedProcess:
    # restic escribe siempre en UTF-8; en Windows Python leía con la página de códigos del sistema y las rutas con
    # tildes (p. ej. «Configuración local») salían mal o la salida se perdía entera. Visto en el portátil de pruebas.
    utf8 = bool(cmd) and os.path.basename(str(cmd[0])).lower().startswith("restic")
    try:
        return subprocess.run(cmd, capture_output=True, text=True, env=env, check=False, timeout=timeout,
                              encoding="utf-8" if utf8 else None, errors="replace")
    except subprocess.TimeoutExpired as exc:
        return subprocess.CompletedProcess(cmd, 124, "", f"timeout: {exc}")
    except FileNotFoundError as exc:
        return subprocess.CompletedProcess(cmd, 127, "", f"no encontrado: {exc}")


def agent_host(cfg: dict) -> str:
    """Nombre con el que se etiquetan los snapshots de ESTA maquina (repo compartido)."""
    return str(cfg.get("hostname") or socket.gethostname())


def snapshot_path(path: str) -> str:
    """Ruta tal y como restic la guarda en el snapshot (C:\\x\\y -> /C/x/y en Windows)."""
    p = os.path.abspath(path)
    if SYSTEM == "windows" and len(p) >= 2 and p[1] == ":":
        return "/" + p[0].upper() + p[2:].replace("\\", "/")
    return p


def authorized(handler: http.server.BaseHTTPRequestHandler, cfg: dict) -> bool:
    token = str(cfg.get("agent_token") or "")
    if not token:
        # Sin token configurado solo se aceptan ordenes desde el propio equipo (nunca abierto a la red)
        client = handler.client_address[0].replace("::ffff:", "")
        return client in ("127.0.0.1", "::1")
    header = handler.headers.get("Authorization", "")
    provided = handler.headers.get("X-Octopus-Token", "")
    if header.startswith("Bearer "):
        provided = header.split(" ", 1)[1].strip()
    return hmac.compare_digest(provided.encode(), token.encode())


def source_allowed(handler: http.server.BaseHTTPRequestHandler, cfg: dict) -> bool:
    """Capa extra: solo se aceptan ordenes desde las IPs del cerebro (y desde la propia maquina)."""
    allowed = cfg.get("allowed_sources") or []
    if not allowed:
        return True
    client = handler.client_address[0]
    if client.startswith("::ffff:"):
        client = client[7:]
    for entry in list(allowed) + ["127.0.0.1"]:
        try:
            if ipaddress.ip_address(client) in ipaddress.ip_network(str(entry), strict=False):
                return True
        except ValueError:
            continue
    return False


def _norm(path: str) -> str:
    p = os.path.normpath(os.path.abspath(path))
    return p.lower() if SYSTEM == "windows" else p


def path_protegida(cfg: dict, path: str) -> bool:
    """Solo se puede restaurar/listar dentro de las rutas de las que se hace copia
    (o de cualquier sitio del disco si el equipo tiene la copia completa activada)."""
    return en_rutas_normales(cfg, path) or (bool(AJUSTES_SERVIDOR.get("copia_completa")) and en_copia_completa(path))


def en_rutas_normales(cfg: dict, path: str) -> bool:
    target = _norm(path)
    for base in backup_paths(cfg):
        b = _norm(base)
        if target == b or target.startswith(b.rstrip(os.sep) + os.sep):
            return True
    return False


def en_copia_completa(path: str) -> bool:
    target = _norm(path)
    for base in rutas_completas():
        b = _norm(base)
        if target == b or target.startswith(b.rstrip(os.sep) + os.sep):
            return True
    return False


STATE_DIR = Path(os.environ["OCTOPUS_STATE_DIR"]) if os.environ.get("OCTOPUS_STATE_DIR") else (
    Path(os.environ.get("PROGRAMDATA", "C:\\ProgramData")) / "Octopus" if platform.system() == "Windows"
    else Path("/Library/Application Support/Octopus") if platform.system() == "Darwin" else Path("/var/lib/octopus"))
ISOLATION_FLAG = STATE_DIR / "aislado.json"


def _resolver(nombre: str) -> list[str]:
    try:
        ipaddress.ip_address(nombre)
        return [nombre]
    except ValueError:
        pass
    try:
        return sorted({ai[4][0] for ai in socket.getaddrinfo(nombre, None, socket.AF_INET)})
    except OSError:
        return []


def _allowed_ips(cfg: dict) -> list[str]:
    """Durante un aislamiento solo se puede hablar con el servidor OCTOPUS."""
    ips = []
    for nombre in [cfg.get("servidor"), cfg.get("ip_cerebro"), cfg.get("cerebro_endpoint")]:
        if nombre:
            ips += _resolver(str(nombre))
    ips += [str(x) for x in (cfg.get("isolation_allow") or [])]  # p.ej. gestion del laboratorio
    return list(dict.fromkeys(ips)) or ["127.0.0.1"]


HOSTS_FILE = Path(os.environ.get("SystemRoot", "C:\\Windows")) / "System32" / "drivers" / "etc" / "hosts" \
    if platform.system() == "Windows" else Path("/etc/hosts")
MARCA_HOSTS = "# octopus-aislamiento"


def _fijar_hosts(cfg: dict) -> None:
    """Aislado no hay DNS: se apunta el nombre del servidor en el archivo hosts mientras dure."""
    nombre = str(cfg.get("servidor") or "")
    try:
        ipaddress.ip_address(nombre)
        return
    except ValueError:
        pass
    ips = _resolver(nombre) if nombre else []
    if not ips:
        return
    try:
        texto = HOSTS_FILE.read_text(encoding="utf-8", errors="replace")
        lineas = [l for l in texto.splitlines() if MARCA_HOSTS not in l]
        lineas.append(f"{ips[0]} {nombre} {MARCA_HOSTS}")
        HOSTS_FILE.write_text("\n".join(lineas) + "\n", encoding="utf-8")
    except OSError as exc:
        log(f"No se pudo fijar el servidor en {HOSTS_FILE}: {exc}")


def _quitar_hosts() -> None:
    try:
        texto = HOSTS_FILE.read_text(encoding="utf-8", errors="replace")
        if MARCA_HOSTS in texto:
            HOSTS_FILE.write_text("\n".join(l for l in texto.splitlines() if MARCA_HOSTS not in l) + "\n",
                                  encoding="utf-8")
    except OSError:
        pass


def esta_aislado() -> bool:
    return ISOLATION_FLAG.exists()


def aislar_maquina(cfg: dict) -> dict:
    """Corta toda la red del equipo salvo el servidor OCTOPUS (y el tunel)."""
    log("Aislando maquina")
    ips = _allowed_ips(cfg)
    if cfg.get("simular_aislamiento"):  # solo pruebas automaticas: no se toca el cortafuegos
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        ISOLATION_FLAG.write_text(json.dumps({"desde": datetime.now().isoformat(), "permitido": ips, "simulado": True}))
        log(f"Aislamiento SIMULADO (solo permitido: {ips})")
        return {"status": "success", "message": "Maquina aislada (simulado)", "permitido": ips}
    _fijar_hosts(cfg)
    try:
        if SYSTEM == "windows":
            # En Windows una regla de bloqueo gana a cualquier regla de permitir: se cambia la
            # politica por defecto a bloquear y se permite solo el servidor.
            run_cmd(["netsh", "advfirewall", "firewall", "delete", "rule", "name=Octopus-AllowCerebro"])
            run_cmd(["netsh", "advfirewall", "firewall", "add", "rule", "name=Octopus-AllowCerebro",
                     "dir=out", "action=allow", f"remoteip={','.join(ips)}", "enable=yes"])
            run_cmd(["netsh", "advfirewall", "firewall", "add", "rule", "name=Octopus-AllowCerebroIn",
                     "dir=in", "action=allow", f"remoteip={','.join(ips)}", "enable=yes"])
            r = run_cmd(["netsh", "advfirewall", "set", "allprofiles", "firewallpolicy", "blockinbound,blockoutbound"])
            run_cmd(["netsh", "advfirewall", "set", "allprofiles", "state", "on"])
        elif SYSTEM == "darwin":
            rules = "block all\npass quick on lo0 all\n" + "".join(f"pass quick to {ip}\npass quick from {ip}\n" for ip in ips)
            Path("/etc/octopus_pf.conf").write_text(rules)
            r = run_cmd(["pfctl", "-e", "-f", "/etc/octopus_pf.conf"])
        elif shutil.which("nft"):
            run_cmd(["nft", "delete", "table", "inet", "octopus"])
            allow = " ".join(f"ip daddr {ip} accept;" for ip in ips)
            allow_in = " ".join(f"ip saddr {ip} accept;" for ip in ips)
            ruleset = (
                "table inet octopus {\n"
                "  chain out { type filter hook output priority -10; policy drop;\n"
                f"    oif lo accept; ct state established,related accept; {allow} }}\n"
                "  chain inp { type filter hook input priority -10; policy drop;\n"
                f"    iif lo accept; ct state established,related accept; {allow_in} }}\n"
                "}\n")
            tmp = STATE_DIR / "octopus.nft"
            STATE_DIR.mkdir(parents=True, exist_ok=True)
            tmp.write_text(ruleset)
            r = run_cmd(["nft", "-f", str(tmp)])
        elif shutil.which("iptables"):
            reincorporar_red()
            for chain, hook in (("OCTOPUS_OUT", "OUTPUT"), ("OCTOPUS_IN", "INPUT")):
                run_cmd(["iptables", "-N", chain])
                flag = "-o" if hook == "OUTPUT" else "-i"
                run_cmd(["iptables", "-A", chain, flag, "lo", "-j", "ACCEPT"])
                run_cmd(["iptables", "-A", chain, "-m", "state", "--state", "ESTABLISHED,RELATED", "-j", "ACCEPT"])
                for ip in ips:
                    run_cmd(["iptables", "-A", chain, "-d" if hook == "OUTPUT" else "-s", ip, "-j", "ACCEPT"])
                run_cmd(["iptables", "-A", chain, "-j", "DROP"])
                r = run_cmd(["iptables", "-I", hook, "1", "-j", chain])
        else:
            return {"status": "error", "message": "No hay cortafuegos disponible para aislar"}
        if r.returncode != 0:
            return {"status": "error", "message": r.stderr or r.stdout}
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        ISOLATION_FLAG.write_text(json.dumps({"desde": datetime.now().isoformat(), "permitido": ips}))
        log(f"Maquina aislada (solo permitido: {ips})")
        return {"status": "success", "message": "Maquina aislada", "permitido": ips}
    except Exception as exc:
        log(f"Error aislando: {exc}")
        return {"status": "error", "message": str(exc)}


def reincorporar_red() -> dict:
    log("Reincorporando a la red")
    try:
        if ISOLATION_FLAG.exists() and '"simulado": true' in ISOLATION_FLAG.read_text():
            ISOLATION_FLAG.unlink()
            return {"status": "success", "message": "Maquina reincorporada (simulado)"}
        if SYSTEM == "windows":
            run_cmd(["netsh", "advfirewall", "set", "allprofiles", "firewallpolicy", "blockinbound,allowoutbound"])
            run_cmd(["netsh", "advfirewall", "firewall", "delete", "rule", "name=Octopus-AllowCerebro"])
            run_cmd(["netsh", "advfirewall", "firewall", "delete", "rule", "name=Octopus-AllowCerebroIn"])
            run_cmd(["netsh", "advfirewall", "firewall", "delete", "rule", "name=Octopus-Isolation"])
        elif SYSTEM == "darwin":
            run_cmd(["pfctl", "-d"])
        else:
            if shutil.which("nft"):
                run_cmd(["nft", "delete", "table", "inet", "octopus"])
            if shutil.which("iptables"):
                for chain, hook in (("OCTOPUS_OUT", "OUTPUT"), ("OCTOPUS_IN", "INPUT")):
                    for _ in range(20):  # quitar todas las referencias (con limite por seguridad)
                        if run_cmd(["iptables", "-D", hook, "-j", chain], timeout=10).returncode != 0:
                            break
                    run_cmd(["iptables", "-F", chain])
                    run_cmd(["iptables", "-X", chain])
        try:
            ISOLATION_FLAG.unlink()
        except FileNotFoundError:
            pass
        _quitar_hosts()
        return {"status": "success", "message": "Maquina reincorporada"}
    except Exception as exc:
        return {"status": "error", "message": str(exc)}


# ---------------------------------------------------------------------------
# DETECTOR DE ATAQUES (ransomware / cifrado masivo)
# ---------------------------------------------------------------------------
RANSOM_EXT = {".locked", ".encrypted", ".enc", ".crypt", ".crypted", ".crypto", ".cry", ".lockbit", ".ryk",
              ".wncry", ".wnry", ".wcry", ".cerber", ".locky", ".zepto", ".odin", ".djvu", ".crypz", ".kraken",
              ".conti", ".phobos", ".makop", ".stop", ".pay", ".ransom", ".blackcat", ".hive", ".royal", ".akira",
              ".basta", ".clop", ".8base", ".nokoyawa", ".medusa", ".rhysida", ".play"}
RANSOM_NOTES = ("readme_decrypt", "how_to_decrypt", "decrypt_instructions", "restore_files", "how_to_recover",
                "recover-files", "recover_files", "!readme!", "_readme.txt", "read_me_to_decrypt", "ransom",
                "your_files_are_encrypted", "help_decrypt", "restore-my-files")
_detector_state = {"mtimes": {}, "recent": [], "last_alert": 0.0, "suspended_until": 0.0}
_detector_lock = threading.Lock()


def _entropy(data: bytes) -> float:
    import math
    if not data:
        return 0.0
    counts = [0] * 256
    for b in data:
        counts[b] += 1
    n = len(data)
    return -sum(c / n * math.log2(c / n) for c in counts if c)


_detector_apartes = [0]      # cuántas recuperaciones/imágenes hay en marcha a la vez


def suspender_detector(segundos: int = 120) -> None:
    """Durante una restauracion los cambios son legitimos: no deben disparar alertas. Mientras haya alguna en marcha
    (con detector_apartado), nadie lo despierta antes de tiempo."""
    with _detector_lock:
        hasta = time.time() + segundos
        if _detector_apartes[0] > 0:
            hasta = max(hasta, _detector_state.get("suspended_until", 0))
        _detector_state["suspended_until"] = hasta


def detector_apartado(func):
    """El detector queda apartado TODO lo que dure la función (aunque tarde horas por Wi-Fi), y vuelve 2 min después de
    que termine la ÚLTIMA que haya en marcha, salga bien o mal. Antes, con tiempos fijos, despertaba a mitad de una
    recuperación grande con una falsa alarma, o una corta lo despertaba en mitad de otra larga (revisión de
    Antigravity, 29/12/2026)."""
    import functools

    @functools.wraps(func)
    def envoltura(*a, **k):
        with _detector_lock:
            _detector_apartes[0] += 1
            _detector_state["suspended_until"] = max(_detector_state.get("suspended_until", 0), time.time() + 24 * 3600)
        try:
            return func(*a, **k)
        finally:
            with _detector_lock:
                _detector_apartes[0] = max(0, _detector_apartes[0] - 1)
                if _detector_apartes[0] == 0:
                    _detector_state["suspended_until"] = time.time() + 120
    return envoltura


# ---- archivos señuelo: un archivo trampa oculto en cada carpeta protegida. Nadie lo usa: si cambia o
# desaparece, casi seguro es un ransomware recorriendo las carpetas -> alerta inmediata (sin esperar umbrales).
SENUELOS_FILE = STATE_DIR / "senuelos.json"
_NOMBRE_SENUELO = "~octopus_no_tocar.docx" if SYSTEM == "windows" else ".octopus_no_tocar.docx"


def senuelos_activos(cfg: dict) -> bool:
    return bool(cfg.get("senuelos", True)) and AJUSTES_SERVIDOR.get("senuelos", True) is not False


def _leer_senuelos() -> dict:
    try:
        return json.loads(SENUELOS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _guardar_senuelos(datos: dict) -> None:
    try:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        SENUELOS_FILE.write_text(json.dumps(datos), encoding="utf-8")
    except OSError:
        pass


def _crear_senuelo(ruta: str) -> str | None:
    import hashlib
    contenido = ("OCTOPUS - archivo de proteccion. No lo abras, no lo muevas y no lo borres.\n"
                 "Si este archivo cambia, OCTOPUS entiende que hay un ataque y protege el equipo.\n" * 40
                 + f"id {os.urandom(8).hex()}\n").encode()
    try:
        if os.path.exists(ruta) and SYSTEM == "windows":
            run_cmd(["attrib", "-h", ruta], timeout=20)
        with open(ruta, "wb") as fh:
            fh.write(contenido)
        if SYSTEM == "windows":
            run_cmd(["attrib", "+h", ruta], timeout=20)
        return hashlib.sha256(contenido).hexdigest()
    except OSError:
        return None


def preparar_senuelos(cfg: dict) -> None:
    """Crea los señuelos que falten (solo en carpetas protegidas nuevas) o los quita si se desactivan."""
    estado = _leer_senuelos()
    if not senuelos_activos(cfg):
        if estado:
            for ruta in estado:
                try:
                    os.remove(ruta)
                except OSError:
                    pass
            _guardar_senuelos({})
        return
    bases = [b for b in backup_paths(cfg) if os.path.isdir(b)]
    nuevo = {r: h for r, h in estado.items() if os.path.dirname(r) in bases}
    for b in bases:
        ruta = os.path.join(b, _NOMBRE_SENUELO)
        if ruta not in nuevo:
            h = _crear_senuelo(ruta)
            if h:
                nuevo[ruta] = h
                log(f"Señuelo creado en {b}")
    if nuevo != estado:
        _guardar_senuelos(nuevo)


def revisar_senuelos() -> list[str]:
    import hashlib
    tocados = []
    for ruta, h in _leer_senuelos().items():
        try:
            with open(ruta, "rb") as fh:
                if hashlib.sha256(fh.read()).hexdigest() != h:
                    tocados.append(f"{ruta} (modificado)")
        except FileNotFoundError:
            tocados.append(f"{ruta} (borrado o renombrado)")
        except OSError as exc:
            tocados.append(f"{ruta} (no se puede leer: {exc.__class__.__name__})")
    return tocados


def rehacer_senuelos(tocados: list[str]) -> None:
    """Tras avisar, se vuelven a poner (con una huella nueva) para seguir vigilando."""
    estado = _leer_senuelos()
    for t in tocados:
        ruta = t.rsplit(" (", 1)[0]
        if ruta in estado:
            h = _crear_senuelo(ruta)
            if h:
                estado[ruta] = h
    _guardar_senuelos(estado)


def aceptar_senuelos_actuales() -> None:
    """Despues de una recuperacion (legitima) los señuelos pueden volver con otro contenido: se aceptan tal cual
    estan y, si alguno falta, se vuelve a crear."""
    import hashlib
    estado = _leer_senuelos()
    for ruta in list(estado):
        try:
            with open(ruta, "rb") as fh:
                estado[ruta] = hashlib.sha256(fh.read()).hexdigest()
        except OSError:
            h = _crear_senuelo(ruta)
            if h:
                estado[ruta] = h
    _guardar_senuelos(estado)


def _escanear(cfg: dict, recorrer: bool = True) -> dict | None:
    """Compara el estado actual con el anterior y devuelve una alerta si parece un ataque.
    Con recorrer=False solo mira los señuelos (es muy rápido: se hace siempre, aunque el repaso completo espere)."""
    now = time.time()
    if senuelos_activos(cfg) and now >= _detector_state["suspended_until"]:
        tocados = revisar_senuelos()
        if tocados:
            rehacer_senuelos(tocados)
            return {"severidad": "critica", "motivo": "Archivo señuelo tocado (casi seguro un ransomware): " +
                    "; ".join(tocados[:5]), "evidencias": [t.rsplit(" (", 1)[0] for t in tocados][:80],
                    "detectado": datetime.now().astimezone().isoformat()}
    if not recorrer:
        return None
    previo = _detector_state["mtimes"]
    actual, cambiados, nuevos = {}, [], []
    contados = 0
    for base in backup_paths(cfg):
        for root, dirs, files in os.walk(base):
            # lo que la copia tampoco guarda (cachés de programas que cambian sin parar): ni se mira
            dirs[:] = [d for d in dirs if d.lower() not in _DETECTOR_SALTAR]
            for name in files:
                p = os.path.join(root, name)
                try:
                    m = os.stat(p).st_mtime
                except OSError:
                    continue
                actual[p] = m
                contados += 1
                if p not in previo:
                    nuevos.append(p)
                elif previo[p] != m:
                    cambiados.append(p)
                if contados > 200000:
                    break
            if contados > 200000:          # (el break de arriba solo salía de una carpeta, no del recorrido)
                dirs[:] = []
                break
    primera_vez = not previo
    _detector_state["mtimes"] = actual
    if primera_vez or now < _detector_state["suspended_until"]:
        return None
    tocados = nuevos + cambiados
    _detector_state["recent"] = [(t, p) for t, p in _detector_state["recent"] if now - t < 60] + [(now, p) for p in tocados]
    evidencias, motivos = [], []
    ext_sosp = [p for p in tocados if os.path.splitext(p)[1].lower() in RANSOM_EXT]
    notas = [p for p in nuevos if any(k in os.path.basename(p).lower() for k in RANSOM_NOTES)]
    if ext_sosp:
        motivos.append(f"{len(ext_sosp)} archivos con extension de ransomware")
        evidencias += ext_sosp[:50]
    if notas:
        motivos.append("nota de rescate: " + ", ".join(os.path.basename(n) for n in notas[:3]))
        evidencias += notas[:10]
    recientes = {p for _, p in _detector_state["recent"]}
    umbral = int(cfg.get("detector_umbral_archivos", 20))
    if len(recientes) >= umbral:
        altas = 0
        muestra = list(recientes)[:40]
        for p in muestra:
            try:
                with open(p, "rb") as fh:
                    if _entropy(fh.read(4096)) > 7.2:
                        altas += 1
            except OSError:
                pass
        if altas >= max(5, len(muestra) // 2):
            motivos.append(f"{len(recientes)} archivos modificados en menos de 1 minuto con contenido cifrado")
            evidencias += muestra[:30]
    if not motivos:
        return None
    return {"severidad": "critica", "motivo": "; ".join(motivos), "evidencias": list(dict.fromkeys(evidencias))[:80],
            "detectado": datetime.now().astimezone().isoformat()}


def _https(cfg: dict, ruta: str, datos: dict, timeout: float = 30) -> dict:
    """Peticion al servidor OCTOPUS por HTTPS, comprobando su certificado con la autoridad de OCTOPUS."""
    # Con http.client y sin «Connection: close» (urllib lo pone siempre): el servidor en Windows (cheroot) cerraba la
    # conexión antes de mandar la respuesta cuando la ruta no leía lo enviado («IncompleteRead»). Visto en un portátil.
    import http.client
    import io
    import ssl
    import urllib.error
    from urllib.parse import urlsplit
    url = str(cfg.get("panel_url") or f"https://{cfg.get('servidor') or cfg.get('ip_cerebro')}:8080").rstrip("/") + ruta
    ca = ca_servidor(cfg)
    ctx = ssl.create_default_context(cafile=ca) if ca else ssl.create_default_context()
    u = urlsplit(url)
    con = http.client.HTTPSConnection(u.hostname, u.port or 443, context=ctx, timeout=timeout)
    try:
        con.request("POST", (u.path or "/") + (f"?{u.query}" if u.query else ""), body=json.dumps(datos).encode(),
                    headers={"Content-Type": "application/json", "User-Agent": f"octopus-agente/{AGENT_VERSION}",
                             "X-Octopus-Equipo": agent_host(cfg), "X-Octopus-Token": str(cfg.get("agent_token") or "")})
        r = con.getresponse()
        cuerpo = r.read()
        if r.status >= 400:
            raise urllib.error.HTTPError(url, r.status, r.reason, r.headers, io.BytesIO(cuerpo))
        return json.loads(cuerpo.decode("utf-8") or "{}")
    finally:
        con.close()


def _avisar_cerebro(cfg: dict, alerta: dict) -> bool:
    for intento in range(5):
        try:
            _https(cfg, "/api/agente/alerta", {"host": agent_host(cfg), **alerta}, timeout=15)
            log("Alerta enviada al servidor")
            return True
        except Exception as exc:
            log(f"No se pudo avisar al servidor (intento {intento + 1}): {exc}")
            time.sleep(5)
    return False


# carpetas que el detector no recorre: las mismas que la copia deja fuera (AppData\\Local, cachés...)
_DETECTOR_SALTAR = {"local", "locallow", "temp", "cache", "caches", "node_modules", "$recycle.bin"}
# el detector nunca debe gastar más que esta parte del tiempo de un núcleo: en un equipo lento con muchos archivos
# repasarlo todo cada 10 s se comía el procesador (y además frenaba la copia, que lo veía como «el usuario»)
DETECTOR_PARTE_MAX = 0.05


def _espera_detector(intervalo: float, duro: float) -> float:
    """Segundos hasta el próximo repaso: el intervalo elegido, o más si repasar tarda mucho en este equipo."""
    return max(float(intervalo), duro / DETECTOR_PARTE_MAX - duro)


def detector_loop() -> None:
    log("Detector de ataques activo")
    duro, avisado, proximo = 0.0, False, 0.0
    while True:
        intervalo = 10
        try:
            cfg = load_config()
            if cfg.get("detector", True) and not esta_aislado():
                try:
                    preparar_senuelos(cfg)
                except Exception as exc:
                    log(f"Señuelos: {exc}")
                intervalo = int(cfg.get("detector_intervalo", 10))
                t0 = time.monotonic()
                recorrer = t0 >= proximo
                with _detector_lock:
                    alerta = _escanear(cfg, recorrer)
                if recorrer:
                    duro = time.monotonic() - t0
                    proximo = time.monotonic() + _espera_detector(intervalo, duro)
                if alerta and time.time() - _detector_state["last_alert"] > 600:
                    _detector_state["last_alert"] = time.time()
                    log(f"ATAQUE DETECTADO: {alerta['motivo']}")
                    _avisar_cerebro(cfg, alerta)
        except Exception as exc:
            log(f"Detector: error {exc}")
        espera = _espera_detector(intervalo, duro)
        if espera > 60 and not avisado:
            avisado = True
            log(f"Detector: repasar los archivos tarda {duro:.0f} s en este equipo; se repasan cada {espera:.0f} s "
                "para no gastar procesador (los señuelos se siguen mirando cada pocos segundos)")
        time.sleep(intervalo)


# ---------------------------------------------------------------------------
# RESPUESTA A INCIDENTES
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# Adquisición forense (lo que se guarda para una denuncia): procesos, conexiones, arranque automático, registros de
# Windows, estado del reloj, de dónde se descargó cada archivo (Zone.Identifier) y la huella SHA-256 de cada archivo
# calculada AQUÍ, en el equipo atacado, antes de subir nada. Así se puede demostrar después que no ha cambiado.
# (Diseño revisado con Antigravity: DISENO_SALA_ANALISIS.md, parte 1.)
# ---------------------------------------------------------------------------
F_MAX_HASH = 100 * 1024 * 1024      # 100 MB por archivo al calcular manifiesto en caliente
F_MAX_ARCH = 2000          # tope para no tardar horas antes de subir a cuarentena
F_VENTANA = 48 * 3600       # archivos modificados en las últimas 48 h
F_MAX_TOTAL = 4 * 1024 ** 3  # como mucho 4 GB de huellas en caliente (si no, la copia tardaría horas)
F_MAX_SEG = 600             # y como mucho 10 minutos buscando archivos recientes


def _f_utc(ts: float | None = None) -> str:
    dt = datetime.now(timezone.utc) if ts is None else datetime.fromtimestamp(ts, tz=timezone.utc)
    return dt.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _f_run(cmd: list[str], timeout: int = 60) -> str:
    kw = {"capture_output": True, "text": True, "errors": "replace", "timeout": timeout}
    if SYSTEM == "windows":
        kw["creationflags"] = 0x08000000
        kw["encoding"] = "oem"      # netstat, ipconfig, query user… escriben en la página de la consola (tildes bien)
    try:
        r = subprocess.run(cmd, **kw)  # noqa: PLW1510
        return ((r.stdout or "") + ("\n" + r.stderr if r.stderr else "")).strip()
    except (OSError, subprocess.SubprocessError) as exc:
        return f"[error ejecutando {cmd[0]}: {exc}]"


def _f_ps(script: str, timeout: int = 90) -> str:
    pref = "[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false); $ErrorActionPreference='SilentlyContinue'; "
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", pref + script],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=timeout, creationflags=0x08000000,
        )
        return ((r.stdout or "") + ("\n" + r.stderr if r.stderr else "")).strip()
    except (OSError, subprocess.SubprocessError) as exc:
        return f"[error PowerShell: {exc}]"


def _f_hashes(ruta: Path, sin_huella: bool = False) -> dict | None:
    try:
        st = os.lstat(ruta)
    except OSError:
        return None
    if not stat.S_ISREG(st.st_mode):
        return None
    info = {
        "ruta": str(ruta),
        "tamano": st.st_size,
        "mtime_utc": _f_utc(st.st_mtime),
        "atime_utc": _f_utc(st.st_atime),
        "ctime_utc": _f_utc(st.st_ctime),
        "modo": oct(stat.S_IMODE(st.st_mode)),
        "uid": getattr(st, "st_uid", None),
        "gid": getattr(st, "st_gid", None),
        "sha256": None,
        "sha1": None,
        "zone_identifier": None,
    }
    if hasattr(st, "st_birthtime"):
        info["btime_utc"] = _f_utc(st.st_birthtime)
    if st.st_size <= F_MAX_HASH and not sin_huella:
        h256, h1 = hashlib.sha256(), hashlib.sha1()
        try:
            with open(ruta, "rb") as fh:
                while bloque := fh.read(1 << 20):
                    h256.update(bloque)
                    h1.update(bloque)
            info["sha256"] = h256.hexdigest()
            info["sha1"] = h1.hexdigest()
        except OSError as exc:
            info["error_lectura"] = str(exc)[:120]
    else:
        info["omitido_por_tamano"] = True
    # Windows NTFS: Alternate Data Stream Zone.Identifier (guarda HostUrl / ReferrerUrl de descargas)
    if SYSTEM == "windows":
        try:
            zi = Path(str(ruta) + ":Zone.Identifier").read_text(encoding="utf-8", errors="replace").strip()
            if zi:
                info["zone_identifier"] = zi[:1000]
        except OSError:
            pass
    return info


def _win_change_time(ruta: str) -> float:
    """En Windows, la hora de CAMBIO de NTFS (ChangeTime): cambia al sobrescribir, mover o falsear la fecha; st_ctime
    allí es solo la de creación (revisión 5 de Antigravity). 0 si no se puede leer."""
    if SYSTEM != "windows":
        return 0.0
    import ctypes
    if not hasattr(_win_change_time, "_k32"):
        import ctypes.wintypes as _wt
        k32 = ctypes.WinDLL("kernel32")
        k32.CreateFileW.restype = _wt.HANDLE
        k32.CreateFileW.argtypes = [_wt.LPCWSTR, _wt.DWORD, _wt.DWORD, _wt.LPVOID, _wt.DWORD, _wt.DWORD, _wt.HANDLE]
        k32.GetFileInformationByHandleEx.argtypes = [_wt.HANDLE, _wt.DWORD, _wt.LPVOID, _wt.DWORD]
        k32.CloseHandle.argtypes = [_wt.HANDLE]

        class _FBI(ctypes.Structure):
            _fields_ = [("c", ctypes.c_longlong), ("a", ctypes.c_longlong), ("w", ctypes.c_longlong),
                        ("ch", ctypes.c_longlong), ("at", _wt.DWORD)]
        _win_change_time._k32, _win_change_time._fbi, _win_change_time._inv = k32, _FBI, _wt.HANDLE(-1).value
    k32 = _win_change_time._k32
    try:
        p = ruta
        if len(p) >= 248 and not p.startswith("\\\\?\\"):    # rutas largas
            p = ("\\\\?\\UNC\\" + p[2:]) if p.startswith("\\\\") else ("\\\\?\\" + os.path.abspath(p))
        h = k32.CreateFileW(p, 0x80, 7, None, 3, 0x00200000, None)  # leer atributos, sin seguir enlaces
        if not h or h == _win_change_time._inv:
            return 0.0
        try:
            info = _win_change_time._fbi()
            if k32.GetFileInformationByHandleEx(h, 0, ctypes.byref(info), ctypes.sizeof(info)) \
                    and info.ch > 116444736000000000:
                return info.ch / 10_000_000 - 11644473600
        finally:
            k32.CloseHandle(h)
    except OSError:
        pass
    return 0.0


def _f_recoger(destino: Path, host: str, incidente: str, rutas_copia: list[str],
                       evidencias: list[str] | None = None, excluir_fn=None, ventana: float | None = None) -> dict:
    """Recoge evidencias volátiles, persistencia, logs, estado NTP y manifiesto SHA-256 en el equipo."""
    destino.mkdir(parents=True, exist_ok=True)
    inicio_utc = _f_utc()
    artefactos: dict[str, str] = {}

    if SYSTEM == "windows":
        artefactos["01_procesos_cmdline.txt"] = _f_ps(
            "Get-CimInstance Win32_Process | Select-Object ProcessId,ParentProcessId,Name,CreationDate,ExecutablePath,CommandLine | Format-List | Out-String -Width 400"
        )
        artefactos["02_conexiones_red.txt"] =  _f_run(["netstat", "-ano"])
        artefactos["03_cache_dns_arp.txt"] =  _f_run(["ipconfig", "/displaydns"]) + "\n\n=== ARP ===\n" +  _f_run(["arp", "-a"])
        artefactos["04_usuarios_sesiones.txt"] =  _f_run(["query", "user"]) + "\n\n=== ADMINS ===\n" + _f_ps(
            "try { Get-LocalGroupMember -SID 'S-1-5-32-544' -ErrorAction Stop | Select-Object Name,ObjectClass,PrincipalSource | Format-Table -Auto | Out-String -Width 200 } "
            "catch { $n=(New-Object System.Security.Principal.SecurityIdentifier('S-1-5-32-544')).Translate([System.Security.Principal.NTAccount]).Value.Split('\\')[-1]; "
            "([ADSI]\"WinNT://./$n,group\").Invoke('Members') | ForEach-Object { try { $_.GetType().InvokeMember('Name','GetProperty',$null,$_,$null) } catch {} } }"
        )
        artefactos["05_persistencia.txt"] = _f_ps(
            "'=== RUN HKLM ==='; "
            "foreach($k in @('HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Run','HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\RunOnce','HKLM:\\SOFTWARE\\WOW6432Node\\Microsoft\\Windows\\CurrentVersion\\Run')){"
            "  Write-Output $k; Get-ItemProperty $k | Out-String -Width 300 }; "
            "'=== RUN DE CADA USUARIO (HKEY_USERS) ==='; "
            "Get-ChildItem Registry::HKEY_USERS | Where-Object { $_.PSChildName -notlike '*_Classes' } | ForEach-Object { "
            "  foreach($sub in @('Software\\Microsoft\\Windows\\CurrentVersion\\Run','Software\\Microsoft\\Windows\\CurrentVersion\\RunOnce')) { "
            "    $p = Join-Path $_.PSPath $sub; if (Test-Path $p) { Write-Output $p; Get-ItemProperty $p | Out-String -Width 300 } } }; "
            "'=== CARPETAS DE INICIO (STARTUP) ==='; "
            "Get-ChildItem 'C:\\ProgramData\\Microsoft\\Windows\\Start Menu\\Programs\\Startup','C:\\Users\\*\\AppData\\Roaming\\Microsoft\\Windows\\Start Menu\\Programs\\Startup' -ErrorAction SilentlyContinue | Select-Object FullName,Length,LastWriteTime | Format-Table -Auto | Out-String -Width 300; "
            "'=== TAREAS NO MICROSOFT ==='; "
            "Get-ScheduledTask | Where-Object {$_.TaskPath -notlike '\\Microsoft\\*'} | Select-Object TaskPath,TaskName,State,@{n='Exe';e={$_.Actions.Execute -join ';'}},@{n='Args';e={$_.Actions.Arguments -join ';'}} | Format-List | Out-String -Width 400; "
            "'=== SERVICIOS NO WINDOWS ==='; "
            "Get-CimInstance Win32_Service | Where-Object {$_.PathName -and $_.PathName -notmatch 'C:\\\\Windows\\\\system32'} | Select-Object Name,State,StartMode,PathName | Format-List | Out-String -Width 400"
        )
        artefactos["06_eventos_seguridad.txt"] = _f_ps(
            "$h=(Get-Date).AddDays(-3); "
            "foreach($q in @(@{LogName='Security';Id=4624,4625,4688,4720,4732;StartTime=$h},@{LogName='System';Id=7045;StartTime=$h},@{LogName='Microsoft-Windows-Defender/Operational';Id=1116,1117,5001;StartTime=$h},@{LogName='Microsoft-Windows-PowerShell/Operational';Id=4104;StartTime=$h})){"
            "  Write-Output ('--- ' + $q.LogName + ' ---'); "
            "  Get-WinEvent -FilterHashtable $q -MaxEvents 150 | Select-Object TimeCreated,Id,Message | Format-List | Out-String -Width 300 }"
        )
        artefactos["07_reloj_ntp.txt"] =  _f_run(["w32tm", "/query", "/status"]) + "\n\n" + _f_ps(
            "Get-TimeZone | Format-List | Out-String"
        )
    elif SYSTEM == "linux":
        artefactos["01_procesos_cmdline.txt"] =  _f_run(["ps", "auxwwf"])
        artefactos["02_conexiones_red.txt"] =  _f_run(["ss", "-tupan"] if shutil.which("ss") else ["netstat", "-tupan"])
        artefactos["03_cache_dns_arp.txt"] =  _f_run(["ip", "neigh"])
        artefactos["04_usuarios_sesiones.txt"] =  _f_run(["who", "-a"]) + "\n\n=== LAST ===\n" +  _f_run(["last", "-n", "40"])
        artefactos["05_persistencia.txt"] =  _f_run(["sh", "-c", "systemctl list-timers --all 2>/dev/null; echo '=== CRON ==='; ls -la /etc/cron* 2>/dev/null; cat /etc/crontab 2>/dev/null"])
        artefactos["06_eventos_seguridad.txt"] =  _f_run(["journalctl", "-n", "300", "--no-pager"] if shutil.which("journalctl") else ["tail", "-n", "300", "/var/log/auth.log"])
        artefactos["07_reloj_ntp.txt"] =  _f_run(["timedatectl", "status"] if shutil.which("timedatectl") else ["date", "-u"])
    else:  # macOS
        artefactos["01_procesos_cmdline.txt"] =  _f_run(["ps", "auxww"])
        artefactos["02_conexiones_red.txt"] =  _f_run(["lsof", "-nP", "-i"])
        artefactos["03_cache_dns_arp.txt"] =  _f_run(["arp", "-a"])
        artefactos["04_usuarios_sesiones.txt"] =  _f_run(["who", "-a"]) + "\n\n" +  _f_run(["last", "-20"])
        artefactos["05_persistencia.txt"] =  _f_run(["sh", "-c", "ls -la /Library/LaunchAgents /Library/LaunchDaemons /Users/*/Library/LaunchAgents 2>/dev/null"])
        artefactos["07_reloj_ntp.txt"] =  _f_run(["date", "-u"])

    # Escribir los archivos volátiles y calcular su SHA-256
    volatiles_manifest = []
    for nombre, contenido in artefactos.items():
        p = destino / nombre
        p.write_text((contenido or "")[:500_000], encoding="utf-8", errors="replace")
        h = _f_hashes(p)
        if h:
            volatiles_manifest.append(h)

    # Manifiesto SHA-256 de evidencias señaladas + archivos recientes en rutas_copia (en el momento de adquirir)
    ahora = datetime.now(timezone.utc).timestamp()
    candidatos: list[Path] = []
    vistos: set[str] = set()

    def _anadir(p: Path):
        k = os.path.normcase(str(p))
        if k not in vistos and len(candidatos) < F_MAX_ARCH:
            vistos.add(k)
            candidatos.append(p)

    for ev in (evidencias or []):
        p = Path(ev)
        if p.is_file() and not p.is_symlink():
            _anadir(p)

    # todo lo que cambió (para la copia forense: lo que la restauración va a pisar), sin tope de número; con huella
    # SHA-256 solo los primeros F_MAX_ARCH. Si se acaba el tiempo buscando, «busqueda_completa» queda en False.
    vent = F_VENTANA if ventana is None else ventana
    recientes = []
    busqueda_completa = True
    tope = time.time() + F_MAX_SEG
    for base in rutas_copia:
        if os.path.isfile(base) and not os.path.islink(base):   # un archivo suelto en lo que se protege
            recientes.append(base)
            if len(candidatos) < F_MAX_ARCH:
                _anadir(Path(base))
            continue
        if not os.path.isdir(base):
            continue
        if time.time() > tope:
            busqueda_completa = False
            continue
        for raiz, dirs, archivos in os.walk(base):
            if time.time() > tope:
                busqueda_completa = False
                break
            dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(raiz, d))
                       and not getattr(os.path, "isjunction", lambda _r: False)(os.path.join(raiz, d))
                       and not (excluir_fn and excluir_fn(os.path.join(raiz, d)))]
            for a in archivos:
                fp = os.path.join(raiz, a)
                if excluir_fn and excluir_fn(fp):
                    continue
                try:
                    st = os.lstat(fp)
                    if SYSTEM == "windows" and (getattr(st, "st_file_attributes", 0) & 0x00440000):
                        continue        # OneDrive «solo en la nube»: no está en el disco y abrirlo intenta bajarlo
                    if stat.S_ISREG(st.st_mode) and (
                            ahora - st.st_mtime <= vent or ahora - st.st_ctime <= vent
                            or (SYSTEM == "windows" and ahora - _win_change_time(fp) <= vent)):
                        recientes.append(fp)
                        if len(candidatos) < F_MAX_ARCH:
                            _anadir(Path(fp))
                except OSError:
                    continue

    archivos_manifest = []
    leidos = 0
    for p in candidatos:
        h = _f_hashes(p, sin_huella=leidos > F_MAX_TOTAL)
        if h:
            leidos += h.get("tamano") or 0
            archivos_manifest.append(h)

    manifiesto = {
        "esquema": "octopus.forense.adquisicion.v1",
        "incidente": str(incidente),
        "equipo": host,
        "sistema": SYSTEM,
        "version_so": platform.platform(),
        "adquisicion_inicio_utc": inicio_utc,
        "adquisicion_fin_utc": _f_utc(),
        "zona_horaria_local": datetime.now().astimezone().tzname() or "",
        "rutas_copia": rutas_copia,
        "evidencias_detector": list(evidencias or []),
        "volatiles": volatiles_manifest,
        "archivos_adquiridos": archivos_manifest,
        "ventana_segundos": int(vent),
        "cambiados_total": len(recientes),
        "busqueda_completa": busqueda_completa,
    }
    try:
        (destino / "CAMBIADOS_RECIENTES.txt").write_text("\n".join(recientes) + "\n", encoding="utf-8")
    except OSError:
        pass
    raw = json.dumps(manifiesto, indent=2, ensure_ascii=False).encode("utf-8")
    (destino / "MANIFIESTO_ADQUISICION.json").write_bytes(raw)
    sha_manifiesto = hashlib.sha256(raw).hexdigest()
    (destino / "MANIFIESTO_ADQUISICION.sha256").write_text(f"{sha_manifiesto}  MANIFIESTO_ADQUISICION.json\n", encoding="utf-8")
    return {"sha256_manifiesto": sha_manifiesto, "total_archivos": len(archivos_manifest),
            "total_volatiles": len(volatiles_manifest), "inicio_utc": inicio_utc, "fin_utc": manifiesto["adquisicion_fin_utc"]}


def recoger_evidencias(cfg: dict, incidente: str) -> Path:
    """Procesos, conexiones y usuarios en el momento del incidente (se guardan con la copia forense)."""
    d = STATE_DIR / "forense" / incidente
    d.mkdir(parents=True, exist_ok=True)
    cmds = {
        "procesos.txt": ["tasklist", "/v"] if SYSTEM == "windows" else ["ps", "auxww"],
        "conexiones.txt": ["netstat", "-ano"] if SYSTEM == "windows" else (["ss", "-tupan"] if shutil.which("ss") else ["netstat", "-tupan"]),
        "usuarios.txt": ["query", "user"] if SYSTEM == "windows" else ["who", "-a"],
    }
    for name, cmd in cmds.items():
        r = run_cmd(cmd, timeout=60)
        (d / name).write_text((r.stdout or "") + (r.stderr or ""), encoding="utf-8", errors="replace")
    (d / "info.json").write_text(json.dumps({"host": agent_host(cfg), "incidente": incidente, "os": SYSTEM,
                                             "fecha": datetime.now().astimezone().isoformat(),
                                             "rutas": backup_paths(cfg)}, indent=2), encoding="utf-8")
    return d


_FORENSE_PESADOS = (".ost", ".nst", ".vdi", ".vmdk", ".vhd", ".vhdx", ".avhdx", ".qcow2", ".vmem", ".vmsn", ".vmss",
                    ".nvram", ".hdd", ".hds")


def _excluida_forense(ruta: str, patrones: list[str]) -> bool:
    """Qué NO mira la copia forense: lo mismo que las copias normales (lo que la restauración no va a pisar) y los
    discos virtuales y el correo de Outlook (pesan mucho y no aportan), PERO sí entra la carpeta temporal de cada
    usuario, que es donde suele esconderse el virus (revisión 6 de Antigravity)."""
    r = ruta.replace("\\", "/").lower().rstrip("/")
    if r.endswith(_FORENSE_PESADOS):
        return True
    if "/appdata/local/temp/" in r + "/" or r.endswith("/appdata/local"):
        return False            # (a AppData\Local se entra solo para llegar a Temp)
    if "/appdata/local/" in r:
        return True
    return _excluida(ruta, patrones)


def copia_forense(cfg: dict, incidente: str, evidencias: list | None = None, desde: str | None = None) -> dict:
    """Copia del estado INFECTADO al almacén de cuarentena (de solo añadir), con su manifiesto SHA-256 hecho aquí."""
    repo = cfg.get("restic_repository_cuarentena")
    if not repo:
        return {"status": "error", "message": "Falta restic_repository_cuarentena en la configuracion"}
    tope = time.time() + 3300          # el servidor espera 1 hora en total: todo (recoger y copiar) cabe dentro
    env = restic_env(cfg)
    env["RESTIC_REPOSITORY"] = repo
    env["RESTIC_PASSWORD"] = str(cfg.get("password_cuarentena") or cfg.get("password_restic"))
    binary = restic_bin()
    if run_cmd([binary, "cat", "config"], env=env, timeout=120).returncode != 0:
        run_cmd([binary, "init"], env=env, timeout=300)
    incidente = re.sub(r"[^A-Za-z0-9_-]", "_", str(incidente))[:40] or "sin_numero"
    # los archivos que señaló el detector (solo archivos que existen; nunca una carpeta entera ni el disco)
    extras = [str(e) for e in (evidencias or [])[:200]
              if isinstance(e, str) and os.path.isfile(e) and not os.path.islink(e)]
    evid_dir = STATE_DIR / "forense" / incidente
    patrones = _patrones_excluidos(cfg)
    adquisicion = {}
    try:
        # «desde»: la hora de la copia limpia que se va a restaurar. Todo lo cambiado desde entonces (con 1 h de margen)
        # va en la copia forense, porque la restauración lo va a pisar. Como mínimo, las últimas 48 h.
        ventana = F_VENTANA
        try:
            txt = re.sub(r"\.\d+", "", str(desde).strip().replace("Z", "+00:00")) if desde else ""
            t_desde = datetime.fromisoformat(txt).timestamp() if txt else None
            if t_desde:
                ventana = max(F_VENTANA, datetime.now(timezone.utc).timestamp() - t_desde + 3600)
        except (TypeError, ValueError):
            pass
        adquisicion = _f_recoger(evid_dir, agent_host(cfg), incidente, backup_paths(cfg), evidencias=extras,
                                 excluir_fn=lambda ruta: _excluida_forense(ruta, patrones), ventana=ventana)
    except Exception as exc:  # nunca dejar sin copia forense por esto: se recoge lo básico
        log(f"Aviso: la recogida forense ampliada falló ({exc}); se recoge lo básico")
        evid_dir = recoger_evidencias(cfg, incidente)
    # Qué se guarda: lo que recogió el agente, lo que señaló el detector, todo lo que cambió en las últimas 48 h (el
    # ataque y también lo último que hizo el usuario, que la restauración va a pisar) y el registro de cada usuario
    # (dónde se esconde lo que arranca solo). Antes se copiaba TODO C:\Users al almacén de cuarentena, que está vacío
    # la primera vez: en un portátil normal tardaba más de una hora, la copia caducaba y el equipo se quedaba aislado
    # sin restaurar (visto en la prueba de ataque del 30/12/2026).
    lista = [str(evid_dir)] + extras
    try:
        man = json.loads((evid_dir / "MANIFIESTO_ADQUISICION.json").read_text(encoding="utf-8"))
        if man.get("busqueda_completa", False):
            cambiados = (evid_dir / "CAMBIADOS_RECIENTES.txt").read_text(encoding="utf-8").splitlines()
            lista += [x for x in cambiados if x.strip()]
        else:
            lista += backup_paths(cfg)      # no dio tiempo a mirarlo todo: mejor copiarlo todo que perder algo
    except (OSError, ValueError, KeyError, TypeError):
        lista += backup_paths(cfg)          # sin manifiesto no se sabe qué cambió: se copia todo, como antes
    if SYSTEM == "windows":
        for perfil in Path(os.environ.get("SystemDrive", "C:") + "\\").joinpath("Users").glob("*"):
            for hive in (perfil / "NTUSER.DAT", perfil / "AppData" / "Local" / "Microsoft" / "Windows" / "UsrClass.dat"):
                try:
                    if hive.is_file():
                        lista.append(str(hive))
                except OSError:
                    pass
    lista = [x for x in dict.fromkeys(lista) if os.path.exists(x)]
    lista_f = evid_dir / "LISTA_COPIA_FORENSE.txt"
    try:
        evid_dir.mkdir(parents=True, exist_ok=True)
        lista_f.write_text("\n".join(lista) + "\n", encoding="utf-8")
        objetivo = ["--files-from-verbatim", str(lista_f)]
    except OSError:
        objetivo = list(dict.fromkeys(backup_paths(cfg) + extras + [str(evid_dir)]))
    targets = lista
    cmd = [binary, "backup", *objetivo, "--tag", "forense", "--tag", f"incidente-{incidente}",
           "--host", agent_host(cfg), "--json"]
    for pat in ("*/INetCache", "*/Cache/Cache_Data", "*/Code Cache", "*/GPUCache"):   # cachés del navegador: solo peso
        cmd += ["--exclude", pat]
    # en Windows, foto del disco (instantánea VSS): así se copian también los archivos que están abiertos. Sin ella,
    # el registro de cada usuario (NTUSER.DAT) está siempre bloqueado: se deja fuera para no dar error por nada
    for pat in ("*.ost", "*.vhdx", "*.vdi", "*.vmdk", "*/cache2", "*/Service Worker/CacheStorage"):
        cmd += ["--iexclude", pat]
    sin_vss = cmd + ["--iexclude", "NTUSER.DAT*", "--iexclude", "UsrClass.dat*"]
    intentos = [cmd + ["--use-fs-snapshot"], sin_vss] if SYSTEM == "windows" else [cmd]
    r = None
    for c in intentos:
        queda = int(tope - time.time())
        if queda < 60:
            break
        r = run_cmd(c, env=env, timeout=queda)
        if r.returncode in (0, 3) and '"summary"' in (r.stdout or ""):
            break
    if r is None:
        return {"status": "error", "message": "no dio tiempo a hacer la copia forense"}
    snap = ""
    for line in (r.stdout or "").splitlines():
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if d.get("message_type") == "summary":
            snap = d.get("snapshot_id", "")
    # código 3 = la copia está hecha, pero algún archivo bloqueado no se pudo leer (normal con Windows encendido)
    if r.returncode not in (0, 3) or not snap:
        return {"status": "error", "message": (r.stderr or r.stdout or "fallo restic forense")[-400:]}
    log(f"Copia forense del incidente {incidente}: {snap} (rc={r.returncode})")
    return {"status": "success", "snapshot_id": snap, "paths": targets[:50], "total_rutas": len(targets),
            "parcial": r.returncode == 3,
            "adquisicion": adquisicion}


def _patrones_excluidos(cfg: dict) -> list[str]:
    o = opciones_backup(cfg)
    return [o[k + 1] for k in range(len(o) - 1) if o[k] in ("--exclude", "--iexclude")]


def _excluida(ruta: str, patrones: list[str]) -> bool:
    """¿Esta ruta (o una carpeta que la contiene) está fuera de las copias? Como restic: un patrón con barra mira la
    ruta entera; uno sin barra («*.tmp»), cada nombre."""
    import ntpath
    norma = (lambda x: x.lower().replace("\\", "/")) if SYSTEM == "windows" else (lambda x: x)
    r = norma(ntpath.normpath(ruta) if SYSTEM == "windows" else os.path.abspath(ruta)).rstrip("/")
    partes = r.split("/")
    for pat in patrones:
        pn = norma(pat).rstrip("/")
        if "/" in pn:
            for k in range(1, len(partes) + 1):
                if fnmatch.fnmatchcase("/".join(partes[:k]), pn):
                    return True
        elif any(fnmatch.fnmatchcase(parte, pn) for parte in partes):
            return True
    return False


def _desde_snapshot(ruta_snap: str) -> str:
    """Lo contrario de snapshot_path: /C/Users/x -> C:\\Users\\x en Windows."""
    if SYSTEM == "windows" and len(ruta_snap) >= 2 and ruta_snap[0] == "/" and (len(ruta_snap) == 2 or ruta_snap[2] == "/"):
        return ruta_snap[1] + ":" + (ruta_snap[2:] or "/").replace("/", "\\")
    return ruta_snap


def _escapar_patron_restic(ruta: str) -> str:
    """restic trata [ ] * ? como comodines: «Factura [2026].pdf» no casaba consigo mismo y un «[» suelto tumbaba
    el lote entero (revisión 9 de Antigravity). [[] casa un [ literal, igual en Windows que en Linux."""
    if SYSTEM != "windows":
        ruta = ruta.replace("\\", "\\\\")
    return ruta.replace("[", "[[]").replace("*", "[*]").replace("?", "[?]")


def _parse_iso_ts(valor) -> float | None:
    if not valor:
        return None
    try:
        return datetime.fromisoformat(re.sub(r"\.\d+", "", str(valor).strip().replace("Z", "+00:00"))).timestamp()
    except ValueError:
        return None


def _restaurar_rapido(cfg: dict, snapshot: str, incidente: str | None, patrones: list, cuarentena: Path) -> list | None:
    """Restauración tras un ataque SIN volver a bajar todo. Antes se bajaba la copia entera de C:\\Users a una carpeta
    temporal y se copiaba encima: en un portátil normal más de una hora, y el servidor dejaba de esperar (prueba de
    ataque del 31/12/2026). Ahora se compara el disco con la lista de la copia sana (`restic ls`: tamaño y fecha, sin
    bajar nada) y solo se baja lo cambiado o lo que falta; lo nuevo (lo cifrado, la nota de rescate) se aparta a la
    cuarentena. Se suma la lista de la copia forense por si el virus dejó el mismo tamaño y la misma fecha.
    None si no se puede o son demasiados archivos: entonces se hace la completa, como antes."""
    win = SYSTEM == "windows"
    norm = (lambda x: x.lower()) if win else (lambda x: x)
    cambiados_extra: set = set()
    if incidente:
        evid = STATE_DIR / "forense" / re.sub(r"[^A-Za-z0-9_-]", "_", str(incidente))[:40]
        try:
            for linea in (evid / "CAMBIADOS_RECIENTES.txt").read_text(encoding="utf-8").splitlines():
                if linea.strip():
                    cambiados_extra.add(norm(linea.strip()))
        except OSError:
            pass
        try:
            man = json.loads((evid / "MANIFIESTO_ADQUISICION.json").read_text(encoding="utf-8"))
            for ev in (man.get("evidencias_detector") or []):
                if isinstance(ev, str) and ev.strip():
                    cambiados_extra.add(norm(ev.strip()))
        except (OSError, ValueError, AttributeError):
            pass

    tope = time.time() + 3300
    env = restic_env(cfg)
    r = run_cmd([restic_bin(), "ls", "--json", "--no-lock", snapshot], env=env, timeout=1200)
    if r.returncode != 0:
        return None
    en_copia: dict = {}
    for linea in (r.stdout or "").splitlines():
        try:
            d = json.loads(linea)
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("type") == "file" and d.get("path"):
            local = _desde_snapshot(d["path"])
            en_copia[norm(local)] = (local, d["path"], d.get("size"), _parse_iso_ts(d.get("mtime")))
    es_enlace_dir = getattr(os.path, "isjunction", lambda _r: False)

    # 1. Qué hay que hacer, sin tocar todavía nada
    planes, total_poner = [], 0
    for n, base in enumerate(backup_paths(cfg), 1):
        b = os.path.abspath(base)
        prefijo = norm(b).rstrip("\\/") + os.sep

        def dentro(x, prefijo=prefijo, b=b):
            return norm(x).startswith(prefijo) or norm(x) == norm(b)
        poner, apartar, vistos = [], [], set()
        if os.path.isdir(b):
            for raiz, dirs, archivos in os.walk(b):
                dirs[:] = [d for d in dirs if not _excluida(os.path.join(raiz, d), patrones)
                           and not os.path.islink(os.path.join(raiz, d)) and not es_enlace_dir(os.path.join(raiz, d))]
                for nombre in archivos:
                    fp = os.path.join(raiz, nombre)
                    if _excluida(fp, patrones):
                        continue
                    clave = norm(fp)
                    try:
                        st = os.lstat(fp)
                    except OSError:
                        continue
                    if win and (getattr(st, "st_file_attributes", 0) & 0x00440000):
                        vistos.add(clave)          # OneDrive «solo en la nube»: no se toca ni se descarga
                        continue
                    if not stat.S_ISREG(st.st_mode):
                        apartar.append(fp)         # un enlace u otra cosa rara donde había un archivo
                        continue
                    info = en_copia.get(clave)
                    if info is None:
                        apartar.append(fp)         # nuevo: lo cifrado, la nota de rescate...
                        continue
                    vistos.add(clave)
                    _l, _s, tam, fecha = info
                    if ((tam is not None and st.st_size != tam) or (fecha is not None and abs(st.st_mtime - fecha) > 2)
                            or clave in cambiados_extra):
                        poner.append(clave)
        for clave, (local, _s, _t, _f) in en_copia.items():   # lo que el virus borró (o tapó con una carpeta)
            if not dentro(local) or clave in vistos or _excluida(local, patrones):
                continue
            if os.path.lexists(local) and not os.path.isfile(local):
                apartar.append(local)
            elif os.path.lexists(local):
                continue                           # ya visto como archivo normal
            poner.append(clave)
        poner, apartar = list(dict.fromkeys(poner)), list(dict.fromkeys(apartar))
        total_poner += len(poner)
        planes.append((n, b, poner, apartar))
    if total_poner > 3000 or (len(en_copia) > 1000 and total_poner > len(en_copia) * 0.4):
        log(f"Restauración rápida: son muchos archivos ({total_poner} de {len(en_copia)}); se hace la completa")
        return None

    # 2. Hacerlo: apartar lo nuevo y bajar solo lo necesario
    incluir = "--iinclude" if win else "--include"
    resultados = []
    for n, b, poner, apartar in planes:
        apartados, fallidos = 0, []
        nombre_base = Path(b).name or Path(b).drive.rstrip(":") or "raiz"
        for x in apartar:
            destino = cuarentena / f"{n}_{nombre_base}" / os.path.relpath(x, b)
            try:
                destino.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(x, destino)
                apartados += 1
            except OSError as exc:
                fallidos.append(f"{x}: {exc}")
        lotes, lote, largo = [], [], 0             # de 80 en 80 y sin pasar ~20.000 letras (tope de Windows)
        for clave in poner:
            local, ruta_snap, _t, _f = en_copia[clave]
            pat = _escapar_patron_restic(ruta_snap)
            if lote and (len(lote) >= 80 or largo + len(pat) + 12 > 20000):
                lotes.append(lote)
                lote, largo = [], 0
            lote.append((local, ruta_snap, pat))
            largo += len(pat) + 12
        if lote:
            lotes.append(lote)
        carpetas_nuevas = set()
        for lote in lotes:
            queda = int(tope - time.time())
            if queda < 30:
                fallidos.append("se acabó el tiempo de la restauración rápida")
                break
            with tempfile.TemporaryDirectory(prefix="octopus_limpio_") as tmp:
                args = [restic_bin(), "restore", "--no-lock", snapshot, "--target", tmp]
                for _l, _s, pat in lote:
                    args += [incluir, pat]
                rr = run_cmd(args, env=env, timeout=min(1800, queda))
                for local, ruta_snap, _p in lote:
                    origen = Path(tmp) / ruta_snap.lstrip("/")
                    if not origen.exists() and win:
                        origen = _buscar_sin_mayusculas(Path(tmp), ruta_snap.lstrip("/")) or origen
                    try:
                        if not origen.is_file():
                            raise OSError((rr.stderr or "no está en la copia")[-200:])
                        dst = Path(local)
                        nueva, cur = None, dst.parent
                        while cur != cur.parent and not cur.exists():
                            nueva, cur = cur, cur.parent
                        if nueva is not None:
                            carpetas_nuevas.add(str(nueva))
                        dst.parent.mkdir(parents=True, exist_ok=True)
                        if dst.is_symlink():
                            dst.unlink()
                        elif dst.exists():
                            try:
                                os.chmod(dst, stat.S_IWRITE | stat.S_IREAD)   # de solo lectura: no se podía escribir
                            except OSError:
                                pass
                        shutil.copy2(origen, dst)
                    except OSError as exc:
                        fallidos.append(f"{local}: {exc}")
        # que lo puesto vuelva a ser de su dueño: carpetas recreadas enteras y archivos sueltos; si son muchos, todo
        raices = sorted(carpetas_nuevas, key=len)
        objetivos = list(raices) + [en_copia[c][0] for c in poner
                                    if not any(norm(en_copia[c][0]).startswith(norm(d).rstrip("\\/") + os.sep)
                                               for d in raices)]
        if len(objetivos) <= 50:
            for obj in objetivos:
                devolver_dueno(obj)
        else:
            devolver_dueno(b)
        log(f"Restauración rápida de {b}: {len(poner)} puestos como estaban, {apartados} apartados a la cuarentena"
            + (f", {len(fallidos)} con problemas" if fallidos else ""))
        resultados.append({"ruta": b, "ok": not fallidos, "apartados": apartados, "puestos": len(poner),
                           "no_puestos": fallidos[:50], "rapida": True})
    return resultados


@detector_apartado
def restaurar_limpio(cfg: dict, snapshot: str, incidente: str | None = None) -> dict:
    """Deja las carpetas protegidas como estaban en una copia sana (tras un ataque: archivos cifrados, notas de
    rescate...). Lo que no estaba en esa copia NO se borra: se aparta a la cuarentena (se puede recuperar), y lo que
    nunca se copia (AppData\\Local, cachés...) no se toca. Antes se borraba TODO lo de la carpeta y se perdían, por
    ejemplo, los perfiles de Chrome y los programas instalados en AppData\\Local (revisión del 29/12/2026)."""
    suspender_detector(600)
    env = restic_env(cfg)
    patrones = _patrones_excluidos(cfg)
    cuarentena = STATE_DIR / "cuarentena" / datetime.now().strftime("%Y%m%d-%H%M%S")
    resultados = []
    rapidos = None
    try:
        rapidos = _restaurar_rapido(cfg, snapshot, incidente, patrones, cuarentena)
    except Exception as exc:              # nunca dejar sin restaurar por esto: se hace como antes
        log(f"La restauración rápida no se pudo hacer ({exc}); se hace la completa")
        rapidos = None
    for base in ([] if rapidos is not None else backup_paths(cfg)):
        in_snap = snapshot_path(base)
        with tempfile.TemporaryDirectory(prefix="octopus_limpio_") as tmp:
            incluir = "--iinclude" if SYSTEM == "windows" else "--include"
            r = run_cmd([restic_bin(), "restore", snapshot, "--target", tmp, incluir, in_snap], env=env)
            restored = Path(tmp) / in_snap.lstrip("/")
            if not restored.exists() and SYSTEM == "windows":
                restored = _buscar_sin_mayusculas(Path(tmp), in_snap.lstrip("/")) or restored
            if r.returncode != 0 or not restored.exists():
                log(f"Restauración limpia de {base}: no se pudo ({(r.stderr or 'no está en la copia').strip()[:200]})")
                resultados.append({"ruta": base, "ok": False, "error": (r.stderr or "no esta en la copia")[:300]})
                continue
            apartados = 0
            if os.path.isdir(base):
                for raiz, dirs, archivos in os.walk(base):
                    dirs[:] = [d for d in dirs if not _excluida(os.path.join(raiz, d), patrones)
                               and not os.path.islink(os.path.join(raiz, d))
                               and not getattr(os.path, "isjunction", lambda _r: False)(os.path.join(raiz, d))]
                    for nombre in archivos:
                        actual = os.path.join(raiz, nombre)
                        if _excluida(actual, patrones):
                            continue
                        rel = os.path.relpath(actual, base)
                        if (restored / rel).exists() or (SYSTEM == "windows" and _buscar_sin_mayusculas(restored, rel)):
                            continue                  # se sustituye por el de la copia
                        # con su número delante: dos carpetas protegidas con el mismo nombre no se mezclan
                        nombre_base = Path(base).name or Path(base).drive.rstrip(":") or "raiz"   # (D:\\ entero)
                        destino = cuarentena / f"{len(resultados) + 1}_{nombre_base}" / rel
                        try:
                            destino.parent.mkdir(parents=True, exist_ok=True)
                            shutil.move(actual, destino)
                            apartados += 1
                        except OSError as exc:
                            log(f"No se pudo apartar {actual}: {exc}")
                fallidos = []
                try:
                    shutil.copytree(restored, base, dirs_exist_ok=True)
                except shutil.Error as exc:     # algún archivo abierto o bloqueado: el resto se copia igual
                    fallidos = [str(e[1]) for e in exc.args[0]][:50] if exc.args and isinstance(exc.args[0], list) else [str(exc)]
                    log(f"Restauración limpia de {base}: {len(fallidos)} archivos no se pudieron poner (abiertos o bloqueados)")
                devolver_dueno(base)
            else:
                fallidos = []
                shutil.copy2(restored, base)
            resultados.append({"ruta": base, "ok": not fallidos, "apartados": apartados, "no_puestos": fallidos})
            if apartados:
                log(f"Restauración limpia de {base}: {apartados} archivos que no estaban en la copia, apartados en {cuarentena}")
    if rapidos is not None:
        resultados = rapidos
    aceptar_senuelos_actuales()
    suspender_detector(120)
    _detector_state["mtimes"] = {}
    ok = all(r["ok"] for r in resultados) and resultados
    return {"status": "success" if ok else "error", "resultados": resultados, "cuarentena": str(cuarentena),
            "message": "" if ok else "Alguna ruta no se pudo restaurar"}


def _sid_perfil(ruta: str) -> str | None:
    """En Windows, la cuenta dueña del perfil (C:\\Users\\X) donde está esta ruta, o None."""
    if SYSTEM != "windows":
        return None
    try:
        import winreg
        n = os.path.normcase(os.path.abspath(ruta))
        clave = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\ProfileList"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, clave) as k:
            for i in range(winreg.QueryInfoKey(k)[0]):
                sid = winreg.EnumKey(k, i)
                if not sid.startswith("S-1-5-21-"):
                    continue                       # solo personas (no SYSTEM ni servicios)
                with winreg.OpenKey(k, sid) as ks:
                    perfil = os.path.normcase(os.path.expandvars(winreg.QueryValueEx(ks, "ProfileImagePath")[0]))
                if n == perfil or n.startswith(perfil.rstrip("\\") + "\\"):
                    return sid
    except OSError:
        pass
    return None


def _devolver_dueno_posix(ruta: str) -> None:
    """Linux y Mac: el agente es root y lo recuperado quedaba a nombre de root (la persona no podía ni moverlo).
    Dentro de /home/<persona> o /Users/<persona> se devuelve a esa persona, sin seguir enlaces y sin salir de su
    carpeta (revisión 10 de Antigravity). Fuera de ahí no se toca."""
    if not hasattr(os, "geteuid") or os.geteuid() != 0 or not os.path.lexists(ruta):
        return
    ab = os.path.abspath(ruta).rstrip("/")
    if ab in ("/home", "/Users") and os.path.isdir(ab) and not os.path.islink(ab):   # todas: cada una a su dueño
        for nombre in os.listdir(ab):
            hijo = os.path.join(ab, nombre)
            if os.path.isdir(hijo) and not os.path.islink(hijo):
                _devolver_dueno_posix(hijo)
        return
    m = re.match(r"^(/home|/Users)/([^/]+)(/|$)", ab)
    if not m or m.group(2) in ("Shared", "Guest"):
        return
    try:
        import pwd
        pw = pwd.getpwnam(m.group(2))
    except (ImportError, KeyError):
        return
    perfil = os.path.realpath(f"{m.group(1)}/{m.group(2)}")
    real = os.path.realpath(ruta)
    if real != perfil and not real.startswith(perfil + "/"):
        log(f"No se devuelve el dueño de {ruta}: en realidad está fuera de la carpeta de esa persona")
        return

    def poner(x):
        try:
            os.lchown(x, pw.pw_uid, pw.pw_gid)
        except OSError:
            pass
    cur = os.path.dirname(real)                    # carpetas de por medio que el agente acaba de crear (de root)
    while cur.startswith(perfil + "/"):
        try:
            if os.lstat(cur).st_uid == 0:
                poner(cur)
        except OSError:
            break
        cur = os.path.dirname(cur)
    poner(ruta)
    if os.path.isdir(ruta) and not os.path.islink(ruta):
        for raiz, dirs, archivos in os.walk(ruta):          # os.walk no entra en enlaces a carpetas
            for nombre in dirs + archivos:
                poner(os.path.join(raiz, nombre))


def devolver_dueno(ruta: str) -> None:
    """Lo recuperado lo escribe el agente (SYSTEM) y quedaba a su nombre: se devuelve a la persona del perfil, para
    que sea suyo como antes (visto en el portátil de pruebas, 29/12/2026). Fuera de C:\\Users no se toca."""
    if SYSTEM != "windows":
        _devolver_dueno_posix(ruta)
        return
    if not os.path.exists(ruta):
        return
    sid = _sid_perfil(ruta)
    if not sid:
        # C:\\Users entero (restauración limpia): cada perfil, a su persona
        if os.path.isdir(ruta):
            for nombre in os.listdir(ruta):
                hijo = os.path.join(ruta, nombre)
                if os.path.isdir(hijo) and not os.path.islink(hijo) and _sid_perfil(hijo):
                    devolver_dueno(hijo)
        return
    # /L: un enlace (junction) se trata como enlace, sin seguirlo. Si no, un usuario podía poner dentro de su carpeta
    # un enlace a C:\\Windows y, al recuperar, quedarse dueño de carpetas del sistema (revisión de Antigravity).
    # Y la ruta real tiene que seguir dentro del perfil.
    real = os.path.normcase(os.path.realpath(ruta))
    perfil = _sid_perfil(real)
    if perfil != sid:
        log(f"No se devuelve el dueño de {ruta}: en realidad está fuera de la carpeta de esa persona")
        return
    r = run_cmd(["icacls", ruta, "/setowner", "*" + sid, "/T", "/L", "/C", "/Q"], timeout=1800)
    if r.returncode != 0:
        log(f"No se pudo devolver el dueño de {ruta}: {(r.stderr or r.stdout or '').strip()[:200]}")


def mostrar_aviso(titulo: str, mensaje: str) -> dict:
    """Muestra un aviso al usuario del equipo y lo deja escrito en un archivo visible."""
    texto = f"{titulo}\n\n{mensaje}\n"
    hechos = []
    try:
        if SYSTEM == "windows":
            pub = Path(os.environ.get("PUBLIC", "C:\\Users\\Public")) / "Desktop" / "AVISO_SEGURIDAD.txt"
            pub.parent.mkdir(parents=True, exist_ok=True)
            pub.write_text(texto, encoding="utf-8")
            hechos.append(str(pub))
            if shutil.which("msg"):
                run_cmd(["msg", "*", "/TIME:0", f"{titulo}\n\n{mensaje}"], timeout=30)
                hechos.append("ventana emergente (msg)")
        else:
            homes = Path("/Users") if SYSTEM == "darwin" else Path("/home")
            for home in [Path("/root")] + [p for p in homes.glob("*") if p.is_dir() and p.name != "Shared"]:
                destinos = [home / "AVISO_SEGURIDAD.txt"]
                for escritorio in ("Escritorio", "Desktop"):
                    if (home / escritorio).is_dir():
                        destinos.append(home / escritorio / "AVISO_SEGURIDAD.txt")
                for f in destinos:
                    try:
                        f.write_text(texto, encoding="utf-8")
                        if home.name != "root":
                            shutil.chown(f, user=home.name)
                        hechos.append(str(f))
                    except Exception:
                        pass
            try:
                motd = Path("/etc/motd")
                orig = STATE_DIR / "motd.orig"
                STATE_DIR.mkdir(parents=True, exist_ok=True)
                if not orig.exists():
                    orig.write_text(motd.read_text() if motd.exists() else "")
                motd.write_text("\n" + "*" * 70 + "\n" + texto + "*" * 70 + "\n\n" + orig.read_text())
                hechos.append("mensaje al iniciar sesion")
            except Exception:
                pass
            if shutil.which("wall"):
                subprocess.run(["wall"], input=texto, text=True, errors="replace", capture_output=True, timeout=10)
                hechos.append("terminales abiertos (wall)")
            if shutil.which("notify-send") and shutil.which("loginctl"):
                ses = run_cmd(["loginctl", "list-sessions", "--no-legend"], timeout=10).stdout or ""
                for line in ses.splitlines():
                    parts = line.split()
                    if len(parts) >= 3:
                        uid, user = parts[1], parts[2]
                        run_cmd(["sudo", "-u", user, f"DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/{uid}/bus",
                                 "notify-send", "-u", "critical", titulo, mensaje], timeout=10)
                hechos.append("notificacion de escritorio")
        log(f"Aviso mostrado al usuario: {hechos}")
        return {"status": "success", "donde": hechos}
    except Exception as exc:
        return {"status": "error", "message": str(exc)}


def eliminar_amenaza(cfg: dict, rutas: list) -> dict:
    """Borra del equipo los archivos maliciosos indicados (solo dentro de las carpetas protegidas)."""
    suspender_detector(120)
    borrados, rechazados, no_existen = [], [], []
    for r in rutas[:500]:
        r = str(r)
        if not path_protegida(cfg, r):
            rechazados.append(r)
            continue
        p = os.path.abspath(r)
        if not os.path.lexists(p):
            no_existen.append(r)
            continue
        try:
            if os.path.isdir(p) and not os.path.islink(p):
                shutil.rmtree(p)
            else:
                os.remove(p)
            borrados.append(r)
        except OSError as exc:
            rechazados.append(f"{r} ({exc})")
    log(f"Amenaza eliminada: {len(borrados)} borrados, {len(no_existen)} ya no existian, {len(rechazados)} rechazados")
    return {"status": "success" if not rechazados else "error", "borrados": borrados, "no_existian": no_existen,
            "rechazados": rechazados, "message": "" if not rechazados else "Algunas rutas no se pudieron borrar"}


def quitar_aviso() -> dict:
    """Al cerrar el incidente se quita también el cartel del escritorio (antes se quedaba para siempre)."""
    if SYSTEM == "windows":
        carteles = [Path(os.environ.get("PUBLIC", "C:\\Users\\Public")) / "Desktop" / "AVISO_SEGURIDAD.txt"]
    else:
        orig = STATE_DIR / "motd.orig"
        if orig.exists():
            Path("/etc/motd").write_text(orig.read_text())
            orig.unlink()
        homes = Path("/Users") if SYSTEM == "darwin" else Path("/home")
        carteles = []
        for home in [Path("/root")] + [p for p in homes.glob("*") if p.is_dir() and p.name != "Shared"]:
            carteles += [home / "AVISO_SEGURIDAD.txt", home / "Escritorio" / "AVISO_SEGURIDAD.txt",
                         home / "Desktop" / "AVISO_SEGURIDAD.txt"]
    for f in carteles:
        try:
            if f.is_file() and not f.is_symlink():
                f.unlink()
        except OSError:
            pass
    return {"status": "success"}


# Rutas que NUNCA se tratan como carpeta protegida: restaurar "en limpio" una de ellas borraria el sistema,
# y leerlas (/proc, /sys, /dev) puede bloquear la copia.
_RUTAS_PROHIBIDAS_LINUX = {"/", "/bin", "/boot", "/dev", "/etc", "/lib", "/lib32", "/lib64", "/proc", "/run",
                           "/sbin", "/sys", "/usr", "/var", "/var/lib", "/var/log", "/tmp", "/opt"}
_PREFIJOS_PROHIBIDOS_LINUX = ("/proc/", "/sys/", "/dev/", "/run/")


def _lista_rutas(valor) -> list[str]:
    """Acepta lista, texto JSON ('["/a","/b"]') o texto separado por comas/;. Nunca trocea letra a letra."""
    if not valor:
        return []
    if isinstance(valor, (list, tuple)):
        return [str(v).strip() for v in valor if str(v).strip()]
    texto = str(valor).strip()
    if texto.startswith("["):
        try:
            datos = json.loads(texto)
            if isinstance(datos, list):
                return [str(v).strip() for v in datos if str(v).strip()]
        except ValueError:
            texto = texto.strip("[]")
    return [p.strip().strip("'\"") for p in re.split(r"[;,]", texto) if p.strip().strip("'\"")]


def ruta_permitida(p: str) -> bool:
    if SYSTEM == "windows":
        n = os.path.normcase(os.path.abspath(p)).rstrip("\\/")
        prohibidas = {os.path.normcase(x).rstrip("\\") for x in
                      ("C:\\", "C:\\Windows", "C:\\Program Files", "C:\\Program Files (x86)", "C:\\ProgramData")}
        sistema = os.path.normcase(os.environ.get("SystemDrive", "C:")).rstrip("\\/")
        # otro disco entero (D:\\, E:\\) sí se puede copiar; el del sistema no (revisión de Antigravity)
        if len(n) <= 2:
            return n != sistema and len(n) == 2 and n[1] == ":"
        return n not in prohibidas and not n.startswith(os.path.normcase("C:\\Windows\\"))
    n = os.path.normpath(os.path.abspath(p))
    if SYSTEM == "darwin":
        if n in {"/", "/System", "/Library", "/Applications", "/private", "/usr", "/bin", "/sbin", "/var", "/etc",
                 "/tmp", "/opt", "/Volumes", "/Users"} - {"/Users"} or n.startswith(("/System/", "/private/", "/dev/")):
            return False
        return True
    return n not in _RUTAS_PROHIBIDAS_LINUX and not (n + "/").startswith(_PREFIJOS_PROHIBIDOS_LINUX)


def backup_paths(cfg: dict, extra=None) -> list[str]:
    paths = _lista_rutas(cfg.get("backup_paths"))
    paths += _lista_rutas(extra)
    if not paths:
        # el agente es SYSTEM en Windows: su «carpeta personal» es la del sistema, no la de la persona
        paths = [os.path.join(os.environ.get("SystemDrive", "C:") + "\\", "Users")] if SYSTEM == "windows" \
            else [str(Path.home())]
    # lo traído de otro equipo («Pasar a un ordenador nuevo») fuera de esas carpetas: que también se copie
    for extra_srv in _lista_rutas(AJUSTES_SERVIDOR.get("rutas_extra")):
        if os.path.isabs(extra_srv) and not _es_del_sistema(extra_srv) and ruta_permitida(os.path.realpath(extra_srv)):
            paths.append(extra_srv)
    # una carpeta que ya está dentro de otra de la lista no se copia dos veces (sea cual sea el orden)
    norm = (lambda x: os.path.normcase(os.path.abspath(x)).rstrip("\\/") + os.sep)
    paths = [p for p in paths if not any(q != p and norm(p).startswith(norm(q)) and norm(p) != norm(q)
                                         for q in paths)]
    # quitar duplicados, rutas inexistentes y rutas de sistema
    seen, result = set(), []
    for p in paths:
        if p in seen or not os.path.exists(p):
            continue
        seen.add(p)
        if not ruta_permitida(p):
            log(f"Ruta ignorada por seguridad (carpeta del sistema): {p}")
            continue
        result.append(p)
    return result


EXCLUSIONES_MAC = ["/Users/*/Library/Caches", "/Users/*/Library/Logs", "/Users/*/.Trash", "*.tmp", ".DS_Store"]
EXCLUSIONES_WINDOWS = ["C:\\Users\\*\\AppData\\Local", "C:\\Users\\*\\AppData\\LocalLow",
                       "C:\\Users\\*\\NTUSER.DAT*", "C:\\Users\\*\\ntuser.dat*", "*.tmp", "~$*",
                       # (un disco entero como D:\\: la papelera y lo del sistema, fuera)
                       "$RECYCLE.BIN", "$Recycle.Bin", "System Volume Information"]


# Ajustes que manda el servidor en cada consulta (se pueden cambiar en el panel sin reinstalar nada)
AJUSTES_SERVIDOR: dict = {}
_ajustes_cache_ultimo = [""]


def _ajustes_cache_archivo() -> Path:
    return STATE_DIR / "ajustes_servidor.json"   # en la carpeta del agente (solo sistema y administradores)


def guardar_ajustes_cache() -> None:
    try:
        texto = json.dumps(AJUSTES_SERVIDOR, sort_keys=True)
        if texto != _ajustes_cache_ultimo[0]:
            _ajustes_cache_archivo().write_text(texto, encoding="utf-8")
            _ajustes_cache_ultimo[0] = texto
            if SYSTEM != "windows":
                os.chmod(_ajustes_cache_archivo(), 0o600)
    except OSError:
        pass


def leer_ajustes_cache() -> bool:
    try:
        d = json.loads(_ajustes_cache_archivo().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if isinstance(d, dict) and d:
        AJUSTES_SERVIDOR.update(d)
        return True
    return False

# ---------------------------------------------------------------- copia completa del equipo (opcional)
# Todo el disco del sistema salvo lo que no sirve para nada al recuperar (temporales, papelera, memoria virtual,
# caches). Sirve para reconstruir un equipo: se reinstala el sistema, el agente, y se recupera todo de esta copia.
EXCL_COMPLETA_WINDOWS = ["C:\\pagefile.sys", "C:\\hiberfil.sys", "C:\\swapfile.sys", "C:\\$Recycle.Bin",
                         "C:\\System Volume Information", "C:\\Windows\\Temp", "C:\\Windows\\SoftwareDistribution\\Download",
                         "C:\\Users\\*\\AppData\\Local\\Temp", "C:\\Users\\*\\AppData\\Local\\*\\Cache",
                         "C:\\ProgramData\\Microsoft\\Windows Defender\\Scans", "*.tmp"]
EXCL_COMPLETA_LINUX = ["/proc", "/sys", "/dev", "/run", "/tmp", "/var/tmp", "/var/cache", "/mnt", "/media",
                       "/lost+found", "/swapfile", "/swap.img", "/var/lib/docker", "/var/lib/containerd",
                       "/home/*/.cache", "/root/.cache"]
EXCL_COMPLETA_MAC = ["/System/Volumes/Data/private/var/vm", "/System/Volumes/Data/private/tmp",
                     "/System/Volumes/Data/private/var/folders", "/System/Volumes/Data/Volumes",
                     "/System/Volumes/Data/.Spotlight-V100", "/System/Volumes/Data/.fseventsd",
                     "/System/Volumes/Data/Users/*/Library/Caches", "/System/Volumes/Data/Users/*/.Trash"]


def rutas_completas() -> list[str]:
    # OCTOPUS_RUTA_COMPLETA: otra raiz (o varias separadas por ";"), p. ej. un servidor con los datos en otro disco
    if os.environ.get("OCTOPUS_RUTA_COMPLETA"):
        return [r for r in os.environ["OCTOPUS_RUTA_COMPLETA"].split(";") if r.strip()]
    if SYSTEM == "windows":
        return [(os.environ.get("SystemDrive") or "C:") + "\\"]
    if SYSTEM == "darwin":
        return ["/System/Volumes/Data"]   # en macOS el disco "/" del sistema es de solo lectura: los datos van aqui
    return ["/"]


def copia_completa(cfg: dict, esperar: float = 0) -> dict:
    """Copia de todo el disco del sistema (etiqueta 'completa'), aparte de la copia diaria de las carpetas."""
    if not _BACKUP_LOCK.acquire(espera=esperar):
        return {"status": "error", "message": "Ya hay una copia en curso en este equipo"}
    try:
        log("Copia completa del equipo")
        binary = restic_bin()
        if not _restic_ready(binary):
            return {"status": "error", "message": f"restic no encontrado: {binary}"}
        err = asegurar_repo(cfg)
        if err:
            return err
        excl = EXCL_COMPLETA_WINDOWS if SYSTEM == "windows" else EXCL_COMPLETA_MAC if SYSTEM == "darwin" else EXCL_COMPLETA_LINUX
        cmd = [binary, "backup", *rutas_completas(), "--tag", "octopus-agent", "--tag", "completa",
               "--host", agent_host(cfg), "--json"]
        for e in [*excl, *discos_de_vms()]:   # las máquinas virtuales ya se copian aparte (y coherentes)
            cmd += ["--exclude", e]
        kbps = limite_subida(AJUSTES_SERVIDOR)
        if kbps:
            cmd += ["--limit-upload", str(kbps)]
        if SYSTEM == "windows":
            cmd.append("--use-fs-snapshot")
        else:
            cmd.append("--one-file-system")
        result = ejecutar_copia(cmd, restic_env(cfg), tipo="completa")
        if result.returncode not in (0, 3):
            log(f"Copia completa fallida: {(result.stderr or '').strip()[-300:]}")
            return {"status": "error", "message": (result.stderr or result.stdout)[-1000:]}
        snap = ""
        for line in (result.stdout or "").splitlines():
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if d.get("message_type") == "summary":
                snap = d.get("snapshot_id", "")
        try:
            STATE_DIR.mkdir(parents=True, exist_ok=True)
            (STATE_DIR / "ultima_copia_completa.txt").write_text(datetime.now().isoformat(timespec="seconds"))
        except OSError:
            pass
        log(f"Copia completa OK snapshot={snap}")
        r = {"status": "success", "snapshot_id": snap, "paths": rutas_completas(), "host": agent_host(cfg), "completa": True}
        if result.returncode == 3:
            r["aviso"] = "Algunos archivos no se pudieron leer (en uso o sin permiso)"
        return r
    finally:
        _BACKUP_LOCK.release()


def toca_copia_completa(ahora: datetime | None = None) -> bool:
    """Si esta activada y la ultima copia completa tiene mas de N dias (7 por defecto)."""
    if not AJUSTES_SERVIDOR.get("copia_completa"):
        return False
    try:
        dias = float(AJUSTES_SERVIDOR.get("copia_completa_dias") or 7)
    except (TypeError, ValueError):
        dias = 7
    try:
        ultima = datetime.fromisoformat((STATE_DIR / "ultima_copia_completa.txt").read_text().strip())
    except (OSError, ValueError):
        return True
    return ((ahora or datetime.now()) - ultima).total_seconds() >= dias * 86400 - 3600


# ---------------------------------------------------------------- copias de las máquinas virtuales (opcional)
# La lógica de cada hipervisor está en octopus_vms.py (va junto al agente). Aquí solo se decide cuándo y se reparte.
def _vms_mod():
    try:
        import octopus_vms
        return octopus_vms
    except ImportError:
        return None


def _imagen_mod():
    try:
        import octopus_imagen
        return octopus_imagen
    except ImportError:
        return None


def ajustes_imagen() -> dict:
    """Imagen de disco de Windows: {activa, destino, dias} (ficha del equipo → Copia «imagen de disco»)."""
    v = AJUSTES_SERVIDOR.get("imagen")
    return v if isinstance(v, dict) else {}


def toca_imagen(ahora: datetime | None = None) -> bool:
    aj = ajustes_imagen()
    if not aj.get("activa") or not aj.get("destino") or _imagen_mod() is None:
        return False
    try:
        dias = float(aj.get("dias") or 7)
        ultima = datetime.fromisoformat((STATE_DIR / "ultima_imagen.txt").read_text().strip())
    except (OSError, ValueError, TypeError):
        return True
    return ((ahora or datetime.now()) - ultima).total_seconds() >= dias * 86400


def _versiones_imagen(mod, dest: str) -> list:
    aj = ajustes_imagen()
    try:
        return mod.versiones(dest, aj.get("usuario") or None, aj.get("clave") or None)
    except TypeError:
        return mod.versiones(dest)


@detector_apartado
def imagen_disco(cfg: dict, programada: bool = False) -> dict:
    mod = _imagen_mod()
    if mod is None:
        return {"status": "error", "message": "Falta octopus_imagen.py junto al agente (reinstala el agente desde el panel)"}
    destino = str(ajustes_imagen().get("destino") or "")
    if not destino:
        return {"status": "error", "message": "Elige primero dónde guardar la imagen (ficha del equipo)"}
    suspender_detector(12 * 3600)
    aj = ajustes_imagen()
    try:
        r = mod.hacer(destino, mirar_si_ocupado=programada, usuario=aj.get("usuario") or None,
                      clave=aj.get("clave") or None)
    except TypeError:                      # octopus_imagen.py antiguo (sin carpeta de red con usuario)
        r = mod.hacer(destino, mirar_si_ocupado=programada)
    finally:
        # al acabar (bien, mal o pospuesta) el detector vuelve enseguida: antes se quedaba 12 horas apagado
        # (revisión de Antigravity, 29/12/2026)
        suspender_detector(120)
    aceptar_senuelos_actuales()
    if r.get("status") == "success":
        try:
            (STATE_DIR / "ultima_imagen.txt").write_text(datetime.now().isoformat())
        except OSError:
            pass
    log(f"Imagen de disco: {r.get('status')} {r.get('message', '')}".strip())
    return r


def ajustes_vms() -> dict:
    """Lo que ha elegido el panel para este equipo: {activa, dias, excluir: [nombres]}."""
    v = AJUSTES_SERVIDOR.get("vms")
    return v if isinstance(v, dict) else {}


def _ctx_vms(cfg: dict) -> dict:
    opts = []
    kbps = limite_subida(AJUSTES_SERVIDOR)
    if kbps:
        opts += ["--limit-upload", str(kbps)]
    return {"bin": restic_bin(), "env": restic_env(cfg), "host": agent_host(cfg), "opts": opts, "dir": str(STATE_DIR)}


def copia_vms(cfg: dict, solo=None, esperar: float = 0) -> dict:
    """Copia completa de cada máquina virtual del equipo (salvo las que el panel haya dejado fuera)."""
    mod = _vms_mod()
    if mod is None:
        return {"status": "error", "message": "Falta octopus_vms.py junto al agente (reinstala el agente desde el panel)"}
    if not _BACKUP_LOCK.acquire(espera=esperar):
        return {"status": "error", "message": "Ya hay una copia en curso en este equipo"}
    pasos: list[str] = []

    def paso(texto: str) -> None:
        pasos.append(f"[{datetime.now():%H:%M:%S}] {texto}")
        log(texto)
    try:
        binary = restic_bin()
        if not _restic_ready(binary):
            return {"status": "error", "message": f"restic no encontrado: {binary}"}
        err = asegurar_repo(cfg)
        if err:
            return err
        aj = ajustes_vms()
        # por nombre o por su identificador (así, si se le cambia el nombre, se sigue copiando: revisión 13)
        fuera = set(aj.get("excluir") or []) | set(aj.get("excluir_ids") or [])
        # una máquina que aparece después no se copia sola: el panel avisa y la persona elige (si el panel manda
        # «conocidas»; los paneles antiguos no lo mandan y se copian todas menos las de «excluir», como antes)
        conocidas = aj.get("conocidas")
        conocidas = (set(conocidas) | set(aj.get("conocidas_ids") or [])) if isinstance(conocidas, list) else None
        solo = set(solo or [])
        todas = mod.detectar()

        def es(v, conjunto):
            return v["nombre"] in conjunto or (v.get("id") and str(v.get("id")) in conjunto)
        vms = [v for v in todas if not es(v, fuera) and (not solo or v["nombre"] in solo)
               and (conocidas is None or solo or es(v, conocidas))]
        if not vms:
            if todas and not solo:       # las hay, pero se eligió no copiar ninguna: no es un fallo
                return {"status": "success", "vms": [], "pasos": pasos,
                        "message": "No hay ninguna máquina virtual elegida para copiar"}
            return {"status": "error", "message": "No se ha encontrado ninguna máquina virtual que copiar en este equipo"}
        ctx = _ctx_vms(cfg)
        resultados = []
        for vm in vms:
            paso(f"Máquina virtual {vm['nombre']} ({mod.HIPERVISORES.get(vm['hipervisor'], vm['hipervisor'])}, "
                 f"{vm['estado']}): copiando entera")
            r = mod.copiar(ctx, vm)
            resultados.append(r)
            paso(f"  {vm['nombre']}: " + ("copiada" + (f" (aviso: {r['aviso']})" if r.get("aviso") else "")
                                         if r.get("status") == "success" else f"FALLÓ: {r.get('message', '')[:200]}"))
        bien = [r for r in resultados if r.get("status") == "success"]
        if bien:
            try:
                STATE_DIR.mkdir(parents=True, exist_ok=True)
                (STATE_DIR / "ultima_copia_vms.txt").write_text(datetime.now().isoformat(timespec="seconds"))
            except OSError:
                pass
            if aj.get("activa") and aj.get("solo"):
                # con «solo la máquina virtual» esta ES la copia del equipo, también si se pide desde el panel: si
                # no, a las 26 h se repetía cada 10 min y el reloj se ponía en rojo (revisiones 12 y 13)
                _apuntar_copia()
                estado_usuario(True, "")
        mal = [r for r in resultados if r.get("status") != "success"]
        res = {"status": "success" if not mal else "error", "vms": resultados, "pasos": pasos}
        if mal:
            res["message"] = "No se pudo copiar: " + "; ".join(f"{r.get('nombre')}: {r.get('message', '')[:150]}" for r in mal)
        return res
    finally:
        _BACKUP_LOCK.release()


def toca_copia_vms(ahora: datetime | None = None) -> bool:
    """Si está activada y la última copia de las máquinas virtuales tiene más de N días (1 por defecto)."""
    aj = ajustes_vms()
    if not aj.get("activa"):
        return False
    try:
        dias = float(aj.get("dias") or 1)
    except (TypeError, ValueError):
        dias = 1
    try:
        ultima = datetime.fromisoformat((STATE_DIR / "ultima_copia_vms.txt").read_text().strip())
    except (OSError, ValueError):
        return True
    return ((ahora or datetime.now()) - ultima).total_seconds() >= dias * 86400 - 3600


def discos_de_vms() -> list[str]:
    """Discos y configuración de las máquinas virtuales (para no copiarlos dos veces en la copia completa)."""
    mod = _vms_mod()
    if mod is None or not ajustes_vms().get("activa"):
        return []
    try:
        return [p for v in mod.detectar() for p in v.get("discos", []) + v.get("config", [])]
    except Exception:
        return []


# ---------------------------------------------------------------- copias de las bases de datos (opcional)
# La lógica de cada motor está en octopus_bd.py (va junto al agente). Aquí solo se decide cuándo y se reparte.
def _bd_mod():
    try:
        import octopus_bd
        return octopus_bd
    except ImportError:
        return None


def ajustes_bd() -> dict:
    """Lo que ha elegido el panel para este equipo: {activa, horas, excluir: ['motor:instancia:nombre'], cred}."""
    v = AJUSTES_SERVIDOR.get("bd")
    return v if isinstance(v, dict) else {}


def _ctx_bd(cfg: dict) -> dict:
    ctx = _ctx_vms(cfg)
    ctx["cred"] = ajustes_bd().get("cred") or {}
    return ctx


def clave_bd(b: dict) -> str:
    return f"{b.get('motor')}:{b.get('instancia', 'local')}:{b.get('nombre')}"


def copia_bd(cfg: dict, solo=None) -> dict:
    """Copia «consciente» de cada base de datos del equipo (salvo las que el panel haya dejado fuera)."""
    mod = _bd_mod()
    if mod is None:
        return {"status": "error", "message": "Falta octopus_bd.py junto al agente (reinstala el agente desde el panel)"}
    if not _BD_LOCK.acquire(blocking=False):
        return {"status": "error", "message": "Ya se están copiando las bases de datos de este equipo"}
    pasos: list[str] = []

    def paso(texto: str) -> None:
        pasos.append(f"[{datetime.now():%H:%M:%S}] {texto}")
        log(texto)
    try:
        if not _restic_ready(restic_bin()):
            return {"status": "error", "message": f"restic no encontrado: {restic_bin()}"}
        err = asegurar_repo(cfg)
        if err:
            return err
        ctx = _ctx_bd(cfg)
        fuera, solo = set(ajustes_bd().get("excluir") or []), set(solo or [])
        motores = mod.detectar(ctx["cred"])
        sin_permiso = [m for m in motores if m.get("acceso") != "ok"]
        bases = [b for m in motores for b in m.get("bases", [])
                 if clave_bd(b) not in fuera and (not solo or clave_bd(b) in solo)]
        if not bases and not sin_permiso:
            return {"status": "error", "message": "No se ha encontrado ninguna base de datos que copiar en este equipo"}
        resultados = []
        for b in bases:
            paso(f"Base de datos {b['nombre']} ({mod.MOTORES.get(b['motor'], b['motor'])}): copiando")
            r = mod.copiar(ctx, b)
            resultados.append(r)
            paso(f"  {b['nombre']}: " + ("copiada" if r.get("status") == "success" else f"FALLÓ: {r.get('message', '')[:200]}"))
        if any(r.get("status") == "success" for r in resultados):
            try:
                STATE_DIR.mkdir(parents=True, exist_ok=True)
                (STATE_DIR / "ultima_copia_bd.txt").write_text(datetime.now().isoformat(timespec="seconds"))
            except OSError:
                pass
        mal = [f"{r.get('nombre')}: {r.get('message', '')[:150]}" for r in resultados if r.get("status") != "success"]
        mal += [f"{mod.MOTORES.get(m['motor'], m['motor'])}: {m.get('mensaje', '')[:200]}" for m in sin_permiso]
        res = {"status": "success" if not mal else "error", "bases": resultados, "pasos": pasos}
        if mal:
            res["message"] = "No se pudo copiar: " + "; ".join(mal)
        return res
    finally:
        _BD_LOCK.release()


def toca_copia_bd(ahora: datetime | None = None) -> bool:
    """Si está activada y la última copia de las bases de datos tiene más de N horas (24, 4 o 1)."""
    aj = ajustes_bd()
    if not aj.get("activa"):
        return False
    try:
        horas = float(aj.get("horas") or 24)
    except (TypeError, ValueError):
        horas = 24
    try:
        ultima = datetime.fromisoformat((STATE_DIR / "ultima_copia_bd.txt").read_text().strip())
    except (OSError, ValueError):
        return True
    return ((ahora or datetime.now()) - ultima).total_seconds() >= horas * 3600 - 300


def bd_loop() -> None:
    """Las copias de bases de datos pueden ser cada hora: este hilo mira cada 5 minutos si ya toca."""
    time.sleep(120)
    while True:
        try:
            if toca_copia_bd() and not esta_aislado():
                r = copia_bd(load_config())
                log(f"Copia de bases de datos: {r.get('status')} {r.get('message', '')}".strip())
        except Exception as exc:
            log(f"Copia de bases de datos: {exc}")
        time.sleep(300)


def limite_subida(ajustes: dict, ahora: datetime | None = None) -> int:
    """KB/s maximos para la copia (0 = sin limite). Con 'solo_horario', solo de lunes a viernes de 8 a 20 h."""
    try:
        kbps = int(ajustes.get("limite_kbps") or 0)
    except (TypeError, ValueError):
        return 0
    if kbps <= 0:
        return 0
    ahora = ahora or datetime.now()
    if ajustes.get("solo_horario", True) and not (ahora.weekday() < 5 and 8 <= ahora.hour < 20):
        return 0
    return kbps


# ---- modo discreto: que la copia no se note (la lógica está en octopus_discreto.py, junto al agente)
def _discreto_mod():
    try:
        import octopus_discreto
        return octopus_discreto
    except ImportError:
        return None


def ajustes_discreto() -> dict:
    """Lo que ha elegido el panel (Ajustes → Funciones → Modo discreto). Si aún no se sabe: encendido."""
    v = AJUSTES_SERVIDOR.get("discreto")
    return v if isinstance(v, dict) else {"activo": True, "bateria": True}


# ---- barra de progreso: lo que va copiando ahora mismo (lo lee el panel, también si la copia es de otro proceso)
def _archivo_progreso() -> Path:
    return log_file().parent / "progreso_copia.json"


def escribir_progreso(p: dict) -> None:
    try:
        tmp = _archivo_progreso().with_suffix(".tmp")
        tmp.write_text(json.dumps(p), encoding="utf-8")
        os.replace(tmp, _archivo_progreso())
    except OSError:
        pass


def borrar_progreso() -> None:
    try:
        _archivo_progreso().unlink()
    except OSError:
        pass


def leer_progreso() -> dict | None:
    """La copia en marcha (si la hay y su progreso es reciente). Si el proceso que copiaba murió, no se cuenta."""
    try:
        f = _archivo_progreso()
        if time.time() - f.stat().st_mtime > 180:
            return None
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


class Progreso:
    """Lee las líneas de estado de restic (--json) y apunta cuánto lleva: porcentaje, GB, archivos y lo que queda."""

    def __init__(self, tipo: str = "copia"):
        self.tipo, self.inicio, self._ultimo = tipo, time.time(), 0.0
        escribir_progreso({"tipo": tipo, "inicio": self.inicio, "porcentaje": 0.0, "fase": "preparando"})

    def linea(self, texto: str) -> None:
        if '"status"' not in texto:
            return
        try:
            d = json.loads(texto)
        except ValueError:
            return
        if d.get("message_type") != "status":
            return
        ahora = time.time()
        if ahora - self._ultimo < 2:
            return
        self._ultimo = ahora
        p = {"tipo": self.tipo, "inicio": self.inicio, "fase": "copiando",
             "porcentaje": round(100.0 * float(d.get("percent_done") or 0), 1),
             "bytes_hechos": int(d.get("bytes_done") or 0), "bytes_total": int(d.get("total_bytes") or 0),
             "archivos_hechos": int(d.get("files_done") or 0), "archivos_total": int(d.get("total_files") or 0),
             "segundos_restantes": int(d.get("seconds_remaining") or 0)}
        escribir_progreso(p)


def ejecutar_copia(cmd: list[str], env: dict, tipo: str = "copia") -> subprocess.CompletedProcess:
    """Lanza una copia de restic. Con el modo discreto, vigilada: va despacio o casi parada mientras el usuario juega
    o usa el equipo a fondo, y a toda velocidad cuando lo deja. El resultado lleva .discreto con lo que pasó.
    Mientras copia, va apuntando su progreso para la barra del panel."""
    env = dict(env, RESTIC_PROGRESS_FPS="0.5")    # restic dice cuánto lleva cada 2 s (si no, solo cada minuto)
    prog = Progreso(tipo)
    try:
        mod, aj = _discreto_mod(), ajustes_discreto()
        if mod and aj.get("activo", True):
            if hasattr(mod, "contar_como_nuestro"):
                mod.contar_como_nuestro(pid_agente())   # el agente vigilando archivos no es «la persona usando el equipo»
            try:
                return mod.ejecutar(cmd, env=env, timeout=12 * 3600, cuidar_bateria=bool(aj.get("bateria", True)),
                                    log=log, al_leer=prog.linea)
            except TypeError:                           # octopus_discreto.py antiguo, sin barra de progreso
                return mod.ejecutar(cmd, env=env, timeout=12 * 3600, cuidar_bateria=bool(aj.get("bateria", True)), log=log)
        return _ejecutar_leyendo(cmd, env, prog.linea, 12 * 3600)
    finally:
        borrar_progreso()


def _ejecutar_leyendo(cmd: list[str], env: dict, al_leer, timeout: int) -> subprocess.CompletedProcess:
    """Como run_cmd, pero pasando cada línea de la salida en cuanto llega."""
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", env=env)
    except FileNotFoundError as exc:
        return subprocess.CompletedProcess(cmd, 127, "", f"no encontrado: {exc}")
    errores: list[str] = []
    t = threading.Thread(target=lambda: errores.append(proc.stderr.read()), daemon=True)
    t.start()
    salida, fin = [], time.time() + timeout
    for linea in proc.stdout:
        salida.append(linea)
        al_leer(linea)
        if time.time() > fin:
            proc.kill()
            break
    proc.wait()
    t.join(timeout=30)
    return subprocess.CompletedProcess(cmd, proc.returncode, "".join(salida), "".join(errores))


def resumen_discreto(result) -> str:
    mod, d = _discreto_mod(), getattr(result, "discreto", None)
    return mod.resumen(d) if mod and d else ""


DISCOS_VM = ["*.vdi", "*.vmdk", "*.vhd", "*.vhdx", "*.avhdx", "*.qcow2", "*.vmem", "*.vmsn", "*.vmss", "*.nvram",
             "*.sav", "*.hdd", "*.hds"]


def opciones_backup(cfg: dict) -> list[str]:
    """Exclusiones (cache, temporales, archivos bloqueados de Windows), instantanea VSS en Windows
    y limite de velocidad si se ha elegido en el panel."""
    opts = []
    kbps = limite_subida(AJUSTES_SERVIDOR)
    if kbps:
        opts += ["--limit-upload", str(kbps)]
    excl = cfg.get("exclude")
    if excl is None:
        excl = (EXCLUSIONES_WINDOWS if SYSTEM == "windows" else EXCLUSIONES_MAC if SYSTEM == "darwin"
                else ["/home/*/.cache", "*.tmp"])
    for e in _lista_rutas(excl) if not isinstance(excl, list) else excl:
        opts += ["--exclude", str(e)]
    # con «Copias de máquinas virtuales» activa, sus discos van en su propia copia (bien hecha, con la máquina
    # quieta): en la copia normal saldrían rotos si la máquina está encendida y ocuparían muchísimo cada día
    # (en el portátil de pruebas eran 30,6 GB de VirtualBox).
    vms = AJUSTES_SERVIDOR.get("vms")
    if isinstance(vms, dict) and vms.get("activa"):
        # sin mayúsculas en Windows: «DISCO.VDI» se colaba entero en la copia normal (revisión 12 de Antigravity)
        flag = "--iexclude" if SYSTEM == "windows" else "--exclude"
        for e in DISCOS_VM:
            opts += [flag, e]
    if SYSTEM == "windows" and cfg.get("vss", True):
        opts.append("--use-fs-snapshot")  # copia coherente aunque haya archivos abiertos
    return opts


def _restic_ready(binary: str) -> bool:
    return bool(shutil.which(binary)) or Path(binary).is_file()


def asegurar_repo(cfg: dict, env: dict | None = None) -> dict | None:
    """Inicializa el repositorio si aun no existe. Devuelve dict de error o None si OK."""
    env = env or restic_env(cfg)
    binary = restic_bin()
    if run_cmd([binary, "cat", "config"], env=env, timeout=120).returncode == 0:
        return None
    init = run_cmd([binary, "init"], env=env, timeout=300)
    if init.returncode != 0 and "already" not in (init.stderr or "").lower():
        return {"status": "error", "message": "No se pudo abrir/inicializar el repositorio: " + (init.stderr or init.stdout)}
    return None


# Estado para la persona que usa el equipo (el icono junto al reloj, agentes/octopus_bandeja.ps1). Sin claves:
# va en una carpeta aparte que puede leer cualquiera (la del agente solo la leen el sistema y los administradores).
ESTADO_PUBLICO = (Path(os.environ.get("PROGRAMDATA", "C:\\ProgramData")) / "Octopus-estado" if SYSTEM == "windows"
                  else Path("/Library/Application Support/Octopus-estado") if SYSTEM == "darwin"
                  else Path("/var/lib/octopus-estado")) / "estado.json"


_estado_cerrado: list = []


def _cerrar_estado_publico() -> None:
    """Windows: en ProgramData cualquier usuario puede crear archivos, y quien crea uno lo puede cambiar siempre. Un
    usuario normal podía dejar su propio estado.json (con «panel» apuntando a un programa) y el icono lo abría con
    la sesión de quien hiciera doble clic (revisión de Antigravity, 29/12/2026). Se deja solo de lectura para los
    usuarios y se rehacen los archivos (los nuevos ya son del sistema). Una vez por arranque del agente."""
    if SYSTEM != "windows" or _estado_cerrado:
        return
    _estado_cerrado.append(True)
    carpeta = ESTADO_PUBLICO.parent
    # primero el dueño: quien la creó antes que el agente podría volver a darse permisos siempre
    run_cmd(["icacls", str(carpeta), "/setowner", "*S-1-5-18", "/T", "/L", "/C", "/Q"], timeout=120)
    run_cmd(["icacls", str(carpeta), "/inheritance:r", "/grant:r", "*S-1-5-18:(OI)(CI)F", "*S-1-5-32-544:(OI)(CI)F",
             "*S-1-5-32-545:(OI)(CI)RX", "/remove:g", "*S-1-5-11", "*S-1-1-0", "*S-1-3-0", "*S-1-5-4", "/C", "/Q"],
            timeout=120)
    for nombre in os.listdir(carpeta) if carpeta.is_dir() else []:
        p = carpeta / nombre
        try:
            if p.is_symlink() or getattr(os.path, "isjunction", lambda _x: False)(p):
                os.rmdir(p) if p.is_dir() else os.remove(p)     # el enlace, nunca lo que hay detrás
            elif p.is_dir():
                shutil.rmtree(p, ignore_errors=True)
            else:
                os.remove(p)
        except OSError:
            pass


def estado_usuario(ok: bool, texto: str = "") -> None:
    try:
        cfg = load_config()
        ultima = ULTIMA_COPIA.read_text().strip() if ULTIMA_COPIA.is_file() else ""
        ESTADO_PUBLICO.parent.mkdir(parents=True, exist_ok=True)
        _cerrar_estado_publico()
        tmp = ESTADO_PUBLICO.with_suffix(".tmp")
        tmp.write_text(json.dumps({"ok": bool(ok), "texto": texto[:200], "ultima_copia": ultima,
                                   "panel": cfg.get("panel_url", ""), "t": datetime.now().isoformat(timespec="seconds")},
                                  ensure_ascii=False), encoding="utf-8")
        tmp.replace(ESTADO_PUBLICO)
        if SYSTEM != "windows":
            os.chmod(ESTADO_PUBLICO, 0o644)
    except Exception:
        pass


ULTIMA_COPIA = STATE_DIR / "ultima_copia.txt"
HORAS_COPIA_ATRASADA = 26


def _apuntar_copia() -> None:
    try:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        ULTIMA_COPIA.write_text(datetime.now().isoformat(timespec="seconds"))
    except OSError:
        pass


def horas_desde_ultima_copia() -> float | None:
    try:
        return (datetime.now() - datetime.fromisoformat(ULTIMA_COPIA.read_text().strip())).total_seconds() / 3600
    except (OSError, ValueError):
        return None


def copia_atrasada_loop() -> None:
    """Si el equipo estaba apagado a la hora de la copia diaria (o hubo un corte de luz), la copia se hace sola en
    cuanto el equipo vuelve a estar encendido, sin esperar al dia siguiente."""
    time.sleep(180)   # deja arrancar el equipo con calma
    while True:
        try:
            motivo = toca_reintentar()
            if motivo and not esta_aislado():
                # la copia va en modo discreto: si la persona está jugando o usando el equipo a fondo, se frena sola
                log(f"Copia otra vez: {motivo}")
                if copia_cortada():           # solo si la de antes se cortó de verdad (no si otra sigue copiando)
                    _marcar_copia_en_marcha(False)
                copia_programada()
                time.sleep(600)
                continue
            h = horas_desde_ultima_copia()
            limite_h = HORAS_COPIA_ATRASADA
            if ajustes_vms().get("activa") and ajustes_vms().get("solo"):   # cada semana: no es «atrasada» a las 26 h
                try:
                    limite_h = max(limite_h, float(ajustes_vms().get("dias") or 1) * 24 + 2)
                except (TypeError, ValueError):
                    pass
            if h is None:
                _apuntar_copia()          # recien instalado: se cuenta desde ahora (la primera copia la pide el panel)
            elif h > limite_h * 2:
                estado_usuario(False, "hace días que no hay copia; se hará en cuanto se pueda")
            if h is not None and h > limite_h and not esta_aislado():
                log(f"La ultima copia es de hace {int(h)} h (el equipo estuvo apagado): copia atrasada ahora")
                copia_programada()
        except Exception as exc:
            log(f"Copia atrasada: {exc}")
        time.sleep(600)


def backup_forense(cfg: dict, path=None, esperar: float = 0) -> dict:
    if not _BACKUP_LOCK.acquire(espera=esperar):
        return {"status": "error", "message": "Ya hay una copia en curso en este equipo"}
    try:
        return _backup_forense(cfg, path)
    finally:
        _BACKUP_LOCK.release()


COPIA_EN_MARCHA = STATE_DIR / "copia_en_marcha.json"     # si sigue ahí al arrancar: la copia se cortó (reinicio, apagón...)
COPIA_FALLIDA = STATE_DIR / "copia_fallida.json"          # la última copia diaria falló: se repite sola enseguida
REINTENTOS_COPIA = 3


def _marcar_copia_en_marcha(si: bool) -> None:
    try:
        if si:
            STATE_DIR.mkdir(parents=True, exist_ok=True)
            COPIA_EN_MARCHA.write_text(json.dumps({"pid": os.getpid(), "t": time.time()}))
        elif COPIA_EN_MARCHA.exists():
            COPIA_EN_MARCHA.unlink()
    except OSError:
        pass


def copia_cortada() -> bool:
    """¿Se quedó una copia a medias (el equipo se reinició, se colgó o se fue la luz mientras copiaba)?"""
    try:
        d = json.loads(COPIA_EN_MARCHA.read_text())
    except (OSError, ValueError):
        return False
    pid = int(d.get("pid") or 0)
    if pid and pid != os.getpid():
        try:
            if SYSTEM == "windows":
                vivo = str(pid) in subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True,
                                                  text=True, errors="replace", timeout=15, creationflags=0x08000000).stdout
            else:
                os.kill(pid, 0)
                vivo = True
        except (OSError, subprocess.SubprocessError):
            vivo = False
        if vivo and time.time() - float(d.get("t") or 0) < 12 * 3600:
            return False          # sigue copiando (otro proceso del agente)
    return pid != os.getpid()


def _apuntar_resultado_diaria(ok: bool, motivo: str = "") -> None:
    try:
        if ok:
            COPIA_FALLIDA.unlink(missing_ok=True)
            return
        try:
            d = json.loads(COPIA_FALLIDA.read_text())
        except (OSError, ValueError):
            d = {"veces": 0}
        d.update(veces=int(d.get("veces", 0)) + 1, t=time.time(), motivo=str(motivo)[:300])
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        COPIA_FALLIDA.write_text(json.dumps(d))
    except OSError:
        pass


def toca_reintentar() -> str:
    """Motivo para repetir ya la copia diaria (se cortó o falló hace poco), o "" si no toca."""
    if copia_cortada():
        return "la copia anterior se cortó (reinicio, cuelgue o apagón): se sigue donde se quedó"
    try:
        d = json.loads(COPIA_FALLIDA.read_text())
    except (OSError, ValueError):
        return ""
    veces = int(d.get("veces", 0))
    if 0 < veces <= REINTENTOS_COPIA and time.time() - float(d.get("t", 0)) > 20 * 60 * veces:
        return f"la copia falló ({d.get('motivo', '')[:80]}); intento {veces + 1}"
    return ""


def _backup_forense(cfg: dict, path=None) -> dict:
    _marcar_copia_en_marcha(True)
    try:
        return _backup_forense_marcada(cfg, path)
    finally:
        _marcar_copia_en_marcha(False)


def _backup_forense_marcada(cfg: dict, path=None) -> dict:
    pasos: list[str] = []
    inicio = time.time()

    def paso(texto: str) -> None:
        pasos.append(f"[{datetime.now():%H:%M:%S}] {texto}")
        log(texto)
    res = _backup_forense_pasos(cfg, path, paso)
    paso(f"Fin de la copia ({int(time.time() - inicio)} s): {res.get('status')}")
    estado_usuario(res.get("status") == "success",
                   "" if res.get("status") == "success" else "la última copia no se pudo hacer; se repite sola")
    res["pasos"] = pasos
    return res


def _backup_forense_pasos(cfg: dict, path, paso) -> dict:
    paso("Copia de seguridad: empieza")
    env = restic_env(cfg)
    binary = restic_bin()
    if not _restic_ready(binary):
        return {"status": "error", "message": f"restic no encontrado: {binary}"}
    targets = backup_paths(cfg, path)
    if not targets:
        paso("No existe ninguna de las carpetas a copiar")
        return {"status": "error", "message": "Ninguna ruta de backup existe en esta maquina"}
    paso(f"Carpetas a copiar: {len(targets)}")
    err = asegurar_repo(cfg)
    if err:
        paso("No se pudo abrir el almacen del servidor")
        return err
    paso("Almacen del servidor accesible; copiando...")
    cmd = [binary, "backup", *targets, "--tag", "octopus-agent", "--host", agent_host(cfg), "--json",
           *opciones_backup(cfg)]
    result = ejecutar_copia(cmd, env)
    if result.returncode not in (0, 3) and "lock" in (result.stderr or "").lower():
        # una copia anterior se corto (apagon, reinicio...) y dejo el almacen bloqueado: se quitan los bloqueos
        # viejos (no se borra ninguna copia) y se repite una vez
        paso("El almacen estaba bloqueado por una copia que se corto: se quita el bloqueo y se repite")
        run_cmd([binary, "unlock"], env=env, timeout=300)
        result = ejecutar_copia(cmd, env)
    discreto = resumen_discreto(result)
    if discreto:
        paso(discreto)
    # restic devuelve 3 cuando la copia SE HA HECHO pero algun archivo no se pudo leer (en uso en Windows,
    # protegido por la privacidad de macOS...): es una copia valida, con aviso.
    incompleta = result.returncode == 3
    if result.returncode != 0 and not incompleta:
        log(f"Backup fallido: {result.stderr.strip()}")
        return {"status": "error", "message": result.stderr or result.stdout, "paths": targets}
    snapshot_id = ""
    for line in (result.stdout or "").splitlines():
        try:
            data = json.loads(line)
        except ValueError:
            continue
        if data.get("message_type") == "summary":
            snapshot_id = data.get("snapshot_id", "")
    if incompleta:
        omitidos = [l for l in (result.stderr or "").splitlines() if l.strip()][:20]
        log(f"Backup OK con avisos snapshot={snapshot_id}: {len(omitidos)} archivos no se pudieron leer")
        _apuntar_copia()
        return {"status": "success", "snapshot_id": snapshot_id, "paths": targets, "host": agent_host(cfg),
                "aviso": "Algunos archivos no se pudieron leer (en uso o sin permiso)", "omitidos": omitidos,
                "discreto": discreto, **copia_al_destino(cfg, cmd, paso)}
    log(f"Backup OK snapshot={snapshot_id} rutas={targets}")
    _apuntar_copia()
    return {"status": "success", "snapshot_id": snapshot_id, "paths": targets, "host": agent_host(cfg),
            "discreto": discreto, **copia_al_destino(cfg, cmd, paso)}


def copia_al_destino(cfg: dict, cmd: list[str], paso) -> dict:
    """Tras la copia: si el destino es «además», una segunda copia directa al otro destino; y en el otro destino
    se aplican los días que se guardan (allí no llega el mantenimiento del servidor)."""
    d = destino()
    if not d:
        return {}
    env = env_destino(d)
    salida: dict = {"destino": {"tipo": d.get("tipo"), "modo": d.get("modo")}}
    if d.get("modo") == "ademas":
        paso(f"Segunda copia, directa al otro destino ({d.get('tipo')})")
        err = asegurar_repo(cfg, env)
        if err:
            salida["destino"].update(status="error", message=err.get("message", "")[:500])
            return salida
        r = ejecutar_copia(cmd, env)
        if r.returncode not in (0, 3):
            salida["destino"].update(status="error", message=(r.stderr or r.stdout or "")[-500:])
            return salida
        for line in (r.stdout or "").splitlines():
            try:
                j = json.loads(line)
            except ValueError:
                continue
            if j.get("message_type") == "summary":
                salida["destino"]["snapshot_id"] = j.get("snapshot_id", "")
    salida["destino"]["status"] = "success"
    reten = [str(x) for x in (d.get("retencion") or [])]
    if reten:
        f = run_cmd([restic_bin(), "forget", "--host", agent_host(cfg), *reten, "--prune"], env=env, timeout=6 * 3600)
        paso("Limpieza de copias viejas en el otro destino: " + ("hecha" if f.returncode == 0 else "no se pudo"))
    return salida


def listar_snapshots(cfg: dict) -> dict:
    env = restic_env(cfg)
    result = run_cmd([restic_bin(), "snapshots", "--json", "--host", agent_host(cfg)], env=env, timeout=300)
    if result.returncode != 0:
        return {"status": "error", "message": result.stderr or result.stdout}
    try:
        snaps = json.loads(result.stdout or "[]") or []
    except ValueError:
        snaps = []
    return {"status": "success", "host": agent_host(cfg), "count": len(snaps),
            "snapshots": [{"id": s.get("short_id"), "time": s.get("time"), "paths": s.get("paths"),
                           "tags": s.get("tags") or []} for s in snaps]}


def listar_archivos(cfg: dict, snapshot: str, path: str) -> dict:
    """Contenido de una carpeta dentro de una copia (para el explorador del panel)."""
    if not path_protegida(cfg, path):
        return {"status": "error", "message": "Esa carpeta no forma parte de las copias de este equipo"}
    env = restic_env(cfg)
    folder = snapshot_path(path).rstrip("/") or "/"
    cmd = [restic_bin(), "ls", "--json", snapshot, folder]
    if snapshot == "latest":
        cmd[3:3] = ["--host", agent_host(cfg)]
    result = run_cmd(cmd, env=env, timeout=300)
    if result.returncode != 0:
        return {"status": "error", "message": result.stderr or result.stdout}
    items = []
    for line in (result.stdout or "").splitlines():
        try:
            node = json.loads(line)
        except ValueError:
            continue
        if node.get("struct_type") != "node":
            continue
        npath = node.get("path", "")
        parent = npath.rsplit("/", 1)[0] or "/"
        if parent != folder:
            continue
        items.append({"name": node.get("name"), "type": node.get("type"), "size": node.get("size", 0),
                      "mtime": node.get("mtime"), "path": npath})
    items.sort(key=lambda x: (x["type"] != "dir", (x["name"] or "").lower()))
    return {"status": "success", "path": path, "items": items}


@detector_apartado
def restaurar_backup(cfg: dict, target: str = "/", snapshot: str = "latest") -> dict:
    """Restauracion completa del ultimo snapshot DE ESTA MAQUINA."""
    log(f"Restauracion completa snapshot={snapshot} target={target}")
    env = restic_env(cfg)
    cmd = [restic_bin(), "restore", snapshot, "--target", target]
    if snapshot == "latest":
        cmd += ["--host", agent_host(cfg)]
    suspender_detector(6 * 3600)
    result = run_cmd(cmd, env=env)
    suspender_detector(120)           # al acabar (y no a los 10 min, a mitad de una recuperación grande)
    aceptar_senuelos_actuales()
    if result.returncode != 0:
        return {"status": "error", "message": result.stderr or result.stdout}
    return {"status": "success", "output": result.stdout}


def restaurar_archivo(cfg: dict, path_archivo: str, snapshot: str = "latest", destino: str = "original") -> dict:
    """Restaura un archivo o carpeta. destino='original' sustituye la version actual;
    destino='aparte' lo deja al lado con el sufijo .restaurado-AAAAMMDD-HHMM."""
    # el detector se aparta mientras dure (una carpeta grande por Wi-Fi tarda) y vuelve 2 min después de acabar,
    # salga bien o mal: antes se apartaba 60 s fijos y despertaba a mitad con una falsa alarma de virus
    # (revisión de Antigravity, 29/12/2026)
    return _restaurar_archivo(cfg, path_archivo, snapshot, destino)


@detector_apartado
def _restaurar_archivo(cfg: dict, path_archivo: str, snapshot: str, destino: str) -> dict:
    log(f"Restauracion selectiva: {path_archivo} (destino={destino})")
    if not path_protegida(cfg, path_archivo):
        return {"status": "error", "message": "Esa ruta no forma parte de las copias de este equipo"}
    if destino != "aparte" and not en_rutas_normales(cfg, path_archivo):
        destino = "aparte"   # desde la copia completa nunca se sobrescribe nada del sistema: se deja al lado
    env = restic_env(cfg)
    source = os.path.abspath(path_archivo)
    in_snapshot = snapshot_path(source)
    original = source
    if destino == "aparte":
        original = source.rstrip("/\\") + ".restaurado-" + datetime.now().strftime("%Y%m%d-%H%M")
    with tempfile.TemporaryDirectory(prefix="octopus_restore_") as tmp:
        # Windows no distingue mayúsculas («PRUEBA» y «prueba» son la misma carpeta), pero dentro de la copia sí:
        # en Windows se busca sin mirar mayúsculas (visto en el portátil de pruebas: no encontraba la carpeta)
        incluir = "--iinclude" if SYSTEM == "windows" else "--include"
        cmd = [restic_bin(), "restore", snapshot, "--target", tmp, incluir, in_snapshot]
        if snapshot == "latest":
            cmd += ["--host", agent_host(cfg)]
        result = run_cmd(cmd, env=env)
        if result.returncode != 0:
            return {"status": "error", "message": result.stderr or result.stdout}
        restored = Path(tmp) / in_snapshot.lstrip("/")
        if not restored.exists() and SYSTEM == "windows":
            restored = _buscar_sin_mayusculas(Path(tmp), in_snapshot.lstrip("/")) or restored
        if not restored.exists():
            return {"status": "error", "message": f"{path_archivo} no esta en el snapshot {snapshot}"}
        if restored.is_dir():
            shutil.copytree(restored, original, dirs_exist_ok=True)
        else:
            os.makedirs(os.path.dirname(original), exist_ok=True)
            shutil.copy2(restored, original)
    devolver_dueno(original)
    aceptar_senuelos_actuales()
    log(f"Restaurado: {original}")
    return {"status": "success", "file": original}


def _buscar_sin_mayusculas(base: Path, relativa: str) -> Path | None:
    """La ruta dentro de `base` aunque sus mayúsculas no coincidan (como hace Windows)."""
    actual = base
    for parte in [p for p in relativa.replace("\\", "/").split("/") if p]:
        try:
            actual = next(h for h in actual.iterdir() if h.name.lower() == parte.lower())
        except (StopIteration, OSError):
            return None
    return actual


_SISTEMA_PROHIBIDO = ("c:\\windows", "c:\\program files", "c:\\program files (x86)", "c:\\programdata", "/etc",
                      "/usr", "/bin", "/sbin", "/boot", "/system", "/library", "/var/lib", "/lib", "/lib64", "/proc",
                      "/sys", "/dev", "/run", "/var/log", "/private")


def _es_del_sistema(ruta: str) -> bool:
    n = os.path.normcase(os.path.abspath(ruta)).lower()
    sep = os.sep
    for p in _SISTEMA_PROHIBIDO:
        if (SYSTEM == "windows") != p.startswith("c:"):
            continue
        p = os.path.normcase(p).lower()
        if n == p or n.startswith(p.rstrip(sep) + sep):
            return True
    return n in ("/", "c:\\")


def _iguales(a: Path, b: Path) -> bool:
    """¿Mismo contenido? Por trozos (antes se leían los dos enteros: con un vídeo de 4 GB se quedaba sin memoria)."""
    with open(a, "rb") as fa, open(b, "rb") as fb:
        while True:
            x, y = fa.read(1 << 20), fb.read(1 << 20)
            if x != y:
                return False
            if not x:
                return True


def _ruta_snapshot_origen(ruta: str) -> str:
    """Ruta de una carpeta del equipo VIEJO tal y como está en su copia, sea del sistema que sea:
    C:\\Users\\pepe -> /C/Users/pepe (también desde un Linux o un Mac), y /home/pepe se queda igual (también
    desde un Windows: os.path.abspath la convertía en /C/home/pepe)."""
    ruta = str(ruta)
    if re.match(r"^[A-Za-z]:([\\/]|$)", ruta):
        resto = ruta[2:].replace("\\", "/").rstrip("/")
        return "/" + ruta[0].upper() + (resto if resto.startswith("/") or not resto else "/" + resto)
    if ruta.startswith("/"):
        return re.sub(r"/+", "/", ruta).rstrip("/") or "/"
    return snapshot_path(ruta)


# Nombres que Windows no admite (de una copia de Linux o Mac): «a:b» crearía un flujo oculto y el archivo saldría
# vacío; ? * " < > | \ y los de control (el «Icon\r» del Mac) hacen fallar la recuperación; acabar en punto o espacio;
# y los reservados (CON, NUL...). Se dejan fuera de la recuperación normal y se sacan uno a uno con el nombre arreglado.
_PATRONES_RAROS_WINDOWS = ["*:*", "*[?]*", "*[*]*", '*"*', "*<*", "*>*", "*|*", "*.", "* "] + \
    [f"*{chr(c)}*" for c in range(1, 32)]
_IEXCL_RESERVADOS_WINDOWS = [f"{n}{suf}" for n in ("con", "prn", "aux", "nul", "com[1-9]", "lpt[1-9]")
                             for suf in ("", ".*", " *")]
_RESERVADOS_WINDOWS = {"con", "prn", "aux", "nul"} | {f"com{i}" for i in range(1, 10)} | {f"lpt{i}" for i in range(1, 10)}


def _nombre_para_windows(nombre: str) -> str:
    limpio = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", nombre).rstrip(" .") or "_"
    if limpio.split(".")[0].rstrip(" ").lower() in _RESERVADOS_WINDOWS:
        limpio = "_" + limpio
    return limpio


def _inspeccionar_para_windows(snapshot: str, dentro: str, env: dict) -> tuple:
    """Para traer a Windows algo de una copia de Linux o Mac: (es_carpeta, [(ruta en la copia, ruta relativa ya
    arreglada)], hay_algun_nombre_raro). También van aparte los que solo se distinguen por mayúsculas
    («Informe.pdf» e «informe.pdf»), que en Windows se pisarían."""
    r = run_cmd([restic_bin(), "ls", "--json", "--no-lock", snapshot, dentro], env=env, timeout=1800)
    if r.returncode != 0:
        return True, [], False
    pref = dentro.rstrip("/") + "/"
    es_dir, hay_raro, raros, vistos = False, False, [], set()
    for linea in (r.stdout or "").splitlines():
        try:
            d = json.loads(linea)
        except ValueError:
            continue
        if not isinstance(d, dict) or not d.get("path"):
            continue
        ruta, tipo = d["path"], d.get("type")
        if ruta == dentro and tipo == "dir":
            es_dir = True
            continue
        if not (ruta == dentro or ruta.startswith(pref)):
            continue
        es_dir = es_dir or ruta.startswith(pref)
        partes = ruta[len(dentro):].strip("/").split("/") if ruta != dentro else [ruta.rsplit("/", 1)[-1]]
        arregladas = [_nombre_para_windows(x) for x in partes]
        es_raro = arregladas != partes
        hay_raro = hay_raro or es_raro
        if tipo == "file":
            rel = os.path.join(*arregladas)
            clave = rel.lower()
            choca = clave in vistos
            vistos.add(clave)
            if es_raro or choca:
                if choca:
                    p = Path(rel)
                    rel = str(p.with_name(f"{p.stem} (otro){p.suffix}"))
                raros.append((ruta, rel))
    return es_dir, raros, hay_raro


def _poner_traido(a: Path, final: Path):
    """Copia `a` a `final` sin machacar nada: si ya hay otro distinto, al lado con «(recuperado)».
    Devuelve False si ya estaba igual, "al_lado" o True."""
    final.parent.mkdir(parents=True, exist_ok=True)
    resultado = True
    if final.exists() or final.is_symlink():
        try:
            igual = final.is_file() and final.stat().st_size == a.stat().st_size and _iguales(final, a)
        except OSError:
            igual = False
        if igual:
            return False
        base_final, n = final, 1
        final = base_final.with_name(f"{base_final.stem} (recuperado){base_final.suffix}")
        while final.exists() or final.is_symlink():      # nunca se machaca uno recuperado antes
            n += 1
            final = base_final.with_name(f"{base_final.stem} (recuperado {n}){base_final.suffix}")
        resultado = "al_lado"
    shutil.copyfile(a, final)
    try:
        shutil.copystat(a, final)
        os.chmod(final, (os.stat(final).st_mode | stat.S_IWRITE | stat.S_IREAD) & 0o7777)   # de solo lectura no
    except OSError:
        pass
    return resultado


@detector_apartado
def traer_de_otro(cfg: dict, snapshot: str, pares: list) -> dict:
    """«Pasar todo a un ordenador nuevo»: trae carpetas de una copia de OTRO equipo (el viejo, el roto) a este,
    aunque sea de otro sistema (Windows ↔ Linux ↔ Mac). pares = [{"origen": ruta en el equipo viejo, "destino": dónde
    ponerla aquí}]. NUNCA sobrescribe nada: si aquí ya hay un archivo distinto con el mismo nombre, el recuperado se
    deja al lado con « (recuperado)»."""
    if not re.fullmatch(r"[0-9a-fA-F]{6,64}", str(snapshot or "")):
        return {"status": "error", "message": "Copia no válida"}
    if not pares:
        return {"status": "error", "message": "No hay nada que traer"}
    env = restic_env(cfg, central=True)
    suspender_detector(3600)
    traidos, al_lado, fallos, destinos_ok = 0, 0, [], []
    sin_ventana = 0x08000000 if os.name == "nt" else 0
    for par in pares[:50]:
        origen, destino = str(par.get("origen") or ""), str(par.get("destino") or "")
        if not origen or not destino or not os.path.isabs(destino):
            fallos.append(f"{origen}: destino no válido")
            continue
        if _es_del_sistema(destino) or not ruta_permitida(destino):
            fallos.append(f"{destino}: es una carpeta del sistema, no se toca")
            continue
        # la ruta como la guardó el equipo VIEJO (puede ser de otro sistema). Antes se miraba el sistema de este
        # equipo y no salía nada (revisión 10 de Antigravity).
        dentro = _ruta_snapshot_origen(origen)
        de_windows = bool(re.match(r"^/[A-Z](/|$)", dentro))
        a_windows_de_otro = SYSTEM == "windows" and not de_windows
        es_dir, raros, hay_raro = _inspeccionar_para_windows(snapshot, dentro, env) if a_windows_de_otro \
            else (True, [], False)
        traidos_par = 0
        with tempfile.TemporaryDirectory(prefix="octopus_traer_") as tmp:
            r = None
            if a_windows_de_otro and not es_dir and raros:
                base = Path(tmp) / "__nada__"             # un archivo suelto con nombre raro: solo «dump»
            elif a_windows_de_otro and es_dir:
                # restic no deja --include y --exclude juntos (revisión 11): se pide la carpeta como «copia:ruta»
                args = [restic_bin(), "restore", "--no-lock", f"{snapshot}:{dentro}", "--target", tmp]
                if hay_raro or raros:
                    for pat in _PATRONES_RAROS_WINDOWS:
                        args += ["--exclude", pat]
                    for pat in _IEXCL_RESERVADOS_WINDOWS:
                        args += ["--iexclude", pat]
                r = run_cmd(args, env=env, timeout=24 * 3600)
                base = Path(tmp)
            else:
                args = [restic_bin(), "restore", "--no-lock", snapshot, "--target", tmp,
                        "--iinclude" if de_windows else "--include", _escapar_patron_restic(dentro)]
                r = run_cmd(args, env=env, timeout=24 * 3600)
                base = Path(tmp) / dentro.lstrip("/")
                if not base.exists():
                    base = _buscar_sin_mayusculas(Path(tmp), dentro.lstrip("/")) or base
            if r is not None:
                vacio = not base.exists() or (base == Path(tmp) and not any(base.iterdir()))
                if vacio and not raros:
                    fallos.append(f"{origen}: " + ((r.stderr or r.stdout or "no está en esa copia").strip()[-200:]))
                    continue
                if r.returncode != 0:          # alguno no se pudo; el resto sí: se sigue y se avisa
                    fallos.append(f"{origen}: " + (r.stderr or r.stdout or "").strip()[-200:])
            ya_puestos = {os.path.normcase(rel) for _s, rel in raros}
            archivos = [] if not base.exists() else (
                [base] if base.is_file() else [Path(rr) / f for rr, _d, fs in os.walk(base) for f in fs])
            for a in archivos:
                rel = a.relative_to(base) if base.is_dir() else Path(a.name)
                if os.path.normcase(str(rel)) in ya_puestos:
                    continue
                final = Path(destino) / rel if base.is_dir() else Path(destino)
                try:
                    if a.is_symlink():                # un enlace no se sigue (podría apuntar fuera)
                        continue
                    hecho = _poner_traido(a, final)
                except OSError as exc:
                    fallos.append(f"{final}: {exc}")
                    continue
                if hecho:
                    traidos += 1
                    traidos_par += 1
                    al_lado += hecho == "al_lado"
            for ruta_snap, rel in raros:              # «Captura 10:30.png» de un Mac: «Captura 10_30.png»
                final = Path(destino) if (not es_dir and ruta_snap == dentro) else Path(destino) / rel
                tmp_f = None
                try:
                    with tempfile.NamedTemporaryFile(dir=tmp, delete=False) as fh:
                        tmp_f = Path(fh.name)
                        rd = subprocess.run([restic_bin(), "dump", "--no-lock", snapshot, ruta_snap], env=env,
                                            stdout=fh, stderr=subprocess.PIPE, timeout=3600,
                                            creationflags=sin_ventana)
                    if rd.returncode != 0:
                        raise OSError(rd.stderr.decode("utf-8", "replace").strip()[-200:])
                    hecho = _poner_traido(tmp_f, final)
                except (OSError, subprocess.SubprocessError) as exc:
                    fallos.append(f"{final}: {exc}")
                    continue
                finally:
                    if tmp_f:
                        try:
                            tmp_f.unlink()
                        except OSError:
                            pass
                if hecho:
                    traidos += 1
                    traidos_par += 1
                    al_lado += hecho == "al_lado"
            if traidos_par or archivos:
                destinos_ok.append(destino)
        devolver_dueno(destino)          # que sea de la persona de este ordenador, no de SYSTEM ni de root
    aceptar_senuelos_actuales()
    suspender_detector(120)           # el detector vuelve al acabar (no una hora después)
    log(f"Traídos {traidos} archivos de la copia {snapshot} ({al_lado} al lado, {len(fallos)} fallos)")
    if fallos and not traidos:
        return {"status": "error", "message": "; ".join(fallos)[:800]}
    return {"status": "success", "traidos": traidos, "al_lado": al_lado, "fallos": fallos, "destinos_ok": destinos_ok}


def despachar(cfg: dict, metodo: str, ruta: str, datos: dict | None = None) -> dict:
    """Ejecuta una orden (llegue por la cola del servidor o por el puerto local)."""
    datos = datos or {}
    if metodo == "GET":
        if ruta in ("/health", "/"):
            return {"status": "ok", "agent": "octopus", "os": SYSTEM, "host": agent_host(cfg), "version": AGENT_VERSION}
        if ruta == "/snapshots":
            return listar_snapshots(cfg)
        if ruta.startswith("/ls?"):
            from urllib.parse import parse_qs, urlparse
            q = parse_qs(urlparse(ruta).query)
            return listar_archivos(cfg, q.get("snapshot", ["latest"])[0], q.get("path", ["/"])[0])
        if ruta == "/estado":
            return {"status": "success", "aislado": esta_aislado(), "detector": bool(cfg.get("detector", True))}
        if ruta == "/info":
            return {"status": "success", **info_equipo(cfg)}
        if ruta == "/bd":
            mod = _bd_mod()
            if mod is None:
                return {"status": "error", "message": "Falta octopus_bd.py junto al agente (reinstala el agente)"}
            ctx = _ctx_bd(cfg)
            return {"status": "success", "motores": mod.detectar(ctx["cred"]), "copias": mod.copias(ctx)}
        if ruta == "/reinstalar":   # «¿está listo para reinstalar o cambiar de sistema?»: solo mira, no cambia nada
            try:
                import octopus_reinstalar
            except ImportError:
                return {"status": "error", "message": "Falta octopus_reinstalar.py junto al agente (reinstala el agente)"}
            return octopus_reinstalar.comprobar()
        if ruta == "/imagen":
            mod = _imagen_mod()
            if mod is None:
                return {"status": "error", "message": "Falta octopus_imagen.py junto al agente (reinstala el agente)"}
            ok, motivo = mod.disponible()
            dest = str(ajustes_imagen().get("destino") or "")
            return {"status": "success", "disponible": ok, "motivo": motivo,
                    "versiones": _versiones_imagen(mod, dest) if ok and dest else []}
        if ruta == "/vms":
            mod = _vms_mod()
            if mod is None:
                return {"status": "error", "message": "Falta octopus_vms.py junto al agente (reinstala el agente)"}
            lista_v = mod.detectar()
            _VMS_INFO_CACHE.update(t=time.time(), vms=_resumen_de(lista_v))    # lo que se ve ahora, al momento
            return {"status": "success", "vms": lista_v, "copias": mod.copias(_ctx_vms(cfg))}
        return {"status": "error", "message": "Orden desconocida"}
    log(f"Orden {ruta}")
    if ruta == "/webhook/aislamiento":
        return aislar_maquina(cfg)
    if ruta == "/webhook/reincorporacion":
        return reincorporar_red()
    if ruta == "/webhook/copia-completa":
        if not AJUSTES_SERVIDOR.get("copia_completa"):
            return {"status": "error", "message": "La copia completa no esta activada para este equipo"}
        return copia_completa(cfg, esperar=ESPERA_ORDEN)
    if ruta == "/webhook/copia-bd":
        if not ajustes_bd().get("activa"):
            return {"status": "error", "message": "La copia de bases de datos no está activada para este equipo"}
        return copia_bd(cfg, datos.get("solo"))
    if ruta == "/webhook/restaurar-bd":
        mod = _bd_mod()
        if mod is None:
            return {"status": "error", "message": "Falta octopus_bd.py junto al agente (reinstala el agente)"}
        return mod.restaurar(_ctx_bd(cfg), str(datos.get("snapshot", "")), str(datos.get("motor", "")),
                             str(datos.get("nombre", "")), str(datos.get("instancia", "local")))
    if ruta == "/webhook/copia-vms":
        if not ajustes_vms().get("activa"):
            return {"status": "error", "message": "La copia de máquinas virtuales no está activada para este equipo"}
        return copia_vms(cfg, datos.get("solo"), esperar=ESPERA_ORDEN)
    if ruta == "/webhook/restaurar-vm":
        mod = _vms_mod()
        if mod is None:
            return {"status": "error", "message": "Falta octopus_vms.py junto al agente (reinstala el agente)"}
        # escribir discos enteros no es un ataque: el detector, apartado mientras dure
        rv = detector_apartado(mod.restaurar)(_ctx_vms(cfg), str(datos.get("snapshot", "")),
                                              str(datos.get("nombre", "vm")), str(datos.get("hipervisor", "")),
                                              datos.get("destino") or None)
        # que quede en el registro del equipo (en la prueba del 01/01 solo se veía en el panel)
        log(f"Máquina virtual {datos.get('nombre', 'vm')} recuperada: " + (f"en {rv.get('carpeta')}" if
            rv.get("status") == "success" else f"FALLÓ: {str(rv.get('message', ''))[:200]}"))
        return rv
    if ruta == "/webhook/destino-probar":
        d = destino()
        if not d:
            return {"status": "error", "message": "Este equipo copia al servidor OCTOPUS (no hay otro destino elegido)"}
        err = asegurar_repo(cfg, env_destino(d))
        return err or {"status": "success", "message": "El destino responde y está listo para las copias"}
    if ruta in ("/webhook/backup-forense", "/webhook/backup"):
        return backup_forense(cfg, datos.get("paths") or datos.get("path"), esperar=ESPERA_ORDEN)
    if ruta == "/webhook/forense":
        ev = datos.get("evidencias")
        return copia_forense(cfg, str(datos.get("incidente") or datetime.now().strftime("%Y%m%d%H%M%S")),
                             ev if isinstance(ev, list) else None, datos.get("desde"))
    if ruta == "/webhook/restaurar-limpio":
        if not datos.get("snapshot"):
            return {"status": "error", "message": "Falta la copia (snapshot)"}
        return restaurar_limpio(cfg, str(datos["snapshot"]), datos.get("incidente"))
    if ruta == "/webhook/aviso":
        return mostrar_aviso(str(datos.get("titulo", "Aviso de seguridad"))[:200], str(datos.get("mensaje", ""))[:2000])
    if ruta == "/webhook/eliminar":
        rutas = datos.get("rutas") or []
        return eliminar_amenaza(cfg, rutas if isinstance(rutas, list) else [rutas])
    if ruta == "/webhook/quitar-aviso":
        return quitar_aviso()
    if ruta == "/webhook/restauracion":
        return restaurar_backup(cfg, datos.get("target", "/"), datos.get("snapshot", "latest"))
    if ruta == "/webhook/imagen-recuperar":
        # BORRA el disco y lo deja como el día de la imagen: el panel solo lo manda con permiso de una persona
        # (hay que escribir el nombre del equipo). agentes/octopus_recuperar_imagen.py (revisión 15 de Antigravity)
        try:
            import octopus_recuperar_imagen as _rec
        except ImportError:
            return {"status": "error", "message": "Falta octopus_recuperar_imagen.py (actualiza el agente)"}
        aj = ajustes_imagen()
        log(f"Recuperar la imagen de disco a distancia: {datos.get('version')} (orden {datos.get('run_id')})")
        rv = _rec.preparar_y_reiniciar(STATE_DIR, str(datos.get("version") or ""), str(aj.get("destino") or ""),
                                       str(datos.get("run_id") or ""), str(aj.get("usuario") or ""),
                                       str(aj.get("clave") or ""), bool(datos.get("recrear_discos")))
        log(f"Recuperar la imagen: {rv.get('status')} {str(rv.get('message', ''))[:200]}")
        return rv
    if ruta == "/webhook/imagen-disco":
        return imagen_disco(cfg)
    if ruta == "/webhook/cortafuegos-encender":
        return encender_cortafuegos()
    if ruta == "/webhook/parar-copia":
        return parar_copia()
    if ruta == "/webhook/reiniciar":
        return reiniciar_con_aviso(int(datos.get("minutos") or 10))
    if ruta == "/webhook/traer-de-otro":
        return traer_de_otro(cfg, str(datos.get("snapshot", "")), list(datos.get("pares") or []))
    if ruta == "/webhook/restaurar-archivo":
        archivo = datos.get("archivo") or datos.get("path")
        if not archivo:
            return {"status": "error", "message": "Falta parametro archivo"}
        return restaurar_archivo(cfg, archivo, datos.get("snapshot", "latest"), datos.get("destino", "original"))
    return {"status": "error", "message": "Orden desconocida"}


_VMS_INFO_CACHE: dict = {"t": 0.0, "vms": []}


def _resumen_de(lista) -> list[dict]:
    return [{"nombre": str(v["nombre"])[:200], "id": str(v.get("id") or "")[:80], "hipervisor": v["hipervisor"],
             "estado": v.get("estado", ""), "tamano": int(v.get("tamano") or 0)} for v in list(lista)[:20]]


def _resumen_vms_info() -> list[dict]:
    """Las máquinas virtuales que tiene el equipo, para que el panel avise aunque su copia no esté encendida
    («para tontos»: OCTOPUS las ve solo). Se miran cada 30 minutos como mucho (buscarlas lleva un rato)."""
    ahora = time.time()
    if ahora - _VMS_INFO_CACHE["t"] < 1800:
        return _VMS_INFO_CACHE["vms"]
    mod = _vms_mod()
    out = []
    if mod is not None:
        try:
            out = _resumen_de(mod.detectar())
        except Exception:
            out = []
    _VMS_INFO_CACHE.update(t=ahora, vms=out)
    return out


_RESULTADO_REC_IMG: dict = {}


def _limpiar_recuperacion_imagen() -> None:
    """Al arrancar: si venimos de recuperar la imagen a distancia (o se abortó), se quitan la entrada de arranque y
    la carpeta temporales, y el resultado se cuenta al panel."""
    if SYSTEM != "windows":
        return
    try:
        import octopus_recuperar_imagen as _rec
        r = _rec.limpiar(STATE_DIR)
    except Exception as exc:
        log(f"Recuperar la imagen: no se pudo limpiar lo temporal ({exc})")
        return
    if r:
        _RESULTADO_REC_IMG.update(r)
        log(f"Recuperar la imagen: el equipo ha vuelto ({r.get('estado')} {r.get('detalle', '')})".strip())


def info_equipo(cfg: dict) -> dict:
    return {"host": agent_host(cfg), "os": SYSTEM, "os_version": platform.platform(), "version": AGENT_VERSION,
            "backup_paths": backup_paths(cfg), "aislado": esta_aislado(), "vms": _resumen_vms_info(),
            **({"recuperacion_imagen": dict(_RESULTADO_REC_IMG)} if _RESULTADO_REC_IMG else {})}


class ZeroTouchHandler(http.server.BaseHTTPRequestHandler):
    """Puerto local (127.0.0.1): comprobaciones del instalador y uso desde el propio equipo."""

    def send_json(self, data: dict, status: int = 200) -> None:
        payload = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def _permitido(self, cfg: dict, abierto: bool = False) -> bool:
        if not source_allowed(self, cfg):
            self.send_json({"status": "error", "message": "Origen no permitido"}, 403)
            return False
        if not abierto and not authorized(self, cfg):
            self.send_json({"status": "error", "message": "No autorizado"}, 401)
            return False
        return True

    def do_GET(self) -> None:
        cfg = load_config()
        if not self._permitido(cfg, abierto=self.path in ("/health", "/")):
            return
        res = despachar(cfg, "GET", self.path)
        self.send_json(res, 404 if res.get("message") == "Orden desconocida" else 200)

    def do_POST(self) -> None:
        cfg = load_config()
        if not self._permitido(cfg):
            return
        length = min(int(self.headers.get("Content-Length") or 0), 65536)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            data = json.loads(raw.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            data = {}
        res = despachar(cfg, "POST", self.path, data)
        self.send_json(res, 200 if res.get("status") == "success" else 500)

    def log_message(self, fmt: str, *args) -> None:
        return


def _ejecutar_orden(orden: dict) -> None:
    cfg = load_config()
    try:
        res = despachar(cfg, orden.get("metodo", "GET"), orden.get("ruta", ""), orden.get("datos"))
    except Exception as exc:  # una orden fallida nunca debe tumbar el agente
        res = {"status": "error", "message": f"Error en el equipo: {exc}"}
    for intento in range(10):
        try:
            _https(load_config(), "/api/agente/resultado", {"id": orden.get("id"), "resultado": res}, timeout=60)
            return
        except Exception:
            time.sleep(min(2 * (intento + 1), 30))
    log(f"No se pudo entregar el resultado de la orden {orden.get('ruta')}")


CLAVES_DIRECCION = ("ip_cerebro", "servidor", "panel_url", "restic_repository", "cerebro_endpoint",
                    "restic_repository_cuarentena")


def _es_nuestro_servidor(ip: str, puerto: int, ca: str) -> bool:
    """¿En esa IP contesta el servidor OCTOPUS de ESTE equipo? Solo si su certificado lo firma nuestra autoridad
    (la clave de esa autoridad solo la tiene nuestro servidor): nadie más de la red puede hacerse pasar por él."""
    import ssl
    try:
        ctx = ssl.create_default_context(cafile=ca)
        ctx.check_hostname = False          # el certificado aún lleva la IP vieja; lo que cuenta es quién lo firma
        with socket.create_connection((ip, puerto), timeout=2) as sock:
            with ctx.wrap_socket(sock, server_hostname=ip):
                return True
    except (OSError, ssl.SSLError, ValueError):
        return False


def buscar_servidor_movido(cfg: dict) -> str | None:
    """En casa el router da las IP solas y, tras un apagón o un reinicio del router, el PC del servidor puede acabar
    con otra. Antes los equipos se quedaban sin servidor para siempre (revisión del 29/12/2026). Si no contesta, se
    busca en la misma red un servidor con NUESTRO certificado y se apunta su IP nueva. Devuelve la IP nueva o None."""
    vieja = str(cfg.get("ip_cerebro") or "")
    ca = ca_servidor(cfg)
    try:
        ip_vieja = ipaddress.ip_address(vieja)
    except ValueError:
        return None                              # con un nombre (no una IP) ya lo resuelve el DNS
    if not ca or not ip_vieja.is_private or ip_vieja.version != 4:
        return None
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as u:
            u.connect((vieja, 9))                # no envía nada: solo pregunta por qué tarjeta se sale a esa red
            mia = u.getsockname()[0]
    except OSError:
        return None
    # la red de este equipo (aunque el router nuevo haya cambiado de 192.168.1.x a 192.168.0.x: lo que asegura que
    # es nuestro servidor es su certificado, no la red)
    red = ipaddress.ip_network(mia + "/24", strict=False)
    from urllib.parse import urlsplit
    puerto = urlsplit(str(cfg.get("panel_url") or "https://x:8080")).port or 8080
    candidatas = []
    lock = threading.Lock()

    def probar(ip):
        try:
            with socket.create_connection((ip, puerto), timeout=0.6):
                pass
        except OSError:
            return
        with lock:
            candidatas.append(ip)

    hilos = []
    for h in red.hosts():
        ip = str(h)
        if ip == vieja:
            continue                       # (la de este equipo sí: el servidor puede estar en este mismo PC)
        t = threading.Thread(target=probar, args=(ip,), daemon=True)
        t.start()
        hilos.append(t)
        if len(hilos) % 64 == 0:
            for t in hilos[-64:]:
                t.join(2)
    for t in hilos:
        t.join(2)
    nueva = next((ip for ip in sorted(candidatas) if _es_nuestro_servidor(ip, puerto, ca)), None)
    if not nueva:
        return None
    ruta = cfg.get("_config_path")
    if not ruta:
        return None
    try:
        with open(ruta, encoding="utf-8-sig") as fh:
            datos = json.load(fh)
        for clave in CLAVES_DIRECCION:
            if isinstance(datos.get(clave), str) and vieja in datos[clave]:
                datos[clave] = re.sub(r"(?<![\d.])" + re.escape(vieja) + r"(?![\d.])", nueva, datos[clave])
        tmp = ruta + ".nuevo"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(datos, fh, indent=2, ensure_ascii=False)
        os.replace(tmp, ruta)
    except (OSError, ValueError) as exc:
        log(f"El servidor está ahora en {nueva}, pero no se pudo apuntar ({exc})")
        return None
    log(f"El servidor OCTOPUS ha cambiado de dirección ({vieja} -> {nueva}): apuntada, todo sigue igual")
    return nueva


def bucle_ordenes() -> None:
    """Pregunta al servidor cada pocos segundos si hay ordenes. Asi el equipo no necesita puertos abiertos."""
    log("Conexion con el servidor: el agente recoge sus ordenes por HTTPS")
    espera, fallos, ultimo_info, en_curso = 2.0, 0, 0.0, set()
    while True:
        cfg = load_config()
        if not cfg.get("agent_token") or not (cfg.get("panel_url") or cfg.get("servidor")):
            log("Falta la clave o la direccion del servidor en la configuracion; reintento en 60 s")
            time.sleep(60)
            continue
        datos = {"version": AGENT_VERSION}
        prog = leer_progreso()
        if prog:
            datos["progreso"] = prog       # la barra de «Copiando…» del panel
        if time.time() - ultimo_info > 300:
            datos["info"] = info_equipo(cfg)
            try:      # copias de BD/VM cortadas a medias: el servidor no las cuenta y las borra por la noche
                malas = json.loads((STATE_DIR / "copias_incompletas.json").read_text(encoding="utf-8"))
                if isinstance(malas, list) and malas:
                    datos["incompletas"] = [str(x)[:64] for x in malas[-200:]]
            except (OSError, ValueError):
                pass
        try:
            r = _https(cfg, "/api/agente/ordenes", datos, timeout=30)
            if isinstance(r.get("ajustes"), dict):
                AJUSTES_SERVIDOR.clear()
                AJUSTES_SERVIDOR.update(r["ajustes"])
                guardar_ajustes_cache()
            if "info" in datos:
                ultimo_info = time.time()
            if fallos:
                log("Conexion con el servidor recuperada")
            fallos = 0
            for orden in r.get("ordenes", []):
                if orden.get("id") in en_curso:
                    continue
                en_curso.add(orden.get("id"))
                threading.Thread(target=_ejecutar_orden, args=(orden,), daemon=True).start()
            if len(en_curso) > 1000:
                en_curso.clear()
            espera = float(r.get("espera", 2))
            if r.get("agente_version"):
                estado = actualizar_agente(cfg, str(r["agente_version"]))
                if estado not in ("al día",) and not estado.startswith("esperando"):
                    log(f"Ponerse al día: {estado}")
            m = r.get("monitor")
            if isinstance(m, dict):
                antes = dict(MONITOR_ESTADO)
                MONITOR_ESTADO.update(activa=bool(m.get("activa")), intervalo=int(m.get("intervalo") or 60))
                if antes.get("activa") != MONITOR_ESTADO["activa"] or MONITOR_ESTADO["intervalo"] < antes.get("intervalo", 60):
                    MONITOR_EVENTO.set()     # despierta a la monitorizacion ya (no espera a su siguiente vuelta)
        except Exception as exc:
            fallos += 1
            if fallos in (1, 5) or fallos % 60 == 0:
                log(f"No se puede contactar con el servidor ({exc.__class__.__name__}: {exc}); se reintenta")
            espera = min(5 * fallos, 60)
            if fallos == 8 or fallos % 30 == 0:      # unos 4 min sin servidor; luego cada media hora
                try:
                    if buscar_servidor_movido(cfg):
                        fallos, espera = 0, 1
                except Exception as exc2:            # buscarlo nunca debe tumbar el agente
                    log(f"No se pudo buscar el servidor en la red: {exc2}")
        time.sleep(max(espera, 0.5))


MONITOR_ESTADO: dict = {}
MONITOR_EVENTO = threading.Event()


def monitor_loop() -> None:
    """Monitorizacion (solo si esta activada para este equipo en el panel). El servidor dice cada cuanto mandar:
    unos segundos mientras alguien mira la pantalla del equipo, cada minuto si no, y nada si esta desactivada."""
    try:
        import octopus_monitor
    except ImportError:
        log("Monitorizacion no disponible (falta octopus_monitor.py junto al agente)")
        return
    mon, espera, activa = None, 30, False
    while True:
        MONITOR_EVENTO.wait(espera)
        MONITOR_EVENTO.clear()
        if MONITOR_ESTADO:
            activa = MONITOR_ESTADO.get("activa", activa)
        try:
            cfg = load_config()
            nuevo = activa and mon is None
            if activa:
                mon = mon or octopus_monitor.Monitor()
                datos = mon.muestra()
            else:
                datos = {"t": time.time(), "inactivo": True}
            r = _https(cfg, "/api/agente/metricas", datos, timeout=20)
            activa = bool(r.get("activa"))
            if mon is not None:
                mon.medir_velocidad = bool(r.get("velocidad"))
            espera = max(2, min(600, int(r.get("intervalo") or (60 if activa else 300))))
            if nuevo:     # recien activada: la segunda muestra enseguida (las velocidades necesitan dos)
                espera = 2
            if not activa:
                mon = None
        except Exception as exc:  # sin conexion: se reintenta sin molestar
            espera = 120
            if "urlopen" not in str(exc):
                log(f"Monitorizacion: {exc.__class__.__name__}")


# ---- ponerse al día solo: cuando el servidor tiene un agente más nuevo (Ajustes → «Los equipos se actualizan solos»)
ARCHIVOS_AGENTE = ("zerotouch_agent.py", "octopus_discreto.py", "octopus_monitor.py", "octopus_vms.py",
                   "octopus_bd.py", "octopus_imagen.py", "octopus_reinstalar.py", "octopus_recuperar_imagen.py")
_ultimo_intento_actualizar = [0.0]


def huella_agente(carpeta: Path | None = None, nombres=None) -> str:
    """La misma cuenta que hace el servidor (lib/admin_panel.py, _paquete_agente) con los archivos de esta carpeta."""
    base = carpeta or Path(__file__).resolve().parent
    h = hashlib.sha256()
    for n in sorted(nombres or ARCHIVOS_AGENTE):
        f = base / n
        if f.exists():
            h.update(n.encode() + b"\0" + f.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return h.hexdigest()[:16]


def actualizar_agente(cfg: dict, huella_servidor: str, carpeta: Path | None = None, reiniciar: bool = True) -> str:
    """Descarga los archivos nuevos del servidor, comprueba que están bien y los pone. Devuelve qué ha pasado.
    Nunca a mitad de una copia; si algo falla, se queda el agente de antes (y se reintenta en una hora)."""
    base = carpeta or Path(__file__).resolve().parent
    if not huella_servidor or huella_servidor == huella_agente(base):
        return "al día"
    if leer_progreso():
        return "esperando: hay una copia en marcha"
    if time.time() - _ultimo_intento_actualizar[0] < 3600:
        return "esperando: se reintenta dentro de un rato"
    _ultimo_intento_actualizar[0] = time.time()
    try:
        r = _https(cfg, "/api/agente/actualizacion", {}, timeout=120)
        # también los módulos nuevos que aún no conoce esta versión (octopus_*.py): si no, al añadir uno no se
        # actualizaba nunca (la cuenta no coincidía)
        nombres = set(ARCHIVOS_AGENTE) | {n for n in (r.get("archivos") or {})
                                          if re.fullmatch(r"octopus_[a-z0-9_]{1,40}\.py", n)}
        nuevos = {n: base64.b64decode(b) for n, b in (r.get("archivos") or {}).items() if n in nombres}
        if "zerotouch_agent.py" not in nuevos:
            return "el servidor no ha mandado el agente"
        for n, b in nuevos.items():             # que de verdad sea Python que se puede ejecutar
            compile(b, n, "exec")
        tmp = base / ".actualizando"
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir()
        for n, b in nuevos.items():
            (tmp / n).write_bytes(b)
        if huella_agente(tmp, nombres) != r.get("huella"):
            shutil.rmtree(tmp, ignore_errors=True)
            return "los archivos no han llegado bien (se reintentará)"
        for n in nuevos:                         # el de antes se guarda al lado por si hiciera falta volver
            if (base / n).exists():
                shutil.copy2(base / n, base / (n + ".anterior"))
            os.replace(tmp / n, base / n)
        shutil.rmtree(tmp, ignore_errors=True)
    except Exception as exc:
        return f"no se pudo actualizar ({exc}); sigue el de antes"
    log(f"Agente actualizado a la versión del servidor ({r.get('version', '?')}): se reinicia solo")
    if reiniciar:
        threading.Timer(3, reiniciar_agente).start()
    return "actualizado"


TAREA_WINDOWS = "OCTOPUS Agente"


def reiniciar_agente() -> None:
    """Cierra el agente para que arranque otra vez (ya con los archivos nuevos).
    Linux (systemd) y Mac (launchd) lo vuelven a arrancar solos. Windows NO (probado en el portátil: la tarea no se
    relanza al cerrarse el programa), así que antes se deja un ayudante suelto que la arranca a los 5 segundos."""
    if SYSTEM == "windows":
        try:
            subprocess.Popen(f'cmd /c ping -n 6 127.0.0.1 >nul & schtasks /run /tn "{TAREA_WINDOWS}"',
                             creationflags=0x00000008 | 0x00000200, close_fds=True)
        except OSError as exc:
            log(f"No se pudo preparar el rearranque ({exc}); se arrancará al reiniciar el equipo")
    os._exit(1)


def _archivo_pid() -> Path:
    return log_file().parent / "agente.pid"


def pid_agente() -> int | None:
    """El número del agente principal (lo apunta al arrancar), para que la copia lanzada aparte sepa cuál es."""
    try:
        return int(_archivo_pid().read_text().strip())
    except (OSError, ValueError):
        return None


def main() -> None:
    log("Iniciando agente OCTOPUS")
    try:
        _archivo_pid().write_text(str(os.getpid()))
    except OSError:
        pass
    log(f"Directorio: {app_dir()}")
    _limpiar_recuperacion_imagen()
    if _discreto_mod():
        _discreto_mod().bajar_prioridad_propia()   # el agente vigila en segundo plano: el usuario es lo primero
    signal.signal(signal.SIGINT, lambda *_: sys.exit(0))
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    socketserver.ThreadingTCPServer.allow_reuse_address = True
    socketserver.ThreadingTCPServer.daemon_threads = True
    # El puerto local solo escucha en 127.0.0.1: las ordenes del servidor llegan por bucle_ordenes (HTTPS saliente)
    threading.Thread(target=detector_loop, daemon=True).start()
    threading.Thread(target=bucle_ordenes, daemon=True).start()
    threading.Thread(target=copia_atrasada_loop, daemon=True).start()
    threading.Thread(target=monitor_loop, daemon=True).start()
    threading.Thread(target=bd_loop, daemon=True).start()
    binds = load_config().get("bind_addresses") or ["127.0.0.1"]

    def escuchar(addr: str) -> None:
        # la IP del tunel puede no existir aun al arrancar el equipo: se reintenta hasta que aparezca
        espera = 2
        while True:
            try:
                srv = socketserver.ThreadingTCPServer((addr, PORT), ZeroTouchHandler)
                log(f"Escuchando en {addr}:{PORT}")
                srv.serve_forever()
                return
            except OSError as exc:
                log(f"Aun no se puede escuchar en {addr}:{PORT} ({exc}); reintento en {espera} s")
                time.sleep(espera)
                espera = min(espera * 2, 60)

    hilos = [threading.Thread(target=escuchar, args=(a,), daemon=True) for a in binds]
    for h in hilos:
        h.start()
    while True:
        time.sleep(3600)


def parar_copia() -> dict:
    """Para la copia que se haya quedado colgada en este equipo (solo los procesos de copia de OCTOPUS). Lo que ya se
    subió se aprovecha en la siguiente."""
    if SYSTEM == "windows":
        r = run_cmd(["powershell", "-NoProfile", "-Command",
                     "Get-CimInstance Win32_Process -Filter \"Name='restic.exe'\" | ?{ $_.CommandLine -match ' (backup|restore) ' } "
                     "| %{ Invoke-CimMethod -InputObject $_ -MethodName Terminate | Out-Null; 'parado' }"])
        n = (getattr(r, "stdout", "") or "").count("parado")
    else:
        r = run_cmd(["pkill", "-f", "restic.* (backup|restore) "])
        n = 1 if getattr(r, "returncode", 1) == 0 else 0
    _marcar_copia_en_marcha(False)
    return {"status": "success", "message": "Copia parada" if n else "No había ninguna copia en marcha"}


def encender_cortafuegos() -> dict:
    """Aviso «cortafuegos apagado» → Solucionar (con permiso). Windows: los tres perfiles; Mac: el de Apple.
    En Linux no se toca solo (encenderlo sin reglas podría cortar el acceso remoto al equipo)."""
    if SYSTEM == "windows":
        r = run_cmd(["powershell", "-NoProfile", "-Command", "Set-NetFirewallProfile -All -Enabled True"])
    elif SYSTEM == "darwin":
        r = run_cmd(["/usr/libexec/ApplicationFirewall/socketfilterfw", "--setglobalstate", "on"])
    else:
        return {"status": "error", "message": "En Linux se enciende a mano (sudo ufw enable), para no cortar el acceso "
                                              "remoto al equipo"}
    ok = getattr(r, "returncode", 1) == 0
    return {"status": "success" if ok else "error", "message": "Cortafuegos encendido" if ok else
            f"No se pudo encender: {(getattr(r, 'stderr', '') or getattr(r, 'stdout', ''))[-300:]}"}


def reiniciar_con_aviso(minutos: int = 10) -> dict:
    """Aviso «lleva semanas sin reiniciar» → Solucionar (con permiso): reinicia dentro de unos minutos, avisando en
    pantalla para que dé tiempo a guardar."""
    minutos = max(2, min(120, minutos))
    texto = f"OCTOPUS: este ordenador se reiniciará en {minutos} minutos. Guarda lo que tengas abierto."
    if SYSTEM == "windows":
        r = run_cmd(["shutdown", "/r", "/t", str(minutos * 60), "/c", texto])
    else:
        r = run_cmd(["shutdown", "-r", f"+{minutos}", texto])
    ok = getattr(r, "returncode", 1) == 0
    return {"status": "success" if ok else "error",
            "message": f"Se reiniciará en {minutos} minutos (con aviso en pantalla)" if ok else "No se pudo programar el reinicio"}


def copia_programada() -> int:
    """`zerotouch_agent.py --copia`: copia de seguridad diaria (la lanza cron o el Programador de tareas)."""
    cfg = load_config()
    if _discreto_mod():
        _discreto_mod().bajar_prioridad_propia()
    if esta_aislado():
        log("Copia programada omitida: el equipo esta aislado por un incidente")
        return 0
    try:  # limite de velocidad elegido en el panel (si no se puede preguntar, se copia sin limite)
        r = _https(cfg, "/api/agente/ajustes", {}, timeout=15)
        if isinstance(r.get("ajustes"), dict):
            AJUSTES_SERVIDOR.update(r["ajustes"])
            guardar_ajustes_cache()
    except Exception as exc:
        # con los últimos que se recibieron (si no, sin ajustes: copiaba al servidor en vez de al NAS elegido,
        # metía los discos de las máquinas virtuales... Revisión de Antigravity, 29/12/2026)
        if leer_ajustes_cache():
            log(f"No se pudieron leer los ajustes del servidor ({exc.__class__.__name__}); se usan los últimos recibidos")
        else:
            log(f"No se pudieron leer los ajustes del servidor ({exc.__class__.__name__}); copia sin limite de velocidad")
    # «Este ordenador solo es para trabajar en la máquina virtual»: se copian solo sus máquinas, no sus carpetas
    solo_vms = bool(ajustes_vms().get("activa") and ajustes_vms().get("solo"))
    if solo_vms:
        res = {"status": "success", "message": "solo se copian las máquinas virtuales de este equipo"}
    else:
        res = backup_forense(cfg)
        log(f"Copia programada: {res.get('status')} {res.get('message', '')}".strip())
        if "Ya hay una copia en curso" not in str(res.get("message", "")):
            _apuntar_resultado_diaria(res.get("status") == "success", res.get("message", ""))
        if toca_copia_completa():
            rc = copia_completa(cfg)
            log(f"Copia completa programada: {rc.get('status')} {rc.get('message', '')}".strip())
    if toca_copia_vms():
        rv = copia_vms(cfg)
        log(f"Copia de máquinas virtuales programada: {rv.get('status')} {rv.get('message', '')}".strip())
        if solo_vms:
            # con «solo la máquina virtual» esta ES la copia del equipo (copia_vms ya la apunta si sale bien)
            res = rv
            ok_v = rv.get("status") == "success"
            if not ok_v:
                estado_usuario(False, "la copia de las máquinas virtuales falló; se repite sola")
            if "Ya hay una copia en curso" not in str(rv.get("message", "")):
                _apuntar_resultado_diaria(ok_v, rv.get("message", ""))
    if toca_imagen():
        imagen_disco(cfg, programada=True)
    return 0 if res.get("status") == "success" else 1


if __name__ == "__main__":
    if "--copia" in sys.argv:
        sys.exit(copia_programada())
    main()

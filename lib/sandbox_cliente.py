# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 José Murillo Rajo · OCTOPUS Zero-Touch (ver LICENSE y NOTICE)
"""Cliente del broker octopus-sandboxd con respaldo seguro en memoria (Windows nativo / NAS sin broker)."""
from __future__ import annotations

import hashlib
import http.client
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

SOCK_PATH = Path(os.environ.get("OCTOPUS_SANDBOX_SOCK", "/run/octopus-sandboxd/sandboxd.sock"))
ENTRADAS_DIR = Path(os.environ.get("OCTOPUS_SANDBOX_ENTRADAS", "/var/lib/octopus-sandbox/entradas"))
MAX_BYTES = 50 * 1024 * 1024


class _UnixConn(http.client.HTTPConnection):
    def __init__(self, sock_path: str, timeout: int = 30):
        super().__init__("localhost", timeout=timeout)
        self._sock_path = sock_path

    def connect(self):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(self.timeout)
        s.connect(self._sock_path)
        self.sock = s


def broker_disponible() -> bool:
    return os.name != "nt" and SOCK_PATH.is_socket() and ENTRADAS_DIR.is_dir()


def _pedir_broker(metodo: str, ruta: str, cuerpo: dict | None = None, timeout: int = 30) -> tuple[int, dict]:
    conn = _UnixConn(str(SOCK_PATH), timeout=timeout)
    try:
        datos = json.dumps(cuerpo).encode("utf-8") if cuerpo is not None else None
        cab = {"Content-Type": "application/json"} if datos is not None else {}
        conn.request(metodo, ruta, body=datos, headers=cab)
        resp = conn.getresponse()
        return resp.status, json.loads(resp.read(600 * 1024).decode("utf-8") or "{}")
    finally:
        conn.close()


def analizar_con_broker(data: bytes, perfil: str = "rapido", espera_max: int = 100) -> dict:
    if len(data) > MAX_BYTES:
        raise ValueError("La muestra supera el límite de 50 MB")
    sha = hashlib.sha256(data).hexdigest()
    destino = ENTRADAS_DIR / sha
    tmp = ENTRADAS_DIR / f".tmp-{sha}-{os.getpid()}"
    try:
        tmp.write_bytes(data)
        tmp.replace(destino)
        code, resp = _pedir_broker("POST", "/analizar", {"sha256": sha, "perfil": perfil})
        if code != 202:
            raise RuntimeError(resp.get("error", f"broker HTTP {code}"))
        jid = resp["job_id"]
        fin = time.time() + espera_max
        while time.time() < fin:
            c, est = _pedir_broker("GET", f"/estado/{jid}")
            if c == 200 and est.get("estado") == "hecho":
                _, res = _pedir_broker("GET", f"/resultado/{jid}")
                return res
            if c != 200 or est.get("estado") == "error":
                raise RuntimeError(est.get("error", "error en el análisis"))
            time.sleep(0.5)
        raise TimeoutError("Tiempo agotado esperando al broker de análisis")
    finally:
        tmp.unlink(missing_ok=True)
        destino.unlink(missing_ok=True)


def analizar_en_memoria(data: bytes, nombre: str) -> dict:
    """Modo nativo (Windows / NAS): subproceso Python aislado sin tocar disco ni red."""
    import analisis_basico as ab
    # Subproceso acotado para aislar fallos/OOM del proceso principal del panel. El JSON va en ASCII (\u00ed): en
    # Windows la salida del subproceso no es UTF-8 y los motivos salían como «extensi�n t�pica» (prueba del 31/12/2026).
    codigo = (
        "import json, sys; sys.path.insert(0, sys.argv[1]); import analisis_basico as ab; "
        "b = sys.stdin.buffer.read(); print(json.dumps(ab.analizar_bytes(b, sys.argv[2])))"
    )
    kw = {"input": data, "capture_output": True, "timeout": 30}
    if os.name == "nt":
        kw["creationflags"] = 0x08000000 | 0x40  # CREATE_NO_WINDOW | IDLE_PRIORITY_CLASS
    try:
        r = subprocess.run([sys.executable, "-I", "-c", codigo, str(Path(__file__).resolve().parent), nombre], **kw)
        if r.returncode == 0 and r.stdout:
            res = json.loads(r.stdout.decode("utf-8", "replace"))
            res["aislamiento"] = "proceso_en_memoria"
            return res
    except Exception:
        pass
    res = ab.analizar_bytes(data, nombre)
    res["aislamiento"] = "basico_en_memoria"
    return res


def analizar_muestra(data: bytes, nombre: str, perfil: str = "rapido") -> dict:
    if broker_disponible():
        try:
            return analizar_con_broker(data, perfil=perfil)
        except Exception:
            pass
    return analizar_en_memoria(data, nombre)


def leer_de_cuarentena(restic_bin: str, env: dict, snapshot: str, ruta_en_snap: str, limite: int = MAX_BYTES) -> bytes:
    """Lee un archivo de la cuarentena directamente a RAM con `restic dump` (el malware nunca toca el disco)."""
    import tempfile
    ruta = "/" + str(ruta_en_snap).lstrip("/")      # nunca empieza por «-» (restic lo tomaría por una opción)
    err_f = tempfile.TemporaryFile()                # el error a un archivo: con una tubería se podía quedar colgado
    p = None
    trozos, total = [], 0
    try:
        p = subprocess.Popen([restic_bin, "dump", "--no-lock", snapshot, ruta], env=env, stdout=subprocess.PIPE,
                             stderr=err_f, creationflags=0x08000000 if os.name == "nt" else 0)
        while chunk := p.stdout.read(262144):
            total += len(chunk)
            if total > limite:
                p.kill()
                try:
                    p.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    pass
                raise ValueError(f"El archivo supera el límite de {limite // (1024 * 1024)} MB")
            trozos.append(chunk)
        try:
            p.wait(timeout=120)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait(timeout=5)
            raise TimeoutError("Tiempo agotado leyendo el archivo de la cuarentena")
        err_f.seek(0)
        err = err_f.read()[-2000:].decode("utf-8", "replace")[-300:]
        if p.returncode != 0:
            raise RuntimeError(f"No se pudo leer de cuarentena: {err}")
        return b"".join(trozos)
    finally:
        if p and p.stdout:
            p.stdout.close()
        err_f.close()

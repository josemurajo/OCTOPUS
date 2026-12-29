# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 José Murillo Rajo · OCTOPUS Zero-Touch (ver LICENSE y NOTICE)
"""
OCTOPUS - ÍNDICE DE ARCHIVOS DE LAS COPIAS (para buscar y explorar al momento)

Buscar un archivo con restic («restic find») recorre las copias enteras cada vez: con muchos archivos tarda. Una copia
no cambia nunca, así que su lista de archivos se guarda una vez (comprimida, en data/indice/<copia>.tsv.gz) y después
buscar o abrir una carpeta es leer esa lista. Si una copia aún no tiene índice, se busca como siempre (con restic) y
su índice se prepara en segundo plano para la próxima vez. El mantenimiento de cada noche prepara los de las últimas
copias de cada equipo y borra los de copias que ya no existen.

Cada línea: tipo \\t tamaño \\t fecha \\t ruta (la ruta tal como la guarda restic).
"""
from __future__ import annotations

import gzip
import json
import os
import re
import threading
import time
from pathlib import Path

DIR = Path(os.environ.get("OCTOPUS_INDICE_DIR")
           or (Path(os.environ.get("OCTOPUS_DATA") or (Path(__file__).resolve().parent.parent / "data")) / "indice"))
_ID = re.compile(r"^[0-9a-f]{8,64}$")
_lock = threading.Lock()
_haciendo: set[str] = set()


def _f(copia_id: str) -> Path | None:
    return DIR / f"{copia_id}.tsv.gz" if _ID.match(copia_id or "") else None


def tiene(copia_id: str) -> bool:
    f = _f(copia_id)
    return bool(f and f.is_file())


def construir(copia_id: str, restic: str, env: dict, subprocess) -> int:
    """Hace el índice de una copia (restic ls). Devuelve cuántas entradas tiene, o -1 si no se pudo."""
    f = _f(copia_id)
    if not f:
        return -1
    r = subprocess.run([restic, "ls", "--json", "--no-lock", copia_id], env=env, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=3600)
    if r.returncode != 0:
        return -1
    DIR.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    n = 0
    with gzip.open(tmp, "wt", encoding="utf-8", compresslevel=5) as out:
        for linea in (r.stdout or "").splitlines():
            try:
                nodo = json.loads(linea)
            except ValueError:
                continue
            if nodo.get("struct_type") != "node":
                continue
            ruta = nodo.get("path") or ""
            if "\t" in ruta or "\n" in ruta:
                continue
            out.write(f"{nodo.get('type', '')}\t{nodo.get('size', 0) or 0}\t{nodo.get('mtime', '')}\t{ruta}\n")
            n += 1
    tmp.replace(f)
    return n


def _lineas(copia_id: str):
    with gzip.open(_f(copia_id), "rt", encoding="utf-8") as fh:
        for linea in fh:
            partes = linea.rstrip("\n").split("\t", 3)
            if len(partes) == 4:
                tipo, tam, mtime, ruta = partes
                yield tipo, int(tam or 0), mtime, ruta


def buscar(copias_ids: list[str], texto: str) -> list[dict] | None:
    """Lo mismo que «restic find --json --ignore-case *texto*», pero leyendo los índices. None si falta alguno."""
    if not copias_ids or not all(tiene(c) for c in copias_ids):
        return None
    t = texto.lower()
    bloques = []
    for c in copias_ids:
        matches = [{"path": ruta, "type": tipo, "size": tam, "mtime": mtime}
                   for tipo, tam, mtime, ruta in _lineas(c) if t in ruta.rsplit("/", 1)[-1].lower()]
        if matches:
            bloques.append({"snapshot": c, "matches": matches})
    return bloques


def listar(copia_id: str, carpeta: str) -> list[dict] | None:
    """Lo que hay justo dentro de una carpeta de la copia (como «restic ls copia carpeta»). None si no hay índice."""
    if not tiene(copia_id):
        return None
    carpeta = carpeta.rstrip("/") or "/"
    pre = "/" if carpeta == "/" else carpeta + "/"
    return [{"path": ruta, "name": ruta.rsplit("/", 1)[-1], "type": tipo, "size": tam, "mtime": mtime}
            for tipo, tam, mtime, ruta in _lineas(copia_id)
            if ruta.startswith(pre) and "/" not in ruta[len(pre):] and ruta != carpeta]


def en_segundo_plano(copias_ids: list[str], restic: str, env: dict, subprocess) -> None:
    """Prepara los índices que falten sin hacer esperar a nadie (uno detrás de otro)."""
    faltan = [c for c in copias_ids if _f(c) and not tiene(c)]
    with _lock:
        faltan = [c for c in faltan if c not in _haciendo]
        _haciendo.update(faltan)
    if not faltan:
        return

    def hacer():
        try:
            for c in faltan:
                try:
                    construir(c, restic, env, subprocess)
                except Exception:
                    pass
        finally:
            with _lock:
                _haciendo.difference_update(faltan)
    threading.Thread(target=hacer, daemon=True).start()


def mantener(copias_por_equipo: dict, restic: str, env: dict, subprocess, ultimas: int = 6) -> dict:
    """Cada noche: índices de las últimas copias de cada equipo y fuera los de copias que ya no existen."""
    vivas = {c["id"] for lista in copias_por_equipo.values() for c in lista}
    borrados = 0
    if DIR.is_dir():
        for f in DIR.glob("*.tsv.gz"):
            if f.name.split(".")[0] not in vivas:
                try:
                    f.unlink()
                    borrados += 1
                except OSError:
                    pass
    hechos, inicio = 0, time.time()
    for lista in copias_por_equipo.values():
        for c in [c for c in lista if "forense" not in (c.get("tags") or [])][:ultimas]:
            if not tiene(c["id"]) and construir(c["id"], restic, env, subprocess) >= 0:
                hechos += 1
    return {"ok": True, "detalle": f"Índices para buscar al momento: {hechos} nuevos, {borrados} viejos quitados "
                                   f"({round(time.time() - inicio)} s)"}

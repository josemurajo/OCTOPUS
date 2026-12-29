# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 José Murillo Rajo · OCTOPUS Zero-Touch (ver LICENSE y NOTICE)
"""
OCTOPUS - Cadena de custodia forense por incidente (UNE 71506 / ISO 27037).

- Tabla propia `custodia_incidentes` encadenada por SHA-256 (inmune a `clear_audit`).
- Todas las fechas en UTC ISO-8601 con milisegundos.
- Firma Ed25519 del servidor sobre manifiestos.
- Sellado de tiempo RFC 3161 gratuito opcional (solo envia un hash de 32 bytes; nunca datos personales).
"""
from __future__ import annotations

import base64
import hashlib
import os
import secrets
import sqlite3
import threading
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

DATA_DIR = None      # None: la carpeta de datos del servidor (OCTOPUS_DATA); las pruebas la cambian
_CLAVE_LOCK = threading.Lock()


def _data_dir() -> Path:
    return Path(DATA_DIR) if DATA_DIR else Path(os.environ.get("OCTOPUS_DATA") or
                                                (Path(__file__).resolve().parent.parent / "data"))
TSA_URL_DEFECTO = os.environ.get("OCTOPUS_TSA_URL", "https://freetsa.org/tsr")


def utc_ahora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def init(db_file: str) -> None:
    conn = sqlite3.connect(db_file, timeout=30)
    try:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS custodia_incidentes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                incidente_id INTEGER NOT NULL,
                seq INTEGER NOT NULL,
                fecha_utc TEXT NOT NULL,
                actor TEXT NOT NULL,
                accion TEXT NOT NULL,
                objeto TEXT DEFAULT '',
                detalle TEXT DEFAULT '',
                hash_anterior TEXT NOT NULL,
                hash_actual TEXT NOT NULL,
                UNIQUE(incidente_id, seq)
            )""")
        # una vez escrito, un eslabón no se puede cambiar ni borrar desde el panel (y si alguien lo hace a mano en la
        # base de datos, la verificación lo detecta igual: cada uno lleva la huella del anterior)
        conn.execute("""CREATE TRIGGER IF NOT EXISTS custodia_sin_cambios BEFORE UPDATE ON custodia_incidentes
                        BEGIN SELECT RAISE(ABORT, 'la cadena de custodia no se puede cambiar'); END""")
        conn.execute("""CREATE TRIGGER IF NOT EXISTS custodia_sin_borrar BEFORE DELETE ON custodia_incidentes
                        BEGIN SELECT RAISE(ABORT, 'la cadena de custodia no se puede borrar'); END""")
        # Columna retencion_legal en incidents si no existe
        cols = {r[1] for r in conn.execute("PRAGMA table_info(incidents)").fetchall()}
        if cols and "retencion_legal" not in cols:
            conn.execute("ALTER TABLE incidents ADD COLUMN retencion_legal INTEGER DEFAULT 0")
        if cols and "sha256_manifiesto" not in cols:
            conn.execute("ALTER TABLE incidents ADD COLUMN sha256_manifiesto TEXT")
        conn.commit()
    finally:
        conn.close()


def _huella(inc_id: int, seq: int, fecha_utc: str, actor: str, accion: str, objeto: str, detalle: str, anterior: str) -> str:
    base = "\x1f".join((str(inc_id), str(seq), fecha_utc, actor, accion, objeto, detalle, anterior))
    return hashlib.sha256(base.encode("utf-8")).hexdigest()


def registrar(db_file: str, inc_id: int, actor: str, accion: str, objeto: str = "", detalle: str = "") -> dict:
    """Añade un eslabón inmutable a la cadena de custodia de un incidente."""
    conn = sqlite3.connect(db_file, timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("BEGIN IMMEDIATE")
        prev = conn.execute(
            "SELECT seq, hash_actual FROM custodia_incidentes WHERE incidente_id = ? ORDER BY seq DESC LIMIT 1",
            (int(inc_id),),
        ).fetchone()
        seq = (prev["seq"] + 1) if prev else 1
        anterior = prev["hash_actual"] if prev else ("0" * 64)
        fecha = utc_ahora()
        det = str(detalle or "")[:1000]
        obj = str(objeto or "")[:256]
        act = str(actor or "sistema")[:128]
        h = _huella(int(inc_id), seq, fecha, act, accion, obj, det, anterior)
        conn.execute(
            "INSERT INTO custodia_incidentes (incidente_id, seq, fecha_utc, actor, accion, objeto, detalle, hash_anterior, hash_actual) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (int(inc_id), seq, fecha, act, accion, obj, det, anterior, h),
        )
        conn.commit()
        return {"incidente_id": int(inc_id), "seq": seq, "fecha_utc": fecha, "actor": act,
                "accion": accion, "objeto": obj, "detalle": det, "hash_anterior": anterior, "hash_actual": h}
    finally:
        conn.close()


def listar(db_file: str, inc_id: int) -> list[dict]:
    conn = sqlite3.connect(db_file, timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT seq, fecha_utc, actor, accion, objeto, detalle, hash_anterior, hash_actual "
            "FROM custodia_incidentes WHERE incidente_id = ? ORDER BY seq ASC",
            (int(inc_id),),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def verificar_cadena(db_file: str, inc_id: int) -> tuple[bool, str]:
    """Verifica toda la cadena SHA-256 del incidente. Devuelve (integra, explicacion)."""
    eventos = listar(db_file, inc_id)
    if not eventos:
        return True, "Sin eventos de custodia todavía."
    esperado_ant = "0" * 64
    for idx, e in enumerate(eventos, 1):
        if e["seq"] != idx:
            return False, f"Falta el evento #{idx} en la cadena de custodia (posible borrado)."
        if e["hash_anterior"] != esperado_ant:
            return False, f"Ruptura de encadenamiento en el evento #{idx} ({e['accion']})."
        calculado = _huella(int(inc_id), e["seq"], e["fecha_utc"], e["actor"], e["accion"],
                            e["objeto"], e["detalle"], e["hash_anterior"])
        if calculado != e["hash_actual"]:
            return False, f"El evento #{idx} ({e['accion']}) fue modificado tras escribirse."
        esperado_ant = e["hash_actual"]
    return True, f"Cadena íntegra ({len(eventos)} eventos verificados, último hash {esperado_ant[:16]}…)."


# ------------------------------------------------------------------ Firma Ed25519 del servidor
def _ruta_clave_firma(data_dir: Path | None = None) -> Path:
    base = Path(data_dir or _data_dir()) / "forense"
    base.mkdir(parents=True, exist_ok=True)
    return base / "servidor_forense_ed25519.pem"


def ruta_clave_firma() -> Path:
    """Dónde está la clave con la que el servidor firma los paquetes (va en la autocopia del servidor)."""
    return _ruta_clave_firma()


def clave_firma(data_dir: Path | None = None) -> tuple[Ed25519PrivateKey, bytes]:
    ruta = _ruta_clave_firma(data_dir)
    with _CLAVE_LOCK:     # dos paquetes a la vez no pueden crear dos claves distintas
        if ruta.is_file():
            priv = serialization.load_pem_private_key(ruta.read_bytes(), password=None)
        else:
            priv = Ed25519PrivateKey.generate()
            pem = priv.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                     serialization.NoEncryption())
            tmp = ruta.with_name(ruta.name + ".tmp")
            fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as fh:
                fh.write(pem)
            os.replace(tmp, ruta)
            try:
                os.chmod(ruta, 0o600)
            except OSError:
                pass
    pub_pem = priv.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    return priv, pub_pem


def firmar_bytes(datos: bytes, data_dir: Path | None = None) -> dict:
    priv, pub_pem = clave_firma(data_dir)
    firma = priv.sign(datos)
    return {
        "algoritmo": "Ed25519",
        "sha256_firmado": hashlib.sha256(datos).hexdigest(),
        "firma_b64": base64.b64encode(firma).decode("ascii"),
        "clave_publica_pem": pub_pem.decode("ascii"),
        "fecha_utc": utc_ahora(),
    }


def verificar_firma_bytes(datos: bytes, paquete_firma: dict) -> bool:
    try:
        pub = serialization.load_pem_public_key(paquete_firma["clave_publica_pem"].encode("ascii"))
        assert isinstance(pub, Ed25519PublicKey)
        pub.verify(base64.b64decode(paquete_firma["firma_b64"]), datos)
        return hashlib.sha256(datos).hexdigest() == paquete_firma.get("sha256_firmado")
    except (InvalidSignature, KeyError, ValueError, AssertionError):
        return False


# ------------------------------------------------------------------ Sellado de tiempo RFC 3161 (puro Python)
def _der_len(n: int) -> bytes:
    if n < 0x80:
        return bytes([n])
    b = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return bytes([0x80 | len(b)]) + b


def _der_tlv(tag: int, val: bytes) -> bytes:
    return bytes([tag]) + _der_len(len(val)) + val


def construir_tsq_sha256(digest_32: bytes) -> tuple[bytes, int]:
    """Construye un TimeStampReq DER (RFC 3161) para un hash SHA-256 de 32 bytes (sin depender de openssl CLI)."""
    if len(digest_32) != 32:
        raise ValueError("Se requiere un hash SHA-256 de 32 bytes")
    oid_sha256 = bytes([0x06, 0x09, 0x60, 0x86, 0x48, 0x01, 0x65, 0x03, 0x04, 0x02, 0x01])
    alg_id = _der_tlv(0x30, oid_sha256 + b"\x05\x00")
    msg_imprint = _der_tlv(0x30, alg_id + _der_tlv(0x04, digest_32))
    nonce = secrets.randbits(63) or 1
    nonce_bytes = nonce.to_bytes((nonce.bit_length() + 8) // 8, "big")
    body = b"\x02\x01\x01" + msg_imprint + _der_tlv(0x02, nonce_bytes) + b"\x01\x01\xff"
    return _der_tlv(0x30, body), nonce


def sellar_tiempo_rfc3161(datos: bytes, url_tsa: str | None = None, timeout: int = 15) -> dict:
    """Solicita un sello RFC 3161 enviando SOLO el hash SHA-256 (32 bytes). Nunca lanza excepción al exterior."""
    url = (url_tsa or TSA_URL_DEFECTO).strip()
    if not url or not url.startswith(("https://", "http://")):
        return {"ok": False, "motivo": "Sellado de tiempo desactivado"}
    digest = hashlib.sha256(datos).digest()
    tsq, nonce = construir_tsq_sha256(digest)
    nonce_bytes = nonce.to_bytes((nonce.bit_length() + 8) // 8, "big")
    try:
        req = urllib.request.Request(url, data=tsq, headers={"Content-Type": "application/timestamp-query"}, method="POST")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            tsr = resp.read(256 * 1024)
        # Verificación básica de respuesta ASN.1: SEQUENCE + PKIStatusInfo (0=granted o 1=grantedWithMods) + digest presente
        # PKIStatusInfo al principio: estado 0 (concedido) o 1 (concedido con cambios); y con nuestro hash y nonce
        estado_ok = b"\x02\x01\x00" in tsr[:32] or b"\x02\x01\x01" in tsr[:32]
        if not tsr or tsr[0] != 0x30 or not estado_ok or digest not in tsr or nonce_bytes not in tsr:
            return {"ok": False, "motivo": "La TSA rechazó la petición o la respuesta no coincide"}
        return {"ok": True, "tsa": url, "sha256": digest.hex(), "fecha_solicitud_utc": utc_ahora(),
                "tsq": tsq, "tsr": tsr}
    except Exception as exc:
        return {"ok": False, "tsa": url, "motivo": f"No se pudo contactar con la TSA ({exc.__class__.__name__})"}

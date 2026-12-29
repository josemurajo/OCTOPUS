# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 José Murillo Rajo · OCTOPUS Zero-Touch (ver LICENSE y NOTICE)
"""
OCTOPUS - EQUIPOS EN LA NUBE (túnel WireGuard, gratis)

Una máquina en la nube (AWS, Azure, Hetzner, Oracle...) no ve el servidor OCTOPUS de la oficina. Con esto se une con
un túnel cifrado WireGuard (gratis y libre) y el agente habla con el servidor por la dirección del túnel (10.8.0.1),
como si estuviera en la oficina. Dos formas, para que siempre haya una sin tocar lo que no se puede:

  - «oficina»: la oficina abre UNA puerta (UDP 51820 en su router, hacia el servidor OCTOPUS). Sirve para muchas
    máquinas de la nube.
  - «nube»: la máquina de la nube abre la puerta (UDP 51820 en su cortafuegos de la nube, que sí controlas) y es el
    servidor OCTOPUS el que la llama. No hay que tocar el router de la oficina.

El panel NUNCA toca la red del equipo: prepara la configuración y deja una petición. Lo aplica el temporizador del
servidor (el mismo de las actualizaciones, cada 5 minutos) con `octopus.sh tunel`, y apunta lo que aplicó para que el
panel sepa si falta (aviso OCT-TUN-01).

Las claves se crean aquí (X25519, como WireGuard) y se guardan solo en el servidor (data/tunel/), como los tokens de
los agentes. La configuración de cada máquina va dentro de su instalador.
"""
from __future__ import annotations

import base64
import hashlib
import ipaddress
import json
import os
import re
import time
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
from cryptography.hazmat.primitives import serialization

RED = ipaddress.ip_network("10.8.0.0/24")
IP_SERVIDOR = "10.8.0.1"
PUERTO = 51820
INTERFAZ = "octopus"

_DATA = Path(os.environ.get("OCTOPUS_DATA") or (Path(__file__).resolve().parent.parent / "data"))
CARPETA = Path(os.environ.get("OCTOPUS_TUNEL_DIR") or (_DATA / "tunel"))


def _f(nombre: str) -> Path:
    return CARPETA / nombre


# ------------------------------------------------------------------ claves
def claves() -> tuple[str, str]:
    """(privada, pública) en el formato de WireGuard (32 bytes en base64)."""
    k = X25519PrivateKey.generate()
    priv = k.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())
    pub = k.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return base64.b64encode(priv).decode(), base64.b64encode(pub).decode()


def publica_de(privada: str) -> str:
    k = X25519PrivateKey.from_private_bytes(base64.b64decode(privada))
    return base64.b64encode(k.public_key().public_bytes(serialization.Encoding.Raw,
                                                        serialization.PublicFormat.Raw)).decode()


# ------------------------------------------------------------------ estado (data/tunel/tunel.json)
def leer() -> dict:
    try:
        return json.loads(_f("tunel.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _guardar(d: dict) -> None:
    CARPETA.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(CARPETA, 0o700)
    except OSError:
        pass
    tmp = _f("tunel.json.tmp")
    tmp.write_text(json.dumps(d, indent=2, ensure_ascii=False), encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(_f("tunel.json"))
    _escribir_conf_servidor(d)


_HOST = re.compile(r"^(?=.{1,253}$)[A-Za-z0-9]([A-Za-z0-9-]{0,62}[A-Za-z0-9])?(\.[A-Za-z0-9]([A-Za-z0-9-]{0,62}[A-Za-z0-9])?)*$")


def direccion_valida(texto: str) -> bool:
    """IP pública o nombre (oficina.ejemplo.com). Sin puerto: el puerto es siempre el 51820."""
    t = (texto or "").strip()
    if not t:
        return False
    try:
        ip = ipaddress.ip_address(t)
        return not (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_unspecified)
    except ValueError:
        return bool(_HOST.match(t)) and "." in t


def _servidor(d: dict) -> dict:
    if not d.get("servidor"):
        priv, pub = claves()
        d["servidor"] = {"privada": priv, "publica": pub}
    d.setdefault("equipos", {})
    return d


def poner_oficina(direccion: str) -> dict:
    """La dirección pública de la oficina (IP o nombre) para la forma «oficina»."""
    direccion = (direccion or "").strip()
    if not direccion_valida(direccion):
        raise ValueError("Pon la dirección pública de la oficina (por ejemplo 84.12.34.56 o oficina.midominio.com).")
    d = _servidor(leer())
    d["servidor"]["direccion_publica"] = direccion
    _guardar(d)
    return d


def alta(nombre: str, modo: str, direccion_equipo: str = "") -> dict:
    """Da de alta una máquina de la nube en el túnel. modo: «oficina» u «nube». Devuelve su ficha."""
    if modo not in ("oficina", "nube"):
        raise ValueError("Elige cómo se unen: la oficina abre la puerta, o la abre la máquina de la nube.")
    # el nombre va dentro del archivo del túnel: con un salto de línea se podían colar órdenes que el sistema
    # ejecutaba como administrador (revisión de Antigravity, 29/12/2026). Solo letras, números, punto, guion y _.
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,63}", nombre or ""):
        raise ValueError("El nombre de la máquina solo puede llevar letras, números, puntos y guiones.")
    d = _servidor(leer())
    if modo == "oficina" and not d["servidor"].get("direccion_publica"):
        raise ValueError("Primero pon la dirección pública de la oficina.")
    direccion_equipo = (direccion_equipo or "").strip()
    if modo == "nube" and not direccion_valida(direccion_equipo):
        raise ValueError("Pon la dirección pública de la máquina de la nube (la IP que te da tu proveedor).")
    clave = nombre.lower()
    viejo = d["equipos"].get(clave)
    usadas = {e["ip"] for k, e in d["equipos"].items() if k != clave}
    ip = viejo["ip"] if viejo else next(str(h) for h in RED.hosts() if str(h) != IP_SERVIDOR and str(h) not in usadas)
    priv, pub = claves()
    d["equipos"][clave] = {"nombre": nombre, "ip": ip, "modo": modo, "privada": priv, "publica": pub,
                           "direccion": direccion_equipo if modo == "nube" else "", "alta": time.time()}
    _guardar(d)
    return d["equipos"][clave]


def baja(nombre: str) -> bool:
    d = leer()
    if d.get("equipos", {}).pop(nombre.lower(), None) is None:
        return False
    _guardar(d)
    return True


def ficha(nombre: str) -> dict | None:
    return leer().get("equipos", {}).get((nombre or "").lower())


# ------------------------------------------------------------------ configuraciones
def conf_servidor(d: dict | None = None) -> str:
    d = d if d is not None else leer()
    if not d.get("servidor") or not d.get("equipos"):
        return ""
    lineas = ["# OCTOPUS - túnel con los equipos de la nube (lo escribe el panel; no lo edites a mano)",
              "[Interface]", f"Address = {IP_SERVIDOR}/24", f"PrivateKey = {d['servidor']['privada']}"]
    if any(e["modo"] == "oficina" for e in d["equipos"].values()):
        lineas.append(f"ListenPort = {PUERTO}")
    for e in sorted(d["equipos"].values(), key=lambda x: ipaddress.ip_address(x["ip"])):
        lineas += ["", "# " + re.sub(r"[^A-Za-z0-9._-]", "_", str(e["nombre"])), "[Peer]", f"PublicKey = {e['publica']}", f"AllowedIPs = {e['ip']}/32"]
        if e["modo"] == "nube":
            lineas += [f"Endpoint = {e['direccion']}:{PUERTO}", "PersistentKeepalive = 25"]
    return "\n".join(lineas) + "\n"


def conf_equipo(nombre: str) -> str:
    """El archivo octopus.conf de esa máquina (va en su instalador)."""
    d = leer()
    e = d.get("equipos", {}).get((nombre or "").lower())
    if not e:
        return ""
    lineas = [f"# OCTOPUS - túnel de {e['nombre']} con el servidor de la oficina", "[Interface]",
              f"Address = {e['ip']}/32", f"PrivateKey = {e['privada']}"]
    if e["modo"] == "nube":
        lineas.append(f"ListenPort = {PUERTO}")
    lineas += ["", "[Peer]", f"PublicKey = {d['servidor']['publica']}", f"AllowedIPs = {IP_SERVIDOR}/32"]
    if e["modo"] == "oficina":
        lineas += [f"Endpoint = {d['servidor']['direccion_publica']}:{PUERTO}", "PersistentKeepalive = 25"]
    return "\n".join(lineas) + "\n"


def huella(texto: str) -> str:
    return hashlib.sha256(texto.encode()).hexdigest()[:16] if texto else ""


def _escribir_conf_servidor(d: dict) -> None:
    """Deja la configuración del servidor y la petición para el temporizador del equipo."""
    conf = conf_servidor(d)
    f = _f("octopus.conf")
    # con permisos 600 desde el primer momento (lleva la clave privada del túnel)
    fd = os.open(str(f), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(conf)
    os.chmod(f, 0o600)
    _f("pedido").write_text(huella(conf) or "quitar", encoding="utf-8")


def estado() -> dict:
    """{falta_aplicar, aplicado, error}: lo que el temporizador del servidor dejó apuntado en data/tunel/."""
    conf = conf_servidor()
    try:
        aplicado = json.loads(_f("aplicado.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        aplicado = {}
    quiere = huella(conf) or "quitar"
    hecho = aplicado.get("huella") == quiere and aplicado.get("ok")
    pedido_desde = None
    try:
        pedido_desde = _f("pedido").stat().st_mtime
    except OSError:
        pass
    # el error solo cuenta si es de lo que se ha pedido ahora (no de una configuración anterior)
    fallo = aplicado.get("ok") is False and aplicado.get("huella") == quiere
    return {"falta_aplicar": bool(conf or aplicado.get("huella")) and not hecho, "aplicado": aplicado,
            "error": aplicado.get("detalle", "") if fallo else "",
            "pedido_desde": pedido_desde, "hay_equipos": bool(leer().get("equipos"))}


def config_agente_tunel(cfg: dict) -> dict:
    """La configuración del agente, cambiando la dirección del servidor por la del túnel."""
    viejo = str(cfg.get("servidor") or "")
    nuevo = dict(cfg)
    for k, v in cfg.items():
        if isinstance(v, str) and viejo and viejo in v:
            nuevo[k] = re.sub(r"(?<=[/@])" + re.escape(viejo) + r"(?=[:/]|$)", IP_SERVIDOR, v)
    nuevo["servidor"] = IP_SERVIDOR
    nuevo["ip_cerebro"] = IP_SERVIDOR
    nuevo["tunel"] = True
    return nuevo


LEEME_TUNEL = """
EQUIPO EN LA NUBE: este instalador lleva su túnel con el servidor de la oficina (archivo octopus.conf).
{pasos}
"""
PASOS = {
    ("oficina", "linux"): "No hay que hacer nada más: el instalador pone el túnel solo (WireGuard, gratis).\n"
                          "Antes, en el router de la oficina, la puerta UDP 51820 debe ir al servidor OCTOPUS.",
    ("nube", "linux"): "Antes de instalar: en el cortafuegos de tu nube (grupo de seguridad, firewall...) abre la\n"
                       "puerta UDP 51820 de esta máquina. El servidor de la oficina la llamará en unos minutos.",
    ("oficina", "manual"): "1. Instala WireGuard (gratis): https://www.wireguard.com/install/\n"
                           "2. En WireGuard: «Importar túnel desde archivo» → octopus.conf → «Activar».\n"
                           "3. Después, abre el instalador (INSTALAR.bat en Windows, INSTALAR.command en Mac).\n"
                           "Antes, en el router de la oficina, la puerta UDP 51820 debe ir al servidor OCTOPUS.",
    ("nube", "manual"): "1. En el cortafuegos de tu nube abre la puerta UDP 51820 de esta máquina.\n"
                        "2. Instala WireGuard (gratis): https://www.wireguard.com/install/\n"
                        "3. En WireGuard: «Importar túnel desde archivo» → octopus.conf → «Activar».\n"
                        "4. Espera un par de minutos y abre el instalador (INSTALAR.bat en Windows, INSTALAR.command en Mac).",
}


def leeme(nombre: str, so: str) -> str:
    e = ficha(nombre)
    if not e:
        return ""
    return LEEME_TUNEL.format(pasos=PASOS[(e["modo"], "linux" if so == "linux" else "manual")])

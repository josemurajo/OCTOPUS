# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 José Murillo Rajo · OCTOPUS Zero-Touch (ver LICENSE y NOTICE)
"""
OCTOPUS - DÓNDE ESTÁN LAS COPIAS Y CUÁNTO CUESTA RECUPERARLAS

Para que cualquiera entienda, sin saber de nubes:
  - dónde están guardadas sus copias (en su red, o en qué país, y si es dentro de la Unión Europea: RGPD/NIS2),
  - cuánto le cobraría su proveedor por SACAR los datos si un día tiene que recuperarlo todo (muchas nubes no
    cobran por guardar poco, pero sí por sacar mucho de golpe: es la sorpresa típica),
  - cuánto tardaría en recuperar un equipo entero (lo mide la prueba de recuperación semanal).

Solo mira la dirección del almacén: no se conecta a nada ni necesita claves. Los precios son orientativos
(los publicados por cada proveedor en diciembre de 2026) y se dicen siempre como «unos»: el panel recuerda
que se comprueben en la tarifa del proveedor.
"""
from __future__ import annotations

import ipaddress
import os
import re
import time
from urllib.parse import urlsplit

PRECIOS_FECHA = "diciembre de 2026"

# Países: (nombre, ¿en la Unión Europea?)
_PAIS = {
    "ie": ("Irlanda", True), "de": ("Alemania", True), "fr": ("Francia", True), "it": ("Italia", True),
    "es": ("España", True), "se": ("Suecia", True), "nl": ("Países Bajos", True), "fi": ("Finlandia", True),
    "pl": ("Polonia", True), "at": ("Austria", True), "be": ("Bélgica", True), "pt": ("Portugal", True),
    "dk": ("Dinamarca", True), "gb": ("Reino Unido", False), "ch": ("Suiza", False), "no": ("Noruega", False),
    "us": ("Estados Unidos", False), "ca": ("Canadá", False), "br": ("Brasil", False), "jp": ("Japón", False),
    "sg": ("Singapur", False), "au": ("Australia", False), "in": ("India", False), "kr": ("Corea del Sur", False),
    "hk": ("Hong Kong", False), "za": ("Sudáfrica", False), "ae": ("Emiratos Árabes", False),
    "il": ("Israel", False), "mx": ("México", False), "id": ("Indonesia", False), "cn": ("China", False),
}

# Regiones con nombre tipo AWS (también las usan Wasabi, IONOS y otros compatibles con S3)
_REGION_AWS = {
    "eu-west-1": "ie", "eu-west-2": "gb", "eu-west-3": "fr", "eu-central-1": "de", "eu-central-2": "ch",
    "eu-south-1": "it", "eu-south-2": "es", "eu-north-1": "se",
    "us-east-1": "us", "us-east-2": "us", "us-west-1": "us", "us-west-2": "us", "ca-central-1": "ca",
    "sa-east-1": "br", "ap-northeast-1": "jp", "ap-southeast-1": "sg", "ap-southeast-2": "au", "ap-south-1": "in",
    "ap-northeast-2": "kr", "ap-east-1": "hk", "af-south-1": "za", "me-central-1": "ae", "il-central-1": "il",
    "mx-central-1": "mx", "ap-southeast-3": "id",
}
# Wasabi pone algunas regiones en otro sitio que AWS
_REGION_WASABI = {"eu-central-1": "nl", "eu-central-2": "de", "eu-west-1": "gb", "eu-west-2": "fr",
                  "eu-south-1": "it", "eu-west-3": "gb"}
_CIUDAD = {  # Oracle (eu-madrid-1...), DigitalOcean (ams3...), Hetzner (fsn1...), Scaleway (fr-par...)
    "madrid": "es", "frankfurt": "de", "amsterdam": "nl", "paris": "fr", "marseille": "fr", "milan": "it",
    "stockholm": "se", "zurich": "ch", "london": "gb", "newport": "gb", "ashburn": "us", "phoenix": "us",
    "sanjose": "us", "chicago": "us", "toronto": "ca", "montreal": "ca", "saopaulo": "br", "tokyo": "jp",
    "osaka": "jp", "singapore": "sg", "sydney": "au", "melbourne": "au", "mumbai": "in", "hyderabad": "in",
    "seoul": "kr", "johannesburg": "za", "dubai": "ae", "jerusalem": "il", "queretaro": "mx",
    "ams": "nl", "fra": "de", "lon": "gb", "nyc": "us", "sfo": "us", "sgp": "sg", "syd": "au", "blr": "in",
    "tor": "ca", "atl": "us", "fsn": "de", "nbg": "de", "hel": "fi", "par": "fr", "waw": "pl", "logrono": "es",
}

# Cuánto cobra cada uno por SACAR datos (dólares por GB) y lo que regala cada mes.
#   gratis_gb: GB al mes sin coste · triple: gratis hasta 3 veces lo guardado (Backblaze) ·
#   igual: gratis mientras saques como mucho lo que tienes guardado (Wasabi)
_TARIFA = {
    "aws": {"nombre": "Amazon S3", "gratis_gb": 100, "precio": 0.09},
    "azure": {"nombre": "Microsoft Azure", "gratis_gb": 100, "precio": 0.087},
    "google": {"nombre": "Google Cloud", "gratis_gb": 0, "precio": 0.12},
    "b2": {"nombre": "Backblaze B2", "triple": True, "precio": 0.01},
    "wasabi": {"nombre": "Wasabi", "igual": True, "precio": None},
    "r2": {"nombre": "Cloudflare R2", "gratis_gb": float("inf"), "precio": 0},
    "oracle": {"nombre": "Oracle Cloud", "gratis_gb": 10 * 1024, "precio": 0.0085},
    "do": {"nombre": "DigitalOcean Spaces", "gratis_gb": 1024, "precio": 0.01},
    "hetzner": {"nombre": "Hetzner", "gratis_gb": 1024, "precio": 0.0011},
    "storagebox": {"nombre": "Hetzner Storage Box", "gratis_gb": float("inf"), "precio": 0},
    "red": {"nombre": "", "gratis_gb": float("inf"), "precio": 0},
}


def _pais(cod: str | None) -> tuple[str, bool | None]:
    if not cod:
        return "", None
    return _PAIS.get(cod, (cod.upper(), None))


def _privada(host: str) -> bool:
    host = (host or "").strip("[]").lower()
    if host in ("localhost",) or host.endswith((".local", ".lan", ".home", ".internal", ".localdomain")):
        return True
    if "." not in host:     # «nas», «servidor»: un nombre de la red de la oficina
        return True
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_private or ip.is_loopback or ip.is_link_local
    except ValueError:
        return False


def _ciudad(texto: str) -> str | None:
    for trozo in re.split(r"[-.]", texto.lower()):
        base = re.sub(r"\d+$", "", trozo)
        if base in _CIUDAD:
            return _CIUDAD[base]
    return None


def donde(repo: str, region: str = "") -> dict:
    """De una dirección de almacén (la de restic: s3:https://..., rest:https://..., b2:..., una carpeta...) saca
    {proveedor, tarifa, lugar, pais, ue, en_red}. Nunca devuelve usuarios ni contraseñas de la dirección."""
    r = (repo or "").strip()
    region = (region or "").strip().lower()
    info = {"proveedor": "", "tarifa": None, "lugar": "", "pais": "", "ue": None, "en_red": False}

    def pon(tarifa=None, cod=None, lugar=""):
        info["tarifa"] = tarifa
        info["pais"], info["ue"] = _pais(cod)
        if tarifa:
            info["proveedor"] = _TARIFA[tarifa]["nombre"]
        info["lugar"] = lugar or info["pais"]
        return info

    if not r or r == "octopus":
        info["en_red"] = True
        return pon("red", lugar="En el servidor OCTOPUS (en tu red)")
    tipo, _, resto = r.partition(":")
    tipo = tipo.lower()
    if tipo in ("b2",):
        return pon("b2", lugar="Backblaze (la región la eliges al crear la cuenta)")
    if tipo in ("azure",):
        return pon("azure", lugar="Microsoft Azure (mira la región de tu cuenta de almacenamiento)")
    if tipo in ("gs",):
        return pon("google", lugar="Google Cloud (mira la región del bucket)")
    if tipo == "sftp":
        host = resto.split("@")[-1].split(":")[0].split("/")[0]
        if _privada(host):
            info["en_red"] = True
            return pon("red", lugar="En tu red (otro equipo por SFTP)")
        if host.endswith("your-storagebox.de"):
            return pon("storagebox", "de", "Alemania o Finlandia (Hetzner)")
        return pon(None, lugar=f"En {host} (pregunta a tu proveedor en qué país está)")
    if tipo in ("s3", "rest", "swift") or r.startswith(("http://", "https://")):
        url = resto if tipo in ("s3", "rest", "swift") else r
        if not url.startswith(("http://", "https://")):
            url = "https://" + url
        host = (urlsplit(url).hostname or "").lower()
        if _privada(host):
            info["en_red"] = True
            return pon("red", lugar="En tu red (un NAS u otro servidor de la oficina)")
        m = re.search(r"s3[.-]([a-z]{2}-[a-z]+-\d)\.amazonaws\.com", host)
        if host.endswith("amazonaws.com"):
            reg = m.group(1) if m else region
            if not reg:
                return pon("aws", lugar="Amazon S3 (mira la región del bucket)")
            return pon("aws", _REGION_AWS.get(reg) or ("us" if reg.startswith("us-") else None))
        if "backblazeb2.com" in host:
            return pon("b2", "nl" if ".eu-" in host else ("us" if ".us-" in host else None))
        if host.endswith("r2.cloudflarestorage.com"):
            if ".eu.r2." in host:
                return pon("r2", lugar="Unión Europea (Cloudflare, jurisdicción UE)") | {"ue": True}
            return pon("r2", lugar="Lo decide Cloudflare (puede ser fuera de la UE: elige «jurisdicción UE» al crear el bucket)")
        if host.endswith("wasabisys.com"):
            reg = (re.search(r"s3\.([a-z]{2}-[a-z]+-\d)\.wasabisys", host) or [None, region or "us-east-1"])[1]
            return pon("wasabi", _REGION_WASABI.get(reg) or _REGION_AWS.get(reg))
        if host.endswith("oraclecloud.com"):
            return pon("oracle", _ciudad(host.split("objectstorage.")[-1]))
        if host.endswith("digitaloceanspaces.com"):
            return pon("do", _ciudad(host.split(".")[-3] if host.count(".") >= 2 else ""))
        if host.endswith("your-objectstorage.com"):
            return pon("hetzner", _ciudad(host))
        if host.endswith("your-storagebox.de"):
            return pon("storagebox", "de", "Alemania o Finlandia (Hetzner)")
        if host.endswith("googleapis.com"):
            return pon("google", lugar="Google Cloud (mira la región del bucket)")
        if host.endswith("blob.core.windows.net"):
            return pon("azure", lugar="Microsoft Azure (mira la región de tu cuenta de almacenamiento)")
        if host.endswith("ionoscloud.com"):
            reg = (re.search(r"s3-([a-z]{2}-[a-z]+-\d)", host) or [None, ""])[1]
            cod = {"eu-central-1": "de", "eu-central-2": "de", "eu-south-2": "es"}.get(reg)
            return pon(None, cod) | {"proveedor": "IONOS"}
        if host.endswith("scw.cloud"):
            return pon(None, _ciudad(host)) | {"proveedor": "Scaleway"}
        return pon(None, lugar=f"En {host} (pregunta a tu proveedor en qué país está)")
    # una carpeta
    if r.startswith(("\\\\", "//")) or tipo in ("smb",):
        info["en_red"] = True
        return pon("red", lugar="En una carpeta de red de la oficina")
    info["en_red"] = True
    return pon("red", lugar=f"En un disco o carpeta ({r[:80]})")


def _gb(bytes_: float | int | None) -> float:
    return (bytes_ or 0) / 1024 ** 3


def tamano(bytes_: float | int | None) -> str:
    gb = _gb(bytes_)
    if gb >= 1024:
        return f"{gb / 1024:.1f} TB".replace(".0 ", " ").replace(".", ",")
    if gb >= 10:
        return f"{gb:.0f} GB"
    if gb >= 1:
        return f"{gb:.1f} GB".replace(".", ",")
    return f"{max(1, round((bytes_ or 0) / 1024 ** 2))} MB"


def _dolares(x: float) -> str:
    if x < 1:
        return "menos de 1 $"
    if x < 10:
        return f"unos {x:.1f} $".replace(".", ",")
    return f"unos {x:,.0f} $".replace(",", ".")


def coste_recuperar(info: dict, bytes_recuperar: float | int | None, bytes_guardados: float | int | None = None) -> dict:
    """Cuánto costaría sacar `bytes_recuperar` de ese almacén. {dolares (None si no se sabe), texto, gratis}"""
    t = _TARIFA.get(info.get("tarifa") or "")
    gb = _gb(bytes_recuperar)
    cuanto = tamano(bytes_recuperar)
    if not t:
        return {"dolares": None, "gratis": False,
                "texto": f"Recuperar {cuanto}: no sé lo que cobra tu proveedor. Mira su tarifa: algunos cobran por sacar datos."}
    if info.get("tarifa") == "red":
        return {"dolares": 0, "gratis": True, "texto": f"Recuperar {cuanto}: sin coste (no sale de tu red)."}
    nombre = t["nombre"]
    if t.get("igual"):
        guardado = _gb(bytes_guardados) if bytes_guardados else gb
        if gb <= guardado:
            return {"dolares": 0, "gratis": True,
                    "texto": f"Recuperar {cuanto}: sin coste ({nombre} no cobra por sacar datos si no sacas más de lo que tienes guardado)."}
        return {"dolares": None, "gratis": False,
                "texto": f"Recuperar {cuanto}: es más de lo que tienes guardado; {nombre} puede pedirte un plan distinto."}
    if t.get("triple"):
        guardado = _gb(bytes_guardados) if bytes_guardados else gb
        extra = max(0.0, gb - 3 * guardado)
        if not extra:
            return {"dolares": 0, "gratis": True,
                    "texto": f"Recuperar {cuanto}: sin coste ({nombre} regala sacar hasta 3 veces lo que tienes guardado cada mes)."}
        d = extra * t["precio"]
        return {"dolares": d, "gratis": False, "texto": f"Recuperar {cuanto}: {_dolares(d)} con {nombre}."}
    gratis = t.get("gratis_gb", 0)
    if gb <= gratis:
        motivo = "no cobra por sacar datos" if gratis == float("inf") else f"los primeros {tamano(gratis * 1024 ** 3)} de cada mes son gratis"
        return {"dolares": 0, "gratis": True, "texto": f"Recuperar {cuanto}: sin coste ({nombre}: {motivo})."}
    d = (gb - gratis) * t["precio"]
    regalo = f"los primeros {tamano(gratis * 1024 ** 3)} de cada mes son gratis y después " if gratis else ""
    return {"dolares": d, "gratis": False,
            "texto": f"Recuperar {cuanto}: {_dolares(d)} con {nombre} ({regalo}cobra unos "
                     f"{str(t['precio']).replace('.', ',')} $ por GB)."}


def tiempo(segundos: float | None) -> str:
    if not segundos or segundos <= 0:
        return ""
    if segundos < 90:
        return "menos de 2 minutos"
    if segundos < 3600:
        return f"unos {round(segundos / 60)} minutos"
    horas = segundos / 3600
    if horas < 24:
        return f"unas {horas:.1f} horas".replace(".", ",").replace("unas 1,0 horas", "una hora")
    return f"unos {horas / 24:.1f} días".replace(".", ",")


def de_destino(destino: dict | None) -> dict:
    """La ubicación del destino de copia de un equipo (lo que se enseña en el panel, sin contraseñas)."""
    d = destino or {}
    tipo, sitio = d.get("tipo") or "octopus", d.get("donde") or ""
    if tipo == "s3":
        return donde("s3:" + sitio)
    if tipo == "rest":
        return donde("rest:" + sitio)
    if tipo == "carpeta":
        return donde(sitio)
    return donde("octopus")


def texto_lugar(info: dict) -> str:
    """«Irlanda (dentro de la UE)», «En tu red»..."""
    lugar = info.get("lugar") or "No se sabe"
    if info.get("en_red"):
        return lugar
    if info.get("ue") is True and "UE" not in lugar and "Unión Europea" not in lugar:
        return f"{lugar} (dentro de la UE)"
    if info.get("ue") is False:
        return f"{lugar} (fuera de la UE)"
    return lugar


def estimar_recuperacion(prueba: dict | None) -> str:
    """«Recuperar el equipo entero desde el servidor: unos 25 minutos (12 GB)», con lo que midió la prueba."""
    if not prueba or not prueba.get("ok") or not prueba.get("bytes_total") or not prueba.get("velocidad"):
        return ""
    seg = prueba["bytes_total"] / max(prueba["velocidad"], 1)
    return f"{tiempo(seg)} ({tamano(prueba['bytes_total'])}, medido en la última prueba)"


# --------------------------------------------------------------- tamaño del almacén (con caché)
_CACHE: dict = {}


def tamano_carpeta(ruta: str, max_seg: float = 20, cache_seg: float = 6 * 3600) -> int | None:
    """Lo que ocupa el almacén en disco (lo que habría que sacar del externo para recuperarlo todo)."""
    if not ruta or not os.path.isdir(ruta):
        return None
    hit = _CACHE.get(ruta)
    if hit and time.time() - hit[0] < cache_seg:
        return hit[1]
    total, inicio = 0, time.time()
    for raiz, _, archivos in os.walk(ruta):
        for a in archivos:
            try:
                total += os.path.getsize(os.path.join(raiz, a))
            except OSError:
                pass
        if time.time() - inicio > max_seg:
            return hit[1] if hit else None
    _CACHE[ruta] = (time.time(), total)
    return total

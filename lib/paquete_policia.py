# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 José Murillo Rajo · OCTOPUS Zero-Touch (ver LICENSE y NOTICE)
"""Genera el paquete de dos capas «Preparar para la policía» (España) sin escribir malware en claro en disco."""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import custodia
import sandbox_cliente as sbx

LEEME_POLICIA = """========================================================================
OCTOPUS ZERO-TOUCH — PAQUETE DE PRUEBAS PARA DENUNCIA / PERITAJE (ESPAÑA)
========================================================================

Incidente: #{id}   Equipo: {hostname}   Detectado (UTC): {detectado}
Generado (UTC): {generado_utc}   Por: {actor}

1. QUÉ CONTIENE ESTA CARPETA (Y QUÉ ES SEGURO ABRIR)
----------------------------------------------------
  - 01_ACTA_CADENA_CUSTODIA.txt  -> Cronología completa e integridad. SEGURO.
  - 02_INFORME_ANALISIS.txt      -> Qué se detectó (análisis estático). SEGURO.
  - 03_IOCS_Y_INDICADORES.txt    -> Hashes, IPs, URLs, carteras para la denuncia. SEGURO.
  - 04..08                       -> Cadena de custodia, manifiesto SHA-256, firma Ed25519 y sello RFC 3161.
  - 09_EVIDENCIAS_VOLATILES/     -> Procesos, conexiones, persistencia, eventos y reloj NTP (solo texto).
  - 10_MUESTRAS_CIFRADAS.zip     -> CONTIENE POSIBLE MALWARE. Cifrado AES-256.
                                    NO lo descomprimas en un equipo normal: entrégalo tal cual con su
                                    contraseña (anotada aparte desde el panel) a Policía, Guardia Civil o perito.

2. DÓNDE DENUNCIAR Y PEDIR AYUDA EN ESPAÑA
------------------------------------------
  - INCIBE (orientación gratuita y confidencial, 8:00-23:00 todos los días):
      Teléfono 017  ·  WhatsApp 900 116 117  ·  Telegram @INCIBE017
  - Policía Nacional (Unidad de Investigación Tecnológica / Ciberdelincuencia):
      Acude a cualquier comisaría (o predenuncia en Oficina Virtual + firma presencial en 72 h).
      Emergencias / delito en curso: 091 ó 112.
  - Guardia Civil (Grupo de Delitos Telemáticos — GDT / CiberComandancia):
      Acude a cualquier acuartelamiento o presenta denuncia en Sede Electrónica con certificado/Cl@ve.
      Emergencias: 062 ó 112.
  - Si eres empresa o autónomo y hubo acceso/cifrado de datos personales:
      Notificación obligatoria en 72 h a la AEPD (sedeagpd.gob.es, art. 33 RGPD).

3. ADVERTENCIA HONESTA SOBRE VALIDEZ PERICIAL (UNE 71506 / ISO 27037)
---------------------------------------------------------------------
  Este paquete preserva una adquisición lógica automatizada con hashes SHA-256 calculados en el equipo,
  cadena de custodia encadenada, firma Ed25519 del servidor y (si hubo Internet) sello de tiempo RFC 3161.
  Es idóneo para interponer denuncia y aportar indicadores técnicos, pero NO sustituye a un volcado físico
  bit a bit (E01/dd con bloqueador de escritura) realizado por Policía Científica o un perito informático
  colegiado. Si el perjuicio es grave, NO formatees ni borres el disco original antes de consultarles.
"""


def generar_paquete_policia(
    db_file: str,
    inc: dict,
    analisis: list[dict],
    restic_bin: str,
    env_cuarentena: dict,
    rutas_muestras: list[str],
    rutas_volatiles: list[str],
    manifiesto_adq_bytes: bytes | None,
    actor: str,
    carpeta_salida: Path,
    clave_muestras: str | None = None,
) -> tuple[Path, str, dict]:
    """Genera el .zip policial de dos capas en `carpeta_salida`. Devuelve (ruta_zip, clave_muestras, resumen)."""
    import pyzipper

    inc_id = int(inc["id"])
    clave = clave_muestras or secrets.token_urlsafe(14)
    generado_utc = custodia.utc_ahora()
    custodia.registrar(db_file, inc_id, actor, "PAQUETE_POLICIA_GENERADO", inc.get("snapshot_forense") or "",
                       f"{len(rutas_muestras)} muestras incluidas")
    eventos = custodia.listar(db_file, inc_id)
    integra, msg_cad = custodia.verificar_cadena(db_file, inc_id)

    # 1. Las muestras sospechosas, ya CIFRADAS (AES-256), a un temporal: nunca tocan el disco en claro y no se
    #    juntan todas en la memoria (con 200 muestras grandes un NAS pequeño se quedaba sin RAM; revisión 3, R3-C03)
    carpeta_salida.mkdir(parents=True, exist_ok=True)
    tmp_muestras = carpeta_salida / f".muestras_{inc_id}_{secrets.token_hex(4)}.zip.tmp"
    muestras_incluidas, muestras_omitidas = [], []
    try:
        with pyzipper.AESZipFile(tmp_muestras, "w", compression=pyzipper.ZIP_DEFLATED, encryption=pyzipper.WZ_AES) as zc:
            zc.setpassword(clave.encode("utf-8"))
            for r_snap in rutas_muestras[:200]:
                try:
                    datos = sbx.leer_de_cuarentena(restic_bin, env_cuarentena, inc["snapshot_forense"],
                                                   "/" + r_snap.lstrip("/"))
                    nombre_rel = r_snap.lstrip("/")
                    zc.writestr(nombre_rel, datos)
                    muestras_incluidas.append({"ruta": nombre_rel, "tamano": len(datos),
                                               "sha256": hashlib.sha256(datos).hexdigest()})
                    del datos
                except Exception as exc:
                    muestras_omitidas.append(f"{r_snap}: {str(exc)[:150]}")
        sha_muestras = _sha256_archivo(tmp_muestras)
        return _resto_del_paquete(db_file, inc, inc_id, analisis, restic_bin, env_cuarentena, rutas_volatiles,
                                  manifiesto_adq_bytes, actor, carpeta_salida, clave, generado_utc, eventos, integra,
                                  msg_cad, tmp_muestras, sha_muestras, muestras_incluidas, muestras_omitidas)
    finally:
        tmp_muestras.unlink(missing_ok=True)


def _sha256_archivo(ruta: Path) -> str:
    h = hashlib.sha256()
    with open(ruta, "rb") as fh:
        while bloque := fh.read(1 << 20):
            h.update(bloque)
    return h.hexdigest()


def _resto_del_paquete(db_file, inc, inc_id, analisis, restic_bin, env_cuarentena, rutas_volatiles,
                       manifiesto_adq_bytes, actor, carpeta_salida, clave, generado_utc, eventos, integra, msg_cad,
                       tmp_muestras, sha_muestras, muestras_incluidas, muestras_omitidas):

    # 2. Preparar los documentos legibles en claro
    archivos_paquete: dict[str, bytes] = {}
    archivos_paquete["00_LEEME_POLICIA_Y_DENUNCIA.txt"] = LEEME_POLICIA.format(
        id=inc_id, hostname=inc["hostname"], detectado=inc.get("detectado", ""),
        generado_utc=generado_utc, actor=actor,
    ).encode("utf-8")

    # Acta formal en español
    lineas_acta = [
        f"ACTA DE PRESERVACIÓN DIGITAL Y CADENA DE CUSTODIA — INCIDENTE #{inc_id}",
        "=" * 72,
        f"Equipo afectado:       {inc['hostname']}",
        f"Detección (UTC):       {inc.get('detectado')}",
        f"Origen de la alerta:   {inc.get('origen')} — {inc.get('motivo')}",
        f"Snapshot cuarentena:   {inc.get('snapshot_forense')} (almacén append-only)",
        f"Snapshot restaurado:   {inc.get('snapshot_restaurado') or 'ninguno'}",
        f"Integridad cadena:     {'ÍNTEGRA' if integra else 'ALTERADA'} — {msg_cad}",
        f"Generado por:          {actor} el {generado_utc}",
        "",
        "CRONOLOGÍA VERIFICABLE (UTC):",
        "-" * 72,
    ]
    for e in eventos:
        lineas_acta.append(f"#{e['seq']:03d} | {e['fecha_utc']} | {e['actor']} | {e['accion']} | {e['objeto']} | {e['detalle']}")
        lineas_acta.append(f"      hash={e['hash_actual']}")
    archivos_paquete["01_ACTA_CADENA_CUSTODIA.txt"] = ("\n".join(lineas_acta) + "\n").encode("utf-8")

    # Informe de análisis e IOCs consolidados
    sospechosos = [a for a in analisis if a.get("sospechoso")]
    iocs_tot = {k: set() for k in ("ips", "urls", "onions", "correos", "carteras")}
    lineas_inf = [f"INFORME DE ANÁLISIS ESTÁTICO — INCIDENTE #{inc_id} ({inc['hostname']})", "=" * 72,
                  f"Archivos analizados: {len(analisis)}  ·  Sospechosos: {len(sospechosos)}", ""]
    for a in sospechosos[:100]:
        lineas_inf.append(f"- {a.get('ruta', a.get('sha256'))} [{a.get('nivel_riesgo', '?').upper()}]")
        lineas_inf.append(f"    SHA-256: {a.get('sha256')}  ·  Tipo: {a.get('tipo')}")
        lineas_inf.append(f"    Motivos: {'; '.join(a.get('motivos') or [])}")
        if a.get("clamav"):
            lineas_inf.append(f"    ClamAV:  {a['clamav']}")
        if a.get("yara"):
            lineas_inf.append(f"    YARA:    {', '.join(a['yara'][:5])}")
        if a.get("lnk"):
            lineas_inf.append(f"    LNK:     {a['lnk']}")
        if a.get("pdf"):
            lineas_inf.append(f"    PDF:     {'; '.join(a['pdf'][:5])}")
        if (a.get("pe") or {}).get("imports_sospechosos"):
            lineas_inf.append(f"    Funciones del programa: {', '.join(a['pe']['imports_sospechosos'][:8])}")
        if a.get("comprimido"):
            c = a["comprimido"]
            lineas_inf.append(f"    Comprimido: {c.get('entradas')} archivos"
                              + (" · POSIBLE BOMBA DE DESCOMPRESIÓN" if c.get("bomba_descompresion") else "")
                              + (f" · dentro: {', '.join((c.get('sospechosos') or [])[:8])}" if c.get("sospechosos") else ""))
        for k in iocs_tot:
            iocs_tot[k].update((a.get("iocs") or {}).get(k) or [])
    lineas_inf += ["", f"Muestras incluidas (cifradas) en 10_MUESTRAS_CIFRADAS.zip: {len(muestras_incluidas)}"]
    lineas_inf += [f"  {m['sha256']}  {m['ruta']}" for m in muestras_incluidas]
    if muestras_omitidas:
        lineas_inf += ["", "Muestras que NO se pudieron incluir (y por qué):"] + [f"  - {x}" for x in muestras_omitidas]
    archivos_paquete["02_INFORME_ANALISIS.txt"] = ("\n".join(lineas_inf) + "\n").encode("utf-8")

    lineas_ioc = [f"INDICADORES DE COMPROMISO (IOCs) — INCIDENTE #{inc_id}", "=" * 72, "", "HASHES SHA-256 SOSPECHOSOS:"]
    lineas_ioc += [f"  {a['sha256']}  {a.get('ruta', '')}" for a in sospechosos if a.get("sha256")]
    for titulo, k in (("IPs PÚBLICAS:", "ips"), ("URLs:", "urls"), ("DOMINIOS .ONION:", "onions"),
                      ("CORREOS:", "correos"), ("CARTERAS CRIPTOMONEDA:", "carteras")):
        if iocs_tot[k]:
            lineas_ioc += ["", titulo] + [f"  {x}" for x in sorted(iocs_tot[k])]
    archivos_paquete["03_IOCS_Y_INDICADORES.txt"] = ("\n".join(lineas_ioc) + "\n").encode("utf-8")

    archivos_paquete["04_CADENA_CUSTODIA.json"] = json.dumps(
        {"incidente_id": inc_id, "integra": integra, "verificacion": msg_cad, "eventos": eventos},
        indent=2, ensure_ascii=False,
    ).encode("utf-8")
    if manifiesto_adq_bytes:
        archivos_paquete["05_MANIFIESTO_ADQUISICION.json"] = manifiesto_adq_bytes

    # Volátiles (solo texto plano) desde cuarentena
    for r_vol in rutas_volatiles[:20]:
        try:
            datos_v = sbx.leer_de_cuarentena(restic_bin, env_cuarentena, inc["snapshot_forense"],
                                             "/" + r_vol.lstrip("/"), limite=2 * 1024 * 1024)
            archivos_paquete["09_EVIDENCIAS_VOLATILES/" + os.path.basename(r_vol)] = datos_v
        except Exception:
            continue

    # 3. Manifiesto estándar sha256sum -c + firma Ed25519 + sellado de tiempo RFC 3161
    lineas_sha = [f"{hashlib.sha256(b).hexdigest()}  {nom}" for nom, b in archivos_paquete.items()]
    lineas_sha.append(f"{sha_muestras}  10_MUESTRAS_CIFRADAS.zip")
    lineas_sha.sort(key=lambda linea: linea.split("  ", 1)[1])
    manifiesto_sha_bytes = ("\n".join(lineas_sha) + "\n").encode("utf-8")
    archivos_paquete["06_MANIFIESTO_SHA256.sha256"] = manifiesto_sha_bytes

    firma = custodia.firmar_bytes(manifiesto_sha_bytes)
    archivos_paquete["07_FIRMA_SERVIDOR.sig"] = json.dumps(firma, indent=2, ensure_ascii=False).encode("utf-8")

    sello = custodia.sellar_tiempo_rfc3161(manifiesto_sha_bytes)
    if sello.get("ok"):
        archivos_paquete["08_SELLADO_TIEMPO/manifiesto.tsq"] = sello["tsq"]
        archivos_paquete["08_SELLADO_TIEMPO/manifiesto.tsr"] = sello["tsr"]
        archivos_paquete["08_SELLADO_TIEMPO/verificar_sello.txt"] = (
            f"Sello RFC 3161 obtenido de: {sello['tsa']}\n"
            f"SHA-256 sellado (06_MANIFIESTO_SHA256.sha256): {sello['sha256']}\n"
            f"Fecha solicitud (UTC): {sello['fecha_solicitud_utc']}\n\n"
            "Verificación con OpenSSL (descargando el certificado CA de la TSA):\n"
            "  openssl ts -verify -data 06_MANIFIESTO_SHA256.sha256 -in 08_SELLADO_TIEMPO/manifiesto.tsr -CAfile cacert.pem\n"
        ).encode("utf-8")

    # 4. Escribir el ZIP final de una vez (nunca se descarga uno a medias)
    fecha_nom = datetime.now(timezone.utc).strftime("%Y%m%d")
    host_limpio = "".join(c if c.isalnum() or c in "-_" else "_" for c in str(inc["hostname"]))[:40]
    ruta_zip = carpeta_salida / f"incidente_{inc_id}_{host_limpio}_{fecha_nom}_policia.zip"
    tmp_zip = ruta_zip.with_name(ruta_zip.name + ".tmp")
    try:
        with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_DEFLATED) as zout:
            for nom, contenido in sorted(archivos_paquete.items()):
                zout.writestr(nom, contenido)
            zout.write(tmp_muestras, arcname="10_MUESTRAS_CIFRADAS.zip", compress_type=zipfile.ZIP_STORED)
        os.replace(tmp_zip, ruta_zip)
    finally:
        tmp_zip.unlink(missing_ok=True)

    sha_paquete = _sha256_archivo(ruta_zip)
    custodia.registrar(db_file, inc_id, actor, "PAQUETE_POLICIA_LISTO", sha_paquete,
                       f"sello_rfc3161={'si' if sello.get('ok') else 'no'}; muestras={len(muestras_incluidas)}")
    return ruta_zip, clave, {"sha256_zip": sha_paquete, "muestras": len(muestras_incluidas),
                             "omitidas": len(muestras_omitidas),
                             "sello_ok": bool(sello.get("ok")), "integra": integra}

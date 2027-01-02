#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 José Murillo Rajo · OCTOPUS Zero-Touch (ver LICENSE y NOTICE)
"""
Prueba de la copia «imagen de disco» de Windows (agentes/octopus_imagen.py).

  python tests/ci/prueba_imagen.py           -> lo que se puede comprobar en cualquier sistema (destinos, avisos)
  python tests/ci/prueba_imagen.py real D:   -> en Windows con wbadmin: hace una copia de verdad de una carpeta
                                               pequeña en D: y comprueba que Windows la ve como versión
"""
import os
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "agentes"))
import octopus_imagen as oi  # noqa: E402

FALLOS = []


def chk(c, n, x=""):
    print(("PASS " if c else "FAIL ") + n, x if not c else "")
    if not c:
        FALLOS.append(n)


def basica():
    v = oi.destino_valido
    chk(v("E:") == "E:" and v("e:\\") == "E:", "una unidad (E:)")
    chk(v("\\\\NAS\\copias") == "\\\\NAS\\copias" and v("\\\\NAS\\copias\\") == "\\\\NAS\\copias",
        "una carpeta de red (\\\\NAS\\copias)")
    for malo in ("", "C:/x", "E:\\carpeta", "rm -rf /", "\\\\solo", "E: & calc", "\\\\s\\c\" x"):
        chk(v(malo) is None, f"no vale: {malo!r}")
    if oi.SYSTEM != "windows":
        chk(oi.disponible()[0] is False and "Windows" in oi.disponible()[1], "fuera de Windows lo dice claro")
        chk(oi.hacer("E:")["status"] == "error" and oi.versiones("E:") == [], "fuera de Windows no hace nada")
    chk(len(oi.COMO_RECUPERAR) >= 4 and any("Recuperación de imagen" in p for p in oi.COMO_RECUPERAR),
        "pasos para recuperar el ordenador entero")
    chk(any("Mayúsculas" in p for p in oi.COMO_RECUPERAR), "explica que sin pendrive basta Mayúsculas + Reiniciar")
    import datetime as _dt
    esperado = _dt.datetime(2026, 12, 31, 21, 39, tzinfo=_dt.timezone.utc).astimezone().strftime("%d/%m/%Y %H:%M")
    chk(oi.fecha_local("12/31/2026-21:39") == esperado and oi.fecha_local("raro") == "raro",
        "la fecha de la imagen sale a la española y en hora de aquí (wbadmin la da en UTC y a la americana)")
    # la comprobación de la imagen en el servidor (lib/carpeta_imagenes.py)
    sys.path.insert(0, str(RAIZ / "lib"))
    import carpeta_imagenes as ci
    base = Path(tempfile.mkdtemp(prefix="oct_img_"))
    disp = ci.disponible
    ci.disponible = lambda: (True, "")
    try:
        chk("No hay ninguna imagen" in ci.comprobar_imagen(base, "PC1")["mensaje"], "sin imagen: lo dice")
        eq = base / "imagenes" / "WindowsImageBackup" / "pc1"
        (eq / "Catalog").mkdir(parents=True)
        chk("catálogo" in ci.comprobar_imagen(base, "PC1")["mensaje"], "sin catálogo: Windows no la reconocería")
        (eq / "Catalog" / "GlobalCatalog").write_bytes(b"x")
        (eq / "Backup 2026-12-31 213900").mkdir()
        (eq / "Backup 2026-12-31 213900" / "BackupSpecs.xml").write_text("<roto", encoding="utf-8")
        chk("dañada" in ci.comprobar_imagen(base, "PC1")["mensaje"], "descripción de la imagen rota: lo dice")
        # como lo escribe Windows de verdad: cabecera UTF-8 pero letras en la codificación de Windows, o UTF-16
        specs = eq / "Backup 2026-12-31 213900" / "BackupSpecs.xml"
        for cod in ("cp1252", "utf-16"):
            specs.write_bytes('<?xml version="1.0" encoding="utf-8"?><Backup Label="Año nuevo"/>'.encode(cod))
            chk(ci.leer_specs(specs) is True and "disco de Windows" in ci.comprobar_imagen(base, "PC1")["mensaje"],
                f"descripción escrita por Windows en {cod}: no la da por dañada")
        (eq / "Backup 2026-12-31 213900" / "BackupSpecs.xml").write_text("<a/>", encoding="utf-8")
        chk("disco de Windows" in ci.comprobar_imagen(base, "PC1")["mensaje"], "sin el disco de Windows: lo dice")
    finally:
        ci.disponible = disp
    if os.name == "nt":      # que el PowerShell que abre la imagen esté bien escrito (se comprueba sin ejecutarlo)
        import subprocess
        r = subprocess.run(["powershell", "-NoProfile", "-Command",
                            "[void][ScriptBlock]::Create($env:OCT_PS); 'BIEN'"], capture_output=True, text=True,
                           env={**os.environ, "OCT_PS": ci._PS_COMPROBAR_VHDX})
        chk("BIEN" in (r.stdout or ""), "el PowerShell que abre la imagen en solo lectura está bien escrito", r.stderr)


def real(destino):
    ok, motivo = oi.disponible()
    chk(ok, "wbadmin está en este Windows", motivo)
    if not ok:
        return
    sistema = os.environ.get("SystemDrive", "C:")
    r = oi.hacer(sistema, mirar_si_ocupado=False)
    chk(r["status"] == "error" and "mismo disco" in r["message"], "no guarda la imagen en el disco de Windows", r)
    carpeta = Path(tempfile.mkdtemp(prefix="octopus_imagen_", dir=sistema + "\\"))
    (carpeta / "documento.txt").write_text("hola desde la prueba de imagen\n" * 100, encoding="utf-8")
    antes = oi.versiones(destino)
    r = oi.hacer(destino, incluir=str(carpeta), mirar_si_ocupado=False)
    chk(r["status"] == "success", "wbadmin hace la copia", r)
    despues = oi.versiones(destino)
    chk(len(despues) > len(antes), "Windows ve la copia nueva como versión", (antes, despues))
    chk((Path(destino + "\\") / "WindowsImageBackup").is_dir(), "la carpeta WindowsImageBackup está en el destino")


if __name__ == "__main__":
    basica()
    if len(sys.argv) > 2 and sys.argv[1] == "real":
        real(oi.destino_valido(sys.argv[2]) or sys.argv[2])
    print("FALLOS:", FALLOS or "ninguno")
    sys.exit(1 if FALLOS else 0)

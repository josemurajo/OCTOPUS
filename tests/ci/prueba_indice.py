#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 José Murillo Rajo · OCTOPUS Zero-Touch (ver LICENSE y NOTICE)
"""Prueba de velocidad (con restic de verdad): buscar y explorar con el índice de archivos da LO MISMO que con restic,
y más rápido; el mantenimiento de la noche prepara índices y quita los viejos; la limpieza de copias antiguas hace un
solo «prune» y el almacén queda bien. Escribe los tiempos de antes y después. Necesita restic en el PATH."""
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
TMP = Path(tempfile.mkdtemp())
BOVEDA = TMP / "boveda"
os.environ.update(OCTOPUS_BOVEDA_DIR=str(BOVEDA), OCTOPUS_DATA=str(TMP / "data"), RESTIC_PASSWORD="clave-prueba-123",
                  RESTIC_CACHE_DIR=str(TMP / "cache"), OCTOPUS_INDICE_DIR=str(TMP / "indice"))
sys.path.insert(0, str(RAIZ / "lib"))
import mantenimiento as m  # noqa: E402
import agentes  # noqa: E402
import indice  # noqa: E402

F = []


def chk(c, n, x=""):
    print(("PASS " if c else "FAIL ") + n, "" if c else x, flush=True)
    if not c:
        F.append(n)


restic = m.restic_bin()
if not (shutil.which(restic) or Path(restic).is_file()):
    print("FAIL restic no está instalado")
    sys.exit(1)
repo = BOVEDA / "octopus-backups"
e = m.restic_env(str(repo), "clave-prueba-123")
subprocess.run([restic, "init"], env=e, check=True, capture_output=True)
datos = TMP / "datos"
for d in range(40):
    carpeta = datos / f"cliente{d:02d}" / "facturas"
    carpeta.mkdir(parents=True)
    for i in range(60):
        (carpeta / f"factura_{d:02d}_{i:03d}.pdf").write_text(f"factura {d} {i}")
(datos / "cliente07" / "Contrato Especial.docx").write_text("contrato")
for n in range(4):   # 4 copias (en la última, un archivo nuevo)
    if n == 3:
        (datos / "cliente07" / "contrato_nuevo.docx").write_text("nuevo")
    subprocess.run([restic, "backup", "--host", "PC-OFI", str(datos)], env=e, check=True, capture_output=True)
equipo = {"hostname": "PC-OFI", "os_family": "windows" if os.name == "nt" else "linux"}
copias, err = agentes.copias_por_equipo(force=True)
chk(len(copias.get("pc-ofi", [])) == 4, "4 copias del equipo", err)


def normal(res):
    return sorted((r["path"], tuple(sorted(v["copia"] for v in r["versiones"]))) for r in res.get("resultados", []))


# antes: sin índices (restic find)
t0 = time.time()
antes = agentes.buscar_en_servidor(equipo, "contrato")
t_antes = time.time() - t0
chk(antes["status"] == "success" and antes["total"] == 2, "sin índice encuentra los 2 contratos", antes)
for _ in range(120):   # se preparan solos en segundo plano tras la primera búsqueda
    if all(indice.tiene(c["id"]) for c in copias["pc-ofi"]):
        break
    time.sleep(0.5)
chk(all(indice.tiene(c["id"]) for c in copias["pc-ofi"]), "tras buscar, los índices se preparan solos")
t0 = time.time()
despues = agentes.buscar_en_servidor(equipo, "contrato")
t_despues = time.time() - t0
chk(normal(antes) == normal(despues), "con índice da exactamente lo mismo", (normal(antes), normal(despues)))
chk(next(r for r in despues["resultados"] if r["path"].endswith("contrato_nuevo.docx"))["versiones"].__len__() == 1,
    "el archivo nuevo solo está en la última copia")
print(f"     buscar: antes {t_antes:.2f} s · después {t_despues:.2f} s")
chk(t_despues < t_antes, "buscar va más rápido con el índice", (t_antes, t_despues))
chk(agentes.buscar_en_servidor(equipo, "CONTRATO especial")["total"] == 1, "sin distinguir mayúsculas")

# explorar una carpeta: igual con y sin índice
carpeta = str(datos / "cliente07")
# la copia que tiene el contrato nuevo (la última; en Windows dos copias seguidas pueden salir con la misma hora)
ultima = next(r for r in despues["resultados"] if r["path"].endswith("contrato_nuevo.docx"))["versiones"][0]["copia"]
con = agentes.listar_en_servidor(equipo, ultima, carpeta)
f_idx = indice._f(ultima)
f_idx.rename(f_idx.with_suffix(".aparte"))
t0 = time.time()
sin = agentes.listar_en_servidor(equipo, ultima, carpeta)
t_sin = time.time() - t0
f_idx.with_suffix(".aparte").rename(f_idx)
t0 = time.time()
agentes.listar_en_servidor(equipo, ultima, carpeta)
t_con = time.time() - t0
quitar = lambda r: [(i["name"], i["type"], i["size"]) for i in r.get("items", [])]  # noqa: E731
chk(quitar(con) == quitar(sin) and len(quitar(con)) == 3, "explorar una carpeta: lo mismo con y sin índice", (quitar(con), quitar(sin)))
print(f"     explorar: sin índice {t_sin:.2f} s · con índice {t_con:.2f} s")

# mantenimiento de la noche: quita índices de copias que ya no existen y prepara los que faltan
(TMP / "indice" / "deadbeef.tsv.gz").write_bytes(b"")
indice._f(copias["pc-ofi"][1]["id"]).unlink()
env = {"RESTIC_REPOSITORY": "rest:https://x/octopus-backups", "RESTIC_PASSWORD": "clave-prueba-123"}
r = m.indices(env)
chk(r["ok"] and "1 nuevos, 1 viejos" in r["detalle"], "la noche prepara el que falta y quita el viejo", r)

# limpieza de copias antiguas: un solo «prune» y el almacén queda bien
os.environ["RETENCION_DAILY"] = "1"
env.update(RETENCION_DAILY="1", RETENCION_WEEKLY="0", RETENCION_MONTHLY="0")
llamadas = []
real_run = m.run
m.run = lambda cmd, **k: (llamadas.append(cmd[1] if len(cmd) > 1 else ""), real_run(cmd, **k))[1]
r = m.retencion(env)
m.run = real_run
chk(r["ok"], "la limpieza sale bien", r)
chk(llamadas.count("prune") <= 1 and "--prune" not in str(llamadas), "un solo «prune» (antes, hasta seis)", llamadas)
chk(subprocess.run([restic, "check"], env=e, capture_output=True).returncode == 0, "y el almacén está bien")
r = m.verificar(env)
chk(r["ok"], "la comprobación del almacén (en paralelo) sale bien", r)

print("\nFALLOS:", F if F else "ninguno")
sys.exit(1 if F else 0)

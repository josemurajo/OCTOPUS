#!/usr/bin/env python3
"""«Pasar a un ordenador nuevo» entre sistemas distintos (Windows ↔ Linux/Mac), con restic de verdad.
Antes fallaba siempre: buscaba la carpeta con la ruta a la manera del equipo NUEVO (revisión 10 de Antigravity)."""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "lib"))
sys.path.insert(0, str(RAIZ / "agentes"))
import zerotouch_agent as za
import mantenimiento as _m

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass
FALLOS = []


def chk(cond, nombre, extra=""):
    print(("PASS " if cond else "FAIL ") + nombre, "" if cond else extra)
    if not cond:
        FALLOS.append(nombre)


# 1. La ruta del equipo viejo, sea del sistema que sea
r = za._ruta_snapshot_origen
chk(r(r"C:\Users\pepe\Fotos") == "/C/Users/pepe/Fotos" and r("c:\\") == "/C" and r(r"D:\Datos") == "/D/Datos"
    and r("/home/ana//Fotos/") == "/home/ana/Fotos" and r("/Users/ana") == "/Users/ana",
    "ruta del equipo viejo igual en cualquier sistema (C:\\Users → /C/Users, /home se queda)",
    [r(r"C:\Users\pepe\Fotos"), r("c:\\"), r("/home/ana//Fotos/")])

# 2. Nombres que Windows no admite
n = za._nombre_para_windows
chk(n("Captura 10:30:05.png") == "Captura 10_30_05.png" and n("Icon\r") == "Icon_" and n("nota.") == "nota"
    and n("CON.txt") == "_CON.txt" and n("normal [1].pdf") == "normal [1].pdf" and n('a"b|c?.txt') == "a_b_c_.txt",
    "nombres de Mac/Linux que Windows no admite se arreglan («:» → «_», Icon\\r, CON, punto final)")

restic = _m.restic_bin()
if not (os.path.isfile(restic) or shutil.which("restic")):
    print("restic no está: se salta la parte de verdad")
else:
    tmp = Path(tempfile.mkdtemp(prefix="oct_pasar_"))
    viejo = tmp / "viejo" / "Fotos"
    viejo.mkdir(parents=True)
    (viejo / "Factura [2026].txt").write_text("factura", encoding="utf-8")
    (viejo / "año.txt").write_text("ñ", encoding="utf-8")
    (viejo / "solo_lectura.txt").write_text("ro", encoding="utf-8")
    os.chmod(viejo / "solo_lectura.txt", stat.S_IREAD)
    raro = os.name != "nt"
    if raro:
        (viejo / "Captura 10:30.png").write_bytes(b"PNG-de-prueba")
    env = dict(os.environ, RESTIC_REPOSITORY=str(tmp / "repo"), RESTIC_PASSWORD="x", RESTIC_CACHE_DIR=str(tmp / "c"))
    subprocess.run([restic, "init"], env=env, capture_output=True, timeout=120)
    rb = subprocess.run([restic, "backup", str(viejo), "--json"], env=env, capture_output=True, text=True,
                        encoding="utf-8", errors="replace", timeout=300)
    snap = [json.loads(x) for x in rb.stdout.splitlines() if '"summary"' in x][0]["snapshot_id"]
    origen_snap = za.snapshot_path(str(viejo))
    if raro:   # lo que en un Windows habría que sacar aparte (la lista sale igual en cualquier sistema)
        es_dir, rar, hay = za._inspeccionar_para_windows(snap, origen_snap, env)
        chk(es_dir and hay and [x[1] for x in rar] == ["Captura 10_30.png"], "detecta los nombres que Windows no admite",
            rar)
    za.restic_env = lambda cfg, central=False: env
    za.suspender_detector = lambda *a, **k: None
    za.aceptar_senuelos_actuales = lambda: None
    destino = tmp / "nuevo" / "Desde-viejo"
    (destino).mkdir(parents=True)
    (destino / "año.txt").write_text("otro distinto", encoding="utf-8")       # ya hay uno distinto: al lado
    res = za.traer_de_otro({}, snap, [{"origen": str(viejo), "destino": str(destino)}])
    nombres = sorted(p.name for p in destino.iterdir())
    chk(res.get("status") == "success" and (destino / "Factura [2026].txt").read_text(encoding="utf-8") == "factura"
        and (destino / "año (recuperado).txt").read_text(encoding="utf-8") == "ñ"
        and (destino / "año.txt").read_text(encoding="utf-8") == "otro distinto"
        and os.access(destino / "solo_lectura.txt", os.W_OK)
        and (not raro or (destino / "Captura 10:30.png").read_bytes() == b"PNG-de-prueba"),
        "trae la carpeta (corchetes, tildes, de solo lectura) sin machacar lo que ya había", [res, nombres])
    # La rama de un Windows trayendo de un Linux/Mac (se simula aquí: crear «a:b» no se puede en Windows). restic no
    # deja --include y --exclude juntos: antes no salía ningún archivo normal (revisión 11 de Antigravity)
    if raro:
        (viejo / "CON.txt").write_text("reservado", encoding="utf-8")
        (viejo / "sub").mkdir()
        (viejo / "sub" / "Informe.pdf").write_text("I", encoding="utf-8")
        (viejo / "sub" / "informe.pdf").write_text("i", encoding="utf-8")
        distingue = len(list((viejo / "sub").iterdir())) == 2      # en un Mac el disco no distingue mayúsculas
        rb = subprocess.run([restic, "backup", str(viejo), "--json"], env=env, capture_output=True, text=True,
                            encoding="utf-8", errors="replace", timeout=300)
        snap2 = [json.loads(x) for x in rb.stdout.splitlines() if '"summary"' in x][0]["snapshot_id"]
        sistema_antes, dueno_antes = za.SYSTEM, za.devolver_dueno
        za.SYSTEM, za.devolver_dueno = "windows", (lambda *_a: None)
        try:
            dest_w = tmp / "nuevo_windows"
            rw = za.traer_de_otro({}, snap2, [{"origen": str(viejo), "destino": str(dest_w)}])
        finally:
            za.SYSTEM, za.devolver_dueno = sistema_antes, dueno_antes
        hay = sorted(str(p.relative_to(dest_w)) for p in dest_w.rglob("*") if p.is_file())
        chk(rw.get("status") == "success" and "Factura [2026].txt" in hay and "año.txt" in hay
            and "Captura 10_30.png" in hay and "_CON.txt" in hay and "Captura 10:30.png" not in hay
            and "CON.txt" not in hay
            and len([h for h in hay if h.lower().startswith(os.path.join("sub", "informe"))]) == (2 if distingue else 1)
            and rw.get("destinos_ok") == [str(dest_w)],
            "un Windows trae de un Linux/Mac: lo normal, y lo raro con el nombre arreglado (sin pisar mayúsculas)",
            [rw, hay])
    # el mismo origen escrito a la manera de Windows desde un Linux («/C/...»): no rompe, dice que no está
    res2 = za.traer_de_otro({}, snap, [{"origen": r"C:\NoExiste\Fotos", "destino": str(destino)}])
    chk(res2.get("status") == "error" and res2.get("message"),
        "una ruta de Windows que no está en la copia da error claro", res2)

    # 3. Dueño en Linux/Mac: lo traído deja de ser de root (solo se puede probar siendo root)
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        import pwd
        otro = next((p for p in pwd.getpwall() if p.pw_uid >= 1000 and p.pw_uid != 65534), None) \
            or next((p for p in pwd.getpwall() if p.pw_uid not in (0,)), None)
        if otro:
            casa = Path("/home") / otro.pw_name
            creada = not casa.exists()
            prueba = casa / "oct_prueba_dueno"
            try:
                prueba.mkdir(parents=True, exist_ok=True)
                (prueba / "a.txt").write_text("x")
                za._devolver_dueno_posix(str(prueba))
                st = os.stat(prueba / "a.txt")
                chk(st.st_uid == otro.pw_uid, "Linux/Mac: lo traído pasa a ser de la persona, no de root",
                    (st.st_uid, otro.pw_uid))
            finally:
                shutil.rmtree(prueba, ignore_errors=True)
                if creada:
                    shutil.rmtree(casa, ignore_errors=True)
    os.chmod(viejo / "solo_lectura.txt", stat.S_IREAD | stat.S_IWRITE)
    shutil.rmtree(tmp, ignore_errors=True)

# 4. Lo traído se sigue copiando aunque quede fuera de las carpetas de siempre
# (dentro de la carpeta personal: las temporales del Mac están en /private, que con razón no se copia)
siempre = Path(tempfile.mkdtemp(prefix="oct_siempre_", dir=Path.home()))
fuera = Path(tempfile.mkdtemp(prefix="oct_traido_", dir=Path.home()))
(siempre / "dentro").mkdir()
try:
    za.AJUSTES_SERVIDOR["rutas_extra"] = [str(fuera)]
    rutas = za.backup_paths({"backup_paths": [str(siempre)]})
    chk(str(fuera) in rutas and str(siempre) in rutas, "lo traído de otro equipo entra en lo que se copia", rutas)
    za.AJUSTES_SERVIDOR["rutas_extra"] = [str(siempre / "dentro")]
    chk(za.backup_paths({"backup_paths": [str(siempre)]}) == [str(siempre)],
        "si ya está dentro de lo que se copia, no se repite")
    za.AJUSTES_SERVIDOR["rutas_extra"] = ["C:\\Windows" if os.name == "nt" else "/etc"]
    chk(za.backup_paths({"backup_paths": [str(siempre)]}) == [str(siempre)],
        "una carpeta del sistema nunca entra por ahí")
finally:
    za.AJUSTES_SERVIDOR.pop("rutas_extra", None)
    shutil.rmtree(fuera, ignore_errors=True)
    shutil.rmtree(siempre, ignore_errors=True)

print("FALLOS:", ", ".join(FALLOS) if FALLOS else "ninguno")
sys.exit(1 if FALLOS else 0)

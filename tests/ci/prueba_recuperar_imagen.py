#!/usr/bin/env python3
"""«Recuperar la imagen de disco a distancia» (agentes/octopus_recuperar_imagen.py) SIN tocar el arranque ni
reiniciar nada: el guion de WinRE, la entrada de arranque de un solo uso y la limpieza (revisión 15 de Antigravity)."""
import os
import shutil
import sys
import tempfile
from pathlib import Path
from subprocess import CompletedProcess

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "agentes"))
sys.path.insert(0, str(RAIZ / "lib"))
import octopus_recuperar_imagen as rec  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass
FALLOS = []


def chk(cond, nombre, extra=""):
    print(("PASS " if cond else "FAIL ") + nombre, "" if cond else extra)
    if not cond:
        FALLOS.append(nombre)


p_es = rec.parsear_reagentc("Estado de Windows RE:        Habilitado\nUbicación de Windows RE:     "
                            "\\\\?\\GLOBALROOT\\device\\harddisk0\\partition4\\Recovery\\WindowsRE\n")
p_en = rec.parsear_reagentc("Windows RE status:         Enabled\nWindows RE location:       "
                            "\\\\?\\GLOBALROOT\\device\\harddisk0\\partition4\\Recovery\\WindowsRE\n")
p_off = rec.parsear_reagentc("Estado de Windows RE:        Deshabilitado\n")
chk(p_es["activo"] and p_es["ruta"].endswith(r"\Recovery\WindowsRE") and p_en == p_es and not p_off["activo"],
    "reagentc /info: entiende español, inglés y apagado", [p_es, p_en, p_off])
g = rec.extraer_guid("La entrada {12345678-abcd-ef01-2345-6789abcdef01} se creó correctamente.")
chk(g == "{12345678-abcd-ef01-2345-6789abcdef01}" and rec.extraer_guid("error") == "", "saca el GUID de bcdedit")
ini = rec.generar_winpeshl()
chk("[LaunchApps]" in ini and "cmd.exe, /c X:\\Windows\\System32\\octopus_recuperar.cmd" in ini,
    "winpeshl.ini lanza el guion en vez del menú", ini)

cmd = rec.generar_cmd("12/31/2026-21:39", r"\\192.168.1.34\OCTOPUS_imagenes", "HP650", "run_01",
                      r"PC\octopus_imagen", "clv%123-Aa9")
chk("clv%%123-Aa9" in cmd and "wpeutil InitializeNetwork" in cmd and '-machine:"%OCT_MAQ%"' in cmd
    and cmd.index('findstr /C:"%OCT_VER%"') < cmd.index("wbadmin start sysrecovery")
    and cmd.index("GlobalCatalog") < cmd.index("wbadmin start sysrecovery")
    and "-recreateDisks" not in cmd and "OCTOPUS_ESTADO=%OCT_RUN% OK" in cmd and "wpeutil reboot" in cmd
    and "-quiet" in cmd,
    "guion (red): comprueba la imagen ANTES de borrar, deja su estado en la carpeta y reinicia", cmd[:400])
cmd_usb = rec.generar_cmd("12/31/2026-21:39", "E:", "HP650", "run_02", recrear_discos=True)
chk("for %%d in (C D E" in cmd_usb and "-recreateDisks" in cmd_usb and "net use" not in cmd_usb,
    "guion (disco USB): busca la letra en WinRE", cmd_usb[:300])
malos = 0
for args in (("12/31/2026-21:39 & calc", r"\\1.2.3.4\s", "HP", "run1", "u", "p"),
             ("12/31/2026-21:39", r"\\1.2.3.4\s", "HP", "run1", "u", 'clave"mala'),
             ("12/31/2026-21:39", r"\\1.2.3.4\s", "HP", "run1", "u", "clave\nmal"),
             ("12/31/2026-21:39", r"C:\Windows\System32", "HP", "run1", "", ""),
             ("12/31/2026-21:39", r"\\1.2.3.4\s", "HP & x", "run1", "", "")):
    try:
        rec.generar_cmd(*args)
    except ValueError:
        malos += 1
chk(malos == 5, "no deja colar órdenes en la versión, el destino, la contraseña o el nombre", malos)

tmp = Path(tempfile.mkdtemp(prefix="oct_rec_img_"))
try:
    orig = tmp / "orig_re"
    orig.mkdir()
    (orig / "Winre.wim").write_bytes(b"WIM")
    (orig / "boot.sdi").write_bytes(b"SDI")
    rec.SYSTEM = "windows"
    rec.DIR_TEMP = tmp / "OctopusWinRE"
    llamadas = []

    def fake_run(c, timeout=600, ocultar=""):
        llamadas.append(c)
        if c[:2] == ["dism", "/Mount-Wim"]:
            m = next(a.split(":", 1)[1] for a in c if a.startswith("/MountDir:"))
            (Path(m) / "Windows" / "System32" / "boot").mkdir(parents=True, exist_ok=True)
            (Path(m) / "Windows" / "System32" / "boot" / "winload.efi").write_bytes(b"EFI")
        if c[:2] == ["bcdedit", "/create"] and "/device" in c:
            return CompletedProcess(c, 0, "La entrada {11111111-1111-1111-1111-111111111111} se creó.", "")
        if c[:2] == ["bcdedit", "/create"] and "osloader" in c:
            return CompletedProcess(c, 0, "La entrada {22222222-2222-2222-2222-222222222222} se creó.", "")
        return CompletedProcess(c, 0, "", "")

    import octopus_imagen as imi
    rec._run = fake_run
    rec._estado_equipo_para_recuperar = lambda d: {"uefi": True, "enchufado": True, "cable_activo": True,
                                                    "bitlocker": "Off", "libre_gb": 50.0, "winre_activo": True,
                                                    "winre_ruta": str(orig), "es_red": True}
    rec._exportar_drivers_red_terceros = lambda c: False
    imi.versiones = lambda *a, **k: ["12/31/2026-21:39"]
    imi._maquina = lambda: "HP650"
    st = tmp / "estado"
    # sin cargador: no se toca nada
    est_ok = rec._estado_equipo_para_recuperar
    rec._estado_equipo_para_recuperar = lambda d: {**est_ok(d), "enchufado": False}
    r0 = rec.preparar_y_reiniciar(st, "12/31/2026-21:39", r"\\192.168.1.34\OCTOPUS_imagenes", "run_no", "u", "p")
    chk(r0["status"] == "error" and "cargador" in r0["message"] and not llamadas,
        "con batería no se empieza (ni se toca el arranque)", r0)
    rec._estado_equipo_para_recuperar = est_ok
    r_v = rec.preparar_y_reiniciar(st, "01/01/2027-10:00", r"\\192.168.1.34\OCTOPUS_imagenes", "run_no", "u", "p")
    chk(r_v["status"] == "error" and "No se encuentra la imagen" in r_v["message"] and not llamadas,
        "si esa imagen no está, no se toca nada", r_v)
    r = rec.preparar_y_reiniciar(st, "12/31/2026-21:39", r"\\192.168.1.34\OCTOPUS_imagenes", "run_ok", "u", "p")
    txt = [" ".join(c) for c in llamadas]
    chk(r["status"] == "success" and any("/bootsequence {22222222-2222-2222-2222-222222222222}" in x for x in txt)
        and not any("{ramdiskoptions}" in x or "{default}" in x or "reagentc" in x for x in txt)
        and any(x.startswith("shutdown /r /t 60") for x in txt)
        and (st / "recuperar_imagen_pendiente.json").is_file(),
        "prepara una entrada de arranque propia de UN solo uso (sin tocar la de Windows) y reinicia", [r, txt])
    (st / "recuperacion_imagen_resultado.txt").write_text("OCTOPUS_ESTADO=run_ok OK\n", encoding="utf-8")
    llamadas.clear()
    res_l = rec.limpiar(st)
    chk(res_l == {"run_id": "run_ok", "estado": "OK", "detalle": ""} and not rec.DIR_TEMP.exists()
        and any("/delete {22222222-2222-2222-2222-222222222222}" in " ".join(c) for c in llamadas)
        and not (st / "recuperar_imagen_pendiente.json").exists(),
        "al volver: quita la entrada de arranque y la carpeta temporal, y lee el resultado", [res_l, llamadas])
    # si bcdedit falla a mitad: se deshace lo hecho y no se reinicia
    llamadas.clear()

    def run_falla(c, timeout=600, ocultar=""):
        if c[:2] == ["bcdedit", "/create"] and "osloader" in c:
            llamadas.append(c)
            return CompletedProcess(c, 1, "", "Acceso denegado")
        return fake_run(c, timeout, ocultar)
    rec._run = run_falla
    rf = rec.preparar_y_reiniciar(st, "12/31/2026-21:39", r"\\192.168.1.34\OCTOPUS_imagenes", "run_f", "u", "p")
    txt = [" ".join(c) for c in llamadas]
    chk(rf["status"] == "error" and any("/delete {11111111-1111-1111-1111-111111111111}" in x for x in txt)
        and not any(x.startswith("shutdown") for x in txt) and not rec.DIR_TEMP.exists(),
        "si algo falla al prepararlo, se deshace y NO se reinicia", [rf, txt])

    # el panel lee el estado que deja el equipo en la carpeta de imágenes del servidor
    import carpeta_imagenes as ci
    base = tmp / "srv"
    (base / "imagenes").mkdir(parents=True)
    (base / "imagenes" / "octopus_recuperacion_HP650.log").write_text(
        "OCTOPUS_ESTADO=otra OK\nOCTOPUS_ESTADO=run_ok WINRE_INICIO\nOCTOPUS_ESTADO=run_ok RESTAURANDO\n"
        "bla bla\nOCTOPUS_ESTADO=run_ok ERROR rc=5\n", encoding="utf-8")
    lr = ci.leer_log_recuperacion(base, "HP650", "run_ok")
    chk(lr.get("estado") == "ERROR" and lr.get("detalle") == "rc=5" and ci.leer_log_recuperacion(base, "HP650", "x") == {},
        "el panel lee en qué va la recuperación (de esta orden, no de otra)", lr)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("FALLOS:", ", ".join(FALLOS) if FALLOS else "ninguno")
sys.exit(1 if FALLOS else 0)

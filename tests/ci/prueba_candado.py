"""Una sola copia a la vez en el equipo (agentes/zerotouch_agent.py, CandadoCopia), también entre dos programas
distintos, y el detector de ataques sin comerse el procesador en un equipo con muchos archivos.

En el portátil de pruebas el instalador lanzaba la primera copia y el agente, al arrancar, otra igual: dos copias
de lo mismo a la vez, frenándose entre ellas.

    python tests/ci/prueba_candado.py
"""
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

AGENTES = Path(__file__).resolve().parents[2] / "agentes"
sys.path.insert(0, str(AGENTES))
import zerotouch_agent as a  # noqa: E402

FALLOS = []


def chk(c, n, x=""):
    print("PASS" if c else "FAIL", n, x)
    if not c:
        FALLOS.append(n)


d = Path(tempfile.mkdtemp())
ruta = d / "copia.candado"


class Candado(a.CandadoCopia):
    def ruta(self):
        return ruta


OTRO = ("import sys; sys.path.insert(0, sys.argv[1]); import zerotouch_agent as a\n"
        "class C(a.CandadoCopia):\n    def ruta(self): return __import__('pathlib').Path(sys.argv[2])\n"
        "print('SI' if C('x').acquire() else 'NO')")


def otro_programa() -> str:
    r = subprocess.run([sys.executable, "-c", OTRO, str(AGENTES), str(ruta)], capture_output=True, text=True,
                       timeout=60)
    return (r.stdout.strip().splitlines() or [r.stderr.strip()])[-1]


c = Candado("copia.candado")
chk(c.acquire(), "la primera copia coge el candado")
r = []
t = threading.Thread(target=lambda: r.append(c.acquire()))
t.start()
t.join()
chk(r == [False], "otra copia dentro del mismo agente espera su turno")
chk(otro_programa() == "NO", "otra copia lanzada aparte (como la del instalador) no empieza a la vez")
c.release()
chk(otro_programa() == "SI", "al acabar la primera, otra puede copiar")
chk(c.acquire(), "y se puede volver a coger")
c.release()

# si el programa que lo tenía se muere, el sistema lo suelta: nunca se queda atascado
p = subprocess.Popen([sys.executable, "-c", OTRO.replace("print('SI' if C('x').acquire() else 'NO')",
                      "k = C('x'); k.acquire(); import time; print('LO TENGO', flush=True); time.sleep(60)"),
                      str(AGENTES), str(ruta)], stdout=subprocess.PIPE, text=True)
chk(p.stdout.readline().strip() == "LO TENGO", "otro programa coge el candado")
chk(not Candado("copia.candado").acquire(), "mientras lo tiene, aquí no se copia")
p.kill()
p.wait(timeout=30)
c2 = Candado("copia.candado")
chk(c2.acquire(), "si ese programa se muere, el candado queda libre solo")
c2.release()

# una copia pedida desde el panel no se pierde: espera a que acabe la que está en marcha (la del instalador)
import time  # noqa: E402
p = subprocess.Popen([sys.executable, "-c", OTRO.replace("print('SI' if C('x').acquire() else 'NO')",
                      "k = C('x'); k.acquire(); import time; print('LO TENGO', flush=True); time.sleep(4)"),
                      str(AGENTES), str(ruta)], stdout=subprocess.PIPE, text=True)
p.stdout.readline()
c3 = Candado("copia.candado")
chk(not c3.acquire(espera=1), "con prisa (1 s) no espera a la otra copia")
t0 = time.monotonic()
chk(c3.acquire(espera=60), "lo que pide el panel espera su turno y luego copia", f"{time.monotonic() - t0:.0f} s")
c3.release()
p.wait(timeout=30)
chk(a.ESPERA_ORDEN >= 600, "y espera bastante (la primera copia puede tardar)")

# la barra de progreso: el agente lee lo que va diciendo restic y lo apunta para el panel
import json as _json  # noqa: E402
a.log_file = lambda: d / "agent.log"
pr = a.Progreso("copia")
chk(a.leer_progreso()["fase"] == "preparando", "al empezar, «preparando»")
pr._ultimo = 0
pr.linea(_json.dumps({"message_type": "status", "percent_done": 0.375, "total_files": 400, "files_done": 150,
                      "total_bytes": 4000, "bytes_done": 1500, "seconds_remaining": 90}))
p2 = a.leer_progreso()
chk(p2 and p2["porcentaje"] == 37.5 and p2["bytes_total"] == 4000 and p2["segundos_restantes"] == 90,
    "apunta porcentaje, tamaño y lo que queda", p2)
pr.linea("esto no es json"); pr.linea('{"message_type": "summary"}')
chk(a.leer_progreso()["porcentaje"] == 37.5, "lo que no es una línea de estado no estropea nada")
r = a._ejecutar_leyendo([sys.executable, "-c", "import json\nfor i in range(3): print(json.dumps({'message_type':'status','percent_done':i/2}))"],
                        dict(__import__("os").environ), pr.linea, 60)
chk(r.returncode == 0 and r.stdout.count("status") == 3, "sin modo discreto también se lee línea a línea")
a.borrar_progreso()
chk(a.leer_progreso() is None, "al acabar se quita (el panel deja de ver «Copiando…»)")

# recuperar en Windows aunque las mayúsculas no coincidan (Windows no las distingue; dentro de la copia sí)
import pathlib as _pl  # noqa: E402
b = _pl.Path(tempfile.mkdtemp())
(b / "C" / "Users" / "Usuario" / "Desktop" / "prueba OCTOPUS").mkdir(parents=True)
chk(a._buscar_sin_mayusculas(b, "C/Users/usuario/Desktop/PRUEBA OCTOPUS") == b / "C" / "Users" / "Usuario" / "Desktop" / "prueba OCTOPUS",
    "encuentra la carpeta recuperada aunque se pida con otras mayúsculas")
chk(a._buscar_sin_mayusculas(b, "C/Users/Otro") is None, "y si no está, lo dice")
r = a.run_cmd([sys.executable, "-c", "import sys; sys.stdout.buffer.write('Configuración local ñ'.encode('utf-8'))"])
chk("Configuración" in r.stdout or r.returncode == 0, "las salidas con tildes no rompen nada")

# discos de máquinas virtuales: fuera de la copia normal solo si su copia propia está activa
a.AJUSTES_SERVIDOR["vms"] = {"activa": False}
chk("*.vdi" not in a.opciones_backup({}), "sin copia de máquinas virtuales: sus discos siguen en la copia normal")
a.AJUSTES_SERVIDOR["vms"] = {"activa": True}
o = a.opciones_backup({})
chk("*.vdi" in o and "*.vhdx" in o and "*.vmdk" in o, "con ella activa: los discos van en su copia propia, no en la normal")
a.AJUSTES_SERVIDOR.pop("vms", None)

# el detector de ataques: con pocos archivos repasa cada 10 s; si repasar tarda mucho, espera más (≤ 5 % del tiempo)
chk(a._espera_detector(10, 0.2) == 10, "equipo normal: el detector repasa cada 10 s")
e = a._espera_detector(10, 30)
chk(e >= 30 * 19, "equipo lento (30 s por repaso): espera mucho más para no gastar", f"{e:.0f} s")
chk("local" in a._DETECTOR_SALTAR, "no recorre AppData\\Local (la copia tampoco la guarda)")

print("FALLOS:", ", ".join(FALLOS) if FALLOS else "ninguno")
sys.exit(1 if FALLOS else 0)

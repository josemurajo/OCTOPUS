#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 José Murillo Rajo · OCTOPUS Zero-Touch (ver LICENSE y NOTICE)
"""
OCTOPUS Zero-Touch - Arranque del servidor dentro del contenedor (punto de entrada de la imagen).

Pone en marcha y vigila (si uno se cae, se vuelve a arrancar):
  - el almacen de copias (restic rest-server, HTTPS, modo solo-anadir) en el puerto 8000
  - el panel web HTTPS (gunicorn) en el 8080, por donde los agentes recogen sus ordenes
  - el mantenimiento nocturno (limpieza, verificacion, copia del servidor, vigilancia)
"""
from __future__ import annotations

import os

# En Windows, la variable TZ con un nombre como «Europe/Madrid» la malinterpreta Windows (la lee como «hora universal»)
# y todas las horas del panel salían con una hora de menos. Windows ya sabe su zona horaria: se quita antes de que
# nada mire la hora (y antes de arrancar el panel y los demás programas). Visto en el servidor de pruebas.
if os.name == "nt" and "/" in os.environ.get("TZ", ""):
    os.environ["OCTOPUS_TZ"] = os.environ.pop("TZ")

import shutil  # noqa: E402
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / "lib"))
DATA = Path(os.environ.get("OCTOPUS_DATA", "/data"))
BOVEDA = Path(os.environ.get("OCTOPUS_BOVEDA_DIR", "/boveda"))
HTPASSWD = DATA / "boveda.htpasswd"
_parar = threading.Event()
_procesos: dict[str, subprocess.Popen] = {}
_inicios: dict[str, float] = {}


def programa(nombre: str) -> str:
    """Ruta de restic / rest-server: la carpeta bin de la instalacion (Windows y Mac sin Docker) o el PATH."""
    for carpeta in (os.environ.get("OCTOPUS_BIN"), str(BASE_DIR / "bin")):
        if carpeta:
            for n in (nombre + ".exe", nombre) if os.name == "nt" else (nombre,):
                if (Path(carpeta) / n).is_file():
                    return str(Path(carpeta) / n)
    return shutil.which(nombre) or nombre


def log(msg: str) -> None:
    linea = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] [octopus] {msg}"
    try:
        print(linea, flush=True)
    except UnicodeEncodeError:      # registro de Windows sin UTF-8: que una tilde o una flecha nunca pare el servidor
        print(linea.encode("ascii", "replace").decode("ascii"), flush=True)


def preparar_carpetas() -> None:
    for d in ("panel", "ssh", "logs", "ansible", "sandbox"):
        (DATA / d).mkdir(parents=True, exist_ok=True)
    for d in (DATA, DATA / "ssh"):
        try:
            os.chmod(d, 0o700)
        except OSError:
            pass
    try:
        BOVEDA.mkdir(parents=True, exist_ok=True)
    except OSError as exc:     # el disco USB de las copias desenchufado: el panel tiene que arrancar igual y avisar
        log(f"No se puede usar la carpeta de las copias ({BOVEDA}): {exc}")


def ips_de_este_equipo() -> tuple[set[str], str]:
    """(todas las IPv4 de este equipo, la de la tarjeta por la que sale a la red)."""
    import socket
    todas = set()
    try:
        todas = {ai[4][0] for ai in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)}
    except OSError:
        pass
    principal = ""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as u:
            u.connect(("8.8.8.8", 53))       # no envía nada: solo pregunta por qué tarjeta se sale
            principal = u.getsockname()[0]
            todas.add(principal)
    except OSError:
        pass
    return todas, principal


def ip_cambiada() -> str | None:
    """En casa el router da las IP solas: tras un apagón el PC del servidor puede tener otra. Antes el certificado se
    quedaba con la vieja y ningún equipo podía volver a conectar (revisión del 29/12/2026). Devuelve la IP nueva."""
    if os.environ.get("OCTOPUS_NATIVO") != "1" or os.environ.get("OCTOPUS_PUBLIC_HOST"):
        return None
    import ipaddress
    ip = os.environ.get("OCTOPUS_IP", "").strip()
    try:
        if not ipaddress.ip_address(ip).is_private or ipaddress.ip_address(ip).is_loopback:
            return None
    except ValueError:
        return None
    todas, principal = ips_de_este_equipo()
    if not principal or ip in todas or not ipaddress.ip_address(principal).is_private:
        return None
    return principal


def actualizar_ip() -> None:
    """La IP la decide el instalador del equipo anfitrion (OCTOPUS_IP); si cambia, se actualiza
    (y se emite un certificado nuevo con la misma autoridad: los equipos siguen confiando)."""
    import configuracion
    nueva = ip_cambiada()
    if nueva:
        log(f"La IP de este servidor ha cambiado ({os.environ.get('OCTOPUS_IP')} -> {nueva}): se actualiza el "
            f"certificado; los equipos lo encuentran solos")
        os.environ["OCTOPUS_IP"] = nueva
        # también en los ajustes del arranque (install\.env): si no, al reiniciar el PC volvía la IP vieja
        f = BASE_DIR / "install" / ".env"
        try:
            if f.is_file():
                lineas = [l for l in f.read_text(encoding="utf-8").splitlines() if not l.startswith("OCTOPUS_IP=")]
                f.write_text("\n".join(lineas + [f"OCTOPUS_IP={nueva}"]) + "\n", encoding="utf-8")
        except OSError as exc:
            log(f"No se pudo apuntar la IP nueva en {f}: {exc}")
    ip = os.environ.get("OCTOPUS_IP", "").strip()
    cambios = False
    for clave in ("OCTOPUS_IP", "OCTOPUS_PUBLIC_HOST"):
        valor = os.environ.get(clave, "").strip()
        if valor and configuracion.leer_env().get(clave) != valor:
            configuracion.fijar(clave, valor)
            cambios = True
    if cambios or os.environ.get("OCTOPUS_NOMBRES_EXTRA"):
        configuracion.certificado_tls()   # solo emite otro si cambian los nombres
        configuracion.config_agentes()
    log(f"Los equipos llegan a este servidor por: {configuracion.leer_env().get('OCTOPUS_PUBLIC_HOST') or ip or '(sin fijar)'}")


def _comando_panel(py: str) -> list[str]:
    """gunicorn en Linux/Mac; en Windows (sin gunicorn) cheroot, que tambien es de produccion y lleva HTTPS."""
    if shutil.which("gunicorn") and os.name != "nt":
        return ["gunicorn", "-c", str(BASE_DIR / "install" / "gunicorn_panel.py"), "admin_panel:app"]
    try:
        import cheroot  # noqa: F401
        return [py, str(BASE_DIR / "lib" / "panel_cheroot.py")]
    except ImportError:
        return [py, str(BASE_DIR / "lib" / "admin_panel.py")]


RUTA_ELEGIDA = DATA / "boveda_ruta.txt"          # la escribe el panel al elegir otro disco (modo casa)
DESCONECTADA = DATA / "boveda_desconectada"       # el panel avisa «conecta tu disco de copias» mientras exista


MARCA_BOVEDA = ".octopus_boveda"


def _es_nuestra(ruta: Path) -> bool:
    """¿Esta carpeta es NUESTRO almacén (y no la de otro pendrive que ha cogido la misma letra)? Sí si tiene la marca
    o ya hay copias dentro (un almacén de restic: config + keys). Si las hay, se pone la marca."""
    try:
        if (ruta / MARCA_BOVEDA).is_file():
            return True
        if any((h / "config").is_file() and (h / "keys").is_dir() for h in ruta.iterdir() if h.is_dir()):
            try:
                (ruta / MARCA_BOVEDA).write_text("Almacen de copias de OCTOPUS. No borres este archivo.\n",
                                                 encoding="utf-8")
            except OSError:
                pass
            return True
    except OSError:
        pass
    return False


PARAR_ALMACEN = DATA / "almacen_parado"           # lo pone el panel mientras pasa las copias a otro disco


def desconectada() -> bool:
    """¿El almacén tiene que estar parado? (sin su disco, o mientras se pasan las copias a otro)."""
    return DESCONECTADA.exists() or PARAR_ALMACEN.exists()


def boveda_actual() -> Path:
    """Dónde se guardan las copias: la carpeta elegida en el panel (un disco USB, otro disco...) o la de instalación.
    Si el disco elegido no está conectado (o el que hay en esa letra es OTRO disco), se apunta para que el panel lo
    diga claro y el almacén no arranca (antes, otro pendrive con la misma letra recibía un almacén vacío nuevo y
    las copias parecían perdidas; revisión de Antigravity, 29/12/2026)."""
    try:
        elegida = RUTA_ELEGIDA.read_text(encoding="utf-8").strip()
    except OSError:
        elegida = ""
    externa = BOVEDA.anchor and BOVEDA.anchor.lower() != BASE_DIR.anchor.lower()
    if not elegida:
        # disco externo puesto al instalar (-Boveda E:\\Copias): una vez que ha tenido copias, en esa letra tiene que
        # estar ESE disco (otro pendrive en la misma letra no se usa; revisión de Antigravity)
        if externa and (DATA / "boveda_iniciada").is_file() and not _es_nuestra(BOVEDA):
            try:
                DESCONECTADA.write_text(str(BOVEDA), encoding="utf-8")
            except OSError:
                pass
            return BOVEDA
        if BOVEDA.anchor and not Path(BOVEDA.anchor).exists():
            try:
                DESCONECTADA.write_text(str(BOVEDA), encoding="utf-8")
            except OSError:
                pass
        else:
            DESCONECTADA.unlink(missing_ok=True)
        return BOVEDA
    ruta = Path(elegida)
    if ruta.anchor and not Path(ruta.anchor).exists() or not ruta.parent.exists() or not _es_nuestra(ruta):
        try:
            DESCONECTADA.write_text(elegida, encoding="utf-8")
        except OSError:
            pass
        log(f"El disco de las copias no está conectado ({elegida}): las copias esperan a que se conecte")
    else:
        DESCONECTADA.unlink(missing_ok=True)
    # el panel y el mantenimiento leen el almacén directamente del disco: que miren en el disco nuevo
    os.environ["OCTOPUS_BOVEDA_DIR"] = str(ruta)
    return ruta


def comandos() -> dict[str, list[str]]:
    py = sys.executable
    return {
        "almacen": [programa("rest-server"), "--path", str(boveda_actual()), "--listen", ":8000", "--append-only",
                    "--htpasswd-file", str(HTPASSWD), "--tls",
                    "--tls-cert", str(BASE_DIR / "data" / "tls" / "panel.crt"),
                    "--tls-key", str(BASE_DIR / "data" / "tls" / "panel.key")],
        "panel": _comando_panel(py),
    }


def arrancar(nombre: str, cmd: list[str]) -> None:
    env = dict(os.environ, PYTHONUNBUFFERED="1", API_BIND="127.0.0.1")
    _procesos[nombre] = subprocess.Popen(cmd, cwd=str(BASE_DIR), env=env)
    _inicios[nombre] = time.time()
    log(f"{nombre} en marcha (pid {_procesos[nombre].pid})")


def esperar_almacen(segundos: int = 60) -> bool:
    import ssl
    import urllib.request
    import urllib.error
    ctx = ssl.create_default_context(cafile=str(BASE_DIR / "data" / "tls" / "ca.crt"))
    fin = time.time() + segundos
    while time.time() < fin:
        try:
            urllib.request.urlopen("https://127.0.0.1:8000/", timeout=2, context=ctx)
            return True
        except urllib.error.HTTPError:
            return True  # 401/404: responde
        except Exception:
            time.sleep(1)
    return False


def iniciar_repositorios() -> None:
    if desconectada():
        return
    import configuracion
    env = configuracion.leer_env()
    for repo, clave in ((env.get("RESTIC_REPOSITORY"), env.get("RESTIC_PASSWORD")),
                        (env.get("RESTIC_REPOSITORY_CUARENTENA"), env.get("RESTIC_PASSWORD_CUARENTENA"))):
        if not repo or not clave:
            continue
        e = dict(os.environ, RESTIC_REPOSITORY=repo, RESTIC_PASSWORD=clave,
                 RESTIC_CACERT=env.get("RESTIC_CACERT", ""), RESTIC_CACHE_DIR=str(DATA / ".cache" / "restic"))
        if subprocess.run([programa("restic"), "cat", "config"], env=e, capture_output=True, timeout=120).returncode != 0:
            r = subprocess.run([programa("restic"), "init"], env=e, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
            nombre = repo.rsplit("/", 1)[-1]
            log(f"Repositorio {nombre}: {'creado' if r.returncode == 0 else 'ERROR ' + r.stderr.strip()[-200:]}")
    # ya tiene copias: a partir de ahora, si el disco es externo, tiene que ser ESTE (marca dentro del almacén)
    try:
        (DATA / "boveda_iniciada").write_text("1", encoding="utf-8")
        b = boveda_actual()
        if b.is_dir() and not (b / MARCA_BOVEDA).exists():
            (b / MARCA_BOVEDA).write_text("Almacen de copias de OCTOPUS. No borres este archivo.\n", encoding="utf-8")
    except OSError:
        pass


def mantenimiento_nocturno() -> None:
    hora, minuto = (os.environ.get("MANTENIMIENTO_HORA", "03:30").split(":") + ["0"])[:2]
    while not _parar.is_set():
        ahora = datetime.now()
        prox = ahora.replace(hour=int(hora), minute=int(minuto), second=0, microsecond=0)
        if prox <= ahora:
            prox += timedelta(days=1)
        if _parar.wait((prox - ahora).total_seconds()):
            return
        if desconectada():          # sin el disco de las copias no hay nada que mantener (solo errores)
            log("Mantenimiento pospuesto: el disco de las copias no está conectado")
            continue
        log("Mantenimiento nocturno...")
        with open(DATA / "logs" / "mantenimiento.log", "a", encoding="utf-8") as fh:
            subprocess.run([sys.executable, str(BASE_DIR / "lib" / "mantenimiento.py"), "todo"],
                           cwd=str(BASE_DIR), stdout=fh, stderr=subprocess.STDOUT)


def terminar(*_):
    _parar.set()


def mostrar_acceso_en_registro(cred: Path) -> None:
    """En un NAS (Synology, QNAP, Unraid, Portainer...) no hay terminal a mano: la forma facil de ver la
    contrasena inicial es el "Registro" del contenedor en la propia web del NAS. Solo se hace si el archivo
    de instalacion lo pide (OCTOPUS_MOSTRAR_ACCESO=1) y mientras nadie haya entrado aun: es de un solo uso
    y el panel obliga a cambiarla nada mas entrar (entonces borra el archivo y deja de salir)."""
    if os.environ.get("OCTOPUS_MOSTRAR_ACCESO", "").strip().lower() not in ("1", "si", "sí", "true", "yes"):
        return
    try:
        texto = cred.read_text(encoding="utf-8").strip()
    except OSError:
        return
    raya = "=" * 64
    log(raya)
    log("PRIMER ACCESO A OCTOPUS (sale aqui solo hasta que entres la primera vez)")
    for linea in texto.splitlines():
        if linea.strip():
            log("   " + linea.strip())
    log(raya)


def quitar_marca_parado() -> bool:
    """Marca huérfana: si el PC se apagó a mitad de pasar las copias a otro disco, el almacén se quedaba parado para
    siempre y sin aviso (revisión 3 de Antigravity, R3-C02). Al arrancar no hay ningún traslado en marcha."""
    try:
        PARAR_ALMACEN.unlink()
        log("Había una marca de «almacén parado» de un traslado de copias que no terminó: se quita")
        return True
    except FileNotFoundError:
        return False
    except OSError as exc:
        log(f"No se pudo quitar la marca de almacén parado: {exc}")
        return False


def main() -> int:
    signal.signal(signal.SIGTERM, terminar)
    signal.signal(signal.SIGINT, terminar)
    preparar_carpetas()
    quitar_marca_parado()
    if os.name == "nt":   # que otras cuentas del PC no puedan cambiar OCTOPUS ni borrar las copias (lib/permisos.py)
        import permisos
        threading.Thread(target=permisos.proteger,
                         args=(permisos.rutas_servidor(BASE_DIR, DATA, [BOVEDA, boveda_actual()]), log),
                         daemon=True).start()
    import configuracion
    configuracion.preparar(HTPASSWD)
    actualizar_ip()
    cmds = comandos()
    if not desconectada():
        arrancar("almacen", cmds["almacen"])
        if not esperar_almacen():
            log("AVISO: el almacen de copias no responde")
        iniciar_repositorios()
    arrancar("panel", cmds["panel"])
    threading.Thread(target=mantenimiento_nocturno, daemon=True).start()
    cred = BASE_DIR / "data" / "CREDENCIALES_INICIALES.txt"
    if cred.is_file():
        log(f"Acceso inicial: ver {cred}" + ("" if os.environ.get("OCTOPUS_NATIVO")
                                               else " (docker exec octopus cat /data/panel/CREDENCIALES_INICIALES.txt)"))
        mostrar_acceso_en_registro(cred)
    espera: dict[str, float] = {}
    flag = DATA / "reiniciar_servicios"   # lo pone el panel tras renovar el certificado (boton Solucionar)
    mirar_ip = mirar_disco = time.time()
    while not _parar.wait(2):
        # el panel pide parar el almacén para pasar las copias a otro disco: enseguida, no a los 30 s
        if PARAR_ALMACEN.exists() and "almacen" in _procesos and _procesos["almacen"].poll() is None:
            log("Se para el almacén mientras se pasan las copias a otro disco")
            _procesos["almacen"].terminate()
            try:
                _procesos["almacen"].wait(20)
            except subprocess.TimeoutExpired:
                _procesos["almacen"].kill()
                _procesos["almacen"].wait(5)
        if time.time() - mirar_disco > 30:    # ¿se ha enchufado (o desenchufado) el disco de las copias?
            mirar_disco = time.time()
            try:
                boveda_actual()
                corre = "almacen" in _procesos and _procesos["almacen"].poll() is None
                if desconectada() and corre:
                    log("El disco de las copias ya no está: se para el almacén hasta que vuelva")
                    _procesos["almacen"].terminate()
                    try:
                        _procesos["almacen"].wait(20)
                    except subprocess.TimeoutExpired:      # colgado a mitad de escribir en el disco que se fue
                        _procesos["almacen"].kill()
                        _procesos["almacen"].wait(5)
                elif not desconectada() and "almacen" not in _procesos:
                    log("El disco de las copias está conectado: arranca el almacén")
                    if os.name == "nt":          # un disco nuevo (o recién enchufado) también, solo sistema y admins
                        import permisos
                        threading.Thread(target=permisos.proteger, args=([(boveda_actual(), False)], log),
                                         daemon=True).start()
                    arrancar("almacen", comandos()["almacen"])
                    if esperar_almacen():
                        iniciar_repositorios()
            except Exception as exc:
                log(f"No se pudo comprobar el disco de las copias: {exc}")
        if time.time() - mirar_ip > 300:      # cada 5 min: ¿le ha dado el router otra IP a este PC?
            mirar_ip = time.time()
            try:
                if ip_cambiada():
                    actualizar_ip()
                    flag.write_text("0", encoding="utf-8")   # panel y almacén, con el certificado nuevo
            except Exception as exc:
                log(f"No se pudo comprobar la IP: {exc}")
        try:
            if flag.exists() and time.time() >= float(flag.read_text(encoding="utf-8").strip() or 0):
                flag.unlink(missing_ok=True)
                log("Reiniciando el panel y el almacen (certificado nuevo u otro disco para las copias)")
                if os.name == "nt":              # el disco nuevo de las copias, cerrado como el resto
                    import permisos
                    threading.Thread(target=permisos.proteger, args=([(boveda_actual(), False)], log),
                                     daemon=True).start()
                for nombre in ("almacen", "panel"):
                    if nombre in _procesos and _procesos[nombre].poll() is None:
                        _procesos[nombre].terminate()
        except (OSError, ValueError):
            flag.unlink(missing_ok=True)
        for nombre, p in list(_procesos.items()):
            if nombre == "almacen" and p.poll() is not None and desconectada():
                _procesos.pop("almacen", None)      # sin disco no se reinicia: vuelve solo cuando se enchufe
                continue
            if p.poll() is not None:
                retraso = min(espera.get(nombre, 1) * 2, 60)
                espera[nombre] = retraso
                log(f"{nombre} se ha parado (codigo {p.returncode}); se reinicia en {retraso:.0f} s")
                time.sleep(retraso)
                arrancar(nombre, comandos()[nombre])   # se recalcula: puede haber cambiado el disco de las copias
            elif nombre in espera and time.time() - _inicios.get(nombre, 0) > 300:
                espera.pop(nombre, None)  # lleva 5 min estable: la proxima caida se reintenta rapido
    log("Parando OCTOPUS...")
    for p in _procesos.values():
        p.terminate()
    for p in _procesos.values():
        try:
            p.wait(20)
        except subprocess.TimeoutExpired:
            p.kill()
    log("OCTOPUS parado")
    return 0


if __name__ == "__main__":
    sys.exit(main())

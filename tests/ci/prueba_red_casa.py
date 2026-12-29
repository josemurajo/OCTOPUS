"""Prueba de los fallos «de red de casa» encontrados el 29/12/2026 (lo que en un laboratorio funciona y en casa no).

    python tests/ci/prueba_red_casa.py

  - el servidor cambia de IP (el router se la da sola): el agente lo encuentra por su certificado y se apunta la nueva;
    otro servidor de la red con otro certificado NO le vale;
  - el servidor se da cuenta de que tiene otra IP;
  - carpeta de red con usuario y contraseña (destinos de copia);
  - restauración limpia: lo que no estaba en la copia se aparta (no se borra) y AppData\\Local no se toca;
  - permisos de las carpetas del servidor en Windows (solo SYSTEM y Administradores).
"""
import datetime as dt
import json
import os
import platform
import socket
import ssl
import sys
import tempfile
import threading
from pathlib import Path

for _f in (sys.stdout, sys.stderr):      # consola de Windows en español sin UTF-8: que una tilde no pare la prueba
    try:
        _f.reconfigure(errors="replace")
    except (AttributeError, ValueError):
        pass
RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "agentes"))
sys.path.insert(0, str(RAIZ / "lib"))
FALLOS = []


def chk(c, n, x=""):
    print("PASS" if c else "FAIL", n, str(x)[:300])
    if not c:
        FALLOS.append(n)


def certificados(carpeta: Path, ip: str):
    """Una autoridad y un certificado de servidor firmado por ella (como hace el servidor OCTOPUS)."""
    import ipaddress
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    ahora = dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=5)
    kca = ec.generate_private_key(ec.SECP256R1())
    nca = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "CA prueba")])
    ca = (x509.CertificateBuilder().subject_name(nca).issuer_name(nca).public_key(kca.public_key())
          .serial_number(x509.random_serial_number()).not_valid_before(ahora).not_valid_after(ahora + dt.timedelta(days=2))
          .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
          .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=False, key_encipherment=False,
                                       data_encipherment=False, key_agreement=False, key_cert_sign=True, crl_sign=True,
                                       encipher_only=False, decipher_only=False), critical=True)
          .add_extension(x509.SubjectKeyIdentifier.from_public_key(kca.public_key()), critical=False)
          .sign(kca, hashes.SHA256()))
    k = ec.generate_private_key(ec.SECP256R1())
    crt = (x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "srv")]))
           .issuer_name(nca).public_key(k.public_key()).serial_number(x509.random_serial_number())
           .not_valid_before(ahora).not_valid_after(ahora + dt.timedelta(days=2))
           .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("10.9.9.9"))]), critical=False)
           .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(kca.public_key()), critical=False)
           .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
           .sign(kca, hashes.SHA256()))
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / "ca.pem").write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    (carpeta / "srv.pem").write_bytes(crt.public_bytes(serialization.Encoding.PEM) + k.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return (carpeta / "ca.pem").read_text(), carpeta / "srv.pem"


def servidor_tls(ip: str, puerto: int, pem: Path):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(str(pem))
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind((ip, puerto))
    s.listen(50)

    def bucle():
        while True:
            try:
                c, _ = s.accept()
            except OSError:
                return
            try:
                with ctx.wrap_socket(c, server_side=True) as t:
                    t.recv(1)
            except (OSError, ssl.SSLError):
                pass
    threading.Thread(target=bucle, daemon=True).start()
    return s


def agente_encuentra_servidor_movido():
    import zerotouch_agent as z
    tmp = Path(tempfile.mkdtemp())
    z.STATE_DIR = tmp / "estado"
    ca_bueno, pem_bueno = certificados(tmp / "bueno", "127.0.0.77")
    _ca_otro, pem_otro = certificados(tmp / "otro", "127.0.0.66")
    try:
        s1 = servidor_tls("127.0.0.77", 18443, pem_bueno)
        s2 = servidor_tls("127.0.0.66", 18443, pem_otro)
    except OSError as exc:
        print("SKIP agente: este sistema no tiene más direcciones 127.0.0.x", exc)
        return
    chk(z._es_nuestro_servidor("127.0.0.77", 18443, str(tmp / "bueno" / "ca.pem")),
        "reconoce a SU servidor por el certificado (aunque lleve otra IP)")
    chk(not z._es_nuestro_servidor("127.0.0.66", 18443, str(tmp / "bueno" / "ca.pem")),
        "otro aparato de la red con otro certificado NO le vale (nadie puede hacerse pasar por el servidor)")
    cfg_ruta = tmp / "config.json"
    datos = {"ip_cerebro": "127.0.0.5", "servidor": "127.0.0.5", "panel_url": "https://127.0.0.5:18443",
             "restic_repository": "rest:https://equipo:clave@127.0.0.5:8000/octopus-backups", "ca_pem": ca_bueno,
             "agent_token": "x", "otra": "127.0.0.55"}
    cfg_ruta.write_text(json.dumps(datos), encoding="utf-8")
    cfg = dict(datos, _config_path=str(cfg_ruta))
    nueva = z.buscar_servidor_movido(cfg)
    chk(nueva == "127.0.0.77", "el servidor cambió de IP: el agente lo encuentra solo en la red", nueva)
    d = json.loads(cfg_ruta.read_text(encoding="utf-8"))
    chk(d["ip_cerebro"] == "127.0.0.77" and d["panel_url"] == "https://127.0.0.77:18443"
        and d["restic_repository"] == "rest:https://equipo:clave@127.0.0.77:8000/octopus-backups"
        and d["otra"] == "127.0.0.55", "y apunta la IP nueva en su configuración (solo donde estaba la vieja)", d)
    s1.close()
    s2.close()
    chk(z.buscar_servidor_movido(dict(cfg, ip_cerebro="servidor.casa")) is None, "con un nombre no busca (ya hay DNS)")


def servidor_ve_su_ip_nueva():
    import servidor as sv
    os.environ.update(OCTOPUS_NATIVO="1", OCTOPUS_IP="192.168.1.34")
    os.environ.pop("OCTOPUS_PUBLIC_HOST", None)
    sv.ips_de_este_equipo = lambda: ({"192.168.1.50", "100.104.71.50"}, "192.168.1.50")
    chk(sv.ip_cambiada() == "192.168.1.50", "el servidor se da cuenta de que el router le ha dado otra IP")
    sv.ips_de_este_equipo = lambda: ({"192.168.1.34", "192.168.1.50"}, "192.168.1.50")
    chk(sv.ip_cambiada() is None, "si la IP de siempre sigue siendo suya, no cambia nada")
    os.environ["OCTOPUS_IP"] = "127.0.0.1"
    chk(sv.ip_cambiada() is None, "con 127.0.0.1 (pruebas) no toca nada")
    os.environ["OCTOPUS_NATIVO"] = "0"
    os.environ["OCTOPUS_IP"] = "192.168.1.34"
    chk(sv.ip_cambiada() is None, "en Docker no se toca (la IP la decide el anfitrión)")


def destinos_con_usuario():
    os.environ.setdefault("OCTOPUS_DATA", tempfile.mkdtemp())
    import destinos
    import dosfa
    db = os.path.join(tempfile.mkdtemp(), "x.db")
    dosfa.cifrar(db, "x")
    notas, err = destinos.guardar(db, {}, {"tipo": "carpeta", "ruta": "\\\\NAS\\copias", "red_usuario": "NAS\\ana",
                                           "red_clave": "Clave-1"})
    chk(err is None and "Clave-1" not in json.dumps(notas), "carpeta de red: guarda usuario y contraseña (cifrada)", err)
    a = destinos.para_agente(db, notas)
    chk(a.get("red") == {"usuario": "NAS\\ana", "clave": "Clave-1"}, "y se los pasa al agente", a.get("red"))
    notas2, _ = destinos.guardar(db, notas, {"tipo": "carpeta", "ruta": "\\\\NAS\\copias", "red_usuario": "NAS\\ana",
                                             "red_clave": ""})
    chk(destinos.para_agente(db, notas2).get("red", {}).get("clave") == "Clave-1",
        "guardar sin volver a escribir la contraseña no la borra")
    chk(destinos.leer(notas2).get("red_usuario") == "NAS\\ana", "el panel enseña el usuario (no la contraseña)")
    import zerotouch_agent as z
    llamadas = []
    z.run_cmd = lambda cmd, **k: llamadas.append(cmd) or __import__("subprocess").CompletedProcess(cmd, 0, "", "")
    z.conectar_red("\\\\NAS\\copias\\sub", {"usuario": "NAS\\ana", "clave": "Clave-1"})
    if platform.system() == "Windows":
        chk(any(c[:3] == ["net", "use", "\\\\NAS\\copias"] and "/user:NAS\\ana" in c for c in llamadas),
            "Windows: el agente entra en la carpeta con su usuario antes de copiar", llamadas)
    else:
        chk(not llamadas, "fuera de Windows no hace nada (allí la carpeta se monta en el sistema)")


def restauracion_limpia_no_borra():
    import zerotouch_agent as z
    import subprocess
    tmp = Path(tempfile.mkdtemp())
    base = tmp / "usuarios"
    (base / "ana" / "Documentos").mkdir(parents=True)
    (base / "ana" / "cache").mkdir()
    (base / "ana" / "Documentos" / "carta.txt").write_text("CIFRADO POR EL VIRUS")
    (base / "ana" / "Documentos" / "LEEME_RESCATE.txt").write_text("paga")
    (base / "ana" / "cache" / "perfil_navegador.db").write_text("no se copia nunca")
    z.STATE_DIR = tmp / "estado"
    z.SYSTEM = platform.system().lower()
    z.backup_paths = lambda cfg, extra=None: [str(base)]
    z.opciones_backup = lambda cfg: ["--exclude", str(base / "*" / "cache")]
    z.restic_env = lambda cfg, central=False: {}
    z.aceptar_senuelos_actuales = lambda: None
    z.devolver_dueno = lambda ruta: None      # (en un PC de verdad la carpeta temporal está en C:\Users: icacls)

    def restore_falso(cmd, env=None, timeout=3600):
        destino = Path(cmd[cmd.index("--target") + 1])
        dentro = destino / z.snapshot_path(str(base)).lstrip("/") / "ana" / "Documentos"
        dentro.mkdir(parents=True)
        (dentro / "carta.txt").write_text("la carta de verdad")
        return subprocess.CompletedProcess(cmd, 0, "", "")
    z.run_cmd = restore_falso
    r = z.restaurar_limpio({}, "abc123")
    chk(r["status"] == "success", "restauración limpia: termina bien", r)
    chk((base / "ana" / "Documentos" / "carta.txt").read_text() == "la carta de verdad", "devuelve el archivo bueno")
    chk(not (base / "ana" / "Documentos" / "LEEME_RESCATE.txt").exists(), "quita lo que no estaba en la copia")
    apartado = list(Path(r["cuarentena"]).rglob("LEEME_RESCATE.txt"))
    chk(len(apartado) == 1, "pero NO lo borra: queda apartado en la cuarentena", r["cuarentena"])
    chk((base / "ana" / "cache" / "perfil_navegador.db").exists(),
        "y lo que nunca se copia (cachés, AppData\\Local) no se toca (antes se borraba todo)")
    z.SYSTEM = "windows"
    pats = ["C:\\Users\\*\\AppData\\Local", "*.tmp"]
    chk(z._excluida("C:\\Users\\Ana\\AppData\\Local\\Google\\Chrome\\x", pats)
        and z._excluida("C:\\Users\\Ana\\Desktop\\a.TMP", pats)
        and not z._excluida("C:\\Users\\Ana\\Desktop\\carta.docx", pats), "Windows: reconoce lo que no se copia")
    z.SYSTEM = platform.system().lower()


def permisos_servidor():
    import permisos
    R = lambda sid, d=0x1F01FF: {"sid": sid, "derechos": d, "tipo": "Allow"}
    bien = [R("S-1-5-18"), R("S-1-5-32-544")]
    chk(permisos.hace_falta({"protegida": False, "reglas": bien}), "carpeta que hereda permisos de arriba: hay que cerrarla")
    chk(permisos.hace_falta({"protegida": True, "reglas": bien + [R("S-1-5-11", 0x1301BF)]}),
        "«Usuarios autentificados» pueden modificar: hay que cerrarla (podían borrar las copias)")
    chk(not permisos.hace_falta({"protegida": True, "reglas": bien}), "solo SYSTEM y Administradores: está bien")
    chk(not permisos.hace_falta({"protegida": True, "reglas": bien + [R("S-1-5-32-545", 0x1200A9)]}, lectura=True),
        "programa y registros: que los usuarios los LEAN está bien")
    chk(permisos.hace_falta({"protegida": True, "reglas": bien + [R("S-1-5-32-545", 0x1200A9)]}, lectura=False),
        "datos y copias: ni leerlos")
    chk(permisos.hace_falta({"protegida": True, "reglas": bien + [R("S-1-5-32-545", 0x1301BF)]}, lectura=True),
        "programa: que los usuarios lo MODIFIQUEN no")
    rs = permisos.rutas_servidor(Path("/o"), Path("/o/datos"), [Path("/o/boveda")])
    chk(rs[0] == (Path("/o"), False) and (Path("/o/datos"), False) in rs and (Path("/o/boveda"), False) in rs
        and (Path("/o/datos/logs"), True) in rs, "qué carpetas se cierran y cómo", rs)
    if os.name != "nt":
        chk(permisos.proteger([(tempfile.mkdtemp(), False)]) == [], "fuera de Windows no toca nada")
        return
    d = Path(tempfile.mkdtemp())
    estado = permisos.leer(d)
    chk(estado is not None and estado["reglas"], "Windows: lee los permisos de verdad", estado)
    if permisos.soy_admin():
        (d / "datos" / "logs").mkdir(parents=True)
        (d / ".env").write_text("RESTIC_PASSWORD=x")
        hechas = permisos.proteger(permisos.rutas_servidor(d, d / "datos", []), print)
        chk(str(d.resolve()) in hechas and not permisos.hace_falta(permisos.leer(d), False)
            and not permisos.hace_falta(permisos.leer(d / "datos" / "logs"), True), "Windows: las cierra de verdad", hechas)
        reglas_env = permisos.leer(d / ".env") or {"reglas": []}
        chk(not any(r["sid"] == "S-1-5-32-545" for r in reglas_env["reglas"]),
            "el .env con las contraseñas no lo puede leer un usuario normal", reglas_env)
        chk(permisos.proteger(permisos.rutas_servidor(d, d / "datos", []), print) == [],
            "la segunda vez ya no hace falta (no repite el trabajo)")


def carpeta_imagenes_en_servidor():
    """Windows y administrador (las pruebas de GitHub): el botón «Guardarla en el servidor OCTOPUS» de verdad."""
    import carpeta_imagenes as ci
    import permisos
    if os.name != "nt" or not permisos.soy_admin():
        chk(not ci.disponible()[0] or os.name == "nt", "fuera de Windows no se ofrece", ci.disponible())
        return
    import subprocess
    base = Path(tempfile.mkdtemp())
    r = ci.preparar(base, "127.0.0.1")
    try:
        chk(r.get("ok") and r["destino"] == "\\\\127.0.0.1\\OCTOPUS_imagenes" and len(r["clave"]) >= 28,
            "prepara la carpeta compartida, su usuario y una contraseña larga", {k: v for k, v in r.items() if k != "clave"})
        chk(ci.estado(base).get("lista"), "y el panel la ve preparada")
        import octopus_imagen as oi
        fallo = oi.conectar(r["destino"], r["usuario"], r["clave"])
        chk(fallo == "", "el agente entra en la carpeta con ese usuario y contraseña", fallo)
        prueba = Path(r["destino"]) / "prueba.txt"
        try:
            prueba.write_text("imagen")
            escrito = (ci.carpeta(base) / "prueba.txt").read_text() == "imagen"
        except OSError as exc:
            escrito = exc
        chk(escrito is True, "y puede escribir en ella (allí irá la imagen)", escrito)
        oi.desconectar(r["destino"], r["usuario"])
        mal = oi.conectar(r["destino"], r["usuario"], "contraseña-mala")
        chk(mal and "contraseña-mala" not in mal, "con la contraseña mal, lo dice claro (y sin enseñarla)", mal)
        r2 = ci.preparar(base, "127.0.0.1")
        chk(r2.get("ok") and r2["clave"] != r["clave"], "se puede volver a preparar (contraseña nueva)")
        e = subprocess.run(["powershell", "-NoProfile", "-Command",
                            f"(Get-LocalUser {ci.USUARIO}).PasswordExpires -eq $null"], capture_output=True, text=True)
        chk("True" in e.stdout, "su contraseña no caduca (si no, a los 42 días dejarían de hacerse)", e.stdout)
    finally:
        subprocess.run(["net", "use", "\\\\127.0.0.1\\OCTOPUS_imagenes", "/delete", "/y"], capture_output=True)
        subprocess.run(["net", "share", ci.RECURSO, "/delete", "/y"], capture_output=True)
        subprocess.run(["net", "user", ci.USUARIO, "/delete"], capture_output=True)
        subprocess.run(["powershell", "-NoProfile", "-Command",
                        f"Remove-NetFirewallRule -DisplayName '{ci.REGLA}' -EA SilentlyContinue"], capture_output=True)


def revision_antigravity():
    """Arreglos de la revisión de Antigravity (29/12/2026) que se pueden probar sin equipos."""
    # un aviso resuelto vuelve a avisar si se repite
    import autoarreglo as aa
    aa.ESTADO_FILE = Path(tempfile.mkdtemp()) / "autoarreglos.json"
    chk(aa.hay_que_avisar("disco:x", "OCT-DISCO-01", ahora=1e10), "un aviso nuevo se manda")
    aa.apuntar_avisado("disco:x")
    chk(not aa.hay_que_avisar("disco:x", "OCT-DISCO-01", ahora=1e10), "y no se repite mientras sigue igual")
    aa.limpiar_viejos(set())                     # se ha arreglado
    chk(aa.hay_que_avisar("disco:x", "OCT-DISCO-01", ahora=2e10),
        "si se arregla y vuelve a pasar, AVISA OTRA VEZ (antes no avisaba nunca más)")
    # lo que manda un equipo no puede llevar código para la página
    import monitor
    d = monitor.limpio({"bateria": {"salud": "<img src=x onerror=alert(1)>"}, "n": 5, "l": ["a\"b", 3]})
    chk("<" not in json.dumps(d) and d["n"] == 5 and d["l"] == ["ab", 3], "monitorización: fuera < > \" ' de lo que manda el equipo", d)
    chk(json.loads(monitor._json_con_tope({"procesos": ["x" * 1000] * 1000, "cpu": 5}, 20000)).get("cpu") == 5,
        "si no cabe, se quitan las listas largas y el JSON sigue siendo válido (antes se cortaba a mitad)")
    # otro pendrive con la misma letra no es «el disco de las copias»
    import servidor as sv
    tmp = Path(tempfile.mkdtemp())
    otro = tmp / "OCTOPUS-copias"
    otro.mkdir()
    chk(not sv._es_nuestra(otro), "una carpeta vacía (otro disco) no se toma por el almacén")
    (otro / "octopus-backups" / "keys").mkdir(parents=True)
    (otro / "octopus-backups" / "config").write_text("x")
    chk(sv._es_nuestra(otro) and (otro / sv.MARCA_BOVEDA).is_file(), "con copias dentro sí, y se le pone la marca")
    sv.DATA = tmp / "datos"
    sv.DATA.mkdir()
    sv.RUTA_ELEGIDA, sv.DESCONECTADA = sv.DATA / "boveda_ruta.txt", sv.DATA / "boveda_desconectada"
    sv.PARAR_ALMACEN = sv.DATA / "almacen_parado"
    sv.PARAR_ALMACEN.write_text("1")
    chk(sv.desconectada() and sv.quitar_marca_parado() and not sv.desconectada(),
        "tras un apagón a mitad de pasar las copias, el almacén vuelve a arrancar (la marca vieja se quita)")
    vacio = tmp / "pendrive" / "OCTOPUS-copias"
    vacio.mkdir(parents=True)
    sv.RUTA_ELEGIDA.write_text(str(vacio))
    sv.boveda_actual()
    chk(sv.desconectada(), "elegido un disco que no es el de las copias: se avisa «conecta tu disco» y no se usa")
    sv.RUTA_ELEGIDA.write_text(str(otro))
    sv.boveda_actual()
    chk(not sv.desconectada(), "con el disco bueno, todo normal")
    # limpieza nocturna: las reglas normales no tocan las copias especiales
    import mantenimiento as m
    salida = json.dumps([{"remove": [{"id": "a1", "tags": ["octopus-agent"]}, {"id": "b2", "tags": ["octopus-agent", "bd"]},
                                     {"id": "c3", "tags": ["servidor"]}]}])
    grupos = m._json_forget("aviso: algo\n" + salida)
    quitar = [x["id"] for g in grupos for x in g["remove"] if not set(x.get("tags") or []) & m.TAGS_ESPECIALES]
    chk(quitar == ["a1"], "la limpieza normal no borra copias de bases de datos ni del servidor (y lee bien el JSON)", quitar)
    # copias de BD/VM cortadas a medias: el servidor las apunta y no las cuenta
    import agentes as ag
    os.environ["OCTOPUS_DATA"] = tempfile.mkdtemp()
    ag.apuntar_incompletas("PC-1", ["abcdef0123456789", "no-vale; rm"])
    chk(ag.incompletas() == {"abcdef0123456789"}, "apunta las copias a medias que avisa el equipo (y nada raro)")
    chk(ag._es_incompleta({"id": "abcdef01"}, ag.incompletas()) and not ag._es_incompleta({"id": "12345678"}, ag.incompletas()),
        "y las reconoce para no contarlas ni ofrecerlas")
    # la autocopia del servidor guarda la clave de cifrado de los secretos
    texto = (RAIZ / "lib" / "mantenimiento.py").read_text(encoding="utf-8")
    chk('"dosfa.key"' in texto and "mkdtemp(prefix=\"octopus_autocopia_\")" not in texto,
        "la copia del servidor guarda dosfa.key y va siempre a la misma carpeta")


def sin_utf8_en_windows():
    """Windows en español sin PYTHONUTF8: con nombres como «MARÍA» o «ÁLBUM» la copia no debe quedarse colgada."""
    import subprocess
    tmp = Path(tempfile.mkdtemp())
    (tmp / "restic_falso.py").write_bytes("import sys\nsys.stdout.buffer.write('MARÍA ÁLBUM ÍNDICE\\n'.encode('utf-8'))\n"
                                         .encode("utf-8"))
    (tmp / "prueba.py").write_bytes((
        "import sys\n"
        f"sys.path.insert(0, {str(RAIZ / 'agentes')!r})\n"
        "import octopus_discreto as d\n"
        f"r = d.ejecutar([sys.executable, {str(tmp / 'restic_falso.py')!r}], timeout=60)\n"
        "ok = 'MARÍA ÁLBUM ÍNDICE' in (r.stdout or '')\n"
        "sys.stdout.buffer.write(('OK' if ok else 'MAL ' + repr(r.stdout) + repr(r.stderr)).encode('utf-8'))\n"
    ).encode("utf-8"))
    codigo = None
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONUTF8", "PYTHONIOENCODING")}
    env["PYTHONUTF8"] = "0"
    r = subprocess.run([sys.executable, str(tmp / "prueba.py")], capture_output=True, env=env, timeout=120)
    salida = r.stdout.decode("utf-8", "replace")
    chk(salida.startswith("OK"), "sin UTF-8 (Windows en español), los nombres con Á, Í se leen bien y no se cuelga",
        salida + r.stderr.decode("utf-8", "replace")[-300:])


if __name__ == "__main__":
    for f in (revision_antigravity, sin_utf8_en_windows, agente_encuentra_servidor_movido, servidor_ve_su_ip_nueva, destinos_con_usuario,
              restauracion_limpia_no_borra, permisos_servidor, carpeta_imagenes_en_servidor):
        print("==", f.__name__)
        try:
            f()
        except Exception as exc:
            import traceback
            traceback.print_exc()
            chk(False, f"{f.__name__} no debe fallar", exc)
    print("FALLOS:", FALLOS or "ninguno")
    sys.exit(1 if FALLOS else 0)

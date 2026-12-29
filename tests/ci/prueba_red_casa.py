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
    chk(rs[0] == (Path("/o"), True) and (Path("/o/datos"), False) in rs and (Path("/o/boveda"), False) in rs
        and (Path("/o/datos/logs"), True) in rs, "qué carpetas se cierran y cómo", rs)
    if os.name != "nt":
        chk(permisos.proteger([(tempfile.mkdtemp(), False)]) == [], "fuera de Windows no toca nada")
        return
    d = Path(tempfile.mkdtemp())
    estado = permisos.leer(d)
    chk(estado is not None and estado["reglas"], "Windows: lee los permisos de verdad", estado)
    if permisos.soy_admin():
        (d / "datos").mkdir()
        hechas = permisos.proteger([(d, True), (d / "datos", False)], print)
        chk(len(hechas) == 2 and not permisos.hace_falta(permisos.leer(d), True)
            and not permisos.hace_falta(permisos.leer(d / "datos"), False), "Windows: las cierra de verdad", hechas)
        chk(permisos.proteger([(d, True), (d / "datos", False)], print) == [],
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


if __name__ == "__main__":
    for f in (agente_encuentra_servidor_movido, servidor_ve_su_ip_nueva, destinos_con_usuario,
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

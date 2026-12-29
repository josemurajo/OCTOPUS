#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 José Murillo Rajo · OCTOPUS Zero-Touch (ver LICENSE y NOTICE)
"""
OCTOPUS - Lista de todas las funciones que se pueden encender, apagar y ajustar (Ajustes -> Funciones).

Un solo sitio para todo lo configurable:
  - nivel "basico": lo que entiende cualquiera (se ve siempre).
  - nivel "experto": numeros finos y opciones avanzadas (solo se ven si el usuario elige «Modo experto»).
  - en_pruebas=True: esta hecha pero apagada hasta que termine la bateria de pruebas. Solo se puede encender en
    modo experto y avisando. Cuando la funcion pase las pruebas, se cambia a False aqui y ya esta.

Uso desde el codigo:   funciones.activa("bloqueo_atacantes")   funciones.opcion("bloqueo_atacantes", "intentos")
"""
from __future__ import annotations

import ipaddress
import platform
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

GRUPOS = [
    ("copias", "Copias", "Cómo y cuándo se hacen las copias y qué hace OCTOPUS solo."),
    ("ataques", "Ataques (ransomware)", "Qué hace OCTOPUS cuando detecta que están cifrando archivos."),
    ("acceso", "Seguridad del panel", "Quién puede entrar al panel y desde dónde."),
    ("identidad", "Usuarios de la empresa", "Entrar al panel con los usuarios que ya tiene la empresa."),
    ("equipos", "Equipos", "Dar de alta, instalar y levantar equipos."),
]


def _servidor_mac() -> tuple[bool, str]:
    if platform.system() == "Darwin":
        return False, "El servidor está en un Mac: macOS no deja servir arranque por red (PXE). Hace falta un servidor Linux."
    return True, ""


def _servidor_windows() -> tuple[bool, str]:
    if platform.system() == "Windows":
        return False, ("El servidor está en Windows: el arranque por red de OCTOPUS necesita un servidor Linux "
                       "(Windows ya tiene su propio WDS para eso).")
    return True, ""


def _tunel_disponible() -> tuple[bool, str]:
    if platform.system() in ("Darwin", "Windows"):
        return False, ("El túnel con la nube lo activa el temporizador de un servidor Linux. En un servidor Mac o "
                       "Windows, usa la app de WireGuard a mano con el archivo que da el panel.")
    return True, ""


def _pxe_disponible() -> tuple[bool, str]:
    for f in (_servidor_mac, _servidor_windows):
        ok, motivo = f()
        if not ok:
            return ok, motivo
    return True, ""


# Cada opcion: (clave, nombre, tipo, defecto, nivel, ayuda, extra). tipo: bool | int | texto | redes | eleccion
FUNCIONES: list[dict] = [
    # ------------------------------------------------------------------------------------------- copias
    {"clave": "autoarreglo", "grupo": "copias", "nivel": "basico", "defecto": True,
     "nombre": "Arreglar solo lo que no tiene riesgo",
     "explica": "Repetir copias que fallaron, quitar bloqueos del almacén, renovar el certificado... Lo que podría "
                "borrar datos siempre pide permiso con un botón."},
    {"clave": "actualizar_solo", "grupo": "copias", "nivel": "basico", "defecto": True,
     "nombre": "Actualizar OCTOPUS solo (de madrugada)",
     "explica": "Instala solo las versiones nuevas firmadas, por la noche. Apágalo si no quieres que se actualice solo."},
    {"clave": "discreto", "grupo": "copias", "nivel": "basico", "defecto": True,
     "nombre": "Que la copia no se note (modo discreto)",
     "explica": "La persona que usa el equipo es lo primero. Si está jugando, editando vídeo o usando el equipo a fondo, "
                "la copia se pone sola en «no molestar» y va muy despacio; cuando lo deja, vuelve a toda velocidad. "
                "Sin ventanas, sin avisos y sin reiniciar nunca nada.",
     "opciones": [("bateria", "Cuidar la batería de los portátiles", "eleccion", "si", "basico",
                   "Sin enchufar, la copia va despacio; con poca batería, casi parada.",
                   {"valores": [("si", "Sí"), ("no", "No")]})]},
    {"clave": "destinos", "grupo": "copias", "nivel": "experto", "defecto": False,
     "nombre": "Destinos de copia (copiar directo a otro sitio)",
     "explica": "Que un equipo copie DIRECTAMENTE a otro sitio (otro disco, una carpeta de red, un NAS o un S3) en lugar "
                "de al servidor OCTOPUS, o además. Para servidores enormes o sucursales con su NAS: los datos no pasan "
                "por OCTOPUS, que solo manda, vigila y avisa. Se elige en la ficha de cada equipo."},
    {"clave": "tunel_nube", "grupo": "equipos", "nivel": "experto", "defecto": False, "en_pruebas": True,
     "nombre": "Equipos en la nube (túnel WireGuard)",
     "explica": "Para proteger máquinas en la nube (AWS, Azure, Hetzner, Oracle...) desde el servidor de la oficina. En "
                "«Instalar en el equipo» eliges cómo se unen: la oficina abre una puerta (UDP 51820 en su router) o la "
                "abre la máquina de la nube (y no tocas el router). El instalador lleva su túnel cifrado (WireGuard, "
                "gratis) y el servidor lo activa solo en unos minutos. El panel nunca toca la red del servidor: lo "
                "hace su temporizador, como las actualizaciones.", "disponible": _tunel_disponible},
    {"clave": "otra_nube", "grupo": "equipos", "nivel": "experto", "defecto": False, "en_pruebas": True,
     "nombre": "Levantar un equipo en otra nube o VPS",
     "explica": "Si una máquina de la nube se pierde (te cierran la cuenta, el proveedor cae, se rompe), la levantas en "
                "otro proveedor desde su copia: creas una máquina nueva con el mismo sistema, OCTOPUS la da de alta "
                "(con su túnel, si lo usas) y le trae los datos de la vieja. Paso a paso en la ficha del equipo."},
    {"clave": "donde_y_coste", "grupo": "copias", "nivel": "basico", "defecto": True, "en_pruebas": True,
     "nombre": "Dónde están tus copias, cuánto cuesta y cuánto tarda recuperarlas",
     "explica": "En la ficha de cada equipo y en Inicio: en qué país están sus copias (y si es dentro de la UE, por el "
                "RGPD), cuánto te cobraría tu nube por sacar los datos si un día tienes que recuperarlo todo (muchas "
                "cobran por sacar mucho de golpe), y cuánto tardaría recuperar el equipo entero, medido en la prueba "
                "de recuperación de cada semana. Solo mira la dirección del almacén: no se conecta a nada."},
    {"clave": "icono_usuario", "grupo": "equipos", "nivel": "basico", "defecto": False,
     "nombre": "Icono «OCTOPUS te protege» junto al reloj (Windows)",
     "explica": "Un pulpo pequeño junto al reloj de los Windows protegidos: verde si todo va bien, y al pasar el ratón "
                "dice cuándo fue la última copia. Solo avisa si algo va mal (como mucho una vez cada 12 horas). Se "
                "pone al instalar el agente; en los equipos ya instalados, al reinstalarlo. En modo casa viene encendido."},
    {"clave": "informe_mensual", "grupo": "copias", "nivel": "basico", "defecto": True,
     "nombre": "Informe mensual por correo",
     "explica": "El día 1 de cada mes llega un resumen de cómo han ido las copias."},
    {"clave": "senuelos", "grupo": "copias", "nivel": "basico", "defecto": True,
     "nombre": "Archivos trampa (señuelos)",
     "explica": "Un archivo oculto en cada carpeta protegida: si alguien lo cifra o lo borra, es un ataque seguro."},
    {"clave": "periodo_prueba", "grupo": "copias", "nivel": "basico", "defecto": True,
     "nombre": "Periodo de aprendizaje en equipos nuevos",
     "explica": "Los primeros días de un equipo nuevo, si la detección ve algo raro solo avisa en amarillo (no aísla), "
                "mientras aprende lo que es normal en ese equipo. Los archivos trampa siguen actuando siempre.",
     "opciones": [("dias", "Días de aprendizaje", "int", 7, "experto", "", {"min": 1, "max": 60})]},
    {"clave": "copias_bd", "grupo": "copias", "nivel": "basico", "defecto": True,
     "nombre": "Copias de bases de datos",
     "explica": "En los equipos con SQL Server, MySQL/MariaDB o PostgreSQL (programas de contabilidad, ERP, tiendas "
                "online...) copia cada base de datos con su propio motor, así la copia siempre sirve. Cada día, cada 4 "
                "horas o cada hora; se recupera como una base de datos nueva, sin tocar la original. Se activa equipo por "
                "equipo (ficha del equipo → Bases de datos)."},
    {"clave": "copia_nube", "grupo": "copias", "nivel": "basico", "defecto": False, "en_pruebas": True,
     "nombre": "Copia de Microsoft 365 y Google",
     "explica": "Copia el correo y los archivos de Microsoft 365 (Exchange y OneDrive) y de Google Workspace (Gmail y "
                "Drive) al almacén del servidor. Se conecta una vez con un asistente (Ajustes → Copia de la nube). "
                "Mucha gente cree que Microsoft y Google ya guardan copia, y no es así."},
    {"clave": "copias_vm", "grupo": "copias", "nivel": "basico", "defecto": False, "en_pruebas": True,
     "nombre": "Copias de máquinas virtuales",
     "explica": "En los equipos con máquinas virtuales (Hyper-V, KVM/libvirt, Proxmox o VirtualBox) copia cada máquina "
                "ENTERA para poder levantarla otra vez. Cada copia es completa, pero solo ocupa lo que ha cambiado. Se "
                "activa equipo por equipo (ficha del equipo → Máquinas virtuales). En Mac, solo VirtualBox."},

    # ------------------------------------------------------------------------------------------- ataques
    {"clave": "incident_auto_response", "grupo": "ataques", "nivel": "basico", "defecto": True,
     "nombre": "Responder solo a un ataque",
     "explica": "Aislar el equipo, guardar las pruebas, preparar la recuperación y avisar, sin esperar a nadie."},
    {"clave": "incident_keep_isolated", "grupo": "ataques", "nivel": "experto", "defecto": True,
     "nombre": "Mantener aislado hasta que se revise",
     "explica": "El equipo atacado sigue aislado de la red hasta que alguien lo libere desde el panel."},
    {"clave": "sandbox_terminal", "grupo": "ataques", "nivel": "experto", "defecto": True,
     "nombre": "Consola en la sala de análisis",
     "explica": "Permite a los administradores ejecutar comandos en la sala de análisis de un incidente."},

    # ------------------------------------------------------------------------------------------- acceso
    {"clave": "dosfa", "grupo": "acceso", "nivel": "basico", "defecto": True,
     "nombre": "Doble autenticación con el móvil",
     "explica": "Además de la contraseña, un código de 6 cifras de una app del móvil (Google o Microsoft Authenticator). "
                "Aunque alguien sepa la contraseña, sin tu móvil no entra. Cada navegador se puede recordar 30 días. "
                "Si la apagas, deja de ser obligatoria, pero quien ya la tenga activada la sigue usando "
                "(cada uno la puede quitar en «Tu cuenta → Doble autenticación»).",
     "opciones": [("quien", "Quién la tiene que usar", "eleccion", "admins", "basico", "",
                   {"valores": [("admins", "Los administradores (recomendado)"), ("todos", "Todos los usuarios"),
                                ("opcional", "Nadie obligado: cada uno decide")]})]},
    {"clave": "aviso_acceso_nuevo", "grupo": "acceso", "nivel": "basico", "defecto": True,
     "nombre": "Avisar si alguien entra desde un sitio nuevo",
     "explica": "Si alguien entra al panel desde un navegador o una dirección que no se había usado antes, llega un aviso "
                "(correo y Telegram) para que sepas si has sido tú."},
    {"clave": "bloqueo_atacantes", "grupo": "acceso", "nivel": "basico", "defecto": True,
     "nombre": "Bloquear a quien prueba contraseñas",
     "explica": "Una dirección que falla muchas veces la contraseña (o prueba páginas que no existen) se bloquea un rato. "
                "Las direcciones de confianza nunca se bloquean.",
     "opciones": [("intentos", "Fallos antes de bloquear", "int", 10, "experto", "", {"min": 3, "max": 100}),
                  ("minutos", "Minutos de bloqueo", "int", 30, "experto", "", {"min": 1, "max": 1440}),
                  ("confianza", "Direcciones de confianza (nunca se bloquean)", "redes", "", "experto",
                   "Por ejemplo 192.168.1.0/24, 10.0.0.5", {})]},
    {"clave": "panel_solo_redes", "grupo": "acceso", "nivel": "experto", "defecto": False,
     "nombre": "Panel solo desde la red de la oficina (o VPN)",
     "explica": "Desde cualquier otra dirección el panel no responde. Los equipos siguen haciendo sus copias igual. "
                "La red desde la que estás ahora se añade sola, para que no te quedes fuera.",
     "opciones": [("redes", "Redes permitidas", "redes", "", "experto", "Por ejemplo 192.168.1.0/24, 10.8.0.0/24", {})]},
    {"clave": "doble_aprobacion", "grupo": "acceso", "nivel": "experto", "defecto": False,
     "nombre": "Doble aprobación para lo peligroso",
     "explica": "Borrar un equipo, cambiar cuánto tiempo se guardan las copias o apagar los avisos necesita que lo "
                "apruebe otro administrador. Necesita al menos dos administradores.",
     "opciones": [("horas", "Horas para aprobar antes de caducar", "int", 24, "experto", "", {"min": 1, "max": 168})]},

    # ------------------------------------------------------------------------------------------- identidad
    {"clave": "ldap", "grupo": "identidad", "nivel": "experto", "defecto": False,
     "nombre": "Active Directory / LDAP",
     "explica": "Entrar con el usuario y la contraseña del dominio de Windows. El usuario local de OCTOPUS sigue "
                "funcionando siempre como entrada de emergencia.",
     "opciones": [("servidor", "Servidor (ldaps://dc1.empresa.local)", "texto", "", "experto", "", {}),
                  ("base", "Base de búsqueda (DC=empresa,DC=local)", "texto", "", "experto", "", {}),
                  ("usuario_lectura", "Usuario de lectura (opcional)", "texto", "", "experto",
                   "Si se deja vacío, se busca con el propio usuario que entra", {}),
                  ("password_lectura", "Contraseña del usuario de lectura", "secreto", "", "experto", "", {}),
                  ("grupo_admin", "Grupo de administradores", "texto", "OCTOPUS-Admin", "experto", "", {}),
                  ("grupo_recuperar", "Grupo que solo recupera archivos", "texto", "OCTOPUS-Recuperar", "experto", "", {}),
                  ("grupo_lectura", "Grupo de solo lectura", "texto", "OCTOPUS-Lectura", "experto", "", {})]},
    {"clave": "oidc", "grupo": "identidad", "nivel": "experto", "defecto": False,
     "nombre": "Entrar con Microsoft 365, Google, Authentik o Keycloak (OIDC)",
     "explica": "Botón «Entrar con...» en la pantalla de acceso. El usuario local sigue funcionando siempre.",
     "opciones": [("nombre_boton", "Texto del botón", "texto", "Entrar con la cuenta de la empresa", "experto", "", {}),
                  ("emisor", "Dirección del proveedor (issuer)", "texto", "", "experto",
                   "Ej.: https://login.microsoftonline.com/<tenant>/v2.0", {}),
                  ("cliente", "ID de cliente", "texto", "", "experto", "", {}),
                  ("secreto", "Secreto de cliente", "secreto", "", "experto", "", {}),
                  ("campo_grupos", "Campo con los grupos", "texto", "groups", "experto", "", {}),
                  ("grupo_admin", "Grupo de administradores", "texto", "OCTOPUS-Admin", "experto", "", {}),
                  ("grupo_recuperar", "Grupo que solo recupera archivos", "texto", "OCTOPUS-Recuperar", "experto", "", {}),
                  ("grupo_lectura", "Grupo de solo lectura", "texto", "OCTOPUS-Lectura", "experto", "", {})]},
    {"clave": "radius", "grupo": "identidad", "nivel": "experto", "defecto": False,
     "nombre": "RADIUS (FreeRADIUS, NPS de Windows...)",
     "explica": "Comprobar usuario y contraseña contra un servidor RADIUS. El usuario local sigue funcionando siempre.",
     "opciones": [("servidor", "Servidor RADIUS (IP o nombre)", "texto", "", "experto", "", {}),
                  ("puerto", "Puerto", "int", 1812, "experto", "", {"min": 1, "max": 65535}),
                  ("secreto", "Secreto compartido", "secreto", "", "experto", "", {}),
                  ("rol", "Papel de quien entra por RADIUS", "eleccion", "lectura", "experto", "",
                   {"valores": [("admin", "Administrador"), ("recuperar", "Solo recuperar archivos"),
                                ("lectura", "Solo ver")]})]},

    # ------------------------------------------------------------------------------------------- equipos
    {"clave": "multiempresa", "grupo": "equipos", "nivel": "basico", "defecto": False,
     "nombre": "Modo multiempresa (varios clientes)",
     "explica": "Para informáticos que llevan varias empresas con un solo OCTOPUS: cada equipo se asigna a un CLIENTE, "
                "y aparece una pantalla «Clientes» con el resumen de cada uno (equipos, copias, avisos). Si lo apagas, "
                "todo vuelve a verse como una sola empresa."},
    {"clave": "buscar_equipos", "grupo": "equipos", "nivel": "basico", "defecto": True,
     "nombre": "Buscar equipos en la red",
     "explica": "Botón para encontrar los equipos de la red y protegerlos en grupo."},
    {"clave": "monitorizacion", "grupo": "equipos", "nivel": "basico", "defecto": False,
     "nombre": "Monitorización de equipos",
     "explica": "Ver en directo el uso de cada equipo (procesador, memoria, tarjeta gráfica, discos, red, temperatura, "
                "batería, procesos) y la salud de sus discos, con historial y avisos: por qué va lento, pantallazos, "
                "programas que se cuelgan, cortafuegos, cifrado, intentos de contraseña, administradores nuevos, piezas "
                "cambiadas, programas instalados y si Internet va bien. Solo en los equipos donde se active "
                "(Monitorización → Activar); el propio servidor de OCTOPUS se vigila siempre. Si el equipo lo usa un "
                "trabajador, hay que informarle antes (ver «Legal y privacidad»).",
     "opciones": [("procesos", "Ver los programas abiertos", "eleccion", "si", "basico", "",
                   {"valores": [("si", "Sí (ayuda a ver qué está gastando el equipo)"), ("no", "No, nunca se guardan")]}),
                  ("usuarios", "Ver quién tiene la sesión iniciada", "eleccion", "no", "basico", "",
                   {"valores": [("no", "No, nunca se guarda (recomendado)"), ("si", "Sí")]}),
                  ("dias", "Días que se guarda el historial", "int", 90, "experto", "", {"min": 7, "max": 365}),
                  ("velocidad", "Medir la velocidad de Internet una vez al día", "eleccion", "si", "basico", "",
                   {"valores": [("si", "Sí (gasta unos 10 MB al día por equipo)"), ("no", "No")]})]},
    {"clave": "usb_rescate", "grupo": "equipos", "nivel": "basico", "defecto": False, "en_pruebas": True,
     "nombre": "USB de rescate",
     "explica": "Un pendrive para cuando un ordenador ya no arranca: con un código del panel se trae sus copias y "
                "deja un Linux como estaba (desde su copia completa) o saca los archivos de cualquier equipo a un "
                "disco USB. Para dejar un Windows como estaba se usa su «imagen de disco». No sirve para Mac (Apple no "
                "deja arrancar otros sistemas en los Mac modernos).",
     "no_mac": True},
    {"clave": "imagen_disco", "grupo": "equipos", "nivel": "experto", "defecto": False, "en_pruebas": True,
     "nombre": "Copia «imagen de disco»",
     "explica": "Para cuando el ordenador ni arranca: una foto de todo lo necesario para arrancar Windows (sistema, "
                "programas y ajustes), hecha con la herramienta que trae Windows, en un disco USB o una carpeta de red. "
                "Se recupera con un USB de instalación de Windows, sin OCTOPUS. Solo Windows.",
     "no_mac": True, "solo_windows": True},
    {"clave": "actualizar_agentes", "grupo": "equipos", "nivel": "basico", "defecto": True,
     "nombre": "Los equipos se actualizan solos",
     "explica": "Cuando el servidor se actualiza, el programa de cada equipo se pone al día solo (sin ir a ellos). "
                "Espera a que no esté copiando y, si algo sale mal, sigue con el de antes."},
    {"clave": "reinstalar_sistema", "grupo": "equipos", "nivel": "experto", "defecto": False, "en_pruebas": True,
     "nombre": "Reinstalar o cambiar de sistema (a distancia)",
     "explica": "Poner de nuevo el sistema de un equipo (o cambiarlo: Windows ↔ Linux) sin ir a él y que vuelvan "
                "solos sus archivos de la última copia. De momento solo el primer paso: comprobar si el equipo está "
                "listo y qué se le podría poner. No borra ni cambia nada."},
    {"clave": "arranque_red", "grupo": "equipos", "nivel": "experto", "defecto": False, "en_pruebas": True,
     "nombre": "Arranque por red (PXE)",
     "explica": "Los equipos arrancan desde el servidor pulsando F12, sin pendrive, y aparecen en el panel para "
                "recuperarlos o instalarlos. Necesita un servidor Linux.", "disponible": _pxe_disponible, "no_mac": True},
    {"clave": "despliegue_masa", "grupo": "equipos", "nivel": "experto", "defecto": False, "en_pruebas": True,
     "nombre": "Desplegar el mismo sistema en muchos equipos",
     "explica": "Preparar un ordenador modelo y copiarlo a muchos a la vez (con el arranque por red o el USB de "
                "rescate): cada uno sale con su nombre y aparece solo en el panel. Por ahora de Linux; Windows, más "
                "adelante. En Mac no se puede: Apple solo lo permite con su gestión de dispositivos (MDM).",
     "requiere": "usb_rescate", "no_mac": True},
]

MOTIVO_MAC = ("No disponible en Mac: Apple no permite clonar ni arrancar por red los Mac modernos (chip Apple o T2). "
              "Para muchos Mac se usa Apple Business Manager con un MDM y «Borrar contenidos y ajustes».")

_POR_CLAVE = {f["clave"]: f for f in FUNCIONES}


def defectos() -> dict:
    """Ajustes por defecto de todas las funciones y sus opciones (para config_manager)."""
    d = {}
    for f in FUNCIONES:
        d[f["clave"]] = bool(f["defecto"]) and not f.get("en_pruebas")
        for o in f.get("opciones", []):
            d[f"{f['clave']}.{o[0]}"] = o[3]
    d["funciones_en_pruebas_aceptadas"] = []
    return d


def _cm():
    import config_manager
    import os
    base = Path(__file__).resolve().parent.parent
    db = os.environ.get("DB_PATH") or os.environ.get("OCTOPUS_DB") or ""
    if not db:
        try:
            import configuracion
            db = configuracion.leer_env().get("DB_PATH", "./data/admin_panel.db")
        except Exception:
            db = "./data/admin_panel.db"
    db = db if os.path.isabs(db) else str((base / db).resolve())
    return config_manager.ConfigManager(db)


_gestor = None


def usar(gestor) -> None:
    """El panel le pasa su propio gestor de ajustes (la misma base de datos)."""
    global _gestor
    _gestor = gestor


def _leer(clave: str):
    global _gestor
    if _gestor is None:
        _gestor = _cm()
    return _gestor.get_config(clave)


def disponible(clave: str) -> tuple[bool, str]:
    f = _POR_CLAVE[clave]
    if "disponible" in f:
        return f["disponible"]()
    return True, ""


def activa(clave: str) -> bool:
    """¿Está encendida? (y disponible en este servidor). Lo que esta en pruebas solo si alguien lo encendio a sabiendas."""
    f = _POR_CLAVE.get(clave)
    if not f:
        return False
    try:
        valor = _leer(clave)
    except Exception:
        valor = None
    if valor is None:
        valor = defectos()[clave]
    if not valor or not disponible(clave)[0]:
        return False
    if f.get("requiere") and not activa(f["requiere"]):
        return False
    return bool(valor)


def opcion(clave: str, nombre: str):
    f = _POR_CLAVE[clave]
    o = next(o for o in f.get("opciones", []) if o[0] == nombre)
    try:
        v = _leer(f"{clave}.{nombre}")
    except Exception:
        v = None
    return o[3] if v is None else v


def para_equipo(clave: str, so: str) -> tuple[bool, str]:
    """¿Se puede usar esta funcion en un equipo de este sistema? (False, motivo) para Mac en lo que Apple no deja."""
    f = _POR_CLAVE[clave]
    if so == "macos" and f.get("no_mac"):
        return False, f.get("motivo_mac", MOTIVO_MAC)
    if f.get("solo_windows") and so and so != "windows":
        return False, "Solo para Windows (se hace con la herramienta que trae Windows)."
    if not activa(clave):
        return False, ("Está en pruebas: se podrá usar cuando termine la batería de pruebas."
                       if f.get("en_pruebas") else "Está apagada en Ajustes → Funciones.")
    return True, ""


# ----------------------------------------------------------------------------- validar lo que escribe el usuario
def validar(tipo: str, texto: str, extra: dict):
    """Convierte lo escrito al tipo de la opcion. ValueError con un mensaje claro si no vale."""
    texto = (texto or "").strip()
    if tipo == "int":
        try:
            n = int(texto)
        except ValueError:
            raise ValueError("tiene que ser un número entero") from None
        if "min" in extra and n < extra["min"] or "max" in extra and n > extra["max"]:
            raise ValueError(f"tiene que estar entre {extra.get('min')} y {extra.get('max')}")
        return n
    if tipo == "redes":
        redes = []
        for r in texto.replace(";", ",").split(","):
            if r.strip():
                try:
                    redes.append(str(ipaddress.ip_network(r.strip(), strict=False)))
                except ValueError:
                    raise ValueError(f"«{r.strip()}» no es una red ni una IP válida") from None
        return ", ".join(redes)
    if tipo == "eleccion":
        if texto not in [v for v, _ in extra.get("valores", [])]:
            raise ValueError("elige una de las opciones")
        return texto
    if tipo in ("texto", "secreto"):
        if len(texto) > 500:
            raise ValueError("es demasiado largo")
        return texto
    raise ValueError("tipo desconocido")


def en_redes(ip: str, redes: str) -> bool:
    try:
        dir_ip = ipaddress.ip_address(ip)
    except ValueError:
        return False
    for r in (redes or "").split(","):
        if r.strip():
            try:
                if dir_ip in ipaddress.ip_network(r.strip(), strict=False):
                    return True
            except ValueError:
                continue
    return False

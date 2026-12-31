#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 José Murillo Rajo · OCTOPUS Zero-Touch (ver LICENSE y NOTICE)
"""
OCTOPUS - Panel web con cheroot (servidor WSGI de produccion, con HTTPS, que funciona en Windows).

En Linux y Mac el panel va con gunicorn; gunicorn no existe para Windows, asi que alli se usa este. Igual que con
gunicorn: un solo proceso con varios hilos (las tareas en segundo plano viven en memoria y se comparten).
"""
from __future__ import annotations

import os
import signal
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / "lib"))
os.chdir(BASE_DIR / "lib")


LEER_ANTES_MAX = 3 * 1024 * 1024    # 3 MB: el panel no acepta más de 2 MB (MAX_CONTENT_LENGTH); antes 32 MB por petición sin entrar


def leer_cuerpo_antes(app):
    """Lee entera la petición ANTES de contestar.

    Con HTTPS en cheroot, si una ruta contesta sin leer lo que le han mandado (p. ej. «no autorizado», o los ajustes
    del agente, que no necesitan el cuerpo) y el agente pidió cerrar la conexión al acabar (urllib lo pide siempre),
    cheroot cierra con datos sin leer y Windows corta la conexión de golpe: el agente se quedaba sin respuesta
    («IncompleteRead» / «RemoteDisconnected»). Visto en un portátil real con el servidor en Windows."""
    import io

    def envoltorio(environ, start_response):
        try:
            n = int(environ.get("CONTENT_LENGTH") or 0)
        except ValueError:
            n = 0
        if 0 < n <= LEER_ANTES_MAX:
            datos = environ["wsgi.input"].read(n)
            environ["wsgi.input"] = io.BytesIO(datos)
            environ["CONTENT_LENGTH"] = str(len(datos))
        return app(environ, start_response)
    return envoltorio


def main() -> int:
    from cheroot import wsgi
    import admin_panel

    import configuracion
    env = configuracion.leer_env()   # igual que install/gunicorn_panel.py: variable del proceso o .env
    puerto = int(os.environ.get("ADMIN_PORT") or env.get("ADMIN_PORT") or "8080")
    bind = os.environ.get("ADMIN_BIND") or env.get("ADMIN_BIND") or "0.0.0.0"
    hilos = int(os.environ.get("PANEL_THREADS", "32"))
    servidor = wsgi.Server((bind, puerto), leer_cuerpo_antes(admin_panel.app), numthreads=hilos, request_queue_size=64,
                           timeout=60, server_name="octopus")
    if admin_panel.USE_HTTPS:
        from cheroot.ssl.builtin import BuiltinSSLAdapter

        class _SSLCorto(BuiltinSSLAdapter):
            """El saludo TLS se hace en el ÚNICO hilo que acepta conexiones: con el tiempo de espera de antes (5 min),
            un navegador que abre la conexión y no saluda (o un móvil que se duerme a medias) dejaba el panel entero
            sin contestar (revisión 8 de Antigravity). Ahora como mucho 10 s, y luego se vuelve al tiempo normal."""
            def wrap(self, sock):
                antes = sock.gettimeout()
                sock.settimeout(10)
                s, entorno = super().wrap(sock)
                s.settimeout(antes)
                return s, entorno
        servidor.ssl_adapter = _SSLCorto(admin_panel.TLS_CERT, admin_panel.TLS_KEY)

    def parar(*_):
        servidor.stop()
    for s in (signal.SIGTERM, signal.SIGINT):
        try:
            signal.signal(s, parar)
        except (ValueError, OSError):
            pass
    print(f"[panel] cheroot en {bind}:{puerto} ({'HTTPS' if admin_panel.USE_HTTPS else 'HTTP'}, {hilos} hilos)", flush=True)
    try:
        servidor.start()
    except KeyboardInterrupt:
        servidor.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())

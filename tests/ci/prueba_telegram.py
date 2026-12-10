#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 José Murillo Rajo · OCTOPUS Zero-Touch (ver LICENSE y NOTICE)
"""Prueba: los avisos llegan a Telegram aunque sean largos, el token nunca sale en un error, y si Telegram
falla (y el correo no) sale el aviso OCT-TG-01 con su causa y su botón, que se quita solo cuando vuelve a ir."""
import os
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
os.environ["OCTOPUS_TELEGRAM_ESTADO"] = str(Path(tempfile.mkdtemp()) / "telegram_estado.json")
sys.path.insert(0, str(RAIZ / "lib"))
import telegram_integration as t  # noqa: E402
import avisos  # noqa: E402
import autoarreglo  # noqa: E402

F = []
TOKEN = "123456789:" + "A" * 35


def chk(c, n, x=""):
    print(("PASS " if c else "FAIL ") + n, "" if c else x, flush=True)
    if not c:
        F.append(n)


class Config:
    def __init__(self):
        self.d = {"telegram_enabled": True, "telegram_bot_token": TOKEN, "telegram_chat_id": "5",
                  "telegram_notification_levels": ["critical", "high"]}

    def get_config(self, k=None):
        return self.d if k is None else self.d.get(k)


class Resp:
    def __init__(self, codigo=200, datos=None):
        self.status_code, self._d = codigo, datos or {"ok": True, "result": {"message_id": 1}}
        self.text = str(self._d)

    def json(self):
        return self._d


enviados = []


def post_bien(url, json, timeout):
    enviados.append(json["text"])
    return Resp() if len(json["text"]) <= 4096 else Resp(400, {"ok": False, "description": "Bad Request: message is too long"})


tg = t.TelegramIntegration(Config())

# 1) un aviso muy largo (varios avisos juntos) llega entero, en trozos que Telegram acepta
t.requests.post = post_bien
largo = "\n\n".join(f"[OCT-EQ-04] La copia de PC-{i} falló <por algo> & más\n" + "Pasos: " + "x" * 700 for i in range(12))
r = tg.send_alert("backup_failed", largo)
chk(r.get("success"), "un aviso de 9.000 letras se manda bien", r)
chk(len(enviados) > 1 and all(len(e) <= 4096 for e in enviados), "va en varios mensajes, todos dentro del límite",
    [len(e) for e in enviados])
chk("(1/" in enviados[0], "cada trozo dice cuál es (1/N)")
chk(t.leer_estado().get("ok") is True, "queda apuntado que Telegram funciona")

# 2) Telegram rechaza: queda apuntado el motivo, sin el token
t.requests.post = lambda url, json, timeout: Resp(403, {"ok": False, "description":
                                                        "Forbidden: bot can't initiate conversation with a user"})
r = tg.send_alert("backup_failed", "algo grave")
est = t.leer_estado()
chk(not r.get("success") and est.get("ok") is False and "initiate" in est.get("error", ""), "el fallo queda apuntado", est)

# 3) un error de conexión trae la dirección con el token: no se enseña ni se guarda
def sin_red(*a, **k):
    raise Exception(f"HTTPSConnectionPool(host='api.telegram.org'): Max retries exceeded with url: /bot{TOKEN}/sendMessage")


t.requests.post = sin_red
r = tg.send_alert("backup_failed", "algo grave")
chk(TOKEN not in str(r) and TOKEN not in t.ESTADO_FILE.read_text(), "el token nunca sale en el error ni en el archivo")
chk(TOKEN not in str(tg.test_connection()), "ni en el botón «Probar»")

# 4) lo que no es un envío de verdad (apagado, nivel no elegido) no cambia nada
antes = t.ESTADO_FILE.read_text()
tg.config.d["telegram_enabled"] = False
tg.send_alert("backup_failed", "x")
tg.config.d["telegram_enabled"] = True
tg.send_alert("low", "x")
chk(t.ESTADO_FILE.read_text() == antes, "Telegram apagado o nivel no elegido: no cuenta como fallo")

# 5) el aviso OCT-TG-01: explica la causa del caso y tiene botón con regla sin riesgo
for error, esperado in [("Forbidden: bot can't initiate conversation with a user", "no le has hablado"),
                        ("Bad Request: chat not found", "Chat ID"),
                        ("Error 401: Unauthorized", "token del bot")]:
    a = avisos.ficha("OCT-TG-01", detalle=error)
    chk((a.get("tu_caso") or {}).get("causa", "").find(esperado) >= 0, f"«Tu caso» para: {error[:40]}", a.get("tu_caso"))
a = avisos.ficha("OCT-TG-01", detalle="x")
chk(a.get("accion") == "probar_telegram" and autoarreglo.es_automatica("probar_telegram")
    and not autoarreglo.riesgo("probar_telegram"), "botón «Enviar una prueba»: se reintenta solo y sin riesgo")
chk("OCT-TG-01" in avisos.CAUSAS and "Telegram" in avisos.guia_markdown(), "tiene causas y sale en la guía")

# 6) cuando vuelve a funcionar, queda apuntado y el aviso se quita
t.requests.post = post_bien
r = tg.test_connection()
chk(r.get("success") and t.leer_estado().get("ok") is True and "error" not in t.leer_estado(),
    "al volver a funcionar, se borra el fallo (el aviso desaparece)")

# 7) en el panel: con Telegram encendido y el último envío fallido sale OCT-TG-01; si funciona, no
tmp = tempfile.mkdtemp()
os.environ.update(DB_PATH=os.path.join(tmp, "p.db"), OCTOPUS_DATA=os.path.join(tmp, "data"),
                  ADMIN_PASSWORD="ClaveInicialDePrueba-123", PANEL_HTTPS="0", OCTOPUS_BOVEDA_DIR=os.path.join(tmp, "b"),
                  OCTOPUS_AUTOARREGLO="no", OCTOPUS_MONITOR_SERVIDOR="no")
import admin_panel as ap  # noqa: E402

ap._aa.ESTADO_FILE = Path(tmp) / "autoarreglos.json"
ap.config_manager.set_config("telegram_enabled", True)
ap.config_manager.set_config("telegram_bot_token", TOKEN)
ap.config_manager.set_config("telegram_chat_id", "5")
t.requests.post = lambda url, json, timeout: Resp(400, {"ok": False, "description": "Bad Request: chat not found"})
ap.telegram_integration.test_connection()
with ap.get_db_connection() as cx:
    cx.execute("INSERT INTO systems (hostname, ip_address, os_family, status, notes) VALUES ('PC-TG', '10.0.0.9', "
               "'linux', 'online', '')")
    cx.commit()


def codigos():
    with ap.app.test_request_context():
        return [x for x in ap._avisos(ap._equipos_con_estado()) if x["codigo"] == "OCT-TG-01"]


av = codigos()
chk(len(av) == 1 and "Chat ID" in (av[0].get("tu_caso") or {}).get("causa", ""), "el panel enseña OCT-TG-01 con su causa", av)
t.requests.post = post_bien
with ap.app.test_request_context():
    msg, cat = ap._ejecutar_arreglo("OCT-TG-01", "probar_telegram", None, 1, "admin")
chk(cat == "success" and not codigos(), "«Solucionar» manda la prueba y el aviso se quita", msg)
print("\nFALLOS:", F if F else "ninguno")
sys.exit(1 if F else 0)

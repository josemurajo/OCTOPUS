#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 José Murillo Rajo · OCTOPUS Zero-Touch (ver LICENSE y NOTICE)
"""
ZeroTouch - Integración con Telegram
Envía alertas por Telegram usando Bot API
"""

import requests
import json
import os
import re
import time
from datetime import datetime
from pathlib import Path

# Telegram no acepta mensajes de más de 4096 letras: los largos se mandan en varios trozos.
LIMITE = 3800
# Lo que pasó con el último envío de verdad (para el aviso OCT-TG-01 del panel). Nunca guarda el token.
ESTADO_FILE = Path(os.environ.get("OCTOPUS_TELEGRAM_ESTADO",
                                  str(Path(__file__).resolve().parent.parent / "data" / "telegram_estado.json")))


def leer_estado() -> dict:
    try:
        return json.loads(ESTADO_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _apuntar(ok: bool, error: str = "") -> None:
    datos = leer_estado()
    datos.update(ok=ok, cuando=time.time())
    if ok:
        datos.pop("error", None)
        datos.pop("desde", None)
    else:
        datos["error"] = error[:300]
        datos.setdefault("desde", time.time())
    try:
        ESTADO_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = ESTADO_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
        tmp.replace(ESTADO_FILE)
    except OSError:
        pass


def _trozos(texto: str, limite: int = LIMITE) -> list[str]:
    """Parte un texto largo por líneas (y si una línea sola es enorme, por letras)."""
    trozos, actual = [], ""
    for linea in str(texto).split("\n"):
        while len(linea) > limite:
            if actual:
                trozos.append(actual)
                actual = ""
            trozos.append(linea[:limite])
            linea = linea[limite:]
        if actual and len(actual) + 1 + len(linea) > limite:
            trozos.append(actual)
            actual = linea
        else:
            actual = f"{actual}\n{linea}" if actual else linea
    if actual or not trozos:
        trozos.append(actual)
    return trozos

class TelegramIntegration:
    """Integración con Telegram Bot API"""
    
    def __init__(self, config_manager):
        self.config = config_manager
        self.bot_token = None
        self.chat_id = None
        self._load_config()
    
    def _load_config(self):
        """Carga configuración de Telegram"""
        config = self.config.get_config()
        
        telegram_bot_token = config.get('telegram_bot_token', '')
        telegram_chat_id = config.get('telegram_chat_id', '')
        
        self.bot_token = telegram_bot_token
        self.chat_id = telegram_chat_id
    
    def is_configured(self):
        """Verifica si Telegram está configurado (relee la configuracion: los cambios del panel valen al momento)"""
        self._load_config()
        return bool(self.bot_token and self.chat_id)
    
    def _sin_token(self, texto: str) -> str:
        """Los errores de conexión llevan la dirección con el token dentro: nunca se enseña ni se guarda."""
        texto = str(texto)
        if self.bot_token:
            texto = texto.replace(self.bot_token, "<token>")
        return re.sub(r"bot\d+:[A-Za-z0-9_-]{20,}", "bot<token>", texto)

    def send_message(self, message: str, parse_mode: str = 'HTML') -> dict:
        """Envía mensaje por Telegram"""
        if not self.is_configured():
            return {'success': False, 'error': 'Telegram no está configurado'}
        
        try:
            url = f"https://api.telegram.org/bot{self.bot_token}/sendMessage"
            
            data = {
                'chat_id': self.chat_id,
                'text': message,
                'parse_mode': parse_mode
            }
            
            response = requests.post(url, json=data, timeout=10)
            
            if response.status_code == 200:
                result = response.json()
                if result.get('ok'):
                    return {'success': True, 'message_id': result['result']['message_id']}
                else:
                    return {'success': False, 'error': self._sin_token(result.get('description', 'Error desconocido'))}
            else:
                try:
                    desc = response.json().get('description') or response.text
                except ValueError:
                    desc = response.text
                return {'success': False, 'error': self._sin_token(f'Error {response.status_code}: {desc}')[:300]}
        
        except Exception as e:
            return {'success': False, 'error': self._sin_token(e)[:300]}
    
    LEVELS = {'incidente': 'critical', 'incident': 'critical', 'critical': 'critical',
              'backup_failed': 'high', 'restauracion': 'high', 'prueba_fallida': 'high', 'mantenimiento': 'high', 'senuelo': 'critical', 'acceso': 'high', 'high': 'high', 'medium': 'medium', 'low': 'low', 'test': 'test'}

    def send_alert(self, alert_type: str, details: str, include_timestamp: bool = True, level: str = None) -> dict:
        """Envía alerta formateada por Telegram"""
        import html as _html
        config = self.config.get_config()
        level = (level or self.LEVELS.get(str(alert_type).lower(), 'medium')).lower()
        
        # Verificar si Telegram está habilitado
        if not config.get('telegram_enabled', False):
            return {'success': False, 'error': 'Telegram deshabilitado'}
        
        # Verificar si este nivel de alerta debe enviarse
        notification_levels = config.get('telegram_notification_levels', ['critical', 'high'])
        if level != 'test' and level not in notification_levels:
            return {'success': False, 'error': 'Nivel de alerta no configurado para Telegram'}
        details_crudo = str(details)  # se escapa trozo a trozo: Telegram rechaza '<' o '&' sin escapar
        alert_type = level
        
        # Formatear mensaje
        emoji = {
            'critical': '🚨',
            'high': '⚠️',
            'medium': 'ℹ️',
            'low': '📌',
            'test': '🧪'
        }.get(alert_type.lower(), '📢')
        
        timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S') if include_timestamp else ''
        
        # Los avisos largos (o varios a la vez) pasan de lo que admite Telegram: van en varios mensajes.
        # Se parte el texto ANTES de escapar el HTML para no cortar un «&amp;» por la mitad.
        trozos = []
        for t in _trozos(details_crudo, LIMITE - 400):
            # si al escapar crece mucho (muchos '<' o '&'), se parte más
            while len(_html.escape(t)) > LIMITE - 300 and len(t) > 1:
                trozos.append(t[:len(t) // 2])
                t = t[len(t) // 2:]
            trozos.append(t)
        resultado = {'success': True}
        for n, trozo in enumerate(trozos, 1):
            parte = f" ({n}/{len(trozos)})" if len(trozos) > 1 else ""
            message = f"""
{emoji} <b>Alerta OCTOPUS Zero-Touch</b>{parte}

<b>Tipo:</b> {alert_type.upper()}
<b>Fecha:</b> {timestamp}

<b>Detalles:</b>
<pre>{_html.escape(trozo)}</pre>

<i>Este es un mensaje automático de OCTOPUS Zero-Touch</i>
"""
            resultado = self.send_message(message)
            if not resultado.get('success'):
                break
        if self.is_configured():
            _apuntar(bool(resultado.get('success')), resultado.get('error', ''))
        return resultado
    
    def test_connection(self) -> dict:
        """Prueba la conexión con Telegram"""
        if not self.is_configured():
            return {'success': False, 'error': 'Telegram no está configurado'}
        
        message = f"""
✅ <b>Prueba de Conexión OCTOPUS</b>

<b>Fecha:</b> {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

<i>Si recibes este mensaje, la integración con Telegram funciona correctamente.</i>
"""
        
        r = self.send_message(message)
        _apuntar(bool(r.get('success')), r.get('error', ''))
        return r
    
    def get_bot_info(self) -> dict:
        """Obtiene información del bot"""
        if not self.bot_token:
            return {'success': False, 'error': 'Bot token no configurado'}
        
        try:
            url = f"https://api.telegram.org/bot{self.bot_token}/getMe"
            response = requests.get(url, timeout=10)
            
            if response.status_code == 200:
                result = response.json()
                if result.get('ok'):
                    return {'success': True, 'bot_info': result['result']}
                else:
                    return {'success': False, 'error': result.get('description')}
            else:
                return {'success': False, 'error': f'Error {response.status_code}'}
        
        except Exception as e:
            return {'success': False, 'error': self._sin_token(e)[:300]}

def main():
    """Función principal para pruebas"""
    from config_manager import ConfigManager
    
    config_manager = ConfigManager()
    telegram = TelegramIntegration(config_manager)
    
    print("=== Integración con Telegram ===")
    print()
    
    if telegram.is_configured():
        print("Telegram está configurado")
        
        # Probar conexión
        print("Enviando mensaje de prueba...")
        result = telegram.test_connection()
        print(f"Resultado: {result}")
        
    else:
        print("Telegram no está configurado")
        print("Configura telegram_bot_token y telegram_chat_id")

if __name__ == "__main__":
    main()

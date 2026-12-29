#!/bin/bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 José Murillo Rajo · OCTOPUS Zero-Touch (ver LICENSE y NOTICE)
# OCTOPUS - Activa en el servidor (Linux) el tunel WireGuard con los equipos de la nube.
#   sudo bash octopus.sh tunel                 (lo lanza solo el temporizador cada 5 min con --si-hace-falta)
#
# El panel NUNCA toca la red del equipo: deja en su carpeta de datos (tunel/) la configuracion y una peticion
# («pedido», con la huella de la configuracion). Este script la recoge, la aplica con wg-quick y apunta el resultado
# en tunel/aplicado.json, que el panel lee (aviso OCT-TUN-01 si algo falla).
# Para probarlo sin Docker: OCTOPUS_TUNEL_DIR=/carpeta  OCTOPUS_WG_DIR=/etc/wireguard
set -uo pipefail
SI_HACE_FALTA=0; [ "${1:-}" = "--si-hace-falta" ] && SI_HACE_FALTA=1
IF=octopus
WG_DIR="${OCTOPUS_WG_DIR:-/etc/wireguard}"
C=octopus
D=/data/tunel
if [ -n "${OCTOPUS_TUNEL_DIR:-}" ]; then
    en_c() { sh -c "$1"; }; D="$OCTOPUS_TUNEL_DIR"
elif command -v docker >/dev/null 2>&1 && docker inspect "$C" >/dev/null 2>&1; then
    en_c() { docker exec -i "$C" sh -c "$1"; }
else
    [ $SI_HACE_FALTA = 1 ] && exit 0
    echo "No encuentro OCTOPUS en este equipo (contenedor «$C»)."; exit 1
fi

PEDIDO="$(en_c "cat $D/pedido 2>/dev/null" | tr -d '\r\n ')"
if [ -z "$PEDIDO" ]; then
    [ $SI_HACE_FALTA = 1 ] && exit 0
    echo "No hay ningun tunel preparado en el panel (Equipos → Instalar → ¿Este equipo esta en la nube?)."; exit 0
fi
YA="$(en_c "cat $D/aplicado.json 2>/dev/null" | sed -n 's/.*"huella": *"\([^"]*\)".*"ok": *true.*/\1/p')"
[ $SI_HACE_FALTA = 1 ] && [ "$YA" = "$PEDIDO" ] && exit 0

apuntar() { # apuntar <true|false> <texto>
    local txt; txt="$(printf '%s' "$2" | tr '"\\' "'/" | tr -d '\r' | tr '\n' ' ' | cut -c1-300)"
    printf '{"huella": "%s", "ok": %s, "fecha": "%s", "detalle": "%s"}\n' "$PEDIDO" "$1" "$(date -Iseconds 2>/dev/null || date)" "$txt" \
        | en_c "mkdir -p $D && cat > $D/aplicado.json"
    if [ "$1" = true ]; then echo "Tunel: $2"; else echo "Tunel: NO se ha podido activar: $2"; fi
}

CONF="$WG_DIR/$IF.conf"
CON_SYSTEMD=0
[ "$WG_DIR" = /etc/wireguard ] && command -v systemctl >/dev/null 2>&1 && [ -d /run/systemd/system ] && CON_SYSTEMD=1
if [ "$PEDIDO" = quitar ]; then
    if [ $CON_SYSTEMD = 1 ]; then systemctl disable --now "wg-quick@$IF" >/dev/null 2>&1; fi
    ip link show "$IF" >/dev/null 2>&1 && wg-quick down "$CONF" >/dev/null 2>&1
    rm -f "$CONF"
    apuntar true "ya no hay equipos en la nube: tunel quitado"; exit 0
fi

if ! command -v wg-quick >/dev/null 2>&1; then
    echo "Instalando WireGuard (gratis)..."
    if command -v apt-get >/dev/null 2>&1; then apt-get install -y -qq wireguard-tools >/dev/null 2>&1 \
        || { apt-get update -qq >/dev/null 2>&1; apt-get install -y -qq wireguard-tools >/dev/null 2>&1; }
    elif command -v dnf >/dev/null 2>&1; then dnf install -y -q wireguard-tools >/dev/null 2>&1
    elif command -v zypper >/dev/null 2>&1; then zypper -q install -y wireguard-tools >/dev/null 2>&1
    elif command -v pacman >/dev/null 2>&1; then pacman -S --noconfirm wireguard-tools >/dev/null 2>&1
    fi
    command -v wg-quick >/dev/null 2>&1 || { apuntar false "no se ha podido instalar WireGuard (wireguard-tools): ¿hay Internet?"; exit 1; }
fi

TMP="$(mktemp)"; chmod 600 "$TMP"
en_c "cat $D/octopus.conf" > "$TMP" 2>/dev/null
if ! grep -q '^\[Interface\]' "$TMP"; then rm -f "$TMP"; apuntar false "la configuracion del panel esta vacia o rota"; exit 1; fi
# el panel nunca escribe ordenes del sistema en el tunel: si las hay, alguien ha metido algo (se ejecutarian como root)
if grep -qiE '^[[:space:]]*(PreUp|PostUp|PreDown|PostDown|SaveConfig|Table)[[:space:]]*=' "$TMP"; then
    rm -f "$TMP"; apuntar false "la configuracion del tunel trae ordenes que no pone el panel: no se aplica"; exit 1
fi
mkdir -p "$WG_DIR"; chmod 700 "$WG_DIR"
install -m 600 "$TMP" "$CONF"; rm -f "$TMP"

if ip link show "$IF" >/dev/null 2>&1; then
    # ya en marcha: se cambian los equipos sin cortar a los que ya estaban
    SAL="$(wg syncconf "$IF" <(wg-quick strip "$CONF") 2>&1)" || { apuntar false "wg syncconf: $SAL"; exit 1; }
    [ $CON_SYSTEMD = 1 ] && systemctl enable "wg-quick@$IF" >/dev/null 2>&1
elif [ $CON_SYSTEMD = 1 ]; then
    systemctl enable "wg-quick@$IF" >/dev/null 2>&1
    SAL="$(systemctl restart "wg-quick@$IF" 2>&1)" || { apuntar false "no arranca el tunel: $SAL $(journalctl -u wg-quick@$IF -n 3 --no-pager 2>/dev/null)"; exit 1; }
else
    SAL="$(wg-quick up "$CONF" 2>&1)" || { apuntar false "no arranca el tunel: $SAL"; exit 1; }
fi

# si la oficina abre la puerta, se abre tambien en el cortafuegos del servidor (si hay uno activo)
if grep -q '^ListenPort' "$CONF"; then
    P="$(sed -n 's/^ListenPort *= *//p' "$CONF")"
    if command -v firewall-cmd >/dev/null 2>&1 && firewall-cmd --state >/dev/null 2>&1; then
        firewall-cmd -q --permanent --add-port="$P/udp" && firewall-cmd -q --reload
    elif command -v ufw >/dev/null 2>&1 && ufw status 2>/dev/null | grep -q "Status: active"; then
        ufw allow "$P/udp" >/dev/null
    fi
fi
N="$(grep -c '^\[Peer\]' "$CONF")"
apuntar true "activo con $N equipo(s) de la nube (el servidor es 10.8.0.1)"

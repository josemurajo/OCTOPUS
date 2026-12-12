#!/bin/bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 José Murillo Rajo · OCTOPUS Zero-Touch (ver LICENSE y NOTICE)
# Prueba de verdad del túnel con los equipos de la nube (WireGuard real, en Linux con sudo):
#   dos «redes» separadas (espacios de red): la oficina (servidor OCTOPUS) y una máquina de la nube, unidas solo por
#   «Internet» (un cable virtual). Con las configuraciones que hace OCTOPUS y el script del servidor
#   (herramientas/tunel_servidor.sh), la máquina de la nube tiene que llegar a 10.8.0.1 y el servidor a ella,
#   en las dos formas («nube» y «oficina»), añadir un equipo sin cortar a los demás, y quitar el túnel.
set -uo pipefail
RAIZ="$(cd "$(dirname "$0")/../.." && pwd)"
F=0
ok() { echo "PASS $1"; }
mal() { echo "FAIL $1"; F=$((F + 1)); }
command -v wg-quick >/dev/null || sudo apt-get install -y -qq wireguard-tools >/dev/null 2>&1
command -v wg-quick >/dev/null || { echo "FAIL no se puede instalar wireguard-tools"; exit 1; }
T="$(mktemp -d)"; chmod 755 "$T"
W=/etc/wireguard/octopus-prueba   # las configuraciones, donde las pone WireGuard (algunos sistemas no le dejan leer en otro sitio)
limpiar() { for n in ofi nube1 nube2; do sudo ip netns del "$n" 2>/dev/null; done; sudo rm -rf "$W"; }
trap limpiar EXIT
limpiar

# «Internet»: la oficina 84.12.34.56, la nube1 84.20.30.40, la nube2 84.20.30.41 (cada una en su espacio de red)
red() { # red <ns_nube> <ip_nube> <veth>
    sudo ip netns add "$1"
    sudo ip link add "${3}o" netns ofi type veth peer name "${3}n" netns "$1"
    sudo ip -n ofi addr add 84.12.34.56 peer "$2" dev "${3}o"; sudo ip -n ofi link set "${3}o" up
    sudo ip -n "$1" addr add "$2" peer 84.12.34.56 dev "${3}n"; sudo ip -n "$1" link set "${3}n" up
    sudo ip -n "$1" link set lo up
}
sudo ip netns add ofi; sudo ip -n ofi link set lo up
red nube1 84.20.30.40 v1
red nube2 84.20.30.41 v2
sudo ip netns exec nube1 ping -c1 -W2 84.12.34.56 >/dev/null && ok "las dos redes se ven por «Internet»" || mal "sin «Internet» entre las redes"

# OCTOPUS prepara: nube1 en la forma «nube» (abre ella la puerta)
export OCTOPUS_TUNEL_DIR="$T/datos"
py() { python3 -c "import sys; sys.path.insert(0, '$RAIZ/lib'); import tunel as t; $1"; }
py "t.alta('nube1', 'nube', '84.20.30.40'); open('$T/nube1.conf','w').write(t.conf_equipo('nube1'))"
servidor() { sudo env OCTOPUS_TUNEL_DIR="$OCTOPUS_TUNEL_DIR" OCTOPUS_WG_DIR="$W/ofi" ip netns exec ofi bash "$RAIZ/herramientas/tunel_servidor.sh" "$@"; }
equipo() { # equipo <ns> <conf>
    sudo mkdir -p "$W/$1"; sudo chmod 700 "$W/$1"; sudo install -m 600 "$2" "$W/$1/octopus.conf"
    local sal; sal="$(sudo ip netns exec "$1" wg-quick up "$W/$1/octopus.conf" 2>&1)" || { echo "$sal" | tail -3; return 1; }
}
equipo nube1 "$T/nube1.conf" && ok "la máquina de la nube levanta su túnel" || mal "la máquina de la nube no levanta su túnel"
servidor && ok "el servidor activa el túnel" || { mal "el servidor no activa el túnel"; sudo cat "$T/datos/aplicado.json"; }
grep -q '"ok": true' "$T/datos/aplicado.json" && ok "y lo apunta para el panel" || mal "no apunta el resultado"
espera_ping() { for _ in $(seq 1 10); do sudo ip netns exec "$1" ping -c1 -W1 "$2" >/dev/null 2>&1 && return 0; sleep 1; done; return 1; }
espera_ping nube1 10.8.0.1 && ok "forma «nube»: la máquina de la nube llega al servidor (10.8.0.1)" || mal "forma «nube»: no llega"
espera_ping ofi 10.8.0.2 && ok "y el servidor llega a la máquina (10.8.0.2)" || mal "el servidor no llega a la máquina"
servidor --si-hace-falta | grep -q . && mal "con todo aplicado, el temporizador no debería hacer nada" || ok "con todo aplicado, el temporizador no hace nada"

# nube2 en la forma «oficina» (abre la puerta la oficina): se añade sin cortar a nube1
py "t.poner_oficina('84.12.34.56'); t.alta('nube2', 'oficina'); open('$T/nube2.conf','w').write(t.conf_equipo('nube2'))"
servidor --si-hace-falta | grep -q "activo con 2" && ok "el temporizador ve el equipo nuevo y lo activa" || mal "el temporizador no activa el equipo nuevo"
equipo nube2 "$T/nube2.conf" && ok "la segunda máquina levanta su túnel" || mal "la segunda máquina no levanta su túnel"
espera_ping nube2 10.8.0.1 && ok "forma «oficina»: la máquina llega al servidor" || mal "forma «oficina»: no llega"
espera_ping nube1 10.8.0.1 && ok "la primera sigue conectada (no se ha cortado)" || mal "la primera se ha cortado"
sudo ip netns exec nube1 ping -c1 -W1 10.8.0.3 >/dev/null 2>&1 && mal "una máquina de la nube ve a otra (no debería)" || ok "las máquinas de la nube no se ven entre ellas"

# quitar todo
py "t.baja('nube1'); t.baja('nube2')"
servidor --si-hace-falta >/dev/null
sudo ip netns exec ofi ip link show octopus >/dev/null 2>&1 && mal "el túnel sigue en el servidor tras quitarlo" || ok "sin equipos, el túnel se quita del servidor"

echo
[ $F = 0 ] && echo "FALLOS: ninguno" || echo "FALLOS: $F"
exit $F

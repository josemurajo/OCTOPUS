#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 José Murillo Rajo · OCTOPUS Zero-Touch (ver LICENSE y NOTICE)
"""
OCTOPUS - REINSTALAR O CAMBIAR DE SISTEMA, paso 0: «¿está listo este equipo?» (lo usa el agente).

NO BORRA NI CAMBIA NADA: solo mira el equipo y dice, para tontos, qué se le podría poner y qué falta. Es la base de
la reinstalación a distancia (por fases, ver PENDIENTES.md): con el sistema viejo funcionando se deja en el disco un
rescate firmado y el sistema nuevo, se arranca UNA sola vez desde el rescate (si falla, vuelve solo al viejo), y al
final se instala el agente y se traen los archivos de la última copia.

Lo que se mira (con lo que trae cada sistema, sin instalar nada):
  Windows  arranque UEFI y Secure Boot, chip TPM, BitLocker, espacio libre, memoria, batería/cargador, si la BIOS
           trae clave de Windows (solo sí/no: la clave NUNCA sale del equipo), tarjeta de red por cable, tamaño de la
           partición de arranque (EFI) y edición de Windows.
  Linux    lo mismo con /sys, /proc y lsblk; sistema de archivos (ext4 no se puede encoger en marcha) y LUKS.
  macOS    chip de Apple, chip T2 o Intel, FileVault, espacio, memoria y cargador.

Reglas (de la investigación de diciembre de 2026):
  - PC con UEFI: Windows → Windows/Linux y Linux → Windows/Linux se pueden hacer a distancia.
  - Mac: solo reinstalar macOS (en los de chip de Apple, con la contraseña de su propietario) y con alguien delante
    al final. Mac con chip de Apple → Windows: no. Nada de macOS fuera de un Mac (la licencia de Apple lo prohíbe).
  - Sin copia completa y comprobada no se borra nada (eso lo mira el servidor, que es quien tiene las copias).
"""
from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
from pathlib import Path

SYSTEM = platform.system().lower()
GB = 1024 ** 3
ESPACIO_MIN_GB = 15        # rescate + sistema nuevo (8-12 GB) y margen
RAM_WIN11_GB = 4
RAM_MIN_GB = 2
ESP_GUID = "c12a7328-f81f-11d2-ba4b-00a0c93ec93b"

_PS = r"""
$ErrorActionPreference = 'SilentlyContinue'
$r = @{}
try { $r.secure_boot = [bool](Confirm-SecureBootUEFI -ErrorAction Stop); $r.uefi = $true }
catch { $r.uefi = -not ($_.Exception.Message -match 'not supported|no se admite|no es compatible|platform|plataforma'); $r.secure_boot = $false }
if (-not $r.uefi) { $r.uefi = [bool](Test-Path 'HKLM:\SYSTEM\CurrentControlSet\Control\SecureBoot\State') }
# lo que dice el propio Windows (no depende del idioma): 1 = BIOS antigua, 2 = UEFI
try { Add-Type -Namespace Oct -Name Fw -MemberDefinition '[DllImport("kernel32.dll")] public static extern bool GetFirmwareType(out int t);'
      $ft = 0; if ([Oct.Fw]::GetFirmwareType([ref]$ft)) { if ($ft -eq 1) { $r.uefi = $false } elseif ($ft -eq 2) { $r.uefi = $true } } } catch { }
$t = Get-CimInstance -Namespace root\cimv2\security\microsofttpm -ClassName Win32_Tpm
$r.tpm = [bool]$t; $r.tpm_version = if ($t) { ($t.SpecVersion -split ',')[0].Trim() } else { '' }
$b = Get-BitLockerVolume -MountPoint $env:SystemDrive
$r.cifrado = if ($b) { [string]$b.ProtectionStatus } else { '' }
$d = Get-PSDrive ($env:SystemDrive.TrimEnd(':'))
$r.libre = [double]$d.Free
$cs = Get-CimInstance Win32_ComputerSystem
# la memoria INSTALADA (la que da Windows por libre es algo menos: 4 GB salían como 3,9 y «no valía» para Windows 11)
$m = (Get-CimInstance Win32_PhysicalMemory | Measure-Object Capacity -Sum).Sum
$r.ram = if ($m) { [double]$m } else { [double]$cs.TotalPhysicalMemory }
$r.fabricante = [string]$cs.Manufacturer; $r.modelo = [string]$cs.Model
$bat = @(Get-CimInstance Win32_Battery)
$r.bateria = $bat.Count -gt 0
$r.enchufado = if ($bat.Count) { [bool]($bat | ? { $_.BatteryStatus -in 2,6,7,8,9 }) } else { $true }
$k = (Get-CimInstance SoftwareLicensingService).OA3xOriginalProductKey
$r.clave_bios = -not [string]::IsNullOrWhiteSpace($k); $k = $null
$os = Get-CimInstance Win32_OperatingSystem
$r.sistema = [string]$os.Caption; $r.build = [string]$os.BuildNumber
$cab = @(Get-NetAdapter -IncludeHidden | ? { $_.HardwareInterface -and $_.MediaType -eq '802.3' -and $_.InterfaceDescription -notmatch 'Wi-?Fi|Wireless|802\.11|Bluetooth|Virtual|VirtualBox|Hyper-V|VMware' })
$r.cable = [bool]($cab | ? { $_.Status -ne 'Not Present' })
$r.cable_mal = if (-not $r.cable -and $cab.Count) { [string]$cab[0].InterfaceDescription } else { '' }
$esp = Get-Partition | ? { $_.GptType -eq '{c12a7328-f81f-11d2-ba4b-00a0c93ec93b}' } | Select-Object -First 1
$r.esp = if ($esp) { [double]$esp.Size } else { 0 }
$r.fs = [string](Get-Volume -DriveLetter ($env:SystemDrive.TrimEnd(':'))).FileSystem
$r | ConvertTo-Json -Compress
"""


def _ejecutar(cmd: list[str], timeout: int = 60) -> str:
    try:
        flags = 0x08000000 if SYSTEM == "windows" else 0
        return subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=timeout, creationflags=flags).stdout or ""
    except (OSError, subprocess.SubprocessError):
        return ""


def _leer(ruta: str) -> str:
    try:
        return Path(ruta).read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


# ------------------------------------------------------------------------------------------- datos de cada sistema
def datos_windows() -> dict:
    salida = _ejecutar(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", _PS], timeout=120)
    try:
        d = json.loads(salida.strip().splitlines()[-1]) if salida.strip() else {}
    except (ValueError, IndexError):
        d = {}
    d["arquitectura"] = platform.machine().lower()
    return d


def datos_linux() -> dict:
    d = {"uefi": os.path.isdir("/sys/firmware/efi"), "arquitectura": platform.machine().lower()}
    sb = _ejecutar(["mokutil", "--sb-state"]).lower() if shutil.which("mokutil") else ""
    if sb:
        d["secure_boot"] = "enabled" in sb
    else:   # la variable SecureBoot de UEFI: 4 bytes de atributos + 1 byte de valor
        try:
            v = next(Path("/sys/firmware/efi/efivars").glob("SecureBoot-*")).read_bytes()
            d["secure_boot"] = len(v) >= 5 and v[4] == 1
        except (OSError, StopIteration):
            d["secure_boot"] = False
    d["tpm"] = os.path.exists("/sys/class/tpm/tpm0")
    d["tpm_version"] = "2.0" if _leer("/sys/class/tpm/tpm0/tpm_version_major") == "2" else ("1.2" if d["tpm"] else "")
    d["libre"] = float(shutil.disk_usage("/").free)
    try:
        kb = next(int(l.split()[1]) for l in _leer("/proc/meminfo").splitlines() if l.startswith("MemTotal:"))
        d["ram"] = kb * 1024.0
    except StopIteration:
        d["ram"] = 0.0
    fuentes = list(Path("/sys/class/power_supply").glob("*")) if os.path.isdir("/sys/class/power_supply") else []
    d["bateria"] = any(_leer(f"{p}/type") == "Battery" for p in fuentes)
    red = [p for p in fuentes if _leer(f"{p}/type") == "Mains"]
    d["enchufado"] = (not d["bateria"]) or any(_leer(f"{p}/online") == "1" for p in red)
    d["clave_bios"] = os.path.exists("/sys/firmware/acpi/tables/MSDM")
    d["cable"] = any(_leer(f"{n}/type") == "1" and not os.path.isdir(f"{n}/wireless") and not os.path.basename(n).startswith(("lo", "docker", "veth", "br", "virbr"))
                     and os.path.exists(f"{n}/device") for n in map(str, Path("/sys/class/net").glob("*")))
    for linea in _leer("/proc/mounts").splitlines():
        p = linea.split()
        if len(p) > 2 and p[1] == "/":
            d["fs"] = p[2]
    lsblk = _ejecutar(["lsblk", "-J", "-b", "-o", "NAME,TYPE,SIZE,PARTTYPE"]) if shutil.which("lsblk") else ""
    d["cifrado"], d["esp"] = "", 0.0
    try:
        def recorrer(nodos):
            for n in nodos:
                if n.get("type") == "crypt":
                    d["cifrado"] = "LUKS"
                if (n.get("parttype") or "").lower() == ESP_GUID and not d["esp"]:
                    d["esp"] = float(n.get("size") or 0)
                recorrer(n.get("children") or [])
        recorrer(json.loads(lsblk).get("blockdevices", []) if lsblk else [])
    except ValueError:
        pass
    d["sistema"] = next((l.split("=", 1)[1].strip('"') for l in _leer("/etc/os-release").splitlines()
                         if l.startswith("PRETTY_NAME=")), "Linux")
    d["fabricante"] = _leer("/sys/class/dmi/id/sys_vendor")
    d["modelo"] = _leer("/sys/class/dmi/id/product_name")
    return d


def datos_mac() -> dict:
    arq = platform.machine().lower()
    d = {"arquitectura": arq, "uefi": True, "fabricante": "Apple"}
    if arq == "arm64":
        d["chip"] = "apple"
    else:
        d["chip"] = "t2" if "T2" in _ejecutar(["system_profiler", "SPiBridgeDataType"]) else "intel"
    d["cifrado"] = "FileVault" if "FileVault is On" in _ejecutar(["fdesetup", "status"]) else ""
    d["libre"] = float(shutil.disk_usage("/System/Volumes/Data" if os.path.isdir("/System/Volumes/Data") else "/").free)
    try:
        d["ram"] = float(_ejecutar(["sysctl", "-n", "hw.memsize"]).strip() or 0)
    except ValueError:
        d["ram"] = 0.0
    batt = _ejecutar(["pmset", "-g", "batt"])
    d["bateria"] = "InternalBattery" in batt
    d["enchufado"] = "AC Power" in batt or not d["bateria"]
    d["sistema"] = "macOS " + platform.mac_ver()[0]
    d["modelo"] = _ejecutar(["sysctl", "-n", "hw.model"]).strip()
    return d


def datos() -> dict:
    if SYSTEM == "windows":
        return datos_windows()
    if SYSTEM == "darwin":
        return datos_mac()
    return datos_linux()


# ------------------------------------------------------------------------------------------- qué se puede y qué falta
def _gb(x) -> float:
    try:
        return float(x or 0) / GB
    except (TypeError, ValueError):
        return 0.0


def evaluar(d: dict, so: str | None = None) -> dict:
    """De los datos del equipo a una lista «para tontos»: cada punto con estado ok / aviso / falta.
    Devuelve también a qué sistemas se podría pasar (y por qué no a los otros)."""
    so = so or SYSTEM
    puntos: list[dict] = []

    def punto(estado: str, titulo: str, texto: str) -> None:
        puntos.append({"estado": estado, "titulo": titulo, "texto": texto})

    libre, ram = _gb(d.get("libre")), _gb(d.get("ram"))
    if libre >= ESPACIO_MIN_GB:
        punto("ok", "Espacio libre", f"{libre:.0f} GB libres (hacen falta unos {ESPACIO_MIN_GB}).")
    else:
        punto("falta", "Espacio libre", f"Solo {libre:.0f} GB libres: hace falta liberar hasta {ESPACIO_MIN_GB} GB "
                                        "para dejar preparado el sistema nuevo.")
    if d.get("bateria"):
        if d.get("enchufado"):
            punto("ok", "Cargador", "Enchufado.")
        else:
            punto("falta", "Cargador", "Enchúfalo al cargador: si se queda sin batería a mitad, el equipo no arranca.")
    if so == "darwin":
        chip = d.get("chip")
        nombre = {"apple": "chip de Apple (M1, M2…)", "t2": "Intel con chip T2", "intel": "Intel"}.get(chip, "Mac")
        punto("ok", "Tipo de Mac", nombre + ".")
        if d.get("cifrado"):
            punto("aviso", "Cifrado (FileVault)", "Está cifrado: al borrar, todo desaparece al momento (no hay vuelta atrás "
                                                  "salvo la copia).")
        destinos = {"macos": "Reinstalar macOS" + (" (pedirá la contraseña del propietario del Mac)" if chip == "apple" else "")
                    + ". Al final alguien tiene que hacer la configuración inicial del Mac."}
        no = {"windows": "Los Mac con chip de Apple no pueden tener Windows (solo en una máquina virtual)." if chip == "apple"
              else "Windows en un Mac Intel se pone con el asistente Boot Camp de Apple, a mano.",
              "linux": "Linux en un Mac necesita que alguien esté delante (Apple lo exige para cambiar la seguridad de arranque)."}
    else:
        if d.get("uefi"):
            punto("ok", "Arranque moderno (UEFI)", "Sí.")
        else:
            punto("falta", "Arranque moderno (UEFI)", "Este equipo arranca a la antigua (BIOS/Legacy): la reinstalación a "
                                                     "distancia necesita UEFI.")
        punto("ok" if d.get("secure_boot") else "aviso", "Arranque seguro (Secure Boot)",
              "Encendido: se usan solo programas firmados." if d.get("secure_boot")
              else "Apagado. Funciona igual, pero Windows 11 lo necesita encendido.")
        tpm2 = bool(d.get("tpm")) and str(d.get("tpm_version", "")).startswith("2")
        cif = str(d.get("cifrado") or "")
        if cif and cif not in ("Off", "0"):
            punto("aviso", "Disco cifrado (" + ("BitLocker" if so == "windows" else cif) + ")",
                  "Se pausará el cifrado solo antes de reiniciar, y la clave de recuperación se guardará antes en OCTOPUS.")
        esp = _gb(d.get("esp"))
        if esp:
            punto("ok" if esp >= 0.09 else "aviso", "Partición de arranque", f"{esp * 1024:.0f} MB.")
        if so == "linux" and d.get("fs") == "ext4":
            punto("aviso", "Sistema de archivos ext4", "No se puede hacer hueco en marcha: el sistema nuevo se preparará "
                                                         "desde el espacio libre o desde un rescate en memoria.")
        if d.get("cable"):
            punto("ok", "Cable de red", "Tiene tarjeta de red por cable.")
        elif d.get("cable_mal"):
            punto("aviso", "Cable de red", f"Tiene tarjeta por cable ({d['cable_mal']}), pero Windows dice que no funciona "
                                           "(le falta el controlador o está apagada en la BIOS). No pasa nada: todo se "
                                           "descarga antes de reiniciar, por Wi-Fi.")
        else:
            punto("aviso", "Cable de red", "No se ve tarjeta por cable. No pasa nada: todo se descarga antes de reiniciar, por Wi-Fi.")
        win11 = d.get("uefi") and tpm2 and d.get("secure_boot") and ram >= RAM_WIN11_GB
        if so == "linux":
            lic = ("La BIOS trae clave de Windows: se activa solo." if d.get("clave_bios")
                   else "Este equipo no trae clave de Windows en la BIOS: hará falta una licencia.")
        else:
            lic = "Se activa solo con su licencia (la misma edición)."
        destinos = {}
        if d.get("uefi"):
            destinos["windows"] = ("Windows 11. " if win11 else "Windows 10 (para Windows 11 le falta: " + ", ".join(
                x for x, ok in (("chip TPM 2.0", tpm2), ("Secure Boot", d.get("secure_boot")),
                                (f"{RAM_WIN11_GB} GB de memoria", ram >= RAM_WIN11_GB)) if not ok) + "). ") + lic
            destinos["linux"] = "Linux (Ubuntu, Debian, Fedora…)" + (" o Linux y Windows a la vez." if so == "windows" else ".")
        punto("ok" if tpm2 else "aviso", "Chip de seguridad (TPM 2.0)", "Sí." if tpm2 else "No: Windows 11 lo necesita.")
        if ram < RAM_MIN_GB:
            punto("falta", "Memoria", f"{ram:.1f} GB: muy poca para instalar un sistema nuevo.")
        else:
            punto("ok", "Memoria", f"{ram:.1f} GB.")
        no = {"macos": "macOS solo se puede poner en un Mac (lo dice la licencia de Apple)."}
    listo = not any(p["estado"] == "falta" for p in puntos) and bool(destinos)
    if so == "darwin":
        capacidades = {"so": "macos", "uefi": True, "tpm2": False, "secure_boot": False,
                       "ram_gb": round(ram, 1), "win11": False,
                       "arquitectura": str(d.get("arquitectura") or "").lower(),
                       "chip": str(d.get("chip") or "")}
    else:
        capacidades = {"so": "windows" if so == "windows" else "linux",
                       "uefi": bool(d.get("uefi")), "tpm2": bool(tpm2),
                       "secure_boot": bool(d.get("secure_boot")),
                       "ram_gb": round(ram, 1), "win11": bool(win11),
                       "arquitectura": str(d.get("arquitectura") or "").lower()}
    return {"listo": listo, "puntos": puntos, "destinos": destinos, "no_se_puede": no,
            "capacidades": capacidades,
            "equipo": " ".join(x for x in (d.get("fabricante"), d.get("modelo")) if x) or "",
            "sistema": d.get("sistema", "")}


def comprobar() -> dict:
    """Lo que pide el panel («¿está listo para reinstalar?»). Solo lee: no cambia nada del equipo."""
    try:
        d = datos()
    except Exception as exc:     # nunca romper el agente por esto
        return {"status": "error", "message": f"No se pudo mirar el equipo: {exc}"}
    return dict(evaluar(d), status="success")


if __name__ == "__main__":
    print(json.dumps(comprobar(), indent=2, ensure_ascii=False))

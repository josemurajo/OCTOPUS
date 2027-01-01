#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026-2027 José Murillo Rajo · OCTOPUS Zero-Touch (ver LICENSE y NOTICE)
"""
OCTOPUS - Recuperar la «imagen de disco» de Windows a distancia, sin nadie delante (diseño: revisión 15 de
Antigravity, 01/01/2027; el WinRE del HP 650 de pruebas tiene wbadmin con «start sysrecovery», cliente de carpetas
y el controlador de la tarjeta de cable).

Con Windows arrancado y como SYSTEM:
  1. Comprueba requisitos (WinRE activo, cargador, cable de red si la imagen está en red, BitLocker, la imagen).
  2. Copia Winre.wim y boot.sdi a C:\\Recovery\\OctopusWinRE\\ (solo SYSTEM y Administradores pueden entrar).
  3. Monta esa COPIA (nunca el WinRE de Windows), le mete winpeshl.ini + octopus_recuperar.cmd y la desmonta.
     El guion espera a la red, comprueba la imagen ANTES de tocar el disco (si no la ve, vuelve a Windows intacto)
     y solo entonces lanza «wbadmin start sysrecovery -quiet». Va dejando su estado en la carpeta de la imagen.
  4. Crea una entrada de arranque propia de UN SOLO USO (bcdedit /bootsequence), sin tocar la de Windows.
  5. Reinicia con un minuto de aviso.
Al arrancar otra vez Windows, el agente llama a limpiar(): borra la entrada de arranque y la carpeta temporal.
Si la imagen se recupera, la carpeta temporal (y con ella la contraseña) desaparece: C: queda como el día de la
imagen. Y el panel cambia la contraseña de la carpeta del servidor al terminar.
"""
from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

SYSTEM = platform.system().lower()
DIR_TEMP = Path(os.environ.get("SystemDrive", "C:") + "\\") / "Recovery" / "OctopusWinRE"
_RE_GUID = re.compile(r"\{[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\}")
_RE_VERSION = re.compile(r"^\d{1,2}/\d{1,2}/\d{4}-\d{1,2}:\d{2}$")
_RE_MAQUINA = re.compile(r"^[A-Za-z0-9._-]{1,63}$")
_RE_RUN_ID = re.compile(r"^[A-Za-z0-9_-]{4,64}$")
_RE_DESTINO = re.compile(r"^(?:[A-Za-z]:\\?|\\\\[A-Za-z0-9._-]+\\[A-Za-z0-9._ $-]+(?:\\[A-Za-z0-9._ $-]+)*)$")
_RE_PROHIBIDO_CMD = re.compile(r'[\r\n"\x00]')


def _run(cmd: list[str], timeout: int = 600, ocultar: str = "") -> subprocess.CompletedProcess:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=timeout,
                           stdin=subprocess.DEVNULL, creationflags=0x08000000 if os.name == "nt" else 0)
        if ocultar:
            r = subprocess.CompletedProcess(cmd, r.returncode, (r.stdout or "").replace(ocultar, "***"),
                                            (r.stderr or "").replace(ocultar, "***"))
        return r
    except (OSError, subprocess.TimeoutExpired) as exc:
        return subprocess.CompletedProcess(cmd, 1, "", str(exc))


def extraer_guid(texto: str) -> str:
    m = _RE_GUID.search(texto or "")
    return m.group(0) if m else ""


def parsear_reagentc(salida: str) -> dict:
    """Lee la salida de `reagentc /info` (en español o en inglés)."""
    activo = bool(re.search(r":\s*(Enabled|Habilitado)\b", salida or "", re.I))
    m_ruta = re.search(r"(\\\\\?\\GLOBALROOT\\[^\r\n]+|[A-Za-z]:\\[^\r\n]*Recovery[^\r\n]*)", salida or "", re.I)
    ruta = m_ruta.group(1).strip().rstrip("\\") if m_ruta else ""
    return {"activo": activo, "ruta": ruta}


def generar_winpeshl() -> str:
    """Windows\\System32\\winpeshl.ini: al arrancar la copia de WinRE, en vez de su menú, nuestro guion."""
    return "[LaunchApps]\r\n%SYSTEMROOT%\\System32\\cmd.exe, /c X:\\Windows\\System32\\octopus_recuperar.cmd\r\n"


def _validar_texto_cmd(valor: str, nombre: str) -> str:
    if _RE_PROHIBIDO_CMD.search(valor):
        raise ValueError(f"{nombre} contiene caracteres que no se pueden usar en el guion de recuperación")
    if not valor.isascii():
        raise ValueError(f"{nombre} solo puede llevar caracteres ASCII en el guion de recuperación")
    return valor.replace("%", "%%")


def generar_cmd(version: str, destino: str, maquina: str, run_id: str,
                usuario: str = "", clave: str = "", recrear_discos: bool = False) -> str:
    """El guion X:\\Windows\\System32\\octopus_recuperar.cmd (solo texto: se prueba sin ejecutar nada)."""
    version = (version or "").strip()
    destino = (destino or "").strip().rstrip("\\")
    maquina = (maquina or "").strip()
    run_id = (run_id or "").strip()
    if not _RE_VERSION.match(version):
        raise ValueError("Versión de imagen no válida (se esperaba MM/DD/AAAA-HH:MM)")
    if not _RE_DESTINO.match(destino):
        raise ValueError("Destino de imagen no válido")
    if not _RE_MAQUINA.match(maquina):
        raise ValueError("Nombre de equipo no válido")
    if not _RE_RUN_ID.match(run_id):
        raise ValueError("Identificador de recuperación no válido")
    es_red = destino.startswith("\\\\")
    usr_e = _validar_texto_cmd(usuario or "", "El usuario")
    clv_e = _validar_texto_cmd(clave or "", "La contraseña")
    recrear = " -recreateDisks" if recrear_discos else ""

    lineas = [
        "@echo off",
        "setlocal DisableDelayedExpansion",
        f"set OCT_VER={version}",
        f"set OCT_MAQ={maquina}",
        f"set OCT_RUN={run_id}",
        "set OCT_LOCAL_LOG=X:\\oct_wb.log",
        "echo === OCTOPUS recuperacion de imagen %OCT_RUN% === > %OCT_LOCAL_LOG%",
        "wpeinit >> %OCT_LOCAL_LOG% 2>&1",
    ]
    if es_red:
        net_cmd = (f'net use "{destino}" "{clv_e}" /user:"{usr_e}"' if usr_e else f'net use "{destino}"')
        lineas += [
            "wpeutil InitializeNetwork >> %OCT_LOCAL_LOG% 2>&1",
            f'set "OCT_DEST={destino}"',
            "set OCT_OK_RED=0",
            "for /L %%i in (1,1,15) do (",
            f"  {net_cmd} >> %OCT_LOCAL_LOG% 2>&1 && (set OCT_OK_RED=1& goto :red_ok)",
            "  ping -n 4 127.0.0.1 >nul",
            ")",
            ":red_ok",
            'if not "%OCT_OK_RED%"=="1" (',
            "  call :escribir_local ERROR sin_red_o_sin_permiso",
            "  goto :fin",
            ")",
            'set "OCT_RLOG=%OCT_DEST%\\octopus_recuperacion_%OCT_MAQ%.log"',
            'echo OCTOPUS_ESTADO=%OCT_RUN% WINRE_INICIO >> "%OCT_RLOG%"',
        ]
    else:
        # en WinRE las letras de los discos USB pueden cambiar: se busca WindowsImageBackup\<equipo> de C a Z
        lineas += [
            'set "OCT_DEST="',
            "for %%d in (C D E F G H I J K L M N O P Q R S T U V W X Y Z) do (",
            '  if exist "%%d:\\WindowsImageBackup\\%OCT_MAQ%\\Catalog\\GlobalCatalog" set "OCT_DEST=%%d:"',
            ")",
            'if "%OCT_DEST%"=="" (',
            "  call :escribir_local ERROR disco_usb_no_encontrado",
            "  goto :fin",
            ")",
            'set "OCT_RLOG=%OCT_DEST%\\octopus_recuperacion_%OCT_MAQ%.log"',
            'echo OCTOPUS_ESTADO=%OCT_RUN% WINRE_INICIO >> "%OCT_RLOG%"',
        ]
    lineas += [
        # ANTES de tocar el disco: si no está el catálogo o la versión, se vuelve a Windows sin tocar nada
        'if not exist "%OCT_DEST%\\WindowsImageBackup\\%OCT_MAQ%\\Catalog\\GlobalCatalog" (',
        '  echo OCTOPUS_ESTADO=%OCT_RUN% ERROR falta_catalogo >> "%OCT_RLOG%"',
        "  call :escribir_local ERROR falta_catalogo",
        "  goto :desconectar",
        ")",
        'wbadmin get versions -backupTarget:"%OCT_DEST%" -machine:"%OCT_MAQ%" | findstr /C:"%OCT_VER%" >nul 2>&1',
        "if errorlevel 1 (",
        '  echo OCTOPUS_ESTADO=%OCT_RUN% ERROR version_no_encontrada >> "%OCT_RLOG%"',
        "  call :escribir_local ERROR version_no_encontrada",
        "  goto :desconectar",
        ")",
        'echo OCTOPUS_ESTADO=%OCT_RUN% RESTAURANDO >> "%OCT_RLOG%"',
        f'wbadmin start sysrecovery -version:"%OCT_VER%" -backupTarget:"%OCT_DEST%" -machine:"%OCT_MAQ%"'
        f'{recrear} -quiet >> %OCT_LOCAL_LOG% 2>&1',
        "set OCT_RC=%errorlevel%",
        'type %OCT_LOCAL_LOG% >> "%OCT_RLOG%" 2>nul',
        'if "%OCT_RC%"=="0" (',
        '  echo OCTOPUS_ESTADO=%OCT_RUN% OK >> "%OCT_RLOG%"',
        "  call :escribir_local OK",
        ") else (",
        '  echo OCTOPUS_ESTADO=%OCT_RUN% ERROR rc=%OCT_RC% >> "%OCT_RLOG%"',
        "  call :escribir_local ERROR rc_%OCT_RC%",
        ")",
        ":desconectar",
    ]
    if es_red:
        lineas.append(f'net use "{destino}" /delete /y >nul 2>&1')
    lineas += [
        ":fin",
        "wpeutil reboot",
        "exit /b 0",
        ":escribir_local",
        "for %%d in (C D E F G H) do (",
        '  if exist "%%d:\\ProgramData\\Octopus" echo OCTOPUS_ESTADO=%OCT_RUN% %1 %2 > '
        '"%%d:\\ProgramData\\Octopus\\recuperacion_imagen_resultado.txt"',
        ")",
        "exit /b 0",
    ]
    return "\r\n".join(lineas) + "\r\n"


def _localizar_boot_sdi(carpeta_winre: str) -> str:
    sysroot = os.environ.get("SystemRoot", r"C:\Windows")
    for cand in (os.path.join(carpeta_winre, "boot.sdi"),
                 os.path.join(sysroot, "System32", "boot.sdi"),
                 os.path.join(sysroot, "Boot", "DVD", "EFI", "boot.sdi"),
                 os.path.join(sysroot, "Boot", "PXE", "boot.sdi")):
        if os.path.exists(cand):
            return cand
    return ""


def _estado_equipo_para_recuperar(destino: str) -> dict:
    """Arranque UEFI o BIOS, cargador enchufado, cable de red con enlace, BitLocker y sitio libre en C:."""
    ps = r"""
$ErrorActionPreference = 'SilentlyContinue'
$r = @{}
try { Add-Type -Namespace OctR -Name Fw -MemberDefinition '[DllImport("kernel32.dll")] public static extern bool GetFirmwareType(out int t);'
      $ft = 0; $r.uefi = ([OctR.Fw]::GetFirmwareType([ref]$ft) -and $ft -eq 2) } catch { $r.uefi = $true }
$bat = @(Get-CimInstance Win32_Battery)
$r.enchufado = if ($bat.Count) { [bool]($bat | ? { $_.BatteryStatus -in 2,6,7,8,9 }) } else { $true }
$cab = @(Get-NetAdapter | ? { $_.HardwareInterface -and $_.MediaType -eq '802.3' -and $_.Status -eq 'Up' -and $_.InterfaceDescription -notmatch 'Wi-?Fi|Wireless|802\.11|Bluetooth|Virtual|VirtualBox|Hyper-V|VMware' })
$r.cable_activo = $cab.Count -gt 0
$b = Get-BitLockerVolume -MountPoint $env:SystemDrive
$r.bitlocker = if ($b) { [string]$b.ProtectionStatus } else { 'Off' }
$r.libre_gb = [math]::Round((Get-PSDrive ($env:SystemDrive.TrimEnd(':'))).Free / 1GB, 1)
$r | ConvertTo-Json -Compress
"""
    r = _run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], timeout=60)
    try:
        d = json.loads((r.stdout or "").strip().splitlines()[-1])
    except (ValueError, IndexError):
        d = {}
    re_info = parsear_reagentc(_run(["reagentc", "/info"], timeout=60).stdout or "")
    d["winre_activo"] = re_info["activo"]
    d["winre_ruta"] = re_info["ruta"]
    d["es_red"] = str(destino).startswith("\\\\")
    return d


def _exportar_drivers_red_terceros(carpeta: Path) -> bool:
    """Controladores (ya firmados) de las tarjetas de cable, por si el WinRE de este equipo no los trae."""
    ps = r"""
$ErrorActionPreference = 'SilentlyContinue'
$infs = @(Get-CimInstance Win32_PnPSignedDriver |
  ? { $_.DeviceClass -eq 'NET' -and $_.InfName -like 'oem*.inf' -and $_.DeviceName -notmatch 'Wi-?Fi|Wireless|Bluetooth|Virtual|Hyper-V|WAN Miniport' } |
  Select-Object -ExpandProperty InfName -Unique)
$infs -join "`n"
"""
    r = _run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], timeout=60)
    infs = [x.strip() for x in (r.stdout or "").splitlines() if re.fullmatch(r"oem\d+\.inf", x.strip(), re.I)]
    if not infs:
        return False
    carpeta.mkdir(parents=True, exist_ok=True)
    ok = False
    for inf in infs[:6]:
        if _run(["pnputil", "/export-driver", inf, str(carpeta)], timeout=120).returncode == 0:
            ok = True
    return ok


def _bloquear_acl(carpeta: Path) -> None:
    _run(["icacls", str(carpeta), "/inheritance:r", "/grant:r",
          "*S-1-5-18:(OI)(CI)F", "*S-1-5-32-544:(OI)(CI)F", "/C", "/Q"], timeout=60)


def limpiar(state_dir: Path) -> dict | None:
    """Al arrancar el agente: quita la entrada de arranque temporal y la carpeta temporal, y lee el resultado."""
    if SYSTEM != "windows":
        return None
    pend = state_dir / "recuperar_imagen_pendiente.json"
    if pend.is_file():
        try:
            datos = json.loads(pend.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            datos = {}
        for clave in ("boot_guid", "sdi_guid"):
            g = str(datos.get(clave) or "")
            if _RE_GUID.fullmatch(g):
                _run(["bcdedit", "/delete", g, "/f"], timeout=60)
        try:
            pend.unlink()
        except OSError:
            pass
    if DIR_TEMP.exists():
        shutil.rmtree(DIR_TEMP, ignore_errors=True)
    res_f = state_dir / "recuperacion_imagen_resultado.txt"
    if res_f.is_file():
        try:
            txt = res_f.read_text(encoding="utf-8", errors="replace").strip()
            res_f.unlink()
            m = re.match(r"OCTOPUS_ESTADO=(\S+)\s+(\S+)(?:\s+(.*))?", txt)
            if m:
                return {"run_id": m.group(1), "estado": m.group(2), "detalle": (m.group(3) or "").strip()}
        except OSError:
            pass
    return None


def preparar_y_reiniciar(state_dir: Path, version: str, destino: str, run_id: str,
                         usuario: str = "", clave: str = "", recrear_discos: bool = False,
                         segundos_reinicio: int = 60) -> dict:
    """Prepara la copia de WinRE y la entrada de arranque de un solo uso, y programa el reinicio."""
    if SYSTEM != "windows":
        return {"status": "error", "message": "Solo en Windows."}
    import octopus_imagen as imi
    maquina = imi._maquina()
    try:
        script_cmd = generar_cmd(version, destino, maquina, run_id, usuario, clave, recrear_discos)
    except ValueError as exc:
        return {"status": "error", "message": str(exc)}

    est = _estado_equipo_para_recuperar(destino)
    if not est.get("winre_activo") or not est.get("winre_ruta"):
        return {"status": "error", "message": "El menú de recuperación de Windows (WinRE) no está activo en este equipo."}
    if not est.get("enchufado"):
        return {"status": "error", "message": "El portátil va con batería: enchúfalo al cargador antes de recuperar."}
    if est.get("es_red") and not est.get("cable_activo"):
        return {"status": "error", "message": "No hay cable de red conectado: la recuperación no puede usar el wifi."}
    if float(est.get("libre_gb") or 0) < 2.0:
        return {"status": "error", "message": "Hace falta al menos 2 GB libres en C: para prepararlo."}
    if str(est.get("bitlocker") or "").lower() not in ("", "off", "0"):
        return {"status": "error", "message": "BitLocker está encendido: hay que pausarlo antes (y guardar su clave) "
                                              "o el equipo se quedaría pidiéndola al arrancar."}
    vers = imi.versiones(destino, usuario or None, clave or None)
    if version not in vers:
        return {"status": "error", "message": f"No se encuentra la imagen {version} de {maquina} en {destino}."}
    wim_orig = os.path.join(est["winre_ruta"], "Winre.wim")
    if not os.path.exists(wim_orig):
        return {"status": "error", "message": f"No se puede leer {wim_orig}."}
    sdi_orig = _localizar_boot_sdi(est["winre_ruta"])
    if not sdi_orig:
        return {"status": "error", "message": "No se encuentra boot.sdi en el equipo."}

    limpiar(state_dir)
    DIR_TEMP.mkdir(parents=True, exist_ok=True)
    _bloquear_acl(DIR_TEMP)
    wim_copia = DIR_TEMP / "winre.wim"
    sdi_copia = DIR_TEMP / "boot.sdi"
    mnt = Path(tempfile.mkdtemp(prefix="oct_winre_mnt_"))
    drv_tmp = Path(tempfile.mkdtemp(prefix="oct_winre_drv_"))
    _bloquear_acl(mnt)
    montado = False
    boot_guid, sdi_guid = "", ""
    try:
        shutil.copy2(wim_orig, wim_copia)
        shutil.copy2(sdi_orig, sdi_copia)
        rm = _run(["dism", "/Mount-Wim", f"/WimFile:{wim_copia}", "/Index:1", f"/MountDir:{mnt}"], timeout=900)
        if rm.returncode != 0:
            raise RuntimeError("No se pudo abrir la copia de WinRE: " + (rm.stdout + rm.stderr)[-300:])
        montado = True
        if est.get("es_red") and _exportar_drivers_red_terceros(drv_tmp):
            # sin /ForceUnsigned: con Secure Boot solo valen controladores firmados
            _run(["dism", f"/Image:{mnt}", "/Add-Driver", f"/Driver:{drv_tmp}", "/Recurse"], timeout=900)
        sys32 = mnt / "Windows" / "System32"
        (sys32 / "winpeshl.ini").write_bytes(generar_winpeshl().encode("ascii"))
        (sys32 / "octopus_recuperar.cmd").write_bytes(script_cmd.encode("ascii", errors="replace"))
        if est.get("uefi", True):
            winload = (r"\windows\system32\boot\winload.efi"
                       if (sys32 / "boot" / "winload.efi").is_file() else r"\windows\system32\winload.efi")
        else:
            winload = (r"\windows\system32\boot\winload.exe"
                       if (sys32 / "boot" / "winload.exe").is_file() else r"\windows\system32\winload.exe")
        ru = _run(["dism", "/Unmount-Wim", f"/MountDir:{mnt}", "/Commit"], timeout=900)
        if ru.returncode != 0:
            raise RuntimeError("No se pudo guardar la copia de WinRE: " + (ru.stdout + ru.stderr)[-300:])
        montado = False

        unidad = os.environ.get("SystemDrive", "C:")
        r_sdi = _run(["bcdedit", "/create", "/d", "OCTOPUS Ramdisk", "/device"], timeout=60)
        sdi_guid = extraer_guid(r_sdi.stdout)
        if r_sdi.returncode != 0 or not sdi_guid:
            raise RuntimeError("bcdedit /create /device falló: " + (r_sdi.stdout + r_sdi.stderr)[-200:])
        for args in (["bcdedit", "/set", sdi_guid, "ramdisksdidevice", f"partition={unidad}"],
                     ["bcdedit", "/set", sdi_guid, "ramdisksdipath", r"\Recovery\OctopusWinRE\boot.sdi"]):
            rr = _run(args, timeout=60)
            if rr.returncode != 0:
                raise RuntimeError("bcdedit (sdi) falló: " + (rr.stdout + rr.stderr)[-200:])
        r_boot = _run(["bcdedit", "/create", "/d", "OCTOPUS Recuperacion de imagen", "/application", "osloader"],
                      timeout=60)
        boot_guid = extraer_guid(r_boot.stdout)
        if r_boot.returncode != 0 or not boot_guid:
            raise RuntimeError("bcdedit /create osloader falló: " + (r_boot.stdout + r_boot.stderr)[-200:])
        ram = f"ramdisk=[{unidad}]\\Recovery\\OctopusWinRE\\winre.wim,{sdi_guid}"
        for args in (["bcdedit", "/set", boot_guid, "device", ram],
                     ["bcdedit", "/set", boot_guid, "osdevice", ram],
                     ["bcdedit", "/set", boot_guid, "path", winload],
                     ["bcdedit", "/set", boot_guid, "systemroot", r"\windows"],
                     ["bcdedit", "/set", boot_guid, "detecthal", "Yes"],
                     ["bcdedit", "/set", boot_guid, "winpe", "Yes"],
                     ["bcdedit", "/set", boot_guid, "nx", "OptIn"],
                     ["bcdedit", "/bootsequence", boot_guid]):
            rr = _run(args, timeout=60)
            if rr.returncode != 0:
                raise RuntimeError("bcdedit (arranque) falló: " + (rr.stdout + rr.stderr)[-200:])
        state_dir.mkdir(parents=True, exist_ok=True)
        (state_dir / "recuperar_imagen_pendiente.json").write_text(
            json.dumps({"run_id": run_id, "boot_guid": boot_guid, "sdi_guid": sdi_guid, "version": version}),
            encoding="utf-8")
        seg = max(15, min(300, int(segundos_reinicio)))
        rs = _run(["shutdown", "/r", "/t", str(seg), "/c",
                   f"OCTOPUS: recuperando la imagen de disco en {seg} s. Guarda lo que tengas abierto."], timeout=30)
        if rs.returncode != 0:
            raise RuntimeError("No se pudo programar el reinicio: " + (rs.stdout + rs.stderr)[-200:])
        return {"status": "success", "run_id": run_id, "version": version, "maquina": maquina,
                "message": f"Listo: el equipo se reinicia en {seg} s para recuperar la imagen {version}."}
    except Exception as exc:
        if montado:
            _run(["dism", "/Unmount-Wim", f"/MountDir:{mnt}", "/Discard"], timeout=600)
        for g in (boot_guid, sdi_guid):
            if g:
                _run(["bcdedit", "/delete", g, "/f"], timeout=60)
        try:
            (state_dir / "recuperar_imagen_pendiente.json").unlink()
        except OSError:
            pass
        shutil.rmtree(DIR_TEMP, ignore_errors=True)
        return {"status": "error", "message": str(exc)}
    finally:
        shutil.rmtree(mnt, ignore_errors=True)
        shutil.rmtree(drv_tmp, ignore_errors=True)

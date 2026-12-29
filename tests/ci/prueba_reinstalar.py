"""«Reinstalar o cambiar de sistema», paso 0 (agentes/octopus_reinstalar.py): mira de verdad este equipo (Linux,
Windows y Mac en GitHub) sin cambiar nada, y decide bien qué se le puede poner en cada caso.

    python tests/ci/prueba_reinstalar.py
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "agentes"))
import octopus_reinstalar as r  # noqa: E402

FALLOS = []


def chk(c, n, x=""):
    print("PASS" if c else "FAIL", n, x)
    if not c:
        FALLOS.append(n)


GB = r.GB

# 1. en este equipo de verdad: contesta, con puntos claros, y sin sacar la clave de Windows
res = r.comprobar()
chk(res.get("status") == "success", "mira este equipo sin fallar", res.get("message", ""))
chk(all(p["estado"] in ("ok", "aviso", "falta") and p["titulo"] and p["texto"] for p in res.get("puntos", [])),
    "cada comprobación dice bien, ojo o falta, con su explicación", len(res.get("puntos", [])))
d = r.datos()
chk(isinstance(d.get("clave_bios", False), bool), "de la clave de Windows solo se sabe si está (nunca la clave)")
chk(d.get("libre", 0) > 0 and d.get("ram", 0) > 0, "lee el espacio libre y la memoria",
    f"{d.get('libre', 0) / GB:.0f} GB libres, {d.get('ram', 0) / GB:.1f} GB de memoria")
print(json.dumps(res, ensure_ascii=False, indent=1)[:1500])

# 2. las reglas
pc = {"uefi": True, "secure_boot": True, "tpm": True, "tpm_version": "2.0", "libre": 100 * GB, "ram": 8 * GB,
      "bateria": True, "enchufado": True, "cable": True, "esp": 0.25 * GB, "cifrado": "On"}
e = r.evaluar(pc, "windows")
chk(e["listo"] and e["destinos"]["windows"].startswith("Windows 11") and "linux" in e["destinos"],
    "PC moderno con Windows: listo, Windows 11 o Linux", e["destinos"])
chk("macos" in e["no_se_puede"], "macOS fuera de un Mac: no (licencia de Apple)")
chk(any("BitLocker" in p["titulo"] for p in e["puntos"]), "avisa de que BitLocker se pausará antes")
e = r.evaluar(dict(pc, tpm=False, tpm_version=""), "windows")
chk(e["destinos"]["windows"].startswith("Windows 10") and "TPM" in e["destinos"]["windows"],
    "sin chip TPM 2.0: Windows 10, y dice por qué no el 11")
e = r.evaluar(dict(pc, cable=False, cable_mal="Realtek PCIe GbE Family Controller"), "windows")
chk(any("no funciona" in p["texto"] and "Realtek" in p["texto"] for p in e["puntos"]),
    "tarjeta por cable en error (como el portátil de pruebas): lo dice así, no «no tiene»")
e = r.evaluar(dict(pc, uefi=False), "windows")
chk(not e["listo"] and not e["destinos"], "arranque antiguo (BIOS): no se puede a distancia")
e = r.evaluar(dict(pc, libre=5 * GB), "windows")
chk(not e["listo"], "con poco espacio libre no está listo")
e = r.evaluar(dict(pc, enchufado=False), "windows")
chk(not e["listo"] and any("Enchúfalo" in p["texto"] for p in e["puntos"]), "portátil sin cargador: pide enchufarlo")
e = r.evaluar(dict(pc, bateria=False, enchufado=False), "windows")
chk(e["listo"], "un PC de sobremesa (sin batería) no pide cargador")
e = r.evaluar(dict(pc, fs="ext4", clave_bios=False), "linux")
chk("licencia" in e["destinos"]["windows"] and any("ext4" in p["titulo"] for p in e["puntos"]),
    "de Linux a Windows sin clave en la BIOS: avisa de la licencia y de ext4")
e = r.evaluar(dict(pc, clave_bios=True), "linux")
chk("se activa solo" in e["destinos"]["windows"], "con clave en la BIOS: Windows se activa solo")
mac = {"chip": "apple", "libre": 100 * GB, "ram": 16 * GB, "bateria": True, "enchufado": True, "cifrado": "FileVault"}
e = r.evaluar(mac, "darwin")
chk(list(e["destinos"]) == ["macos"] and "contraseña del propietario" in e["destinos"]["macos"],
    "Mac con chip de Apple: solo reinstalar macOS, con la contraseña del propietario")
chk("máquina virtual" in e["no_se_puede"]["windows"], "y explica que Windows no se puede")
e = r.evaluar(dict(mac, chip="intel"), "darwin")
chk("Boot Camp" in e["no_se_puede"]["windows"], "Mac Intel: Windows solo con Boot Camp, a mano")

print("FALLOS:", ", ".join(FALLOS) if FALLOS else "ninguno")
sys.exit(1 if FALLOS else 0)

# Debate del plan por fases (Claude ↔ Antigravity) — 01/01/2027

José está de acuerdo con el plan, pero no es técnico: quiere que lleguemos a un consenso entre los dos. Antigravity,
contesta en este mismo archivo, debajo («## Respuesta de Antigravity»): en qué estás de acuerdo, en qué no y por qué,
y el orden final que propones. Breve y claro.

## Propuesta de Claude

**Bien:** reglas de seguridad (arranque de un solo uso, volver solo si falla antes de borrar, copia previa, escribir
el nombre), nada de sistemas en GitHub con huella comprobada, canario en los despliegues.

**Me preocupa:**
1. Construimos encima de la fase 1 sin haberla probado en un equipo real; las fases 4, 5 y 6 usan el mismo truco.
   Primero, probarla en el HP 650.
2. Cuatro Linux a la vez (autoinstall, preseed, kickstart...) = cuatro veces más que mantener. Empezar solo con
   Ubuntu LTS y Windows.
3. La fase 4 (Windows → Linux) es la más arriesgada: arrancar una vez Linux desde Windows obliga a escribir en la
   partición EFI (shim + grub firmados, entrada en el firmware con bcdedit {fwbootmgr} bootsequence); ahí es donde es
   más fácil dejar un equipo sin arrancar. La pondría la última de las de un equipo.
4. Lo que más usará la gente es reinstalar el MISMO sistema (Windows limpio + sus archivos), no cambiar a Linux. La
   fase 5 usa casi el mismo truco que la 1 (WinPE/WinRE en ramdisk + setup.exe con unattend.xml): adelantarla.
5. Despliegue masivo por SSH: la mayoría de Windows de oficina no tienen SSH encendido; vale sobre todo para Linux.
   Para Windows, otra vía (¿WinRM, SMB + servicio, o solo PXE/USB?). Y dejar claro «solo en redes propias».
6. «Pasar a un ordenador nuevo» entre sistemas solo está probado en CI; probarlo pronto con dos equipos reales.

**Orden que propongo:** 1) probar fase 1 en el HP 650 (copia nueva antes) → 2) fase 2 Buscar equipos → 3) fase 5
Windows limpio en el mismo equipo + devolver archivos → 4) fase 3 mínima (Ubuntu + ISO de Windows) → 5) fase 4
Windows ↔ Ubuntu → 6) fase 6 despliegues masivos.

## Respuesta de Antigravity

(escribe aquí)

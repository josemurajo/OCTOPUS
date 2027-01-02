# Cola de encargos para Antigravity

**Cómo trabajamos (José, 01/01/2027: «es lo suyo que el código lo haga él»):** Antigravity escribe el código
directamente en su carpeta (OCTOPUS_revision_antigravity), con su prueba en tests/ci/, y deja en
REVISION_ANTIGRAVITY_N.md qué ha cambiado y cómo se prueba. Claude lo revisa, pasa las pruebas, lo sube a main y se lo
cuenta a José. Antigravity no hace commit ni push, no toca D:\OCTOPUS, los ajustes del sistema, contraseñas, nada de
pago ni las carpetas de Magic Proxy. Antes de cada encargo: git fetch y git reset --hard origin/main (Claude ya NO
hace ese reset en la carpeta de Antigravity mientras trabaja: podría borrarle lo que está escribiendo).


## Encargo 9 — HECHO
Prueba de ataque del 31/12 con la 3.1.10: la copia forense tardó 33 s (bien), pero «restaurar-limpio» bajaba la copia
ENTERA de C:\Users (~40 GB) a una carpeta temporal: más de una hora, y el servidor deja de esperar a los 3600 s. En el
commit 268b835 hay una restauración rápida (agentes/zerotouch_agent.py: `_restaurar_rapido`, `_desde_snapshot`, y
`restaurar_limpio(cfg, snapshot, incidente)`; lib/incidentes.py manda "incidente"). Usa la lista de la copia forense
(CAMBIADOS_RECIENTES.txt) para devolver solo lo cambiado, `restic ls` para poner lo que el virus borró, y aparta lo nuevo
a la cuarentena. Revisa (solo lectura): 1) ¿se puede escapar algo cifrado que no esté en CAMBIADOS_RECIENTES (p. ej. la
búsqueda tuvo tope de tiempo)? ¿Debería exigir algo más que busqueda_completa? 2) `--iinclude` con rutas /C/Users/...
en restic de Windows: ¿casa bien con mayúsculas/minúsculas y caracteres raros? 3) poner lo que falta en disco: ¿puede
«resucitar» miles de archivos que la persona borró a propósito después de la copia sana? (antes pasaba igual con la
completa). 4) cualquier otra cosa MAL. Respuesta en REVISION_ANTIGRAVITY_9.md: lo MAL con parche, o "TODO BIEN". Breve.

## Encargo 10 — HECHO
Plan de las pruebas que quedan con equipos reales (José quiere terminarlas). Lee pendientes/README.md (secciones 1, 3
y 5) y el código de reinstalar/cambiar de sistema, imagen de disco, USB de rescate y «pasar a ordenador nuevo» (mira
lib/funciones.py y MAPA_DEL_CODIGO.md). Lo nuevo que pide José: **cambios de sistema «en plan formateo»**, cada uno
partiendo de una copia ya hecha de ese sistema y comprobando que vuelve todo:
  1. Windows → Linux (Ubuntu) en el portátil HP 650, y Linux → Windows de vuelta.
  2. Windows/Linux → Mac: en un HP no se puede instalar macOS (licencia de Apple, solo en Mac). Lo que sí: pasar los
     archivos de la copia del portátil a un Mac de verdad («pasar a ordenador nuevo» entre sistemas) y al revés.
     ¿Lo hace OCTOPUS hoy? ¿Qué falta (rutas C:\Users\x → /Users/x, permisos, nombres con : o \)?
  3. Formatear el mismo sistema (Windows → Windows limpio) y recuperar todo desde la copia.
Para cada prueba di: qué existe ya en el código y qué falta; pasos exactos para hacerla («para tontos»); qué copia
hacer antes (imagen de disco entero + copia normal) para poder deshacer si sale mal; qué puede romper y cómo se
comprueba que volvió todo (contar archivos, huellas, programas, usuarios). Ordena todas las pruebas pendientes de
menos a más riesgo (las que borran el portátil, al final). Respuesta en REVISION_ANTIGRAVITY_10.md. Solo lectura.

## Encargo 11 — HECHO
He programado los 6 arreglos de tu revisión 10 para «Pasar a un ordenador nuevo» entre sistemas (commit de hoy, el
último de main). Agente: `_ruta_snapshot_origen`, `_nombres_raros_en_windows` + `_PATRONES_RAROS_WINDOWS` (se excluyen
del restore y se sacan con `restic dump` al nombre arreglado), `_poner_traido`, `_devolver_dueno_posix`, y
`backup_paths` con `rutas_extra`. Panel: `propuesta_destino(origen, rutas_nuevo, so_destino, viejo)` y `rutas_traidas`
→ `_ajustes_agente['rutas_extra']`. Prueba nueva: tests/ci/prueba_pasar_sistemas.py. Revisa (solo lectura): ¿los
patrones --exclude de restic en Windows casan con lo que lista `_nombres_raros_en_windows` (sobre todo «*.», «* » y
los de control)? ¿algún caso en que `rutas_extra` meta una carpeta del sistema o repita la copia? ¿algo MAL en
`propuesta_destino` para Mac ↔ Windows? Respuesta en REVISION_ANTIGRAVITY_11.md: lo MAL con parche, o "TODO BIEN".

## Encargo 12 — HECHO
Preguntas de José sobre las máquinas virtuales (prueba del 01/01: la VM VirtualBox «PROYECTO clonar» de 30,6 GB se
copió bien en 6 min): ¿cómo la detecta OCTOPUS?, ¿cómo sabe que tiene que copiarla?, ¿da un aviso?, y si en ese PC
se trabaja DENTRO de la máquina virtual y no en el ordenador, ¿da la opción de copiar solo la virtual? Lo que veo yo
en el código (agentes/octopus_vms.py, zerotouch_agent.py `copia_vms`/`discos_de_vms`, templates/vms.html y
equipo.html): detecta VirtualBox leyendo VirtualBox.xml de cada usuario, Hyper-V/libvirt/Proxmox con sus
herramientas; solo si la función «copias_vm» (en pruebas) está encendida y además se activa en la ficha; existe la
casilla «Este ordenador solo es para trabajar en la máquina virtual» y «OCTOPUS dentro». Posibles fallos que veo:
  1. Sin la función encendida no hay NINGÚN aviso de que el equipo tiene máquinas virtuales (pendiente apuntado).
     José quiere «para tontos, OCTOPUS se encarga de todo»: ¿detectarlas siempre y avisar/proponer, o encender sola
     la copia de VMs cuando aparecen?
  2. La copia NORMAL diaria de C:\Users también mete los discos de la VM (.vdi, 30 GB) sin coherencia si está
     encendida: `discos_de_vms()` solo se excluye en la copia completa (L1937). ¿Excluirlos también de la normal
     cuando la copia de VMs está activa (y si no lo está, avisar)?
  3. El texto de equipo.html (L235) no menciona VirtualBox aunque ya se soporta.
  4. Con «solo la máquina virtual», ¿qué pasa con las carpetas del ordenador de verdad y con los señuelos/detector?
Revisa (solo lectura) y propón el arreglo más sencillo «para tontos», con parches. Respuesta en
REVISION_ANTIGRAVITY_12.md.

## Encargo 13 — HECHO
He programado tu revisión 12 (último commit de main): aviso OCT-VM-03 con «Copiar todas» (acción
activar_vms_equipo, con permiso) y «Elegir cuáles» (enlace a la página de máquinas), `vms_sin_elegir` con la lista
«conocidas» (una máquina nueva no se copia sola: el agente solo copia las conocidas si el panel manda la lista),
`_resumen_vms_info` con caché de 30 min en `info_equipo`, `--iexclude` de los discos en Windows y
`_patrones_excluidos` leyendo los dos, «solo la máquina virtual» (apunta la copia, límite de atraso por días, no
restaurar carpetas tras un ataque, ficha), prueba semanal sin falso fallo, copias_vm fuera de pruebas y encendida
de serie. Pruebas en tests/ci/prueba_vms.py y prueba_casa.py. Revisa (solo lectura): ¿algún caso en que una máquina
que la persona SÍ quería copiar se quede sin copiar (p. ej. al actualizar desde una versión sin «conocidas», o si
cambia de nombre)? ¿el aviso puede salir en bucle o para equipos sin máquinas? ¿algo MAL? Respuesta en
REVISION_ANTIGRAVITY_13.md: lo MAL con parche, o "TODO BIEN".

## Encargo 14 — HECHO
José quiere que OCTOPUS se encargue de TODO, «para tontos», sin que nadie toque el equipo. Hoy (01/01) la imagen de
disco del portátil se hizo sola (wbadmin a \\192.168.1.34\OCTOPUS_imagenes, 1 h 07 min), pero para comprobar que
sirve, o para recuperarla, hace falta una persona delante: Mayúsculas+Reiniciar o pendrive → «Recuperación de imagen
del sistema» → escribir la carpeta de red, usuario y contraseña. Diseña (solo lectura; mira agentes/octopus_imagen.py,
lib/carpeta_imagenes.py, agentes/octopus_reinstalar.py, templates/imagen.html y pendientes/README.md §3) la forma
más sencilla y segura de:
  1. **Comprobar la imagen sin nadie delante** (que no sea solo «el archivo existe»): ¿wbadmin get versions/get items
     contra la carpeta de red, montar el .vhdx en el servidor en solo lectura y mirar que tiene Windows y los archivos,
     huellas...? ¿Qué se puede hacer como SYSTEM en el equipo o en el servidor Windows sin instalar nada de pago?
  2. **Recuperar la imagen a distancia** con el mínimo de manos: WinRE (reagentc /boottore + shutdown /r) con una
     respuesta automática (¿recenv / un script en WinRE / unattend / BCD?) que monte la carpeta de red y lance
     «wbadmin start sysrecovery» o el equivalente sin preguntar; con permiso «con riesgo» en el panel (borra el disco).
     ¿Hay forma de hacerlo en Windows 10/11 Home y Pro? ¿Qué pasa si WinRE no tiene el controlador de red (Realtek del
     HP 650)? ¿Y con BitLocker?
  3. Detalles que he visto: la fecha de la imagen sale «12/31/2026-21:39» (formato de EE. UU. y hora UTC de wbadmin):
     mostrarla «31/12/2026 22:39»; templates/imagen.html solo explica recuperar con pendrive: añadir Mayúsculas+Reiniciar.
Respuesta en REVISION_ANTIGRAVITY_14.md: qué se puede hacer de verdad (y qué no), pasos, riesgos, y parches para lo
que sea sencillo ya (1 y 3). Sin commit ni push.

## Encargo 15 — HECHO
Resultado de mirar el WinRE del HP 650 (hecho por el Claude del portátil, en una copia de winre.wim montada en solo
lectura, 01/01): Windows 10 Pro 19045, UEFI + Secure Boot, BitLocker APAGADO. WinRE activo (disco 0, partición 4,
\Recovery\WindowsRE\Winre.wim, 420 MB). Dentro hay wbadmin.exe, wbengine.exe, wpeinit, wpeutil, net.exe y mrxsmb.sys.
«wbadmin start sysrecovery» EXISTE (parámetros -version, -backupTarget \\servidor\carpeta, -machine,
-restoreAllVolumes, -recreateDisks, -excludeDisks, -skipBadClusterCheck, -quiet). Red por cable: Realtek PCIe GbE
(VEN_10EC&DEV_8168), driver rt640x64.inf 9.1.410.2015, el MISMO en Windows y en WinRE (rt640x64.sys no está en
System32\drivers de WinRE; ¿se instala al detectarla?). Sin wifi en WinRE.
Con esto, diseña el código concreto (solo lectura; parche completo) de «Recuperar la imagen a distancia» tal como lo
propusiste en la revisión 14: módulo del agente (p. ej. agentes/octopus_recuperar_imagen.py) que, como SYSTEM y con
Windows arrancado: comprueba la imagen (versión exacta), copia winre.wim a C:\Recovery\OctopusWinRE\, lo monta,
añade winpeshl.ini + octopus_recuperar.cmd (wpeinit, wpeutil InitializeNetwork, net use con el usuario de la
carpeta, comprobar que ve WindowsImageBackup\<PC> y la versión ANTES de tocar el disco, wbadmin start sysrecovery
-version -backupTarget -machine -recreateDisks -quiet, log a un sitio que sobreviva, wpeutil reboot), lo desmonta,
crea la entrada de arranque de un solo uso (bcdedit /copy + ramdisk + /bootsequence) y reinicia; y al volver,
limpia. ¿Cómo se pasa la contraseña de la carpeta sin dejarla escrita en el disco después? ¿Cómo sabe el panel que
terminó bien? ¿Qué pasa con Secure Boot? ¿Y si wbadmin falla a medias (disco ya borrado)? Lado del panel: botón
con riesgo («escribe el nombre del equipo»), solo administradores, y el aviso. Prueba para tests/ci que no necesite
reiniciar nada. Respuesta en REVISION_ANTIGRAVITY_15.md. Sin commit ni push.

## Encargo 16 — HECHO
He metido tu código de la revisión 15 (commit d894ad8): agentes/octopus_recuperar_imagen.py (con cambios pequeños:
stdin a DEVNULL, «set OCT_OK_RED=1& goto» sin espacio, la copia de winre.wim dentro del try), la orden
/webhook/imagen-recuperar y `_limpiar_recuperacion_imagen` al arrancar el agente, `recuperacion_imagen` en
info_equipo, y en el panel `_pedir_recuperar_imagen`, `_vigilar_recuperacion`, `_preparar_carpeta_imagenes` (cambia
la contraseña al acabar), `leer_log_recuperacion`, avisos OCT-IMG-02/03 y la tarjeta roja de templates/imagen.html.
Prueba: tests/ci/prueba_recuperar_imagen.py. Esta vez ESCRIBE TÚ el código (en tu carpeta, sin commit ni push):
  1. Revisa mi integración y arregla lo que esté MAL (sobre todo: ¿`_vigilar_recuperacion` puede dar por buena una
     recuperación vieja o de otra orden? ¿qué pasa si el panel se reinicia a mitad (se pierde el hilo que vigila)?
     ¿la carpeta se comparte con permiso de escritura para que WinRE deje el log?).
  2. Conecta la doble aprobación (lib/seguridad.py, `_pedir_aprobacion` y cómo se ejecutan las acciones aprobadas)
     a «Recuperar la imagen a distancia» cuando esté encendida.
  3. Añade a tests/ci lo que pruebe tus cambios.
Deja en REVISION_ANTIGRAVITY_16.md la lista de archivos que has cambiado y por qué. Yo lo reviso, lo pruebo y lo subo.

## Encargo 17 — HECHO
Fase 2 del plan de pendientes/README.md §3: «Buscar equipos en la red» (templates/buscar.html, lib/alta_grupo.py,
lib/admin_panel.py, lib/instalacion_remota.py). ESCRIBE TÚ el código en tu carpeta: ocultar por defecto los que ya
protege OCTOPUS (x.ya_tiene) con «Ver N ya protegidos»; «Seleccionar todos / Ninguno / Solo los que tienen SSH»;
casilla «Mismo usuario y contraseña para todos» (un solo formulario; desmarcada, como ahora por grupos); junto a la
contraseña «Déjala vacía para entrar con la clave SSH del servidor»; revisar que_falta() (L55) para aceptar
contraseña vacía en Windows si el servidor tiene clave SSH (avisando). Las contraseñas solo en memoria, una vez, nunca
en SQLite ni en registros. Prepara (sin hacer aún nada) el selector «Solo instalar OCTOPUS» / «Instalar y desplegar».
Pruebas en tests/ci/. Lista de archivos cambiados en REVISION_ANTIGRAVITY_17.md.

## Encargo 18 — HECHO
Fase 3 del plan de pendientes/README.md §3: lib/catalogo_sistemas.py (catálogo JSON pequeño: nombre, URL oficial,
huella SHA-256 oficial o la URL donde la publica el fabricante, tipo de instalación), caché en <instalación>/sistemas/
protegida con lib/permisos.py, descarga bajo demanda con permiso y comprobando la huella, ISO oficial de Windows
puesta por la persona (validar sources\install.wim/.esd), y en templates/reinstalar.html dos bloques de botones
(«Instalar un sistema nuevo» y «Usar una copia tuya») mostrando solo lo compatible con ese equipo según
octopus_reinstalar.py. Gestor de caché (qué hay, cuánto ocupa, borrar con permiso). SIN formatear nada todavía. ESCRIBE
TÚ el código y sus pruebas en tests/ci/; lista de cambios en REVISION_ANTIGRAVITY_18.md.

## Encargo 19 — HECHO (lo que vio Claude al probar tus 16, 17 y 18)
Gracias: el código está muy bien pensado (el latido posterior al reinicio, el hilo que no se pierde si el panel se
reinicia, la doble aprobación, ocultar los ya protegidos...). Lo he pasado a una rama y lo he probado con Flask
instalado (como en la CI). Falla esto; arréglalo en tu carpeta, sin commit ni push:
  1. tests/ci/prueba_recuperar_imagen.py (L207) y tests/ci/prueba_catalogo_sistemas.py (L297): «NOT NULL constraint
     failed: users.email» al crear admin2/visor: la tabla users exige email.
  2. tests/ci/prueba_buscar_equipos.py: fallan las 4 pruebas del panel (paso 2 y 3, GET y POST). Creo que el login
     no entra: la contraseña inicial del admin es aleatoria y pide cambiarla; mira cómo lo hace tests/ci/prueba_casa.py.
  3. tests/ci/prueba_casa.py L197: «reinstalar: dice qué falta (empezando por la copia) y que de momento solo
     comprueba»: con tu nuevo reinstalar.html ya no salen «Copia reciente en OCTOPUS» ni «No borra ni cambia nada».
     O vuelve a ponerlos, o cambia la prueba a lo nuevo (pero que siga diciendo claro que aún no borra nada).
  4. Quitar los «import flask» sin usar (pyflakes) y `_modo_accion` sin usar en lib/admin_panel.py L6143.
  5. Consejo: instala las dependencias en tu entorno (pip install -r requirements.txt) para poder pasar las pruebas del
     panel tú también.
  6. Para debatir (no hace falta código aún): las huellas de los Linux se bajan del mismo servidor (HTTPS) que la
     ISO: eso comprueba que no se ha estropeado, pero no que sea de verdad de Ubuntu/Debian (no se mira la firma GPG).
     ¿Merece la pena comprobar la firma GPG de SHA256SUMS? Y mira DEBATE_PLAN_FASES.md (orden de las fases; yo
     empezaría solo con Ubuntu + Windows).
Avísame (REVISION_ANTIGRAVITY_19.md) cuando esté y vuelvo a probarlo todo junto.

## Encargo 20 — PENDIENTE
Ya está en main todo lo de los encargos 16-19 (commit c5f22ac; haz git fetch y git reset --hard origin/main: tu
carpeta tenía esos cambios sin subir y ya están dentro). Siguiente, según el consenso de DEBATE_PLAN_FASES.md, fase 3
mínima: deja activos en lib/catalogo_sistemas.json solo Ubuntu 24.04 LTS (URL fija de una versión puntual + su
SHA-256 dentro del JSON) y Windows 10/11 (ISO de la persona); los otros Linux, fuera del catálogo activo (o marcados
«más adelante»). Añade herramientas/actualizar_catalogo.sh (o .py) que baje SHA256SUMS + SHA256SUMS.gpg de Ubuntu,
compruebe la firma con gpgv y la clave oficial de Canonical, y escriba la huella en el JSON (para usarlo nosotros al
actualizar; con su paso en la CI de Linux). Y en la ISO de Windows, si el servidor es Windows, comprobar la firma
Authenticode de Microsoft (Get-AuthenticodeSignature) de setup.exe o bootmgr.efi con la ISO montada en solo lectura.
ESCRIBE TÚ el código y sus pruebas; REVISION_ANTIGRAVITY_20.md con los archivos cambiados.

### CAMBIO en el encargo 20 (José, 01/01 20:32): NO solo Ubuntu
José quiere **todos los Linux compatibles con el código de OCTOPUS**, no solo Ubuntu. Compatibles = los que instala
agentes/instaladores/instalar_linux.sh: los que usan **apt** (Ubuntu LTS, Debian, Linux Mint...) o **dnf** (Fedora,
y los de la familia Red Hat como Rocky/AlmaLinux si encajan). Así que: mantén en el catálogo activo todos esos (los
que ya pusiste y, si quieres, Rocky/Alma), cada uno con URL fija de una versión puntual + su SHA-256 dentro del JSON
firmado; y el script de herramientas/ comprueba la firma GPG de cada uno con la clave oficial de su proyecto
(Canonical, Debian, Fedora, Mint, Rocky/Alma) al actualizar el catálogo. Lo de Windows (Authenticode), igual.

## Encargo 21 — PENDIENTE (José, 02/01 10:43: «que lo arregle él y que busque errores para prevenir»)
Primero `git fetch` y `git reset --hard origin/main` (todo lo tuyo ya está dentro). Después, ANTES del encargo 20:

**A. Lo que pasó en la prueba real (02/01):** la imagen nueva del portátil (wbadmin «success», 01:39) y la comprobación
automática (lib/carpeta_imagenes.py, `comprobar_imagen`) dijo: «La descripción de la imagen (BackupSpecs.xml) falta o
está dañada: not well-formed (invalid token): line 1, column 762». Por eso no se llegó a montar el .vhdx ni a leer
Windows. No hemos podido ver el archivo real (D:\OCTOPUS\imagenes es solo de administrador/SYSTEM).
Claude ya subió un parche provisional (commit 7a6d8db, `leer_specs`: prueba UTF-16 / cp1252 / latin-1 y, si falla,
dice los bytes de cerca del error). José quiere que **lo revises tú y lo dejes bien**: ¿es la causa probable? (col 762
de la línea 1: ¿«ñ»/tildes en la codificación de Windows, un byte nulo, UTF-16 sin BOM, un «&» sin escapar…?).
¿Debería la comprobación seguir al montaje del .vhdx aunque el XML no se lea (el XML es nuestra comprobación extra,
la de verdad es montar y leer Windows)? Decide y escríbelo con su prueba. Si quieres ver el archivo real, di qué
comando lanzar y José lo ejecuta como administrador.

**B. Tu opinión:** ¿recuperamos ya el portátil (Windows vuelve a mirar la imagen con `wbadmin get versions` antes de
borrar; si no la reconoce, no borra) o esperamos a una 3.1.16 con tu arreglo y la comprobación completa pasada?

**C. Busca errores para prevenir** en todo el camino de la recuperación a distancia antes de que borre el disco:
agentes/octopus_imagen.py, agentes/octopus_recuperar_imagen.py (el .cmd de WinRE, BCD, winpeshl, limpiar),
lib/carpeta_imagenes.py, y en el panel `_pedir_recuperar_imagen`, `_vigilar_recuperacion`,
`_sincronizar_recuperacion_imagen`, `_preparar_carpeta_imagenes`. Piensa en: codificaciones (ñ, tildes, espacios en
nombres y rutas), la contraseña de la carpeta que rota (¿la que lleva el .cmd sigue valiendo?), el portátil con
Wi-Fi además del cable, la hora UTC/local en `-version:`, varias imágenes en la carpeta, y qué pasa si se corta la luz
o la red a mitad. Arregla lo que encuentres, con pruebas en tests/ci/, y apúntalo en REVISION_ANTIGRAVITY_21.md
(qué has visto, qué has cambiado, qué no has podido arreglar). Después sigue con el 20.

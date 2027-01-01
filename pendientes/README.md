# OCTOPUS · Pendientes (todo en una sola lista)

✅ = hecho · ⬜ = falta · 🟡 = hecho pero «en pruebas» (falta probarlo en algo real)

Actualizado: 29/12/2026 09:20 (3.1.8 publicada e instalada; arreglos «de red de casa» en `main`, sin versión aún).
El detalle antiguo, con la historia de cada cosa, está en [historial.md](historial.md).

## Índice

- [1. La prueba de ahora con el portátil](#1-la-prueba-de-ahora-con-el-portátil)
- [2. Para arreglar (visto en la prueba)](#2-para-arreglar-visto-en-la-prueba)
- [3. Reinstalar o cambiar de sistema a distancia](#3-reinstalar-o-cambiar-de-sistema-a-distancia)
- [4. Hecho, pero «en pruebas»](#4-hecho-pero-en-pruebas)
- [5. Te toca a ti, José](#5-te-toca-a-ti-josé)
- [6. Ideas para después](#6-ideas-para-después)
- [7. Lo que no se puede (y por qué)](#7-lo-que-no-se-puede-y-por-qué)
- [8. Hecho (resumen)](#8-hecho-resumen)

## 1. La prueba de ahora con el portátil

Servidor en el PC de José (Windows 11, todo en `D:\OCTOPUS`) y portátil HP 650 (Windows 10) que se puede borrar.
Cada paso se comprueba con datos, sin dar nada por hecho.

- ✅ Servidor instalado en `D:\OCTOPUS` (copias en `D:\OCTOPUS\boveda`), entrada al panel y cambio de contraseña.
- ✅ Agente instalado en el portátil; se conecta solo por HTTPS al PC.
- ✅ Actualizado el servidor 3.1.4 → 3.1.5 → 3.1.6 desde el panel (firma comprobada).
- ✅ Agente nuevo en el portátil (una sola copia a la vez, el freno ya no cuenta a OCTOPUS ni al antivirus).
- ✅ Primera copia completa del portátil: 55,4 GB en 71 min (Wi-Fi); la diaria de las 20:00, en 20 s.
- ✅ Recuperar la carpeta de prueba del escritorio: 4 de 4 archivos idénticos (huella SHA-256), en 3,8 s.
  Salió un fallo de mayúsculas en Windows (arreglado en 3.1.8).
- ✅ «¿Está listo para reinstalar?» en el portátil real: listo; vio Secure Boot, UEFI, sin TPM 2.0 y la tarjeta por
  cable en error (dos detalles arreglados en 3.1.8).
- ✅ 3.1.8 instalada en el servidor (firma comprobada) y en el portátil.
- ✅ Autoactualización del agente de verdad: un archivo «viejo» a propósito → se dio cuenta en 2 s, se bajó el bueno
  y volvió a arrancar a los 9 s.
- ✅ Copia con el agente 3.1.8 (23 s).
- ✅ Borrar y recuperar una carpeta real del escritorio («diabetes a la carta»): 13 de 13 archivos idénticos, con sus
  fechas. Salió que quedaban a nombre de SYSTEM (arreglado en main). Copia aparte en
  `C:\Users\octoprueba\PRUEBA_diabetes_apartada` (borrar al acabar, preguntando).
- ⬜ Imagen de disco del portátil en el servidor («Guardarla en el servidor OCTOPUS», D: tiene 1,5 TB libres) y
  recuperarla. Hace falta la versión nueva.
- ⬜ USB de rescate en el pen de 84 GB (se borra el pen).
- ⬜ Cambiar de sistema: Windows → Ubuntu y luego Ubuntu → Windows, y que vuelvan los archivos (ver 3).
  Plan completo por fases, de menos a más riesgo, en la revisión 10 de Antigravity (REVISION_ANTIGRAVITY_10.md en
  su carpeta): A sin riesgo, B imagen de disco + probar los pendrives sin borrar, C pasar a un Mac, D Windows limpio,
  E Windows → Ubuntu → Windows. ✅ (en main, falta versión) Los 6 arreglos previos de «Pasar a ordenador nuevo» entre sistemas
  distintos (hoy falla siempre: ruta del sistema viejo, corchetes, «:» en Windows, dueño root en Linux/Mac, destino
  propuesto, y que lo traído se siga copiando). macOS no se puede instalar en el HP: con un Mac de verdad.
- ⬜ Al terminar: cerrar el SSH del portátil (deshacer usuario `octoprueba`, OpenSSH y cortafuegos) y borrar la
  carpeta de claves del PC; comprobar que ya no entra.
- ⬜ Borrar en el PC `D:\OCTOPUS\instalador\instalacion.log` y `CREDENCIALES_INICIALES.txt` (José, tras entrar).
- Guía con casillas para probar en equipos físicos: [GUIA_PRUEBA_EQUIPOS_FISICOS.md](../GUIA_PRUEBA_EQUIPOS_FISICOS.md).

## 2. Para arreglar (visto en la prueba)

- ⬜ **Prueba de ataque del 30/12 en el portátil** (encargos 5-7 de Antigravity):
  - ✅ Detección en 2 s, incidente, aislamiento (sin Internet, solo el servidor), recogida forense, «Eliminar la
    amenaza» (41 borrados), liberar y recuperar la carpeta desde la copia: todo bien.
  - ✅ La copia forense copiaba todo C:\Users (más de 1 h, caducaba): arreglado en main (sale en la 3.1.10).
  - ✅ Prueba 2 con la 3.1.10 (31/12, incidente #3): detección en 3 s, aislado, copia forense en 33 s, sala de
    análisis (encontró la nota con .onion, los 40 cifrados y el cargador escondido en Temp con su IP), paquete para
    la policía con sello de fecha, «Conservar para denuncia», «Eliminar la amenaza» (41) y borrar el cargador desde la
    sala: todo bien.
  - ✅ «Dejarlo como estaba» bajaba la copia entera (40 GB) y se cortó a la hora. Con la 3.1.11 (restauración
    rápida, revisada por Antigravity en el encargo 9): 40 documentos devueltos en 39 s; liberado y con internet.
  - ⬜ 2 archivos no se pudieron poner (seguramente abiertos) y el panel no decía cuáles: ahora lo dice (en main,
    falta versión). Mirar cuáles son la próxima vez. Ojo: también se devuelve lo que la persona cambió entre la
    copia sana y el ataque (igual que antes con la completa); pensar si avisar de eso con la lista.
  - ✅ En la sala los motivos salían sin tildes en Windows; un cargador salía «medio»: arreglado en main.
  - ⬜ El portátil pierde a ratos la conexión con el servidor (saludo TLS que caduca, «host no accesible»), también
    antes de aislarlo. Mirar si es la wifi del portátil o el servidor cargado.
  - ⬜ La sala también enseña la basura de Temp de otros usuarios del equipo (mat-debug-*.log de 0 B): ordenar o
    esconder lo vacío.
  - ✅ El panel dejó de contestar de 17:25 a 17:50 (revisión 8 de Antigravity): WAL con synchronous=NORMAL, órdenes
    sin escrituras en reposo, saludo TLS con 10 s, sin forzar «restic snapshots» en cada recarga. ⬜ Queda (más
    grande): monitor sin escrituras repetidas, caché de ajustes, cerrar las conexiones de los `with`, /login.
  - ✅ La copia de las 15:45, hecha 2 minutos ANTES del ataque, salía como «hecha durante un ataque». Es prudente
    (el cifrado pudo empezar antes); ahora el texto dice «durante un ataque o justo antes».
  - ✅ Dos clics seguidos en «Recuperar» abrían dos ventanitas de «¿Seguro?» una encima de otra: ahora solo una.

- 🟡 **Panel en el móvil** (lo pidió José el 30/12). ✅ Hecho en main: menú ☰, tablas como tarjetas con todo a la vista, botones grandes; probado en el panel real a tamaño de móvil. ⬜ Falta: probarlo en el móvil de José cuando salga la versión: desde el móvil cuesta llegar a Ajustes → «Buscar actualizaciones»
  y moverse por el panel. Hay que adaptarlo a pantalla pequeña: menú plegable (☰) en vez de la fila de enlaces
  cortada, botones grandes, tablas que no se salgan (equipos, copias, incidentes), y lo importante (actualizar,
  incidentes, «Hacer copia») a mano en la página de inicio. Probarlo en un móvil Android real (Brave) por Tailscale.
  - Visto el 30/12 en «Incidentes»: en pantalla estrecha la tabla se corta y solo se ven «#» y «Equipo»; el
    motivo, la fecha, el estado y el botón «Abrir» quedan fuera sin que se note. En el móvil, cada incidente (y cada
    equipo y copia) debería ser una tarjeta entera que se pulsa. ✅ Ya en main: el nombre del equipo abre el
    incidente (sale en la próxima versión).

Se hacen al acabar la prueba de copia y recuperación, cada uno con su prueba en `tests/ci/`.

- ✅ Dos copias a la vez (instalador + agente) → candado entre programas (3.1.5).
- ✅ El modo discreto se frenaba por el propio OCTOPUS y el antivirus (3.1.5).
- ✅ El detector de ataques gastaba un 30 % del procesador (3.1.5; ahora se espacia solo).
- ✅ Respuestas cortadas del servidor Windows («IncompleteRead») (3.1.5).
- ✅ El barrido de red no salía en modo casa; «Añadir equipo» empieza buscando (3.1.5).
- ✅ Aviso falso al preparar el instalador; pantalla «Tu ordenador» descentrada; contraseña en el registro de la
  instalación; archivo de progreso en `C:\ProgramData` (3.1.5).
- ✅ **Barra de carga «Copiando…»** de verdad (porcentaje, GB, archivos y lo que queda) en la ficha, en Inicio y en
  el aviso, en vez de «Hacer copia ahora»; pulsar mil veces no pide otra copia (3.1.7).
- ✅ «Almacén bloqueado» ya no sale mientras un equipo está copiando, y no sale repetido (3.1.7).
- ✅ Ajustes → Funciones con **un solo «Guardar cambios»** al final (antes, uno por función) (3.1.7).
- ✅ Ajustes: la tarjeta «Funciones» enseña lo encendido y lo apagado, con enlace a cada una (3.1.7).
- ✅ Monitorización: temperaturas de gráfica y discos cuando Windows no da la del procesador; «Estabilidad» más
  clara; gráficas con los primeros puntos (3.1.7).
- ⬜ Que los demás avisos también se miren unos a otros (que no digan «no he podido arreglarlo» cuando solo hay
  que esperar).
- ✅ Comandos de Linux en un servidor Windows (3.1.8).
- ✅ La página de actualización se refresca sola y dice «Listo» (3.1.8).
- ✅ Horas con una hora de menos en el servidor Windows (3.1.8; comprobado en el PC: 02:29 en vez de 03:29).
- ✅ La copia de la versión anterior va dentro (`D:\OCTOPUS\version_anterior`) (3.1.8).
- ✅ Los agentes se actualizan solos (3.1.8) — falta verlo en el portátil al publicar.
- ✅ Discos de máquinas virtuales fuera de la copia normal si está su copia propia (3.1.8).
- ⬜ Avisar en la ficha si un equipo tiene discos de máquinas virtuales en la copia normal (y proponer su copia).
  Revisión 12 de Antigravity (01/01/2027), plan: detectar siempre (caché 30 min), aviso OCT-VM-03 con botón «Activar
  copia de máquinas virtuales» y «No avisar»; copias_vm fuera de pruebas (probada: 30,6 GB en 6 min); excluir los
  discos de VM sin mayúsculas en Windows (--iexclude, y que la restauración tras un ataque lo sepa); arreglar
  «solo la máquina virtual» (reloj en rojo y copia cada 10 min a las 26 h, no restaurar carpetas viejas tras un
  ataque, ficha, prueba semanal); textos con VirtualBox. ✅ Hecho en main (falta versión). ⬜ Falta: VMware y VMs
  de VirtualBox sin registrar.
- ✅ Pruebas más reales en GitHub: 3.000 archivos con tildes y registro del agente sin errores (3.1.8).
- ✅ PowerShell 5.1 (Windows 10) con el panel: probado el 29/12 desde el portátil (Windows 10) y el PC, conecta bien. Si vuelve a pasar, anotar en qué equipo.

## 2b. Revisión «lo que en casa falla» (29/12/2026, arreglado en main, falta versión)

- ✅ Carpeta del servidor en Windows con permisos de «cualquier usuario» (podían borrar las copias): se cierra sola.
- ✅ El PC del servidor cambia de IP (DHCP del router): el servidor renueva el certificado y los equipos lo buscan.
- ✅ Imagen de disco y destinos a carpeta de red: sin usuario y contraseña, el agente (SYSTEM) no podía entrar.
- ✅ «Restaurar limpio» borraba AppData\Local entero (perfiles del navegador, programas): ahora aparta, no borra.
- ✅ Lo recuperado quedaba a nombre de SYSTEM.
- ✅ Barra en 0 % en copias rápidas.
- ⬜ Probar todo esto en el PC y el portátil reales con la versión nueva.

## 2c. Revisión de Antigravity (29/12/2026) — informe completo en el escritorio de José (`REVISION_ANTIGRAVITY.md`)

Cada fallo se comprobó en el código antes de arreglarlo. Arreglado en `main` (falta versión):
- ✅ C-01 `.env` y claves legibles por cualquier usuario (lo metí yo esa mañana) · C-02 estado del icono escribible
  por usuarios · C-03 XSS en monitorización · C-04 rol «recuperar» sacaba la clave del almacén / despliegue robaba
  equipos · C-05 2FA y doble aprobación saltables con «modo casa» · C-06 Windows en español: UTF-8 (copias colgadas
  con Á/Í) · C-07 recuperar el servidor nativo y `dosfa.key` en la copia · C-08 disco USB desenchufado u otro pendrive
  en la misma letra · C-09 Python nuevo antes de parar + imágenes fuera de `version_anterior` · C-10 limpieza que
  borraba copias de BD · C-11 avisos que no se repetían · C-12 incidentes sin forense / restaurar limpio a medias ·
  C-13 nube (correos que se machacaban, fallos como «bien») · C-14 BD/VM a medias, tubería atascada, virsh en
  español · C-15 túnel (inyección y 10.8.0.1) · C-16 instalación remota (`eval`, huella SSH) · C-17 USB de rescate
  comprueba la copia antes de borrar.
- ✅ A-01, A-02 (contador en BD + límite), A-06 (OOM y «(recuperado 2)»), A-08 (casi todo), A-11, A-12, A-14 (gráfica
  en español, no guardarse en sí mismo), A-15 (antivirus de terceros, JSON cortado), A-16 (ajustes guardados), A-19,
  M-01, M-04 (cartel), M-05, M-07 (aprobar/cancelar, Telegram), bajo: detector >200.000 archivos.

Falta (comprobado que son de verdad o muy probables; por orden):
- 🟡 C-16 Sala de análisis para denunciar (José la quiere; diseño de Antigravity en DISENO_SALA_ANALISIS.md):
  - ✅ Fase 1: huellas y datos del momento tomados en el equipo, copia forense que no falla en Windows, cadena de
    custodia que no se puede tocar, «Conservar para denuncia».
  - ✅ Fase 2: análisis en memoria (Defender ya no borra las pruebas), sin consola, paquete para la policía.
  - ✅ Revisión 3 de Antigravity aplicada (REVISION_ANTIGRAVITY_3.md) salvo A-17 (SQL Server: hay que probarlo con uno de verdad).
  - ⬜ Fase 3: quitar `docker.sock` del docker-compose y poner un intermediario pequeño (octopus-sandboxd) para el
    análisis profundo (YARA, ClamAV) en Linux.
  - ⬜ Fase 4: ClamAV actualizado, gVisor, capa/FLOSS.
  - ⬜ Probarlo con un ataque simulado de verdad en el portátil: señuelo, copia forense, sala y paquete.
- ⬜ C-17 Secure Boot (shim firmado), Fedora/RHEL, LUKS y SELinux en el USB de rescate.
- ✅ C-06 resto: `casa.discos()` y `permisos.leer` en UTF-8, lector de tarjetas vacío.
- ✅ A-03 doble aprobación al crear o ascender administradores, quitarles la 2FA o cambiarles la contraseña.
- ⬜ A-03 resto: apagar SMTP/Telegram, opciones internas de funciones protegidas.
- ✅ A-04 SQLite (WAL una vez, esperar 30 s), `AGENT_REJECTED` una vez cada 10 min por IP, 3 MB por petición.
- ✅ A-05 Wazuh: casillas, XSS (también Telegram), dirección https, clave fuera del HTML, tiempo de espera, recarga.
- ✅ A-06 `/restaurar` comprueba que la copia es de ese equipo.
- ⬜ A-06 resto: pasar a ordenador nuevo entre sistemas distintos; las carpetas traídas no se añaden a lo que copia.
- ✅ A-07 recuperar va en segundo plano (sale en la ficha del equipo).
- ⬜ A-08 resto: `panel_solo_redes` con /24, adaptador elegido por el instalador (VPN/virtuales), `octopus.ps1 ajustes`.
- ✅ A-09 mover copias de disco: con el almacén parado, sin mezclar almacenes, con candado.
- ✅ A-10: no se reproduce (PowerShell 5.1 en Windows 10 y 11 conecta); no se toca cheroot sin un fallo real.
- ✅ A-13: «descomprime el zip primero», `fltmc` en vez de `net session`, al quitar el agente ya no borra el cortafuegos
  del servidor.
- ⬜ A-13 resto: SHA-256 en los instaladores del agente, Python de 32 bits, ARM64, `octopus.ps1 desinstalar`.
- ⬜ A-14 resto: un usuario/carpeta por equipo para las imágenes, contraseña fuera de `net use`, error 1219.
- ✅ A-15 `Get-LocalGroupMember` con cuentas borradas.  ⬜ A-15 resto: PowerShell cada 3 s en vivo, memoria en Mac.
- ✅ A-16: la marca de copia en curso solo se borra si se cortó.  ⬜ PID reutilizado.
- ⬜ A-17 SQL Server (`;` en la contraseña, comillas), MySQL en Windows.
- ✅ A-18 `date -Iseconds` en Mac 11/12.  ✅ A-18 resto (comillas en `sh -c`, enlaces simbólicos).
- ⬜ A-20 nube: renovar token, descargar por trozos, `pageToken`.  ⬜ A-21 instalación remota Windows/Linux.
- ✅ A-22 `OCT-SRV-02` en Linux y ruta del aviso de reinicio.  ✅ M-02 el kit ya no gasta el código si falla.  ⬜ M-02 resto (secretos en claro en la base de datos, 7z).  ⬜ M-03 rutas Windows
  (D:\ entero, `C:\` en las migas, mayúsculas, `EQUIPO\usuario`).  ⬜ M-04 DHCP con el equipo aislado, autoactualizar
  durante una recuperación.  ⬜ M-06 Descargas y OneDrive «solo en la nube».  ✅ M-07 textos de «Desbloquear» y «Seguir».  ✅ M-08 (correo 465, barra sin sesión eterna, salas viejas en Windows, «Estado de la red» en Windows).
  ⬜ Bajos.
- ⬜ Ideas «para tontos» de Antigravity (sección 6 del informe): Windows y doble clic por defecto en modo casa, aviso
  «descomprime el zip», elegir carpetas con casillas, disco USB aunque cambie de letra, prueba de tranquilidad con un
  archivo real, hora de copia desde el panel, QR para entrar desde el móvil, icono sin parpadeo azul…

## 3. Reinstalar o cambiar de sistema a distancia

> **Plan por fases acordado por José y Antigravity (01/01/2027).** Cada fase: código (lo escribe Antigravity en su
> carpeta), pruebas en tests/ci/ que no toquen el arranque ni reinicien, revisión, y después prueba en el HP 650.
>
> **Orden consensuado Claude ↔ Antigravity (DEBATE_PLAN_FASES.md, 01/01):** 1) subir 16-19 y probar sin riesgo
> «Buscar equipos» y «Pasar a un ordenador nuevo» entre dos equipos reales (Windows ↔ VM Ubuntu) → 2) probar la fase
> 1 en el HP 650 (puerta de salida antes de ningún arranque nuevo) → 3) fase 3: TODOS los Linux compatibles con
> OCTOPUS (apt/dnf: Ubuntu, Debian, Mint, Fedora... — José, 01/01) con URL fija y SHA-256 dentro del catálogo firmado (la firma GPG la comprobamos nosotros al actualizarlo) + ISO de Windows con
> firma Authenticode de Microsoft → 4) fase 5 Windows limpio (boot.wim de la ISO + unattend.xml + mismo truco) →
> 5) fase 4 Windows ↔ Ubuntu → 6) fase 6 despliegues (agente en los ya protegidos, SSH en Linux/Mac, PXE/USB; «solo
> en redes propias»).
>
> - **Fase 1** ✅ (en main, falta versión y prueba real): recuperar la imagen de disco de Windows a distancia (WinRE
>   temporal de un solo uso, revisión 15).
> - **Fase 2** ✅ (en main, encargo 17) «Buscar equipos en la red»: ocultar por defecto los que ya protege OCTOPUS («Ver N ya protegidos»),
>   «Seleccionar todos / ninguno / solo los que tienen SSH», «Mismo usuario y contraseña para todos», «vacía = entrar
>   con la clave SSH del servidor» (revisar que_falta() en Windows). Las contraseñas, solo en memoria y una vez.
>   Preparar el selector «Solo instalar OCTOPUS» / «Instalar y desplegar un sistema o equipo modelo».
> - **Fase 3** 🟡 (en main, encargo 18; falta dejarla mínima) Catálogo de sistemas (lib/catalogo_sistemas.py, JSON pequeño) + caché en <instalación>/sistemas/
>   (solo SYSTEM/Administradores) + botones en reinstalar.html solo con lo compatible con ESE equipo (Windows 11 solo
>   con TPM 2.0 y Secure Boot; macOS nunca fuera de un Mac). Linux oficiales (Ubuntu LTS, Debian, Fedora, Mint) con su
>   enlace y su huella SHA-256 oficial, descargados bajo demanda y con permiso; Windows: la ISO oficial la pone la
>   persona una vez (nunca en GitHub). Gestor de caché (qué hay, cuánto ocupa, borrar). Sin formatear todavía.
> - **Fase 4** ⬜ Windows ↔ Linux volcando un equipo modelo Linux (rescate/octopus_rescate.py en arranque temporal de un
>   solo uso) y devolver los archivos con «Pasar a un ordenador nuevo».
> - **Fase 5** ⬜ Windows limpio y Linux → Windows con la ISO oficial + unattend.xml (+ winget opcional). Clonar un
>   Windows modelo en otro hardware: solo con sysprep /generalize (avisarlo claro).
> - **Fase 6** ⬜ Despliegues masivos sin tocar los PCs: desde «Buscar equipos» (una contraseña SSH para todos) o
>   /despliegue (PXE / USB para discos vacíos); modo canario (primero 1, si sale bien los demás), tandas de 3 en 3,
>   identidad única (nombre, machine-id, claves SSH, token del agente), progreso en vivo por equipo.
>
> Reglas en todas: solo administradores + doble aprobación si está + escribir el nombre del equipo + cuenta atrás
> cancelable; antes, copia reciente (<48 h), cargador, sitio, red y la clave de BitLocker/LUKS/FileVault guardada
> (BitLocker pausado un reinicio); arranque temporal de UN solo uso (bcdedit /bootsequence, efibootmgr --bootnext):
> si falla antes de borrar, vuelve solo al sistema de antes; al acabar, agente con token de un solo uso, devolver
> los archivos de la última copia limpia, cambiar las claves temporales y avisar (o aviso si no vuelve).

> **José (31/12/2026): «sin que los usuarios tengan que tocar nada, para tontos: OCTOPUS se debe encargar de
> todo».** Hacer copias, imagen de disco y recuperar archivos ya va sin tocar el equipo (probado). Lo que todavía
> pide manos: recuperar la imagen entera (pendrive de Windows), el USB de rescate y los formateos. Los pasos 1-5
> de aquí abajo son justo para quitar eso: es la prioridad para dejar los cambios de sistema «solos».
>
> **Recuperar la imagen de disco a distancia** (revisión 14 de Antigravity, 01/01/2027): comprobarla sin nadie ya está
> (en main). Recuperarla sola se puede si Windows aún arranca: copia temporal de WinRE con el controlador de red y un
> guion (winpeshl.ini) que monta la carpeta y lanza «wbadmin start sysrecovery -quiet», arrancada UNA vez con
> bcdedit /bootsequence (si falla, vuelve solo a Windows), BitLocker suspendido un reinicio, permiso «con riesgo».
> ✅ Mirado el WinRE del HP 650 (01/01, sin reiniciar): tiene wbadmin con «start sysrecovery», cliente de carpetas y el
> mismo controlador de la tarjeta de cable que Windows; BitLocker apagado; sin wifi. Encargo 15 a Antigravity: el código.
> (Lo que se iba a mirar a mano: Mayúsculas+Reiniciar → Solucionar problemas → Opciones
> avanzadas → Símbolo del sistema, y escribir `ipconfig`, `wbadmin start sysrecovery /?` y
> `net use \\192.168.1.34\OCTOPUS_imagenes`. Si en WinRE de Windows 10 Home no hay «sysrecovery» o no hay red por
> cable, el plan cambia.) Si el equipo ni arranca: solo pendrive o arranque por red (PXE, servidor Linux).

Idea (dos investigaciones, 28/12/2026): con el sistema viejo funcionando, el agente deja en el disco un rescate
firmado y el sistema nuevo, programa un arranque «solo una vez» y reinicia; si el rescate no arranca, el equipo vuelve
solo al sistema viejo. Al final, agente solo con token de un solo uso y vuelven los archivos. Sin tocar el router ni
la BIOS, con Secure Boot encendido y por Wi-Fi (todo se descarga antes de reiniciar).

- ✅ Paso 0 (3.1.6): «¿está listo?» en la ficha del equipo (solo mira, no cambia nada). 🟡 en pruebas.
- ⬜ Paso 1: orden segura (firmada, doble autenticación, código en el propio equipo, cuenta atrás cancelable) y
  guardar antes la clave de recuperación de BitLocker / FileVault / LUKS.
- ⬜ Paso 2: Windows → Windows (primero «actualizar en el sitio», que se puede deshacer; luego la limpia con el
  instalador de Windows desde el disco y `unattend.xml`).
- ⬜ Paso 3: Windows ↔ Linux y Linux → Linux (shim + GRUB firmados de la distribución, autoinstall / preseed).
- ⬜ Paso 4: macOS → macOS (`startosinstall`; en chip de Apple pide la contraseña del propietario).
- ⬜ Paso 5: disco muerto o vacío → arranque por red con cable (proxyDHCP en Python para servidor Windows, iPXE
  firmado) y encender el arranque por red desde Windows en HP / Dell / Lenovo.

## 4. Hecho, pero «en pruebas»

Viene apagado hasta probarlo en algo real (se enciende en Ajustes → Funciones, modo experto).

- 🟡 USB de rescate, imagen de disco, arranque por red (PXE) y despliegue en masa → probar en el portátil.
- 🟡 Copias de máquinas virtuales (Hyper-V, KVM, Proxmox, VirtualBox) → probar en un hipervisor real
  (el portátil tiene VirtualBox).
- 🟡 Copia de Microsoft 365 y Google → hace falta una cuenta de pruebas de cada uno (ver 5).
- 🟡 Usuarios de la empresa (Active Directory / LDAP, OIDC, RADIUS) → servidor de una empresa o de prueba.
- 🟡 Equipos en la nube con túnel WireGuard y «Levantar en otra nube» → una máquina de la nube de verdad.
- 🟡 Reinstalar o cambiar de sistema (paso 0).
- ⬜ Probar el servidor en un Mac físico (en GitHub ya pasa en Macs reales de pruebas).

## 5. Te toca a ti, José

- ⬜ Descargar el **kit de recuperación** (Ajustes → Kit) y guardarlo fuera del PC.
- ⬜ Comprobar que la marca «OCTOPUS» está libre en la OEPM (https://www.oepm.es, gratis); hay un «Octopus Deploy».
- ⬜ Revisar los textos de `legal/` y rellenar los [corchetes] (asesor: lo decides cuando esté terminada).
- ⬜ Cuenta gratis del Microsoft 365 Developer Program y una cuenta de Google, para probar la copia de la nube.
- ⬜ Buscar 10 personas que lo prueben (r/selfhosted, Mediavida) antes de anunciarlo.
- ⬜ (Opcional) Cambiar el token del bot de Telegram (@BotFather → `/revoke`): decidiste seguir con el actual.
- ⬜ (Cuando puedas) Prueba sin dejar rastro con el Espacio aislado de Windows (`PROBAR_OCTOPUS.wsb`).
- ⬜ (Opcional) Actualizar el driver de la tarjeta de red del PC (Realtek de 2017): bajas 51 de 930 Mb/s.

## 6. Ideas para después

- ⬜ Usar las fotos del proveedor de nube (Hetzner, AWS…) como capa rápida extra.
- ⬜ Llaves de acceso (huella / Windows Hello): necesitan un nombre de dominio con certificado reconocido.
- ⬜ Claves del servidor en «caja fuerte» (cifradas con una clave aparte).
- ⬜ Revisar también las versiones de restic, Python y la imagen base (no solo la de OCTOPUS).
- ⬜ Refinar el código módulo a módulo y quitar duplicados.
- ⬜ Velocidad de las copias con equipos reales (compresión, paralelismo de restic), medida antes y después.
- ⬜ Imagen ISO «todo en uno» y VMware ESXi.
- ⬜ Botón «No he sido yo» en el aviso de acceso desde un navegador nuevo.
- ⬜ Correo de soporte además de Telegram, y sugerencias en GitHub (opcional).
- ⬜ **Temperatura del procesador en Windows y Mac**: Windows solo la da con un controlador del núcleo. Opción buena:
  LibreHardwareMonitor (libre) con el controlador PawnIO, como función **opcional, apagada de serie, por equipo**,
  con aviso (instala un controlador; algunos antitrampas de juegos podrían detectarlo) y desinstalación al apagarla.
  También leer de HWiNFO si el usuario ya lo tiene. Antes, la investigación (prompt preparado el 28/12: qué usa la
  gente, qué quiere y cómo, y la mejor manera en Windows, Linux y Mac) — no se lanzó por falta de uso.
- ⬜ Monitorización: decidir si se puede entrar al equipo a distancia desde ahí.
- ⬜ «Prueba de las pruebas» (comprobar que las pruebas detectan fallos a propósito) y guía «sin portátil».

## 7. Lo que no se puede (y por qué)

- macOS en un ordenador que no sea un Mac: la licencia de Apple lo prohíbe.
- Windows en un Mac con chip de Apple (solo en máquina virtual); Linux en un Mac sin nadie delante.
- Arrancar por red por Wi-Fi con programas libres firmados (hace falta cable).
- Pedir a un agente que no responde que se reinicie (si no responde, tampoco recibe órdenes): el aviso dice cómo
  hacerlo a mano.
- Llaves de acceso con IP y certificado propio (ver 6).

## 8. Hecho (resumen)

Lo más importante ya hecho y probado (el detalle, en [historial.md](historial.md) y en
[CHANGELOG.md](../CHANGELOG.md)):

- ✅ Copias diarias cifradas de Windows, Linux y Mac; almacén «solo añadir»; prueba de recuperación semanal.
- ✅ Recuperar archivos y carpetas desde el panel; buscar al momento con índice.
- ✅ Detector de ataques, archivos señuelo, aislar el equipo y restaurar la última copia limpia.
- ✅ Avisos con código, por qué y cómo se arregla; «Solucionar» y arreglos solos sin riesgo; correo y Telegram.
- ✅ Doble autenticación, usuarios y papeles, bloqueo de atacantes, registro firmado, kit de recuperación cifrado.
- ✅ Servidor nativo en Windows y Mac (sin Docker), Linux con Docker, NAS, Unraid y Proxmox.
- ✅ Actualizaciones firmadas a distancia, solas de madrugada y con vuelta atrás si fallan.
- ✅ Buscar los equipos de la red y protegerlos en grupo (panel y consola).
- ✅ Copias de bases de datos (SQL Server, MySQL/MariaDB, PostgreSQL).
- ✅ Modo casa (con no molestar al jugar) y modo empresa; multiempresa.
- ✅ Monitorización de equipos (activar, pausar, quitar).
- ✅ Modo oscuro (3.1.6).
- ✅ Pruebas automáticas en Linux, Windows y Mac reales en cada cambio.
- ✅ Software libre AGPL-3.0, página legal y de privacidad, buzón de sugerencias.

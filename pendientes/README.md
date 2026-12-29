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
- ⬜ Al terminar: cerrar el SSH del portátil (deshacer usuario `octoprueba`, OpenSSH y cortafuegos) y borrar la
  carpeta de claves del PC; comprobar que ya no entra.
- ⬜ Borrar en el PC `D:\OCTOPUS\instalador\instalacion.log` y `CREDENCIALES_INICIALES.txt` (José, tras entrar).
- Guía con casillas para probar en equipos físicos: [GUIA_PRUEBA_EQUIPOS_FISICOS.md](../GUIA_PRUEBA_EQUIPOS_FISICOS.md).

## 2. Para arreglar (visto en la prueba)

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
- ✅ Pruebas más reales en GitHub: 3.000 archivos con tildes y registro del agente sin errores (3.1.8).
- ⬜ PowerShell 5.1 (Windows 10) no conecta con el panel («Error inesperado de envío»); curl y Python sí.

## 2b. Revisión «lo que en casa falla» (29/12/2026, arreglado en main, falta versión)

- ✅ Carpeta del servidor en Windows con permisos de «cualquier usuario» (podían borrar las copias): se cierra sola.
- ✅ El PC del servidor cambia de IP (DHCP del router): el servidor renueva el certificado y los equipos lo buscan.
- ✅ Imagen de disco y destinos a carpeta de red: sin usuario y contraseña, el agente (SYSTEM) no podía entrar.
- ✅ «Restaurar limpio» borraba AppData\Local entero (perfiles del navegador, programas): ahora aparta, no borra.
- ✅ Lo recuperado quedaba a nombre de SYSTEM.
- ✅ Barra en 0 % en copias rápidas.
- ⬜ Probar todo esto en el PC y el portátil reales con la versión nueva.

## 3. Reinstalar o cambiar de sistema a distancia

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

# OCTOPUS · Pendientes (todo en una sola lista)

✅ = hecho · ⬜ = falta · 🟡 = hecho pero «en pruebas» (falta probarlo en algo real)

Actualizado: 28/12/2026 07:00 (3.1.6 publicada; 3.1.7 en pruebas de GitHub; prueba con el portátil en pausa).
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
- ⬜ Primera copia completa del portátil (en marcha: 41,6 de ~56 GB a las 06:48; de ellos 30,6 GB de una máquina de
  VirtualBox). **Parado aquí a petición de José (28/12, 07:00) hasta que vuelva: no seguir solo.**
- Orden al volver: 1) mirar que la copia terminó bien; 2) José pulsa «Hacer copia ahora»; 3) borrar «PRUEBA OCTOPUS»
  (preguntar antes) y recuperarla desde el panel; 4) comprobar las huellas (foto_falsa.jpg 069750240DA6465B,
  lista_compra.csv 87CBB4E9A429FA10, nota de prueba.txt E540BBB644C761E7, subcarpeta\otro archivo.txt
  C107711358F2049C); 5) preparar la 3.1.7 si la CI está en verde; 6) lanzar la investigación de temperaturas.
- ⬜ Copia con la carpeta de prueba «PRUEBA OCTOPUS» del escritorio, borrarla y recuperarla desde el panel;
  comprobar que los 4 archivos vuelven idénticos (huella SHA-256).
- ⬜ Imagen de disco de Windows (en el pen de 84 GB o en el PC) y recuperarla.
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
- ⬜ **Comandos de Linux en un servidor Windows** («sudo bash octopus.sh ajustes» en la regla 3-2-1).
- ⬜ La página de actualización **no se refresca sola** (se quedó en «en marcha» tras acabar).
- ⬜ **Horas con una hora de menos** en el servidor Windows (Python no entiende «Europe/Madrid»).
- ⬜ La copia de la versión anterior va **fuera de la carpeta** (`D:\OCTOPUS.anterior`): dentro, sin romper la vuelta atrás.
- ⬜ **Los agentes no se actualizan solos** cuando se actualiza el servidor.
- ⬜ **Discos de máquinas virtuales en la copia normal**: saltárselos si está la copia de máquinas virtuales.
- ⬜ **Pruebas más reales en GitHub**: miles de archivos, y fallar si el registro del agente tiene errores.
- ⬜ PowerShell 5.1 (Windows 10) no conecta con el panel («Error inesperado de envío»); curl y Python sí.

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

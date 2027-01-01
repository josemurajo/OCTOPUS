# OCTOPUS Zero-Touch

*Creado por **José Murillo Rajo**. Software libre y gratuito (AGPL-3.0).*

Copias de seguridad automáticas y cifradas para los equipos de una empresa, con respuesta automática
a ataques (ransomware) y un panel web pensado para personas que no son técnicas.

## Índice

1. [Descargar e instalar](#descargar-e-instalar) ← empieza aquí
2. [Qué hace](#qué-hace)
3. [Más guías (para empresas, laboratorio, mapa del código…)](#más-guías)
4. [Cómo funciona](#cómo-funciona)
5. [Si algo falla](#si-algo-falla)
6. [Dónde instalarlo](#dónde-instalarlo)
7. [Carpetas del proyecto](#carpetas-del-proyecto)
8. [Cómo se publica una versión](#cómo-se-publica-una-versión-para-que-una-actualización-nunca-rompa-las-copias)
9. [Versión](#versión) y [licencia](#licencia)

## Descargar e instalar

**1. Descarga OCTOPUS** (siempre la última versión firmada):
**[⬇️ OCTOPUS (zip)](https://github.com/josemurajo/OCTOPUS/archive/refs/heads/publicado.zip)** y descomprímelo
(en Windows: clic derecho → «Extraer todo»; en Mac se descomprime solo al abrirlo).

**2. Instálalo** en el ordenador que hará de servidor (uno que esté siempre encendido):

- **Windows:** doble clic en `INSTALAR_SERVIDOR_WINDOWS.bat`. Si Windows avisa («Windows protegió su PC»), pulsa
  «Más información» → «Ejecutar de todas formas».
- **Mac:** clic derecho en `INSTALAR_SERVIDOR_MAC.command` → «Abrir» (la primera vez el Mac pregunta si te fías).
- **Linux** (Ubuntu, Debian, Rocky, Fedora...), en una terminal, todo de una vez:

```bash
curl -L https://github.com/josemurajo/OCTOPUS/archive/refs/heads/publicado.tar.gz | tar xz
cd OCTOPUS-publicado && sudo bash instalar_servidor.sh
```

**3. Al terminar, la pantalla te dice la dirección del panel y la contraseña** (y, si hay escritorio, se abre sola en
el navegador). Ábrela desde cualquier ordenador o móvil de tu red.

En Linux instala Docker si no está; en Windows y Mac va sin WSL2, sin Docker y sin Homebrew. El sistema pide la
contraseña de administrador una vez y lo demás lo hace solo. Más detalles: [PRODUCCION.md](PRODUCCION.md).
¿Tienes un **NAS Synology o QNAP, Unraid, Portainer o Proxmox**? Se instala pegando un archivo, sin compilar
nada: ver [INSTALAR_EN_NAS.md](INSTALAR_EN_NAS.md).

Después, en el panel: **Ordenadores → Buscar equipos en la red**. OCTOPUS encuentra los ordenadores encendidos de tu
red y tú eliges cuáles proteger, sin escribir nombres ni direcciones (si alguno no aparece: **Añadir equipo**).

- **Windows**: se descarga un instalador y se abre con doble clic en ese ordenador. No pregunta nada: ya sabe
  dónde está el servidor.
- **Linux y Mac**: "Desde aquí" — se pone el usuario y la contraseña del equipo y el servidor entra y lo instala
  todo (la contraseña no se guarda).

## Qué hace

### Copias

- **Copias cada día** de las carpetas importantes de cada equipo (Windows, Linux y Mac), cifradas antes de salir.
- **Almacén "solo añadir"**: los equipos pueden guardar copias pero no borrarlas. Un atacante que entre en
  un equipo no puede destruir sus copias.
- **Prueba de recuperación semanal**: OCTOPUS recupera de verdad unos archivos de cada equipo para comprobar
  que las copias sirven.
- **Copia completa del equipo** (opcional): todo el disco, para reconstruir un equipo entero.
- **Bases de datos**: SQL Server, MySQL/MariaDB y PostgreSQL copiadas por su propio motor (siempre sirven), cada día,
  cada 4 horas o cada hora; se vuelve a la hora que quieras como una base nueva, sin tocar la original.
- **Máquinas virtuales**: OCTOPUS las encuentra solo y avisa de las que no se copian, con un botón para copiarlas
  todas o elegir cuáles. Copia cada máquina **entera** aunque esté encendida (Hyper-V, KVM/libvirt, Proxmox y
  VirtualBox) y la recupera aparte, sin tocar la original. Si alguien trabaja siempre dentro de una máquina virtual,
  se puede copiar solo esa máquina.
- **Imagen de disco de Windows** (en pruebas): para cuando el ordenador ni arranca. Se hace sola, sin molestar, en un
  disco USB o una carpeta de red, y se recupera con un USB de instalación de Windows.
- **Kit de recuperación**: las claves para abrir las copias aunque se pierda el servidor.

### Si te atacan o se rompe algo

- **Ataques**: si un equipo empieza a cifrar archivos en masa, OCTOPUS lo aísla de la red, guarda una copia
  forense, restaura la última copia limpia y avisa.
- **Sala de análisis y pruebas para denunciar**: ves qué trajo el ataque sin abrir nada (todo se examina en memoria,
  así el antivirus no borra la prueba), con las pistas del atacante (IPs, webs, carteras de criptomoneda). Cada paso
  queda en un acta que no se puede cambiar, y con un botón preparas el **paquete para la policía**.
- **Pasar a un ordenador nuevo**: si se rompe o lo cambias, traes tus carpetas al nuevo sin sobrescribir nada.
- **USB de rescate** (en pruebas): un pendrive para cuando un ordenador ya no arranca. Con un código del panel, deja un
  Linux como estaba o saca los archivos de cualquier equipo a un disco USB. Arranca también con «Arranque seguro».
- **Arranque por red** (en pruebas, servidor Linux): lo mismo sin pendrive, pulsando F12 → «red». No toca el router.
- **Desplegar en varios equipos** (en pruebas, Linux): se prepara un ordenador modelo y se copia a muchos a la vez;
  cada uno sale con su nombre y aparece solo en el panel.

### Recuperar y buscar

- **Buscar y explorar al momento**: cada copia guarda su lista de archivos, así que buscar un archivo perdido o abrir
  una carpeta de una copia es instantáneo.

### Nube

- **Equipos en la nube** (en pruebas): una máquina en AWS, Azure, Hetzner, Oracle... se une al servidor de la oficina
  con un túnel cifrado WireGuard (gratis). Tú eliges quién abre la puerta: la oficina o la propia máquina de la nube
  (así no tocas el router). El servidor lo activa solo.
- **Levantar un equipo en otra nube** (en pruebas): si pierdes una máquina de la nube, un asistente de 4 pasos la
  levanta en otro proveedor desde su copia (máquina nueva, alta con su túnel, instalar y traerle los datos).
- **Dónde están tus copias** (en pruebas): en qué país está cada copia (y si es dentro de la UE), cuánto te cobraría
  tu nube por sacar los datos si tienes que recuperarlo todo, y cuánto tardaría recuperar cada equipo entero.

### Avisos, vigilancia y seguridad

- **Avisos** por correo y Telegram, siempre con "qué hacer". **Informe mensual** para imprimir o enviar.
- **Monitorización** (opcional, viene apagada): uso, temperatura, tarjeta gráfica, discos y batería de cada equipo, en
  directo; **por qué va lento**, pantallazos, cortafuegos, cifrado, administradores nuevos, programas instalados y si
  Internet va bien. El propio servidor de OCTOPUS también se vigila.
- **Panel seguro**: doble autenticación con el móvil, bloqueo de atacantes, usuarios de Active Directory/Microsoft 365.

## Más guías

- **Ver qué es en un minuto**: **[la web de OCTOPUS](https://josemurajo.github.io/OCTOPUS/)** (está en `docs/`)
- **Instalarlo en una empresa**: **[PRODUCCION.md](PRODUCCION.md)**
- **Probarlo con máquinas virtuales**: **[maquinas/](maquinas/)** (laboratorio con su README)
- **Algo falla: qué ha pasado y cómo se arregla**: **[SOLUCIONES.md](SOLUCIONES.md)** (busca el código del aviso, p. ej. `OCT-EQ-04`)
- **Saber qué archivo tocar para cambiar algo**: **[MAPA_DEL_CODIGO.md](MAPA_DEL_CODIGO.md)**
- **Ver que todo pasa las pruebas**: pestaña **Actions** (Linux, Windows y Mac en cada cambio)

## Cómo funciona

```
 Equipos (agente)                          Servidor OCTOPUS (un contenedor Docker)
 ┌──────────────┐   HTTPS 8080 (órdenes)   ┌────────────────────────────────────────┐
 │ zerotouch_   │ ───────────────────────► │ Panel web + canal de órdenes (8080)    │
 │ agent.py     │   HTTPS 8000 (copias)    │ Almacén de copias restic, solo añadir  │
 │ + restic     │ ───────────────────────► │ (8000)                                 │
 └──────────────┘                          │ Mantenimiento nocturno (03:30)         │
   No abre puertos: es el                  │ Datos en los volúmenes /data y /boveda │
   equipo el que llama al servidor         └────────────────────────────────────────┘
```

- Cada equipo tiene **su propia clave** para hablar con el servidor y se conecta él (no hace falta abrir
  puertos en los equipos).
- Solo hay **dos puertos TCP** en el servidor, los dos cifrados con una autoridad de certificados propia.
- Las copias se hacen con [restic](https://restic.net): formato abierto, se pueden abrir sin OCTOPUS con
  la clave del kit de recuperación.

## Si algo falla

Cada problema sale en el panel (**Avisos**), en el correo y en Telegram con un **código** (por ejemplo `OCT-EQ-04`) y
siempre dice **qué pasa**, **por qué suele pasar** y **cómo se arregla**; si se puede arreglar solo, con un botón
«Solucionar». La lista completa, para buscar un código o una palabra:

- en el panel: **Avisos → «Ver todos los avisos posibles y cómo se arreglan»**;
- aquí: **[SOLUCIONES.md](SOLUCIONES.md)**.

## Dónde instalarlo

La primera vez que entras, OCTOPUS pregunta **«¿Para casa o para una empresa?»**:

- **Casa:** en tu propio ordenador. Se protege con un clic, guarda las copias en un disco USB y **no se nota**: si
  juegas o usas el PC a fondo, la copia se pone sola en «no molestar» y vuelve a toda velocidad cuando lo dejas
  (lo que gasta el propio OCTOPUS o el antivirus no cuenta como que lo estés usando). ¿Más ordenadores en casa?
  «Buscar los otros ordenadores de casa», en Inicio.
- **Empresa:** en una **máquina aparte y siempre encendida**, no en el servidor de la empresa. Vale un PC viejo, un
  mini PC o el NAS. Se maneja desde el navegador de tu PC, con un icono en el escritorio.

## Carpetas del proyecto

- `instalar_servidor.sh` — Instalador del servidor (Linux). Volver a ejecutarlo actualiza sin perder nada
- `INSTALAR_SERVIDOR_WINDOWS.bat`, `instalar_servidor_windows.ps1`, `octopus.ps1`, `actualizador.ps1` — Servidor en Windows (nativo: sin WSL2 ni Docker)
- `INSTALAR_SERVIDOR_MAC.command`, `instalar_servidor_mac.sh` — Servidor en Mac (nativo: sin Docker ni Homebrew)
- `octopus.sh` — Gestión del servidor: estado, logs, kit, mantenimiento, actualizar, volver...
- `Dockerfile`, `install/docker-compose.yml` — La imagen y el contenedor del servidor
- `lib/` — El servidor: panel (`admin_panel.py`), arranque (`servidor.py`), mantenimiento, incidentes, informe...
- `templates/` — Las pantallas del panel
- `agentes/zerotouch_agent.py` — El agente que va en cada equipo (el mismo para Windows, Linux y Mac)
- `agentes/instaladores/` — Instaladores del agente que entrega el panel (Windows `.bat/.ps1`, Linux `.sh`, Mac `.command`)
- `ansible/` — Despliegue de agentes a muchos equipos Linux a la vez (`octopus.sh desplegar`)
- `rescate/` — El USB de rescate: el programa que va dentro (`octopus_rescate.py`) y cómo se fabrica la imagen (`hacer_iso.sh`)
- `install/pxe/` — Arranque por red (contenedor aparte que enciende el panel)
- `install/sandbox/` — Contenedor para el análisis a fondo en Linux (próxima fase; la sala ya funciona sin él)
- `tests/ci/` — Pruebas automáticas en equipos reales de GitHub (Linux, Windows y Mac)

El laboratorio de pruebas con máquinas virtuales está en la carpeta `maquinas` (al lado de esta).

## Cómo se publica una versión (para que una actualización nunca rompa las copias)

1. Cada cambio que se sube a GitHub pasa solo las pruebas automáticas en equipos reales (Linux, Windows y Mac).
2. Quien mantiene el código prepara la versión: explica los cambios en [CHANGELOG.md](CHANGELOG.md) y ejecuta
   `bash herramientas/preparar_version.sh X.Y.Z` (pone el número y crea el MANIFIESTO con la huella de cada archivo).
3. José la **firma** en su PC (doble clic en `herramientas/FIRMAR_VERSION.bat`, con su clave privada, que nunca sale
   de su PC) y se sube el archivo `MANIFIESTO.sig` a GitHub. Paso a paso: [PUBLICAR_VERSION.md](PUBLICAR_VERSION.md).
4. A partir de ahí todo es automático: se comprueba la firma, la versión pasa a la rama `publicado` (la única que
   descargan los servidores), se crea en *Releases* con el pendrive de rescate (`octopus-rescate.iso`) y se publica la
   imagen para los NAS. Lo que está a medio hacer en
   `main` nunca llega a las empresas.
5. Al actualizar un servidor, si la versión nueva no arranca, se vuelve sola a la anterior.

## Versión

Ver `VERSION` y la lista de cambios en [CHANGELOG.md](CHANGELOG.md).

## Licencia

OCTOPUS Zero-Touch es **software libre y gratuito**, con licencia **GNU AGPL-3.0 o posterior** ([LICENSE](LICENSE)):
se puede usar, copiar, modificar y repartir, también en empresas. La única condición importante es que quien
reparta el programa, o lo ofrezca a otros a través de la red con cambios, publique también su código con la misma
licencia.

Se entrega **«tal cual», sin garantía de ningún tipo** (secciones 15 y 16 de la licencia). Ningún sistema de copias
garantiza recuperar todo en cualquier caso: guarda el kit de recuperación fuera del servidor y revisa los avisos.

- Componentes de terceros y sus licencias: [TERCEROS.md](TERCEROS.md)
- Avisar de un fallo de seguridad: [SECURITY.md](SECURITY.md)
- Colaborar: [CONTRIBUTING.md](CONTRIBUTING.md)
- El nombre y el logotipo: [MARCA.md](MARCA.md)
- Protección de datos para quien lo instala: [legal/](legal/)

# Mapa del código de OCTOPUS — para saber qué tocar

> Guía para orientarse rápido. Dice **qué hace cada parte** y **qué archivo tocar** para cambiar cada cosa.
> Todos los archivos de código llevan arriba una explicación de para qué son.

## Cómo funciona, en pocas palabras
El **servidor** (un contenedor Docker, o instalado nativo en Windows/Mac) tiene un **panel web**. Cada **equipo** de
la empresa lleva un **agente** que, cada pocos segundos, le pregunta al servidor «¿algo para mí?» por HTTPS, hace lo
que haya (copias, etc.) y responde. El servidor **nunca entra** en los equipos: por eso funciona sin abrir puertos.

## Las carpetas
- `lib/` — El servidor y el panel (casi todo el cerebro está aquí)
- `templates/` — Las pantallas del panel (HTML)
- `agentes/` — El programa que va en cada equipo (`zerotouch_agent.py`), el de monitorización (`octopus_monitor.py`) y el de copias de máquinas virtuales (`octopus_vms.py`), el de bases de datos (`octopus_bd.py`) y el de la imagen de disco de Windows (`octopus_imagen.py`, con wbadmin)
- `tests/ci/` — Pruebas automáticas que GitHub pasa en cada cambio (Linux, Windows y Mac)
- `legal/` — Textos legales (licencia, privacidad, plantillas para la empresa) — se ven en el panel en «Legal y privacidad»
- `herramientas/` — Preparar una versión (`preparar_version.sh`), crear el manifiesto, firmarla (José) y comprobarla antes de publicar
- `install/` — docker-compose y la sala de análisis de incidentes
- `install/nas/`, `install/unraid/`, `install/proxmox/` — paquetes fáciles: compose para NAS/Portainer, plantilla de Unraid, contenedor LXC de Proxmox en un paso (guía: `INSTALAR_EN_NAS.md`)
- `.github/workflows/imagen.yml` — publica la imagen `ghcr.io/josemurajo/octopus` (amd64 + arm64): `edge` cuando pasan las pruebas, `latest`/`stable`/`X.Y.Z` con cada versión firmada
- `.github/workflows/publicar.yml` — cuando José sube `MANIFIESTO.sig`: comprueba la firma y pasa la versión a la rama `publicado` (la que descargan los servidores), crea la *Release* y la imagen
- `herramientas/FIRMAR_VERSION.bat` — lo que usa José para firmar: doble clic, frase de paso, y pega la firma en el chat
- `PROBAR_OCTOPUS.wsb` + `herramientas/sandbox/` — prueba completa en el Espacio aislado de Windows (no deja rastro en el PC)
- `lib/casa.py` + `templates/bienvenida.html`, `casa.html` — «¿casa o empresa?», modo casa: proteger este ordenador, elegir el disco de las copias y pasarlas
- `agentes/octopus_discreto.py` — modo discreto: la copia va despacio o en «no molestar» si el usuario juega o usa el equipo a fondo
- `lib/permisos.py` — Windows: deja las carpetas del servidor (programa, datos, copias) solo para SYSTEM y Administradores (lo llama `servidor.py` al arrancar)
- `lib/carpeta_imagenes.py` — Windows: la carpeta compartida del servidor para las imágenes de disco (usuario propio y contraseña; botón en la página «Imagen de disco»)
- `lib/destinos.py` + `templates/destino.html` — destinos de copia: un equipo copia directo a otra carpeta, NAS o S3 (OCTOPUS manda y vigila)
- `lib/ubicacion.py` — dónde están las copias (país/UE), lo que cobra cada nube por sacar datos y cuánto tarda recuperar un equipo (función `donde_y_coste`)
- `lib/tunel.py` + `herramientas/tunel_servidor.sh` — equipos en la nube: túnel WireGuard (claves, configuraciones; el script del servidor lo activa) (función `tunel_nube`)
- `lib/indice.py` — índice de archivos de cada copia: buscar y explorar al momento (lo usa `lib/agentes.py`; la noche lo mantiene)
- `DATOS_DEL_AUTOR.txt` — el nombre y los correos públicos de José (privacidad, seguridad): el panel los lee de aquí
- `CHANGELOG.md`, `PUBLICAR_VERSION.md`, `CLAUDE.md` — lista de cambios por versión, guía de José para firmar, reglas del proyecto para quien lo mantiene
- `maquinas/` (al lado) — El laboratorio de pruebas con máquinas virtuales

## Los archivos de `lib/` (el cerebro)
- `admin_panel.py` — El panel web entero (Flask): cada página y cada botón. *Tócalo para* cambiar una página, un botón o una regla del panel.
- `funciones.py` — La **lista** de todo lo que se puede encender/apagar/ajustar. *Tócalo para* añadir una función nueva, cambiar su texto, su nivel (básico/experto) o si viene encendida.
- `config_manager.py` — Guarda y lee los ajustes en la base de datos. *Tócalo (rara vez) para* cómo se guardan los ajustes.
- `ordenes.py` — La **cola** de órdenes para los agentes. *Tócalo para* cambiar cómo el servidor manda trabajo a los equipos.
- `agentes.py` — Da de alta equipos y prepara sus instaladores. *Tócalo para* el alta de equipos y los paquetes de instalación.
- `alta_equipos.py` — Empaqueta el instalador del agente (con el monitor dentro). *Tócalo para* qué archivos se le meten al agente.
- `mantenimiento.py` — Tareas de cada noche: borrar copias viejas, verificar, copia del servidor, buscar versión nueva. *Tócalo para* el mantenimiento automático.
- `incidentes.py` — Respuesta a ataques (aislar, copia forense, restaurar). *Tócalo para* cómo se actúa ante un ransomware.
- `custodia.py` — Cadena de custodia de cada incidente (cada paso con hora UTC y la huella del anterior; no se puede cambiar ni borrar), firma del servidor y sello de tiempo. *Tócalo para* lo que va en el acta.
- `analisis_basico.py` + `sandbox_cliente.py` — La sala de análisis: examina un archivo del ataque en memoria (tipo real, pistas, IPs, carteras…) sin ejecutarlo ni sacarlo al disco.
- `paquete_policia.py` — El «Preparar paquete para la policía»: .zip con acta, huellas, pistas y las muestras cifradas aparte.
- `seguridad.py` — Bloqueo de atacantes, avisos de acceso nuevo, doble aprobación. *Tócalo para* las capas de seguridad del panel.
- `dosfa.py` — Doble autenticación con el móvil (TOTP). *Tócalo para* la 2FA (códigos, recuperación, quitar).
- `identidad.py` — Entrar con los usuarios de la empresa (LDAP/AD, RADIUS, OIDC). *Tócalo para* la conexión con Active Directory, Microsoft 365, etc.
- `monitor.py` — Monitorización de equipos (guarda lo que mandan, historial, avisos). *Tócalo para* la monitorización en el servidor.
- `avisos.py` — **Catálogo** de avisos: cada problema con su código, qué pasa, por qué importa y los pasos para arreglarlo. *Tócalo para* el texto de un aviso o su botón «Solucionar».
- `legal.py` — Enseña los textos legales en el panel (convierte los .md a web, sin dejar meter HTML). *Tócalo para* la página «Legal y privacidad».
- `sugerencias.py` — El botón «Enviar sugerencia o problema» (al buzón de soporte). *Tócalo para* el soporte.
- `informe.py` — El informe mensual. *Tócalo para* el informe.
- `consola.py` — El modo consola (`octopus.sh buscar-equipos`): buscar y proteger equipos sin navegador. *Tócalo para* el modo texto/ventanas.
- `servidor.py` — Arranca el servidor (TLS, pone en marcha el panel y el mantenimiento). *Tócalo para* el arranque.
- `firma.py` — Comprueba la firma de las versiones (para que una actualización no sea falsa). *Tócalo para* la firma de versiones.

## Cómo cambiar las cosas más habituales
- **Encender una función de serie, o cambiar sus opciones** → `lib/funciones.py` (la lista `FUNCIONES`). `defecto`
  = si viene encendida; `nivel` = básico o experto; `en_pruebas: True` = hecha pero apagada hasta probarla en
  equipos reales (el usuario la enciende a sabiendas). Al terminar de probarla, se le quita `en_pruebas`.
- **El aspecto del panel** (colores, tipografía, cabecera, pie) → `templates/base.html`.
- **El texto de una pantalla** → su archivo en `templates/` (el nombre coincide con la página).
- **Un aviso nuevo, o cambiar qué dice y qué botón tiene** → `lib/avisos.py`.
- **Qué recoge la monitorización** (y qué no se guarda nunca) → función en `lib/funciones.py` (opciones de
  `monitorizacion`) y `lib/monitor.py` (`_privacidad`).
- **Copias de bases de datos** → `agentes/octopus_bd.py` (cada motor: detectar, cómo entrar, copiar, recuperar); el
  panel en `lib/admin_panel.py` (rutas `/equipos/<id>/bd`) y `templates/bd.html`; cada cuánto lo decide `bd_loop()` en
  el agente; cuánto se guardan, en `lib/mantenimiento.py` (etiqueta `bd`).
- **Copias de máquinas virtuales** → `agentes/octopus_vms.py` (cada hipervisor: detectar, copiar, recuperar); el
  panel en `lib/admin_panel.py` (rutas `/equipos/<id>/vms`) y `templates/vms.html`; cuánto se guardan, en
  `lib/mantenimiento.py` (etiqueta `vm`).
- **Modo multiempresa** (varios clientes) → función `multiempresa` en `lib/funciones.py`; en `lib/admin_panel.py` los
  helpers `_cliente_de`/`_clientes_resumen` y las rutas `/clientes` y `/equipos/<id>/cliente`; `templates/clientes.html`.
- **Textos legales** → los `.md` de `legal/` (se ven solos en el panel). La lista de cuáles se enseñan, en
  `lib/legal.py` (`DOCUMENTOS`).
- **El nombre del autor / la atribución** → `NOTICE`, `AUTHORS` y la cabecera de cada archivo de código.

## Las pruebas
- **GitHub** pasa solas las de `tests/ci/` en cada cambio (ver `.github/workflows/pruebas.yml`). Si algo falla, no
  se publica.
- Antes de cambiar `VERSION`, se pasa la **batería del laboratorio** (`maquinas/`), que prueba con máquinas de verdad.
- Regla de oro: **cada función nueva, su prueba**. Así una mejora no rompe lo que ya iba.

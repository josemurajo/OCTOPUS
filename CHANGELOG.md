# Cambios de OCTOPUS Zero-Touch

Cada versión publicada va firmada por José Murillo Rajo. Los servidores se actualizan solos (o desde el panel) y solo
instalan versiones con esa firma. Lo más nuevo, arriba.

## Próxima versión

- **Comprobar la imagen:** ya no da por dañada la descripción de la imagen (BackupSpecs.xml) cuando Windows la escribe
  en otra codificación (pasó con la imagen real del portátil); si de verdad está rota, dice dónde.

## 3.1.15 - 2027-01-01

- **Los equipos vuelven a actualizarse solos:** la 3.1.14 añadió un archivo nuevo al agente y los agentes anteriores
  no sabían guardarlo, así que se quedaban en «los archivos no han llegado bien». Ahora el servidor les manda primero
  lo que conocen y, ya al día, piden el resto; y el agente acepta por sí solo los módulos nuevos que vengan después.

## 3.1.14 - 2027-01-01

- **Buscar equipos en la red:** ya no salen por defecto los que protege OCTOPUS («Ver N ya protegidos»), botones
  «Seleccionar todos / Ninguno / Solo los que tienen SSH», «Mismo usuario y contraseña para todos» y, si el servidor
  tiene su clave SSH, la contraseña puede ir vacía (también en Windows, avisando). Código de Antigravity (encargo 17).
- **Reinstalar o cambiar de sistema (en pruebas, aún no borra nada):** catálogo de sistemas con su huella oficial,
  descarga bajo demanda a una carpeta del servidor, la ISO oficial de Windows la pone la persona, y botones solo con
  lo que vale para cada equipo. Código de Antigravity (encargo 18).
- **Recuperar el ordenador entero a distancia:** doble aprobación, no se da por terminada antes de que el equipo
  vuelva de verdad, y el progreso no se pierde si el panel se reinicia (encargo 16).
- **Recuperar el ordenador entero a distancia (en pruebas):** en la página «Imagen de disco», un botón con
  riesgo (hay que escribir el nombre del equipo) hace que un Windows que todavía arranca se reinicie una sola vez en
  su menú de recuperación, se conecte solo a la carpeta de la imagen y la ponga, sin nadie delante. Antes de borrar
  nada comprueba que llega y ve la imagen; si no, vuelve solo a Windows intacto. El progreso sale en el panel y al
  terminar se cambia la contraseña de la carpeta. Código de Antigravity (revisión 15).
- **Imagen de disco comprobada de verdad, sin nadie delante:** si se guarda en el servidor OCTOPUS, al acabar se abre
  en solo lectura y se mira que Windows y unos archivos se leen bien (y hay un botón «Comprobar la imagen ahora»,
  que funciona con el equipo apagado). La fecha sale a la española y en hora de aquí (antes «12/31/2026-21:39»), y
  la página explica que sin pendrive basta Mayúsculas + Reiniciar. En una carpeta con varios equipos ya no se
  mezclan sus imágenes (revisión 14 de Antigravity).
- **Recuperar archivos:** la copia que se abría por defecto podía ser la de una máquina virtual (la más reciente);
  ahora solo salen las de archivos. Con el código largo de una copia, ya sale elegida y con su fecha.

## 3.1.13 - 2027-01-01

- **Máquinas virtuales «para tontos»:** OCTOPUS las encuentra solo (cada 30 minutos) y, si hay alguna que no se
  copia, sale un aviso con dos botones: «Copiar todas» o «Elegir cuáles». Una máquina nueva no se copia sola: vuelve
  a salir el aviso. La copia de máquinas virtuales ya no está «en pruebas» y viene encendida (probada con VirtualBox:
  30,6 GB en 6 minutos). Arreglos: un disco «DISCO.VDI» en mayúsculas se colaba en la copia normal en Windows; con
  «solo la máquina virtual», a las 26 h el reloj se ponía en rojo y la copia se repetía cada 10 minutos, tras un
  ataque podía restaurar carpetas viejas, y la prueba semanal daba un falso fallo (revisiones 12 y 13 de
  Antigravity). Cambiarle el nombre a una máquina ya no corta su copia, guardar con el equipo apagado ya no borra
  lo elegido, y desmarcarlas todas es «no copiar ninguna» (no un fallo cada noche).
- **Recuperar archivos desde el panel:** al pulsar «Recuperar» en la ventanita, el «¿Seguro?» salía debajo de
  ella, invisible, y no pasaba nada. Ya sale encima.

## 3.1.12 - 2026-12-31

- **«Pasar a un ordenador nuevo» entre sistemas distintos** (Windows ↔ Linux ↔ Mac): antes fallaba siempre (buscaba
  la carpeta con la ruta a la manera del equipo nuevo). Ahora propone el destino a la manera del nuevo (C:\Users\pepe\
  Fotos → /home/jose/Fotos; todas las personas juntas, a una carpeta «Desde-<equipo>»), arregla los nombres que
  Windows no admite («Captura 10:30.png» → «Captura 10_30.png»), nombres con corchetes, archivos de solo lectura,
  lo traído deja de ser de root en Linux y Mac, y se sigue copiando aunque quede fuera de las carpetas de siempre
  (revisiones 10 y 11 de Antigravity). Nombres reservados (CON, NUL), los que solo se distinguen por mayúsculas y
  las carpetas compartidas de verdad (Public, Shared) también.
- Si la restauración tras un ataque devuelve casi todo, el incidente dice cuántos archivos faltan y cuáles, en vez
  de «falló» a secas.

## 3.1.11 - 2026-12-31

- **La restauración tras un ataque ya no baja la copia entera.** Visto en la prueba de ataque del 31/12 con la 3.1.10:
  la copia forense tardó 33 segundos, pero después la restauración bajaba todo C:\Users (40 GB) a una carpeta
  temporal y lo copiaba encima: más de una hora. Ahora devuelve solo lo que el ataque cambió y lo que el virus
  borró, y aparta a la cuarentena lo nuevo (los archivos cifrados, la nota de rescate). Si no se sabe qué cambió,
  se hace la completa, como antes. Compara el disco con la lista de la copia sana (tamaño y fecha), así no se escapa
  lo que el virus cifre durante la copia forense; nombres con corchetes («Factura [2026].pdf») y archivos de solo
  lectura ya se recuperan bien (revisión 9 de Antigravity).

- **Sala de análisis:** en el servidor Windows los motivos salían sin tildes («extensi�n t�pica»): arreglado. Un
  script que descarga algo de internet y lo ejecuta (lo típico de un cargador de virus) ya sale como riesgo alto.
- **Incidente:** si al principio no se aisló (equipo aprendiendo) y después sí, ya no dice «no se ha aislado».
- Si la restauración tras un ataque falla, queda escrito en el registro del agente.

## 3.1.10 - 2026-12-31 (copia forense rápida, panel en el móvil y sin cuelgues)

- **El panel ya se usa bien en el móvil.** Hay un botón «☰ Menú» en vez de la fila de enlaces cortada. Cada fila de
  las tablas (equipos, incidentes, copias…) se ve como una tarjeta con todos sus datos y su botón. Antes se escondían
  columnas sin avisar, también la del botón «Abrir», y por eso un incidente parecía no tener información.
- En «Incidentes», pulsar el nombre del equipo abre el incidente.
- Las copias hechas hasta 2 minutos antes de un ataque se marcan como sospechosas (el cifrado pudo empezar antes);
  ahora el texto lo dice: «hecha durante un ataque o justo antes».
- Dos clics seguidos en un botón importante ya no abren dos ventanitas de «¿Seguro?» una encima de otra.
- **El panel ya no se cuelga con el disco lento** (visto el 30/12: 25 minutos sin contestar mientras un equipo
  subía 37 GB a la cuarentena). Revisión 8 de Antigravity:
  - la base de datos ya no espera al disco en cada cambio (modo WAL con escritura normal);
  - los equipos preguntan cada 2 s si hay órdenes, y si no las hay ya no se escribe nada;
  - un navegador o un móvil que abre la conexión y no saluda ya no deja el panel entero esperando 5 minutos;
  - la ficha del equipo no vuelve a leer todas las copias en cada recarga automática.
- **La copia forense ya no tarda horas.** Visto en la prueba de ataque del 30/12 en el portátil: copiaba todo
  C:\Users al almacén de cuarentena (vacío la primera vez), tardaba más de una hora, se pasaba del tiempo y el equipo
  se quedaba aislado sin restaurar. Ahora guarda solo lo que hace falta para la denuncia: lo que recogió el agente, lo
  que señaló el detector, todo lo que cambió en las últimas 48 horas (el ataque y lo último del usuario) y el registro
  de cada usuario. Y los dos intentos juntos caben siempre en el tiempo que espera el servidor.
  - Lo cambiado se cuenta desde la copia limpia que se va a restaurar (no solo 48 h), y van todos los archivos
    cambiados aunque sean miles. Si no da tiempo a mirarlo todo, se copia todo como antes: nunca se pierde nada.
  - Revisión 5 de Antigravity: en Windows también cuenta como cambiado lo sobrescrito con una fecha vieja (al
    descomprimir, al copiar de un USB o si el virus falsea la fecha); los archivos sueltos y los enlaces de carpeta
    se tratan bien; y todo, recoger y copiar, cabe en la hora que espera el servidor.
  - La copia forense mira también la carpeta temporal de cada usuario (las copias normales no la guardan), que es
    justo donde suele esconderse el virus. Deja fuera los discos virtuales, el correo de Outlook y los archivos de
    OneDrive que solo están en la nube (revisión 6 de Antigravity).
- Revisión 5 de Antigravity en el panel: las tarjetas del móvil no se activaban (el script iba antes que la página)
  y por lo mismo las barras de «Copiando…» no avanzaban solas; al imprimir ya no salen tarjetas.

## 3.1.9 - 2026-12-29 (sala de análisis para denunciar, fallos «de red de casa» y de seguridad)

- **Revisión 3 de Antigravity, antes de publicar:**
  - **Tras un apagón mientras se pasaban las copias a otro disco, el almacén ya no se queda parado para siempre.**
    Además, el almacén se para enseguida y nunca se copia mientras escribe.
  - **El paquete para la policía no pierde nada en un ataque grande.** Lo que recogió el equipo en el momento del
    ataque (procesos, conexiones, manifiesto) va siempre, aunque el ataque tocara cientos de archivos.
  - El paquete **se prepara aparte, sin dejar colgado el panel**, y sin llenar la memoria del servidor. También enseña
    su huella para anotarla en la denuncia y si se consiguió el sello de fecha.
  - En Windows, la copia forense recoge **lo que arranca solo de cada usuario** (donde se esconde casi todo el
    malware) y los textos salen con sus tildes.
  - La clave con la que el servidor firma los paquetes **va en la autocopia del servidor**. Si se reconstruye el
    servidor, sigue siendo la misma.
  - En el acta queda **quién** hizo cada cosa (usuario e IP), no «panel».
  - Antes de quitar «Conservar para denuncia» se pregunta «¿Seguro?». Y se avisa de que nunca se suba el archivo a
    VirusTotal, solo su huella.
  - Otros arreglos:
    - correo por el puerto 465 y con tiempo máximo de espera;
    - la barra de progreso ya no mantiene la sesión abierta;
    - en Windows se pueden borrar las salas antiguas y «Estado de la red» funciona;
    - el actualizador funciona con espacios en la ruta;
    - una versión descargada con enlaces simbólicos se rechaza;
    - los administradores del equipo se leen aunque haya cuentas borradas.
  - Comprobación final de Antigravity (revisión 4): si el paquete no se puede preparar, ahora se dice por qué.

- **Sala de análisis nueva, pensada para denunciar.** Diseñada y revisada con Antigravity.
  - **El antivirus ya no borra las pruebas.** Antes la sala sacaba los archivos del ataque al disco del servidor y
    Windows Defender los borraba en segundos. Ahora cada archivo se lee a la memoria, se examina sin ejecutarlo y no
    toca el disco.
  - **Ya no hay consola para ejecutar comandos** en la sala. Lo que hacía falta ya lo enseña sola: el tipo real, las
    IPs, webs, correos y carteras de criptomoneda que lleva dentro, y a qué apunta un acceso directo trampa.
  - **Cadena de custodia**: cada paso del incidente queda anotado con su hora exacta (UTC) y la huella del paso
    anterior. No se puede cambiar ni borrar, y si alguien lo toca a mano se nota (aviso OCT-SALA-02).
  - **Huellas tomadas en el equipo atacado.** Las huellas SHA-256 se calculan en el propio equipo, junto con procesos,
    conexiones, lo que arranca solo, los registros de Windows y el reloj.
  - **La copia forense ya no falla en Windows.** Con el sistema encendido, algunos archivos están siempre abiertos y la
    copia daba error. Ahora usa una instantánea del disco, y si aun así queda algún archivo bloqueado, la copia vale
    igual. Antes, en ese caso, tampoco se recuperaba el equipo.
  - **«Conservar para denuncia o perito»**: mientras está marcado, nadie puede destruir las pruebas, ni sin querer.
  - **«Preparar paquete para la policía»**: un .zip que se abre en cualquier ordenador. Lleva el acta, las huellas,
    las pistas, la firma del servidor y un sello de tiempo gratuito, para el que solo se envía la huella. Las muestras
    del virus van cifradas aparte. Ya no hace falta 7-Zip, y la contraseña se guarda cifrada.
- **Seguridad: las carpetas del servidor en Windows, solo para el sistema y los administradores.** Instalado en otro
  disco (D:\OCTOPUS), heredaba los permisos del disco y cualquier cuenta del PC podía cambiar OCTOPUS (que funciona
  como SYSTEM), leer sus contraseñas o **borrar las copias**. El servidor lo arregla solo al arrancar.
- **El servidor cambia de IP y todo sigue funcionando.** En casa el router da las IP solas: tras un apagón el PC del
  servidor puede tener otra y los equipos se quedaban sin servidor. Ahora el servidor renueva su certificado con la IP
  nueva y cada equipo lo busca solo en la red (solo acepta al que tiene SU certificado).
- **Imagen de disco en el servidor con un botón**: «Guardarla en el servidor OCTOPUS» prepara la carpeta compartida,
  un usuario propio y su contraseña. Antes, guardarla en una carpeta de red fallaba siempre en casa (el agente es
  SYSTEM y Windows no le dejaba entrar sin usuario y contraseña). También se pueden poner a mano para un NAS.
- **Copiar a una carpeta de red** (destinos): ahora con usuario y contraseña, por el mismo motivo.
- **«Restaurar limpio» ya no borra lo que no se copia**: antes vaciaba la carpeta entera y se perdían, por ejemplo,
  los perfiles del navegador y los programas de AppData\Local. Ahora lo que no estaba en la copia se aparta a una
  cuarentena (se puede recuperar) y lo que nunca se copia no se toca.
- **Lo recuperado vuelve a ser de su dueño** (antes quedaba a nombre de SYSTEM). Visto en el portátil de pruebas.
- **Barra de copia en copias rápidas**: antes se quedaba en «0 %»; ahora se mueve y dice cuánto lleva mientras mira
  qué ha cambiado.
- **Firmar sin frase de paso** (opcional): `herramientas/QUITAR_FRASE_FIRMA.bat`, una sola vez.

## 3.1.8 - 2026-12-29 (los equipos se actualizan solos y arreglos de la prueba con el portátil)

- **Recuperar en Windows aunque las mayúsculas no coincidan**: Windows no distingue «PRUEBA» de «prueba», pero al
  buscar dentro de la copia sí se distinguían, y una carpeta pedida con otras mayúsculas «no estaba en la copia».
  Visto en la prueba con el portátil (la recuperación, con el nombre exacto, salió perfecta: 4 de 4 archivos idénticos).
- **Rutas con tildes en Windows**: lo que contesta el motor de copias se lee en UTF-8 (antes, con nombres como
  «Configuración local», la respuesta podía perderse entera).
- **Los equipos se actualizan solos** (Ajustes → Funciones, encendida de serie): cuando el servidor se actualiza, el
  programa de cada equipo se pone al día solo, sin ir a ellos. Espera a que no esté copiando, comprueba que los
  archivos han llegado enteros y que funcionan, guarda los de antes y, si algo sale mal, sigue con el de antes.
- **Horas bien en el servidor de Windows**: salían con una hora de menos (Windows malinterpretaba la zona horaria
  «Europe/Madrid» que le ponía el instalador y usaba la hora universal).
- **La página de actualización se refresca sola** mientras se actualiza (también mientras el panel se reinicia) y al
  terminar dice «Listo: ya tienes la versión…».
- **La copia de la versión anterior va dentro de la carpeta de OCTOPUS** en Windows (`version_anterior`), no al lado;
  la vieja de fuera se borra sola al guardar la nueva. «Volver a la versión anterior» sigue funcionando.
- **En Windows ya no salen comandos de Linux** («sudo bash…»): se dice lo que sirve en ese servidor.
- **Los discos de máquinas virtuales ya no van en la copia normal** si está activa «Copias de máquinas virtuales»
  (allí se copian bien, con la máquina quieta); antes salían en las dos, y en la normal podían salir rotos.
- **Pruebas automáticas más reales**: con 3.000 archivos con tildes y eñes, y fallan si el registro del agente tiene
  errores escondidos aunque la copia salga bien.
- **«¿Está listo para reinstalar?» más fino**: cuenta la memoria instalada (4 GB salían como 3,9 y «no valía» para
  Windows 11) y, si la tarjeta de red por cable está en error, lo dice así en vez de «no tiene».

## 3.1.7 - 2026-12-29 (barra de carga, un solo «Guardar», menos avisos que asustan)

- **Barra de carga mientras copia**: en la ficha del equipo, en Inicio y en el aviso sale «Copiando… 57 %» con una
  barra que se mueve sola, cuántos GB y archivos lleva y cuánto le queda. El botón «Hacer copia ahora» se apaga
  mientras tanto, y aunque se pulse muchas veces (o «Copiar todo», o el arreglo automático) no se pide otra copia.
  Al acabar, la página se recarga sola con el resultado.
- **Ajustes → Funciones con un solo «Guardar cambios»**: antes cada función tenía su botón (o se guardaba sola al
  pulsar). Ahora tocas lo que quieras, abajo sale «Tienes 3 cambios sin guardar» con «Guardar cambios» y «Deshacer»,
  y antes de guardar te dice la lista de lo que vas a cambiar. Si algo está mal, no se guarda nada a medias; y si
  intentas salir de la página sin guardar, te avisa.
- **Ajustes enseña qué tienes**: la tarjeta «Funciones» lista lo encendido (en verde) y lo apagado, con cuántas están
  en pruebas o solo en modo experto; cada una lleva directo a su sitio para encenderla.
- **Monitorización más clara**: si Windows no deja leer la temperatura del procesador, salen al menos las de la
  tarjeta gráfica y los discos, y explica por qué; las explicaciones de «Estabilidad» van separadas y sin «vez/veces»
  («se quedó colgado 20 veces»); y las gráficas recién activadas enseñan sus primeros puntos.
- **Menos avisos que asustan**: «El almacén se ha quedado bloqueado» ya no sale mientras un equipo está copiando (el
  bloqueo es de esa copia y se va solo), y los avisos del almacén ya no salen repetidos.

## 3.1.6 - 2026-12-28 (modo oscuro y primer paso de «Reinstalar o cambiar de sistema»)

- **Modo oscuro**: botón 🌙 arriba a la derecha en todas las pantallas (también en la de entrar). Se recuerda en
  cada navegador, y la primera vez sigue lo que tenga elegido el ordenador o el móvil.
- **Reinstalar o cambiar de sistema, primer paso** (en pruebas, modo experto): en la ficha de cada equipo,
  «Reinstalar o cambiar de sistema» comprueba si está listo (copia reciente, espacio, cargador, arranque moderno,
  Secure Boot, chip TPM, cifrado, licencia de Windows en la BIOS…) y dice qué se le podría poner: Windows 11 o 10,
  Linux, o reinstalar macOS en un Mac. De momento solo comprueba: no borra ni cambia nada. Lo siguiente, por partes
  y probado antes en un equipo de pruebas, es la reinstalación de verdad (ver pendientes/README.md).

## 3.1.5 - 2026-12-28 (arreglos de la primera prueba en un portátil de verdad)

Probado con el servidor en un PC con Windows 11 y un portátil viejo (2 núcleos, 4 GB) en la misma red.

- **Una sola copia a la vez**: el instalador lanzaba la primera copia y el agente, al arrancar, otra igual. Las dos
  copiaban lo mismo a la vez y cada una frenaba a la otra (en 8 minutos, 0,1 GB). Ahora la segunda espera su turno,
  también si la pide otro programa; y si el que copiaba se cierra de golpe, el turno queda libre solo.
- **El modo discreto ya no se frena por culpa de OCTOPUS**: para saber si estás usando el equipo, descuenta todo lo de
  OCTOPUS (el motor de copias y el propio agente) y el antivirus de Windows, que revisa cada archivo que se copia.
  Antes solo descontaba el motor de copias, y en un portátil sin nadie delante se ponía en «no molestar» sin parar.
- **El detector de ataques no se come el procesador**: repasaba todos los archivos cada 10 segundos (en el portátil,
  un 30 % del procesador sin hacer nada). Ahora no mira las carpetas que la copia tampoco guarda (cachés de
  programas) y, si repasar tarda mucho en ese equipo, espera más entre repasos (como mucho un 5 % del tiempo). Los
  archivos trampa se siguen mirando cada pocos segundos, así que un ataque se nota igual de rápido.
- **El agente recibe siempre la respuesta del servidor en Windows**: algunas respuestas llegaban cortadas
  («IncompleteRead»), y fallaban los ajustes de la copia y la monitorización. Arreglado en los dos lados: el servidor
  lee entera cada petición antes de contestar y el agente ya no pide cerrar la conexión.
- **Buscar los equipos de la red, a la vista**: en modo casa se apagaba la búsqueda, y no salía por ningún lado. Ahora
  Inicio ofrece «Buscar los otros ordenadores de casa», «Añadir equipo» empieza por «Buscar los equipos de mi red», y
  desde la búsqueda se añade un equipo con el nombre, el sistema y la IP ya puestos. Los servidores en modo casa la
  encienden solos al actualizar (una vez; luego manda lo que elijas).
- **Instalar en un Windows, sin líos**: primero el instalador de doble clic; lo de entrar por SSH con usuario y
  contraseña queda escondido en «Avanzado» (Windows no trae SSH encendido). Y al preparar el instalador ya no sale el
  aviso de «se entra en ese equipo con tu contraseña», que solo vale para el otro modo.
- **Detalles**: la pantalla «Tu ordenador» ya no se ve descentrada; el instalador del servidor en Windows deja su
  registro de pasos dentro de la carpeta de OCTOPUS (antes en `C:\ProgramData`, aunque se eligiera otra), y la
  contraseña de un solo uso ya no queda escrita en el registro de la instalación (`-Registro`).

## 3.1.4 - 2026-12-18 (instalación más clara, guías para leer en el móvil, modo discreto con AMD en Linux)

- **Modo discreto con gráfica AMD en Linux**: la copia ya nota que estás jugando también con una AMD en Linux (lee el
  uso de la gráfica que deja el propio sistema, sin instalar nada) y se pone en «no molestar». Antes, en Linux solo
  con NVIDIA; en Windows ya valía cualquier gráfica.
- **Al terminar de instalar el servidor, se ve claro dónde entrar**: una línea destacada «Abre en el navegador de
  cualquier ordenador o móvil de tu red: https://…». En Mac el navegador se abre ya con el panel (antes, después de la
  pregunta de buscar equipos), igual que en Windows; y en Linux también, si el equipo tiene escritorio.
- **Servidores sin escritorio** (Linux, Windows Server Core, un Mac por SSH): la contraseña de un solo uso sale ya en la
  propia pantalla de la instalación en los tres sistemas (antes, en Windows y Linux, solo decía en qué archivo estaba), y
  al final se repite la dirección del panel para que no se pierda tras buscar equipos.
- **Descargar e instalar, para cualquiera**: enlace de descarga (siempre la última versión firmada) y los pasos para
  Windows, Mac y Linux, al principio del README y con botón en la web. El README empieza con un índice que lleva a
  cada parte, y lo que hace OCTOPUS va en 5 grupos.
- **Guías que se leen bien en el móvil**: las tablas (README, mapa del código, seguridad, programas de terceros,
  laboratorio, pendientes) son ahora listas; fuera títulos repetidos y restos de «v2»; todos los enlaces comprobados.

## 3.1.3 - 2026-12-13 (máquinas en la nube, levantar en otra nube, buscar al momento, avisos nuevos)

- **Buscar y explorar al momento**: cada copia guarda una vez su lista de archivos (índice comprimido; una copia no
  cambia nunca). Buscar un archivo o abrir una carpeta lee esa lista en vez de recorrer la copia con restic: en la
  prueba, de 0,55 s a 0,01 s, con exactamente los mismos resultados (y la diferencia crece con el tamaño). Si falta un
  índice se busca como siempre y se prepara solo para la próxima vez; la noche prepara los de las últimas copias.
- **Mantenimiento nocturno más corto**: la limpieza de copias antiguas marca lo que sobra en cada grupo y limpia el
  almacén una sola vez (antes, hasta seis «prune» cada noche); el almacén de copias y el de cuarentena se comprueban a
  la vez.
- **Levantar un equipo en otra nube o VPS** (en pruebas, modo experto): botón «☁️ Levantar en otra nube» en la ficha.
  Asistente de 4 pasos que dice en cuál estás: crear la máquina nueva en cualquier proveedor, darla de alta (mismas
  carpetas y cliente, con su túnel si se usa; los datos se comprueban antes de crear nada), instalar OCTOPUS y, cuando
  se conecta, traerle los datos de la vieja (la última copia limpia ya elegida, sin sobrescribir nada).
- **Equipos en la nube (túnel WireGuard)** (en pruebas, modo experto): en «Instalar en el equipo» se elige si la puerta
  la abre la oficina (UDP 51820 en su router) o la máquina de la nube (en su cortafuegos de la nube, sin tocar el
  router). El instalador lleva su túnel (`octopus.conf`) y el agente habla con el servidor por `10.8.0.1`; en Linux se
  pone solo, en Windows y Mac con la app gratis de WireGuard. El panel no toca la red: el temporizador del servidor
  (`octopus.sh tunel`) lo activa en unos minutos, añade equipos sin cortar a los demás y lo quita si no queda ninguno.
  Aviso **OCT-TUN-01** si no se activa. Probado con WireGuard de verdad (oficina y nube en redes separadas).
- **Dos avisos nuevos** para «Dónde están tus copias» (función en pruebas):
  - **OCT-UE-01**: hay copias fuera de la Unión Europea (almacén externo o destino de un equipo), con lo que dice el
    RGPD y cómo pasarlas a una región europea. El botón «Lo sé, déjalo así» (pide confirmación) deja de avisar de esos
    sitios, pero vuelve a avisar si aparece uno nuevo.
  - **OCT-EQ-07**: la prueba de recuperación salió bien pero no se pudo medir cuánto tardaría recuperar el equipo
    entero. El botón «Repetir la prueba» se intenta solo (no toca ninguna copia) y el aviso se quita al medir bien.

## 3.1.2 - 2026-12-12 (Telegram que siempre llega, dónde están tus copias y cuánto cuesta recuperarlas)

- **Dónde están tus copias, cuánto cuesta y cuánto tarda recuperarlas** (en pruebas, Ajustes → Funciones): en la
  ficha de cada equipo y en Inicio sale en qué país está cada copia (servidor, destino propio y almacén externo), con
  la marca «Fuera de la UE» si sale de la Unión Europea (RGPD/NIS2), y lo que cobraría tu nube por sacar los datos
  (Amazon, Azure, Google, Backblaze, Wasabi, Cloudflare R2, Oracle, DigitalOcean, Hetzner; si no conoce la tarifa, lo
  dice). La prueba de recuperación semanal mide ahora lo que ocupa cada equipo y la velocidad, y dice cuánto tardaría
  recuperarlo entero. No se conecta a nada: solo mira la dirección del almacén.
- **Telegram:** los avisos largos (o varios a la vez) se mandan en varios mensajes; antes Telegram los rechazaba
  por pasar de 4.096 letras y solo llegaban por correo. Si Telegram falla sale el aviso **OCT-TG-01** con la causa
  (no le has escrito al bot, Chat ID mal, token cambiado, sin Internet) y el botón «Enviar una prueba a Telegram»,
  que se reintenta solo y quita el aviso cuando vuelve a ir. Los errores ya nunca enseñan el token del bot.

## 3.1.1 - 2026-12-07 (avisos que explican y arreglan, monitorización completa, web)

- **Avisos más claros:** cada aviso dice ahora también **por qué suele pasar**, además de qué pasa y cómo se
  arregla (en el panel, en el correo y en Telegram).
- **Avisos nuevos** para todo lo que puede fallar: bases de datos, máquinas virtuales, imagen de disco, copia
  completa, recuperar archivos, pasar a un ordenador nuevo, copia de Microsoft 365/Google, arranque por red, USB
  de rescate, despliegue y entrar en el panel.
- **Guía de todos los avisos**, con buscador: en el panel (Avisos → «Ver todos los avisos posibles») y en
  [SOLUCIONES.md](SOLUCIONES.md).
- **Monitorización mucho más completa** (casa y empresa):
  - **«¿Por qué va lento?»** explicado en frases («Chrome está usando 6 GB de memoria», «lleva 40 días sin reiniciarse»…).
  - **Tarjeta gráfica:** uso, temperatura y memoria (NVIDIA en todos los sistemas; AMD/Intel en Linux; uso en Windows).
  - **Estabilidad:** pantallazos, apagados de golpe y programas que se cuelgan.
  - **Seguridad:** cortafuegos apagado, portátil sin cifrar, muchos intentos de contraseña, administradores nuevos y
    piezas cambiadas (con botón «Es correcto»).
  - **Internet:** si funciona, cuánto tarda, cortes de las últimas 24 h y velocidad una vez al día.
  - **Programas instalados** (con buscador) y **programas que se abren solos al encender**.
  - **El propio servidor de OCTOPUS también se monitoriza**, sin instalar nada.
  - 10 avisos nuevos, cada uno con por qué suele pasar y cómo se arregla.
- **Copias cortadas (reinicio, cuelgue, apagón):** en cuanto el equipo vuelve a estar encendido, la copia sigue
  sola donde se quedó (sin volver a subir lo que ya subió). Si falla, se repite a los 20 minutos, hasta 3 veces.
- **Menos sustos:** si una copia falla, OCTOPUS la repite primero en silencio y solo avisa si vuelve a fallar.
- **Pantallazos y cuelgues explicados:** «Pantallazo 0x116: suele venir del controlador de la gráfica; actualízalo»,
  «Excel se cerró 6 veces por un complemento».
- **«Solucionar» también en lo nuevo:** repetir la copia completa, la de bases de datos, la de máquinas virtuales, la
  imagen de disco, la de la nube y el arranque por red (solos, sin riesgo); encender el cortafuegos y reiniciar un
  equipo que lleva semanas sin reiniciarse (con permiso); «Es correcto» para administradores y piezas nuevas.
- **«¿Seguro?» antes de lo importante:** una ventana que explica qué va a pasar (aislar un equipo, recuperar
  sustituyendo, dar un código de rescate o de despliegue, instalar, «Solucionar»…). El botón que se elige solo es
  «No», así que un clic o un Intro sin querer no hace nada. Al recuperar, si se elige sustituir, avisa de que se
  pierden los cambios posteriores.
- **Cuando OCTOPUS no puede arreglar algo solo, lo dice claro:** qué ha intentado, por qué no ha podido, por qué
  suele pasar y cómo arreglarlo tú.
- **Los avisos no desaparecen antes de tiempo:** al pulsar «Solucionar» (o mientras OCTOPUS lo arregla solo), el
  aviso sigue ahí con «🔄 Arreglándose ahora» y solo se quita cuando de verdad sale bien. Si algo se queda colgado,
  el botón sigue disponible: lo para en el equipo y lo empieza otra vez (lo ya copiado no se pierde).
- **«Tu caso»:** si el motivo real del fallo lo deja claro (sin sitio, sin conexión, contraseña mala, archivo en
  uso, almacén bloqueado…), el aviso dice cuál es tu causa y pone su arreglo el primero. Si no está claro, enseña las
  causas de siempre: nunca se inventa nada. El motivo ya no sale repetido.
- README con todo lo de la 3.1.0.
- **Web sencilla** del proyecto (`docs/`, para GitHub Pages) con pantallas de ejemplo.

## 3.1.0 - 2026-11-15 (rescate, arranque por red y despliegue)

- **Pasar a un ordenador nuevo:** si se rompe, lo cambias o reinstalas Windows, instalas OCTOPUS en el nuevo y traes
  tus carpetas desde la copia del viejo. Se cambia solo el nombre de usuario si es distinto, y no se sobrescribe nada.
- **Copias de máquinas de VirtualBox** (Windows, Linux y Mac), sin abrir VirtualBox. Viene «en pruebas».
- **Trabajar dentro de una máquina virtual:** en «Máquinas virtuales» se puede marcar que un ordenador solo es para
  trabajar en su máquina virtual (se copia solo la máquina, no las carpetas del ordenador) y qué equipo es esa máquina
  por dentro, si también tiene OCTOPUS. El panel enseña las dos cosas juntas.
- **Desplegar en varios equipos** (Linux): se prepara un ordenador modelo y, con un solo código, se copia a muchos
  a la vez (por red o con el pendrive). Cada uno sale con su nombre, su identidad y su propio OCTOPUS, y aparece solo
  en el panel. Viene «en pruebas».
- **Arranque por red** (servidor Linux): se enciende con un botón en Equipos. Un ordenador arranca el rescate de
  OCTOPUS pulsando F12 → «red», sin pendrive y sabiendo ya dónde está el servidor. No cambia nada de la red (el
  router sigue dando las direcciones). PCs modernos (también con «Arranque seguro») y antiguos. Viene «en pruebas».
- **USB de rescate:** para un ordenador que ya no arranca. Con un código de un solo uso del panel, el pendrive se
  trae las copias del equipo y deja un Linux como estaba en su disco (con su arranque) o saca los archivos de cualquier
  equipo a un disco USB. Viene «en pruebas».
- **Imagen de disco de Windows**, para cuando el ordenador ni arranca: con la herramienta que trae Windows, en un
  disco USB o una carpeta de red, sola cada pocos días y sin molestar si estás jugando. Se recupera con un USB de
  instalación de Windows, sin OCTOPUS. Viene «en pruebas».

## 3.0.0 - 2026-10-22 (primera versión para empresas)

**Copias**
- Ordenadores Windows, Linux y Mac con un agente que se instala solo; copia completa del equipo opcional.
- Máquinas virtuales de Hyper-V, KVM/libvirt y Proxmox, completas y sin pararlas. Viene «en pruebas».
- Bases de datos SQL Server, MySQL/MariaDB y PostgreSQL, cada día, cada 4 horas o cada hora. Se pueden recuperar
  como base nueva o descargar. Probado con los motores de verdad.
- Correo y archivos de Microsoft 365 (Exchange y OneDrive) y de Google Workspace (Gmail y Drive), con asistente
  paso a paso. Viene «en pruebas».
- Todo cifrado antes de salir del equipo; almacén con bloqueo contra borrado y copia externa con bloqueo por tiempo.

**Para casa o para empresa** (lo primero que pregunta)
- **Modo casa:** OCTOPUS en tu propio ordenador.
  - Se protege con un clic.
  - Las copias van a un disco USB u otro disco, con aviso si es el mismo disco y aviso de «conecta el disco».
  - El panel es más sencillo.
- **Modo discreto** (para todos): si la persona juega o usa el equipo a fondo, la copia se pone sola en «no
  molestar» y va casi parada; cuando lo deja, vuelve a toda velocidad. Sin ventanas y sin reinicios. En casa, el
  mantenimiento de la noche tampoco se nota y no actualiza mientras se usa el ordenador.
- **Icono «OCTOPUS te protege»** junto al reloj de Windows (encendido en casa): verde si todo va bien. Al pasar
  el ratón dice cuándo fue la última copia. Solo avisa si algo va mal.
- **Empresa:** OCTOPUS en una máquina aparte siempre encendida, con un icono en el escritorio del PC desde el que se
  maneja.
- **Destinos de copia:** un equipo puede copiar directo a otro disco, una carpeta de red, un NAS o un S3, «en lugar
  de» o «además» del servidor. OCTOPUS manda, vigila y avisa.

**Fácil de usar**
- Panel web en español, en modo básico (lo importante) o experto (todo).
- Avisos que explican qué pasa y se arreglan solos.
- Asistente para recuperar archivos.
- Funciones y módulos que se encienden y apagan desde la web.
- Modo multiempresa para técnicos que llevan varios clientes.
- Instalación en Linux, Windows o Mac.
- Paquetes fáciles para NAS Synology y QNAP, Unraid, Portainer, TrueNAS y Proxmox, con la imagen lista en GitHub.
- Buscar los equipos de la red y darlos de alta en grupo.

**Seguridad**
- Doble autenticación con el móvil.
- Bloqueo de quien prueba contraseñas.
- Aviso de acceso desde un navegador nuevo.
- Usuarios con papeles.
- Entrada con Active Directory/LDAP, OIDC o RADIUS (en pruebas).
- Sala aislada para analizar incidentes de ransomware.
- Kit de recuperación del servidor.
- Actualizaciones a distancia solo con versiones firmadas.

**Monitorización** (opcional y desactivada de serie): estado de los equipos, avisos y la nota informativa para los
trabajadores.

**Legal**: software libre AGPL-3.0, página «Legal y privacidad» y plantillas de protección de datos para la empresa.

Arreglado en esta versión: en una instalación nueva con doble autenticación obligatoria, el primer acceso se quedaba
dando vueltas entre «cambia la contraseña» y «activa el móvil».

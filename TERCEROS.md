# Componentes de terceros

OCTOPUS Zero-Touch (AGPL-3.0-or-later) usa estos componentes de otros proyectos, cada uno con su licencia.
Todas permiten usarlos junto a la AGPL-3.0. Los textos completos de cada licencia vienen con cada componente
(carpeta del paquete instalado, o la web del proyecto). Esta lista la genera `python herramientas/terceros.py`.

## Programas que se descargan al instalar

- **restic** — Las copias (en el servidor y en cada equipo). Licencia BSD-2-Clause · https://github.com/restic/restic
- **rest-server** — El almacén de copias del servidor. Licencia BSD-2-Clause · https://github.com/restic/rest-server
- **Python** — Ejecuta el servidor y el agente. Licencia PSF-2.0 · https://www.python.org
- **Docker CLI** — Sala de análisis (solo en el servidor Docker). Licencia Apache-2.0 · https://github.com/docker/cli
- **ansible-core** — Solo si se usa «octopus.sh desplegar» (agentes en muchos Linux a la vez): se instala entonces, aparte del código de OCTOPUS. Licencia GPL-3.0-or-later · https://github.com/ansible/ansible
- **smartmontools** — Salud del disco en la monitorización; se instala con el gestor de paquetes del sistema. Licencia GPL-2.0-or-later · https://www.smartmontools.org
- **WireGuard (wireguard-tools)** — Solo con «Equipos en la nube»: el túnel con las máquinas de la nube; se instala con el gestor de paquetes del sistema (o la app gratis en Windows y Mac) y se usa como programa aparte, sin copiar su código. Licencia GPL-2.0 · https://www.wireguard.com
- **YARA** — Análisis de archivos sospechosos (servidor Docker). Licencia BSD-3-Clause · https://github.com/VirusTotal/yara
- **OpenSSL** — Certificados del servidor. Licencia Apache-2.0 · https://www.openssl.org

## Bibliotecas de Python (`requirements.txt` y lo que necesitan)

- **bcrypt** 5.0.0 — licencia Apache-2.0 · https://github.com/pyca/bcrypt/
- **blinker** 1.9.0 — licencia MIT · https://github.com/pallets-eco/blinker/
- **certifi** 2026.7.22 — licencia MPL-2.0 · https://github.com/certifi/python-certifi
- **cffi** 2.1.1 — licencia MIT-0 · https://github.com/python-cffi/cffi
- **charset-normalizer** 3.5.1 — licencia MIT · https://charset-normalizer.readthedocs.io/
- **click** 8.5.0 — licencia BSD-3-Clause · https://github.com/pallets/click/
- **cryptography** 50.0.1 — licencia Apache-2.0 OR BSD-3-Clause · https://github.com/pyca/cryptography/
- **Deprecated** 3.0.0 — licencia MIT · https://github.com/laurent-laporte-pro/deprecated
- **Flask** 3.1.3 — licencia BSD-3-Clause · https://github.com/pallets/flask/
- **Flask-Limiter** 4.1.1 — licencia MIT · https://github.com/alisaifee/flask-limiter
- **flask-talisman** 1.1.0 — licencia Apache-2.0 · https://github.com/wntrblm/flask-talisman
- **gunicorn** 26.2.0 — licencia MIT · https://github.com/benoitc/gunicorn
- **idna** 3.19 — licencia BSD-3-Clause · https://github.com/kjd/idna
- **invoke** 3.0.3 — licencia BSD-2-Clause · https://github.com/pyinvoke/invoke
- **itsdangerous** 2.2.0 — licencia BSD · https://github.com/pallets/itsdangerous/
- **Jinja2** 3.1.6 — licencia BSD · https://github.com/pallets/jinja/
- **ldap3** 2.9.1 — licencia LGPL-3.0 · https://github.com/cannatag/ldap3
- **limits** 5.8.0 — licencia MIT · https://github.com/alisaifee/limits
- **markdown-it-py** 4.2.0 — licencia MIT · https://github.com/executablebooks/markdown-it-py
- **MarkupSafe** 3.0.3 — licencia BSD-3-Clause · https://github.com/pallets/markupsafe/
- **mdit-py-plugins** 0.6.1 — licencia MIT · https://github.com/executablebooks/mdit-py-plugins
- **mdurl** 0.1.2 — licencia MIT · https://github.com/executablebooks/mdurl
- **ordered-set** 4.1.0 — licencia MIT · https://github.com/rspeer/ordered-set
- **packaging** 26.3 — licencia Apache-2.0 OR BSD-2-Clause · https://github.com/pypa/packaging
- **paramiko** 5.0.0 — licencia LGPL-2.1 · https://github.com/paramiko/paramiko
- **platformdirs** 4.13.0 — licencia MIT · https://github.com/tox-dev/platformdirs
- **pyasn1** 0.6.4 — licencia BSD-2-Clause · https://github.com/pyasn1/pyasn1
- **pycparser** 3.0 — licencia BSD-3-Clause · https://github.com/eliben/pycparser
- **Pygments** 2.21.0 — licencia BSD-2-Clause · https://github.com/pygments/pygments
- **PyJWT** 2.15.1 — licencia MIT · https://github.com/jpadilla/pyjwt
- **PyNaCl** 1.6.2 — licencia Apache-2.0 · https://github.com/pyca/pynacl/
- **PyYAML** 6.0.3 — licencia MIT · https://pyyaml.org/
- **qrcode** 8.2 — licencia BSD · https://github.com/lincolnloop/python-qrcode
- **requests** 2.34.2 — licencia Apache-2.0 · https://github.com/psf/requests
- **rich** 15.0.0 — licencia MIT · https://github.com/Textualize/rich
- **textual** 8.2.8 — licencia MIT · https://github.com/Textualize/textual
- **typing_extensions** 4.16.0 — licencia PSF-2.0 · https://github.com/python/typing_extensions
- **urllib3** 2.7.0 — licencia MIT · https://urllib3.readthedocs.io
- **Werkzeug** 3.1.8 — licencia BSD-3-Clause · https://github.com/pallets/werkzeug/
- **wrapt** 2.5.1 — licencia BSD-2-Clause · https://github.com/GrahamDumpleton/wrapt
- **cheroot** (solo Windows) — licencia BSD-3-Clause · https://github.com/cherrypy/cheroot

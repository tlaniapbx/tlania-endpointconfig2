```
  ___               _          _ 
 |_ _|___ ___  __ _| |__   ___| |
  | |/ __/ __|/ _` | '_ \ / _ \ |
  | |\__ \__ \ (_| | |_) |  __/ |
 |___|___/___/\__,_|_.__/ \___|_|
```

Tlania es una distribución y una interfaz gráfica de código abierto para sistemas de comunicaciones unificadas, basada en [Issabel](https://www.issabel.org/ "Sitio de Issabel").

Usa como núcleo el software de PBX de código abierto [Asterisk©](http://www.asterisk.org/ "Página de Asterisk").

Endpoint Configurator
----

Detección y aprovisionamiento de teléfonos IP: escanea la red (nmap), identifica fabricante y
modelo, asigna cuentas de extensión y genera los archivos de configuración que los teléfonos
descargan por TFTP o HTTP. Incluye `phonesrv`, el servicio de directorio que consultan los
teléfonos (Yealink, Grandstream, Polycom, Cisco y otros).

Modernización (rama `modernization`)
----

Este fork porta el módulo a **AlmaLinux 10 + PHP 8.5 (Remi) + MariaDB 11.8 + Asterisk 24**,
junto con los forks `framework`, `firstboot`, `tlaniaPBX`, `pbx`, `system` y `agenda` (cuyas
bibliotecas usa `phonesrv`).

- **Empaquetado:** solo dependencias disponibles en AlmaLinux 10 y EPEL 10 (`nmap`,
  `tftp-server`, `python3-daemon`, `python3-mysqlclient`, `python3-paramiko`,
  `python3-tempita`); `php-simplepie` es opcional. Sin xinetd: el TFTP usa `tftpd-hpa`,
  configurado por `/etc/default/tftpd-hpa`, que sirve el directorio TFTP de la plataforma
  (`/srv/tftp` en Debian, 0775 root:asterisk). El archivo de Apache va en
  `/etc/apache2/conf-available/` y se habilita con `a2enconf`. Sin datos de Digium DPMA.
- **Python 3:** el motor `tlania-endpointconfig` y el detector `detect_endpoints` corren en
  Python 3.12. `eventlet` (no existe en EL10) se reemplazó por hilos de la biblioteca estándar
  y `py-Asterisk` por un cliente AMI propio (`ami.py`). Las clases por fabricante ya no usan
  `telnetlib` ni `urllib2`.
- **Asterisk 24 / PJSIP:** los registros se leen con `PJSIPShowContacts`, los teléfonos se
  reinician con `PJSIPNotify` (mismos eventos que tlaniaPBX; el `%post` crea
  `pjsip_notify.conf` si falta) y el puerto SIP sale de `pjsipsettings` (5060 por defecto).
  Las cuentas PJSIP cuentan contra el máximo de cuentas SIP del modelo. Los teléfonos Digium
  con DPMA ya no se soportan (dependían de chan_sip).
- **Seguridad:** token CSRF y POST obligatorio en todas las acciones que modifican datos; el
  estado de los eventos del servidor (SSE) vive solo en la sesión (antes el navegador podía
  indicar un archivo a leer y borrar); MAC e IP validadas de forma estricta; el socket del
  escaneo vive en un directorio privado bajo `/run`; las configuraciones generadas quedan en
  0644 (antes 0666 y reescribibles por TFTP); tokens de `phonesrv` aleatorios y el token
  `GLOBAL` solo entrega el directorio interno. `phonesrv/contacts.php` valida
  `EXTENSIÓN:CLAVE` con `paloACL::checkPassword()` (clave en claro contra el hash con sal); el
  MD5 de la clave ya no sirve como credencial (requiere `tlania-framework >= 5.0.0-14`).

**Pruebas:** `python3 -m unittest discover -s tests -p 'test_*.py'`,
`php tests/web_<nombre>_test.php` (`sse`, `security`, `pjsip`, `php85`) y
`bash tests/packaging_test.sh`. La capa de docker `endpointconfig` (repositorio de trabajo)
instala el RPM sobre la imagen de `emailmodule` para probarlo en vivo.

Paquete Debian (Debian 13)
----

El paquete `tlania-endpointconfig2` (versión `5.0.0.20`, continúa la numeración del RPM
`5.0.0-19`) se construye desde `debian/` (formato `3.0 (native)`).

Construcción (en Debian 13, desde la raíz del repositorio):

```sh
sudo apt-get build-dep ./
dpkg-buildpackage -us -uc -b
```

Instalación: `sudo apt-get install ./tlania-endpointconfig2_5.0.0.20_all.deb` junto con
`tlania-framework`, `tlaniapbx` y `tlania-agenda`.

- Menús y base de datos `endpointconfig`: el disparador de `tlania-framework` aplica
  `module.conf` (el id de menú antiguo `endpointconfig2` se elimina); los datos se borran solo al
  purgar.
- La raíz TFTP es la de la capa de plataforma (`/srv/tftp`, `0775 root:asterisk` mediante
  `tmpfiles.d`). Debian no permite que un paquete instale archivos en `/srv`: los archivos de
  los teléfonos viajan en `/usr/share/tlania-endpointconfig2/tftp` y la instalación copia, como
  `asterisk`, los que faltan, sin sobrescribir los cambiados.
- `tftpd-hpa` sirve `/srv/tftp` con `--secure` con su propio `/etc/default/tftpd-hpa`, que el
  paquete no toca (`setup/etc/default/tftpd-hpa` documenta esos valores).
- Plantillas propias del sitio: `/etc/tlania/endpoint-classes/tpl` (antes en `/usr/local`).
- Pruebas: `bash .github/ci/deb13.sh` (el paquete se construye y se prueba, pero no se instala
  en la CI porque `tlaniapbx` y `tlania-agenda` vienen de otros repositorios);
  `tests/deb_lifecycle_test.sh` se ejecuta como root en un contenedor
  `tlania/base:deb13-clean` con el conjunto completo.

License
----

GPLv2 or Later

>This program is free software; you can redistribute it and/or
>modify it under the terms of the GNU General Public License
>as published by the Free Software Foundation; either version 2
>of the License, or (at your option) any later version.

>This program is distributed in the hope that it will be useful,
>but WITHOUT ANY WARRANTY; without even the implied warranty of
>MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
>GNU General Public License for more details.

>You should have received a copy of the GNU General Public License
>along with this program; if not, write to the Free Software
>Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston, MA  02110-1301, USA.

### jQuery 3 (noviembre 2026)

Requiere `tlania-framework >= 5.0.0-11` (jQuery 3.7.1, jQuery UI 1.14.2). Ember 1.5.1 parchado para arrancar con jQuery 3; se eliminaron las APIs obsoletas de jQuery.
- Configuración de equipos: si ninguno de los seleccionados tiene IP conocida (escaneo de red) da un error claro; antes informaba éxito sin hacer nada.
- Escaneo de red: detecta los teléfonos Grandstream actuales (prefijos MAC C0:74:AD y EC:74:D7) y los modelos GXP1610/1615/1620/1628/1630 (probado con un GXP1610 real).
- Escaneo de red: si la página no siguió el progreso (pestaña cerrada), el escaneo ya terminado no queda "en curso" bloqueando nuevos escaneos o configuraciones; cancelar también lo limpia.
- RPM: al actualizar el paquete se aplican las actualizaciones de base de datos (el `%post` perdía la versión anterior y no aplicaba ninguna).
- Grandstream (interfaz JSON): se envía `Referer`; el firmware actual de los GXP16xx rechazaba el login con HTTP 403.
- Configuración de equipos: si la página no siguió el progreso, la configuración ya terminada no queda "en curso" bloqueando nuevas acciones; su registro se guarda igual ("Ver log").
- Grandstream: se borra el servidor SIP de respaldo (failover) de cada cuenta; un teléfono traído de otra central lo seguía registrando a través de Tlania y fail2ban lo bloqueaba.
- Flujos de eventos (progreso del escaneo y de la configuración): usan un token propio en la URL, derivado del de la sesión y solo de lectura; el token que autoriza cambios ya no se acepta en la URL.
- Flujos de eventos: liberan el bloqueo de la sesión PHP mientras esperan; antes las demás peticiones del usuario quedaban bloqueadas hasta 2 minutos durante un escaneo o una configuración.

Créditos y licencia
----

Tlania está basada en [Issabel](https://www.issabel.org/) y es software de código abierto. Este repositorio conserva las licencias y los avisos de copyright del software original (ver la etiqueta `License` del paquete y las cabeceras de cada archivo).

La modernización de esta versión (AlmaLinux 10, PHP 8.5, Asterisk 24 y MariaDB 11.8) fue realizada por **Evert Daniel Romero Garrido** ([taniapbx@gmail.com](mailto:taniapbx@gmail.com)).

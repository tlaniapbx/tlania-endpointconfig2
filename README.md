<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/logo-horizontal-fondo-oscuro-640.png">
    <img src="docs/images/logo-horizontal-640.png" alt="Logotipo de Tlania PBX: emblema de la T con greca y el nombre TLANIA PBX" width="420">
  </picture>
</p>

<h1 align="center">Configurador de teléfonos de Tlania</h1>

<p align="center">
  <strong>Encuentra los teléfonos IP de la red y los deja listos para usar.</strong><br>
  Parte de <strong>Tlania</strong> · Basado en <strong>Issabel 5</strong> · Software libre<br>
  <strong>Versión 0.1.0-beta.1 (beta)</strong>
</p>

> **Versión beta.** Tlania funciona de punta a punta y las funciones de la versión 0.1.0 ya están
> definidas, pero sigue en pruebas y corrección de errores: todavía puede cambiar y tener errores.
> Recomendamos probarla en equipos de prueba y no en una central que esté dando servicio. Los
> comentarios y reportes de errores son bienvenidos.

<p align="center">
  <img src="docs/images/greca_escalonada_piramide.png" alt="" width="820">
</p>

## ¿Qué es?

El **Configurador de teléfonos** busca los teléfonos IP conectados a la red, reconoce su marca y
modelo y les envía su configuración: así cada teléfono queda con su extensión sin teclear
nada en el aparato.

## ¿Qué permite hacer?

- **Buscar teléfonos** en la red e identificar fabricante y modelo.
- **Asignar extensiones** a cada teléfono y enviarle su configuración.
- **Directorio en el teléfono:** los teléfonos consultan los contactos de la central.
- **Marcas compatibles:** Yealink, Grandstream, Polycom, Cisco y otras.

## Dentro de Tlania

Aparece en el menú PBX de la consola web y usa las extensiones creadas en TlaniaPBX y los
contactos de la Agenda.

Como todo Tlania, habla español de México de serie: los mensajes de voz que escuchan quienes
llaman los pone **Tania**, la mascota del proyecto (ver [tlania-sounds-es-mx](https://github.com/tlaniapbx/tlania-sounds-es-mx)).

## Cómo obtenerlo

Viene incluido en Tlania. Se instala con la **imagen de instalación (ISO)** o con la
**instalación por red** sobre un Debian 13 recién instalado; las instrucciones, descargas y el
manual del usuario están en [tlania-distro](https://github.com/tlaniapbx/tlania-distro). Una vez instalado se administra desde el
navegador y se mantiene al día con las actualizaciones del sistema.

## Firmware y archivos de los fabricantes

Tlania no incluye firmware, tonos ni fondos de pantalla de los fabricantes de teléfonos: su
licencia no permite redistribuirlos. El paquete solo copia al directorio TFTP (`/srv/tftp`)
cuatro plantillas propias para teléfonos Cisco: `XMLDefault.cnf.xml`, `DialTemplate.xml`,
`dialplan.xml` y `syncinfo.xml`.

Si sus teléfonos los necesitan, descárguelos usted del sitio de soporte del fabricante, con
la cuenta y bajo las condiciones de licencia que este le pida, y cópielos a `/srv/tftp` con
dueño `asterisk`:

- **Cisco 7940/7960 (SIP):** copie la imagen de firmware SIP (`P0S3-*.sb2`, con sus archivos
  `.loads`, `.bin` y `.sbn`, y `OS79XX.TXT`). El configurador la necesita para escribir la
  configuración global de Cisco y elige la versión más alta que encuentre; sin ella, el
  configurador registra «Failed to find firmware file P0S*.sb2». Para que los teléfonos sin
  archivo propio carguen esa imagen, agregue su elemento `loadInformation` a
  `XMLDefault.cnf.xml`. Los tonos de timbre (`RINGLIST.DAT` y los archivos `.pcm`) también se
  copian ahí.
- **Fanvil X4, X6 y H5:** el fondo de pantalla se anuncia solo si existe
  `/srv/tftp/backgrounds/fanvil/<modelo>/BACKGROUND.bmp`.
- **Grandstream GXP2160:** el fondo de pantalla se anuncia solo si existe
  `/srv/tftp/backgrounds/grandstream/gxp21xx.jpg`.

## Sobre qué funciona

Tlania usa una base moderna y con soporte a largo plazo: **Debian 13**, **Asterisk 24 LTS**,
**PHP 8.4** y **MariaDB**.

Tlania sigue [Versionado Semántico](https://semver.org/lang/es/): la versión actual es una
versión beta y **1.0.0** será la primera versión estable. Los detalles están en el README de
[tlania-distro](https://github.com/tlaniapbx/tlania-distro#versiones).

## Basado en Issabel 5

Este componente continúa el trabajo de **Issabel 5**. Se conservan las licencias y los avisos
de autoría del software original; el proyecto se renovó para una plataforma actual y lleva
ahora el nombre de Tlania.

## El proyecto Tlania

Configurador de teléfonos de Tlania es una de las piezas del proyecto, que vive en
[github.com/tlaniapbx](https://github.com/tlaniapbx): la consola web
([tlaniaPBX](https://github.com/tlaniapbx/tlaniaPBX)), los módulos (reportes, seguridad, correo,
sistema y más), el motor de telefonía, las voces de Tania y la distribución completa con su
instalador y su manual ([tlania-distro](https://github.com/tlaniapbx/tlania-distro)).

**Para desarrolladores:** la guía para contribuir está en [CONTRIBUTING.md](CONTRIBUTING.md).

## Sobre este repositorio

Contiene el módulo de la consola web (`modules/endpoint_configurator`), el menú y la
configuración del módulo (`menu.xml`, `module.conf`), los scripts de instalación (`setup/`), el
empaquetado Debian (`debian/`) y las pruebas (`tests/`). Produce el paquete Debian
`tlania-endpointconfig2`. Las pruebas se ejecutan con `python3 -m unittest discover -s tests -p
'test_core_*.py'` (y `test_vendor_*.py`), `php tests/<prueba>_test.php` o
`bash tests/<prueba>_test.sh`, y la CI completa corre `.github/ci/deb13.sh` en un contenedor
`debian:13`. Los problemas se reportan en los
[Issues](https://github.com/tlaniapbx/tlania-endpointconfig2/issues) del repositorio.

## Licencia

GPL-2.0-only: los encabezados de los archivos fuente declaran «GPL Version 2» sin cláusula de versión posterior. Detalle y excepciones en [NOTICE](NOTICE) y [COPYRIGHT.md](COPYRIGHT.md). El aviso siguiente es el texto genérico del apéndice de la licencia GPL, no la licencia de este software:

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

Ver también `LICENSE`, `NOTICE` y las cabeceras de cada archivo.

Los componentes de terceros incluidos conservan su propia licencia; la lista completa, con
sus versiones y licencias, está en `THIRD_PARTY.md`.

Tlania se distribuye con paquetes de Debian 13; Tlania no es Debian ni está respaldada por el
proyecto Debian.

## Aviso sobre terceros

Todos los nombres de productos y empresas son marcas comerciales™ o marcas registradas® de sus
respectivos titulares; su uso no implica afiliación ni respaldo. ASTERISK y DAHDI son marcas
registradas de Digium, Inc.

## Créditos

Tlania está basada en [Issabel 5](https://www.issabel.org/) y es software de código abierto.
Este repositorio conserva las licencias y los avisos de copyright del software original.

Tlania es desarrollada por **Evert Daniel Romero Garrido**
([tlaniapbx@gmail.com](mailto:tlaniapbx@gmail.com)).

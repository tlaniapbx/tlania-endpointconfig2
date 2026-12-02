# Copyright - tlania-endpointconfig2

Este documento no constituye asesoría legal ni una certificación de cumplimiento legal. Los datos
provienen de las cabeceras de los archivos, de `git log`, de `THIRD_PARTY.md`, de `NOTICE` y de
`docs/legal/PROVENANCE.md`; los valores desconocidos se escriben `NOASSERTION`.

Tlania PBX es un proyecto independiente de código abierto basado en Issabel 5. Los avisos de
copyright originales se conservan sin cambios en cada archivo (el origen de este repositorio está
descrito en `docs/legal/PROVENANCE.md`). El titular del crédito de Tlania es Evert Daniel Romero
Garrido <tlaniapbx@gmail.com>; se registra solo para modificaciones propias verificadas o para
archivos originales, nunca para código de origen externo (*upstream*).

## Titulares por componente

| Componente | Titulares | Evidencia de licencia |
|---|---|---|
| Código original de los módulos (archivos con el encabezado de PaloSanto Solutions) | PaloSanto Solutions S.A. (2006); Issabel Foundation (2017, 2019, 2021, 2023); otros autores por archivo nombrados en las cabeceras | El encabezado dice «(GPL) Version 2», sin cláusula de versión posterior: GPL-2.0-only. Todos estos encabezados llevan etiqueta SPDX en el archivo |
| Archivos modificados por Tlania | Evert Daniel Romero Garrido <tlaniapbx@gmail.com>, 2026, solo donde el historial de git muestra un cambio sustancial | 19 archivos llevan un bloque «Modifications Copyright (C) 2026» debajo del aviso original sin cambios |
| Archivos escritos por primera vez por Tlania | Evert Daniel Romero Garrido <tlaniapbx@gmail.com>, 2026 | Los documentos de cumplimiento de licencias (`COPYRIGHT.md`, `docs/legal/PROVENANCE.md`) se asignan a GPL-2.0-only en `REUSE.toml`; los demás archivos originales sin cabecera quedan sin determinar |
| Logotipos y arte de la greca (`docs/images/`) | Evert Daniel Romero Garrido (titular declarado; la creación no está documentada) | Sin evidencia de licencia por recurso; sin determinar |
| Imágenes de la interfaz heredadas y otros medios | NOASSERTION | Sin aviso por archivo; las etiquetas generales no son evidencia para los medios |

## Original y trabajo de Tlania

- **Original:** los archivos con el encabezado de PaloSanto Solutions dicen «(GPL) Version 2» sin cláusula de versión posterior, por lo que se leen como GPL-2.0-only; los archivos sin cabecera, NOASSERTION.
- **Modificaciones de Tlania:** los archivos modificados llevan un bloque «Modifications Copyright (C) 2026» debajo del aviso original sin cambios.
- Los avisos de copyright, los autores, los titulares y los avisos de licencia originales se conservan sin cambios; no se quitó ni se reemplazó ninguno.
- El crédito de Tlania se añade solo para modificaciones verificadas o archivos originales, nunca para código heredado.
- El texto de la cabecera de cada archivo determina su licencia; las etiquetas de `LICENSE`, `NOTICE`, `README.md` y `debian/copyright` no la sustituyen.
- Los componentes de terceros conservan sus propios titulares y licencias (ver `THIRD_PARTY.md`).

## Componentes de terceros incluidos

| Componente | Titulares | Evidencia de licencia |
|---|---|---|
| Ember.js 1.5.1 | Tilde Inc. and contributors 2011-2014; Strobe Inc. 2006-2011; Apple Inc. 2008-2011 | MIT (cabecera propia); parchado para jQuery 3 |
| Handlebars 1.3.0 | Yehuda Katz 2011 | MIT (texto de su propia cabecera) |
| liteUploader 1.4.1 | Aaron Burtnyk 2013-2019 | MIT (`jquery.liteuploader.LICENSE.txt` se incluye junto al archivo) |

## Archivos sin licencia determinada

Los archivos sin cabecera de licencia se asignan en `REUSE.toml` a `LicenseRef-Tlania-Unresolved`:
la licencia no está determinada y ese marcador no concede ninguna licencia. El registro de casos
pendientes está en `reports/license-audit/unresolved-licenses.csv`, en el repositorio
[tlania-distro](https://github.com/tlaniapbx/tlania-distro).

El logotipo y el arte de `docs/images/` no tienen licencia ni autor documentados: el titular
declarado es Evert Daniel Romero Garrido y la licencia no está determinada.

La distribución Tlania deriva de Issabel (Issabel Foundation and contributors), que a su vez deriva
de Elastix (PaloSanto Solutions S.A.); issabelPBX deriva de FreePBX 2.x. El linaje se conserva en
`NOTICE`. El nombre y el logotipo de Tlania, como marca, no están licenciados por la concesión de
derechos de autor.

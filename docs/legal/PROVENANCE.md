# Procedencia - tlania-endpointconfig2

Este documento no constituye asesoría legal. Registra de dónde proviene `tlania-endpointconfig2` para poder
rastrear la cadena de licencias. Los valores desconocidos se escriben `NOASSERTION`; ninguno se
supone.

| Dato | Valor | Evidencia |
|---|---|---|
| Repositorio de Tlania | https://github.com/tlaniapbx/tlania-endpointconfig2 | — |
| Proyecto original (upstream) | `IssabelFoundation/endpointconfig2` | Remoto `upstream` de git: `https://github.com/IssabelFoundation/endpointconfig2.git` (confirmado) |
| Rama del upstream | NOASSERTION | No se puede obtener sin conexión; no hay referencias `upstream/*` descargadas |
| Commit del punto de bifurcación | NOASSERTION | El historial se reescribió una vez con filter-repo, por lo que no se puede calcular |
| Primer commit local | 2017-05-31 | `git log --reverse` (solo orientativo; 156 commits locales al momento de la auditoría) |
| Licencia original (por evidencia) | Por el texto de las cabeceras: los archivos con el encabezado de PaloSanto Solutions dicen «(GPL) Version 2 (the "License")» sin cláusula de versión posterior, por lo que son GPL-2.0-only; los componentes incluidos conservan sus propias licencias (`THIRD_PARTY.md`); los archivos sin cabecera, NOASSERTION | Cabeceras de los archivos; `NOTICE`; `REUSE.toml` |
| Decisiones de licencia de Tlania | Ninguna | No se relicenció nada; no se asignó ninguna licencia a un archivo que no la tenga |

## Cambios de Tlania

Empaquetado de Debian 13 (`debian/`), traducciones al español, parches de compatibilidad con jQuery 3 en los scripts incluidos, el árbol de clases de endpoints con nombre de Tlania bajo `setup/usr/share/tlania/` y cambio de nombre a Tlania. 19 archivos llevan un bloque de modificación de Tlania debajo de su aviso original sin cambios.

## Notas

La cadena de origen es Elastix (PaloSanto Solutions S.A.), luego Issabel y luego Tlania PBX. Las
licencias sin determinar se registran en `reports/license-audit/unresolved-licenses.csv` del
repositorio [tlania-distro](https://github.com/tlaniapbx/tlania-distro); los archivos asignados a
`LicenseRef-Tlania-Unresolved` en `REUSE.toml` forman parte de ese registro. Evidencia y puntos
abiertos: `COPYRIGHT.md`, `REUSE.toml`, `NOTICE` y `THIRD_PARTY.md`.

# Cómo contribuir a tlania-endpointconfig2

Este repositorio sigue las reglas comunes de Tlania: [CONTRIBUTING.md de tlania-distro](https://github.com/tlaniapbx/tlania-distro/blob/main/CONTRIBUTING.md).
En resumen: una rama por cambio desde `main`, Conventional Commits, la prueba primero y la CI
en verde antes de unir el pull request. Código, comentarios y commits en inglés; README y manual
en español. Las vulnerabilidades se reportan en privado, como dice [SECURITY.md](SECURITY.md).

## Construir y probar

La CI (`.github/workflows/deb13.yml`) corre `.github/ci/deb13.sh` en un contenedor `debian:13`:
construye los paquetes con `dpkg-buildpackage`, los revisa con lintian, los instala y corre las
pruebas de `tests/` como usuario sin privilegios. Para correrla en su equipo:

1. Clone este repositorio y, en el mismo directorio padre, los repositorios hermanos que clona
   la CI para las pruebas que los leen (`.github/workflows/deb13.yml`): `tlania-config_helpers`, `tlania-framework`, `tlania-system`, `tlania-email_admin`, `tlaniaPBX`, `tlania-pbx`, `tlania-reports`, `tlania-agenda`.
2. Desde ese directorio padre:

   ```sh
   docker run --rm --privileged -v "$PWD:/w" -w /w/tlania-endpointconfig2 debian:13 bash .github/ci/deb13.sh
   ```

3. El resultado queda en `ci-out/`: los `.deb`, el paquete fuente, el informe de lintian y la
   salida de las pruebas que fallaron.

Pruebas que la CI no corre (el motivo está en `.github/ci/skip`): `tests/deb_lifecycle_test.sh`.
La prueba de ciclo de vida necesita systemd como PID 1 y root: se corre en un contenedor
`tlania/base:deb13` (imagen de `tlania-distro/docker/base-deb13`).

## Más documentación

- Cómo está hecha Tlania, el mapa de repositorios y cómo se construye toda la distribución:
  [guía para desarrolladores](https://github.com/tlaniapbx/tlania-distro/blob/main/docs/desarrollo.md).
- Reglas para `debian/` (dependencias, plantillas, scripts del mantenedor, lintian, piuparts):
  [guía de empaquetado](https://github.com/tlaniapbx/tlania-distro/blob/main/docs/debian/packaging-guide.md).

# Componentes de terceros

Código escrito por otros e incluido (vendorizado) en este repositorio. Cada componente conserva su
propia licencia; la autoridad es el archivo de licencia o la cabecera que se nombra aquí. Las
versiones y las licencias se leen de los propios archivos; «not stated» significa que el archivo
incluido no la declara.

| Componente | Versión | Licencia | Path |
|---|---|---|---|
| Ember.js | 1.5.1 (parche de Issabel) | MIT (cabecera) | `modules/endpoint_configurator/themes/default/js/ember-1.5.1.min.js` |
| Handlebars (Yehuda Katz) | 1.3.0 | MIT (cabecera) | `modules/endpoint_configurator/themes/default/js/handlebars-1.3.0.js` |
| liteUploader (Aaron Burtnyk) | 1.4.1 (parche de Issabel) | MIT (`LICENSE` original de burt202/lite-uploader; `jquery.liteuploader.LICENSE.txt` junto al archivo) | `modules/endpoint_configurator/themes/default/js/jquery.liteuploader.js` |

## Notas

- **Licencia original confirmada:** liteUploader es MIT (`LICENSE` original de github.com/burt202/lite-uploader, el proyecto que nombra la cabecera incluida); el texto se incluye junto al script.
- Los directorios `vendor/` (`phonesrv/vendor/`, `endpoint-classes/class/issabel/vendor/`) contienen código de Issabel por fabricante de teléfonos, no código de terceros.

## Verificación cruzada

El repositorio no tiene ningún archivo `LICENSE*` ni `COPYING*` aparte del `LICENSE` de la raíz;
`modules/endpoint_configurator/themes/default/js/jquery.liteuploader.LICENSE.txt` es la licencia de liteUploader.

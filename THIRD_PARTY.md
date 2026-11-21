# Third-party components

Code written by others and bundled (vendored) in this repository. Each component keeps its own
license; the license file or header named here is the authority. Versions and licenses are read
from the files themselves; "not stated" means the bundled file does not say it.

| Component | Version | License | Path |
|---|---|---|---|
| Ember.js | 1.5.1 (Issabel patch) | MIT (header) | `modules/endpoint_configurator/themes/default/js/ember-1.5.1.min.js` |
| Handlebars (Yehuda Katz) | 1.3.0 | MIT (header) | `modules/endpoint_configurator/themes/default/js/handlebars-1.3.0.js` |
| liteUploader (Aaron Burtnyk) | 1.4.1 (Issabel patch) | MIT (upstream `LICENSE` of burt202/lite-uploader; `jquery.liteuploader.LICENSE.txt` next to it) | `modules/endpoint_configurator/themes/default/js/jquery.liteuploader.js` |

## Notes for review

- **Upstream license confirmed (T6.11):** liteUploader is MIT (upstream `LICENSE` of github.com/burt202/lite-uploader, the project the bundled header names); the text ships next to the script.
- The `vendor/` directories (`phonesrv/vendor/`, `endpoint-classes/class/issabel/vendor/`) hold Issabel code per phone vendor, not third-party code.

## Cross-check

The repository has no `LICENSE*` or `COPYING*` file other than the root `LICENSE`;
`modules/endpoint_configurator/themes/default/js/jquery.liteuploader.LICENSE.txt` is the liteUploader license.

/* Load the browser modules into a sandbox with just enough of `window` and
 * `document` for their pure parts: i18n, templates, the view model and the picker model. */
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const WEB = path.join(__dirname, '..', '..', 'kashkul', 'web');
const MODULES = ['fa.js', 'i18n.js', 'util.js', 'view-model.js', 'picker-model.js'];

function load(extra = [], globals = {}) {
  const document = {
    documentElement: { lang: 'en', dir: 'ltr' },
    hidden: false,
    querySelector: () => null,
    querySelectorAll: () => [],
    addEventListener() {},
  };
  const sandbox = { console, Intl, Date, Math, JSON, Set, Map, RegExp, Promise, queueMicrotask, setTimeout, clearTimeout, document, ...globals };
  sandbox.window = sandbox;
  vm.createContext(sandbox);
  for (const name of [...MODULES, ...extra]) {
    vm.runInContext(fs.readFileSync(path.join(WEB, 'js', name), 'utf8'), sandbox, { filename: name });
  }
  return sandbox;
}

/** Values made inside the sandbox have its own prototypes; compare plain copies. */
const plain = (value) => JSON.parse(JSON.stringify(value));

module.exports = { load, plain, WEB };

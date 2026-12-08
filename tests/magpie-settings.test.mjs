import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import {runInNewContext} from 'node:vm';

const script = readFileSync(new URL('../web/providers.js', import.meta.url), 'utf8');
const localization = readFileSync(new URL('../web/i18n.js', import.meta.url), 'utf8');

class Element {
  constructor(tag, text = '') {
    this.tag = tag;
    this.text = text;
    this.value = '';
    this.children = [];
  }
  append(...nodes) { this.children.push(...nodes); }
  prepend(...nodes) { this.children.unshift(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
  get childElementCount() { return this.children.length; }
  get textContent() { return this.text + this.children.map(node => node.textContent).join(''); }
  set textContent(value) { this.text = value; }
  setAttribute() {}
  removeAttribute() {}
  querySelectorAll() { return []; }
  focus() {}
  find(predicate) {
    if (predicate(this)) return this;
    for (const child of this.children) {
      const match = child.find(predicate);
      if (match) return match;
    }
  }
}

function settingsApi(environmentPort) {
  const staticNodes = new Map();
  const calls = [];
  let manualPort = null;
  let connected = Boolean(environmentPort);
  const $ = id => {
    if (id.startsWith('magpie-') && id !== 'magpie-detail') {
      return $('magpie-detail').find(node => node.id === id) || $('provider-list').find(node => node.id === id);
    }
    if (!staticNodes.has(id)) staticNodes.set(id, new Element('div'));
    return staticNodes.get(id);
  };
  const languageListeners = new Map();
  const window = {
    addEventListener(type, listener) { languageListeners.set(type, listener); },
    dispatchEvent(event) { languageListeners.get(event.type)?.(event); },
  };
  const settings = runInNewContext(`${localization}\n${script}\nproviderSettings`, {
    $, element: (tag, text) => new Element(tag, text),
    window, document: {documentElement: {}, querySelectorAll: () => []},
    CustomEvent: class { constructor(type) { this.type = type; } },
    prefsDialog: Object.assign(new Element('dialog'), {addEventListener() {}}),
    async json(path, body, method) {
      calls.push([path, body, method]);
      if (path === '/api/providers') return {providers: [], key_storage: 'temporary'};
      assert.equal(path, '/api/magpie');
      if (method === 'PUT') {
        manualPort = body.port;
        connected = manualPort === 3811;
        return {ok: true};
      }
      const port = environmentPort || manualPort || 3425;
      const portSource = environmentPort ? 'environment' : manualPort ? 'manual' : 'default';
      const models = connected ? ['codex/gpt-mock'] : [];
      return {port, portSource, defaultPort: 3425, models, gateway: {
        address: `http://127.0.0.1:${port}/v1`, catalogStatus: connected ? 'ready' : 'offline', models,
      }};
    },
    models: [], providerNames: new Map(), render() {},
  });
  function submit(port) {
    $('magpie-port').value = port;
    const form = $('magpie-gateway').find(node => node.tag === 'form');
    return form.onsubmit({preventDefault() {}});
  }
  return {$, settings, calls, submit, setLanguage: window.weaverI18n.setLanguage};
}

test('offline Magpie card explains setup and saves or resets a loopback port', async () => {
  const {$, settings, calls, submit} = settingsApi();
  await settings.refresh();
  assert.equal($('magpie-gateway').open, true);
  assert.match($('magpie-gateway').textContent, /请在本机启动 Magpie.*默认端口为 3425/);
  assert.equal($('magpie-port').placeholder, '3425');
  await submit('65536');
  assert.match($('provider-status').textContent, /1 至 65535/);
  assert.equal(calls.some(([, , method]) => method === 'PUT'), false);
  await submit('3811');
  assert.deepEqual(calls.filter(([, , method]) => method === 'PUT').map(([, body]) => body.port), [3811]);
  assert.match($('magpie-gateway').textContent, /已连接.*127\.0\.0\.1:3811/);
  await submit('');
  assert.equal(calls.filter(([, , method]) => method === 'PUT').at(-1)[1].port, null);
  assert.match($('magpie-gateway').textContent, /未连接.*127\.0\.0\.1:3425/);
});

test('Magpie card explains why the environment-specified port is locked', async () => {
  const {$, settings} = settingsApi(3812);
  await settings.refresh();
  assert.equal($('magpie-port'), undefined);
  assert.match($('magpie-gateway').textContent, /127\.0\.0\.1:3812.*ROUNDTABLE_MAGPIE_PORT/);
  assert.equal(typeof $('magpie-retry').onclick, 'function');
});

test('Magpie uses the selected interface language for setup instructions', async () => {
  const {$, settings, setLanguage} = settingsApi();
  await settings.refresh();
  setLanguage('en');
  assert.match($('magpie-gateway').textContent, /Start Magpie.*default port is 3425/i);
  assert.match($('magpie-retry').textContent, /Check connection/);
});

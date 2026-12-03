import test from 'node:test';
import assert from 'node:assert/strict';
import {previewCodex} from '../web/codex-preview.mjs';

const entries = `
[model_providers.first]
base_url = 'http://[::1]:8000'
wire_api = 'chat'
[model_providers."relay.v2"]
name = 'Relay'
base_url = 'https://example.org/relay/v1'
env_key = 'PRIVATE_ENV'
experimental_bearer_token = 'private-token'
http_headers = { Authorization = 'private-header' }
[model_providers.subscription]
requires_openai_auth = true
base_url = 'https://example.net'
`;

test('active quoted provider receives the model and only public fields survive', () => {
  const result = previewCodex(`model_provider="relay.v2"\nmodel="org/chat"\n${entries}`);
  assert.deepEqual(result, {selectedIndex: 1, providers: [
    {name: 'first', protocol: 'openai', base_url: 'http://[::1]:8000', models: []},
    {name: 'Relay', protocol: 'responses', base_url: 'https://example.org/relay/v1', models: ['org/chat']},
  ]});
});

test('multiple eligible entries require selection when active is missing or ineligible', () => {
  for (const header of ['', 'model_provider="absent"', 'model_provider="subscription"']) {
    assert.equal(previewCodex(`${header}\n${entries}`).selectedIndex, -1);
  }
  assert.equal(previewCodex('model_providers.only.base_url="https://example.org"').selectedIndex, 0);
});

test('rejects malformed, duplicate, oversized, and empty configs without exposing source text', () => {
  for (const text of ['bad=private-token', 'bad="private-token"\nbad=1']) {
    assert.throws(() => previewCodex(text), {message: '无法解析 TOML 文件。'});
  }
  assert.throws(() => previewCodex('#' + '界'.repeat(22000)), /64 KiB/);
  assert.throws(() => previewCodex('model_providers=[]'), /model_providers/);
});

test('refuses credential-bearing URLs and remote plaintext endpoints', () => {
  for (const url of ['https://u:p@example.org', 'https://example.org/?secret', 'https://example.org/#secret', 'http://example.org', 'http://127.1', 'https://example.org:0']) {
    assert.throws(() => previewCodex(`model_providers.only.base_url='${url}'`), /没有可导入/);
  }
});

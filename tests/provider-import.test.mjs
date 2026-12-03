import assert from 'node:assert/strict';
import test from 'node:test';
import {previewCodex, previewProvidersJSON} from '../web/codex-preview.mjs';

const endpoint = 'https://fixture.invalid/v1';
const parse = data => previewProvidersJSON(JSON.stringify(data));

test('provider maps and arrays retain selected endpoint metadata without resolving environment references', () => {
  const map = {provider: {relay: {options: {baseURL: endpoint, apiKey: '{env:FIXTURE_KEY}'}, npm: '@ai-sdk/openai-compatible', models: {alpha: {name: 'Alpha'}}}}};
  assert.deepEqual(parse(map).providers, [{name: 'relay', base_url: endpoint, protocol: 'openai', models: ['alpha'], secret: '', enabled: true, source: 'key'}]);
  assert.deepEqual(parse([{base_url: endpoint, protocol: 'anthropic', models: [{id: 'alpha'}, 'alpha'], enabled: false}]).providers[0].models, ['alpha']);
  assert.equal(parse({env: {ANTHROPIC_BASE_URL: endpoint, ANTHROPIC_AUTH_TOKEN: 'fixture-key', ANTHROPIC_MODEL: 'alpha'}}).providers[0].protocol, 'anthropic');
});

test('ineligible rows and cross-entry secret echoes yield only safe reasons', () => {
  const secret = 'fixture-secret';
  const {providers, issues} = parse({providers: [{base_url: endpoint, name: secret}, {api_key: secret}, {base_url: 'https://fixture.invalid/?key=' + secret}, {base_url: endpoint, npm: '@ai-sdk/unsupported'}]});
  assert.equal(providers.length, 0);
  assert.equal(issues.length, 4);
  assert(!issues.join(' ').includes(secret));
});

test('header credentials are private across all candidates, including later entries', () => {
  const bearer = 'synthetic-header-token';
  const custom = 'synthetic-relay-key';
  const result = parse({providers: [
    {base_url: endpoint, models: ['org/' + custom]},
    {baseURL: endpoint + '/' + bearer, options: {headers: {Authorization: 'bEaReR  ' + bearer}}},
    {name: 'relay ' + bearer, base_url: endpoint},
    {name: 'safe', base_url: endpoint, headers: {'X-Relay-Credential': custom}},
  ]});
  assert.deepEqual(result.providers.map(row => row.name), ['safe']);
  assert.equal(result.issues.length, 3);
  for (const value of [bearer, custom]) assert(!JSON.stringify(result).includes(value));
});

test('TOML reports login-only configs and credentials copied into public fields', () => {
  const {providers, issues} = previewCodex(`[model_providers.a]\nname='fixture-key'\nbase_url='${endpoint}'\nhttp_headers={Authorization='Bearer fixture-key'}\n[model_providers.b]\nrequires_openai_auth=true`, true);
  assert.equal(providers.length, 0);
  assert.equal(issues.length, 2);
  assert(!issues.join(' ').includes('fixture-key'));
});

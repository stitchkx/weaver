import {parse} from './smol-toml.mjs';

function publicEndpoint(value) {
  if (typeof value !== 'string' || value.length > 2048 || /[^!-~]|[\\?#@]/.test(value)) return false;
  const authority = /^https?:\/\/([^/]+)/i.exec(value)?.[1];
  if (!authority || authority.includes('%')) return false;
  try {
    const url = new URL(value);
    if (url.port === '0') return false;
    if (url.protocol === 'https:') return true;
    // Reject browser shortcuts such as 127.1 that the server cannot save.
    const host = authority.replace(/:\d+$/, '').toLowerCase();
    return (host === 'localhost' || host === url.hostname && /^127\./.test(host) ||
      host.startsWith('[') && url.hostname === '[::1]');
  } catch { return false; }
}

function rememberCredential(secrets, value) {
  if (typeof value !== 'string') return;
  const credential = value.trim().replace(/^(?:Bearer|Basic)\s+/i, '');
  if (credential) secrets.add(credential);
}

// JSON exports can contain a single endpoint, an array, or a provider map.
export function previewProvidersJSON(text) {
  if (new TextEncoder().encode(text).length > 262144) throw Error('请选择 256 KiB 以内的 JSON。');
  let data;
  try { data = JSON.parse(text); } catch { throw Error('无法解析 JSON 文件。'); }
  const object = value => value && typeof value === 'object' && !Array.isArray(value);
  const group = data?.providers ?? data?.provider;
  let entries = [['', data]];
  if (Array.isArray(group ?? data)) entries = (group ?? data).map(row => ['', row]);
  else if (object(group)) entries = Object.entries(group);
  if (entries.length > 256) throw Error('单次最多预览 256 个接口。');
  const providers = [];
  const secrets = new Set();
  for (const [, row] of entries) {
    for (const value of [row?.api_key, row?.apiKey, row?.options?.apiKey, row?.env?.ANTHROPIC_API_KEY, row?.env?.ANTHROPIC_AUTH_TOKEN]) {
      rememberCredential(secrets, value);
    }
    for (const headers of [row?.headers, row?.options?.headers, row?.http_headers, row?.options?.http_headers]) {
      if (headers == null) continue;
      if (!object(headers)) throw Error('请求头格式不受支持。');
      for (const [name, value] of Object.entries(headers)) {
        for (const header of Array.isArray(value) ? value : [value]) {
          if (typeof header !== 'string') throw Error('请求头格式不受支持。');
          rememberCredential(secrets, header);
          if (name.toLowerCase() === 'cookie') {
            for (const pair of header.split(';')) {
              const equals = pair.indexOf('=');
              if (equals >= 0) rememberCredential(secrets, pair.slice(equals + 1));
            }
          }
        }
      }
    }
  }
  const issues = [];
  for (const [index, [id, row]] of entries.entries()) {
    const skip = reason => issues.push(`第 ${index + 1} 项 · ${reason}`);
    if (!object(row)) { skip('条目格式无效'); continue; }
    const env = row.env || {};
    const base_url = row.base_url ?? row.baseURL ?? row.baseUrl ?? row.options?.baseURL ?? env.ANTHROPIC_BASE_URL;
    if (!publicEndpoint(base_url)) { skip('缺少安全、可用的接口地址'); continue; }
    const name = row.name ?? (id || new URL(base_url).host);
    const adapters = {'@ai-sdk/openai-compatible': 'openai', '@ai-sdk/openai': 'responses', '@ai-sdk/anthropic': 'anthropic'};
    const inferred = row.npm ? adapters[row.npm] : env.ANTHROPIC_BASE_URL ? 'anthropic' : 'openai';
    const protocol = row.protocol ?? inferred;
    const ids = row.models ?? (row.model ? [row.model] : [env.ANTHROPIC_MODEL].filter(Boolean));
    const models = Array.isArray(ids) ? ids.map(item => object(item) ? item.id : item) : object(ids) ? Object.keys(ids) : null;
    const validName = typeof name === 'string' && name.trim() && [...name].length <= 100 && !/[\p{C}\p{Zl}\p{Zp}]/u.test(name);
    const validModels = models && models.length <= 256 && models.every(m => typeof m === 'string' &&
      /^[A-Za-z0-9_.:-][A-Za-z0-9_./:@+-]{0,254}$/.test(m) && !m.endsWith('/'));
    if (!['openai', 'responses', 'anthropic'].includes(protocol) || !validName || !validModels) {
      skip('协议、名称或模型格式不受支持'); continue;
    }
    const source = row.source === 'subscription' ? 'subscription' : 'key';
    if ([...secrets].some(secret => [name, base_url, protocol, source, ...models].some(field => field.includes(secret)))) {
      skip('公开字段中包含凭据'); continue;
    }
    const key = row.api_key ?? row.apiKey ?? row.options?.apiKey ?? env.ANTHROPIC_API_KEY ?? env.ANTHROPIC_AUTH_TOKEN;
    const literal = typeof key === 'string' && /^[!-~]{1,8192}$/.test(key) && !/[${}<>*•]/.test(key) && !/^env:/i.test(key);
    providers.push({name, base_url, protocol, models: [...new Set(models)], secret: literal ? key : '', enabled: row.enabled !== false, source});
  }
  return {providers, issues};
}

export function previewCodex(text, reportIssues = false) {
  if (typeof text !== 'string' || new TextEncoder().encode(text).length > 65536) {
    throw Error('请选择 64 KiB 以内的 config.toml。');
  }
  let config;
  try { config = parse(text, {unsafeKeyBehaviour: 'drop'}); }
  catch { throw Error('无法解析 TOML 文件。'); }
  const entries = config.model_providers;
  if (!entries || typeof entries !== 'object' || Array.isArray(entries)) {
    throw Error('文件中没有自定义 model_providers 配置。');
  }
  const providers = [];
  let selectedIndex = -1;
  const issues = [];
  const tokens = Object.values(entries).flatMap(entry => [entry?.experimental_bearer_token,
    ...Object.values(entry?.http_headers ?? {})]).filter(value => typeof value === 'string' && value)
    .map(value => value.replace(/^Bearer\s+/i, '')).filter(Boolean);
  for (const [index, [id, entry]] of Object.entries(entries).entries()) {
    const skip = reason => issues.push(`第 ${index + 1} 项 · ${reason}`);
    if (entry?.requires_openai_auth) { skip('需要账户登录'); continue; }
    if (!publicEndpoint(entry?.base_url)) { skip('缺少安全、可用的接口地址'); continue; }
    const wire = entry.wire_api ?? 'responses';
    const name = entry.name ?? id;
    if (!['responses', 'chat'].includes(wire) || typeof name !== 'string' || !name.trim() ||
        [...name].length > 100 || /[\p{C}\p{Zl}\p{Zp}]/u.test(name)) { skip('不支持的协议或名称'); continue; }
    const active = id === config.model_provider;
    const model = config.model;
    if (tokens.some(token => [name, entry.base_url, active && model].some(field => typeof field === 'string' && field.includes(token)))) {
      skip('公开字段中包含凭据'); continue;
    }
    if (active) selectedIndex = providers.length;
    const validModel = typeof model === 'string' && /^[A-Za-z0-9_.:-][A-Za-z0-9_./:@+-]{0,254}$/.test(model) && !model.endsWith('/');
    providers.push({name, protocol: wire === 'chat' ? 'openai' : 'responses', base_url: entry.base_url,
      models: active && validModel ? [model] : []});
  }
  if (reportIssues) return {providers, issues};
  if (!providers.length) throw Error('没有可导入的自定义 HTTP 接口。');
  return {providers, selectedIndex: providers.length === 1 ? 0 : selectedIndex};
}

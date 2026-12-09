import assert from 'node:assert/strict';
import fs from 'node:fs';
import {createRequire} from 'node:module';
import path from 'node:path';
import test from 'node:test';

const require = createRequire(import.meta.url);
const avatars = require('../web/ai-avatars.js');

const AVATAR_DIR = path.resolve('web/avatars/ai-girls');

function webpDimensions(buf) {
  assert.equal(buf.toString('ascii', 0, 4), 'RIFF');
  assert.equal(buf.toString('ascii', 8, 12), 'WEBP');
  const chunk = buf.toString('ascii', 12, 16);
  if (chunk === 'VP8X') {
    const w = 1 + (buf[24] | (buf[25] << 8) | (buf[26] << 16));
    const h = 1 + (buf[27] | (buf[28] << 8) | (buf[29] << 16));
    return [w, h];
  }
  if (chunk === 'VP8 ') {
    const w = buf.readUInt16LE(26) & 0x3fff;
    const h = buf.readUInt16LE(28) & 0x3fff;
    return [w, h];
  }
  if (chunk === 'VP8L') {
    const bits = buf.readUInt32LE(21);
    const w = (bits & 0x3fff) + 1;
    const h = ((bits >> 14) & 0x3fff) + 1;
    return [w, h];
  }
  throw new Error(`Unsupported WebP chunk: ${chunk}`);
}

test('detectFamily recognizes all supported families, doubao, and unknown models', () => {
  const cases = [
    ['direct/deepseek/deepseek-r1', 'deepseek'],
    ['direct/anthropic/claude-3-5-sonnet', 'claude'],
    ['direct/chatgpt/gpt-4o', 'gpt'],
    ['google/gemini-2.5-pro', 'gemini'],
    ['dashscope/qwen2.5-72b', 'qwen'],
    ['moonshot/kimi-k2', 'kimi'],
    ['zhipu/glm-4-plus', 'glm'],
    ['xai/grok-3', 'grok'],
    ['minimax/MiniMax-M1', 'minimax'],
    ['meta-llama/llama-3.3-70b', 'llama'],
    ['mistral/mistral-large', 'mistral'],
    ['tencent/hunyuan-turbo', 'hunyuan'],
    ['xiaomi/mimo-v2', 'mimo'],
    ['bytedance/seed-1.6', 'seed'],
    ['bytedance/doubao-pro', 'doubao'],
    ['custom/acme-model-1', 'unknown'],
  ];
  for (const [model, expected] of cases) {
    assert.equal(avatars.detectFamily(model), expected, model);
  }
});

test('resolveAvatar enforces priority and never uses ai-girls for doubao or minimal style', () => {
  const seat = avatars.resolveAvatar({model: 'claude-3', seatImage: 'data:image/png;base64,AA', familyImages: {claude: 'data:image/png;base64,BB'}});
  assert.equal(seat.kind, 'custom-seat');

  const fam = avatars.resolveAvatar({model: 'claude-3', familyImages: {claude: 'data:image/png;base64,BB'}});
  assert.equal(fam.kind, 'custom-family');

  const girl1x = avatars.resolveAvatar({model: 'claude-3', style: 'ai-girls', sizePx: 32, dpr: 1});
  assert.equal(girl1x.kind, 'ai-girls');
  assert.equal(girl1x.src, '/avatars/ai-girls/claude-128.webp');

  const girl2x = avatars.resolveAvatar({model: 'claude-3', style: 'ai-girls', sizePx: 32, dpr: 2});
  assert.equal(girl2x.src, '/avatars/ai-girls/claude-256.webp');

  const minimal = avatars.resolveAvatar({model: 'claude-3', style: 'minimal'});
  assert.equal(minimal.kind, 'minimal');
  assert.ok(minimal.src.startsWith('data:image/svg+xml'));

  const doubao = avatars.resolveAvatar({model: 'doubao-pro', style: 'ai-girls'});
  assert.equal(doubao.kind, 'minimal');
});

test('ai-girls directory matches CREDITS.md 1-to-1, meets size/dimension rules, and excludes doubao', () => {
  const files = fs.readdirSync(AVATAR_DIR).filter(f => f.endsWith('.webp')).sort();
  assert.ok(files.length === avatars.AI_GIRL_FAMILIES.length * 2);
  assert.ok(!files.some(f => f.toLowerCase().includes('doubao')), 'doubao must not be bundled');

  const credits = fs.readFileSync(path.join(AVATAR_DIR, 'CREDITS.md'), 'utf-8');
  const credited = [...credits.matchAll(/`([a-z0-9-]+-(?:128|256)\.webp)`/g)].map(m => m[1]).sort();
  assert.deepEqual(credited, files);

  for (const family of avatars.AI_GIRL_FAMILIES) {
    for (const [size, maxBytes] of [[128, 20 * 1024], [256, 48 * 1024]]) {
      const fname = `${family}-${size}.webp`;
      const full = path.join(AVATAR_DIR, fname);
      assert.ok(fs.existsSync(full), `missing ${fname}`);
      const buf = fs.readFileSync(full);
      assert.ok(buf.length <= maxBytes, `${fname} size ${buf.length} > ${maxBytes}`);
      const [w, h] = webpDimensions(buf);
      assert.deepEqual([w, h], [size, size], `${fname} dimensions`);
    }
  }
});

test('computeFamilyBadges assigns 2 and 3 to duplicate family members without custom seat avatars', () => {
  const badges = avatars.computeFamilyBadges([
    {id: 's1', model: 'codex/gpt-5-a', hasSeatImage: false},
    {id: 's2', model: 'codex/gpt-5-b', hasSeatImage: false},
    {id: 's3', model: 'codex/gpt-5-c', hasSeatImage: false},
  ]);
  assert.equal(badges.has('s1'), false);
  assert.equal(badges.get('s2')?.badgeText, '2');
  assert.equal(badges.get('s3')?.badgeText, '3');

  const withCustom = avatars.computeFamilyBadges([
    {id: 's1', model: 'codex/gpt-5-a', hasSeatImage: false},
    {id: 's2', model: 'codex/gpt-5-b', hasSeatImage: true},
    {id: 's3', model: 'codex/gpt-5-c', hasSeatImage: false},
  ]);
  assert.equal(withCustom.has('s2'), false);
  assert.equal(withCustom.get('s3')?.badgeText, '2');
});

import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';

const root = path.resolve(import.meta.dirname, '..');
const brandsDir = path.join(root, 'web', 'brands');

test('web/brands/*.svg pass security scan and match CREDITS.md 1-to-1', () => {
  const files = fs.readdirSync(brandsDir).filter(f => f.endsWith('.svg')).sort();
  assert.ok(files.length >= 10, `expected >= 10 brand SVGs, found ${files.length}`);

  const forbidden = [
    /<script\b/i,
    /\bon[a-z]+\s*=/i,
    /javascript:/i,
    /xlink:href/i,
    /\bhref\s*=\s*["']https?:/i,
    /url\(\s*["']?https?:/i,
    /<foreignObject\b/i,
    /<iframe\b/i,
    /data:/i,
  ];

  for (const f of files) {
    const raw = fs.readFileSync(path.join(brandsDir, f), 'utf8');
    assert.match(raw, /<svg\b[^>]*viewBox=/i, `${f} must have <svg viewBox=...>`);
    assert.match(raw, /<\/svg>\s*$/i, `${f} must end with </svg>`);
    for (const pat of forbidden) {
      assert.doesNotMatch(raw, pat, `${f} matched forbidden pattern ${pat}`);
    }
  }

  const credits = fs.readFileSync(path.join(brandsDir, 'CREDITS.md'), 'utf8');
  assert.ok(
    credits.includes('商标归各自权利人所有，织雀仅用于标识对应服务，与其无合作关系'),
    'CREDITS.md must contain the trademark ownership and non-affiliation notice',
  );

  const mentioned = [...credits.matchAll(/`([a-z0-9-]+\.svg)`/g)].map(m => m[1]).sort();
  assert.deepEqual(mentioned, files, 'CREDITS.md entries must match web/brands/*.svg 1-to-1');

  const notice = fs.readFileSync(path.join(root, 'NOTICE'), 'utf8');
  assert.ok(notice.includes('web/brands/CREDITS.md'), 'NOTICE must reference web/brands/CREDITS.md');
});

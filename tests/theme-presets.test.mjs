import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import test from 'node:test';

const require = createRequire(import.meta.url);
const themes = require('../web/themes.js');

function srgbToLinear(c) {
  const s = c / 255;
  return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
}

function luminance(hex) {
  const clean = hex.replace('#', '');
  const r = parseInt(clean.slice(0, 2), 16);
  const g = parseInt(clean.slice(2, 4), 16);
  const b = parseInt(clean.slice(4, 6), 16);
  return 0.2126 * srgbToLinear(r) + 0.7152 * srgbToLinear(g) + 0.0722 * srgbToLinear(b);
}

function contrastRatio(fg, bg) {
  const l1 = luminance(fg);
  const l2 = luminance(bg);
  return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
}

test('all color presets meet WCAG contrast in both light and dark modes', () => {
  assert.ok(themes.COLOR_PRESETS.length >= 8 && themes.COLOR_PRESETS.length <= 12);
  const banned = ['anthropic', 'openai', 'google', 'claude', 'apple', 'microsoft'];
  for (const preset of themes.COLOR_PRESETS) {
    const combined = `${preset.id} ${preset.zh} ${preset.en}`.toLowerCase();
    for (const word of banned) {
      assert.ok(!combined.includes(word), `preset ${preset.id} contains brand name ${word}`);
    }
    const minContrast = preset.id === 'high-contrast' ? 7.0 : 4.5;
    for (const mode of ['light', 'dark']) {
      const p = preset[mode];
      const inkOnPaper = contrastRatio(p.ink, p.paper);
      const inkOnSurface = contrastRatio(p.ink, p.surface);
      const onPrimary = contrastRatio(p.onPrimary, p.primary);
      assert.ok(inkOnPaper >= minContrast, `${preset.id}.${mode} ink/paper contrast ${inkOnPaper.toFixed(2)} < ${minContrast}`);
      assert.ok(inkOnSurface >= minContrast, `${preset.id}.${mode} ink/surface contrast ${inkOnSurface.toFixed(2)} < ${minContrast}`);
      assert.ok(onPrimary >= 4.5, `${preset.id}.${mode} onPrimary/primary contrast ${onPrimary.toFixed(2)} < 4.5`);
    }
  }
});

test('applyAppearance sets CSS custom properties and respects legacy theme field', () => {
  const styles = new Map();
  const root = {
    dataset: {},
    style: {setProperty(k, v) { styles.set(k, v); }},
  };
  const applied = themes.applyAppearance(root, {theme: 'dark'}, false);
  assert.equal(applied.isDark, true);
  assert.equal(applied.preset, 'default');
  assert.equal(root.dataset.dark, 'true');
  assert.equal(styles.get('--radius'), '8px');
  assert.equal(styles.get('--density'), '1');

  const custom = themes.applyAppearance(root, {
    theme: 'light',
    colorPreset: 'lake-light',
    uiFont: 'serif',
    uiFontSize: 'large',
    uiRadius: '1.0',
    uiDensity: 'comfortable',
  }, true);
  assert.equal(custom.isDark, false);
  assert.equal(styles.get('--accent'), '#1b6d70');
  assert.equal(styles.get('--font-ui'), 'var(--serif)');
  assert.equal(styles.get('--radius'), '16px');
  assert.equal(styles.get('--density'), '1.16');
});

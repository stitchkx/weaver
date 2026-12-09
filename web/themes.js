/* Theme customization presets and card-based appearance panel (Requirement 1). */
(function (globalScope) {
  const COLOR_PRESETS = [
    {
      id: 'default', zh: '默认', en: 'Default',
      swatch: 'linear-gradient(135deg, #fdfbf7 0%, #f1dfd0 52%, #9b492c 100%)',
      light: {
        paper: '#fdfbf7', rail: '#eeece5', surface: '#fffefa', wall: '#dfd3bd',
        ink: '#282823', muted: '#67655b', line: '#dbd7cc', quiet: '#ebe7de',
        pill: '#f1eae0', accent: '#9b492c', tint: '#f1dfd0', primary: '#373c34', onPrimary: '#fffdf4',
      },
      dark: {
        paper: '#22231f', rail: '#1b1d19', surface: '#2c2e28', wall: '#3d382e',
        ink: '#f1eee5', muted: '#b6b4a8', line: '#44463c', quiet: '#35372f',
        pill: '#37352e', accent: '#e7a17a', tint: '#49392e', primary: '#e8e6d7', onPrimary: '#242720',
      },
    },
    {
      id: 'warm-sand', zh: '暖砂', en: 'Warm Sand',
      swatch: 'linear-gradient(135deg, #fbf6ed 0%, #ead5b7 55%, #a15c27 100%)',
      light: {
        paper: '#fbf6ed', rail: '#f0e6d5', surface: '#fffaf2', wall: '#dfcfb7',
        ink: '#2d241b', muted: '#685947', line: '#dfd2bc', quiet: '#ede1cc',
        pill: '#f2e5cf', accent: '#9a521d', tint: '#f1dec4', primary: '#453526', onPrimary: '#fffaf2',
      },
      dark: {
        paper: '#241e18', rail: '#1c1712', surface: '#302820', wall: '#3f3428',
        ink: '#f5ece0', muted: '#c2b29f', line: '#4c3f32', quiet: '#392f26',
        pill: '#3c3227', accent: '#ebb076', tint: '#4e3b27', primary: '#efe0cb', onPrimary: '#261f18',
      },
    },
    {
      id: 'ink-night', zh: '墨夜', en: 'Ink Night',
      swatch: 'linear-gradient(135deg, #f4f6fa 0%, #cfd8e8 50%, #2f4b7c 100%)',
      light: {
        paper: '#f6f8fc', rail: '#e9eef6', surface: '#ffffff', wall: '#d5deec',
        ink: '#1c2433', muted: '#536078', line: '#d4dce9', quiet: '#e5ebf5',
        pill: '#e8eef8', accent: '#2f528f', tint: '#dbe6f8', primary: '#22314d', onPrimary: '#f7faff',
      },
      dark: {
        paper: '#171c26', rail: '#12161f', surface: '#202736', wall: '#2a3345',
        ink: '#eef3fc', muted: '#aeb9cc', line: '#364156', quiet: '#283142',
        pill: '#2a3448', accent: '#8db4f5', tint: '#2a3c5c', primary: '#dce7fa', onPrimary: '#161c28',
      },
    },
    {
      id: 'lake-light', zh: '湖光', en: 'Lake Light',
      swatch: 'linear-gradient(135deg, #f3faf9 0%, #c4e5e1 52%, #1d6f72 100%)',
      light: {
        paper: '#f4faf9', rail: '#e5f1ef', surface: '#fbfffe', wall: '#cde0dd',
        ink: '#1a2c2c', muted: '#4c6767', line: '#cde0dd', quiet: '#e1efed',
        pill: '#e4f2f0', accent: '#1b6d70', tint: '#d3eceb', primary: '#1f4546', onPrimary: '#f5fffe',
      },
      dark: {
        paper: '#162223', rail: '#111b1c', surface: '#1f2e30', wall: '#2a3e40',
        ink: '#eaf6f5', muted: '#a5c0bf', line: '#334a4c', quiet: '#253739',
        pill: '#273a3c', accent: '#75cfd1', tint: '#244547', primary: '#d8f1f0', onPrimary: '#152223',
      },
    },
    {
      id: 'forest', zh: '森林', en: 'Forest',
      swatch: 'linear-gradient(135deg, #f4f9f3 0%, #cde0cb 52%, #2f6b3f 100%)',
      light: {
        paper: '#f5f9f4', rail: '#e7f0e6', surface: '#fcfffb', wall: '#d0dfd0',
        ink: '#1d2b1f', muted: '#506453', line: '#d2e0d2', quiet: '#e4eee3',
        pill: '#e7f1e6', accent: '#2c683c', tint: '#d7ebd9', primary: '#26442c', onPrimary: '#f6fff7',
      },
      dark: {
        paper: '#18211a', rail: '#121914', surface: '#212d24', wall: '#2c3c30',
        ink: '#ecf5ed', muted: '#a9bea9', line: '#364839', quiet: '#28362b',
        pill: '#2b392e', accent: '#84cf95', tint: '#26432d', primary: '#dcf0df', onPrimary: '#172219',
      },
    },
    {
      id: 'sea-breeze', zh: '海风', en: 'Sea Breeze',
      swatch: 'linear-gradient(135deg, #f3f9fd 0%, #c6e2f5 52%, #1d6496 100%)',
      light: {
        paper: '#f4f9fd', rail: '#e5f0f8', surface: '#fcfeff', wall: '#cce0ee',
        ink: '#192836', muted: '#4c6378', line: '#cfe0ed', quiet: '#e2eef7',
        pill: '#e5f0f9', accent: '#1b6091', tint: '#d4e8f7', primary: '#1e425e', onPrimary: '#f6fbff',
      },
      dark: {
        paper: '#151f28', rail: '#101820', surface: '#1e2b37', wall: '#283948',
        ink: '#ecf4fb', muted: '#a5bccc', line: '#324557', quiet: '#243442',
        pill: '#263746', accent: '#7bc1f2', tint: '#223e54', primary: '#d9ecfa', onPrimary: '#141f29',
      },
    },
    {
      id: 'sunset', zh: '晚霞', en: 'Sunset',
      swatch: 'linear-gradient(135deg, #fdf6f3 0%, #f4cfc4 52%, #b04637 100%)',
      light: {
        paper: '#fdf6f4', rail: '#f4e7e3', surface: '#fffbfa', wall: '#e4cfc8',
        ink: '#301f1c', muted: '#6e544f', line: '#e3d1cb', quiet: '#f1e3de',
        pill: '#f5e6e1', accent: '#a83f30', tint: '#f6dad4', primary: '#4d2b26', onPrimary: '#fffaf8',
      },
      dark: {
        paper: '#251a19', rail: '#1d1413', surface: '#312321', wall: '#422f2c',
        ink: '#f8ecea', muted: '#c7aeaa', line: '#4e3936', quiet: '#3a2a28',
        pill: '#3d2c2a', accent: '#f29c8e', tint: '#54332e', primary: '#f4deda', onPrimary: '#261a19',
      },
    },
    {
      id: 'lavender', zh: '薰衣草', en: 'Lavender',
      swatch: 'linear-gradient(135deg, #f8f6fc 0%, #ddd5f0 52%, #62479c 100%)',
      light: {
        paper: '#f8f6fc', rail: '#ede9f6', surface: '#fdfcff', wall: '#dad2ea',
        ink: '#251f33', muted: '#5d5473', line: '#dad3e8', quiet: '#eae5f5',
        pill: '#ede8f7', accent: '#5d4394', tint: '#e4dcf6', primary: '#392c54', onPrimary: '#fbfaff',
      },
      dark: {
        paper: '#1d1a26', rail: '#16141e', surface: '#272333', wall: '#342f44',
        ink: '#f2effa', muted: '#b5aec9', line: '#413b54', quiet: '#302b3e',
        pill: '#322d41', accent: '#b8a0f0', tint: '#3b3057', primary: '#e5def8', onPrimary: '#1d1a26',
      },
    },
    {
      id: 'high-contrast', zh: '高对比', en: 'High Contrast',
      swatch: 'linear-gradient(135deg, #ffffff 0%, #d8d8d8 48%, #000000 100%)',
      light: {
        paper: '#ffffff', rail: '#f0f0f0', surface: '#ffffff', wall: '#d9d9d9',
        ink: '#000000', muted: '#333333', line: '#444444', quiet: '#e6e6e6',
        pill: '#ebebeb', accent: '#0047ab', tint: '#d6e6ff', primary: '#000000', onPrimary: '#ffffff',
      },
      dark: {
        paper: '#000000', rail: '#0d0d0d', surface: '#121212', wall: '#1f1f1f',
        ink: '#ffffff', muted: '#d6d6d6', line: '#888888', quiet: '#242424',
        pill: '#1f1f1f', accent: '#7cc4ff', tint: '#143354', primary: '#ffffff', onPrimary: '#000000',
      },
    },
  ];

  const THEMES = [
    {id: 'system', zh: '跟随系统', en: 'System'},
    {id: 'light', zh: '浅色', en: 'Light'},
    {id: 'dark', zh: '深色', en: 'Dark'},
  ];

  const FONTS = [
    {id: 'auto', zh: '自动', en: 'Auto', stack: 'var(--sans)'},
    {id: 'sans', zh: '无衬线', en: 'Sans', stack: 'var(--sans)'},
    {id: 'serif', zh: '衬线', en: 'Serif', stack: 'var(--serif)'},
  ];

  const FONT_SIZES = [
    {id: 'small', zh: '小', en: 'Small', scale: 0.92},
    {id: 'standard', zh: '标准', en: 'Standard', scale: 1},
    {id: 'large', zh: '大', en: 'Large', scale: 1.12},
    {id: 'xlarge', zh: '特大', en: 'Extra Large', scale: 1.24},
  ];

  const RADII = [
    {id: '0', zh: '0', en: '0', css: '0px'},
    {id: '0.3', zh: '0.3', en: '0.3', css: '4px'},
    {id: '0.5', zh: '0.5', en: '0.5', css: '8px'},
    {id: '0.75', zh: '0.75', en: '0.75', css: '12px'},
    {id: '1.0', zh: '1.0', en: '1.0', css: '16px'},
    {id: 'auto', zh: '自动', en: 'Auto', css: '8px'},
  ];

  const DENSITIES = [
    {id: 'compact', zh: '紧凑', en: 'Compact', factor: 0.84, gap: '3px'},
    {id: 'default', zh: '默认', en: 'Default', factor: 1, gap: '5px'},
    {id: 'comfortable', zh: '宽松', en: 'Comfortable', factor: 1.16, gap: '7px'},
    {id: 'spacious', zh: '超大', en: 'Spacious', factor: 1.32, gap: '9px'},
  ];

  const DEFAULTS = {
    theme: 'system',
    colorPreset: 'default',
    uiFont: 'auto',
    uiFontSize: 'standard',
    uiRadius: 'auto',
    uiDensity: 'default',
  };

  function byId(list, value, fallbackId) {
    return list.find(item => item.id === value) || list.find(item => item.id === fallbackId) || list[0];
  }

  function applyAppearance(root, prefs, systemDarkMatches) {
    const theme = ['dark', 'light'].includes(prefs?.theme) ? prefs.theme : 'system';
    const isDark = theme === 'dark' || (theme === 'system' && Boolean(systemDarkMatches));
    const preset = byId(COLOR_PRESETS, prefs?.colorPreset, 'default');
    const palette = isDark ? preset.dark : preset.light;
    const font = byId(FONTS, prefs?.uiFont, 'auto');
    const fontSize = byId(FONT_SIZES, prefs?.uiFontSize, 'standard');
    const radius = byId(RADII, prefs?.uiRadius, 'auto');
    const density = byId(DENSITIES, prefs?.uiDensity, 'default');

    root.dataset.dark = String(isDark);
    root.dataset.colorPreset = preset.id;
    root.dataset.uiFont = font.id;
    root.dataset.uiFontSize = fontSize.id;
    root.dataset.uiRadius = radius.id;
    root.dataset.uiDensity = density.id;

    const props = {
      '--paper': palette.paper,
      '--rail': palette.rail,
      '--surface': palette.surface,
      '--wall': palette.wall,
      '--ink': palette.ink,
      '--muted': palette.muted,
      '--line': palette.line,
      '--quiet': palette.quiet,
      '--pill': palette.pill,
      '--accent': palette.accent,
      '--tint': palette.tint,
      '--primary': palette.primary,
      '--on-primary': palette.onPrimary,
      '--font-ui': font.stack,
      '--font-size-scale': String(fontSize.scale),
      '--radius': radius.css,
      '--density': String(density.factor),
    };
    for (const [k, v] of Object.entries(props)) root.style.setProperty(k, v);
    return {theme, isDark, preset: preset.id, font: font.id, fontSize: fontSize.id, radius: radius.id, density: density.id};
  }

  function isEn() {
    return (globalScope.weaverI18n?.language || globalScope.document?.documentElement?.lang || '').startsWith('en');
  }
  function label(item) { return isEn() ? item.en : item.zh; }
  function t(zh, en) { return isEn() ? en : zh; }

  function wireRadioGroup(groupEl, items, currentValue, onSelect) {
    groupEl.setAttribute('role', 'radiogroup');
    const buttons = [...groupEl.querySelectorAll('[role="radio"]')];
    function sync(val) {
      buttons.forEach(btn => {
        const active = btn.dataset.value === val;
        btn.setAttribute('aria-checked', String(active));
        btn.tabIndex = active ? 0 : -1;
      });
    }
    sync(currentValue);
    buttons.forEach((btn, idx) => {
      btn.onclick = () => { sync(btn.dataset.value); onSelect(btn.dataset.value); };
      btn.onkeydown = event => {
        let next = -1;
        if (event.key === 'ArrowRight' || event.key === 'ArrowDown') next = (idx + 1) % buttons.length;
        else if (event.key === 'ArrowLeft' || event.key === 'ArrowUp') next = (idx - 1 + buttons.length) % buttons.length;
        else if (event.key === ' ' || event.key === 'Enter') {
          event.preventDefault();
          sync(btn.dataset.value);
          onSelect(btn.dataset.value);
          return;
        }
        if (next >= 0) {
          event.preventDefault();
          buttons[next].focus();
          sync(buttons[next].dataset.value);
          onSelect(buttons[next].dataset.value);
        }
      };
    });
  }

  function renderPanel(host, getPrefs, updatePrefs, resetAll) {
    if (!host) return;
    const doc = host.ownerDocument;
    const prefs = getPrefs() || {};
    const curTheme = ['dark', 'light'].includes(prefs.theme) ? prefs.theme : 'system';
    const curPreset = byId(COLOR_PRESETS, prefs.colorPreset, 'default').id;
    const curFont = byId(FONTS, prefs.uiFont, 'auto').id;
    const curFontSize = byId(FONT_SIZES, prefs.uiFontSize, 'standard').id;
    const curRadius = byId(RADII, prefs.uiRadius, 'auto').id;
    const curDensity = byId(DENSITIES, prefs.uiDensity, 'default').id;

    const el = (tag, cls, txt) => {
      const node = doc.createElement(tag);
      if (cls) node.className = cls;
      if (txt !== undefined) node.textContent = txt;
      return node;
    };

    function makeGroup(id, titleZh, titleEn, onReset) {
      const sec = el('div', 'appearance-group');
      sec.dataset.group = id;
      const head = el('div', 'appearance-group-head');
      head.append(el('h4', '', t(titleZh, titleEn)));
      const resetBtn = el('button', 'appearance-group-reset', '↺');
      resetBtn.type = 'button';
      resetBtn.title = t(`重置${titleZh}`, `Reset ${titleEn}`);
      resetBtn.setAttribute('aria-label', resetBtn.title);
      resetBtn.onclick = onReset;
      head.append(resetBtn);
      sec.append(head);
      return sec;
    }

    host.replaceChildren();

    // 1. Theme group
    const gTheme = makeGroup('theme', '主题', 'Theme', () => updatePrefs({theme: DEFAULTS.theme}));
    const themeCards = el('div', 'appearance-cards appearance-cards-3');
    for (const item of THEMES) {
      const btn = el('button', 'appearance-card');
      btn.type = 'button';
      btn.setAttribute('role', 'radio');
      btn.dataset.value = item.id;
      const thumb = el('span', `appearance-thumb appearance-thumb-${item.id}`);
      thumb.setAttribute('aria-hidden', 'true');
      btn.append(thumb, el('span', 'appearance-card-label', label(item)), el('span', 'appearance-check', '✓'));
      themeCards.append(btn);
    }
    wireRadioGroup(themeCards, THEMES, curTheme, value => updatePrefs({theme: value}));
    gTheme.append(themeCards);
    host.append(gTheme);

    // 2. Color preset group
    const gColor = makeGroup('colorPreset', '配色', 'Color Palette', () => updatePrefs({colorPreset: DEFAULTS.colorPreset}));
    const colorCards = el('div', 'appearance-cards appearance-cards-colors');
    for (const item of COLOR_PRESETS) {
      const btn = el('button', 'appearance-card appearance-color-card');
      btn.type = 'button';
      btn.setAttribute('role', 'radio');
      btn.dataset.value = item.id;
      const swatch = el('span', 'appearance-swatch');
      swatch.style.background = item.swatch;
      swatch.setAttribute('aria-hidden', 'true');
      btn.append(swatch, el('span', 'appearance-card-label', label(item)), el('span', 'appearance-check', '✓'));
      colorCards.append(btn);
    }
    wireRadioGroup(colorCards, COLOR_PRESETS, curPreset, value => updatePrefs({colorPreset: value}));
    gColor.append(colorCards);
    host.append(gColor);

    // 3. Font & font size group
    const gFont = makeGroup('font', '字体', 'Typography', () => updatePrefs({uiFont: DEFAULTS.uiFont, uiFontSize: DEFAULTS.uiFontSize}));
    const fontCards = el('div', 'appearance-cards appearance-cards-3');
    for (const item of FONTS) {
      const btn = el('button', 'appearance-card');
      btn.type = 'button';
      btn.setAttribute('role', 'radio');
      btn.dataset.value = item.id;
      const aa = el('span', 'appearance-aa', 'Aa');
      aa.style.fontFamily = item.stack;
      aa.setAttribute('aria-hidden', 'true');
      btn.append(aa, el('span', 'appearance-card-label', label(item)), el('span', 'appearance-check', '✓'));
      fontCards.append(btn);
    }
    wireRadioGroup(fontCards, FONTS, curFont, value => updatePrefs({uiFont: value}));
    const sizeBar = el('div', 'appearance-size-bar');
    for (const item of FONT_SIZES) {
      const btn = el('button', 'appearance-pill', label(item));
      btn.type = 'button';
      btn.setAttribute('role', 'radio');
      btn.dataset.value = item.id;
      sizeBar.append(btn);
    }
    wireRadioGroup(sizeBar, FONT_SIZES, curFontSize, value => updatePrefs({uiFontSize: value}));
    gFont.append(fontCards, sizeBar);
    host.append(gFont);

    // 4. Radius group
    const gRadius = makeGroup('radius', '圆角', 'Corner Radius', () => updatePrefs({uiRadius: DEFAULTS.uiRadius}));
    const radiusCards = el('div', 'appearance-cards appearance-cards-6');
    for (const item of RADII) {
      const btn = el('button', 'appearance-card');
      btn.type = 'button';
      btn.setAttribute('role', 'radio');
      btn.dataset.value = item.id;
      const sample = el('span', 'appearance-radius-box');
      sample.style.borderTopLeftRadius = item.css;
      sample.setAttribute('aria-hidden', 'true');
      btn.append(sample, el('span', 'appearance-card-label', label(item)), el('span', 'appearance-check', '✓'));
      radiusCards.append(btn);
    }
    wireRadioGroup(radiusCards, RADII, curRadius, value => updatePrefs({uiRadius: value}));
    gRadius.append(radiusCards);
    host.append(gRadius);

    // 5. Density group
    const gDensity = makeGroup('density', '密度', 'Density', () => updatePrefs({uiDensity: DEFAULTS.uiDensity}));
    const densityCards = el('div', 'appearance-cards appearance-cards-4');
    for (const item of DENSITIES) {
      const btn = el('button', 'appearance-card');
      btn.type = 'button';
      btn.setAttribute('role', 'radio');
      btn.dataset.value = item.id;
      const lines = el('span', 'appearance-density-lines');
      lines.style.gap = item.gap;
      lines.setAttribute('aria-hidden', 'true');
      lines.append(el('i'), el('i'), el('i'));
      btn.append(lines, el('span', 'appearance-card-label', label(item)), el('span', 'appearance-check', '✓'));
      densityCards.append(btn);
    }
    wireRadioGroup(densityCards, DENSITIES, curDensity, value => updatePrefs({uiDensity: value}));
    gDensity.append(densityCards);
    host.append(gDensity);

    // Reset all button
    const footer = el('div', 'appearance-footer');
    const resetAllBtn = el('button', '', t('重置外观', 'Reset appearance'));
    resetAllBtn.id = 'appearance-reset-all';
    resetAllBtn.type = 'button';
    resetAllBtn.onclick = resetAll;
    footer.append(resetAllBtn);
    host.append(footer);
  }

  const api = {COLOR_PRESETS, THEMES, FONTS, FONT_SIZES, RADII, DENSITIES, DEFAULTS, applyAppearance, renderPanel};
  globalScope.weaverThemes = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})(typeof window !== 'undefined' ? window : globalThis);

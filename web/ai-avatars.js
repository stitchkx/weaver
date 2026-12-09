/* AI family detection, ai-girls community avatars, and minimal geometric SVG fallback (Requirement 2). */
(function (globalScope) {
  const AI_GIRL_FAMILIES = [
    'deepseek', 'gpt', 'claude', 'grok', 'kimi', 'gemini', 'glm',
    'qwen', 'minimax', 'seed', 'mistral', 'llama', 'hunyuan', 'mimo',
  ];

  const FAMILY_META = {
    deepseek: {label: 'DeepSeek', letter: 'D', color: '#2b5b9e', credit: 'DeepSeek 娘 · 上善无形 → ZipZipPipe (CC BY-NC-SA 4.0)'},
    gpt:      {label: 'GPT',      letter: 'G', color: '#3b6e66', credit: 'GPT 娘 · ZipZipPipe (社区开放分享)'},
    claude:   {label: 'Claude',   letter: 'C', color: '#b05a33', credit: 'Claude 娘 · ZipZipPipe (社区开放分享)'},
    grok:     {label: 'Grok',     letter: 'X', color: '#45434f', credit: 'Grok 娘 · ZipZipPipe (社区开放分享)'},
    kimi:     {label: 'Kimi',     letter: 'K', color: '#2f4b7c', credit: 'Kimi 娘 · ZipZipPipe (社区开放分享)'},
    gemini:   {label: 'Gemini',   letter: 'G', color: '#5c4b9e', credit: 'Gemini 娘 · ZipZipPipe (社区开放分享)'},
    glm:      {label: 'GLM',      letter: 'Z', color: '#37485d', credit: 'GLM 娘 · ZipZipPipe (社区开放分享)'},
    qwen:     {label: 'Qwen',     letter: 'Q', color: '#5056a8', credit: 'Qwen 娘 · ZipZipPipe (社区开放分享)'},
    minimax:  {label: 'MiniMax',  letter: 'M', color: '#b5563b', credit: 'MiniMax 娘 · ZipZipPipe (社区开放分享)'},
    seed:     {label: 'Seed',     letter: 'S', color: '#4768a8', credit: 'Seedance 娘 · ZipZipPipe (社区开放分享)'},
    mistral:  {label: 'Mistral',  letter: 'M', color: '#b56327', credit: 'Mistral 娘 · ZipZipPipe (社区开放分享)'},
    llama:    {label: 'Llama',    letter: 'L', color: '#466c96', credit: 'Llama 娘 · ZipZipPipe (社区开放分享)'},
    hunyuan:  {label: 'Hunyuan',  letter: 'H', color: '#355c7d', credit: '混元娘 · ZipZipPipe (社区开放分享)'},
    mimo:     {label: 'MiMo',     letter: 'M', color: '#c45b28', credit: 'MiMo 娘 · 甶丶 (CC BY-NC)'},
    doubao:   {label: 'Doubao',   letter: 'D', color: '#3a6ea5', credit: ''},
    unknown:  {label: 'AI',       letter: 'A', color: '#67655b', credit: ''},
  };

  const PATTERNS = [
    ['deepseek', /deepseek/i],
    ['claude',   /claude|anthropic/i],
    ['gemini',   /gemini|gemma/i],
    ['gpt',      /\bgpt\b|gpt[-_0-9]|chatgpt|openai|\bo1\b|\bo3\b|\bo4\b/i],
    ['qwen',     /qwen|qwq|tongyi|dashscope/i],
    ['kimi',     /kimi|moonshot/i],
    ['glm',      /\bglm\b|glm[-_0-9]|zhipu|chatglm|z\.ai/i],
    ['grok',     /grok|\bxai\b/i],
    ['minimax',  /minimax|abab/i],
    ['llama',    /llama/i],
    ['mistral',  /mistral|mixtral|codestral|pixtral/i],
    ['hunyuan',  /hunyuan|混元/i],
    ['mimo',     /\bmimo\b|xiaomi[-_/]?mimo/i],
    ['seed',     /seedance|seed[-_0-9]/i],
    ['doubao',   /doubao|豆包/i],
  ];

  function detectFamily(modelId) {
    const raw = String(modelId || '').trim();
    if (!raw) return 'unknown';
    for (const [family, re] of PATTERNS) {
      if (re.test(raw)) return family;
    }
    return 'unknown';
  }

  function minimalSvgDataUrl(family, fallbackLabel) {
    const meta = FAMILY_META[family] || FAMILY_META.unknown;
    const letter = (meta.letter || String(fallbackLabel || 'A').trim().slice(0, 1).toUpperCase() || 'A').replace(/[<>&"']/g, '');
    const bg = meta.color || '#67655b';
    const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="14" fill="${bg}"/><circle cx="52" cy="14" r="18" fill="rgba(255,255,255,0.12)"/><text x="32" y="42" text-anchor="middle" font-family="system-ui,sans-serif" font-size="30" font-weight="700" fill="#ffffff">${letter}</text></svg>`;
    return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
  }

  function resolveAvatar({model, label, seatImage, familyImages, style = 'ai-girls', sizePx = 32, dpr = 1} = {}) {
    const family = detectFamily(model || label);
    const meta = FAMILY_META[family] || FAMILY_META.unknown;
    const effectiveDpr = Number(dpr) > 0 ? Number(dpr) : 1;
    const isValidImage = v => typeof v === 'string' && /^(data:image\/|\/avatars\/)/.test(v);

    if (isValidImage(seatImage)) {
      return {kind: 'custom-seat', family, src: seatImage, srcset: '', credit: '', sizePx};
    }
    if (familyImages && isValidImage(familyImages[family])) {
      return {kind: 'custom-family', family, src: familyImages[family], srcset: '', credit: '', sizePx};
    }
    if (style !== 'minimal' && AI_GIRL_FAMILIES.includes(family)) {
      const use256 = effectiveDpr >= 2 || sizePx * effectiveDpr > 128;
      const src128 = `/avatars/ai-girls/${family}-128.webp`;
      const src256 = `/avatars/ai-girls/${family}-256.webp`;
      return {
        kind: 'ai-girls',
        family,
        src: use256 ? src256 : src128,
        srcset: `${src128} 1x, ${src256} 2x`,
        credit: meta.credit,
        sizePx,
      };
    }
    return {
      kind: 'minimal',
      family,
      src: minimalSvgDataUrl(family, label || model),
      srcset: '',
      credit: '',
      sizePx,
    };
  }

  function createAvatarElement(doc, opts) {
    const dpr = opts?.dpr ?? (globalScope.devicePixelRatio || 1);
    const resolved = resolveAvatar({...opts, dpr});
    const img = doc.createElement('img');
    img.className = `avatar ai-avatar ai-avatar-${resolved.kind}`;
    img.width = resolved.sizePx;
    img.height = resolved.sizePx;
    img.alt = '';
    img.decoding = 'async';
    img.src = resolved.src;
    if (resolved.srcset) img.srcset = resolved.srcset;
    img.dataset.avatarKind = resolved.kind;
    img.dataset.avatarFamily = resolved.family;
    if (resolved.credit) img.title = resolved.credit;
    if (opts && opts.badgeText) {
      const wrap = doc.createElement('span');
      wrap.className = 'ai-avatar-wrap';
      wrap.style.setProperty('--avatar-size', `${resolved.sizePx}px`);
      const badge = doc.createElement('span');
      badge.className = 'ai-avatar-badge';
      badge.textContent = String(opts.badgeText);
      if (opts.badgeColor) badge.style.backgroundColor = opts.badgeColor;
      wrap.append(img, badge);
      return wrap;
    }
    return img;
  }

  const SEAT_COLORS = ['#2563eb', '#059669', '#d97706', '#7c3aed', '#e11d48', '#0891b2', '#4f46e5', '#65a30d'];

  function computeFamilyBadges(members = []) {
    const counts = new Map();
    const result = new Map();
    members.forEach((m, idx) => {
      if (!m || m.hasSeatImage) return;
      const fam = detectFamily(m.model || m.label || '');
      const ord = (counts.get(fam) || 0) + 1;
      counts.set(fam, ord);
      if (ord >= 2) {
        const info = {badgeText: String(ord), badgeColor: SEAT_COLORS[idx % SEAT_COLORS.length]};
        if (m.id !== undefined) result.set(m.id, info);
        if (m.model !== undefined && !result.has(m.model)) result.set(m.model, info);
      }
    });
    return result;
  }

  const api = {AI_GIRL_FAMILIES, FAMILY_META, SEAT_COLORS, detectFamily, minimalSvgDataUrl, resolveAvatar, createAvatarElement, computeFamilyBadges};
  globalScope.weaverAvatars = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})(typeof window !== 'undefined' ? window : globalThis);

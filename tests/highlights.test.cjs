const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function createMockDom() {
  class Node {
    constructor(tag) {
      this.localName = tag;
      this.tagName = tag ? tag.toUpperCase() : '#text';
      this.className = '';
      this.dataset = {};
      this.attributes = {};
      this.children = [];
      this._text = '';
    }
    setAttribute(k, v) { this.attributes[k] = String(v); }
    getAttribute(k) { return this.attributes[k]; }
    set textContent(v) { this._text = String(v); this.children = []; }
    get textContent() {
      if (!this.children.length) return this._text;
      return this.children.map(c => (typeof c === 'string' ? c : c.textContent)).join('');
    }
    append(...items) {
      for (const item of items) this.children.push(item);
    }
    querySelectorAll(cls) {
      const out = [];
      const walk = node => {
        if (typeof node === 'string') return;
        const classes = (node.className || '').split(/\s+/);
        if (cls.startsWith('.') ? classes.includes(cls.slice(1)) : node.localName === cls) out.push(node);
        for (const child of node.children) walk(child);
      };
      walk(this);
      return out;
    }
  }
  const document = { createElement: tag => new Node(tag) };
  const sandbox = { window: {}, document, String, Number, RegExp, Math, Array, Object, parseInt };
  const code = fs.readFileSync(path.resolve(__dirname, '../web/markdown.js'), 'utf8');
  vm.runInNewContext(code, sandbox);
  return sandbox.window.roundtableMarkdown;
}

test('renders all 5 highlight categories with text badges and hides raw markers', () => {
  const md = createMockDom();
  const sample = [
    '【总结】大家一致认为先做最小闭环。【/总结】',
    '【赞同 @Claude】拆分模块确实更稳。【/赞同】',
    '【反驳 @Gemini】这里不应该缓存明文。【/反驳】',
    '【我的结论】优先实现方案 B。【/我的结论】',
    '【问用户】你更看重启动速度还是体积？【/问用户】',
  ].join('\n');
  const root = md.render(sample, {highlights: true});
  const blocks = root.querySelectorAll('.msg-hl');
  assert.equal(blocks.length, 5);
  const labels = blocks.map(b => b.querySelectorAll('.msg-hl-tag')[0].textContent);
  assert.deepEqual(labels, ['总结', '赞同 @Claude', '反驳 @Gemini', '我的结论', '问用户']);
  const types = blocks.map(b => b.dataset.hlType);
  assert.deepEqual(types, ['summary', 'agree', 'disagree', 'conclusion', 'question']);
  assert.equal(root.textContent.includes('【总结】'), false);
  assert.equal(root.textContent.includes('【/问用户】'), false);
  assert.ok(root.textContent.includes('优先实现方案 B'));
});

test('keeps unpaired and misnested markers as plain text without swallowing content', () => {
  const md = createMockDom();
  const unpaired = '开头【总结】没有闭合的内容';
  const r1 = md.render(unpaired, {highlights: true});
  assert.equal(r1.querySelectorAll('.msg-hl').length, 0);
  assert.equal(r1.textContent, unpaired);

  const nested = '【总结】外层【反驳 @A】内层内容【/反驳】外层尾巴【/总结】';
  const r2 = md.render(nested, {highlights: true});
  assert.equal(r2.querySelectorAll('.msg-hl').length, 1);
  assert.ok(r2.textContent.includes('【总结】外层'));
  assert.ok(r2.textContent.includes('内层内容'));
  assert.ok(r2.textContent.includes('外层尾巴【/总结】'));
});

test('escapes script and HTML payloads inside highlight tags and bodies', () => {
  const md = createMockDom();
  const xss = '【反驳 @<script>alert(1)</script>】<img src=x onerror=alert(1)><b>bold</b>【/反驳】';
  const root = md.render(xss, {highlights: true});
  assert.equal(root.querySelectorAll('script').length, 0);
  assert.equal(root.querySelectorAll('img').length, 0);
  assert.equal(root.querySelectorAll('b').length, 0);
  assert.equal(root.querySelectorAll('.msg-hl').length, 1);
  assert.ok(root.textContent.includes('<script>alert(1)</script>'));
  assert.ok(root.textContent.includes('<img src=x onerror=alert(1)>'));
});

test('disabling highlights renders original text without highlight blocks', () => {
  const md = createMockDom();
  const root = md.render('【我的结论】直接输出原文【/我的结论】', {highlights: false});
  assert.equal(root.querySelectorAll('.msg-hl').length, 0);
  assert.ok(root.textContent.includes('【我的结论】直接输出原文【/我的结论】'));
});

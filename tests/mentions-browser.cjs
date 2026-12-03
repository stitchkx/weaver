// Run with PW_CORE and CHROME_BIN pointing to an installed browser and Playwright.
const {chromium} = require(process.env.PW_CORE || 'playwright-core');
const {spawn} = require('node:child_process');
const {once} = require('node:events');
const {createInterface} = require('node:readline');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const assert = require('node:assert/strict');

async function run() {
  const data = fs.mkdtempSync(path.join(os.tmpdir(), 'roundtable-mentions-'));
  // Supply a deterministic model catalog; the local service and room storage run normally.
  const setup = "import server.local as local; local.catalog=lambda: ['codex/gpt-draft','codex/gpt-room']; from server.__main__ import main; main()";
  const server = spawn('python', ['-u','-c',setup,'local','--no-browser','--data-dir',data], {cwd:path.resolve(__dirname,'..')});
  server.stderr.pipe(process.stderr);
  let browser;
  try {
    const [url] = await Promise.race([once(createInterface({input:server.stdout}), 'line'), once(server,'exit').then(([code]) => { throw Error(`Server exited (${code})`); })]);
    browser = await chromium.launch({executablePath:process.env.CHROME_BIN || undefined});
    const page = await browser.newPage({hasTouch:true});
    page.setDefaultTimeout(8000);
    const errors = [], posts = [];
    page.on('pageerror', err => errors.push(err.message));
    page.on('request', req => { if (req.method() === 'POST' && req.url().endsWith('/post')) posts.push(req.url()); });
    await page.goto(url);
    await page.waitForFunction(() => ready);
    const input = page.getByRole('textbox', {name:'消息', exact:true});
    const list = page.getByRole('listbox', {name:'提及成员'});
    await input.fill('@');
    assert.equal(await list.count(), 0);
    await page.locator('#members').click();
    for (const n of [1,3]) await page.getByLabel(`席位 ${n}模型`).selectOption('codex/gpt-draft');
    await page.keyboard.press('Escape');
    await input.fill(''); await input.pressSequentially('@');
    const options = list.getByRole('option');
    assert.deepEqual(await options.allTextContents(), ['@gpt-draft 1号','@gpt-draft 2号']);
    await input.press('ArrowDown');
    assert.equal(await options.nth(1).getAttribute('id'), await input.getAttribute('aria-activedescendant'));
    await input.press('Enter');
    assert.equal(await input.inputValue(), '@gpt-draft 2号 ');
    await input.fill('联系 @gpt-draft 1号，继续');
    await input.evaluate(el => el.setSelectionRange(7,7));
    await options.nth(1).click();
    assert.equal(await input.inputValue(), '联系 @gpt-draft 2号，继续');
    assert.equal(await list.count(), 0);
    await input.fill('@gpt');
    await input.dispatchEvent('compositionstart');
    assert.equal(await list.count(), 0);
    await input.dispatchEvent('compositionend');
    await list.waitFor();
    await input.press('Tab');
    assert.equal(await input.inputValue(), '@gpt-draft 1号 ');
    await input.fill('@gpt'); await input.press('Escape');
    assert.equal(await list.count(), 0);
    await input.fill('@gpt-d'); await input.press('Shift+Enter');
    assert.equal(await input.inputValue(), '@gpt-d\n');
    const created = await page.evaluate(async () => (await fetch('/api/rooms', {method:'POST', headers:{'content-type':'application/json'},body:JSON.stringify({mode:'chat', topic:'Existing room',models:['codex/gpt-room'], room_tokens:50000, context_tokens:4000, reply_tokens:600, max_rounds:4, blind:false, converge_at:0.8})})).json());
    assert.ok(created.id, JSON.stringify(created));
    await page.getByRole('button',{name:'Existing room',exact:true}).click();
    await page.waitForFunction(() => !!room);
    await page.setViewportSize({width:320,height:568});
    await input.fill('@'); await list.waitFor();
    assert.deepEqual(await options.allTextContents(), ['@gpt-room']);
    const rect = await options.first().boundingBox();
    assert.ok(rect.x >= 0 && rect.x + rect.width <= 320 && rect.y >= 0 && rect.height >= 44, JSON.stringify(rect));
    await options.first().tap();
    assert.equal(await input.inputValue(), '@gpt-room ');
    assert.deepEqual(posts, []); assert.deepEqual(errors, []);
    console.log('PASS: empty and sparse configured seats, duplicate routing names, keyboard, mouse mid-token replacement, Escape, multiline, stored room roster, touch at 320px, zero chat submissions and page errors.');
  } finally {
    if (browser) await browser.close();
    if (server.exitCode === null) { const exit = once(server,'exit'); server.kill(); await exit; }
    fs.rmSync(data, {recursive:true,force:true,maxRetries:5,retryDelay:100});
  }
}
run().catch(error => { console.error(error); process.exitCode = 1; });

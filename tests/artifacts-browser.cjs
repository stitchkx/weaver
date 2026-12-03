// PW_CORE may point to an existing playwright-core installation.
const { chromium } = require(process.env.PW_CORE || 'playwright-core');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const { createInterface } = require('node:readline');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const assert = require('node:assert/strict');
const cwd = path.resolve(__dirname, '..');
const data = fs.mkdtempSync(path.join(os.tmpdir(), 'roundtable-artifact-'));
const topic = 'Artifact walkthrough';
const content = '# Roadmap\n```html\n<style>h1{color:red}</style><h1>Static heading</h1><form></form><img src="https://fixture.invalid/sample"><script>window.fixtureRan=true</script>\n```\n```python\nprint(123)\n```';
const imported = {source:'ChatGPT', filename:'chat.json', title:topic,
  messages:[{role:'assistant', author:'Fixture', text:content}]};
async function main() {
  let server, browser;
  try {

    server = spawn('python',['-m','server','local','--no-browser','--data-dir',data], {cwd});
    const lines = createInterface({input:server.stdout});
    const [url] = await Promise.race([once(lines, 'line'), once(server, 'exit').then(([code]) => {
      throw Error(`Local server exited during startup (${code})`);
    })]);
    browser = await chromium.launch({executablePath:process.env.CHROME_BIN || undefined});
    const page = await browser.newPage(); page.setDefaultTimeout(8000);
    const leaks = [], errors = [], posts = [];
    page.on('request', req => { if (req.method() === 'POST' && new URL(req.url()).pathname.startsWith('/api/rooms')) posts.push(req.url()); });
    page.on('request', request => { if (request.url().includes('fixture.invalid')) leaks.push(request.url()); });
    page.on('pageerror', err => errors.push(err.message));
    await page.goto(url);
    await page.waitForFunction(() => ready);
    const result = await page.evaluate(async payload => {
      const res = await fetch('/api/imports', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(payload)});
      return res.status;
    }, imported);
    assert.equal(result, 201); await page.reload(); await page.getByRole('button',{name:topic, exact:true}).waitFor();
    const click = name => page.getByRole('button',{name,exact:true}).click();
    await click('作品架 · Artifacts'); await click('创建作品');
    assert.match(await page.locator('#message').inputValue(), /独立 HTML/);
    assert.equal(await page.locator('#history button').count(),1);
    await click(topic);
    await click('保存为作品'); await page.getByLabel('作品名称').fill('Saved plan'); await click('保存');
    await page.locator('#artifact-body h3').filter({hasText:'Roadmap'}).waitFor(); await click('关闭');
    await click('保存为作品'); await page.getByLabel('保存内容').selectOption('1');
    await page.getByLabel('保存到').selectOption({index:1}); await click('保存');
    const preview = page.frameLocator('#artifact-body iframe');
    await preview.getByRole('heading',{name:'Static heading'}).waitFor();
    assert.equal(await preview.locator('script,form,img').count(),0);
    assert.equal(await preview.locator('body').innerText(),'Static heading');
    const htmlDownload = page.waitForEvent('download'); await click('下载原始 HTML');
    assert.match(fs.readFileSync(await (await htmlDownload).path(),'utf8'), /<script>window.fixtureRan/);
    assert.equal(await page.locator('#artifact-body iframe').getAttribute('sandbox'),'');
    await page.getByText('查看 HTML 源码').click();
    assert.match(await page.locator('#artifact-body pre').innerText(), /<form>/);
    await click('关闭'); await page.reload(); await click('作品架 · Artifacts'); await click('Saved plan · v2');
    await page.locator('#artifact-body select').selectOption('1');
    await page.locator('#artifact-body h3').waitFor();
    const downloaded = page.waitForEvent('download'); await click('下载'); const file = await downloaded;
    assert.equal(file.suggestedFilename(),'Saved_plan-v1.md'); assert.equal(fs.readFileSync(await file.path(),'utf8'),content);
    const sourceURL = await page.getByRole('link',{name:'查看原发言'}).getAttribute('href');
    await page.getByRole('link',{name:'查看原发言'}).click(); await page.locator('[data-artifact-source="0"]:focus').waitFor();
    await page.goto(new URL(sourceURL,url).href); await page.reload(); await page.locator('[data-artifact-source="0"]:focus').waitFor();
    await click('保存为作品'); await page.getByLabel('保存内容').selectOption('2'); await page.getByLabel('保存到').selectOption({index:1}); await click('保存');
    await page.locator('#artifact-body pre').filter({hasText:'print(123)'}).waitFor();
    page.once('dialog', d => d.accept()); await click('删除作品'); await page.getByText(/还没有作品/).waitFor();
    assert.deepEqual(errors, []); assert.deepEqual(leaks, []); assert.deepEqual(posts, []);
    console.log('PASS: imported transcript, draft creation, Markdown, static HTML, code, versions, reload, download bytes, source link, deletion, isolated preview');
  } finally {
    if (browser) await browser.close();
    if (server && server.exitCode === null) { const exit = once(server,'exit'); server.kill(); await exit; }
    fs.rmSync(data, {recursive:true,force:true,maxRetries:5,retryDelay:100});
  }
}
main().catch(err => { console.error(err); process.exitCode = 1; });

const assert = require('node:assert/strict');
const path = require('node:path');
const {chromium} = require('playwright-core');
(async () => {
  const browser = await chromium.launch({channel:'chrome'});
  try {
    const page = await browser.newPage();
    await page.setContent('<!doctype html><html><body></body></html>');
    for (const script of ['katex.min.js','markdown.js']) await page.addScriptTag({path:path.resolve(__dirname,'../web',script)});
    const result = await page.evaluate(() => {
      const formula = String.raw`\(1+1=2_{10}=10_2\)`;
      const rendered = window.roundtableMarkdown.render('补个写法：'+formula+'。示例 `'+formula+'`');
      return {subscripts:rendered.querySelectorAll('math msub').length, code:rendered.querySelector('code').textContent};
    });
    assert.equal(result.subscripts,2); assert.equal(result.code,String.raw`\(1+1=2_{10}=10_2\)`);
    console.log('PASS: original screenshot formula has two MathML subscripts, inline code retains original text');
  } finally { await browser.close(); }
})().catch(error => {console.error(error);process.exitCode=1;});

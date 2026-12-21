'use strict';
// Driven by verify.py. Routing/interception disables Chromium's HTTP cache.
const { chromium } = require('playwright-core');
const assert = require('node:assert/strict');
const readline = require('node:readline/promises');

async function check() {
  const [base, initial] = process.argv.slice(2);
  const count = Number(initial);
  const origin = new URL(base).origin;
  assert.equal(new URL(base).hostname, '127.0.0.1');
  const browser = await chromium.launch({channel:'chrome',headless:true});
  const input = readline.createInterface({input:process.stdin,output:process.stdout,terminal:false});
  try {
    const page = await browser.newPage({serviceWorkers:'block'});
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    page.on('request', r => {if (new URL(r.url()).origin !== origin) errors.push('external');});
    page.on('requestfailed', r => errors.push(r.failure().errorText));
    page.on('response', r => {
      if (r.status() >= 400) errors.push(r.status());
      if (r.url() === base+'data/tree.v1.json' && r.headers()['cache-control'] !== 'max-age=3600')
        errors.push('Expected a cacheable JSON response');
    });
    async function checkScreen(n) {
      assert(Number.isSafeInteger(n) && n >= 0);
      const main = page.locator(n ? 'main[data-page=home]' : 'main[data-page=empty]');
      await main.waitFor({timeout:20000});
      if (n) {
        const text = await main.locator('.edition').innerText();
        assert.equal(text.match(/عدد الأسماء\s+(\d+)/u)?.[1], String(n));
      } else {
        assert.match(await main.innerText(), /لا توجد أسماء متاحة للعرض/u);
        assert.equal(await main.locator('.edition, #search, #retry').count(), 0);
      }
      assert.deepEqual(errors, []);
    }
    await page.goto(base);
    await checkScreen(count);
    await page.goto(origin+'/');
    await page.goto(base);
    await checkScreen(count);
    // The parent changes an isolated database and runs the real --data-only.
    await page.goto(origin+'/');
    const next = Number(await input.question('update\n',{signal:AbortSignal.timeout(30000)}));
    assert.notEqual(next, count);
    await page.goto(base);
    await checkScreen(next);
    await page.reload();
    await checkScreen(next);
    console.log('Verified updated screen on reopen and reload, no failed or external requests');
  } finally {
    input.close();
    await browser.close();
  }
}
check().catch(e=>{ console.error(e); process.exitCode=1; });

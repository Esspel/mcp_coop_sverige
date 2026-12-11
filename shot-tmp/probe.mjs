import { chromium } from 'playwright-core';

const browser = await chromium.launch({
  executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  args: ['--no-sandbox'],
});
const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
page.on('console', (m) => console.log('[console]', m.type(), m.text().slice(0, 200)));
page.on('pageerror', (e) => console.log('[pageerror]', String(e).slice(0, 200)));
await page.goto('http://127.0.0.1:4173/', { waitUntil: 'networkidle', timeout: 30000 }).catch((e) => console.log('[goto]', String(e).slice(0, 200)));
await page.waitForTimeout(2500);
const text = (await page.locator('body').innerText().catch(() => ''))?.slice(0, 600);
console.log('---BODY TEXT---\n', text);
await page.screenshot({ path: 'docs/design/screenshots/probe-1280-light.png', fullPage: true });
await browser.close();
console.log('done');

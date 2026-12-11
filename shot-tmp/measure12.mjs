import { chromium } from 'playwright-core';
import fs from 'node:fs';

const stub = fs.readFileSync(new URL('./host-stub.js', import.meta.url), 'utf8');
const browser = await chromium.launch({
  executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  args: ['--no-sandbox'],
});
const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
page.on('console', (m) => { const t = m.text(); if (t.includes('[stub') || t.includes('[probe')) console.log(t.slice(0, 300)); });
page.on('pageerror', (e) => console.log('[pageerror]', String(e).slice(0, 200)));
await page.addInitScript(stub + `
  window.__probe = [];
  window.addEventListener('message', (ev) => {
    window.__probe.push(String(ev.data && ev.data.method || '').slice(0, 80));
    console.log('[probe-rx]', JSON.stringify(ev.data).slice(0, 260));
  });
  // also watch html class changes
  new MutationObserver(() => console.log('[probe-html]', document.documentElement.className, document.documentElement.dataset.theme || '')).observe(document.documentElement, { attributes: true });
`);
await page.goto('http://127.0.0.1:4173/?tool=search_recipes&theme=dark', { waitUntil: 'networkidle', timeout: 30000 }).catch(() => {});
await page.waitForTimeout(4000);
const probe = await page.evaluate(() => window.__probe);
const state = await page.evaluate(() => ({ cls: document.documentElement.className, dt: document.documentElement.dataset.theme, bodyText: document.body.innerText.slice(0, 120) }));
console.log('PROBE methods seen:', JSON.stringify(probe));
console.log('STATE:', JSON.stringify(state));
await browser.close();
console.log('measure12 done');

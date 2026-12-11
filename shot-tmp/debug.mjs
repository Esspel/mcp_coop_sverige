import { chromium } from 'playwright-core';
import fs from 'node:fs';

const b = await chromium.launch({ executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe' });
const p = await b.newPage({ viewport: { width: 1280, height: 900 } });
p.on('console', (m) => { const t = m.text(); if (t.includes('[stub') || /error|Error/.test(t)) console.log(t.slice(0, 260)); });
p.on('pageerror', (e) => console.log('[pageerror]', String(e).slice(0, 200)));
await p.addInitScript(fs.readFileSync(new URL('./host-stub.js', import.meta.url), 'utf8'));
await p.goto('http://127.0.0.1:4173/?tool=search_recipes&theme=dark', { waitUntil: 'networkidle' }).catch(() => {});
await p.waitForTimeout(3500);
console.log('html-class:', JSON.stringify(await p.evaluate(() => document.documentElement.className)));
console.log('body:', (await p.locator('body').innerText()).slice(0, 300).replaceAll('\n', ' | '));
await b.close();

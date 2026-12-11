import { chromium } from 'playwright-core';
import fs from 'node:fs';

const stub = fs.readFileSync(new URL('./host-stub.js', import.meta.url), 'utf8');
const browser = await chromium.launch({
  executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  args: ['--no-sandbox'],
});
for (const theme of ['light', 'dark']) {
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  await page.addInitScript(stub);
  await page.goto(`http://127.0.0.1:4173/?tool=search_recipes&theme=${theme}`, { waitUntil: 'networkidle', timeout: 30000 }).catch(() => {});
  await page.waitForTimeout(2500);
  const info = await page.evaluate(() => {
    const btn = [...document.querySelectorAll('button')].find(b => b.textContent.trim() === 'Visa recept');
    const cs = getComputedStyle(btn);
    const v = (n) => cs.getPropertyValue(n).trim();
    return {
      color: cs.color,
      '--button-text-color': v('--button-text-color'),
      '--button-background-color': v('--button-background-color'),
      '--color-text-primary-solid': v('--color-text-primary-solid'),
      '--cds-...-primary-text': v('--cds-semantic-color-interactive-primary-text'),
      '--cds-...-primary-bg': v('--cds-semantic-color-interactive-primary-background'),
      beforeBg: getComputedStyle(btn, '::before').backgroundColor,
    };
  });
  console.log(theme, JSON.stringify(info, null, 1));
  await page.close();
}
await browser.close();
console.log('measure13 done');

import { chromium } from 'playwright-core';
import fs from 'node:fs';

const stub = fs.readFileSync(new URL('./host-stub.js', import.meta.url), 'utf8');
const browser = await chromium.launch({
  executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  args: ['--no-sandbox'],
});

for (const theme of ['light', 'dark']) {
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  page.on('pageerror', (e) => console.log('[pageerror]', theme, String(e).slice(0, 160)));
  await page.addInitScript(stub);
  await page.goto(`http://127.0.0.1:4173/?tool=search_recipes&theme=${theme}`, { waitUntil: 'networkidle', timeout: 30000 }).catch(() => {});
  await page.waitForTimeout(2500);
  const info = await page.evaluate(() => {
    const html = document.documentElement;
    const btn = [...document.querySelectorAll('button')].find(b => b.textContent.trim() === 'Visa recept');
    const btnCs = btn ? getComputedStyle(btn) : null;
    const inner = btn ? [...btn.querySelectorAll('*')].map(el => ({ cls: el.className.toString().slice(0, 40), color: getComputedStyle(el).color })) : [];
    // badge rows: flex containers holding _Badge_ elements
    const badgeParents = [...document.querySelectorAll('[class*="_Badge_"]')].map(b => b.parentElement);
    const uniq = [...new Set(badgeParents)].slice(0, 4).map(p => ({
      gap: getComputedStyle(p).gap,
      rowGap: getComputedStyle(p).rowGap,
      children: p.children.length,
      cls: p.className.toString().slice(0, 60),
    }));
    const badge = document.querySelector('[class*="_Badge_"]');
    const badgeCs = badge ? { pad: getComputedStyle(badge).padding, h: badge.getBoundingClientRect().height } : null;
    return {
      htmlClass: html.className,
      canvas: getComputedStyle(html).getPropertyValue('--cds-semantic-color-background-canvas').trim(),
      btn: btn ? { color: btnCs.color, bg: btnCs.backgroundColor, cls: btn.className.toString().slice(0, 60), attrs: [...btn.attributes].map(a => `${a.name}=${a.value}`).join(' ') } : null,
      btnInner: inner,
      badgeRows: uniq,
      badge: badgeCs,
    };
  });
  console.log(theme, JSON.stringify(info, null, 1));
  await page.close();
}
await browser.close();
console.log('measure11 done');

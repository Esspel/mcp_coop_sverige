import { chromium } from 'playwright-core';
import fs from 'node:fs';

const stub = fs.readFileSync(new URL('./host-stub.js', import.meta.url), 'utf8');
const browser = await chromium.launch({
  executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  args: ['--no-sandbox'],
});
const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
await page.addInitScript(stub);
await page.goto('http://127.0.0.1:4173/?tool=search_recipes&theme=light', { waitUntil: 'networkidle', timeout: 30000 }).catch(() => {});
await page.waitForTimeout(2500);
const info = await page.evaluate(() => {
  const btn = [...document.querySelectorAll('button')].find(b => b.textContent.trim() === 'Visa recept');
  const hits = [];
  for (const sheet of document.styleSheets) {
    let rules;
    try { rules = sheet.cssRules; } catch { continue; }
    const walk = (ruleList, layer) => {
      for (const r of ruleList) {
        if (r.type === 4) { walk(r.cssRules, layer); continue; } // CSSRule.LAYER_RULE
        if (r.type === 1 && r.style && r.style.color) {
          try {
            if (btn.matches(r.selectorText)) hits.push({ sel: r.selectorText, color: r.style.color, layer });
          } catch {}
        }
      }
    };
    walk(rules, null);
  }
  return { computed: getComputedStyle(btn).color, hits: hits.slice(0, 15) };
});
console.log(JSON.stringify(info, null, 1));
await browser.close();
console.log('measure14 done');

import { chromium } from 'playwright-core';
import fs from 'node:fs';

const stub = fs.readFileSync(new URL('./host-stub.js', import.meta.url), 'utf8');
const browser = await chromium.launch({
  executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  args: ['--no-sandbox'],
});

async function shot(name, { tool, theme, width, height, act }) {
  const page = await browser.newPage({ viewport: { width, height } });
  page.on('console', (m) => { const t=m.text(); if(t.includes('[stub')) return; }); page.on('pageerror', (e) => console.log('[pageerror]', name, String(e).slice(0, 160)));
  await page.addInitScript(stub);
  // detail/compare via search click-through (stub host cannot set initial toolInfo reliably)
  const loadTool = tool === 'search_recipes' ? tool : 'search_recipes';
  await page.goto(`http://127.0.0.1:4173/?tool=${loadTool}&theme=${theme}`, { waitUntil: 'networkidle', timeout: 30000 }).catch(() => {});
  await page.waitForTimeout(2200);
  if (tool === 'get_recipe') {
    await page.getByRole('button', { name: 'Visa recept' }).first().click().catch(() => {});
    await page.waitForTimeout(1200);
  } else if (tool === 'compare_recipes') {
    const cmp = page.getByRole('button', { name: 'Jämför', exact: true });
    await cmp.nth(0).click().catch(() => {}); await page.waitForTimeout(300);
    await cmp.nth(1).click().catch(() => {}); await page.waitForTimeout(300);
    await page.getByRole('button', { name: /Jämför \(2\)/ }).first().click().catch(() => {});
    await page.waitForTimeout(1200);
  }
  if (act) await act(page);
  await page.waitForTimeout(600);
  await page.screenshot({ path: `docs/design/screenshots/${name}.png`, fullPage: true });
  const cls = await page.evaluate(() => document.documentElement.className);
  console.log(name, 'html-class:', cls);
  await page.close();
}

const views = [
  ['search-results-375-light', { tool: 'search_recipes', theme: 'light', width: 375, height: 812 }],
  ['search-results-768-light', { tool: 'search_recipes', theme: 'light', width: 768, height: 1024 }],
  ['search-results-1280-light', { tool: 'search_recipes', theme: 'light', width: 1280, height: 900 }],
  ['search-results-1280-dark', { tool: 'search_recipes', theme: 'dark', width: 1280, height: 900 }],
  ['detail-1280-light', { tool: 'get_recipe', theme: 'light', width: 1280, height: 900 }],
  ['detail-375-dark', { tool: 'get_recipe', theme: 'dark', width: 375, height: 812 }],
  ['compare-1280-light', { tool: 'compare_recipes', theme: 'light', width: 1280, height: 900 }],
  ['compare-375-light', { tool: 'compare_recipes', theme: 'light', width: 375, height: 812 }],
  ['search-results-375-dark', { tool: 'search_recipes', theme: 'dark', width: 375, height: 812 }],
  ['detail-768-light', { tool: 'get_recipe', theme: 'light', width: 768, height: 1024 }],
  ['compare-768-light', { tool: 'compare_recipes', theme: 'light', width: 768, height: 1024 }],
  ['compare-1280-dark', { tool: 'compare_recipes', theme: 'dark', width: 1280, height: 900 }],
  ['detail-1280-dark', { tool: 'get_recipe', theme: 'dark', width: 1280, height: 900 }],
];
for (const [name, opts] of views) await shot(name, opts);

// filters-open state + keyboard focus ring on search
await shot('search-filters-1280-light', { tool: 'search_recipes', theme: 'light', width: 1280, height: 900, act: async (p) => { await p.getByRole('button', { name: /Visa filter/ }).first().click().catch(() => {}); } });
await shot('search-focus-375-light', { tool: 'search_recipes', theme: 'light', width: 375, height: 812, act: async (p) => { await p.locator('#rv-search').focus().catch(() => {}); await p.keyboard.type('lax'); await p.waitForTimeout(300); } });

await browser.close();
console.log('shots done');

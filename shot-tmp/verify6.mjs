import { chromium } from 'playwright-core';
import fs from 'node:fs';

const stub = fs.readFileSync(new URL('./host-stub.js', import.meta.url), 'utf8');
const browser = await chromium.launch({
  executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  args: ['--no-sandbox'],
});
const fails = [];
const check = (name, cond, extra = '') => {
  console.log(`${cond ? 'PASS' : 'FAIL'}  ${name}${cond ? '' : '  ' + extra}`);
  if (!cond) fails.push(name);
};

async function open(width, height) {
  const page = await browser.newPage({ viewport: { width, height } });
  page.on('pageerror', (e) => console.log('[pageerror]', String(e).slice(0, 200)));
  await page.addInitScript(stub);
  await page.goto('http://localhost:4173/?tool=search_recipes&theme=light', { waitUntil: 'networkidle', timeout: 30000 }).catch(() => {});
  await page.waitForTimeout(2200);
  return page;
}

// --- search at 375 and 1280 ---
for (const w of [375, 1280]) {
  const page = await open(w, 900);
  const body = await page.locator('body').innerText();
  check(`heading-new-${w}`, body.includes('Sök och jämför recept från Coop') && !body.includes('Sök, jämför och skala'));
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  check(`no-h-overflow-${w}`, overflow <= 0, `overflow=${overflow}px`);
  // gap between "Visa recept" button of first card and element directly above it
  const gapInfo = await page.evaluate(() => {
    const btns = [...document.querySelectorAll('button')].filter((b) => b.textContent.trim() === 'Visa recept');
    if (!btns.length) return null;
    const btn = btns[0];
    const r = btn.getBoundingClientRect();
    return { top: r.top, height: r.height };
  });
  await page.screenshot({ path: `docs/design/screenshots/verify6-search-${w}.png`, fullPage: true });
  await page.close();
  console.log(`   (first Visa recept rect @${w}:`, gapInfo, ')');
}

// --- detail at 1280 ---
{
  const page = await open(1280, 900);
  await page.getByRole('button', { name: 'Visa recept' }).first().click().catch(() => {});
  await page.waitForTimeout(1500);
  const body = await page.locator('body').innerText();
  const steps = await page.locator('.instruction-item').count();
  check('detail-steps-1280', steps === 4, `steps=${steps}`);
  check('detail-single-cooktime', body.split('Tillagning:').length - 1 <= 1, `count=${body.split('Tillagning:').length - 1}`);
  check('detail-climate-text', body.includes('2,2 kg CO₂e/portion'), 'no "2,2 kg CO₂e/portion"');
  const aria = await page.evaluate(() => {
    const el = document.querySelector('[role="img"][aria-label*="Klimatpåverkan"]');
    return el ? el.getAttribute('aria-label') : null;
  });
  check('detail-climate-aria', !!aria && aria.includes('1 av 3 blad'), String(aria));
  const scalerGap = await page.evaluate(() => {
    const input = document.querySelector('input[aria-label="Antal portioner"]');
    if (!input) return null;
    // Outermost card-ish ancestor: walk up while parent also contains the input
    // and is not body/html; card = the one whose border wraps it (stop at first
    // ancestor wider than ~90% of viewport? simpler: the ancestor that is a
    // direct child of the .space-y-6 stack).
    let el = input;
    while (el.parentElement && !el.parentElement.classList.contains('space-y-6')) el = el.parentElement;
    const card = el.parentElement && el.parentElement.classList.contains('space-y-6') ? el : el;
    const siblings = [...card.parentElement.children];
    const idx = siblings.indexOf(card);
    const prev = siblings[idx - 1];
    const next = siblings[idx + 1];
    const r = card.getBoundingClientRect();
    return {
      gapAbove: prev ? Math.round(r.top - prev.getBoundingClientRect().bottom) : null,
      gapBelow: next ? Math.round(next.getBoundingClientRect().top - r.bottom) : null,
      cardTag: card.tagName,
    };
  });
  check('detail-scaler-gap-above', !!scalerGap && scalerGap.gapAbove >= 12, JSON.stringify(scalerGap));
  check('detail-scaler-gap-below', !!scalerGap && scalerGap.gapBelow >= 12, JSON.stringify(scalerGap));
  await page.screenshot({ path: 'docs/design/screenshots/verify6-detail-1280.png', fullPage: true });
  await page.close();
}

// --- compare 3 recipes at 1280 ---
{
  const page = await open(1280, 900);
  const cmp = page.getByRole('button', { name: 'Jämför', exact: true });
  await cmp.nth(0).click().catch(() => {}); await page.waitForTimeout(300);
  await cmp.nth(1).click().catch(() => {}); await page.waitForTimeout(300);
  await cmp.nth(2).click().catch(() => {}); await page.waitForTimeout(300);
  await page.getByRole('button', { name: /Jämför \(3\)/ }).first().click().catch(() => {});
  await page.waitForTimeout(1800);
  const body = await page.locator('body').innerText();
  // "Betyg" appears in the table row label and as a common-properties badge
  // when all ratings match — that's one concept shown in two places, allowed.
  // What must not happen: a second raw-formatted rating row (snake_case key).
  const betygCount = (body.match(/^Betyg$/gm) || []).length;
  check('compare-single-betyg-row', betygCount === 1, `Betyg rows=${betygCount}`);
  check('compare-no-raw-rating-key', !body.includes('rating:'), 'raw rating key leaked');
  check('compare-no-raw-precision', !body.includes('4.6123456789'), 'raw precision leaked');
  check('compare-no-snake-key', !body.includes('cooking_time_minutes') && !body.includes('climate_impact_kg:'), 'raw key leaked');
  check('compare-climate-row', body.includes('Klimat (kg CO₂e/portion)') && body.includes('1,4'), 'no climate row / 1,4');
  check('compare-common-swedish', body.includes('Gemensamma ingredienser') || body.includes('Portioner: 4'), 'common panel not Swedish');
  const grid = await page.evaluate(() => {
    const cards = [...document.querySelectorAll('.comparison-card')];
    if (cards.length < 3) return null;
    const tops = cards.slice(0, 3).map((c) => Math.round(c.getBoundingClientRect().top));
    return { tops, sameRow: Math.abs(tops[0] - tops[1]) <= 2 && Math.abs(tops[0] - tops[2]) <= 2 };
  });
  check('compare-3-side-by-side-1280', !!grid && grid.sameRow, JSON.stringify(grid));
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  check('compare-no-h-overflow-1280', overflow <= 0, `overflow=${overflow}px`);
  await page.screenshot({ path: 'docs/design/screenshots/verify6-compare-1280.png', fullPage: true });
  await page.close();
}

// --- compare 3 recipes at 375 (stacked acceptable, no overflow) ---
{
  const page = await open(375, 812);
  const cmp = page.getByRole('button', { name: 'Jämför', exact: true });
  await cmp.nth(0).click().catch(() => {}); await page.waitForTimeout(300);
  await cmp.nth(1).click().catch(() => {}); await page.waitForTimeout(300);
  await cmp.nth(2).click().catch(() => {}); await page.waitForTimeout(300);
  await page.getByRole('button', { name: /Jämför \(3\)/ }).first().click().catch(() => {});
  await page.waitForTimeout(1800);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  check('compare-no-h-overflow-375', overflow <= 0, `overflow=${overflow}px`);
  await page.screenshot({ path: 'docs/design/screenshots/verify6-compare-375.png', fullPage: true });
  await page.close();
}

await browser.close();
console.log(fails.length ? `\nFAILURES (${fails.length}): ${fails.join(', ')}` : '\nALL CHECKS PASSED');
process.exit(fails.length ? 1 : 0);

import { chromium } from 'playwright-core';
import fs from 'node:fs';

const stub = fs.readFileSync(new URL('./host-stub.js', import.meta.url), 'utf8');
const browser = await chromium.launch({
  executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  args: ['--no-sandbox'],
});
const results = [];
const check = (name, ok, extra = '') => results.push(`${ok ? 'PASS' : 'FAIL'} ${name}${extra ? ' — ' + extra : ''}`);

const float = (el) => {
  const cs = getComputedStyle(el);
  const r = el.getBoundingClientRect();
  return { pl: parseFloat(cs.paddingLeft), pr: parseFloat(cs.paddingRight), gap: cs.gap, w: r.width, h: r.height };
};

async function pageAt(width, height) {
  const p = await browser.newPage({ viewport: { width, height } });
  p.on('pageerror', (e) => console.log('[pageerror]', String(e).slice(0, 200)));
  await p.addInitScript(stub);
  await p.goto('http://127.0.0.1:4173/?tool=search_recipes&theme=light', { waitUntil: 'networkidle', timeout: 30000 }).catch(() => {});
  await p.waitForTimeout(2200);
  return p;
}

// ---------- filters: spacing + types of controls ----------
let p = await pageAt(1280, 900);
await p.getByRole('button', { name: /Visa filter/ }).first().click();
await p.waitForTimeout(500);
const filterMetrics = await p.evaluate(() => {
  const out = {};
  const selects = document.querySelectorAll('.rv-field [data-slot="select-trigger"], .rv-field [role="combobox"], .rv-field [aria-haspopup]');
  out.selectTriggers = selects.length;
  out.selectSamples = [...selects].slice(0, 3).map((el) => {
    const padded = el.closest('button, [class*="_SelectControl_"]') || el;
    const label = el.querySelector('span') || el;
    return {
      tag: padded.tagName,
      cls: (padded.className || '').toString().slice(0, 80),
      pl: getComputedStyle(padded).paddingLeft,
      pr: getComputedStyle(padded).paddingRight,
      labelInset: Math.round(label.getBoundingClientRect().left - padded.getBoundingClientRect().left),
    };
  });
  const inputs = document.querySelectorAll('.rv-field input');
  out.inputs = [...inputs].map((el) => ({ pl: getComputedStyle(el).paddingLeft, pr: getComputedStyle(el).paddingRight }));
  const pad = document.querySelector('.rv-pad');
  out.rvPadPadding = pad ? getComputedStyle(pad).paddingLeft : null;
  const field = document.querySelector('.rv-field');
  out.fieldGap = field ? getComputedStyle(field).gap : null;
  const space4 = getComputedStyle(document.documentElement).getPropertyValue('--space-4');
  out.space4Var = space4;
  return out;
});
console.log('FILTER METRICS', JSON.stringify(filterMetrics, null, 1));
check('filter selects render', filterMetrics.selectTriggers >= 6, `found ${filterMetrics.selectTriggers}`);
check('select text has left padding', filterMetrics.selectSamples.every((s) => parseFloat(s.pl) >= 8 && s.labelInset >= 8), JSON.stringify(filterMetrics.selectSamples));
check('input text has left padding', filterMetrics.inputs.every((i) => parseFloat(i.pl) >= 8), JSON.stringify(filterMetrics.inputs));
check('--space-4 defined', (filterMetrics.space4Var || '').includes('16px') || (filterMetrics.space4Var || '').trim() !== '', filterMetrics.space4Var);
check('.rv-pad has padding', parseFloat(filterMetrics.rvPadPadding || '0') >= 12, filterMetrics.rvPadPadding);
check('.rv-field gap non-zero', filterMetrics.fieldGap && filterMetrics.fieldGap !== 'normal' && parseFloat(filterMetrics.fieldGap) > 0, filterMetrics.fieldGap);
await p.screenshot({ path: 'docs/design/screenshots/search-filters-1280-light.png', fullPage: true });

// ---------- sort: actual order changes + request params are strings ----------
await p.waitForSelector('.recipe-card h3', { timeout: 10000 }).catch(() => {});
const titlesBefore = await p.$$eval('.recipe-card h3, .recipe-card h3, .recipe-card-title', (els) => els.map((e) => e.textContent.trim()));
await p.locator('.rv-field [aria-haspopup], .rv-field [role="combobox"]').nth(5).click(); // Sortera select (6th)
await p.waitForTimeout(600);
const sortOptions = await p.$$eval('[role="option"], [role="listbox"] *', (els) => els.map((e) => e.textContent.trim()).filter(Boolean).slice(0, 10));
console.log('SORT OPTIONS', JSON.stringify(sortOptions));
const opt = p.getByRole('option', { name: /Bäst betyg/ }).first();
if (await opt.count()) await opt.click().catch(() => {});
await p.waitForTimeout(1200);
await p.waitForFunction(
  () => {
    const h = document.querySelector('.recipe-card h3');
    return h && h.textContent.includes('Klassisk');
  },
  { timeout: 10000 },
).catch(() => {});
await p.waitForTimeout(400);
const titlesAfter = await p.$$eval('.recipe-card h3', (els) => els.map((e) => e.textContent.trim()));
const calls = await p.evaluate(() => (window.__calls || []).filter((c) => c.name === 'search_recipes'));
const lastSortCall = [...calls].reverse().find((c) => 'sort_by' in (c.args || {}));
console.log('TITLES before:', JSON.stringify(titlesBefore));
console.log('TITLES after :', JSON.stringify(titlesAfter));
console.log('LAST CALLS:', JSON.stringify(calls.slice(-3)));
check('sort options listed', sortOptions.some((t) => /Bäst betyg/.test(t)), JSON.stringify(sortOptions));
check('sort sent string sort_by=rating', lastSortCall && lastSortCall.args.sort_by === 'rating', JSON.stringify(lastSortCall?.args));
check('sort changes displayed order', JSON.stringify(titlesAfter) !== JSON.stringify(titlesBefore) && (titlesAfter[0] || '').includes('Klassisk'), titlesAfter[0] || '');

// ---------- category filter: immediate search, string param ----------
await p.getByRole('button', { name: /Visa filter/ }).first().click().catch(() => {}); // ensure open
await p.waitForTimeout(300);
await p.locator('.rv-field [aria-haspopup], .rv-field [role="combobox"]').nth(0).click(); // Kategori
await p.waitForTimeout(600);
const catOpt = p.getByRole('option', { name: 'Vegetariskt', exact: true }).first();
if (await catOpt.count()) await catOpt.click().catch(() => {});
await p.waitForTimeout(1200);
await p.waitForFunction(
  () => document.querySelectorAll('.recipe-card h3').length === 2,
  { timeout: 10000 },
).catch(() => {});
await p.waitForTimeout(400);
const catCalls = await p.evaluate(() => (window.__calls || []).filter((c) => c.name === 'search_recipes'));
const lastCatCall = [...catCalls].reverse().find((c) => 'category' in (c.args || {}));
const titlesCat = await p.$$eval('.recipe-card h3', (els) => els.map((e) => e.textContent.trim()));
console.log('CAT CALL:', JSON.stringify(lastCatCall?.args), 'TITLES:', JSON.stringify(titlesCat));
check('category sent as string', lastCatCall && lastCatCall.args.category === 'Vegetariskt', JSON.stringify(lastCatCall?.args));
check('category filters results', titlesCat.length === 2 && titlesCat.every((t) => /tacos|Sallad/.test(t)), JSON.stringify(titlesCat));
await p.screenshot({ path: 'docs/design/screenshots/search-results-1280-light.png', fullPage: true });
await p.close();

// ---------- detail: ingredients qty-first, capitalized, no fallback; instructions numbered ----------
p = await pageAt(1280, 900);
await p.getByRole('button', { name: 'Visa recept' }).first().click();
await p.waitForTimeout(1500);
const detail = await p.evaluate(() => {
  const items = [...document.querySelectorAll('.ingredient-item')].map((li) => {
    const q = li.querySelector('.ingredient-quantity');
    const n = li.querySelector('.ingredient-name');
    const qr = q?.getBoundingClientRect();
    const nr = n?.getBoundingClientRect();
    return {
      quantity: q?.textContent.trim() ?? null,
      name: n?.textContent.trim(),
      prep: li.querySelector('.ingredient-preparation')?.textContent.trim() ?? null,
      qtyLeftOfName: qr && nr ? qr.left < nr.left : null,
    };
  });
  const steps = [...document.querySelectorAll('.instruction-item')].map((li) => ({
    num: li.querySelector('.instruction-number')?.textContent.trim(),
    text: li.querySelector('.instruction-content')?.textContent.trim(),
  }));
  return { items, steps, bodyHasFallback: document.body.textContent.includes('enligt originalreceptet') };
});
console.log('DETAIL', JSON.stringify(detail, null, 1));
check('no fallback text anywhere', !detail.bodyHasFallback);
check('quantities first column', detail.items.filter((i) => i.quantity).every((i) => i.qtyLeftOfName === true));
check('names capitalized', detail.items.every((i) => /^[A-ZÅÄÖ]/.test(i.name || '')), detail.items.map((i) => i.name).join(' | '));
check('qty-less smör shows prep, no quantity', detail.items.some((i) => i.name === 'Smör' && i.quantity === null && /stekning/.test(i.prep || '')));
check('qty-less salt shows name only', detail.items.some((i) => i.name === 'Salt' && i.quantity === null && !i.prep));
check('instructions numbered steps', detail.steps.length === 4 && detail.steps[0].num === '1' && detail.steps[3].num === '4', JSON.stringify(detail.steps.map((s) => s.num)));
check('instruction text intact', detail.steps[0].text.includes('200 grader'));
await p.screenshot({ path: 'docs/design/screenshots/detail-1280-light.png', fullPage: true });
await p.close();

// ---------- mobile 375 ----------
p = await pageAt(375, 812);
await p.getByRole('button', { name: /Visa filter/ }).first().click().catch(() => {});
await p.waitForTimeout(600);
const mobile = await p.evaluate(() => {
  const field = document.querySelector('.rv-field');
  const input = document.querySelector('.rv-field input');
  return {
    fieldW: field?.getBoundingClientRect().width,
    vw: innerWidth,
    inputPl: input ? getComputedStyle(input).paddingLeft : null,
    overflow: document.documentElement.scrollWidth <= innerWidth + 1,
  };
});
console.log('MOBILE', JSON.stringify(mobile));
check('mobile field fits viewport', mobile.fieldW <= mobile.vw + 1, `${mobile.fieldW} vs ${mobile.vw}`);
check('mobile input padding', parseFloat(mobile.inputPl || '0') >= 8, mobile.inputPl);
check('mobile no h-overflow', mobile.overflow);
await p.screenshot({ path: 'docs/design/screenshots/search-filters-375-light.png', fullPage: true });
await p.getByRole('button', { name: 'Visa recept' }).first().click().catch(() => {});
await p.waitForTimeout(1500);
const mobileDetail = await p.evaluate(() => ({
  items: document.querySelectorAll('.ingredient-item').length,
  overflow: document.documentElement.scrollWidth <= innerWidth + 1,
}));
check('mobile detail renders ingredients', mobileDetail.items >= 6, String(mobileDetail.items));
check('mobile detail no h-overflow', mobileDetail.overflow);
await p.screenshot({ path: 'docs/design/screenshots/detail-375-light.png', fullPage: true });
await p.close();

await browser.close();
console.log('\n' + results.join('\n'));
const failed = results.filter((r) => r.startsWith('FAIL'));
console.log(failed.length ? `\n${failed.length} FAILURES` : '\nALL CHECKS PASSED');
process.exit(failed.length ? 1 : 0);

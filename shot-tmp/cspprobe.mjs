import { chromium } from 'playwright-core';
import fs from 'node:fs';
const stub = fs.readFileSync(new URL('./host-stub.js', import.meta.url), 'utf8');
const browser = await chromium.launch({ executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', args:['--no-sandbox']});
async function run(label, csp) {
  const ctx = await browser.newContext({ viewport:{width:1280,height:800} });
  const page = await ctx.newPage();
  const violations=[];
  page.on('console', m=>{ if(/Content Security/i.test(m.text()) && /blocked|violates/i.test(m.text())) violations.push(m.text().slice(0,220)) });
  page.on('pageerror', e=>console.log(label,'[pageerror]', String(e).slice(0,150)));
  if (csp) await page.route('http://127.0.0.1:4173/**', async r=>{
    const resp = await r.fetch();
    await r.fulfill({ status: resp.status(), headers:{...resp.headers(), 'Content-Security-Policy': csp}, body: await resp.body() });
  });
  await page.addInitScript(stub);
  await page.goto('http://127.0.0.1:4173/?tool=search_recipes&theme=light',{waitUntil:'networkidle',timeout:30000}).catch(()=>{});
  await page.waitForTimeout(1500);
  const r = await page.evaluate(async()=>{
    await document.fonts.load('700 40px "Coop Sans Variable"','Coop').catch(()=>{});
    let face='none'; document.fonts.forEach(f=>{if(/Coop/i.test(f.family))face=f.status});
    const m=(s)=>{const c=document.createElement('canvas').getContext('2d');c.font=s;return Math.round(c.measureText('Coop Recept').width)};
    return {face, check:document.fonts.check('16px "Coop Sans Variable"'), wCoop:m('700 40px "Coop Sans Variable"'), wSans:m('700 40px sans-serif')};
  });
  console.log(label, JSON.stringify(r), 'violations=', violations.length);
  await ctx.close();
}
await run('NO-CSP     ', null);
await run('STRICT-host', "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src https://res.cloudinary.com https://www.coop-cdn.se https://dr.coop.se; font-src https://res.cloudinary.com https://www.coop-cdn.se https://dr.coop.se");
await run('STRICT+data', "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src https://res.cloudinary.com https://www.coop-cdn.se https://dr.coop.se data:; font-src https://res.cloudinary.com data:");
await browser.close();

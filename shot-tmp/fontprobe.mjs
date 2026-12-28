import { chromium } from 'playwright-core';
import fs from 'node:fs';
const stub = fs.readFileSync(new URL('./host-stub.js', import.meta.url), 'utf8');
const browser = await chromium.launch({ executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', args:['--no-sandbox']});
const page = await browser.newPage({viewport:{width:1280,height:900}});
page.on('pageerror', e=>console.log('[pageerror]', String(e).slice(0,300)));
page.on('console', m=>{ if(/font|Coop/i.test(m.text())) console.log('[console]', m.text().slice(0,300)) });
await page.addInitScript(stub);
await page.goto('http://127.0.0.1:4173/?tool=search_recipes&theme=light',{waitUntil:'networkidle',timeout:30000}).catch(()=>{});
await page.waitForTimeout(2000);
const info = await page.evaluate(async()=>{
  const cs=(el)=>el?getComputedStyle(el):null;
  const body=document.body, brand=document.querySelector('.rv-brand-name'), btn=document.querySelector('button');
  const load = await document.fonts.load('16px "Coop Sans Variable"','Coop Recept').catch(e=>String(e));
  const check = document.fonts.check('16px "Coop Sans Variable"');
  let wf=[]; document.fonts.forEach(f=>{ if(/Coop/i.test(f.family)) wf.push({family:f.family,weight:f.weight,stretch:f.stretch,style:f.style,status:f.status}) });
  // canvas measure: compare widths coop vs fallback
  const cv=document.createElement('canvas').getContext('2d');
  const w=(fam)=>{cv.font=`40px ${fam}`;return cv.measureText('Coop Recept Laxgratäng').width};
  return {
    bodyFont: cs(body)?.fontFamily, brandFont: cs(brand)?.fontFamily, btnFont: cs(btn)?.fontFamily,
    rootFontSans: getComputedStyle(document.documentElement).getPropertyValue('--font-sans').trim(),
    rootFontBase: getComputedStyle(document.documentElement).getPropertyValue('--font-family-base').trim(),
    cdsBody: getComputedStyle(document.documentElement).getPropertyValue('--cds-semantic-typography-body-font-family').trim(),
    check, loadLen: Array.isArray(load)?load.length:typeof load, loadStr: String(load).slice(0,120),
    faces: wf,
    wCoop: w('"Coop Sans Variable", sans-serif'), wFallback: w('sans-serif'), wArial: w('Arial'),
  };
});
console.log('FONTPROBE:', JSON.stringify(info,null,1));
await browser.close();

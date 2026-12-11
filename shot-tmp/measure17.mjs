import { chromium } from 'playwright-core';
import fs from 'node:fs';
const stub = fs.readFileSync(new URL('./host-stub.js', import.meta.url), 'utf8');
const browser = await chromium.launch({ executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', args:['--no-sandbox']});
const page = await browser.newPage({viewport:{width:375,height:812}});
page.on('pageerror', e=>console.log('[pageerror]', String(e).slice(0,200)));
await page.addInitScript(stub);
await page.goto('http://127.0.0.1:4173/?tool=search_recipes&theme=light',{waitUntil:'networkidle',timeout:30000}).catch(()=>{});
await page.waitForTimeout(2400);
const info = await page.evaluate(()=>{
  const btns=[...document.querySelectorAll('button')].filter(b=>b.offsetParent!==null).map(b=>{
    const r=b.getBoundingClientRect();
    return {label:(b.getAttribute('aria-label')||b.textContent||'').trim().slice(0,30), h:Math.round(r.height), w:Math.round(r.width)};
  });
  return { overflowX: document.documentElement.scrollWidth > window.innerWidth, sw:document.documentElement.scrollWidth, iw:window.innerWidth, minBtnH: btns.length?Math.min(...btns.map(b=>b.h)):null, small: btns.filter(b=>b.h<44) };
});
console.log('AUDIT375:', JSON.stringify(info,null,1));
await browser.close();
console.log('measure17 done');

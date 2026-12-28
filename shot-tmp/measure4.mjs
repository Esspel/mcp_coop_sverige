import { chromium } from 'playwright-core';
import fs from 'node:fs';
const stub = fs.readFileSync(new URL('./host-stub.js', import.meta.url), 'utf8');
const b = await chromium.launch({ executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', args: ['--no-sandbox'] });
const p = await b.newPage({ viewport:{width:1280,height:900} });
p.on('pageerror', e=>console.log('[pageerror]', String(e).slice(0,300)));
await p.addInitScript(stub);
await p.goto('http://127.0.0.1:4173/?tool=get_recipe&theme=light',{waitUntil:'networkidle'}).catch(()=>{});
await p.waitForTimeout(3000);
console.log(await p.evaluate(()=>{
 const btns=[...document.querySelectorAll('button')].slice(0,6).map(x=>{const cs=getComputedStyle(x); const r=x.getBoundingClientRect();
  return {t:x.textContent.trim().slice(0,24), w:Math.round(r.width), h:Math.round(r.height), pad:`${cs.paddingLeft}/${cs.paddingRight}`, size:x.dataset?.size, variant:x.dataset?.variant, gutter:cs.getPropertyValue('--button-gutter'), bsize:cs.getPropertyValue('--button-size'), innerPad:(()=>{const i=x.querySelector('span'); return i?getComputedStyle(i).paddingLeft:null})()}});
 const html=document.documentElement.className;
 const bodyText=document.body.innerText.slice(0,200).replaceAll('\n',' | ');
 return JSON.stringify({html,bodyText,btns},null,1);
}));
await b.close();

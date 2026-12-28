import { chromium } from 'playwright-core';
import fs from 'node:fs';
const stub = fs.readFileSync(new URL('./host-stub.js', import.meta.url), 'utf8');
const b = await chromium.launch({ executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', args: ['--no-sandbox'] });
const p = await b.newPage({ viewport:{width:1280,height:900} });
await p.addInitScript(stub);
await p.goto('http://127.0.0.1:4173/?tool=search_recipes&theme=light',{waitUntil:'networkidle'}).catch(()=>{});
await p.waitForTimeout(2000);
const out = await p.evaluate(()=>{
 const walk=(e,d=0)=>{ if(!e||d>8)return ''; const r=e.getBoundingClientRect(); const cs=getComputedStyle(e);
  return ' '.repeat(d*2)+`<${e.tagName.toLowerCase()} class="${String(e.className).slice(0,70)}" w=${Math.round(r.width)} pad=${cs.paddingLeft}/${cs.paddingRight} box=${cs.boxSizing} disp=${cs.display} ovf=${cs.overflowX} text="${(e.children.length?'':e.textContent.trim().slice(0,20))}"\n`+[...e.children].map(c=>walk(c,d+1)).join('')};
 return walk(document.querySelector('.recipe-card')) + '\n---SEARCH---\n' + walk(document.querySelector('form'));
});
console.log(out);
await b.close();

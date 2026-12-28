import { chromium } from 'playwright-core';
import fs from 'node:fs';
const stub = fs.readFileSync(new URL('./host-stub.js', import.meta.url), 'utf8');
const b = await chromium.launch({ executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', args: ['--no-sandbox'] });
for (const w of [1280,375]) {
 const p = await b.newPage({ viewport: { width:w, height: 900 } });
 await p.addInitScript(stub);
 await p.goto('http://127.0.0.1:4173/?tool=search_recipes&theme=light', { waitUntil: 'networkidle' }).catch(()=>{});
 await p.waitForTimeout(2000);
 console.log('WIDTH',w, JSON.stringify(await p.evaluate(() => {
  const R=e=>e?{l:Math.round(e.getBoundingClientRect().left),r:Math.round(e.getBoundingClientRect().right),w:Math.round(e.getBoundingClientRect().width),cls:String(e.className).slice(0,90)}:null;
  const searchBtns=[...document.querySelectorAll('form button')].map(b=>({t:b.textContent.trim(),...R(b), minW:getComputedStyle(b).minWidth, flex:getComputedStyle(b).flex}));
  const card=document.querySelector('.recipe-card');
  const cardBtns=card?[...card.querySelectorAll('button')].map(b=>({t:b.textContent.trim(),...R(b)})):[];
  const cardRow=card?.querySelectorAll('button')[0]?.parentElement;
  const inputWrap=document.querySelector('#rv-search')?.parentElement;
  const inner=inputWrap?.parentElement;
  return {docW:document.documentElement.scrollWidth, inner:R(inner), inputWrap:R(inputWrap), inputMinW: inputWrap?getComputedStyle(inputWrap).minWidth:null, searchBtns, card:R(card), cardRow:R(cardRow), cardRowGap:cardRow?getComputedStyle(cardRow).gap:null, cardBtns};
 }), null, 1));
 await p.close();
}
await b.close();

import { chromium } from 'playwright-core';
import fs from 'node:fs';
const stub = fs.readFileSync(new URL('./host-stub.js', import.meta.url), 'utf8');
const browser = await chromium.launch({ executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', args:['--no-sandbox']});
const page = await browser.newPage({viewport:{width:375,height:812}});
page.on('pageerror', e=>console.log('[pageerror]', String(e).slice(0,200)));
await page.addInitScript(stub);
await page.goto('http://127.0.0.1:4173/?tool=search_recipes&theme=light',{waitUntil:'networkidle',timeout:30000}).catch(()=>{});
await page.waitForTimeout(2400);
const tabOrder=[];
for(let i=0;i<10;i++){
  await page.keyboard.press('Tab');
  tabOrder.push(await page.evaluate(()=>{const a=document.activeElement;return a?`${a.tagName} "${(a.getAttribute('aria-label')||a.textContent||'').trim().slice(0,40)}"`:'';}));
}
console.log('TAB ORDER:', JSON.stringify(tabOrder,null,1));
// focus-visible ring on search input
await page.locator('#rv-search').focus();
await page.keyboard.press('Tab'); await page.keyboard.press('Shift+Tab'); // ensure :focus-visible path via keyboard-ish focus
await page.evaluate(()=>document.getElementById('rv-search')?.focus());
await page.keyboard.type('lax');
await page.waitForTimeout(400);
console.log('search value after typing:', await page.inputValue('#rv-search'));
// clear via button, check value cleared + focus returns to search
await page.getByRole('button',{name:'Rensa sökning'}).click().catch(e=>console.log('clear click fail',e.message.slice(0,120)));
await page.waitForTimeout(400);
console.log('after clear:', await page.evaluate(()=>({v:document.getElementById('rv-search')?.value, focused:document.activeElement?.id})));
// Escape clears and keeps focus
await page.locator('#rv-search').focus(); await page.keyboard.type('lax'); await page.waitForTimeout(300);
await page.keyboard.press('Escape'); await page.waitForTimeout(300);
console.log('after Escape:', await page.evaluate(()=>({v:document.getElementById('rv-search')?.value, focused:document.activeElement?.id})));
// portion stepper named buttons in detail
await page.getByRole('button',{name:'Visa recept'}).first().click().catch(()=>{});
await page.waitForTimeout(1500);
const stepper = await page.evaluate(()=>[...document.querySelectorAll('button')].map(b=>b.getAttribute('aria-label')||b.textContent.trim()).filter(Boolean));
console.log('detail buttons:', JSON.stringify(stepper));
await browser.close();
console.log('measure16 done');

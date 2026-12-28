import { chromium } from 'playwright-core';
import fs from 'node:fs';
const stub = fs.readFileSync(new URL('./host-stub.js', import.meta.url), 'utf8');
const b = await chromium.launch({ executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', args: ['--no-sandbox'] });
const p = await b.newPage({ viewport:{width:1280,height:900} });
await p.addInitScript(stub);
await p.goto('http://127.0.0.1:4173/?tool=get_recipe&theme=light',{waitUntil:'networkidle'}).catch(()=>{});
await p.waitForTimeout(3000);
console.log(await p.evaluate(()=>{
  const out={};
  // probe by clicking Visa recept on search instead
  return JSON.stringify(out);
}));
// click-through path: load search, click first Visa recept
await p.goto('http://127.0.0.1:4173/?tool=search_recipes&theme=light',{waitUntil:'networkidle'}).catch(()=>{});
await p.waitForTimeout(2500);
await p.getByRole('button',{name:'Visa recept'}).first().click().catch(e=>console.log('click err',String(e).slice(0,120)));
await p.waitForTimeout(2000);
console.log('AFTER CLICK BODY:', (await p.locator('body').innerText()).slice(0,600).replaceAll('\n',' | '));
await p.screenshot({path:'docs/design/screenshots/detail-probe.png', fullPage:true});
await b.close();

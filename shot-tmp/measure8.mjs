import { chromium } from 'playwright-core';
import fs from 'node:fs';
const stub = fs.readFileSync(new URL('./host-stub.js', import.meta.url), 'utf8');
const b = await chromium.launch({ executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', args: ['--no-sandbox'] });
const p = await b.newPage({ viewport:{width:1280,height:900} });
await p.addInitScript(stub);
await p.goto('http://127.0.0.1:4173/?tool=search_recipes&theme=light',{waitUntil:'networkidle'}).catch(()=>{});
await p.waitForTimeout(2200);
console.log(await p.evaluate(()=>{
 const el=document.querySelector('form button');
 const chain=[]; let n=el; while(n && chain.length<8){ chain.push(n.tagName+'.'+String(n.className).slice(0,40)+' rv='+(n.classList?.contains('recipe-viewer'))); n=n.parentElement; }
 return JSON.stringify({chain, matchesRV: el.matches('.recipe-viewer .Button'), pad:getComputedStyle(el).paddingLeft},null,1);
}));
await b.close();

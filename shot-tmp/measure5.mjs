import { chromium } from 'playwright-core';
import fs from 'node:fs';
const stub = fs.readFileSync(new URL('./host-stub.js', import.meta.url), 'utf8');
const b = await chromium.launch({ executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', args: ['--no-sandbox'] });
const p = await b.newPage({ viewport:{width:1280,height:900} });
await p.addInitScript(stub);
await p.goto('http://127.0.0.1:4173/?tool=get_recipe&theme=light',{waitUntil:'networkidle'}).catch(()=>{});
await p.waitForTimeout(2500);
const out = await p.evaluate(()=>{
 const el=document.querySelector('button');
 const rules=[];
 for(const sheet of document.styleSheets){
   let rs; try{ rs=sheet.cssRules }catch{ continue }
   const walk=(list,layer)=>{ for(const r of list){ if(r.cssRules) walk(r.cssRules, r.name||layer);
     else if(r.selectorText && /Button|^\*|button/.test(r.selectorText) && r.style.cssText.includes('padding')) rules.push({layer,sel:r.selectorText,pad:r.style.padding, pri:r.style.getPropertyPriority('padding')});
   }};
   walk(rs, sheet.ownerNode?.tagName||'');
 }
 const cs=getComputedStyle(el);
 return JSON.stringify({computedPadding:cs.paddingLeft+'/'+cs.paddingRight, gutter:cs.getPropertyValue('--button-gutter'), matchesPaddingRules:rules.slice(0,15)},null,1);
});
console.log(out);
await b.close();

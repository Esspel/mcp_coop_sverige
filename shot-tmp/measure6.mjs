import { chromium } from 'playwright-core';
import fs from 'node:fs';
const stub = fs.readFileSync(new URL('./host-stub.js', import.meta.url), 'utf8');
const b = await chromium.launch({ executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', args: ['--no-sandbox'] });
const p = await b.newPage({ viewport:{width:1280,height:900} });
await p.addInitScript(stub);
await p.goto('http://127.0.0.1:4173/?tool=search_recipes&theme=light',{waitUntil:'networkidle'}).catch(()=>{});
await p.waitForTimeout(2200);
const out = await p.evaluate(()=>{
 const el=document.querySelector('form button');
 const hits=[];
 const scan=(rules,layer,path)=>{ for(const r of rules){
   if(r.cssRules) scan(r.cssRules, r.name||layer, path);
   else if(r.cssText && r.cssText.includes('padding') && (()=>{try{return el.matches(r.selectorText)}catch{return false}})())
     hits.push({layer, sel:r.selectorText, pad:r.style.padding});
 }};
 for(const st of document.styleSheets){ try{ scan(st.cssRules,'','') }catch{} }
 return JSON.stringify({hits, computed:getComputedStyle(el).paddingLeft},null,1);
});
console.log(out);
await b.close();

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
 const cs=getComputedStyle(el);
 // inline override test: does padding apply at all?
 el.style.paddingLeft='99px';
 const afterInline=getComputedStyle(el).paddingLeft;
 el.style.paddingLeft='';
 const hits=[];
 const scan=(rules,layer)=>{ for(const r of rules){
   if(r.cssRules) scan(r.cssRules, r.name||layer);
   else if(r.style && r.style.padding !== undefined && r.style.padding !== '' && (()=>{try{return el.matches(r.selectorText)}catch{return false}})())
     hits.push(layer+'|'+r.selectorText+'|'+r.style.padding);
 }};
 for(const st of document.styleSheets){ try{ scan(st.cssRules,'unlayered') }catch(e){ hits.push('ERR '+e.message) } }
 return JSON.stringify({tag:el.tagName, cls:el.className, afterInline, computedPadL:cs.paddingLeft, padLProp:cs.getPropertyValue('--button-gutter'), hits:hits.slice(0,20), sheets:document.styleSheets.length},null,1);
});
console.log(out);
await b.close();

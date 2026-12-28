import { chromium } from 'playwright-core';
import fs from 'node:fs';
const stub = fs.readFileSync(new URL('./host-stub.js', import.meta.url), 'utf8');
const mk = async (exe) => {
  const b = await chromium.launch({ executablePath: exe, args:['--no-sandbox'] });
  const p = await b.newPage({ viewport:{width:1280,height:900} });
  p.on('pageerror', e=>console.log('[pageerror]', String(e).slice(0,150)));
  await p.addInitScript(stub);
  await p.goto('http://127.0.0.1:4173/?tool=search_recipes&theme=light',{waitUntil:'networkidle',timeout:30000}).catch(()=>{});
  await p.waitForTimeout(1500);
  const r = await p.evaluate(async()=>{
    await document.fonts.load('700 40px "Coop Sans Variable"','AgR');
    await document.fonts.load('40px "Coop Sans Variable"','AgR');
    const cv=document.createElement('canvas'); cv.width=1200; cv.height=200;
    const ctx=cv.getContext('2d');
    const draw=(fam,y)=>{ctx.font=`700 120px ${fam}`;ctx.fillStyle='#000';ctx.fillText('AgRjptyCoop',10,y)};
    draw('"Coop Sans Variable"',80); draw('sans-serif',190);
    const d=ctx.getImageData(0,0,1200,200).data; let top=0,bot=0,all=0;
    for(let y=0;y<200;y++)for(let x=0;x<1200;x++){const a=d[(y*1200+x)*4+3]; if(a>0){all++; if(y<100)top++;else bot++;}}
    const m=(s)=>{const c=document.createElement('canvas').getContext('2d');c.font=s;return Math.round(c.measureText('AgRjptyW').width*10)/10};
    let faces=[]; document.fonts.forEach(f=>{if(/Coop/i.test(f.family))faces.push(f.status+'/'+f.weight)});
    return {top,bot,check:document.fonts.check('16px "Coop Sans Variable"'),faces,
      meas:[m('120px "Coop Sans Variable"'), m('120px sans-serif'), m('120px Arial'), m('120px "Segoe UI"')]};
  });
  await b.close(); return r;
};
console.log('EDGE:', JSON.stringify(await mk('C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe')));
const fs2=fs.existsSync('C:/Program Files/Google/Chrome/Application/chrome.exe')?'C:/Program Files/Google/Chrome/Application/chrome.exe':null;
if(fs2) console.log('CHROME:', JSON.stringify(await mk(fs2))); else console.log('CHROME: not installed');

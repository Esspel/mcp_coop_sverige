import { chromium } from 'playwright-core';
import fs from 'node:fs';
const stub = fs.readFileSync(new URL('./host-stub.js', import.meta.url), 'utf8');
const browser = await chromium.launch({ executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', args:['--no-sandbox']});
const page = await browser.newPage({viewport:{width:1280,height:900}});
page.on('pageerror', e=>console.log('[pageerror]', String(e).slice(0,200)));
await page.addInitScript(stub);
await page.goto('http://127.0.0.1:4173/?tool=search_recipes&theme=light',{waitUntil:'networkidle',timeout:30000}).catch(()=>{});
await page.waitForTimeout(1500);
const r = await page.evaluate(async()=>{
  await document.fonts.load('300 40px "Coop Sans Variable"','Coop');
  await document.fonts.load('900 40px "Coop Sans Variable"','Coop');
  const cv=document.createElement('canvas'); cv.width=1400; cv.height=320;
  const ctx=cv.getContext('2d');
  const ink=(w,y,fam)=>{ctx.font=`${w} 120px ${fam}`;ctx.fillStyle='#000';ctx.fillText('Coop Recept',10,y)};
  ink(300,110,'"Coop Sans Variable"'); ink(900,250,'"Coop Sans Variable"');
  const d=ctx.getImageData(0,0,1400,320).data; let light=0,heavy=0;
  for(let y=0;y<320;y++)for(let x=0;x<1400;x++){const a=d[(y*1400+x)*4+3]; if(a>0){if(y<160)light++;else heavy++;}}
  const m=(s)=>{const c=document.createElement('canvas').getContext('2d');c.font=s;return Math.round(c.measureText('Coop Recept').width)};
  let face='none'; document.fonts.forEach(f=>{if(/Coop/i.test(f.family))face=f.status+' stretch='+f.stretch+' weight='+f.weight});
  return {light,heavy,heavyHeavier: heavy>light, face, check:document.fonts.check('16px "Coop Sans Variable"'),
    w300:m('300 40px "Coop Sans Variable"'), w900:m('900 40px "Coop Sans Variable"'), wSans:m('900 40px sans-serif')};
});
console.log('WEIGHTTEST:', JSON.stringify(r));
await browser.close();

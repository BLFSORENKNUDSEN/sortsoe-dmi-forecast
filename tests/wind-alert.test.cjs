const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

async function render(file, wind, water = null) {
  const section = {hidden:true, innerHTML:'', classList:{add(){},remove(){}}};
  const fetch = async url => {
    const data = url.includes('Vandstand') ? water : wind;
    if (data instanceof Error) throw data;
    return {ok:true,json:async()=>data};
  };
  vm.runInNewContext(fs.readFileSync(file,'utf8'), {
    document:{querySelector:()=>section}, window:{}, fetch,
    console:{error(){}}, Date, Intl, Number, Promise
  });
  await new Promise(resolve=>setImmediate(resolve));
  return section;
}
const clear = {active:false,status:'clear',dataComplete:true,maxWindMs:5,maxGustMs:8};
const unknown = {active:null,status:'unknown',dataComplete:false,maxWindMs:5,maxGustMs:null};
const active = {active:true,status:'active',dataComplete:false,maxWindMs:10,maxGustMs:null};
for (const file of ['web/wind-alert.js','web/alerts.js']) {
  test(file+' hides only a known clear alert',async()=>{
    assert.equal((await render(file,{windAlert:clear})).hidden,true);
  });
  test(file+' shows missing wind data',async()=>{
    const el = await render(file,{windAlert:unknown});
    assert.equal(el.hidden,false);
    assert.match(el.innerHTML,/Ufuldstændig vindprognose/);
  });
  test(file+' supports legacy missing gust data',async()=>{
    const el = await render(file,{windAlert:{active:false,maxWindMs:5,maxGustMs:null}});
    assert.equal(el.hidden,false);
    assert.match(el.innerHTML,/Ufuldstændig/);
  });
  test(file+' keeps actual warning when data incomplete',async()=>{
    const el = await render(file,{windAlert:active});
    assert.match(el.innerHTML,/Varsel om kraftig vind/);
    assert.match(el.innerHTML,/ufuldstændig/);
  });
  test(file+' shows data problem on network error',async()=>{
    const el = await render(file,new Error('offline'));
    assert.equal(el.hidden,false);
    assert.match(el.innerHTML,/Ufuldstændig/);
  });
}
test('water outage does not hide wind warning',async()=>{
  const el=await render('web/alerts.js',{windAlert:active},new Error('offline'));
  assert.match(el.innerHTML,/Varsel om kraftig vind/);
});
test('wind outage does not hide water warning',async()=>{
  const el=await render('web/alerts.js',new Error('offline'),{highWaterAlert:{active:true,peakCm:100,peakTime:'2026-12-20T14:00:00Z'}});
  assert.match(el.innerHTML,/Varsel om høj vandstand/);
  assert.match(el.innerHTML,/Ufuldstændig vindprognose/);
});

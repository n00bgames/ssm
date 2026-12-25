// Run with node --test test_charts.js. Only built-in Node modules are required.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const context=vm.createContext({});
vm.runInContext(fs.readFileSync(__dirname+'/charts.js','utf8'),context);
const ticks=(...args)=>Array.from(context.dayTicks(...args));

test('chart labels distinguish missing names from fields excluded by permissions',()=>{
  const format=context.paymentParties;
  assert.equal(format({},true),'');
  assert.equal(format({sender:'Buyer'},false),'Sender · Buyer');
  assert.equal(format({recipient:'Worker'},true),'Recipient · Worker');
  assert.equal(format({sender:' ',recipient:'Shop'},false),'— → Shop');
  assert.equal(format({sender:'Buyer',recipient:''},true),'Sender · Buyer   /   Recipient · —');
});

test('show every tau, then every second or third as available width shrinks',()=>{
  const days=ticks(3711,3800,3100,25);
  assert.equal(days.length,90);
  assert.equal(days[1],3712);
  assert.equal(ticks(3711,3800,1540,25)[1],3713);
  assert.equal(ticks(3711,3800,1050,25)[1],3714);
  assert.deepEqual(ticks(103,103,280,19),[103]);
  assert.deepEqual(ticks(8,11,280,13),[8,9,10,11]);
});

test('keep both endpoints legible across phone and desktop widths and longer ranges',()=>{
  for(const width of [205,320,600,920,1300,2600]){
    for(const span of [1,2,8,42,89,90,179,1590]){
      const days=ticks(992,992+span,width,25);
      assert.equal(days[0],992);
      assert.equal(days.at(-1),992+span);
      for(let i=1;i<days.length;i++)assert.ok((days[i]-days[i-1])*width/span>=33);
    }
  }
});

test('day detail requests use the displayed entity and selected metric',()=>{
  context.URLSearchParams=URLSearchParams;
  context.api=url=>new URL(url,'http://localhost').searchParams;
  const args=context.transactionPage({entity:'Mill & Co',entity_kind:'business'},
    {sim_day:3713},'expenditure',25);
  assert.deepEqual(Object.fromEntries(args),{
    entity:'Mill & Co',kind:'business',day:'3713',metric:'expenditure',offset:'25'
  });
  const filtered=context.transactionPage({entity:'Mill & Co',entity_kind:'business'},
    {sim_day:3713},'net',25,undefined,new Set(['Fees & Tax','Sale','']));
  assert.deepEqual(new URLSearchParams(filtered.toString()).getAll('category'),['Fees & Tax','Sale','']);
  assert.equal(filtered.get('offset'),'25');
});

// Run with node --test test_charts.js. Only built-in Node modules are required.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const context=vm.createContext({});
vm.runInContext(fs.readFileSync(__dirname+'/charts.js','utf8'),context);
const ticks=(...args)=>Array.from(context.dayTicks(...args));
vm.runInContext(fs.readFileSync(__dirname+'/healthcare.js','utf8'),context);

test('needs rank by daily mean and count days with crises, preserving missing readings',()=>{
  const days=[
    {sim_day:4,needs:{Water:{satisfaction:.4,crises:3}},used:{Tea:5}},
    {sim_day:5,needs:{Water:{satisfaction:.6,crises:0},Rest:{satisfaction:.3,crises:0}}},
    {sim_day:7,needs:{Rest:{satisfaction:.4,crises:1}},used:{Tea:0}}
  ];
  const ranks=context.activityRanks(days,false);
  assert.equal(ranks[0].name,'Rest');
  assert.equal(ranks[1].value,50);
  assert.equal(ranks[1].crisisDays,1);
  assert.equal(ranks[1].observed,2);
  const rows=context.activityRows(days,false,'Water','Tea');
  assert.deepEqual(Array.from(rows[0].values),[40,3,5]);
  assert.deepEqual(Array.from(rows[1].values),[60,0,undefined]);
  assert.deepEqual(Array.from(rows[2].values),[null,undefined,0]);
});

test('medical activity ignores sales-only days, keeps society thoughts and uses elapsed tau',()=>{
  const days=[
    {sim_day:2,activity_hours:24,items:{Bandage:{Used:4,Stock:5},Gel:{Used:3}}},
    {sim_day:38,activity_hours:24,items:{Gel:{Used:6},Bandage:{Made:7}},HealthThoughts:2},
    {sim_day:39,activity_hours:3,items:{Gel:{Stock:12},Kit:{Made:4}}},
    {sim_day:40,finance:true,items:{Gel:{Sold:90}}}
  ];
  assert.deepEqual(Array.from(context.activityWindow(days,30,true),r=>r.sim_day),[38]);
  assert.deepEqual(Array.from(context.activityWindow(days,0,false),r=>r.sim_day),[2,38,39]);
  const ranks=context.activityRanks(days,true);
  assert.equal(ranks[0].name,'Gel');
  assert.equal(ranks[0].value,9);
  assert.equal(ranks[2].value,null);
  assert.equal(ranks[2].name,'Kit');
  const points=context.activityRows(days,true,'Bandage');
  assert.deepEqual(Array.from(points[1].values),[null,7,null,2]);
  assert.equal(context.activityRows(days,true,'')[0].values[0],7);
});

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

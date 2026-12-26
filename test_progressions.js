'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const {indexCrafting}=require('./crafting.js');
const {plan,matchStock,available,findItem}=require('./progressions.js');

test('active society holds reduce available stock without mutating observed amounts',()=>{
  const readings=new Map([['ore',{quantity:30,reserved:12,minimum:10}],['bar',{quantity:4,reserved:5}]]);
  const stock=available({latest:1},readings,'bar',{protect:true});
  assert.equal(stock.get('ore'),8);
  assert.equal(stock.get('bar'),0);
  assert.equal(readings.get('ore').quantity,30);
});

function recipe(product,n,inputs={},extra={}){
  return {inputs:Object.entries(inputs),outputs:[[product,n,100]],machines:[],unresolved:[],
    manual:10,auto:20,...extra};
}
function catalog(...recipes){
  const keys=recipes.flatMap(r=>[...r.inputs,...r.outputs].map(x=>x[0]).concat(r.machines));
  return indexCrafting({items:Object.fromEntries(keys.map(k=>[k,{name:k}])),recipes,skills:{
    basic:{name:'Basics',max:30},finish:{name:'Finish',level:4,parent:'basic',max:20}
  }});
}

test('combine demand before rounding, sum sequential times and retain highest prerequisite',()=>{
  const c=catalog(recipe('goal',1,{a:1,b:1},{skill:'finish',level:0}),
    recipe('a',1,{shared:1},{skill:'basic',level:2}),
    recipe('b',1,{shared:1},{skill:'finish',level:7}),
    recipe('shared',3,{ore:4},{auto:null}),recipe('ore',3));
  const p=plan(c,'goal',2);
  assert.deepEqual(p.steps.map(s=>[s.key,s.runs]),[['ore',3],['shared',2],['a',2],['b',2],['goal',2]]);
  assert.equal(p.times.manual,110);
  assert.equal(p.times.auto,null);
  assert.equal(p.skills.get('basic'),4);
  assert.equal(p.skills.get('finish'),7);
  assert.equal(p.raw.get('ore'),8);
  assert.deepEqual(Object.fromEntries(p.surplus),{ore:1,shared:2});
});

test('shared coproduct recipe runs once per batch and ignores chance yields',()=>{
  const c=catalog(recipe('kit',1,{a:3,b:7}),recipe('a',1,{seed:2},{
    outputs:[['a',1,100],['b',2,100],['b',4,30],['c',1,100]]}));
  const p=plan(c,'kit',1);
  assert.equal(p.steps.length,2);
  assert.equal(p.raw.get('seed'),8);
  assert.deepEqual(Object.fromEntries(p.surplus),{a:1,b:1,c:4});
  assert.equal(p.steps[0].runs,4);
});

test('reuse equipment once, build dependencies first and switch compatible machines',()=>{
  const goal=recipe('kit',1,{part:1},{machines:['press','table']});
  const c=catalog(goal,recipe('part',1,{ore:2},{machines:['press']}),
    recipe('press',1,{ore:3},{machines:['table']}),recipe('table',1,{wood:1}));
  const p=plan(c,'kit',4,{buildAll:true});
  assert.equal(p.demand.get('press'),1);
  assert.deepEqual(p.steps.map(s=>s.key),['table','press','part','kit']);
  assert.equal(p.raw.get('ore'),11);
  assert.equal(p.raw.get('wood'),1);
  const q=plan(c,'kit',4,{stations:new Map([[goal,'table']]),build:new Map([['table',true]])});
  assert.equal(q.steps.at(-1).station,'table');
  assert.equal(q.equipment.get('press'),'available');
  assert.equal(q.raw.get('ore'),8);
});

test('self-hosting machine still has a build step, indirect bootstrap does not consume phantom inputs',()=>{
  const c=catalog(recipe('bench',1,{wood:1},{machines:['bench']}),
    recipe('wheel',1,{ore:2},{machines:['mill']}),recipe('mill',1,{wheel:2,stone:6}));
  const p=plan(c,'bench',3,{buildAll:true});
  assert.equal(p.equipment.get('bench'),'cycle');
  assert.equal(p.raw.get('wood'),3);
  const q=plan(c,'wheel',1,{buildAll:true});
  assert.equal(q.equipment.get('mill'),'cycle');
  assert.deepEqual([...q.raw],[['ore',2]]);
});

test('prefer a working alternative to a cycle, respect explicit routes and avoid loops',()=>{
  const c=catalog(recipe('a',1,{b:3}),recipe('a',1,{d:1}),recipe('b',1,{a:2}));
  assert.equal(plan(c,'a',1).raw.get('d'),1);
  const p=plan(c,'a',1,{recipes:new Map([['a',0]])});
  assert.equal(p.source.get('b'),'cycle');
  assert.deepEqual(p.blocked.get('b'),['a','b','a']);
  assert.equal(p.raw.get('b'),3);
});

test('missing, uncertain and invalid data cannot become guaranteed steps',()=>{
  const c=catalog(recipe('a',1,{b:3,c:1},{machines:['desk'],skill:'finish',level:80}),
    recipe('b',1,{}, {outputs:[['b',1,25]]}));
  const p=plan(c,'a',1,{buildAll:true});
  assert.equal(p.source.get('b'),'chance');
  assert.equal(p.source.get('c'),'missing');
  assert.equal(p.equipment.get('desk'),'missing');
  assert.equal(p.steps[0].known,false);
  assert.equal(p.skills.size,0);
  for(const n of [0,1.5,-1,1000001,NaN])assert.throws(()=>plan(c,'a',n),RangeError);
  assert.throws(()=>plan(catalog(recipe('a',1,{x:Number.MAX_SAFE_INTEGER})),'a',2),RangeError);
});

test('apply stock once across shared demand before rounding batches and prune supplied steps',()=>{
  const c=catalog(recipe('goal',2,{a:3,b:2},{machines:['desk']}),
    recipe('a',1,{shared:2}),recipe('b',1,{shared:1}),
    recipe('shared',3,{ore:4}),recipe('ore',2),recipe('desk',1,{wood:20}));
  const stock=new Map([['goal',2],['a',1],['shared',5],['ore',4],['desk',1]]);
  const p=plan(c,'goal',5,{stock,buildAll:true});
  assert.equal(p.demand.get('a'),6);
  assert.equal(p.demand.get('shared'),14);
  assert.equal(p.remaining.get('shared'),9);
  assert.equal(p.demand.get('ore'),12);
  assert.equal(p.raw.get('ore'),8);
  assert.equal(p.surplus.get('goal'),1);
  assert.equal(p.equipment.get('desk'),'stock');
  assert(!p.demand.has('wood'));
  assert.equal(p.used.get('shared'),5);
  assert.deepEqual(p.steps.map(s=>s.runs),[4,3,5,4,2]);
  assert.equal(stock.get('shared'),5);
  const covered=plan(c,'goal',2,{stock,buildAll:true});
  assert.deepEqual([...covered.used],[['goal',2]]);
  assert.equal(covered.steps.length+covered.raw.size+covered.equipment.size+covered.skills.size,0);
  assert.deepEqual(covered.times,{manual:0,auto:0});
});

test('skip unnecessary machines, raw materials, skills and coproduct work',()=>{
  const c=catalog(recipe('kit',1,{b:3,a:2,wood:4}),recipe('a',1,{seed:2},{
    outputs:[['a',1,100],['b',2,100]],machines:['desk'],skill:'finish',level:7}),
    recipe('desk',1,{wood:8}));
  const stock=new Map([['a',2],['b',3],['wood',1]]);
  const p=plan(c,'kit',1,{stock,buildAll:true});
  assert.deepEqual([...p.raw],[['wood',3]]);
  assert.deepEqual(p.steps.map(s=>s.key),['kit']);
  assert.equal(p.skills.size+p.equipment.size,0);
  stock.set('a',1);
  const q=plan(c,'kit',1,{stock,buildAll:true});
  assert.equal(q.steps.find(s=>s.key==='a').runs,1);
  assert.equal(q.raw.get('wood'),11);
  assert.equal(q.surplus.get('b'),2);
});

test('use only unique name matches, keep reported zero, reject stale counts until accepted',()=>{
  const c=catalog(recipe('Tea',1,{'Green Leaf':2,Water:1,herb:2,Herb:3}));
  const snapshot={latest:0,stale:true,items:[
    {resource:'tea',quantity:2,minimum:5},{resource:' Green   LEAF ',quantity:8,minimum:4},
    {resource:'Herb',quantity:50},{resource:'Water',quantity:0,minimum:0},{resource:'Other',quantity:1}
  ]};
  const {readings,skipped}=matchStock(c,snapshot);
  assert.deepEqual(skipped,['Herb','Other']);
  assert.equal(findItem(c,' GREEN leaf '),'Green Leaf');
  assert.equal(readings.get('Water').quantity,0);
  assert.equal(available(snapshot,readings,'Tea').size,0);
  const settings={allowStale:true,protect:true};
  const stock=available(snapshot,readings,'Tea',settings);
  assert.deepEqual([...stock],[['Tea',2],['Green Leaf',4],['Water',0]]);
  settings.limits=new Map([['Green Leaf',1]]);
  assert.equal(available(snapshot,readings,'Tea',settings).get('Green Leaf'),1);
  snapshot.items.push({resource:'GREEN LEAF',quantity:3});
  assert(!matchStock(c,snapshot).readings.has('Green Leaf'));
  assert.equal(available({...snapshot,latest:null},readings,'Tea',settings).size,0);
});

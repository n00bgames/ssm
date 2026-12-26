'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const {indexCrafting}=require('./crafting.js');
const {plan}=require('./progressions.js');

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

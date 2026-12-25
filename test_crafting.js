'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const {craftBatch,craftTime,skillPath,indexCrafting}=require('./crafting.js');

test('whole batches, coproducts and bonus rolls',()=>{
  const r={inputs:[['A',4]],outputs:[['B',6,100],['B',1,30],['C',2,100]]};
  assert.deepEqual(craftBatch(r,'B',13),{guaranteed:6,total:18,runs:3,
    inputs:[['A',12]],outputs:[['B',18,100],['B',3,30],['C',6,100]]});
  assert.equal(craftBatch(r,'C',4).runs,2);
  assert.equal(craftBatch({inputs:[],outputs:[['D',2,40]]},'D',40).total,0);
  assert.equal(craftTime(960,3),'48m');
  assert.equal(craftTime(3661,1),'1h 1m 1s');
  assert.equal(craftTime(0,1),'0 s listed');
  assert.equal(craftTime(null,1),'Unknown');
});
test('order the entire skill chain and retain level zero',()=>{
  const skills=new Map([['A',{}],['B',{parent:'A',level:3}],['C',{parent:'B',level:8}]]);
  assert.deepEqual(skillPath(skills,'C',0),[['A',3],['B',8],['C',0]]);
});
test('preserve separate recipes and station options, index repeated outputs only once',()=>{
  const r={inputs:[['A',1]],outputs:[['B',2,100],['B',1,30]],machines:['M','N'],skill:'S'};
  const db=indexCrafting({skills:{},items:{},recipes:[r,{...r,machines:['M']}]});
  assert.equal(db.made.get('B').size,2);
  assert.equal(db.used.get('A').size,2);
  assert.equal(db.machines.get('N').size,1);
  assert.equal(db.unlocks.get('S').size,2);
});

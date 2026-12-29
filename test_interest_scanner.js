'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const scanner=require('./interest-scanner.js');
const {indexCrafting}=require('./crafting.js');
const planner=require('./planner.js');

test('duplicate frames preserve distinct station counts and existing effects',()=>{
  const group={perks:{Fold:'Old effect'},contributors:['Cut Sheet'],variants:{'Cut Sheet':3}};
  const data=scanner.draft(group);
  const panel={perks:[{name:'Fold',effect:'New effect',description:'More folds.'}],
    activities:['Cut Sheet','Produce Sheet','Produce Sheet']};
  scanner.merge(data,panel);scanner.merge(data,panel);
  assert.equal(data.perks.length,1);
  assert.equal(data.perks[0].effect,'Old effect');
  assert.equal(data.perks[0].alternativeeffect,'New effect');
  assert.equal(data.perks[0].description,'More folds.');
  assert.deepEqual(data.activities,[{name:'Cut Sheet',count:3},{name:'Produce Sheet',count:2}]);
  assert.equal(group.perks.Fold,'Old effect');
});

test('new interest can share a category name and can also lack a skill',()=>{
  const c=indexCrafting({items:{},recipes:[],skills:{fold:{name:'Fold',category:'Paper',max:30,
    activities:['Cut Sheet'],checks:[{activity:'Cut Sheet',stats:['Dexterity']}] }},
    interestActivities:{Sports:['Skip']},interests:{
      Paper:{skills:[],perks:{},contributors:['Cut Sheet']},
      Sports:{skills:[],perks:{},contributors:['Skip']}
    }});
  const groups=planner.vocations(c);
  assert.equal(groups.length,2);
  assert.equal(groups[0].tasks[0].check.key,'fold');
  assert.equal(groups[1].tasks[0].label,'Skip');
  assert.equal(scanner.sources(c).get('skip').routes.size,1);
  assert.equal(planner.rank(c,groups,{stats:null,skills:[]}).ranked[1].score,null);
});
test('stationary panels do not trigger new captures',()=>{
  const a=new Uint8ClampedArray([50,70,80,255]);
  assert.equal(scanner.difference(a,a),0);
  assert(scanner.difference(null,a)>2);
  assert(scanner.difference(a,new Uint8ClampedArray([70,80,90,255]))>2);
});

'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const {indexCrafting}=require('./crafting.js');
const {read,vocations,rank,preset,pools}=require('./planner.js');

const c=indexCrafting({items:{},recipes:[],skills:{
  fold:{name:'Folding',category:'Paper',max:40,checks:[
    {stats:['Dexterity','Perception']},{stats:['Dexterity','Strength']},
    {stats:['Stamina','Intelligence']},{stats:['Perception','Intelligence']}
  ]},
  paint:{name:'Painting',category:'Art',max:20,checks:[{stats:['Creativity']}]},
  draw:{name:'Drawing',category:'Art',max:10},
  sing:{name:'Singing',category:'Music',max:5}
},interests:{Origami:{skills:['Folding'],perks:{Crisp:'Sharper folds'}}}});
const groups=vocations(c);
const scores=data=>rank(c,groups,read(c,data).plan).ranked;
test('presets fit both budgets and give full fit to their own tasks',()=>{
  for(const {name,checks} of groups){
    if(!checks.length)continue;
    const stats=preset(checks);
    for(const pool of Object.values(pools)){
      assert.equal(pool.reduce((sum,s)=>sum+stats[s],0),18);
      assert(pool.every(s=>stats[s]>=1&&stats[s]<=10));
    }
    assert.equal(scores({stats}).find(g=>g.name===name).score,100);
  }
  assert.equal(groups.find(g=>g.name==='Origami').checks.length,4);
});
test('only unambiguous recorded contributors count toward interest stat fit',()=>{
  const catalog=indexCrafting({items:{paper:{name:'Paper'}},skills:{
    fold:{name:'Folding',category:'Paper',max:40,checks:[{stats:['Strength'],activity:'Unlisted'},
      {stats:['Creativity'],recipe:0},{stats:['Memory'],activity:'Fold'},{stats:['Strength'],activity:'Fold'}]}
  },recipes:[{inputs:[],outputs:[['paper',1]],machines:[]}],
  interests:{Origami:{skills:['Folding'],perks:{},contributors:['Produce Paper','Fold','Missing']}}});
  const group=vocations(catalog).find(g=>g.name==='Origami');
  assert.equal(group.tasks.length,3);
  assert.equal(group.checks.length,1);
  assert.equal(group.checks[0].recipe,0);
  catalog.interests.get('Origami').variants={Fold:2};
  assert.equal(vocations(catalog).find(g=>g.name==='Origami').checks.length,3);
});
test('roster copies strip private details, preserve earned perks and round-trip',()=>{
  const profile={name:'Sample',notes:'secret',businesses:[{business:'Example'}],cultivator:'Private',
    skills:[{skill:'Painting',level:'5',progress:50}],perks:[{perk:'Bright',effect:'Glows'}]};
  const {plan}=read(c,{profile});
  assert.equal(plan.stats,null);
  assert.deepEqual(plan.perks,profile.perks);
  assert(!('businesses' in plan||'notes' in plan||'cultivator' in plan));
  assert.deepEqual(read(c,JSON.parse(JSON.stringify(plan))).plan,plan);
  plan.skills[0].level='9';
  assert.equal(profile.skills[0].level,'5');
  const [best]=scores(profile);
  assert.equal(best.name,'Art');
  assert(Math.abs(best.score-27.5)<1e-8);
});
test('no unsupported bonuses, targets have no effect, training counts independently',()=>{
  const stats=preset(groups.find(g=>g.name==='Art').checks);
  const data={stats,skills:{Painting:10}};
  assert.equal(scores(data)[0].score,80);
  assert.deepEqual(scores({...data,goal:'Paper',interests:['Origami'],perks:['Crisp']}),scores(data));
  assert.equal(scores({skills:{sing:4}})[0].name,'Music');
  assert(scores({skills:[]}).every(row=>row.score===null));
  assert.equal(scores({skills:{Drawing:7}})[0].specialties[0].key,'draw');
});
test('reject unsafe imports and flag unresolved names or levels',()=>{
  const stats=preset([]);
  for(const bad of [null,{}, {format:'other',skills:[]},{stats:{...stats,Memory:4}},
    {stats:{...stats,Strength:0}},{skills:{paint:[]}}, {skills:[{skill:'Painting',level:'1',progress:101}]},
    {skills:{paint:1,Painting:2}}, {skills:[],interests:['art','ART']},
    {skills:[],interests:['A','B','C','D']}, {perks:[{perk:''}]}, {skills:[],goal:'Missing'}]){
    assert.throws(()=>read(c,bad));
  }
  assert.deepEqual(read(c,{skills:{Unknown:4,Painting:90}}).skipped,['Unknown','Painting']);
  assert.deepEqual(read(c,{skills:[{skill:'Painting',skillKey:'obsolete',level:'3'}]}).skipped,['Painting']);
});

'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const {mergeScans}=require('./scan.js');

test('combine repeated skills and flag conflicting readings for review',()=>{
  const reading={skill:'Brewing',level:10};
  assert.deepEqual(mergeScans('skills',[reading,{skill:' brewing ',level:null},reading]),[reading]);
  assert.deepEqual(mergeScans('skills',[reading,{...reading,level:11},reading]),
    [{skill:'Brewing',level:null,conflict:true}]);
  assert.equal(reading.level,10);
});
test('merge a clipped block with its complete reading and preserve different weekdays',()=>{
  const block={day:'Tuesday',start:7,end:10,activity:'Study'};
  const other={...block,day:'Monday'};
  assert.deepEqual(mergeScans('schedules',[{...block,end:null},block,other]),[block,other]);
});
const {craftBatch,craftTime,skillPath,indexCrafting,skillLevels,matchRecipe,trainingRecipes}=require('./crafting.js');

test('item columns use unambiguous catalog icons without rewriting report labels',()=>{
  const {itemIconKey,itemColumn}=require('./crafting.js');
  const catalog=indexCrafting({items:{
    a:{name:'Iron Ore',icon:'ore.png'},b:{name:'IRON ORE',icon:'ore.png'},
    c:{name:'Chest',icon:'red.png'},d:{name:'Chest',icon:'blue.png'},e:{name:'Chest',icon:'red.png'},
    f:{name:'Clean Water (750ml)',icon:'water.png'},g:{name:'Bandage'}
  },skills:{},recipes:[]});
  const key=value=>itemIconKey(catalog.itemIcons,value);
  assert.equal(key('  iron  Ore '),'ore.png');
  for(const name of ['Clean Water (750mI)','Clean Water (750m1)','Clean Water (750 ml)'])
    assert.equal(key(name),'water.png');
  for(const value of ['Chest','Bandage','Iron','Clean Water (500ml)','',null,0])assert.equal(key(value),null);
  for(const column of ['Supply','Item','item','resource','Product'])assert.ok(itemColumn(column));
  for(const column of ['Type','Seller','resource_amount','Items crafted','category','recipient'])assert.ok(!itemColumn(column));
});

test('training follows explicit XP skills independently from prerequisites, treatments and books',()=>{
  const base={inputs:[],outputs:[['pot',1]],machines:[],skill:'clay',level:1};
  const early={...base,trains:['glaze','glaze']};
  const later={...base,outputs:[['pot',1],['dust',2]],machines:['kiln'],level:4,
    trains:['glaze','clay'],xpMultiplier:1.2};
  const c=indexCrafting({skills:{art:{name:'Art'},clay:{name:'Clay'},glaze:{name:'Glaze',parent:'art'}},
    items:{pot:{name:'Pot'},dust:{name:'Gold dust'},kiln:{name:'Hot kiln'},
      balm:{name:'Balm',treatmentSkill:'art'},manual:{name:'Manual',book:{skill:'art'}}},
    recipes:[later,early,base,{...early,xpMultiplier:0}]});
  assert.equal(c.unlocks.get('clay').size,4);
  assert.equal(c.unlocks.has('glaze'),false);
  assert.deepEqual(trainingRecipes(c,'art'),[]);
  assert.deepEqual([...c.remedies.get('art')],['balm']);
  assert.deepEqual([...c.books.get('art')],['manual']);
  assert.deepEqual(trainingRecipes(c,'clay'),[later]);
  assert.deepEqual(trainingRecipes(c,'glaze'),[early,later]);
  assert.deepEqual(trainingRecipes(c,'glaze','',true),[later,early]);
  assert.deepEqual(trainingRecipes(c,'glaze','Clay'),[early,later]);
  for(const query of ['dust',' KILN '])assert.deepEqual(trainingRecipes(c,'glaze',query),[later]);
  assert.deepEqual(trainingRecipes(c,'glaze','missing'),[]);
});

test('skills nest recursively in root and unlock order even when input is shuffled',()=>{
  const c=indexCrafting({skills:{
    Z:{name:'Craft',id:8},B:{name:'Kiln',id:5,parent:'A',level:1},
    E:{name:'Glaze',id:2,parent:'B',level:8},A:{name:'Art',id:4},
    D:{name:'Paint',id:1,parent:'A',level:3},C:{name:'Clay',id:3,parent:'A',level:1}
  },items:{},recipes:[]});
  assert.deepEqual(c.tree.ordered.map(n=>[n.key,n.depth]),[['A',0],['C',1],['B',1],['E',2],['D',1],['Z',0]]);
  assert.equal(c.tree.extra.size,0);
});
test('preserve leaves without recipe links and keep training-only skills in the main list',()=>{
  const c=indexCrafting({skills:{A:{name:'Art'},B:{name:'Clay',parent:'A',level:1},
    C:{name:'Glaze',parent:'A',level:2}},items:{},recipes:[{inputs:[],outputs:[],machines:[],trains:['C']}]});
  assert.deepEqual(c.tree.children.get('A'),['C','B']);
  assert.deepEqual([...c.tree.extra],['B']);
});
test('overlapping scans preserve 0%, fill gaps and flag conflicting progress',()=>{
  const a={skill:'Clay',level:3};
  assert.deepEqual(mergeScans('skills',[a,{...a,progress:0}]),[{...a,progress:0}]);
  assert.deepEqual(mergeScans('skills',[{...a,progress:3},{...a,progress:7}]),[{...a,progressConflict:true}]);
});

const catalog=indexCrafting({items:{},recipes:[],skills:{
  A:{name:'Garden Lore',max:30},B:{name:'Brewing',parent:'A',level:3,max:20},
  C:{name:'Blending',parent:'B',level:8,max:10},D:{name:'Other',max:10},E:{name:'Other',max:20}
}});
test('use stable keys and unambiguous legacy names, never guess invalid levels',()=>{
  const records=[{skill:'  GARDEN   lore ',level:'03'},{skill:'Old name',skillKey:'B',level:'0'},
    {skill:'Other',level:'6'},{skill:'Blending',skillKey:'retired',level:'7'}];
  assert.deepEqual([...skillLevels(catalog,records)],[['A',3],['B',0]]);
  for(const level of ['',null,'novice','1.5','-5','11','2e0']){
    assert.equal(skillLevels(catalog,[{skill:'Blending',level}]).size,0);
  }
  assert.equal(skillLevels(catalog,[{skill:'Brewing',level:'6'},{skill:'Brewing',level:'4'}]).get('B'),null);
});
test('compare each recipe step against every prerequisite, including zero-level unlocks',()=>{
  const people=[{name:'Ready',levels:new Map([['A',3],['B',9],['C',2]])},
    {name:'Learning',levels:new Map([['A',1],['C',2]])}];
  const gaps=[{key:'A',required:3,current:1},{key:'B',required:8,current:undefined}];
  assert.deepEqual(matchRecipe(catalog.skills,{skill:'C',level:2},people),
    {ready:['Ready'],learning:[{name:'Learning',gaps}]});
  assert.deepEqual(matchRecipe(catalog.skills,{skill:'B',level:0},people),
    {ready:['Ready'],learning:[{name:'Learning',gaps:[gaps[0]]}]});
  assert.deepEqual(matchRecipe(catalog.skills,{skill:'A',level:0},[{name:'New',levels:new Map()}]).ready,['New']);
  for(const recipe of [{},{skill:'C',level:null},{skill:'C',level:11},{skill:'gone',level:1}]){
    assert.equal(matchRecipe(catalog.skills,recipe,people),null);
  }
});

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

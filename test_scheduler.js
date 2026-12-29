// Run with node --test test_scheduler.js
const {test}=require('node:test');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const fs=require('node:fs');
const api=vm.createContext({TextEncoder});
vm.runInContext(fs.readFileSync(__dirname+'/scheduler.js','utf8'),api);
vm.runInContext(fs.readFileSync(__dirname+'/jobs.js','utf8'),api);
test('job clipboard preserves exact decimal tokens and repeated priorities without shift metadata',()=>{
  const item='{"activityTagId":21,"skillId":0,"interestId":0,"needId":0,"resourceId":7,"threshold":0.1234567890123456789}';
  const raw='{\n  "priorities": ['+item+','+item+']\n}';
  assert.equal(api.jobBlock(raw).json,raw);
  assert.equal(api.jobBlock(raw).priorities.length,2);
  assert.equal(api.jobBlock('['+item+']').json,'{"priorities":['+item+']}');
  assert.throws(()=>api.jobBlock(raw.slice(0,-1)));
  assert.throws(()=>api.jobBlock('{"priorities":[],"hours":8}'));
});
const p={activityTagId:30,skillId:30,interestId:0,needId:0,resourceId:25,threshold:0.20000000298023225};
const plain=o=>JSON.parse(JSON.stringify(o));

test('pasted, fenced, array and incomplete outer object keep duplicates and precision',()=>{
  const priorities=[p,{...p,resourceId:53,threshold:-1},p], data=JSON.stringify({priorities});
  for(const input of [data,data.slice(0,-1),JSON.stringify(priorities),'```json\n'+data+'\n```']){
    assert.deepEqual(plain(api.parseScheduleBlock(input)),priorities);
  }
});

test('reject truncated entries, missing IDs, oversized payloads and ambiguous data',()=>{
  for(const text of ['{','{"priorities":[]}','[{}]',JSON.stringify({priorities:[p],more:true}),
    JSON.stringify([{...p,interestId:1.1}]), JSON.stringify([{...p,threshold:'0.5'}]),
    JSON.stringify(Array(201).fill(p)),'x'.repeat(131073)]){
    assert.throws(()=>api.parseScheduleBlock(text));
  }
});

test('mapping changes apply independently, ignore wildcard IDs and skip deleted events',()=>{
  assert.deepEqual(plain(api.blockIds([p,p,{...p,resourceId:53}]).map(r=>r.key)),
    ['activityTagId:30','skillId:30','resourceId:25','resourceId:53']);
  const entries=[{priorities:[p,p]}], names={'resourceId:25':'Root','activityTagId:30':'Plant'};
  const edits={'skillId:30':'Botany','resourceId:25':'Root','resourceId:53':'Herb','interestId:0':'Test'};
  assert.equal(api.priorityText(p,{...names,...edits}),'Plant / Skill · Botany / Resource · Root');
  assert.equal(api.priorityName('interestId',0,edits),'Anything');
  assert.deepEqual(plain(api.scheduleChanges(entries,names,edits)),[{kind:'skillId',id:30,name:'Botany',previous:''}]);
  assert.equal(api.scheduleChanges([],names,edits).length,0);
});

test('daily and weekday events span whole hours, allow midnight endpoints and share lanes',()=>{
  const entries=[{day:'Daily',start:'00:00',end:'01:00'},{day:'Sunday',start:'1',end:'4'},
    {day:'Monday',start:'23:00',end:'24:00'},{day:'Sunday',start:'03:00',end:'05:00'},
    {day:'Daily',start:'morning',end:''}];
  const hours=d=>plain(api.layoutDay(entries,d).map(e=>[e.start,e.end,e.width]));
  assert.deepEqual(hours('Sunday'),[[0,1,1],[1,4,2],[3,5,2]]);
  assert.deepEqual(hours('Monday'),[[0,1,1],[23,24,1]]);
  assert.deepEqual(hours('Tuesday'),[[0,1,1]]);
});

test('single event repeats only on selected weekdays and can switch to every tau and back',()=>{
  const b={day:'Wednesday',start:'4',end:'9'};
  const toggle=day=>{b.day=api.toggleRepeat(b.day,day)};
  toggle('Friday');toggle('Monday');
  assert.equal(b.day,'Monday, Wednesday, Friday');
  assert.equal(api.repeatLabel(b.day),'Mon, Wed, Fri');
  assert.equal(api.layoutDay([b],'Wednesday')[0].block,b);
  assert.equal(api.layoutDay([b],'Tuesday').length,0);
  b.end='11';
  assert.equal(api.layoutDay([b],'Friday')[0].end,11);
  toggle('Monday');toggle('Wednesday');toggle('Friday');
  assert.equal(b.day,'Friday');
  toggle('Daily');
  assert.equal(api.layoutDay([b],'Sunday').length,1);
  toggle('Tuesday');
  assert.equal(b.day,'Tuesday');
  assert.deepEqual(plain(api.repeatDays('Weekend after lunch')),[]);
  assert.equal(api.repeatDays('Every tau').length,7);
});

test('zero secondary IDs show a single wildcard without guessing the field',()=>{
  const blank={...p,skillId:0,resourceId:0,threshold:-1};
  const names={'activityTagId:30':'Seek Treatment','needId:10':'Example'};
  assert.equal(api.priorityText(blank,names),'Seek Treatment / Anything');
  assert.equal(api.priorityText({...blank,activityTagId:0},names),'Anything');
  assert.equal(api.priorityText({...blank,needId:10},names),'Seek Treatment / Need · Example');
  const data={priorities:[blank,{...blank,activityTagId:52}]};
  const escaped=JSON.stringify(data,null,2).split('\n').join('\\\n&#x20;');
  assert.deepEqual(plain(api.parseScheduleBlock(escaped)),data.priorities);
});

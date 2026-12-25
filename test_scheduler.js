// Run with node --test test_scheduler.js
const {test}=require('node:test');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const fs=require('node:fs');
const api=vm.createContext({TextEncoder});
vm.runInContext(fs.readFileSync(__dirname+'/scheduler.js','utf8'),api);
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

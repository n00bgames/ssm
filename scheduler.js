'use strict';

const schedulerFields={
  activityTagId:'Activity', skillId:'Skill', interestId:'Interest', needId:'Need', resourceId:'Resource'
};
const scheduleWeek=['Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday'];

function parseScheduleBlock(source){
  if(new TextEncoder().encode(source).length>128*1024)throw Error('Use a block up to 128 KiB.');
  let text=source.trim().replace(/^```(?:json)?\s*/i,'').replace(/\s*```$/,'').trim();
  // Markdown copies sometimes add hard line breaks and escaped indentation.
  text=text.replace(/\\[ \t]*\r?\n/g,'\n').replace(/^(?:[ \t]|&#x20;)+/gim,'');
  // A selection copied from the scheduler may stop at the closing array bracket.
  if(text.startsWith('{')&&text.endsWith(']'))text+='}';
  let block;
  try{block=JSON.parse(text)}
  catch{throw Error('Paste a JSON block with a priorities list. Check the brackets and commas.')}
  const list=Array.isArray(block)?block:block?.priorities;
  if(!Array.isArray(list)||list.length<1||list.length>200)
    throw Error('Use a schedule block with 1 to 200 priorities.');
  if(!Array.isArray(block)&&Object.keys(block).length!==1)
    throw Error('Only the priorities list is supported. Copy one block at a time.');
  const keys=Object.keys(schedulerFields);
  for(const [i,p] of list.entries()){
    if(!p||Object.keys(p).length!==6||!keys.every(k=>Number.isSafeInteger(p[k]))||!Number.isFinite(p.threshold))
      throw Error('Priority '+(i+1)+' needs five integer IDs and a numeric threshold.');
  }
  return list;
}

function priorityName(kind,id,names){
  if(id===0)return 'Anything';
  return names[kind+':'+id]||'#'+id;
}

function priorityText(p,names){
  const parts=[priorityName('activityTagId',p.activityTagId,names)];
  for(const [key,label] of Object.entries(schedulerFields)){
    if(key!=='activityTagId'&&p[key])parts.push(label+' · '+priorityName(key,p[key],names));
  }
  if(parts.length===1&&p.activityTagId)parts.push('Anything');
  return parts.join(' / ');
}

function scheduleChanges(schedules,original,edited){
  const changes=new Map();
  for(const block of schedules)for(const priority of block.priorities||[]){
    for(const kind of Object.keys(schedulerFields)){
      const id=priority[kind], key=kind+':'+id, previous=original[key]||'';
      if(!id||!Object.hasOwn(edited,key))continue;
      const name=edited[key].trim();
      if(name!==previous)changes.set(key,{kind,id,name,previous});
    }
  }
  return [...changes.values()];
}

function blockIds(priorities){
  const ids=[];
  for(const [kind,label] of Object.entries(schedulerFields)){
    const seen=new Set();
    for(const p of priorities){
      const id=p[kind];
      if(id&&!seen.has(id)){
        ids.push({kind,label,id,key:kind+':'+id});
        seen.add(id);
      }
    }
  }
  return ids;
}

const hourText=h=>String(h).padStart(2,'0')+':00';
function scheduleSpan(item){
  const read=t=>/^\d{1,2}(:00)?$/.test(t)?Number(t.split(':')[0]):NaN;
  const start=read(item.start),end=read(item.end);
  return start>=0&&end<=24&&start<end?{start,end}:null;
}

// Keep the existing profile's day field. A comma-separated list describes a
// single event, so its priorities never drift apart across repeated weekdays.
function repeatDays(value){
  if(value==='Daily'||value==='Every tau')return [...scheduleWeek];
  const days=value.split(',').map(s=>s.trim());
  if(!days.every(d=>scheduleWeek.includes(d)))return [];
  return scheduleWeek.filter(d=>days.includes(d));
}

function repeatValue(days){
  const ordered=scheduleWeek.filter(d=>days.includes(d));
  return ordered.length===7?'Daily':ordered.join(', ');
}

function toggleRepeat(value,day){
  const days=repeatDays(value);
  if(day==='Daily')return 'Daily';
  if(days.length===7)return day;
  if(!days.includes(day))return repeatValue([...days,day]);
  return days.length===1?day:repeatValue(days.filter(d=>d!==day));
}

function repeatLabel(value){
  const days=repeatDays(value);
  if(days.length===7)return 'Every tau';
  return days.length>1?days.map(d=>d.slice(0,3)).join(', '):value;
}

function layoutDay(blocks,day){
  const slots=Array.from({length:24},()=>[]);
  const events=[];
  for(const block of blocks){
    if(!repeatDays(block.day).includes(day))continue;
    const span=scheduleSpan(block);
    if(!span)continue;
    const {start,end}=span;
    const hours=slots.slice(start,end);
    let lane=0;
    while(hours.some(slot=>slot[lane]))lane++;
    for(const slot of hours)slot[lane]=true;
    events.push({block,start,end,lane});
  }
  for(const e of events)e.width=Math.max(...slots.slice(e.start,e.end).map(slot=>slot.length));
  // Give overlapping events a common width across the entire connected group.
  events.sort((a,b)=>a.start-b.start);
  for(let i=0;i<events.length;){
    let j=i, end=events[i].end, width=1;
    while(j<events.length&&events[j].start<end){
      end=Math.max(end,events[j].end);
      width=Math.max(width,events[j++].width);
    }
    while(i<j)events[i++].width=width;
  }
  return events;
}

function scheduleWeekView(blocks,names,edit){
  const view=el('div',undefined,'weeklyView'), scroll=el('div',undefined,'weekScroll');
  const grid=el('div',undefined,'weekGrid'), times=el('div',undefined,'weekHours');
  const caption=el('small',edit?'Select a block to view or edit its priorities. Repeated blocks share one event.':
    'Open Event details and priorities below the calendar to explore this example week.');
  scroll.setAttribute('role','region');
  scroll.setAttribute('aria-label','Weekly schedule');
  scroll.tabIndex=0;
  grid.append(el('strong','Time','weekHead'));
  for(const day of scheduleWeek)grid.append(el('strong',day,'weekHead'));
  for(let h=0;h<24;h++)times.append(el('span',hourText(h)));
  grid.append(times);
  for(const day of scheduleWeek){
    const column=el('div',undefined,'weekColumn');
    for(const {block,start,end,lane,width} of layoutDay(blocks,day)){
      const tile=edit?button('',()=>edit({day,index:blocks.indexOf(block)}),'eventTile'):
        el('div',undefined,'eventTile');
      tile.dataset.color=block.color||'violet';
      tile.style.top='calc('+start+' * var(--hour) + 2px)';
      tile.style.height='calc('+(end-start)+' * var(--hour) - 4px)';
      tile.style.left='calc('+100*lane/width+'% + 2px)';
      tile.style.width='calc('+100/width+'% - 4px)';
      const range=hourText(start)+' – '+hourText(end);
      const label=[day,range,block.activity,block.location].filter(Boolean).join(' · ');
      tile.setAttribute('aria-label',label);
      tile.title=label;
      tile.append(el('strong',block.activity));
      if(end-start>=2)tile.append(el('small',range));
      if(end-start>=3&&block.location)tile.append(el('small',block.location));
      column.append(tile);
    }
    grid.append(column);
  }
  scroll.append(grid);
  view.append(caption,scroll);
  const summary=el('details',undefined,'eventList');
  summary.append(el('summary','Event details and priorities'));
  for(const item of blocks){
    summary.append(el('strong',[item.activity,repeatLabel(item.day),item.start,item.end,item.location]
      .filter(Boolean).join(' · ')));
    if(item.priorities){
      const list=el('ol');
      for(const p of item.priorities)list.append(el('li',priorityText(p,names)));
      summary.append(list);
    }
  }
  if(blocks.some(b=>!scheduleSpan(b)||!repeatDays(b.day).length)){
    view.append(note('Some entries have no matching weekday or hour. See event details below.'));
    summary.open=true;
  }
  view.append(summary);
  return view;
}

function scheduleEditor(entries,original,selected){
  const blocks=structuredClone(entries), edited={};
  const names={...original};
  let day=selected?.day||'Monday', active=blocks[selected?.index]||null, pending=null;
  const box=el('section',undefined,'scheduler'), days=el('div',undefined,'weekDays');
  const grid=el('div',undefined,'scheduleGrid'), calendar=el('div',undefined,'dayView');
  const viewport=el('div',undefined,'dayScroll'), track=el('div',undefined,'dayTrack');
  const aside=el('div',undefined,'eventPane'), other=el('div',undefined,'otherBlocks');
  const dayTitle=el('h3'), hint=el('small');
  hint.role='status';
  const choices=['violet','amber','green','blue','rose'];
  const emptyDay=()=>!blocks.some(b=>repeatDays(b.day).includes(day)&&scheduleSpan(b));
  const main=el('div',undefined,'scheduleHeading');
  main.append(el('h3','Schedules'),button('Scan schedule',()=>{
    if(!canLeave())return;
    scanDialog('schedules',blocks,selected=>{
      const additions=[];
      for(const b of selected){
        const duplicate=[...blocks,...additions].some(other=>other.activity===b.activity&&
          repeatDays(other.day).includes(b.day)&&other.start===b.start&&other.end===b.end);
        if(!duplicate)additions.push(b);
      }
      if(!additions.length)throw Error('These events are already scheduled.');
      if(blocks.length+additions.length>200)throw Error('Limit of 200 events per Seedling.');
      blocks.push(...additions);
      select(additions[0]);
      viewport.scrollTop=Math.max(0,scheduleSpan(active).start-1)*track.firstElementChild.offsetHeight;
    });
  }),el('small','Repeating week · 24 hours'));
  box.append(main,days,grid,other);
  grid.append(calendar,aside);
  viewport.append(track);
  calendar.append(row(dayTitle,button('+ Add event',()=>createAt())),viewport,hint);

  function selectDay(next){
    if(!canLeave())return;
    day=next;active=null;
    draw();inspect();
    viewport.scrollTop=0;
  }
  function canLeave(){
    if(!pending?.value.trim())return true;
    pending.focus();
    hint.textContent='Import or clear the pasted priorities first.';
    return false;
  }
  function select(block){
    if(!canLeave())return;
    active=block;
    const repeats=repeatDays(block.day);
    if(repeats.length&&!repeats.includes(day))day=repeats[0];
    draw();inspect();
    if(matchMedia('(max-width: 760px)').matches)aside.scrollIntoView({block:'start'});
  }
  function createAt(hour){
    if(!canLeave())return;
    if(blocks.length>=200){hint.textContent='Limit of 200 events per Seedling.';return}
    if(hour==null){
      const scheduled=layoutDay(blocks,day);
      hour=Array.from({length:24},(_,i)=>i).find(h=>!scheduled.some(e=>e.start<=h&&h<e.end))??0;
    }
    const block={activity:'New event',day,start:hourText(hour),end:hourText(hour+1),color:'violet'};
    blocks.push(block);select(block);
    const title=aside.querySelector('input');
    title.focus({preventScroll:true});title.select();
  }
  function draw(){
    days.replaceChildren();
    for(const d of scheduleWeek){
      const tab=button(d.slice(0,3),()=>selectDay(d));
      tab.setAttribute('aria-label',d);
      tab.setAttribute('aria-pressed',String(d===day));
      days.append(tab);
    }
    dayTitle.textContent=day;
    hint.textContent=emptyDay()?'Select an hour to plan your first event.':'Select a block to edit it or an empty hour to add one.';
    const top=viewport.scrollTop;
    track.replaceChildren();
    for(let h=0;h<24;h++){
      const slot=button(hourText(h),()=>createAt(h),'hourSlot');
      slot.setAttribute('aria-label','Add event at '+hourText(h));
      track.append(slot);
    }
    for(const {block,start,end,lane,width} of layoutDay(blocks,day)){
      const tile=button('',()=>select(block),'eventTile');
      tile.dataset.color=block.color||'violet';
      tile.setAttribute('aria-pressed',String(active===block));
      tile.style.top='calc('+start+' * var(--hour) + 3px)';
      tile.style.height='calc('+(end-start)+' * var(--hour) - 6px)';
      tile.style.left='calc(var(--gutter) + (100% - var(--gutter)) * '+lane/width+' + 2px)';
      tile.style.width='calc((100% - var(--gutter)) / '+width+' - 5px)';
      const caption=block.activity||'Untitled event';
      const sub=[repeatDays(block.day).length>1?repeatLabel(block.day):'',block.location,block.priorities?.length?
        block.priorities.length+(block.priorities.length===1?' priority':' priorities'):''].filter(Boolean).join(' · ');
      tile.title=[caption,hourText(start)+' – '+hourText(end),sub].filter(Boolean).join(' · ');
      tile.setAttribute('aria-label',tile.title);
      tile.append(el('strong',caption));
      if(end-start>1&&sub)tile.append(el('small',sub));
      track.append(tile);
    }
    viewport.scrollTop=top;
    other.replaceChildren();
    const legacy=blocks.filter(b=>!scheduleSpan(b)||!repeatDays(b.day).length);
    if(legacy.length){
      other.append(el('h3','Other schedules'),note('Select a day and whole hours to place these entries on the timeline.'));
      for(const b of legacy)other.append(button([b.activity,b.day,b.start,b.end].filter(Boolean).join(' · '),()=>select(b)));
    }
  }

  function inspect(){
    pending=null;
    aside.replaceChildren();aside.scrollTop=0;
    if(!active){
      aside.append(el('h3','Plan an event'),note('Select an hour on the timeline. Set the end hour for a longer block, then add priorities or paste a scheduler block.'),
        button('Import block',()=>importBox(null),'primary'),
        note('Imported priorities keep their order. Choose the event name, day and hours here.'));
      return;
    }
    const b=active;
    const title=el('input'),dayPick=el('div',undefined,'repeatDays'),start=el('select'),end=el('select');
    const duration=el('small'), location=el('input'), guests=el('input'),colors=el('div',undefined,'blockColors');
    const controls=el('div',undefined,'timeFields');
    function textField(input,key,placeholder){
      input.value=b[key]||'';input.maxLength=256;input.placeholder=placeholder;
      input.oninput=()=>{b[key]=input.value;draw()};
    }
    textField(title,'activity','Event name');
    textField(location,'location','Anywhere');
    textField(guests,'invitees','Names or groups · notes only');
    const repeatStatus=el('small');
    repeatStatus.role='status';
    dayPick.setAttribute('role','group');
    dayPick.setAttribute('aria-label','Repeat event');
    const picks=[...scheduleWeek,'Daily'];
    function syncDays(){
      const selected=repeatDays(b.day);
      for(const [i,pick] of [...dayPick.children].entries()){
        const pressed=selected.length===7?picks[i]==='Daily':selected.includes(picks[i]);
        pick.setAttribute('aria-pressed',String(pressed));
      }
      repeatStatus.textContent='Repeat · '+(repeatLabel(b.day)||'Choose days');
    }
    for(const d of picks){
      const pick=button(d==='Daily'?'Every tau':d.slice(0,3),()=>{
        b.day=toggleRepeat(b.day,d);
        const repeats=repeatDays(b.day);
        if(!repeats.includes(day))day=repeats[0];
        syncDays();draw();
      });
      pick.setAttribute('aria-label',d==='Daily'?'Every tau':'Repeat on '+d);
      dayPick.append(pick);
    }
    syncDays();
    function hours(select,value,first,last){
      select.replaceChildren();
      const match=/^\d{1,2}(:00)?$/.test(value)?Number(value.split(':')[0]):NaN;
      if(!(match>=first&&match<=last))option(select,value,value||'Choose');
      for(let h=first;h<=last;h++)option(select,hourText(h),hourText(h));
      select.value=match>=first&&match<=last?hourText(match):value;
    }
    function showDuration(){
      const span=scheduleSpan(b);
      duration.textContent=span?(span.end-span.start)+(span.end-span.start===1?' hour':' hours'):'Choose whole hours';
    }
    hours(start,b.start,0,23);
    hours(end,b.end,scheduleSpan(b)?.start+1||1,24);
    start.onchange=()=>{
      const old=scheduleSpan(b), next=parseInt(start.value,10);
      b.start=start.value;
      b.end=hourText(Math.min(24,next+(old?old.end-old.start:1)));
      hours(end,b.end,next+1,24);
      showDuration();draw();
      const hour=track.firstElementChild.offsetHeight;
      if(next*hour<viewport.scrollTop||(next+1)*hour>viewport.scrollTop+viewport.clientHeight)
        viewport.scrollTop=Math.max(0,next-1)*hour;
    };
    end.onchange=()=>{b.end=end.value;showDuration();draw()};
    showDuration();
    for(const color of choices){
      const pick=button('',()=>{
        b.color=color;
        for(const child of colors.children)child.setAttribute('aria-pressed',String(child===pick));
        draw();
      });
      pick.dataset.color=color;
      pick.setAttribute('aria-label',labelFor(color));
      pick.setAttribute('aria-pressed',String(color===(b.color||'violet')));
      colors.append(pick);
    }
    controls.append(labeled('Start',start),labeled('End',end));
    const remove=button('Remove event',()=>{
      if(!confirm('Remove this event and its priorities from all its scheduled days?'))return;
      blocks.splice(blocks.indexOf(b),1);active=null;draw();inspect();
    },'bad');
    const extras=el('div',undefined,'eventExtras');
    extras.append(labeled('Location',location),labeled('Invitees',guests));
    aside.append(row(el('h3','Edit event'),remove),labeled('Event name',title),repeatStatus,dayPick,
      controls,row(duration,colors),extras);
    priorityEditor(b);
  }

  function importBox(target){
    const input=el('textarea'), file=el('input'), status=el('small');
    pending=input;
    input.placeholder='{"priorities": […]}';
    input.spellcheck=false;input.rows=5;
    file.type='file';file.accept='.json,application/json';
    status.role='alert';status.className='bad';
    file.onchange=async()=>{
      const source=file.files[0];
      if(!source)return;
      try{
        if(source.size>128*1024)throw Error('Choose a block up to 128 KiB.');
        input.value=await source.text();
        status.textContent='';
      }catch(e){status.textContent=e.message}
    };
    function load(){
      try{
        const priorities=parseScheduleBlock(input.value);
        if(target?.priorities?.length&&!confirm('Replace the priorities in this event?'))return;
        if(!target&&blocks.length>=200)throw Error('Limit of 200 events per Seedling.');
        pending=null;
        if(!target)createAt();
        active.priorities=priorities;
        draw();inspect();
      }catch(e){status.textContent=e.message}
    }
    aside.replaceChildren(el('h3',target?'Import priorities':'Import block'),
      importGuide('SEED Scheduler → Event → Priorities → Copy',
        'Paste one priority list or choose its JSON file. '+(target?'Import priorities replaces this event’s list.':'Import priorities creates a one-hour event on '+day+'. Set the name, days and hours before saving.'),
        '1–200 priorities · Up to 128 KiB. ID 0 means Anything. Names assigned to IDs are shared when you save.'),
      labeled('Scheduler JSON',input),labeled('Or choose a JSON file',file),status,
      row(button('Import priorities',load,'primary'),button('Back',inspect)));
    aside.scrollTop=0;input.focus();
  }

  function nameIds(b){
    const done=button('Back to event',inspect,'primary');
    aside.replaceChildren(row(el('h3','Name IDs'),done),
      note('Each name applies to this ID across all schedules when you save. Leave unknown IDs blank. Clearing an existing name removes it for everyone.'));
    for(const {label,id,key} of blockIds(b.priorities)){
      const input=el('input');
      input.maxLength=100;
      input.placeholder='Unknown '+label.toLowerCase();
      input.value=edited[key]??names[key]??'';
      input.oninput=()=>{edited[key]=input.value;names[key]=input.value.trim()};
      aside.append(labeled(label+' · '+id,input));
    }
    aside.append(button('Done naming',inspect));
    aside.scrollTop=0;
  }

  function priorityEditor(b){
    const list=el('div'), status=el('small'), count=el('h3');
    status.role='status';
    const copy=button('Copy',async()=>{
      const json=JSON.stringify({priorities:b.priorities},null,2);
      try{await navigator.clipboard.writeText(json);status.textContent='Priorities copied.'}
      catch{
        const raw=el('textarea');raw.readOnly=true;raw.value=json;
        status.replaceChildren(labeled('Copy priorities manually',raw));raw.select();
      }
    });
    const add=button('+ Add priority',()=>{
      const p={activityTagId:0,skillId:0,interestId:0,needId:0,resourceId:0,threshold:-1};
      (b.priorities??=[]).push(p);
      render(p);list.lastElementChild.scrollIntoView({block:'nearest'});draw();
    });
    const learn=button('Name IDs',()=>nameIds(b));
    aside.append(row(count,button('Import',()=>importBox(b)),learn,copy),
      note('Names are shared with all users when you save. ID 0 means Anything. Event details stay private.'),status,list,add);
    function refreshTitles(){
      for(const [i,p] of (b.priorities||[]).entries()){
        const title=list.children[i].querySelector('summary');
        const threshold=p.threshold===-1?'':p.threshold>=0&&p.threshold<=1?' · '+fmt(p.threshold*100)+'%':' · '+p.threshold;
        title.textContent=(i+1)+'. '+priorityText(p,names)+threshold;
      }
    }
    function render(open){
      list.replaceChildren();
      const items=b.priorities||[];
      count.textContent='Priorities · '+items.length;
      copy.disabled=!items.length;
      learn.disabled=!blockIds(items).length;
      add.disabled=items.length>=200;
      for(const [i,p] of items.entries()){
        const card=el('details',undefined,'priority');
        card.append(el('summary'));
        list.append(card);
        // Populate the dictionary selectors only when a priority is expanded.
        card.ontoggle=()=>{
          if(!card.open||card.children.length>1)return;
          buildControls(card,p,i,items);
        };
        card.open=p===open;
      }
      refreshTitles();
    }
    function buildControls(card,p,i,items){
      const move=delta=>{
        items.splice(i,1);items.splice(i+delta,0,p);render(p);
      };
      const up=button('↑',()=>move(-1)), down=button('↓',()=>move(1));
      up.setAttribute('aria-label','Move priority up');down.setAttribute('aria-label','Move priority down');
      up.disabled=i===0;down.disabled=i===items.length-1;
      card.append(row(up,down,button('Remove priority',()=>{
        items.splice(i,1);
        if(!items.length)delete b.priorities;
        render();draw();
      },'bad')));
      const secondary=el('fieldset',undefined,'secondaryChoices');
      secondary.append(el('legend','Secondary choice'),el('small','Leave all four on Anything for no specific target.'));
      for(const [kind,label] of Object.entries(schedulerFields)){
        const select=el('select'), line=el('div',undefined,'idLine');
        option(select,0,'Anything');
        const ids=Object.keys(names).filter(key=>key.startsWith(kind+':')).map(key=>Number(key.split(':')[1]));
        if(p[kind]&&!ids.includes(p[kind]))ids.push(p[kind]);
        ids.sort((a,b)=>priorityName(kind,a,names).localeCompare(priorityName(kind,b,names)));
        for(const id of ids)option(select,id,priorityName(kind,id,names));
        option(select,'other','Enter ID…');
        select.value=p[kind];
        select.onchange=()=>{
          if(select.value==='other'){
            const value=prompt('Enter a numeric '+label.toLowerCase()+' ID');
            select.value=p[kind];
            if(value===null)return;
            if(!/^-?\d+$/.test(value.trim())||!Number.isSafeInteger(Number(value))){
              status.textContent='Enter a whole number for the ID.';return;
            }
            p[kind]=Number(value);
          }else p[kind]=Number(select.value);
          render(p);
        };
        line.append(labeled(label,select));
        if(p[kind]){
          const key=kind+':'+p[kind], field=el('input');
          field.maxLength=100;field.placeholder='Name this '+label.toLowerCase();
          field.value=edited[key]??names[key]??'';
          field.dataset.gameKey=key;
          field.oninput=()=>{
            edited[key]=field.value;
            names[key]=field.value.trim();
            for(const peer of list.querySelectorAll('input[data-game-key]')){
              if(peer!==field&&peer.dataset.gameKey===key)peer.value=field.value;
            }
            refreshTitles();
          };
          field.onchange=()=>{
            for(const peer of list.querySelectorAll('select[data-kind="'+kind+'"]')){
              for(const opt of peer.options)if(opt.value===String(p[kind]))opt.textContent=priorityName(kind,p[kind],names);
            }
          };
          line.append(labeled('Name · '+p[kind],field));
        }
        select.dataset.kind=kind;
        (kind==='activityTagId'?card:secondary).append(line);
      }
      card.append(secondary);
      const threshold=el('input'), amount=el('small');
      threshold.type='range';threshold.min=-1;threshold.max=100;threshold.step=1;
      threshold.value=p.threshold===-1?-1:Math.round(p.threshold*100);
      function show(){
        amount.textContent=p.threshold===-1?'Default (−1)':p.threshold>=0&&p.threshold<=1?fmt(p.threshold*100)+'%':String(p.threshold);
        amount.title=String(p.threshold);
      }
      show();
      threshold.oninput=()=>{p.threshold=threshold.valueAsNumber<0?-1:threshold.valueAsNumber/100;show();refreshTitles()};
      card.append(row(labeled('Threshold',threshold),amount));
    }
    render();
  }
  draw();inspect();
  if(active)requestAnimationFrame(()=>{
    const span=scheduleSpan(active);
    if(span)viewport.scrollTop=Math.max(0,span.start-1)*track.firstElementChild.offsetHeight;
  });
  return {box,collect(){
    if(!canLeave())throw Error('Import or clear the scheduler JSON before saving.');
    const blank=blocks.find(b=>!b.activity.trim());
    if(blank){select(blank);throw Error('Name the event before saving.')}
    const changes=scheduleChanges(blocks,original,edited);
    return {blocks,changes};
  }};
}

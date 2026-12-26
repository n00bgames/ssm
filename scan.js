'use strict';

// Combine overlapping screenshots before opening the review step. A conflict
// needs an explicit choice, even if one screenshot contains a higher level.
function mergeScans(kind,items){
  const seen=new Map();
  for(const item of items){
    const key=kind==='skills'?item.skill.trim().toLowerCase():
      JSON.stringify([item.day,item.start,item.activity.trim().toLowerCase()]);
    if(!seen.has(key))seen.set(key,{...item});
    const row=seen.get(key), field=kind==='skills'?'level':'end';
    if(item[field]==null||row.conflict)continue;
    if(row[field]!=null&&row[field]!==item[field]){
      row.conflict=true;
      row[field]=null;
      delete row.progress;
    }else{
      row[field]=item[field];
      if(item.progress!=null&&!row.progressConflict){
        if(row.progress!=null&&row.progress!==item.progress){
          row.progressConflict=true;
          delete row.progress;
        }else row.progress=item.progress;
      }
    }
  }
  return [...seen.values()];
}

if(typeof module!=='undefined')module.exports={mergeScans};

function scanDialog(kind,existing,apply,catalog){
  const skills=kind==='skills', dialog=el('dialog',undefined,'scanDialog');
  const input=imageInput(), status=el('p',undefined,'muted'), error=el('p',undefined,'bad');
  const results=el('div'), detected=[], checks=[], controller=new AbortController();
  input.multiple=true;
  status.role='status';error.role='alert';
  const title=el('h2',skills?'Scan skills':'Scan schedule');
  title.id='scanTitle';dialog.setAttribute('aria-labelledby',title.id);
  const submit=button('Apply to draft',()=>{
    try{
      const selected=checks.filter(c=>c.check.checked).map(c=>c.read());
      if(!selected.length)throw Error('Choose at least one row.');
      apply(selected);
      dialog.close();
    }catch(e){error.textContent=e.message}
  },'primary');
  submit.hidden=true;
  const [paste,pasteHint]=pasteControl(input,dialog);
  dialog.append(title,importGuide(skills?'SEED → Seedling → Skills':'SEED → Seedling → Scheduler',
    skills?'Expand the categories. Include the skill names, white level badges and percentages in each screenshot. Check the levels before applying. Locked skills are skipped.':
    'Capture one day at a time. Include the weekday, hour labels and block edges. Check times and shortened names, then add repeats, locations and priorities in the editor.',
    'Choose up to 20 screenshots or paste one at a time. PNG, JPEG or WebP · 8 MiB and 12 MP per image. SSM discards the images. Apply to draft, then save your changes.'),
    row(labeled('Screenshots',input),paste),pasteHint,status,results);
  const bar=row(submit,button('Cancel',()=>dialog.close()),error);
  bar.classList.add('saveBar');dialog.append(bar);
  document.body.append(dialog);
  dialog.onclose=()=>{controller.abort();dialog.remove()};
  $('editor').addEventListener('close',()=>dialog.close(),{once:true,signal:controller.signal});
  dialog.showModal();
  let busy=false;
  input.onchange=async()=>{
    if(busy)return;
    const files=[...input.files];input.value='';
    if(!files.length)return;
    if(files.length>20){error.textContent='Choose up to 20 screenshots at once.';return}
    if(checks.length&&!confirm('Combine screenshots and rebuild the preview? Unsaved corrections here will reset.'))return;
    busy=input.disabled=paste.disabled=submit.disabled=true;
    error.textContent='';
    const errors=[];
    try{
      for(const [index,file] of files.entries()){
        if(controller.signal.aborted)return;
        status.textContent='Scanning '+(index+1)+' of '+files.length+'…';
        try{
          if(file.size>8*1024*1024)throw Error('Crop to 8 MiB or less.');
          const items=await api('/api/scan?kind='+kind,{method:'POST',body:file,signal:controller.signal});
          if(!items.length)throw Error('No readable rows. Try a tighter crop.');
          detected.push(...items);
        }catch(e){errors.push(file.name+' · '+e.message)}
      }
      const rows=mergeScans(kind,detected);
      if(skills&&catalog){
        const order=new Map(catalog.tree.ordered.map(({key},i)=>[key,i]));
        const rank=item=>order.get(catalog.names.get(skillName(item.skill)))??Infinity;
        rows.sort((a,b)=>rank(a)-rank(b));
      }
      checks.length=0;results.replaceChildren();
      for(const item of rows){
        const check=el('input'), line=el('div',undefined,'scanRow'), hint=el('small');
        check.type='checkbox';check.checked=true;
        check.setAttribute('aria-label','Include '+(item.skill||item.activity));
        line.append(check);
        const read=skills?reviewSkill(item,line,check,hint):reviewEvent(item,line,check,hint);
        if(item.conflict||item.progressConflict)hint.textContent+=' Conflicting screenshots. Verify this row.';
        checks.push({check,read});
        line.append(hint);results.append(line);
      }
      status.textContent=rows.length?rows.length+' rows to review · '+(detected.length-rows.length)+
        ' repeats merged. Check the selected rows, then apply and save the Seedling.':'No rows to review.';
      error.textContent=errors.join(' ');
      submit.hidden=!rows.length;
    }finally{busy=input.disabled=paste.disabled=submit.disabled=false}
  };
  function reviewSkill(item,line,check,hint){
    const picker=el(catalog?'select':'input'), level=el('input');
    let current;
    if(catalog){
      option(picker,'','Choose a skill');
      for(const {key,depth} of catalog.tree.ordered){
        const s=catalog.skills.get(key);
        option(picker,key,'\u2003'.repeat(depth)+(catalog.names.get(skillName(s.name))?s.name:s.name+' · '+key));
      }
      picker.value=catalog.names.get(skillName(item.skill))||'';
      current=existing.find(e=>picker.value&&profileSkill(catalog,e)?.key===picker.value);
    }else{
      picker.value=item.skill;
      current=existing.find(e=>skillName(e.skill)===skillName(item.skill));
    }
    level.type='number';level.min='0';level.step='1';
    level.value=item.level??'';
    const maximum=()=>catalog?.skills.get(picker.value)?.max;
    const progress=progressInput(item.progress);
    const same=current&&current.level!==''&&Number(current.level)===item.level;
    if(!picker.value||item.level==null||item.level>maximum()||item.progressConflict||
      current&&Number(current.level)>item.level||same&&(item.progress==null||item.progress<=(current.progress??-1)))check.checked=false;
    if(same&&item.progress==null&&!item.progressConflict)progress.value=current.progress??'';
    hint.textContent='Read “'+item.skill+'”'+(current?' · current level '+(current.level||'unknown')+
      (current.progress!=null?' · '+current.progress+'%':''):'')+
      (!check.checked?' · skipped unless selected':'');
    line.append(labeled('Skill',picker),labeled('Level',level),labeled('Progress %',progress));
    return ()=>{
      if(!picker.value.trim()||!level.value||!level.validity.valid||level.valueAsNumber>maximum()){
        line.scrollIntoView({block:'center'});
        throw Error('Check the skill and level for '+item.skill+'.');
      }
      const value=String(level.valueAsNumber);
      if(!progress.reportValidity())throw Error('Check progress for '+item.skill+'.');
      const record=catalog?{skill:catalog.skills.get(picker.value).name,skillKey:picker.value,level:value}:
        {skill:picker.value.trim(),level:value};
      if(progress.value!=='')record.progress=progress.valueAsNumber;
      return record;
    };
  }
  function reviewEvent(item,line,check,hint){
    const title=el('input'), day=el('select'), start=el('select'), end=el('select');
    title.value=item.activity;title.maxLength=256;
    option(day,'','Choose day');
    for(const d of scheduleWeek)option(day,d,d);
    day.value=item.day;
    option(end,'','End');
    for(let h=0;h<24;h++){
      option(start,h,hourText(h));option(end,h+1,hourText(h+1));
    }
    start.value=item.start;end.value=item.end??'';
    const overlaps=existing.some(b=>repeatDays(b.day).includes(item.day)&&scheduleSpan(b)?.start===item.start);
    check.checked=Boolean(item.day&&item.end&&!overlaps&&!/(?:…|\.{2,})$/.test(item.activity));
    hint.textContent=overlaps?'Existing event at this time. Skipped unless selected.':
      check.checked?'':'Check the weekday, title and end time before selecting.';
    line.append(labeled('Event',title),labeled('Day',day),labeled('Start',start),labeled('End',end));
    return ()=>{
      if(!title.value.trim()||!day.value||!end.value||Number(start.value)>=Number(end.value)){
        line.scrollIntoView({block:'center'});
        throw Error('Complete the event, weekday and time range.');
      }
      return {activity:title.value.trim(),day:day.value,start:hourText(start.value),end:hourText(end.value),color:'violet'};
    };
  }
}

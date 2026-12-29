'use strict';

// The game copies only priorities. Keep their source text separate from calendar metadata.
function jobBlock(text){
  const priorities=parseScheduleBlock(text);
  const raw=text.trim();
  let obj;
  try{obj=JSON.parse(raw)}
  catch{throw Error('Paste a complete JSON block including the closing brace.')}
  return {priorities,json:Array.isArray(obj)?'{"priorities":'+raw+'}':raw};
}

async function jobsPage(id,profile){
  let jobs=await api('/api/jobs');
  if(id!==routeId)return;
  const page=$('jobs'), picker=el('select'), editor=el('div'), status=el('small');
  picker.setAttribute('aria-label','Saved jobs');
  status.role='status';
  let currentJob, dirty=false;
  const newShift=()=>({day:'',start:'',end:'',json:''});
  const header=el('div',undefined,'jobHeader'), intro=el('div',undefined,'grow');
  intro.append(el('h2','Jobs'),note('Private schedules saved to your account. Select a shift to copy its priorities into SEED.'));
  const create=button('New job',()=>{if(canChange())openJob(null)});
  header.append(intro,labeled('Saved jobs',picker),create);
  page.replaceChildren(header,editor);
  function canChange(){return !dirty||confirm('Discard unsaved changes to this job?')}
  function list(){
    picker.replaceChildren();
    option(picker,'',jobs.length?'New job':'No saved jobs yet');
    picker.disabled=!jobs.length;
    for(const j of jobs)option(picker,j.id,j.title+' · '+j.business);
    picker.value=currentJob?.id||'';
  }
  async function load(key){
    page.inert=true;
    try{
      const data=key?await api('/api/jobs?id='+encodeURIComponent(key)):null;
      if(id===routeId)openJob(data);
    }finally{page.inert=false}
  }
  picker.onchange=async()=>{
    const key=picker.value;
    picker.value=currentJob?.id||'';
    if(canChange())try{await load(key)}catch(e){problem(e)}
  };
  function openJob(job,index=0,message=''){
    currentJob=job;
    dirty=false;
    list();
    status.textContent=message;
    const shifts=job?structuredClone(job.shifts):[newShift()];
    const title=el('input'),business=el('input'),choices=el('datalist');
    choices.id='jobBusinesses';
    title.maxLength=160;business.maxLength=256;
    title.placeholder='e.g. Carpenter';business.placeholder='Choose or enter a business';
    title.value=job?.title||'';business.value=job?.business||'';
    business.setAttribute('list',choices.id);
    const names=new Set([...profile.businesses.map(b=>b.name),...jobs.map(j=>j.business)]);
    for(const name of [...names].sort())option(choices,name,name);
    const card=el('section',undefined,'panel jobCard'),body=el('div'),weekly=el('section',undefined,'panel jobWeek');
    const actions=row(labeled('Job title',title),labeled('Business',business));
    const remove=button('Delete job',async()=>{
      if(!confirm('Delete “'+job.title+'” and all of its saved shifts?'))return;
      await request({action:'delete',id:job.id,revision:job.revision});
    },'bad');
    const save=button('Save job',async()=>{
      for(const input of [title,business])if(!input.value.trim()){
        input.focus();throw Error('Enter a job title and business.');
      }
      for(const [i,s] of shifts.entries()){
        try{
          s.json=jobBlock(s.json).json;
          if(!repeatDays(s.day).length||!scheduleSpan(s))throw Error('Choose days and a start and end hour.');
        }catch(e){select(i);throw Error('Shift '+(i+1)+' · '+e.message)}
      }
      await request({action:'save',id:job?.id,revision:job?.revision,
        title:title.value.trim(),business:business.value.trim(),shifts});
    },'primary');
    async function request(data){
      page.inert=true;
      try{
        const saved=await post('/api/jobs',data);
        if(id!==routeId)return;
        jobs=jobs.filter(j=>j.id!==job?.id);
        if(!saved.deleted)jobs.unshift(saved);
        openJob(saved.deleted?null:saved,saved.deleted?0:index,saved.deleted?'Job deleted.':'Job saved.');
      }finally{page.inert=false}
    }
    function changed(){
      dirty=true;status.textContent='Unsaved changes';$('problem').textContent='';
    }
    title.oninput=business.oninput=()=>{changed();calendar()};
    const bar=row(status);
    bar.classList.add('jobActions');
    if(job)bar.append(remove);
    bar.append(save);
    card.append(actions,choices,body,bar);
    editor.replaceChildren(card,weekly);

    function calendar(){
      const blocks=[], keys=[];
      for(const [i,s] of shifts.entries()){
        if(!scheduleSpan(s)||!repeatDays(s.day).length)continue;
        let priorities;
        try{priorities=jobBlock(s.json).priorities}catch{continue}
        blocks.push({day:s.day,start:s.start,end:s.end,priorities,location:business.value,
          activity:(title.value.trim()||'Shift')+(shifts.length>1?' · '+(i+1):''),color:i===index?'amber':'blue'});
        keys.push(i);
      }
      weekly.hidden=!blocks.length;
      if(!blocks.length){weekly.replaceChildren();return}
      const view=scheduleWeekView(blocks,profile.scheduleNames,hit=>{
        select(keys[hit.index]);body.scrollIntoView({block:'start',behavior:'smooth'});
      });
      weekly.replaceChildren(el('h2','Weekly schedule'),view);
    }

    function select(i){
      index=i;
      const shift=shifts[i],tools=el('div',undefined,'jobShifts'),tabs=el('div',undefined,'jobTabs');
      for(const n of shifts.keys()){
        const tab=button('Shift '+(n+1),()=>select(n));
        tab.setAttribute('aria-pressed',String(n===index));
        tabs.append(tab);
      }
      const add=button('+ Add shift',()=>{
        shifts.push(newShift());changed();select(shifts.length-1);
      });
      add.disabled=shifts.length>=200;
      tools.append(tabs,add);
      if(shifts.length>1)tools.append(button('Remove shift',()=>{
        if(shift.json&&!confirm('Remove this shift from the job?'))return;
        shifts.splice(index,1);changed();select(Math.min(index,shifts.length-1));
      },'bad'));
      const days=el('div',undefined,'jobDays'),start=el('select'),end=el('select');
      start.setAttribute('aria-label','Start');end.setAttribute('aria-label','End');
      days.role='group';days.setAttribute('aria-label','Shift days');
      function showDays(){
        for(const b of days.children){
          b.setAttribute('aria-pressed',String(b.value==='Daily'?shift.day==='Daily':repeatDays(shift.day).includes(b.value)));
        }
      }
      for(const day of [...scheduleWeek,'Daily']){
        const b=button(day==='Daily'?'Every day':day.slice(0,3),()=>{
          if(day==='Daily')shift.day=shift.day==='Daily'?'':'Daily';
          else{
            const chosen=repeatDays(shift.day);
            shift.day=repeatValue(chosen.includes(day)?chosen.filter(d=>d!==day):[...chosen,day]);
          }
          changed();showDays();calendar();
        });
        b.value=day;b.setAttribute('aria-label',day==='Daily'?'Every day':day);days.append(b);
      }
      function hours(){
        for(const [control,key,first,last] of [[start,'start',0,23],[end,'end',shift.start?parseInt(shift.start,10)+1:1,24]]){
          control.replaceChildren();option(control,'','Choose');
          for(let h=first;h<=last;h++)option(control,hourText(h),hourText(h));
          control.value=shift[key];
          control.onchange=()=>{
            shift[key]=control.value;
            if(shift.end&&shift.start>=shift.end)shift.end='';
            changed();hours();calendar();
          };
        }
      }
      const dayBox=el('div',undefined,'grow');
      dayBox.append(el('small','Repeat on'),days);
      const timing=row(dayBox,labeled('Start',start),labeled('End',end));
      timing.classList.add('jobTiming');
      const panels=el('div',undefined,'jobPanels'),raw=el('textarea'),feedback=el('small');
      raw.value=shift.json;raw.spellcheck=false;raw.setAttribute('aria-label','Schedule JSON');
      raw.placeholder='Paste the priorities copied from a SEED scheduler event here.';
      feedback.role='status';
      const readable=el('div',undefined,'jobReadable'),source=el('div',undefined,'jobSource');
      const output=el('ol'),label=el('h3');
      readable.append(label,output);
      function preview(){
        output.replaceChildren();feedback.textContent='';feedback.className='';
        let rows=[];
        if(raw.value.trim()){
          try{rows=jobBlock(raw.value).priorities}
          catch(e){feedback.className='bad';feedback.textContent=e.message}
        }
        label.textContent='Priorities'+(rows.length?' · '+rows.length:'');
        for(const p of rows){
          const entry=el('li'),line=el('div');
          const threshold=p.threshold===-1?'Default':p.threshold>=0&&p.threshold<=1?
            Number((p.threshold*100).toFixed(3))+'%':String(p.threshold);
          line.append(el('span',priorityText(p,profile.scheduleNames)),el('small',threshold));
          entry.append(line);output.append(entry);
        }
        if(!rows.length)readable.replaceChildren(label,note('Paste a schedule to see each priority in order. Unnamed activities and resources show their game IDs.'));
        else readable.replaceChildren(label,output);
        calendar();
      }
      raw.oninput=()=>{shift.json=raw.value;changed();preview()};
      const paste=button('Paste',async()=>{
        let text;
        try{text=await navigator.clipboard.readText()}
        catch{raw.focus();raw.select();feedback.textContent='Paste into the selected field with Ctrl+V, ⌘V or your device’s Paste command.';return}
        if(!raw.isConnected)return;
        try{text=jobBlock(text).json}
        catch(e){feedback.textContent=e.message;feedback.className='bad';return}
        if(raw.value.trim()&&raw.value!==text&&!confirm('Replace the selected shift’s priorities?'))return;
        raw.value=text;raw.oninput();
      });
      const copy=button('Copy',async()=>{
        let json;
        try{json=jobBlock(raw.value).json}
        catch(e){feedback.className='bad';feedback.textContent=e.message;return}
        feedback.className='';
        try{await navigator.clipboard.writeText(json);feedback.textContent='Copied this shift’s JSON.'}
        catch{raw.value=json;shift.json=json;raw.focus();raw.select();feedback.textContent='JSON selected. Use Ctrl+C, ⌘C or your device’s Copy command.'}
      });
      source.append(row(el('h3','Schedule JSON','grow'),paste,copy),raw,feedback);
      panels.append(readable,source);
      body.replaceChildren(tools,timing,panels);
      showDays();hours();preview();
    }
    select(index);
  }
  await load(jobs[0]?.id);
}

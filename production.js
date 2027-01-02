'use strict';

function productionExample(){
  const link=el('a',undefined,'productionExample'),image=el('img');
  link.href=image.src='/brand/production-example.png';
  link.target='_blank';link.rel='noopener';
  image.alt='Framing example showing the Avesta date beside the Overview total and both item lists';
  link.append(image,el('span','Enlarge sample screenshot ↗'));
  return link;
}

function productionScan(open){
  const card=importGuide('Scan production and consumption',
    'Capture the branch Overview with both lists and Total Items Crafted for the last 7 taus. Include Avesta Standard Time → Clocks to fill in the year and tau. Paste with Ctrl+V or ⌘V.',
    'One PNG, JPEG or WebP up to 8 MiB and 12 MP. Crop out unrelated information.');
  addScanActions(card,files=>open(null,files[0]));
  card.append(productionExample());
  return card;
}

// A rolling window is an observation. Never sum it with its neighbours or mutate inventory.
function renderProduction(target,range){
  const path='/api/production', scope={entity:state.data.entity,kind:'business'};
  const view=el('div',undefined,'stockView production'), header=el('section',undefined,'panel');
  const body=el('div'), controls=el('div',undefined,'row');
  let serial=0;
  header.append(el('h2','Production · '+scope.entity),
    note('Each report covers the last 7 taus at the selected branch. Dates filter by the ending tau. Overlapping reports stay separate.'),controls);
  const scanner=el('div');
  header.append(scanner);
  view.append(header,body);target.append(view);
  async function refreshProduction(key,selected){
    const run=++serial;
    body.replaceChildren(note('Reading reports…'));
    controls.replaceChildren();
    scanner.replaceChildren();
    try{
      const data=await api(path+'?'+range+(key?'&branch='+key:''));
      if(run!==serial||!view.isConnected)return;
      if(!data.editable)scanner.append(note('Read only. Ask a Host for permission to manage branches, counts, production and targets to scan screenshots.'));
      if(!data.branch){
        body.replaceChildren(note(data.editable?'Add a branch before scanning a production screenshot. Each report belongs to one branch.':'No branches have been added yet.'));
        if(data.editable){
          const place=el('div');
          controls.append(button('Add branch',()=>editBranch(place,scope,refreshProduction,null),'primary'));
          scanner.append(place);
        }
        return;
      }
      const branch=data.branches.find(b=>b.id===data.branch);
      const query={...scope,branch:branch.id};
      const picker=el('select'),history=el('select');
      for(const b of data.branches)option(picker,b.id,b.name);
      picker.value=branch.id;
      picker.onchange=()=>refreshProduction(Number(picker.value));
      controls.append(labeled('Branch',picker));
      if(data.history.length){
        for(const h of data.history)option(history,h.tau,'τ '+h.tau+(h.complete?' · '+fmt(h.total)+' crafted':' · Draft'));
        const current=data.history.find(h=>h.tau===selected)||data.history.find(h=>h.complete)||data.history[0];
        history.value=current.tau;
        history.onchange=()=>refreshProduction(branch.id,Number(history.value));
        controls.append(labeled('Report ending',history));
      }
      if(data.editable){
        controls.append(button('New production report',()=>open(null)));
        scanner.append(productionScan(open));
      }
      if(!data.history.length){
        body.replaceChildren(note('No production reports ending in this date range.'));
        return;
      }
      const report=await api(path+'?'+new URLSearchParams({...query,tau:history.value}));
      if(run!==serial||!view.isConnected)return;
      const finished=data.history.filter(r=>r.complete);
      const results=el('div');
      body.replaceChildren(results);
      if(data.editable)controls.append(button(report.complete?'Edit report':'Review draft',()=>open(report)));
      if(!report.complete)results.append(note('Draft · Only inventory editors can review this report. It is excluded from history totals.'));
      else{
        const previous=finished.find(r=>r.tau<report.tau);
        const metrics=[['Items crafted',report.total,'7 taus ending τ '+report.tau],
          ['Crafted per tau',Math.round(report.total/7*10)/10,'7-tau average'],
          ['Resources used',report.used.reduce((sum,r)=>sum+r.quantity,0),'Recorded units']];
        if(previous)metrics.push(['Change in output',report.total-previous.total,'Compared with τ '+previous.tau+
          (report.tau-previous.tau<7?' · overlapping windows':'')]);
        results.append(cards(metrics));
        const items=new Map();
        for(const column of ['produced','used'])for(const item of report[column]){
          const name=item.resource,key=name.toLowerCase();
          if(!items.has(key))items.set(key,{Item:name,Produced:null,Used:null});
          const row=items.get(key);
          row[column==='produced'?'Produced':'Used']=item.quantity;
        }
        results.append(panel('Produced items and used resources',table([...items.values()])));
      }
      if(finished.length)results.append(panel('Production history',table(finished.map(r=>({
        'Ending tau':r.tau,'Items crafted':r.total,'Per tau':Math.round(r.total/7*10)/10
      })),r=>button('View',()=>refreshProduction(branch.id,r['Ending tau'])))));
      function open(report,file){
        productionEditor(query,branch.name,report,data.history,day=>refreshProduction(branch.id,day),file);
      }
    }catch(e){if(run===serial)body.replaceChildren(el('p',e.message,'bad'))}
  }
  refreshProduction();
}

function productionEditor(query,branch,report,history,refresh,initialFile){
  const dialog=el('dialog',undefined,'stockEditor productionEditor'), title=el('h2','Production · '+branch);
  const {tau,year,within,tools}=scanDate(report?.tau);
  const controls=el('fieldset'), status=el('p','','bad'), summary=el('p'), preview=el('div',undefined,'stockShots');
  const files=el('input'), guide=el('aside',undefined,'scanGuide'),total=el('input');
  const columns=el('div',undefined,'productionColumns'), lists={}, reviewed=el('input');
  let revision=report?.revision,shot=report?.preview,busy=false,dirty=false,updated=false;
  const exit=()=>{
    if(busy||dirty&&!confirm('Discard unsaved changes?'))return;
    dialog.close();
    if(updated)refresh(tau.valueAsNumber);
  };
  dialog.setAttribute('aria-label','Production report');
  dialog.oncancel=e=>{e.preventDefault();exit()};
  dialog.onclose=()=>dialog.remove();
  status.role='alert';summary.role='status';
  dialog.append(row(title,button('Close',exit)),controls,status);
  document.body.append(dialog);
  const dateHint=note('Include the Avesta clock to read the date, or enter the ending tau manually.');
  dateHint.role='status';
  let suggested=false;
  controls.append(dateHint,tools);
  function numeric(field,value){
    field.type='number';field.min=0;field.max=1000000000;field.value=value??'';field.required=true;
  }
  numeric(total,report?.total);
  files.type='file';files.accept='image/png,image/jpeg,image/webp';
  const [paste,hint]=pasteControl(files,report?.complete?guide:dialog,true);
  guide.append(el('strong','Scan the branch production Overview'),
    note('Include Total Items Crafted, Produced Items and Used Resources for the last 7 taus. Check a scanned date before saving. Scanning with a matching date already entered saves a private draft.'),
    el('small','Upload or paste one PNG, JPEG or WebP up to 8 MiB and 12 MP. Check that the produced rows add up to the crafted total.'),
    row(labeled('Overview screenshot',files),paste),hint);
  if(!initialFile&&!report)guide.append(productionExample());
  if(!report?.complete)controls.append(guide);
  controls.append(preview,labeled('Total Items Crafted',total),summary,columns);
  const names=el('datalist');names.id='productionItems';controls.append(names);
  getCrafting().then(c=>{
    if(c&&dialog.isConnected)for(const item of c.items.values())option(names,item.name,item.name);
  }).catch(()=>{});
  function append(key,item={}){
    const line=el('div',undefined,'productionLine'),resource=el('input'),qty=el('input');
    resource.maxLength=128;resource.required=true;resource.value=item.resource??'';
    resource.setAttribute('list',names.id);resource.placeholder='Item';resource.setAttribute('aria-label','Item');
    numeric(qty,item.quantity);qty.placeholder='Units';qty.setAttribute('aria-label','Units');
    const remove=button('×',()=>{line.remove();change()});
    remove.setAttribute('aria-label','Remove row');
    line.append(itemField(resource),qty,remove);lists[key].append(line);
  }
  for(const [key,name] of [['produced','Produced items'],['used','Used resources']]){
    const side=el('section');
    lists[key]=el('div');lists[key].dataset.column=key;
    side.append(el('h3',name),lists[key],button('+ Add row',()=>{append(key);change()}));
    columns.append(side);
  }
  function display(data){
    total.value=data?.total??'';
    for(const key of Object.keys(lists)){
      lists[key].replaceChildren();
      for(const item of data?.[key]||[])append(key,item);
    }
    preview.replaceChildren();shot=data?.preview;
    if(shot){
      const image=el('img');
      const url=URL.createObjectURL(new Blob([Uint8Array.from(atob(shot),c=>c.charCodeAt(0))],{type:'image/jpeg'}));
      image.src=url;image.alt='Production overview for review';preview.append(image);
      dialog.addEventListener('close',()=>URL.revokeObjectURL(url),{once:true});
    }
    change();
  }
  function read(key){
    return [...lists[key].children].map(line=>({resource:line.querySelector('.itemField input').value.trim(),quantity:line.children[1].valueAsNumber}));
  }
  function change(){
    dirty=true;reviewed.checked=false;
    const sum=read('produced').reduce((n,item)=>n+item.quantity,0);
    const ok=Number.isInteger(sum)&&sum===total.valueAsNumber;
    summary.textContent=(Number.isInteger(sum)?fmt(sum)+' produced':'Missing quantities')+
      (ok?' · Matches total':' · Check quantities against the total');
    summary.className=ok?'good':'bad';
  }
  function validDate(){
    if(!tau.reportValidity())return false;
    if(!revision&&history.some(h=>h.tau===tau.valueAsNumber)){
      status.textContent='This tau already has a report. Select it in Report ending to edit it.';return false;
    }
    return true;
  }
  async function save(action,complete=false){
    const result=await post('/api/production',{...query,action,tau:tau.valueAsNumber,revision,complete,
      total:total.valueAsNumber,produced:read('produced'),used:read('used'),preview:complete?null:shot});
    revision=result.revision;updated=true;dirty=false;
    year.disabled=within.disabled=tau.disabled=true;
    remove.hidden=false;
    status.textContent='';
    if(action==='delete'||complete){dialog.close();await refresh(tau.valueAsNumber)}
    else title.textContent=branch+' · τ '+tau.value+' · Draft saved';
  }
  async function run(fn,requireDate=true){
    if(busy||(requireDate&&!validDate()))return;
    busy=true;status.textContent='';
    try{await fn()}catch(e){status.textContent=e.message;status.scrollIntoView({block:'nearest'})}
    finally{busy=controls.disabled=false}
  }
  function scanOverview(file){
    if(!file||!dialog.open||busy)return;
    return run(async()=>{
      if(file.size>8*1024*1024)throw Error('Crop the screenshot to 8 MiB or less.');
      if((revision||read('produced').length||read('used').length)&&!confirm('Replace the rows in this draft with this scan?'))return;
      const dated=!suggested&&tau.value&&validDate();
      controls.disabled=true;status.textContent='Reading Overview…';
      const scan=await api('/api/stockpiles/scan?'+new URLSearchParams({...query,mode:'production'}),{method:'POST',body:file});
      status.textContent='';
      const clock=scan.clock;
      if(!revision&&(suggested||![year,within,tau].some(field=>field.value||field.validity.badInput))){
        year.value=clock?.year??'';within.value=clock?.tau??'';
        year.oninput();
        suggested=!!clock;
      }
      const conflict=clock&&(year.valueAsNumber!==clock.year||within.valueAsNumber!==clock.tau);
      const found=clock?'Avesta clock · Year '+clock.year+', Tau '+clock.tau+'. ':'';
      dateHint.textContent=conflict?found+'Your selected date was kept. Verify it before saving.':
        clock?found+'Check the date before finishing.':
        tau.value?'No readable clock. Check the selected date.':'No readable clock. Enter the ending tau manually.';
      dateHint.className=conflict?'bad':'muted';
      display(scan);
      if(dated&&!conflict)await save('save');
      else title.textContent=branch+' · Unsaved scan';
    },false);
  }
  files.onchange=()=>{
    const file=files.files[0];files.value='';
    scanOverview(file);
  };
  reviewed.type='checkbox';
  const verify=el('label','I checked the branch, date, total and both columns.');verify.prepend(reviewed);
  const actions=row(), footer=el('div',undefined,'stockFooter');
  if(!report?.complete)actions.append(button('Save draft',()=>run(async()=>{
    controls.disabled=true;await save('save');dialog.close();await refresh(tau.valueAsNumber);
  })));
  const remove=button('Delete report',()=>run(async()=>{
    if(confirm('Delete this production report?')){controls.disabled=true;await save('delete')}
  }),'danger');
  remove.hidden=!revision;
  actions.append(button(report?.complete?'Update report':'Finish report',()=>run(async()=>{
    for(const field of controls.querySelectorAll('input'))if(!field.reportValidity())return;
    if(!reviewed.checked)throw Error('Confirm that you checked the report.');
    controls.disabled=true;await save('save',true);
  }),'primary'),remove);
  footer.append(verify,actions);
  controls.append(footer);
  display(report);dirty=false;
  controls.oninput=e=>{
    if([tau,year,within].includes(e.target)){suggested=false;status.textContent='';dateHint.className='muted'}
    if(e.target!==reviewed&&e.target!==files)change();
  };
  dialog.showModal();
  if(initialFile)scanOverview(initialFile);
}

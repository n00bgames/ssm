'use strict';

function scanDate(day){
  const tau=el('input'),year=el('input'),within=el('input');
  for(const field of [tau,year,within]){field.type='number';field.disabled=day!=null}
  tau.min=0;tau.max=1000000000;tau.required=true;tau.value=day??'';
  year.min=0;year.max=41666666;within.min=1;within.max=24;
  tau.oninput=()=>{
    year.value=tau.value?Math.floor(tau.valueAsNumber/24):'';
    within.value=tau.value?tau.valueAsNumber%24+1:'';
  };
  year.oninput=within.oninput=()=>{
    tau.value=year.value&&within.value&&year.validity.valid&&within.validity.valid?
      year.valueAsNumber*24+within.valueAsNumber-1:'';
  };
  tau.oninput();
  return {tau,year,within,tools:row(labeled('Avesta year',year),labeled('Tau of year',within),labeled('Absolute tau',tau))};
}

// Ctrl+V often targets the page body or the tab that opened the report.
document.addEventListener('paste',event=>{
  if(event.defaultPrevented||document.querySelector('dialog[open]'))return;
  const card=document.querySelector('#properties:not([hidden]) .branchScan, #directory:not([hidden]) #content .branchScan');
  if(!card?.getClientRects().length||card.contains(event.target))return;
  if(event.target===document.body||event.target.closest('#tabs,#entity,.production,.branchPanel'))card.onpaste(event);
});

function addScanActions(card,open,mode){
  card.classList.add('branchScan');
  const input=imageInput(),[paste,hint]=pasteControl(input,card,true);
  input.multiple=!!mode;input.hidden=true;
  paste.textContent='Paste screenshot';paste.className='primary';
  input.onchange=()=>{
    const files=input.files;
    if(files.length&&card.getClientRects().length&&!document.querySelector('dialog[open]'))open(files);
    input.value='';
  };
  const actions=row();
  if(mode)actions.append(labeled('Screenshot type',mode));
  actions.append(paste,button(mode?'Choose screenshots':'Choose screenshot',()=>input.click()));
  card.append(actions,input,hint);
}

function storageNamingGuide(compact=false){
  const card=el(compact?'details':'aside',undefined,'scanGuide storageNaming');
  const examples=el('dl');
  for(const [code,description] of [
    ['S0P1','Ground floor · Storage platform 1'],
    ['S2LP3','Third floor · Large storage platform 3'],
    ['F1FRZ2','Second floor · Freezer 2'],
    ['F4FR5','Fifth floor · Fridge 5']
  ]){
    const pair=el('div'),term=el('dt');
    term.append(el('code',code));
    pair.append(term,el('dd',description));
    examples.append(pair);
  }
  card.append(el(compact?'summary':'h3','Naming tip · Label containers by floor and device'),
    note('Before taking screenshots, give each platform and container a unique name in SEED. Use the same name in SSM so your team can find it and match it across imports.'),
    examples,
    el('small','In these examples the ground floor is 0. The last number identifies the device on that floor. Any consistent naming scheme works.'));
  return card;
}

function inventoryGuide(inEditor=false,property=null){
  const card=el('aside',undefined,'scanGuide');
  if(property){
    card.append(el('h3','Scan '+property.kind+' storage'),
      note('Capture only containers at this '+property.kind+'. Choose One container for a close-up, or All Items for a list with container names, volume and quantities.'),
      note('Paste with Ctrl+V or ⌘V. Check the items and quantities before finishing.'));
    return card;
  }
  card.append(el('h3',inEditor?'Scan multiple containers':'Scan branch inventory'),el('strong','Societies → Business → Branches → Inventory'),
    note('In SEED, select this branch and open All Items. Capture the list from top to bottom. Include each container name, Volume line and every stack badge.'),
    note(inEditor?'Paste each All Items screenshot here or select multiple files. Check for overlaps and missing rows before finishing.':
      'Paste with Ctrl+V or ⌘V, then add more screenshots in the same count. For close-ups of a single storage platform, select One container.'));
  return card;
}

function editBranch(editPlace,scope,refreshBranch,branch){
  const form=el('form',undefined,'row'),name=el('input'),location=el('input'),error=el('p','','bad');
  name.value=branch?.name||'';name.maxLength=128;name.required=true;
  location.value=branch?.location||'';location.maxLength=256;
  const save=el('button',branch?'Update branch':'Create branch','primary');
  form.append(labeled('Branch name',name),labeled('Location (optional)',location),save,
    button('Cancel',()=>editPlace.replaceChildren()));
  form.onsubmit=async e=>{
    e.preventDefault();save.disabled=true;
    try{
      const result=await post('/api/stockpiles',{...scope,action:branch?'editBranch':'createBranch',name:name.value,
        location:location.value.trim(),branch:branch?.id,revision:branch?.revision});
      await refreshBranch(result.branch);
    }catch(e){error.textContent=e.message;save.disabled=false}
  };
  editPlace.replaceChildren(form,error);name.focus();
}

function renderBranches(root,data,refreshBranch){
  const path='/api/stockpiles',scope={kind:'business',entity:data.entity};
  const active=data.branches.find(b=>b.id===data.branch);
  const panel=el('section',undefined,'panel branchPanel'),bar=row(el('h2','Branches · '+data.entity));
  const editPlace=el('div'),tabs=el('div',undefined,'row');
  root.replaceChildren(panel);
  panel.append(bar,editPlace,tabs);
  const edit=branch=>editBranch(editPlace,scope,refreshBranch,branch);
  if(data.editable)bar.append(button('Add branch',()=>edit(null),'primary'));
  else panel.append(note('Read only. Ask a Host for permission to manage branches, counts, production and targets to scan screenshots.'));
  if(!active){
    panel.append(note(data.editable?'Add a branch to import a business CSV, scan screenshots or enter counts. Each branch has its own containers, history and targets.':'No branches have been added yet.'));
    return;
  }
  for(const b of data.branches){
    const tab=button(b.name,()=>refreshBranch(b.id));
    tab.setAttribute('aria-pressed',b.id===active.id);
    tabs.append(tab);
  }
  const all=el('details'),dates=data.branches.map(b=>b.tau);
  all.append(el('summary','Business totals · '+Object.keys(data.combined).length+' supplies across '+data.branches.length+' branches'));
  const partial=dates.includes(null),mixed=new Set(dates.filter(n=>n!=null)).size>1;
  if(partial||mixed)panel.append(note([partial?'Some branches have no finished count.':'',mixed?'Branch count dates differ.':'','Totals include only recorded quantities.'].filter(Boolean).join(' ')));
  all.append(note('Latest finished count per branch in the chosen report range. A dash means no recorded quantity. A recorded subtotal may be incomplete.'));
  const matrix=el('table'),head=el('thead'),header=el('tr'),body=el('tbody'),wrap=el('div',undefined,'tablewrap');
  header.append(el('th','Supply'),el('th','Recorded total','num'));
  for(const b of data.branches)header.append(el('th',b.name+(b.tau==null?' · No count':' · τ '+b.tau),'num'));
  for(const [name,total] of Object.entries(data.combined).sort(([a],[b])=>a.localeCompare(b))){
    const tr=el('tr');
    tr.append(withItemIcon(el('td',name),name),el('td',fmt(total),'num'));
    for(const b of data.branches)tr.append(el('td',fmt(Object.hasOwn(b.stock,name)?b.stock[name]:null),'num'));
    body.append(tr);
  }
  head.append(header);matrix.append(head,body);wrap.append(matrix);all.append(wrap);
  const actions=row(el('strong',active.name),note(active.location||''));
  if(!demoMode)actions.append(link('Property lot','properties?branch='+active.id,'entityLink'));
  if(data.editable){
    actions.append(button('Edit branch',()=>edit(active)));
    if(host)actions.append(button('Delete branch',async()=>{
      const answer=prompt('Permanently delete all counts, production reports and targets for this branch? Type “'+active.name+'” to confirm.');
      if(answer===null)return;
      await post(path,{...scope,action:'deleteBranch',branch:active.id,revision:active.revision,confirm:answer});
      await refreshBranch(null);
    },'danger'));
  }
  renderCounts(root,panel,data,active,refreshBranch,actions,all);
}

function renderCounts(root,panel,data,active,refreshBranch,actions,all){
  const property=data.property;
  const path=property?'/api/properties/stockpiles':'/api/stockpiles';
  const scope=property?{property:active.id}:{kind:'business',entity:data.entity,branch:active.id};
  if(data.editable)actions.insertBefore(button('New count',()=>openCount(null),'primary'),actions.querySelector('button'));
  panel.append(actions);
  if(data.editable&&!property){
    const file=el('input'), message=el('p','','bad');
    file.type='file';file.accept='.csv,text/csv';message.role='alert';
    const preview=button('Import business CSV',async()=>{
      message.textContent='';
      const source=file.files[0];
      if(!source){message.textContent='Choose a business inventory CSV from SEED Scanners.';return}
      if(source.size>2*1024*1024){message.textContent='Choose a CSV up to 2 MiB.';return}
      try{
        const result=await post(path+'/csv',{...scope,csv:await source.text()});
        if(file.isConnected)await openCount(null,null,null,result);
      }catch(e){message.textContent=e.message}
    });
    const box=el('div',undefined,'branchCsv');
    box.append(row(labeled('Business inventory CSV · '+active.name,file),preview),
      note('Use Export business CSV in SEED Scanners. Review the containers and choose a count date before saving.'),message);
    panel.append(box);
  }
  if(data.editable){
    const guide=inventoryGuide(false,property),mode=el('select');
    option(mode,'inventory','All Items');option(mode,'container','One container');
    if(property)mode.value='container';
    addScanActions(guide,files=>openCount(null,files,mode.value),mode);
    panel.append(guide,storageNamingGuide());
  }
  if(all)panel.append(all);
  if(data.counts.length){
    const pick=el('select');
    for(const c of data.counts)option(pick,c.tau,'τ '+c.tau+(c.complete?' · Finished':' · Draft'));
    panel.append(row(labeled('Count history · all dates',pick),button('View containers',()=>openCount(Number(pick.value)))));
  }
  async function openCount(day,initialFiles,mode,imported){
    let stored=day==null?null:await api(path+'/count?'+new URLSearchParams({...scope,tau:day}));
    if(!root.isConnected)return;
    const dialog=el('dialog',undefined,'stockEditor'),title=el('h2',active.name+' · '+(stored?'τ '+day:'New count'));
    const close=()=>dialog.close(),abort=new AbortController();
    const list=el('div'),footer=el('div',undefined,'stockFooter'),status=el('p','','bad'),summary=el('div');
    const comparison=el('div');
    comparison.role='status';
    const editor=data.editable;
    let dirty=false,busy=false;
    const exit=async()=>{
      if(busy||dirty&&!confirm('Discard unsaved changes?'))return;
      close();
      if(stored&&day==null)await refreshBranch(active.id);
    };
    dialog.oncancel=e=>{e.preventDefault();exit()};
    dialog.onclose=()=>{abort.abort();dialog.remove()};
    dialog.setAttribute('aria-label','Inventory count');
    dialog.append(row(title,button('Close',exit)));
    if(imported)dialog.append(note('CSV review'+(imported.location?' · '+imported.location:'')+' → '+data.entity+' / '+active.name+
      '. Check for overlapping stacks and missing containers before finishing this branch count.'));
    document.body.append(dialog);
    if(!editor){
      for(const c of stored.containers){
        dialog.append(el('h3',c.name),note('Load '+(c.load??'—')+' / '+(c.capacity??'—')),
          c.items.length?table(c.items.map(x=>({Supply:x.resource,Quantity:x.quantity}))):note('Empty'));
      }
      dialog.showModal();return;
    }
    const {year,within,tau,tools}=scanDate(day),controls=el('fieldset');
    tools.append(button('Add container',()=>{container();dirty=true}));
    const reference=data.clocks.finance;
    controls.append(tools,note('Enter year and tau (1–24) or the absolute tau from reports.'+(reference!=null?' Latest finance report · τ '+Math.floor(reference/24)+'.':'')),
      note(stored?.complete?'Start a new count to scan more screenshots.':
        'With a date set, scans save a private draft. Otherwise enter the date after scanning and save or finish the count. Finishing removes review images. Check overlapping sections and shared icons.'),list);
    controls.insertBefore(storageNamingGuide(true),list);
    const names=el('datalist');names.id='stockItems';
    const available=new Set(data.items.map(x=>x.resource));
    function addName(name){if(!available.has(name)){available.add(name);option(names,name,name)}}
    for(const name of available)option(names,name,name);
    api('/api/crafting').then(cat=>{if(dialog.isConnected&&cat?.items)for(const i of Object.values(cat.items))addName(i.name)}).catch(()=>{});
    dialog.append(controls,names,summary,status,footer);
    status.setAttribute('role','alert');
    const reviewed=el('input');reviewed.type='checkbox';
    const verify=el('label','I checked the items, quantities, loads and capacities for every container in this '+(property?.kind||'branch')+'.');
    verify.prepend(reviewed);
    controls.oninput=()=>{dirty=true;recalculate()};
    function read(){
      return [...list.children].map(card=>({name:card.querySelector('.containerName').value.trim(),
        reported:card.reported,
        load:card.querySelector('.stockLoad').valueAsNumber,capacity:card.querySelector('.stockCapacity').valueAsNumber,
        previews:[...card.querySelectorAll('.stockShots img')].map(img=>img.preview),
        items:[...card.querySelectorAll('.stockStack')].map(block=>({
          choices:block.choices,
          resource:block.querySelector('.itemName').value.trim(),quantity:block.querySelector('.stackQty').valueAsNumber}))}));
    }
    function recalculate(){
      reviewed.checked=false;
      const items=new Map(),records=read();
      for(const c of records)for(const i of c.items)if(i.resource&&Number.isInteger(i.quantity))
        items.set(i.resource,(items.get(i.resource)||0)+i.quantity);
      summary.replaceChildren(el('h3','Count preview · '+list.children.length+' containers'),
        note([...items].map(([name,n])=>name+' × '+fmt(n)).join('   ·   ')||'Enter the items and quantities in each container.'));
      comparison.replaceChildren();
      const expected=new Set(records.map(c=>c.reported).filter(n=>n!=null));
      if(expected.size){
        const units=records.flatMap(c=>c.items).reduce((n,i)=>n+(i.quantity||0),0);
        const info=el('p',fmt(units)+' units scanned · All Items showed '+[...expected].map(fmt).join(' / ')+
          (expected.size>1?'. Stock changed between screenshots. Check the count.':
          !expected.has(units)?'. Check for missing or repeated stacks.':''),expected.size>1||!expected.has(units)?'bad':'good');
        comparison.append(info);
        summary.prepend(info.cloneNode(true));
      }
    }
    function container(record){
      const card=el('section',undefined,'panel'),name=el('input',undefined,'containerName'),
        stacks=el('div'),files=el('input'),message=note(''),images=el('div',undefined,'stockShots');
      name.value=record?.name||'Container '+(list.children.length+1);name.required=true;name.maxLength=128;
      card.reported=record?.reported;
      const load=el('input',undefined,'stockLoad'),limit=el('input',undefined,'stockCapacity');
      for(const field of [load,limit]){
        field.type='number';field.min=field===load?0:1;field.step='any';field.max=1000000000;field.placeholder='Unknown';
      }
      load.value=record?.load??'';limit.value=record?.capacity??'';
      const seen=new Set();
      function addPreview(preview){
        const img=el('img');
        img.preview=preview;
        img.src=URL.createObjectURL(new Blob([Uint8Array.from(atob(preview),c=>c.charCodeAt(0))],{type:'image/jpeg'}));
        img.alt='Container scan '+(images.children.length+1);
        dialog.addEventListener('close',()=>URL.revokeObjectURL(img.src),{once:true});
        images.append(img);
        seen.add(preview);
      }
      for(const preview of record?.previews||[])addPreview(preview);
      const addStack=(item={},suggestions=[])=>{
        const block=el('div',undefined,'stockStack'),supply=el('input',undefined,'itemName'),qty=el('input',undefined,'stackQty');
        supply.required=true;supply.maxLength=128;supply.value=item.resource||'';supply.setAttribute('list',names.id);
        qty.type='number';qty.min=0;qty.max=1000000000;qty.required=true;qty.value=item.quantity??'';
        const fields=row(labeled('Item',itemField(supply)),labeled('Units',qty),button('Remove',()=>{block.remove();dirty=true;recalculate()}));
        block.append(fields);
        if(suggestions.length){
          block.choices=suggestions.map(m=>m.name);
          const options=el('div',undefined,'row stockMatches');
          for(const m of suggestions){
            const choice=button(m.name,()=>{supply.value=m.name;supply.dispatchEvent(new Event('input',{bubbles:true}))});
            if(m.icon){
              const img=el('img');img.alt='';img.src=scopedUrl('/api/crafting/icon?id='+encodeURIComponent(m.icon));
              choice.prepend(img);
            }
            options.append(choice);
          }
          if(suggestions[0].icon&&suggestions.slice(1).some(s=>s.icon===suggestions[0].icon))block.append(el('strong','Shared icon · confirm the item name','bad'));
          block.append(options);
        }
        stacks.append(block);
      };
      files.type='file';files.multiple=true;files.accept='image/png,image/jpeg,image/webp';
      const [paste,hint]=pasteControl(files,card,true);
      files.onchange=async()=>{
        const queue=[...files.files];files.value='';
        if(busy||!queue.length)return;
        const dated=canSaveScan();
        busy=controls.disabled=true;status.textContent='';
        const errors=[];
        try{
          for(const [i,file] of queue.entries()){
            if(abort.signal.aborted)break;
            message.textContent='Reading screenshot '+(i+1)+' of '+queue.length+'…';
            try{
              if(file.size>8*1024*1024)throw Error('Crop to a single platform, up to 8 MiB.');
              const scan=await api(path+'/scan?'+new URLSearchParams(scope),{method:'POST',body:file,signal:abort.signal});
              if(seen.has(scan.preview))throw Error('Duplicate screenshot skipped.');
              addPreview(scan.preview);
              if(!scan.items.length)errors.push('No stacks detected. Add missing stacks manually.');
              for(const [field,value] of [[load,scan.load],[limit,scan.capacity]]){
                if(value==null)continue;
                if(!field.value)field.value=value;
                else if(field.valueAsNumber!==value)errors.push('Conflicting load or capacity. Check '+scan.load+' / '+scan.capacity+'.');
              }
              for(const m of scan.items){
                const best=m.matches[0],shared=best&&m.matches.slice(1).some(x=>x.icon===best.icon);
                const duplicate=best&&[...stacks.querySelectorAll('.itemName')].some(n=>n.value===best.name);
                const item={resource:shared||duplicate?'':best?.name,quantity:m.quantity};
                addStack(item,m.matches);
                if(duplicate)stacks.lastChild.prepend(el('strong','Possible overlap · remove this row or choose the item again.','bad'));
              }
              dirty=true;
              if(dated)await saveDraft();
            }catch(e){errors.push('Image '+(i+1)+' · '+e.message)}
          }
        }finally{
          busy=controls.disabled=false;
          message.textContent=errors.join(' ')||'Review the suggested stacks against each screenshot. Add missing items manually.';
          recalculate();
        }
      };
      card.append(row(labeled('Container name',name),button('Remove container',()=>{
        if(!stacks.children.length||confirm('Remove this container and its stacks from this count?')){card.remove();dirty=true;recalculate()}
      })),row(labeled('Current load',load),labeled('Maximum capacity',limit)),
        ...stored?.complete?[]:[importGuide('Scan one container',
          'Open the container in SEED. Crop to its inventory panel with the load, capacity and black quantity badges visible. Upload sections of this container together or paste one at a time.',
          'Check suggested names and remove repeated stacks before finishing. PNG, JPEG or WebP · 8 MiB and 12 MP per image.'),
          row(labeled('Screenshots · one container',files),paste),hint,message,images],stacks,
        button('Add stack',()=>{addStack();dirty=true;recalculate()}));
      list.append(card);
      for(const item of record?.items||[])addStack(item,item.choices?.map(name=>({name})));
      recalculate();
    }
    if(imported){imported.containers.forEach(container);dirty=true}
    else if(stored)stored.containers.forEach(container);else container();
    function canSaveScan(){
      if(stored)return true;
      if(!tau.value||!tau.validity.valid){
        title.textContent=active.name+' · Enter a date to save this count';
        return false;
      }
      if(data.counts.some(c=>c.tau===tau.valueAsNumber)){
        title.textContent=active.name+' · Date already counted. Choose a new tau or open Count history.';
        return false;
      }
      return true;
    }
    async function saveDraft(){
      try{
        const saved=await post(path,{...scope,action:'saveCount',tau:tau.valueAsNumber,
          containers:read(),complete:false,revision:stored?.revision});
        stored={revision:saved.revision,complete:false};
        remove.hidden=false;
        year.disabled=within.disabled=tau.disabled=true;
        dirty=false;
        title.textContent=active.name+' · τ '+tau.value+' · Draft saved';
        status.textContent='';
      }catch(e){status.textContent='Draft not saved. '+e.message}
    }
    if(!stored?.complete){
      const guide=inventoryGuide(true,property),files=el('input'),message=note('');
      files.type='file';files.multiple=true;files.accept='image/png,image/jpeg,image/webp';
      const [paste,hint]=pasteControl(files,guide,true);
      guide.append(el('small','PNG, JPEG or WebP · 8 MiB and 12 MP per image. Keep up to 100 review images in a count.'),
        row(labeled('All Items screenshots',files),paste),hint,message,comparison);
      controls.insertBefore(guide,list);
      files.onchange=async()=>{
        const queue=[...files.files];files.value='';
        if(busy||!queue.length)return;
        const dated=canSaveScan();
        busy=controls.disabled=true;
        const errors=[];
        try{
          for(const [i,file] of queue.entries()){
            message.textContent='Reading list '+(i+1)+' of '+queue.length+'…';
            try{
              if(file.size>8*1024*1024)throw Error('Crop the list to 8 MiB or less.');
              const scan=await api(path+'/scan?'+new URLSearchParams({...scope,mode:'inventory'}),
                {method:'POST',body:file,signal:abort.signal});
              const existing=read(),names=new Set(existing.map(c=>c.name.toLowerCase()));
              if(!stored&&existing.length===1&&!existing[0].items.length&&!existing[0].previews.length&&
                  existing[0].name==='Container 1'&&Number.isNaN(existing[0].load)&&Number.isNaN(existing[0].capacity))list.replaceChildren();
              let added=0;
              for(const c of scan.containers){
                if(existing.some(r=>r.previews.includes(c.preview))){errors.push('Repeated panel skipped · '+c.name);continue}
                const overlap=existing.some(r=>r.reported!=null&&c.load!=null&&r.load===c.load&&
                  r.capacity===c.capacity&&(r.name===c.name||r.name.startsWith(c.name+' ')));
                if(overlap)errors.push('Possible overlap · '+c.name+' has the same load and capacity as an earlier scan. Check both before finishing.');
                let name=c.name,n=1;
                while(names.has(name.toLowerCase()))name=c.name+' '+(++n);
                names.add(name.toLowerCase());
                const items=c.items.map(m=>{
                  const [best,...others]=m.matches;
                  return {resource:best&&!others.some(x=>x.icon===best.icon)?best.name:'',
                    quantity:m.quantity,choices:m.matches.map(x=>x.name)};
                });
                container({...c,name,items,reported:scan.reported,previews:[c.preview]});
                added++;dirty=true;
              }
              if(scan.skipped)errors.push('Skipped '+scan.skipped+' stacks without a visible heading.');
              if(added&&dated)await saveDraft();
            }catch(e){errors.push('Image '+(i+1)+' · '+e.message)}
          }
        }finally{
          busy=controls.disabled=false;recalculate();
          message.textContent=errors.join(' ')||'Review each suggested container below. Remove any repeated rows.';
        }
      };
      dialog.onpaste=event=>{
        if(busy||event.defaultPrevented||guide.contains(event.target))return;
        const single=mode==='container'&&list.children.length===1;
        (single?list.firstChild:guide).onpaste(event);
      };
    }
    async function save(action,complete=false){
      if(busy)return;
      status.textContent='';
      if(action==='saveCount'){
        for(const field of controls.querySelectorAll('input')){
          if(!complete&&field.matches('.itemName,.stackQty')&&field.validity.valueMissing&&!field.validity.badInput)continue;
          if(!field.reportValidity())return;
        }
        if(complete&&!reviewed.checked){status.textContent='Review the counts and tick the confirmation box first.';return}
        if(!stored&&data.counts.some(c=>c.tau===tau.valueAsNumber)){status.textContent='This tau already has a count. Open it from Count history to make changes.';return}
      }else if(!confirm('Delete the saved count for τ '+tau.value+'? This cannot be undone.'))return;
      busy=controls.disabled=true;
      try{
        await post(path,{...scope,action,tau:tau.valueAsNumber,containers:read(),
          complete,revision:stored?.revision});
        close();await refreshBranch(active.id);
      }catch(e){status.textContent=e.message}
      finally{busy=controls.disabled=false}
    }
    const actions=row();
    if(!stored?.complete)actions.append(button('Save draft',()=>save('saveCount')));
    actions.append(button(stored?.complete?'Update count':'Finish count',()=>save('saveCount',true),'primary'));
    const remove=button('Delete count',()=>save('deleteCount'),'danger');
    remove.hidden=!stored;actions.append(remove);
    footer.append(verify,actions);
    dialog.showModal();
    if(initialFiles){
      const target=(mode==='container'?list:controls).querySelector('input[type=file]');
      target.files=initialFiles;
      target.dispatchEvent(new Event('change',{bubbles:true}));
      if(mode==='container')target.scrollIntoView({block:'center'});
    }
  }
}

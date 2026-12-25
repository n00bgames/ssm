'use strict';

function renderBranches(root,data,refreshBranch){
  const path='/api/stockpiles',scope={kind:'business',entity:data.entity};
  const active=data.branches.find(b=>b.id===data.branch);
  const panel=el('section',undefined,'panel branchPanel'),bar=row(el('h2','Branches · '+data.entity));
  const editPlace=el('div'),tabs=el('div',undefined,'row');
  root.replaceChildren(panel);
  panel.append(bar,editPlace,tabs);
  function edit(branch){
    const form=el('form',undefined,'row'),name=el('input'),location=el('input'),error=el('p','','bad');
    name.value=branch?.name||'';name.maxLength=128;name.required=true;
    location.value=branch?.location||'';location.maxLength=256;
    const save=el('button',branch?'Update branch':'Create branch','primary');
    form.append(labeled('Branch name',name),labeled('Location (optional)',location),save,
      button('Cancel',()=>editPlace.replaceChildren()));
    form.onsubmit=async e=>{
      e.preventDefault();save.disabled=true;
      try{
        const result=await post(path,{...scope,action:branch?'editBranch':'createBranch',name:name.value,
          location:location.value.trim(),branch:branch?.id,revision:branch?.revision});
        await refreshBranch(result.branch);
      }catch(e){error.textContent=e.message;save.disabled=false}
    };
    editPlace.replaceChildren(form,error);name.focus();
  }
  if(data.editable)bar.append(button('Add branch',()=>edit(null),'primary'));
  if(!active){
    panel.append(note(data.editable?'Create a branch to start counting stock. Each branch has its own containers, history and targets.':'No branches have been added yet.'));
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
    tr.append(el('td',name),el('td',fmt(total),'num'));
    for(const b of data.branches)tr.append(el('td',fmt(Object.hasOwn(b.stock,name)?b.stock[name]:null),'num'));
    body.append(tr);
  }
  head.append(header);matrix.append(head,body);wrap.append(matrix);all.append(wrap);
  const actions=row(el('strong',active.name),note(active.location||''));
  if(data.editable){
    actions.append(button('New count',()=>openCount(null),'primary'),button('Edit branch',()=>edit(active)));
    if(host)actions.append(button('Delete branch',async()=>{
      const answer=prompt('Permanently delete all counts and targets for this branch? Type “'+active.name+'” to confirm.');
      if(answer===null)return;
      await post(path,{...scope,action:'deleteBranch',branch:active.id,revision:active.revision,confirm:answer});
      await refreshBranch(null);
    },'danger'));
  }
  panel.append(all,actions);
  if(data.counts.length){
    const pick=el('select');
    for(const c of data.counts)option(pick,c.tau,'τ '+c.tau+(c.complete?' · Finished':' · Draft'));
    panel.append(row(labeled('Count history · all dates',pick),button('View containers',()=>openCount(Number(pick.value)))));
  }
  async function openCount(day){
    let stored=day==null?null:await api(path+'/count?'+new URLSearchParams({...scope,branch:active.id,tau:day}));
    if(!root.isConnected)return;
    const dialog=el('dialog',undefined,'stockEditor'),title=el('h2',active.name+' · '+(stored?'τ '+day:'New count'));
    const close=()=>dialog.close(),abort=new AbortController();
    const list=el('div'),footer=el('div',undefined,'stockFooter'),status=el('p','','bad'),summary=el('div');
    const tau=el('input'),editor=data.editable;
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
    document.body.append(dialog);
    if(!editor){
      for(const c of stored.containers){
        dialog.append(el('h3',c.name),note('Load '+(c.load??'—')+' / '+(c.capacity??'—')),
          c.items.length?table(c.items.map(x=>({Supply:x.resource,Quantity:x.quantity}))):note('Empty'));
      }
      dialog.showModal();return;
    }
    tau.type='number';tau.min=0;tau.max=1000000000;tau.required=true;tau.disabled=!!stored;
    tau.value=day??'';
    const year=el('input'),within=el('input');
    for(const field of [year,within]){field.type='number';field.disabled=!!stored}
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
    const controls=el('fieldset'),tools=row(labeled('Avesta year',year),labeled('Tau of year',within),
      labeled('Absolute tau',tau),button('Add container',()=>{container();dirty=true}));
    const reference=data.clocks.finance;
    controls.append(tools,note('Enter year and tau (1–24) or the absolute tau from reports.'+(reference!=null?' Latest finance report · τ '+Math.floor(reference/24)+'.':'')),
      note(stored?.complete?'Start a new count to scan more screenshots.':
        'Add each physical container once. Scans save a draft with review images for inventory editors. Finishing removes the images. Check overlapping sections and shared icons.'),list);
    const names=el('datalist');names.id='stockItems';
    const available=new Set(data.items.map(x=>x.resource));
    function addName(name){if(!available.has(name)){available.add(name);option(names,name,name)}}
    for(const name of available)option(names,name,name);
    api('/api/crafting').then(cat=>{if(dialog.isConnected&&cat?.items)for(const i of Object.values(cat.items))addName(i.name)}).catch(()=>{});
    dialog.append(controls,names,summary,status,footer);
    status.setAttribute('role','alert');
    const reviewed=el('input');reviewed.type='checkbox';
    const verify=el('label','I checked the items, quantities, loads and capacities for every container in this branch.');
    verify.prepend(reviewed);
    controls.oninput=()=>{dirty=true;recalculate()};
    function read(){
      return [...list.children].map(card=>({name:card.querySelector('.containerName').value.trim(),
        load:card.querySelector('.stockLoad').valueAsNumber,capacity:card.querySelector('.stockCapacity').valueAsNumber,
        previews:[...card.querySelectorAll('.stockShots img')].map(img=>img.preview),
        items:[...card.querySelectorAll('.stockStack')].map(block=>({
          choices:block.choices,
          resource:block.querySelector('.itemName').value.trim(),quantity:block.querySelector('.stackQty').valueAsNumber}))}));
    }
    function recalculate(){
      reviewed.checked=false;
      const items=new Map();
      for(const c of read())for(const i of c.items)if(i.resource&&Number.isInteger(i.quantity))
        items.set(i.resource,(items.get(i.resource)||0)+i.quantity);
      summary.replaceChildren(el('h3','Count preview · '+list.children.length+' containers'),
        note([...items].map(([name,n])=>name+' × '+fmt(n)).join('   ·   ')||'Enter the items and quantities in each container.'));
    }
    function container(record){
      const card=el('section',undefined,'panel'),name=el('input',undefined,'containerName'),
        stacks=el('div'),files=el('input'),message=note(''),images=el('div',undefined,'stockShots');
      name.value=record?.name||'Container '+(list.children.length+1);name.required=true;name.maxLength=128;
      const load=el('input',undefined,'stockLoad'),limit=el('input',undefined,'stockCapacity');
      for(const field of [load,limit]){
        field.type='number';field.min=field===load?0:1;field.max=1000000000;field.placeholder='Unknown';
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
        const fields=row(labeled('Item',supply),labeled('Units',qty),button('Remove',()=>{block.remove();dirty=true;recalculate()}));
        block.append(fields);
        if(suggestions.length){
          block.choices=suggestions.map(m=>m.name);
          const options=el('div',undefined,'row stockMatches');
          for(const m of suggestions){
            const choice=button(m.name,()=>{supply.value=m.name;dirty=true;recalculate()});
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
        if(!stored&&!tau.reportValidity()){status.textContent='Set the count date before scanning.';return}
        if(!stored&&data.counts.some(c=>c.tau===tau.valueAsNumber)){status.textContent='Open the existing count for this tau from Count history.';return}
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
              try{
                const saved=await post(path,{...scope,action:'saveCount',branch:active.id,tau:tau.valueAsNumber,
                  containers:read(),complete:false,revision:stored?.revision});
                stored={revision:saved.revision,complete:false};
                remove.hidden=false;
                year.disabled=within.disabled=tau.disabled=true;
                dirty=false;
                title.textContent=active.name+' · τ '+tau.value+' · Draft saved';
                status.textContent='';
              }catch(e){status.textContent='Draft not saved. '+e.message}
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
        ...stored?.complete?[]:[row(labeled('Screenshots · one container',files),paste),hint,message,images],stacks,
        button('Add stack',()=>{addStack();dirty=true;recalculate()}));
      list.append(card);
      for(const item of record?.items||[])addStack(item,item.choices?.map(name=>({name})));
      recalculate();
    }
    if(stored)stored.containers.forEach(container);else container();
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
        await post(path,{...scope,action,branch:active.id,tau:tau.valueAsNumber,containers:read(),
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
  }
}

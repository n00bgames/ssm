'use strict';

async function propertyPage(route,params){
  const page=$('properties'),endpoint='/api/properties';
  const {properties,branches}=await api(endpoint);
  if(route!==routeId)return;
  const lots=properties.filter(p=>p.kind==='lot'),buildings=properties.filter(p=>p.kind==='building');
  const branch=branches.find(b=>b.id===Number(params.get('branch')));
  const selected=properties.find(p=>p.id===(branch?.lot||Number(params.get('id'))));
  const kind=selected?.kind||(params.get('tab')==='buildings'?'building':'lot');
  const items=kind==='lot'?lots:buildings;
  const listPath='properties?tab='+kind+'s';
  const path=p=>'properties?tab='+p.kind+'s&id='+p.id;
  const lotOf=p=>lots.find(l=>l.id===p.lot);
  const children=p=>buildings.filter(b=>b.lot===p.id);
  const branchNames=p=>branches.filter(b=>p.branches.includes(b.id)).map(b=>b.name);
  const heading=el('section',undefined,'panel propertyHeading');
  const tabs=el('nav',undefined,'propertyTabs');
  tabs.setAttribute('aria-label','Property types');
  for(const [key,title,count] of [['lot','Lots',lots.length],['building','Buildings',buildings.length]]){
    const tab=link(title,'properties?tab='+key+'s');
    tab.append(el('span',count));
    if(kind===key)tab.setAttribute('aria-current','page');
    tabs.append(tab);
  }
  const bar=row(el('h2','Properties'));
  if(!selected)bar.append(button('Add '+kind,()=>editor(kind,null,null,branch),'primary'));
  heading.append(bar,tabs);
  page.replaceChildren(heading);
  if(selected){
    const summary=card(selected,true);
    page.append(summary);
    renderStockpiles(page,'property='+selected.id,selected);
    return;
  }
  if(params.has('id')||params.has('branch')&&!branch)heading.append(note('This property or branch is unavailable.'));
  if(branch&&!branch.lot)heading.append(note(branch.entity+' · '+branch.name+' has no lot. Add a lot or edit a business lot to link this branch.'));
  const search=el('input'),grid=el('div',undefined,'directoryGrid propertyGrid');
  search.type='search';search.placeholder='Search '+kind+'s and assignments';
  search.setAttribute('aria-label','Search '+kind+'s');
  if(items.length)heading.append(search);
  else heading.append(note(kind==='lot'?'Add a private residential lot or link a business lot to a branch. Each lot and building tracks its own storage.':
    'Add a building to a lot to track its own containers, counts and targets. You can also start with a private standalone building.'));
  page.append(grid);
  function filter(){
    const term=search.value.trim().toLowerCase();
    grid.replaceChildren();
    for(const p of items){
      if([p.name,p.location,p.society,p.cultivator,p.assigned,p.business,lotOf(p)?.name,...branchNames(p)]
          .some(v=>String(v||'').toLowerCase().includes(term)))grid.append(card(p,false));
    }
    if(items.length&&!grid.children.length)grid.append(note('No matching '+kind+'s.'));
  }
  search.oninput=filter;filter();

  function card(p,detail){
    const box=el('section',undefined,'panel propertyCard');
    if(detail)box.append(link('← All '+p.kind+'s',listPath,'entityLink'));
    const top=row(el('h3',p.name),el('span',p.business?'Business · '+(p.editable?'Editor':'View only'):'Residential · Private','propertyBadge'));
    box.append(top);
    if(p.location)box.append(note(p.location));
    const info=el('dl');
    function field(label,value){
      const cell=el('dd');
      cell.append(value||'Unassigned');
      info.append(el('dt',label),cell);
    }
    if(p.kind==='building'){
      const parent=lotOf(p);
      field('Lot',parent?link(parent.name,path(parent),'entityLink'):'Standalone');
    }
    if(p.business){
      field('Business',profileLink(p.business,'business'));
      field('Branches',branchNames(p).join(', '));
    }
    field('Seedling',p.assigned);
    field('Cultivator',p.cultivator);
    field('Society',p.society&&profileLink(p.society,'society'));
    if(p.kind==='lot'){
      const group=el('div',undefined,'propertyLinks');
      for(const child of children(p))group.append(link(child.name,path(child),'entityLink'));
      field('Buildings',group.childElementCount?group:'None yet');
    }
    box.append(info);
    const actions=row();
    if(!detail)actions.append(link('Stockpiles',path(p),'propertyOpen'));
    if(p.editable){
      actions.append(button('Edit '+p.kind,()=>editor(p.kind,p)));
      if(p.kind==='lot')actions.append(button('Add building',()=>editor('building',null,p)));
      if(detail&&(p.mine||host))actions.append(button('Delete '+p.kind,async()=>{
        if(children(p).length)throw Error('Move or detach buildings before deleting this lot.');
        const answer=prompt('This permanently deletes the '+p.kind+', its counts, drafts and targets. Type “'+p.name+'” to confirm.');
        if(answer===null)return;
        await post(endpoint,{action:'delete',id:p.id,revision:p.revision,confirm:answer});
        location.hash=listPath;
      },'danger'));
    }
    if(actions.childElementCount)box.append(actions);
    return box;
  }

  function editor(type,p=null,parent=null,preselect=null){
    const isLot=type==='lot',own=!p||p.mine,structural=own||host;
    const dlg=el('dialog',undefined,'propertyEditor'),form=el('form'),fields=el('div',undefined,'propertyFields');
    const title=(p?'Edit ':'Add ')+type;
    dlg.setAttribute('aria-label',title);
    dlg.onclose=()=>dlg.remove();
    dlg.append(el('h2',title),form);document.body.append(dlg);
    const input=(value='',max=256)=>{
      const x=el('input');x.value=value;x.maxLength=max;return x;
    };
    const name=input(p?.name,128),locationField=input(p?.location),society=input(p?.society??parent?.society);
    const cultivator=input(p?.cultivator??(parent?.mine?parent.cultivator:''),100);
    name.required=true;locationField.placeholder='Address or landmark';
    function suggest(field,id,values){
      const list=el('datalist');list.id=id;
      for(const v of new Set(values))if(v)option(list,v,v);
      field.setAttribute('list',id);form.append(list);
    }
    suggest(society,'propertySocieties',profiles.directory.filter(d=>d.kind==='society').map(d=>d.entity));
    suggest(cultivator,'propertyCultivators',profiles.cultivators);
    const seedling=el('select'),usage=el('select'),lot=el('select'),business=el('select');
    option(seedling,'','Unassigned');
    if(own){
      for(const s of profiles.seedlings)option(seedling,s.id,s.profile.name+(s.profile.cultivator?' · '+s.profile.cultivator:''));
      seedling.value=p?.seedling??parent?.seedling??'';
    }else{
      if(p.assigned)option(seedling,'existing',p.assigned);
      seedling.value=p.assigned?'existing':'';
      seedling.disabled=cultivator.disabled=true;
    }
    seedling.onchange=()=>{
      const s=profiles.seedlings.find(s=>s.id===Number(seedling.value))?.profile;
      if(s?.cultivator)cultivator.value=s.cultivator;
      if(s?.society)society.value=s.society;
    };
    fields.append(labeled(isLot?'Lot name':'Building name',name),labeled('Location',locationField));
    const links=el('div',undefined,'propertyBranches'),sharing=note('');
    const choices=el('div',undefined,'propertyChoices');
    if(isLot){
      for(const label of ['Residential','Business'])option(usage,label,label);
      usage.value=p?.business||preselect?'Business':'Residential';
      const locked=!structural||!!(p&&children(p).length);
      usage.disabled=business.disabled=locked;
      fields.append(labeled('Lot use',usage));
      const allowed=branches.filter(b=>b.editable&&(!b.lot||b.lot===p?.id));
      option(business,'','Choose a business');
      for(const entity of new Set(allowed.map(b=>b.entity)))option(business,entity,entity);
      business.value=p?.business||preselect?.entity||'';
      links.append(labeled('Business',business),choices);
      function updateBranches(){
        choices.replaceChildren();
        for(const b of allowed.filter(b=>b.entity===business.value)){
          const tick=el('input');tick.type='checkbox';tick.value=b.id;
          tick.checked=p?.branches.includes(b.id)||preselect?.id===b.id;tick.disabled=!structural;
          const label=el('label',b.name);label.prepend(tick);choices.append(label);
        }
        if(!allowed.length)choices.append(note('No unlinked branches available. Create a branch in Businesses or ask for stock permissions.'));
      }
      business.onchange=updateBranches;updateBranches();
      if(locked)links.append(note(structural?'Move or detach buildings before changing businesses.':'The owner or Host can change branch links.'));
    }else{
      option(lot,'','Standalone · private');
      for(const l of lots.filter(l=>l.editable))option(lot,l.id,l.name+' · '+(l.business||'Private'));
      lot.value=p?.lot??parent?.id??'';lot.disabled=!structural;
      fields.append(labeled('Parent lot',lot));
    }
    fields.append(labeled('Seedling',seedling),labeled('Cultivator',cultivator),labeled('Society',society));
    const selectedLot=()=>lots.find(l=>l.id===Number(lot.value));
    const shared=()=>isLot?usage.value==='Business':!!selectedLot()?.business;
    function accessHint(){
      links.hidden=!isLot||!shared();
      sharing.textContent=shared()?'Business report viewers can see the assignments and finished counts. Stock editors can manage storage and drafts.':
        'Only your account can see this '+type+' and its storage.';
    }
    usage.onchange=accessHint;
    lot.onchange=()=>{
      const l=selectedLot();
      if(!p&&l){seedling.value=l.seedling??'';cultivator.value=l.mine?l.cultivator:'';society.value=l.society}
      accessHint();
    };
    accessHint();
    const error=el('p','','bad'),save=el('button','Save '+type,'primary');
    error.role='alert';save.type='submit';
    form.append(fields,links,sharing,error,row(save,button('Cancel',()=>dlg.close())));
    form.onsubmit=async event=>{
      event.preventDefault();
      const ids=isLot&&shared()?[...choices.querySelectorAll('input:checked')].map(x=>Number(x.value)):[];
      if(isLot&&shared()&&!ids.length){error.textContent='Choose a business and at least one branch.';return}
      const nextBusiness=shared()?(isLot?business.value:selectedLot().business):null;
      if(p&&p.business!==nextBusiness&&!confirm('Change who can access this '+type+' and its full stock history?'))return;
      save.disabled=true;
      try{
        const result=await post(endpoint,{action:'save',kind:type,id:p?.id,revision:p?.revision,
          name:name.value,location:locationField.value,usage:usage.value,lot:Number(lot.value)||null,
          branches:ids,seedling:Number(seedling.value)||null,cultivator:cultivator.value,society:society.value});
        dlg.close();
        const dest=path({kind:type,id:result.id});
        if(location.hash==='#'+dest)await refresh();else location.hash=dest;
      }catch(e){error.textContent=e.message;save.disabled=false}
    };
    dlg.showModal();name.focus();
  }
}

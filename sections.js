'use strict';

let profiles, owners, current, preferred, host, routeId=0;
state.request=0;
const sections=[...$('sections').querySelectorAll('a')];
const groupFields={
  businesses:['business','role'], skills:['skill','level'], perks:['perk','effect'],
  preferences:['preference','details'], relationships:['name','relationship'],
  jobs:['job','employer'], schedules:['activity','day','start','end']
};
const photoHint='PNG, JPEG or WebP · up to 5 MiB and 16 megapixels';
const picture=(type,extra={})=>'/api/picture?'+new URLSearchParams({type,...extra});
const note=text=>el('p',text,'muted');
const row=(...children)=>{
  const box=el('div',undefined,'row');
  box.append(...children);
  return box;
};
function button(text,action,cls){
  const b=el('button',text,cls);
  b.type='button';
  b.onclick=async()=>{
    b.disabled=true;
    try{await action()}catch(e){problem(e);$('problem').scrollIntoView({block:'center'})}
    finally{b.disabled=false}
  };
  return b;
}
function link(text,page,cls){
  const a=el('a',text,cls);
  a.href='#'+page;
  return a;
}
function labeled(title,input){
  const label=el('label',title,'grow');
  label.append(input);
  return label;
}
function photo(name,url){
  const box=el('span',undefined,'photo');
  if(url){
    const img=el('img');
    img.alt='';img.loading='lazy';img.src=url;
    box.append(img);
  }else box.textContent=Array.from(name)[0]?.toUpperCase()||'+';
  return box;
}
function imageInput(){
  const input=el('input');
  input.type='file';
  input.accept='image/png,image/jpeg,image/webp';
  return input;
}
function checkFile(file){
  if(!file||file.size>5*1024*1024)throw Error('Choose an image up to 5 MiB.');
}
function uploader(type,existing,extra={},manualName){
  const input=imageInput();
  const upload=button('Upload',async()=>{
    const file=input.files[0];
    checkFile(file);
    if(manualName)extra.entity=manualName.value.trim();
    await api(picture(type,extra),{method:'POST',body:file});
    await refresh();
  },'primary');
  const box=row(labeled(type==='avatar'?'User image':'Society logo',input),upload);
  if(existing)box.append(button('Remove image',async()=>{
    if(!confirm('Remove this image?'))return;
    await post(picture(type,extra).replace('/picture?', '/picture/remove?'));
    await refresh();
  }));
  box.classList.add('uploader');
  return box;
}
function dashboard(){
  const main=$('dashboard'), counts=el('div',undefined,'counts');
  const categories=[['societies',profiles.societies],['businesses',profiles.businesses],['seedlings',profiles.seedlings]];
  for(const [key,items] of categories){
    const tile=link('',key,'metric');
    tile.append(el('span',labelFor(key)),el('strong',fmt(items.length)),el('span','↗','arrow'));
    counts.append(tile);
  }
  main.replaceChildren(el('h2','Dashboard'),counts);
  const columns=el('div',undefined,'columns'), reports=el('div'), roster=el('div');
  for(const e of state.allEntities){
    const society=e.entity_kind==='society';
    const item=link('',society?'societies':'businesses','entry');
    const logo=society&&profiles.societies.find(s=>s.name===e.entity)?.logo;
    const desc=el('div');
    desc.append(el('strong',e.entity),el('small',labelFor(e.entity_kind)+' · '+e.reports+
      (e.reports===1?' report':' reports')+' · through τ '+Math.floor(e.last_hour/24)));
    item.append(photo(e.entity,logo&&picture('society',{entity:e.entity})),desc,el('span','→'));
    item.onclick=()=>{preferred=e.entity};
    reports.append(item);
  }
  if(!state.allEntities.length)reports.append(note('Reports you can view will appear here. Open Societies or Businesses to manage imports.'));
  for(const s of profiles.seedlings.slice(0,6)){
    const item=link('','seedlings','entry');
    item.append(seedPhoto(s),el('strong',s.profile.name),el('span','→'));
    roster.append(item);
  }
  if(!profiles.seedlings.length)roster.append(note('Save portraits, skills and schedules for your Seedlings.'));
  roster.append(link('Open Seedlings →','seedlings','more'));
  columns.append(panel('Report library',reports),panel('My Seedlings',roster));
  main.append(columns);
}
function account(){
  const box=el('section',undefined,'panel');
  const text=el('div');
  text.append(el('strong',session.user.username),el('small',[labelFor(session.user.role),profiles.email].filter(Boolean).join(' · ')));
  const name=session.user.username;
  box.append(row(photo(name,profiles.avatar&&picture('avatar')),text),
    note('Upload an image or choose “Use as user image” on a Seedling portrait. '+photoHint+'.'),
    uploader('avatar',profiles.avatar));
  $('user').replaceChildren(el('h2','User'),box,link('Change password in Settings →','settings'));
}
function businessOwner(name){
  const field=el('input'), select=el('select');
  field.maxLength=256;
  option(select,'','Unassigned');
  for(const a of owners.accounts){
    option(select,a.id,a.username+(a.enabled?'':' (disabled)'));
    select.lastChild.disabled=!a.enabled;
  }
  select.value=name&&Object.hasOwn(owners.links,name)?owners.links[name]||'':'';
  const form=row();
  if(!name)form.append(labeled('Business name',field));
  form.append(labeled('Owner',select),button(name?'Save owner':'Add business',async()=>{
    if(!name&&!select.value)throw Error('Choose an owner for this business.');
    const entity=name||field.value.trim();
    if(!name&&profiles.businesses.some(b=>b.name===entity))throw Error('Edit this business in the list below.');
    await post('/api/admin/owners',{entity,owner:Number(select.value)||null});
    await refresh();
  }));
  return form;
}
function businessCard(b,box){
  if(host)box.append(businessOwner(b.name));
  if(b.edit){
    const society=el('select');
    if(b.restricted)option(society,'?','Current society is restricted');
    option(society,'','No society');
    for(const [i,s] of profiles.societies.entries()){
      option(society,i,s.name);
      if(s.name===b.society)society.value=i;
    }
    box.append(row(labeled('Society',society),button('Save society',async()=>{
      if(society.value==='?')return;
      await post('/api/business/society',{entity:b.name,society:profiles.societies[society.value]?.name||null});
      await refresh();
    })));
    if(!profiles.societies.length)box.append(note(host?'Add a society first.':'Ask the Host to list a society for assignment.'));
  }else if(b.society)box.append(note('Society · '+b.society));
  const team=profiles.seedlings.filter(s=>s.profile.businesses.some(item=>item.business===b.name));
  if(b.mine)box.append(link('My Seedlings · '+team.length,'seedlings','more'));
}
function directory(kind){
  const society=kind==='society', items=profiles[current], top=$('directoryTop');
  top.replaceChildren(el('h2',labelFor(current)));
  const grid=el('div',undefined,'directoryGrid');
  if(host){
    const add=el('details',undefined,'panel add');
    add.append(el('summary',society?'Upload a new society logo':'Add a business'));
    if(society){
      const name=el('input');name.maxLength=256;
      add.append(note(photoHint),labeled('Exact society name',name),uploader('society',false,{},name));
    }else add.append(note('Ownership allows society assignment and Seedling links. Grant report access separately in Settings.'),businessOwner());
    top.append(add);
  }
  $('importNames').replaceChildren();
  for(const item of items){
    option($('importNames'),item.name,item.name);
    const box=el('section',undefined,'panel'), heading=el('div',undefined,'entry');
    heading.append(photo(item.name,item.logo&&picture('society',{entity:item.name})),el('strong',item.name));
    if(item.mine)heading.append(el('small','Yours','good'));
    const index=state.entities.findIndex(e=>e.entity===item.name);
    if(index>=0)heading.append(button('Reports',()=>{
      $('entity').value=index;
      $('entityName').value=item.name;
      $('rangePanel').scrollIntoView();
      return load();
    }));
    box.append(heading);
    if(!society)businessCard(item,box);
    else if(item.edit)box.append(uploader('society',item.logo,{entity:item.name}),el('small',photoHint));
    grid.append(box);
  }
  if(items.length)top.append(grid);
  else if(!host)top.append(note('No '+current+' are linked to your account. Contact the Host for access.'));
}
function reportPage(kind,prefer){
  state.entities=state.allEntities.filter(e=>e.entity_kind===kind);
  directory(kind);
  $('entity').replaceChildren();
  $('postTarget').replaceChildren();
  for(const [index,target] of session.postTargets.entries()){
    if(target.kind===kind)option($('postTarget'),index,target.entity);
  }
  show('importPanel',host||$('postTarget').options.length>0);
  show('nameField',host);show('kindField',false);show('postField',!host);
  $('kind').value=kind;
  $('entityName').placeholder=labelFor(kind)+' name';
  $('entityName').value=prefer||'';
  state.entities.forEach((e,i)=>{
    option($('entity'),i,e.entity);
    if(e.entity===prefer)$('entity').value=i;
  });
  state.tab='Overview';
  for(const tab of $('tabs').children){
    tab.hidden=kind==='business'&&tabs.slice(2,5).includes(tab.textContent);
  }
  show('reports',true);
  show('rangePanel',state.entities.length>0);
  load();
}
async function showcaseSettings(id){
  const box=$('showcaseChoices');
  box.replaceChildren(note('Loading metrics…'));
  const data=await api('/api/admin/showcase');
  if(routeId!==id)return;
  box.replaceChildren();
  for(const target of data.choices){
    const entry=el('details'), title=el('summary'), grid=el('div',undefined,'options');
    const heading=()=>{title.textContent=target.entity+' · '+labelFor(target.kind)+' · '+
      (target.selected.length?target.selected.length+' public':'Off')};
    heading();
    for(const [key,value] of Object.entries(target.values)){
      const pick=el('input');
      pick.type='checkbox';pick.value=key;pick.checked=target.selected.includes(key);
      const label=el('label',undefined,'check');
      label.append(pick,el('span',data.labels[key]),el('strong',fmt(value)));
      grid.append(label);
    }
    const status=el('small');status.role='status';
    async function save(metrics){
      await post('/api/admin/showcase',{kind:target.kind,entity:target.entity,metrics});
      target.selected=metrics;
      heading();
      for(const input of grid.querySelectorAll('input'))input.checked=metrics.includes(input.value);
      status.textContent=metrics.length?'Saved to sign-in page.':'Removed from sign-in page.';
    }
    entry.append(title,grid,row(button('Save public metrics',()=>save([...grid.querySelectorAll(':checked')].map(c=>c.value)),'primary'),
      button('Remove from showcase',()=>save([])),status));
    box.append(entry);
  }
  if(!data.choices.length)box.append(note('Import reports to choose metrics.'));
}

function seedPhoto(s){
  return photo(s.profile.name,s.portrait&&picture('seedling',{id:s.id}));
}
function exportProfile(s){
  const url=URL.createObjectURL(new Blob([JSON.stringify(s.profile)],{type:'application/json'}));
  const a=el('a');a.href=url;a.download=s.profile.name+'.json';a.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
}
function roster(){
  const page=$('seedlings'), grid=el('div',undefined,'directoryGrid');
  const input=el('input');input.type='file';input.accept='.json,application/json';
  input.onchange=async()=>{
    try{
      const file=input.files[0];
      if(!file)return;
      if(file.size>128*1024)throw Error('Choose an SSM profile up to 128 KiB.');
      const data=JSON.parse(await file.text());
      await post('/api/seedlings',{profile:data});
      await refresh();
    }catch(e){problem(e)}finally{input.value=''}
  };
  const add=button('+ New Seedling',()=>editSeedling(),'primary');
  page.replaceChildren(el('h2','Seedlings'),row(add,button('Import SSM profile (.json)',()=>input.click())),
    note('Only you can access these profiles. JSON exports include profile details and business names. Portraits are stored separately.'));
  const owned=profiles.businesses.filter(b=>b.mine);
  const businessList=el('div');
  for(const b of owned){
    const team=profiles.seedlings.flatMap(s=>s.profile.businesses.filter(t=>t.business===b.name)
      .map(t=>[s.profile.name,t.role].filter(Boolean).join(' · ')));
    const item=el('div',undefined,'entry');
    item.append(el('strong',b.name),el('small',b.society||''),
      el('span',team.join(', ')||'No Seedlings assigned'),
      button('Assign Seedling',()=>chooseSeedling(b.name)));
    businessList.append(item);
  }
  if(!owned.length)businessList.append(note('Ask the Host to link a business to your account. You can then assign Seedlings and record their roles here.'));
  businessList.append(link('Manage businesses →','businesses','more'));
  page.append(panel('My businesses',businessList));
  for(const s of profiles.seedlings){
    const p=s.profile, card=el('section',undefined,'panel'), intro=el('div');
    intro.append(el('strong',p.name),el('small',[p.age!=null?'Age '+p.age:'',p.stage,p.society].filter(Boolean).join(' · ')));
    card.append(row(seedPhoto(s),intro));
    for(const [key,fields] of Object.entries(groupFields)){
      if(!p[key].length)continue;
      const details=el('details');
      details.append(el('summary',labelFor(key)+' · '+p[key].length));
      for(const item of p[key])details.append(note(fields.map(f=>item[f]).filter(Boolean).join(' · ')));
      card.append(details);
    }
    if(p.notes)card.append(el('p',p.notes,'message'));
    const actions=row(button('Edit',()=>editSeedling(s),'primary'),button('Export JSON',()=>exportProfile(s)));
    if(s.portrait)actions.append(button('Use as user image',async()=>{
      const response=await fetch(picture('seedling',{id:s.id}));
      if(!response.ok)throw Error('Portrait unavailable.');
      await api(picture('avatar'),{method:'POST',body:await response.blob()});
      location.hash='user';
    }));
    actions.append(button('Delete',async()=>{
      if(!confirm('Delete '+p.name+' and its portrait?'))return;
      await post('/api/seedlings/delete',{id:s.id});
      await refresh();
    },'bad'));
    card.append(actions);grid.append(card);
  }
  page.append(grid);
}
function chooseSeedling(business){
  const dialog=$('editor'), title=el('h2','Assign to '+business);
  title.id='editorTitle';
  dialog.replaceChildren(title);
  for(const s of profiles.seedlings){
    if(!s.profile.businesses.some(b=>b.business===business)){
      dialog.append(button(s.profile.name,()=>{dialog.close();editSeedling(s,business)}));
    }
  }
  dialog.append(button('+ New Seedling',()=>{dialog.close();editSeedling(null,business)},'primary'),
    button('Cancel',()=>dialog.close()));
  dialog.showModal();
}
function groupEditor(key,fields,entries,profile){
  const box=el('section',undefined,'group'), list=el('div');
  const available=profiles.businesses.filter(b=>b.mine).map(b=>b.name);
  function add(entry={}){
    const line=row();
    for(const [index,name] of fields.entries()){
      const control=el(name==='business'?'select':'input');
      if(name==='business'){
        option(control,'','Choose a business');
        for(const item of available)option(control,item,item);
        if(entry.business&&!available.includes(entry.business))option(control,entry.business,entry.business+' (past)');
      }else control.maxLength=256;
      control.value=entry[name]||'';
      control.required=index===0;
      line.append(labeled(labelFor(name),control));
    }
    const remove=button('×',()=>line.remove());
    remove.setAttribute('aria-label','Remove '+fields[0]);
    line.append(remove);
    list.append(line);
  }
  const more=button('+ Add '+fields[0],()=>add());
  if(key==='relationships')more.textContent='+ Add relationship';
  if(key==='businesses'&&!available.length){
    more.disabled=true;
    list.append(note('A Host can link a business to your account in Businesses.'));
  }
  box.append(row(el('h3',labelFor(key)),more),list);
  for(const entry of entries)add(entry);
  function collect(){
    profile[key]=[...list.querySelectorAll('.row')].map(line=>{
      const controls=line.querySelectorAll('input,select');
      return Object.fromEntries(fields.map((field,i)=>[field,controls[i].value]));
    });
  }
  return {box,collect};
}
function toBase64(file){
  return new Promise((resolve,reject)=>{
    const reader=new FileReader();
    reader.onerror=()=>reject(Error('Could not read the portrait.'));
    reader.onload=()=>resolve(reader.result.split(',')[1]);
    reader.readAsDataURL(file);
  });
}
function editSeedling(s,business){
  const dialog=$('editor'), form=el('form'), p=s?.profile||{}, profile={};
  const title=el('h2',s?'Edit Seedling':'New Seedling');
  title.id='editorTitle';
  const file=imageInput(), preview=el('div'), fields={};
  let clear=false,url;
  if(s?.portrait)preview.append(seedPhoto(s));
  file.onchange=()=>{
    if(url)URL.revokeObjectURL(url);
    preview.replaceChildren();
    if(file.files[0]){
      url=URL.createObjectURL(file.files[0]);
      preview.append(photo('',url));clear=false;
    }else if(s?.portrait&&!clear)preview.append(seedPhoto(s));
  };
  const remove=button('Clear portrait',()=>{file.value='';clear=true;file.onchange()});
  form.append(title,row(preview,labeled('Portrait',file),remove),el('small',photoHint));
  const basic=el('div',undefined,'options');
  for(const [key,label,limit] of [['name','Name',100],['age','Age'],['stage','Stage of life',80],['society','Society',256],['notes','Notes',4000]]){
    const control=fields[key]=el(key==='notes'?'textarea':'input');
    if(key==='age'){control.type='number';control.step='any';control.min=0}
    else control.maxLength=limit;
    if(key==='name')control.required=true;
    control.value=p[key]??'';
    basic.append(labeled(label,control));
  }
  form.append(basic);
  const groups=[];
  for(const [key,keys] of Object.entries(groupFields)){
    const entries=[...(p[key]||[])];
    if(key==='businesses'&&business)entries.push({business});
    const group=groupEditor(key,keys,entries,profile);
    form.append(group.box);groups.push(group);
  }
  const save=el('button','Save Seedling','primary'), error=el('span','','bad');
  error.role='alert';
  const actions=row(save,button('Cancel',()=>dialog.close()),error);
  actions.classList.add('saveBar');form.append(actions);
  form.onsubmit=async event=>{
    event.preventDefault();save.disabled=true;
    try{
      for(const [key,control] of Object.entries(fields))profile[key]=control.value;
      profile.age=profile.age===''?null:Number(profile.age);
      for(const group of groups)group.collect();
      const data={id:s?.id,profile}, selected=file.files[0];
      if(selected){checkFile(selected);data.portrait=await toBase64(selected)}
      else if(clear)data.portrait=null;
      await post('/api/seedlings',data);
      dialog.close();
      refresh().catch(problem);
    }catch(e){error.textContent=e.message}
    finally{save.disabled=false}
  };
  dialog.replaceChildren(form);
  dialog.onclose=()=>{if(url)URL.revokeObjectURL(url)};
  dialog.showModal();fields.name.focus();dialog.scrollTop=0;
}

async function refresh(name,kind){
  const id=++routeId;
  const active=sections.find(a=>a.hash===location.hash)||sections[0];
  const next=active.hash.slice(1), changed=next!==current;
  current=next;
  $('problem').textContent='';
  ++state.request;
  if(changed){
    $('directory').hidden=true;
    window.scrollTo(0,0);
    $('start').value=$('end').value=$('files').value='';
    $('notice').textContent='Use the same entity name for overlapping reports.';
    $('passwordForm').reset();$('assignedPassword').value='';
    state.rawQuery='';state.rawTable='';
    if($('editor').open)$('editor').close();
  }
  for(const a of sections){
    if(a===active)a.setAttribute('aria-current','page');
    else a.removeAttribute('aria-current');
  }
  const directoryKind={businesses:'business',societies:'society'}[current];
  document.title=active.textContent+' · SSM';
  for(const key of ['dashboard','directory','settings','user','seedlings']){
    $(key).hidden=key!==current;
  }
  const result=await Promise.all([api('/api/profiles'),api('/api/entities'),
    host&&current==='businesses'?api('/api/admin/owners'):null]);
  if(id!==routeId)return;
  [profiles,state.allEntities,owners]=result;
  $('mini').replaceChildren(photo(session.user.username,profiles.avatar&&picture('avatar')));
  if(directoryKind){
    $('directory').hidden=false;
    reportPage(directoryKind,kind===directoryKind?name:preferred);
  }
  else if(current==='dashboard')dashboard();
  else if(current==='user')account();
  else if(current==='seedlings')roster();
  else if(host){
    $('showcasePanel').hidden=false;
    await showcaseSettings(id);
  }
  preferred=undefined;
}
async function start(){
  session=await api('/api/session');
  if(!session.user)return location.replace('/');
  host=session.user.role==='host';
  $('signedIn').textContent=session.user.username+' · '+labelFor(session.user.role);
  show('accountBar',true);show('adminToggle',host);show('updateToggle',host);
  window.addEventListener('hashchange',()=>refresh().catch(problem));
  await refresh();
}
start().catch(problem);

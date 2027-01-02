'use strict';

let profiles, owners, current, preferred, host, profileCatalog, routeId=0;
state.request=0;
const sections=[...$('sections').querySelectorAll('a')].filter(a=>!demoMode||a.hash!=='#settings');
const groupFields={
  businesses:['business','role'], skills:['skill','level'], perks:['perk','effect'],
  preferences:['preference','details'], relationships:['name','relationship'],
  jobs:['job','employer'], schedules:['activity','day','start','end']
};
const photoHint='PNG, JPEG or WebP · up to 5 MiB and 16 megapixels';
const picture=(type,extra={})=>'/api/picture?'+new URLSearchParams({type,...extra});
const note=text=>el('p',text,'muted');
function importGuide(title,instructions,detail){
  const guide=el('aside',undefined,'scanGuide importGuide');
  guide.append(el('strong',title),note(instructions));
  if(detail)guide.append(el('small',detail));
  return guide;
}
function reportGuides(kind){
  const society=kind==='society',label=society?'society':'business';
  const finance=importGuide(labelFor(kind)+' finance',
    'Export the finance ZIP for this '+label+' in SEED to import balances, income, spending and transactions.');
  $('reportGuides').replaceChildren(finance);
  if(society){
    $('reportGuides').append(importGuide('Society statistics',
      'Export the statistics ZIP for the same society to import population, skills, resource activity and stock snapshots.'));
  }else{
    finance.append(el('small','For branch counts and production, use the Stockpiles and Production tabs. Statistics ZIPs belong under Societies.'));
  }
  $('zipLabel').textContent=society?'Finance or statistics ZIPs':'Finance ZIPs';
}

function importDestination(names,kind,preferred){
  const input=$('entityName'),list=$('importNames'),toggle=$('showNames');
  const plural=kind==='business'?'businesses':'societies';
  const options=[...new Set(names)].sort((a,b)=>a.localeCompare(b,undefined,{numeric:true}));
  let active=-1;
  $('destinationLabel').textContent=labelFor(kind)+' name';
  input.placeholder=host?'Search or enter a new name':'Search your '+plural;
  toggle.setAttribute('aria-label','Show existing '+plural);
  function expanded(open){
    list.hidden=!open;
    for(const node of [input,toggle])node.setAttribute('aria-expanded',open);
    input.removeAttribute('aria-activedescendant');
    active=-1;
  }
  function select(name){
    input.value=name;
    input.focus({preventScroll:true});
    expanded(false);
  }
  function showMatches(filter=''){
    const query=filter.trim().toLowerCase();
    list.replaceChildren();
    for(const name of options){
      if(!name.toLowerCase().includes(query))continue;
      const option=el('div',name);
      option.role='option';option.id='destination-'+list.childElementCount;
      option.setAttribute('aria-selected','false');
      option.onclick=()=>select(name);
      list.append(option);
    }
    if(!list.childElementCount){
      const empty=el('div',host?'No matches. Enter the full name to create a new '+kind+'.':'No matching '+plural+'.','muted');
      empty.role='option';empty.setAttribute('aria-disabled','true');list.append(empty);
    }
    expanded(true);
  }
  expanded(false);
  input.value=options.includes(preferred)?preferred:!host&&options.length===1?options[0]:'';
  input.onfocus=()=>{showMatches();input.select()};
  input.onclick=()=>{if(list.hidden)showMatches()};
  input.oninput=()=>showMatches(input.value);
  input.onblur=()=>expanded(false);
  list.onmousedown=toggle.onmousedown=e=>e.preventDefault();
  toggle.onclick=()=>{
    if(!list.hidden){expanded(false);return}
    input.focus();showMatches();
  };
  input.onkeydown=e=>{
    if(e.key==='Escape'){expanded(false);return}
    if(e.key==='Enter'&&active>=0){e.preventDefault();select(list.children[active].textContent);return}
    if(!['ArrowUp','ArrowDown'].includes(e.key))return;
    e.preventDefault();
    if(list.hidden)showMatches();
    if(list.firstChild.hasAttribute('aria-disabled'))return;
    if(active>=0)list.children[active].setAttribute('aria-selected','false');
    const n=list.children.length;
    active=e.key==='ArrowDown'?(active+1)%n:active<=0?n-1:active-1;
    const item=list.children[active];
    item.setAttribute('aria-selected','true');
    input.setAttribute('aria-activedescendant',item.id);
    item.scrollIntoView({block:'nearest'});
  };
  $('import').onclick=async()=>{
    const files=[...$('files').files],notice=$('notice'),name=input.value.trim();
    if(!name||(!host&&!options.includes(name))){
      notice.textContent=host?'Enter a '+kind+' name.':'Choose an authorized '+kind+' from the list.';
      input.focus();return;
    }
    if(!files.length){notice.textContent='Choose at least one ZIP.';return}
    const results=[],route=routeId;
    $('import').disabled=true;
    try{
      for(const file of files){
        try{
          const q=new URLSearchParams({entity:name,kind,filename:file.name});
          const result=await api('/api/import?'+q,{method:'POST',body:file});
          results.push(file.name+': '+result.status+(result.warnings?.length?' — '+result.warnings.join('; '):''));
        }catch(error){results.push(file.name+': '+error.message)}
        if(route===routeId)notice.textContent=results.join('\n');
      }
      if(route===routeId)await refresh(name,kind);
    }catch(error){problem(error)}
    finally{$('import').disabled=false}
  };
}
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
function profileLink(text,kind){
  const name=String(text||'').trim();
  const candidates=profiles.directory.filter(e=>e.kind===kind);
  let match=candidates.find(e=>e.entity===name);
  if(!match){
    const folded=candidates.filter(e=>e.entity.toLowerCase()===name.toLowerCase());
    if(folded.length===1)match=folded[0];
  }
  if(!match)return el('span',text);
  const section=kind==='society'?'societies':'businesses';
  return link(text,section+'?'+new URLSearchParams({profile:match.entity}),'entityLink');
}
async function showEntityProfile(id,section,kind,entity){
  const page=$('entityProfile');
  page.hidden=false;
  const back=link('← '+labelFor(section),section,'more');
  page.replaceChildren(back,note('Loading profile…'));
  try{
    const data=await api('/api/entity-profile?'+new URLSearchParams({kind,entity}));
    if(id!==routeId)return;
    document.title=data.entity+' · '+labelFor(kind)+' · SSM';
    const header=el('div',undefined,'profileTitle'), text=el('div');
    text.append(el('small',labelFor(kind)+' profile'),el('h2',data.entity));
    header.append(photo(data.entity,data.logo&&picture(kind,{entity:data.entity})),text);
    const body=el('section',undefined,'panel');
    body.append(header);
    if(data.metrics.length){
      body.append(cards(data.metrics.map(m=>[m.label,m.value])));
    }else body.append(note('The Host hasn’t shared any metrics for this '+kind+' yet.'));
    page.replaceChildren(back,body);
  }catch(e){
    if(id===routeId)page.replaceChildren(back,el('p',e.message,'bad'));
  }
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
    img.alt='';img.loading='lazy';img.src=scopedUrl(url);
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
function pasteControl(input,area,scan=false){
  const status=el('small');
  status.role='status';
  function choose(file){
    if(!scan)checkFile(file);
    const transfer=new DataTransfer();
    transfer.items.add(new File([file],'pasted.'+file.type.split('/')[1],{type:file.type}));
    input.files=transfer.files;
    input.dispatchEvent(new Event('change',{bubbles:true}));
    status.textContent=scan?'':'Image pasted. Review before submitting.';
  }
  const paste=button('Paste image',async()=>{
    try{
      if(!navigator.clipboard?.read)throw Error();
      const items=await navigator.clipboard.read();
      for(const item of items){
        const type=item.types.find(t=>['image/png','image/jpeg','image/webp'].includes(t));
        if(type){choose(await item.getType(type));return}
      }
      status.textContent='Copy a PNG, JPEG or WebP image first.';
    }catch{
      status.textContent='Focus Paste image and press Ctrl+V or ⌘V, or choose a file.';
      paste.disabled=false;paste.focus();
    }
  });
  area.onpaste=event=>{
    const image=[...event.clipboardData.files].find(f=>f.type.startsWith('image/'));
    if(!image)return;
    event.preventDefault();
    try{choose(image)}catch(e){status.textContent=e.message}
  };
  input.addEventListener('change',()=>{status.textContent=''});
  paste.title='Click to read an image or focus here and press Ctrl+V / ⌘V';
  return [paste,status];
}
function imageStatus(kind,target){
  const state=profiles.submissions.find(r=>r.kind===kind&&r.target===String(target));
  return state?el('small',state.pending?'Awaiting Host review':'Image declined. Choose another image.',
    state.pending?'pending':'bad'):null;
}
async function imageQueue(route){
  const box=$('reviewItems');
  box.replaceChildren(note('Loading submissions…'));
  const list=await api('/api/admin/images');
  if(route!==routeId)return;
  box.replaceChildren();
  $('reviewTitle').textContent='Image review · '+list.length;
  if(!list.length)box.append(note('No images awaiting review.'));
  for(const item of list){
    const card=el('article',undefined,'reviewCard');
    const title=['society','business'].includes(item.kind)?labelFor(item.kind)+' · '+item.target:
      ['lot','building'].includes(item.kind)?labelFor(item.kind)+' screenshot #'+item.target:
      item.kind==='avatar'?'User image':'Seedling portrait #'+item.target;
    const img=el('img'), error=el('small','','bad');
    img.alt='Submitted '+title;
    img.loading='lazy';
    async function decide(decision){
      approve.disabled=reject.disabled=true;
      try{
        await post('/api/admin/images',{id:item.id,decision});
        await refresh();
      }catch(e){error.textContent=e.message}
    }
    const approve=button('Approve',()=>decide('approve'),'primary');
    const reject=button('Reject',()=>decide('reject'));
    approve.disabled=true;
    img.onload=()=>{approve.disabled=false};
    img.onerror=()=>{error.textContent='Preview unavailable. Refresh the queue.'};
    img.src='/api/admin/image?id='+item.id;
    if(['lot','building'].includes(item.kind))expandPropertyPhoto(img);
    card.append(el('strong',title),el('small',item.username+' · '+item.submitted+' UTC'),img,
      row(approve,reject),error);
    box.append(card);
  }
}
$('reloadReviews').onclick=()=>imageQueue(routeId).catch(problem);
function uploader(type,existing,extra={},manualName){
  const input=imageInput();
  const upload=button('Submit for review',async()=>{
    const file=input.files[0];
    checkFile(file);
    if(manualName)extra.entity=manualName.value.trim();
    await api(picture(type,extra),{method:'POST',body:file});
    await refresh();
  },'primary');
  const preview=el('div'), box=row(labeled(type==='avatar'?'User image':labelFor(type)+' logo',input));
  const [paste,status]=pasteControl(input,box);
  box.tabIndex=0;
  box.append(paste,upload,preview,status);
  input.onchange=()=>{
    preview.replaceChildren();
    const file=input.files[0];
    if(!file)return;
    try{checkFile(file)}catch(e){input.value='';status.textContent=e.message;return}
    const url=URL.createObjectURL(file), thumb=photo('',url);
    thumb.firstChild.loading='eager';
    thumb.firstChild.onload=thumb.firstChild.onerror=()=>URL.revokeObjectURL(url);
    preview.append(thumb);
  };
  const review=imageStatus(type,type==='avatar'?session.user.id:extra.entity);
  if(review)box.append(review);
  if(existing||review)box.append(button(existing?'Remove image':'Clear submission',async()=>{
    if(!confirm('Remove this image?'))return;
    await post(picture(type,extra).replace('/picture?', '/picture/remove?'));
    await refresh();
  }));
  box.classList.add('uploader');
  const avatar=type==='avatar';
  const guide=importGuide(avatar?'Choose a user image':'Add a '+type+' logo',
    avatar?'Upload or paste an image here, or choose Submit as user image on a Seedling portrait.':
      'Upload or paste a cropped logo. Check the preview before submitting it for Host review.',
    photoHint+'. '+(avatar?'A Host reviews new images.':'Approved logos can appear on public featured cards.'));
  guide.classList.add('compactGuide');
  box.prepend(guide);
  return box;
}
function dashboard(){
  const main=$('dashboard'), counts=el('div',undefined,'counts');
  const categories=[['societies',profiles.directory.filter(e=>e.kind==='society')],
    ['businesses',profiles.directory.filter(e=>e.kind==='business')],['seedlings',profiles.seedlings]];
  for(const [key,items] of categories){
    const tile=link('',key,'metric');
    tile.append(el('span',labelFor(key)),el('strong',fmt(items.length)),el('span','↗','arrow'));
    counts.append(tile);
  }
  main.replaceChildren(el('h2','Dashboard'),counts);
  if(demoMode||state.allEntities.some(e=>e.entity_kind==='society')){
    const invite=el('div',undefined,'demoStrip');
    invite.append(el('strong',demoMode?'Willow Basin clinic':'Society Projects'),
      el('span',demoMode?'60 cold compresses on hand. Can your Seedlings help reach 150?':'See what your society needs and volunteer a Seedling.'),
      link(demoMode?'Try a project →':'Open projects →','projects'));
    main.append(invite);
  }
  if(!demoMode){
    const latest=el('section',undefined,'latestIssue');
    latest.hidden=true;
    main.append(latest);
    latestIssueCard(latest);
    const demo=el('div',undefined,'demoStrip'), open=el('a','Explore demo →');
    open.href='/demo/';
    demo.append(el('strong','Example world'),el('span','Explore 90 tau of simulated reports, a player and two Seedlings.'),open);
    main.append(demo);
  }
  const columns=el('div',undefined,'columns'), reports=el('div'), roster=el('div');
  for(const e of state.allEntities){
    const society=e.entity_kind==='society';
    const item=link('',society?'societies':'businesses','entry');
    const logo=society?profiles.societies.find(s=>s.name===e.entity)?.logo:
      profiles.directory.find(b=>b.kind==='business'&&b.entity===e.entity)?.logo;
    const desc=el('div');
    desc.append(el('strong',e.entity),el('small',labelFor(e.entity_kind)+' · '+e.reports+
      (e.reports===1?' report':' reports')+' · through τ '+Math.floor(e.last_hour/24)));
    item.append(photo(e.entity,logo&&picture(e.entity_kind,{entity:e.entity})),desc,el('span','→'));
    item.onclick=()=>{preferred=e.entity};
    reports.append(item);
  }
  if(!state.allEntities.length)reports.append(note('Reports you can view will appear here. Open Societies or Businesses to manage imports.'));
  for(const s of profiles.seedlings.slice(0,6)){
    const item=link('','seedlings','entry');
    item.append(seedPhoto(s),el('strong',seedlingLabel(s.profile)),el('span','→'));
    roster.append(item);
  }
  if(!profiles.seedlings.length)roster.append(note('Save portraits, skills and schedules for your Seedlings.'));
  roster.append(link('Open Seedlings →','seedlings','more'));
  columns.append(panel('Report library',reports),panel('My Seedlings',roster));
  main.append(columns);
}
function cultivatorLevelInput(){
  const level=el('input');
  level.type='number';level.min=0;level.max=Number.MAX_SAFE_INTEGER;level.step=1;
  level.placeholder='Optional';
  return level;
}
function cultivatorLabel(name){
  const level=profiles.cultivatorLevels[name];
  return Number.isInteger(level)?name+' · Level '+level:name;
}
function cultivatorPanel(){
  const list=el('div',undefined,'cultivators');
  list.append(note('Save your SEED usernames here, then choose a Cultivator on each Seedling. Your SSM login stays the same.'));
  async function save(data){
    await post('/api/cultivators',data);
    await refresh();
  }
  function editor(previous='',count=0){
    const input=el('input');
    input.maxLength=100;input.value=previous;input.placeholder='SEED username';
    input.autocomplete='off';
    const field=labeled(previous?'Cultivator':'New Cultivator',input);
    const level=cultivatorLevelInput();
    const original=profiles.cultivatorLevels[previous]??null;
    level.value=original??'';
    const readLevel=()=>level.value===''?null:level.valueAsNumber;
    const submit=button(previous?'Save':'Add Cultivator',()=>{
      if(!level.reportValidity())return;
      const data={previous,name:input.value};
      if(readLevel()!==original)data.level=readLevel();
      return save(data);
    });
    const controls=row(field,labeled('Cultivator Level',level),submit);
    input.oninput=level.oninput=()=>{
      submit.disabled=!input.value.trim()||(input.value.trim()===previous&&readLevel()===original&&level.validity.valid);
    };
    input.oninput();
    if(previous){
      const remove=button('Remove',()=>save({previous,name:'',remove:true}));
      remove.disabled=count>0;
      if(count)remove.title='Clear or reassign the Seedlings first.';
      controls.append(remove);
    }
    return controls;
  }
  for(const name of profiles.cultivators){
    const count=profiles.seedlings.filter(s=>s.profile.cultivator===name).length;
    const item=el('div',undefined,'cultivatorEntry');
    item.append(demoMode?el('strong',cultivatorLabel(name)):editor(name,count),
      link(count+(count===1?' Seedling':' Seedlings')+' →','seedlings?'+new URLSearchParams({cultivator:name})));
    list.append(item);
  }
  if(!demoMode){
    list.append(editor());
    if(profiles.cultivators.length)list.append(el('small','Renaming a Cultivator updates all its Seedlings. Only unused names can be removed.'));
  }
  return panel('Cultivators',list);
}
function account(){
  const box=el('section',undefined,'panel');
  const text=el('div');
  text.append(el('strong',session.user.username),el('small',[labelFor(session.user.role),profiles.email].filter(Boolean).join(' · ')));
  const name=session.user.username;
  if(demoMode){
    box.append(row(photo(name),text),note('SkyGardener runs the apothecary in Willow Basin with two Seedlings.'));
    for(const b of profiles.businesses)box.append(row(profileLink(b.name,'business'),profileLink(b.society,'society')));
    for(const s of profiles.seedlings)box.append(link(seedlingLabel(s.profile)+' · '+s.profile.jobs[0].job,'seedlings','entry'));
    $('user').replaceChildren(el('h2','Example player'),box,cultivatorPanel());
    return;
  }
  box.append(row(photo(name,profiles.avatar&&picture('avatar')),text),uploader('avatar',profiles.avatar));
  const discord=el('section',undefined,'panel');
  $('user').replaceChildren(el('h2','User'),box,cultivatorPanel(),discord,link('Change password in Settings →','settings'));
  function pairing(data){
    discord.replaceChildren(el('h3','Discord · /ssm'));
    if(data.discord){
      discord.append(note('Linked Discord user ID '+data.discord),button('Unlink Discord',async()=>{
        if(confirm('Stop this Discord account from accessing SSM?'))pairing(await post('/api/discord',{action:'unlink'}));
      }));
    }else{
      discord.append(note('If your server runs the SSM bot, use a one-time code to access your own reports and Seedlings. Never share your code.'));
      if(data.code)discord.append(el('code','/ssm link code:'+data.code),note('Enter this in Discord within five minutes, then refresh this page.'));
      discord.append(button(data.code?'Cancel code':'Create pairing code',async()=>{
        pairing(await post('/api/discord',{action:data.code?'unlink':'code'}));
      }));
    }
  }
  api('/api/discord').then(pairing).catch(problem);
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
  }else if(b.society){
    const society=note('Society · ');
    society.append(profileLink(b.society,'society'));
    box.append(society);
  }
  const team=profiles.seedlings.filter(s=>s.profile.businesses.some(item=>item.business===b.name));
  if(b.mine)box.append(link('My Seedlings · '+team.length,'seedlings','more'));
}
function deleteButton(entity,kind,report){
  const label=report?'Delete import':'Delete '+kind;
  return button(label,async()=>{
    const target=report?{action:'report',entity,kind,id:report.id}:{action:'entity',entity,kind};
    const route=routeId;
    const info=await post('/api/admin/delete/preview',target);
    if(route!==routeId)return;
    if(report&&info.confirm!==report.filename)throw Error('Import changed. Reload to review it.');
    const dialog=$('deleteDialog'), form=el('form'), title=el('h2',label+'?');
    title.id='deleteTitle';
    form.append(title,el('strong',labelFor(kind)+' · '+entity));
    if(report){
      form.append(note(report.report_kind+' · through day '+report.end_day+' · imported '+report.imported_at+' UTC'),
        note('The source ZIP and its rows will be removed. The '+kind+' stays. Overlapping records from earlier imports may reappear.'));
      if(info.public)form.append(note('Public metrics will recalculate. Unavailable metrics will be removed from the showcase.'));
    }else{
      form.append(note('This removes the '+kind+', its '+info.imports+' imported ZIP(s), all their rows and '+info.rules+' permission rule(s).'));
      if(info.public)form.append(note('Its public login showcase entry will be removed.'));
      if(info.stockpiles)form.append(note(info.stockpiles+' shared stockpile target(s) will be deleted.'));
      if(info.projects)form.append(note(info.projects+' society project(s) and their reservations will be deleted.'));
      if(info.market)form.append(note(info.market+' market imports and their orders will be deleted.'));
      if(info.hospital)form.append(note(info.hospital+' linked Hospital Stock snapshots will be deleted.'));
      if(info.government)form.append(note('Government, positions, assignments, job links, '+info.government.departments+' departments and '+info.government.reports+' department finance reports will be deleted. Personal jobs will remain.'));
      if(info.branches)form.append(note(info.branches+' branch(es), including their counts and targets, will be deleted.'));
      if(info.logo)form.append(note('Its '+kind+' logo and any pending replacement will be deleted.'));
      if(info.links)form.append(note(kind==='society'?info.links+' linked business(es) will remain without a society.':
        'The ownership and society links will be cleared.'));
      form.append(note('Accounts and private Seedling records, including historical names, are preserved.'));
    }
    form.append(el('p','This permanently removes data from SSM. There is no undo.','bad'));
    const input=el('input'), error=el('p','','bad');
    error.role='alert';input.required=true;input.autocomplete='off';input.spellcheck=false;
    const submit=el('button','Delete permanently','danger'),cancel=button('Cancel',()=>dialog.close());
    submit.disabled=true;
    input.oninput=()=>{submit.disabled=input.value!==info.confirm};
    form.append(labeled('Type “'+info.confirm+'” to confirm',input),error,row(cancel,submit));
    form.onsubmit=async event=>{
      event.preventDefault();
      if(input.value!==info.confirm||submit.disabled)return;
      submit.disabled=true;cancel.disabled=true;input.disabled=true;
      try{
        await post('/api/admin/delete',{...target,revision:info.revision,confirm:input.value});
      }catch(e){
        error.textContent=e.message;cancel.disabled=false;return;
      }
      dialog.close();
      $('entityName').value='';$('files').value='';
      show('admin',false);
      state.tab='Overview';
      $('notice').textContent='Use the same entity name for overlapping reports.';
      refresh(report?entity:undefined,kind).then(()=>{
        const msg=el('p',(report?'Import':labelFor(kind))+' deleted.','good');
        msg.role='status';$('directoryTop').prepend(msg);
        window.scrollTo(0,0);
      }).catch(problem);
    };
    dialog.replaceChildren(form);
    dialog.showModal();input.focus();
  },'deleteLink');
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
      add.append(labeled('Exact society name',name),uploader('society',false,{},name));
    }else add.append(note('Ownership allows society assignment and Seedling links. Grant report access separately in Settings.'),businessOwner());
    top.append(add);
  }
  for(const item of items){
    const box=el('section',undefined,'panel'), heading=el('div',undefined,'entry');
    const entry=profiles.directory.find(e=>e.kind===kind&&e.entity===item.name);
    const logo=society?item.logo:entry?.logo;
    heading.append(photo(item.name,logo&&picture(kind,{entity:item.name})),profileLink(item.name,kind));
    if(item.mine)heading.append(el('small','Yours','good'));
    const index=state.entities.findIndex(e=>e.entity===item.name);
    function chooseEntity(){
      $('entity').value=index;
      const canPost=host||session.postTargets.some(t=>t.kind===kind&&t.entity===item.name);
      $('entityName').value=canPost?item.name:'';
    }
    if(index>=0)heading.append(button('Reports',()=>{
      chooseEntity();
      $('rangePanel').scrollIntoView();
      return load();
    }));
    box.append(heading);
    if(!society){
      const reportTab=async tab=>{
        chooseEntity();
        state.tab=tab;
        await load();
        $('tabs').querySelector('.active')?.focus({preventScroll:true});
        $('rangePanel').scrollIntoView();
      };
      if(index>=0)box.append(button('Branches & stock',()=>reportTab('Stockpiles')));
      if(index>=0&&!demoMode)box.append(button('Production',()=>reportTab('Production')));
      businessCard(item,box);
      if(item.editLogo&&entry)box.append(uploader('business',logo,{entity:item.name}));
    }
    else if(item.edit)box.append(uploader('society',item.logo,{entity:item.name}));
    if(host)box.append(deleteButton(item.name,kind));
    grid.append(box);
  }
  // Additional profile names never enter the ownership, import or report selectors.
  const known=new Set(items.map(item=>item.name));
  for(const entry of profiles.directory){
    if(entry.kind!==kind||known.has(entry.entity))continue;
    const box=el('section',undefined,'panel'), heading=el('div',undefined,'entry');
    heading.append(photo(entry.entity,entry.logo&&picture(kind,{entity:entry.entity})),
      profileLink(entry.entity,kind),el('small','Profile'));
    box.append(heading);
    grid.append(box);
  }
  if(grid.children.length)top.append(grid);
  else if(!host)top.append(note('No '+current+' are available yet.'));
}
function reportPage(kind,prefer,tab){
  state.entities=state.allEntities.filter(e=>e.entity_kind===kind);
  if(kind==='business')for(const b of profiles.businesses){
    if(b.stockAccess&&!state.entities.some(e=>e.entity===b.name))state.entities.push({entity:b.name,entity_kind:kind,reports:0});
  }
  directory(kind);
  $('entity').replaceChildren();
  const names=host?profiles[current].map(item=>item.name):
    session.postTargets.filter(t=>t.kind===kind).map(t=>t.entity);
  show('importPanel',host||names.length>0);
  reportGuides(kind);
  importDestination(names,kind,prefer);
  state.entities.forEach((e,i)=>{
    option($('entity'),i,e.entity);
    if(e.entity===prefer)$('entity').value=i;
  });
  state.tab=tab==='stockpiles'?'Stockpiles':tab==='production'&&kind==='business'&&!demoMode?'Production':'Overview';
  for(const tab of $('tabs').children){
    const societyOnly=['Population & economy','Workforce & needs','Healthcare','Resources'];
    tab.hidden=tab.textContent==='Production'?kind!=='business'||demoMode:
      kind==='business'?societyOnly.includes(tab.textContent):tab.textContent==='Medical sales';
  }
  show('reports',true);
  show('rangePanel',state.entities.length>0);
  load().then(()=>{
    if(state.tab==='Stockpiles'&&tab==='stockpiles'&&!$('analysis').classList.contains('hidden'))
      $('tabs').scrollIntoView({block:'start'});
  });
}
function registrationCount(n){
  $('sections').querySelector('a[href="#settings"]').textContent=n?'Settings ('+n+')':'Settings';
}
async function registrationQueue(id){
  const data=await api('/api/registrations');
  if(id!==routeId)return;
  registrationCount(data.applications.length);
  const list=$('registrationList');
  $('registrations').hidden=false;
  list.replaceChildren();
  for(const item of data.applications){
    const card=el('article',undefined,'applicationCard'),rank=el('select');
    const identity=el('div',undefined,'applicationIdentity');
    for(const [label,value] of [['Username',item.username],['Cultivator',item.cultivator],
      ['Society',item.society],['Main character',item.name]]){
      const field=el('div');
      field.append(el('small',label,'muted'),el('strong',value));identity.append(field);
    }
    option(rank,'','Choose rank');
    for(const role of data.roles)option(rank,role,labelFor(role));
    const approve=button('Approve',()=>decide('approve'),'primary');
    const reject=button('Reject',()=>decide('reject'),'danger');
    approve.disabled=true;
    rank.onchange=()=>approve.disabled=!rank.value;
    async function decide(decision){
      const role=rank.value;
      const body={id:item.id,revision:item.revision,decision};
      if(decision==='approve'){
        body.role=role;
        if(role==='host'){
          const name=prompt('This grants full Host access, including all reports, user management, backups and deployments. Type “'+item.username+'” to confirm.');
          if(name===null)return;
          if(name!==item.username)throw Error('Username did not match. No changes made.');
          body.confirmHost=name;
        }else if(!confirm('Approve '+item.username+' as '+labelFor(role)+'?'))return;
      }else if(!confirm('Reject '+item.username+'? This deletes their draft and releases the username.'))return;
      await post('/api/registrations',body);
      if(id!==routeId)return;
      $('registrationStatus').textContent=decision==='approve'?item.username+' approved as '+labelFor(role)+'.':item.username+' declined. Username released.';
      await registrationQueue(id);
      if(host&&decision==='approve'){
        await imageQueue(id);
        if(!$('admin').classList.contains('hidden'))await loadAdmin();
      }
    }
    card.append(identity,note('Requested '+item.submitted+' UTC'),row(labeled('Assign rank',rank),approve,reject));
    list.append(card);
  }
  if(!list.children.length)list.append(note('No applications waiting for review.'));
}
$('reloadRegistrations').onclick=()=>registrationQueue(routeId).catch(problem);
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
      status.textContent=metrics.length?'Saved to sign-in page and profile.':'Metrics removed from sign-in page and profile.';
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
function saveFile(blob,name,lifetime){
  if(typeof window.ssmAndroidSave==='function')return window.ssmAndroidSave(blob,name);
  const url=URL.createObjectURL(blob),a=el('a');
  a.href=url;a.download=name;a.click();
  setTimeout(()=>URL.revokeObjectURL(url),lifetime);
}
function exportProfile(s){
  saveFile(new Blob([JSON.stringify(s.profile)],{type:'application/json'}),seedlingLabel(s.profile)+'.json',1000);
}
function roster(query){
  const page=$('seedlings'), grid=el('div',undefined,'directoryGrid');
  if(!demoMode&&query.has('planner')){
    const selected=profiles.seedlings.find(s=>String(s.id)===query.get('planner'));
    return seedlingPlanner.open(page,profileCatalog,profiles.seedlings,selected);
  }
  const expanded=new Set([...page.querySelectorAll('.profileSchedule[open]')].map(d=>d.dataset.seedling));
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
  const transfer=importGuide('Import a Seedling profile',
    'Use Export JSON on a Seedling in SSM. Choosing that file here immediately creates a new private profile. Add the portrait separately.',
    'SSM profile JSON up to 128 KiB. The file includes Cultivator and business names.');
  transfer.append(button('Import SSM profile (.json)',()=>input.click()));
  page.replaceChildren(el('h2','Seedlings'),row(add,link('Seedling planner →','seedlings?planner=new','more')),transfer);
  if(host&&!demoMode&&profileCatalog)add.parentNode.append(button('Scan interests',()=>interestScanner.open(profileCatalog)));
  if(demoMode)page.replaceChildren(el('h2','Example Seedlings'),note('Expand Schedules to explore each Seedling’s week.'));
  const owned=profiles.businesses.filter(b=>b.mine);
  const businessList=el('div');
  for(const b of owned){
    const team=profiles.seedlings.flatMap(s=>s.profile.businesses.filter(t=>t.business===b.name)
      .map(t=>[seedlingLabel(s.profile),t.role].filter(Boolean).join(' · ')));
    const item=el('div',undefined,'entry');
    const society=el('small');
    if(b.society)society.append(profileLink(b.society,'society'));
    item.append(profileLink(b.name,'business'),society,el('span',team.join(', ')||'No Seedlings assigned'));
    if(!demoMode)item.append(button('Assign Seedling',()=>chooseSeedling(b.name)));
    businessList.append(item);
  }
  if(!owned.length)businessList.append(note('Ask the Host to link a business to your account. You can then assign Seedlings and record their roles here.'));
  businessList.append(link(demoMode?'View businesses →':'Manage businesses →','businesses','more'));
  page.append(panel('My businesses',businessList));
  const filter=el('select'), total=el('small');
  total.role='status';
  option(filter,'','All Cultivators');
  for(const name of profiles.cultivators)option(filter,'name:'+name,name);
  option(filter,'unassigned','Unassigned');
  const selected=query.get('cultivator');
  if(profiles.cultivators.includes(selected))filter.value='name:'+selected;
  else if(query.has('unassigned'))filter.value='unassigned';
  const controls=row(labeled('Filter by Cultivator',filter),total,
    link(demoMode?'View Cultivators':'Manage Cultivators','user'));
  controls.classList.add('cultivatorFilter');
  page.append(controls);
  function filterRoster(){
    let count=0;
    for(const card of grid.children){
      card.hidden=Boolean(filter.value&&filter.value!==card.dataset.cultivator);
      if(!card.hidden)count++;
    }
    total.textContent=count+' of '+grid.childElementCount+' Seedlings';
  }
  filter.onchange=()=>{
    const search=filter.value==='unassigned'?'?unassigned=1':filter.value?'?'+new URLSearchParams({cultivator:filter.value.slice(5)}):'';
    history.replaceState(null,'','#seedlings'+search);
    filterRoster();
  };
  for(const s of profiles.seedlings){
    const p=s.profile, card=el('section',undefined,'panel'), intro=el('div');
    card.dataset.cultivator=p.cultivator?'name:'+p.cultivator:'unassigned';
    const bio=el('small',[p.age!=null?'Age '+p.age:'',p.stage].filter(Boolean).join(' · '));
    if(p.society)bio.append(bio.textContent?' · ':'',profileLink(p.society,'society'));
    intro.append(el('strong',p.name),el('small','Cultivator · '+(p.cultivator?cultivatorLabel(p.cultivator):'Unassigned'),'cultivatorName'),bio);
    card.append(row(seedPhoto(s),intro));
    const review=imageStatus('seedling',s.id);
    if(review)card.append(review);
    for(const [key,fields] of Object.entries(groupFields)){
      if(!p[key].length)continue;
      const details=el('details');
      details.append(el('summary',labelFor(key)+' · '+p[key].length));
      if(key==='schedules'){
        details.className='profileSchedule';
        details.dataset.seedling=String(s.id);
        details.open=expanded.has(String(s.id));
        details.ontoggle=()=>{
          if(!details.open||details.children.length>1)return;
          details.append(scheduleWeekView(p.schedules,profiles.scheduleNames,demoMode?null:
            selected=>editSeedling(s,null,true,selected)));
        };
      }else if(key==='skills'){
        details.ontoggle=()=>{
          if(!details.open||details.children.length>1)return;
          details.append(skillSection(p.skills,profileCatalog).box);
        };
      }else for(const item of p[key]){
        const line=note('');
        for(const field of fields){
          if(!item[field])continue;
          if(line.textContent)line.append(' · ');
          line.append(field==='business'||field==='employer'?profileLink(item[field],'business'):item[field]);
        }
        details.append(line);
      }
      card.append(details);
    }
    if(p.notes)card.append(el('p',p.notes,'message'));
    if(demoMode){grid.append(card);continue}
    const actions=row(button('Edit',()=>editSeedling(s),'primary'),link('Plan','seedlings?planner='+s.id,'more'),
      button('Schedule',()=>editSeedling(s,null,true)),button('Export JSON',()=>exportProfile(s)));
    if(s.portrait)actions.append(button('Submit as user image',async()=>{
      const response=await fetch(picture('seedling',{id:s.id}));
      if(!response.ok)throw Error('Portrait unavailable.');
      await api(picture('avatar'),{method:'POST',body:await response.blob()});
      location.hash='user';
    }));
    actions.append(button('Delete',async()=>{
      if(!confirm('Delete '+seedlingLabel(p)+' and its portrait?'))return;
      await post('/api/seedlings/delete',{id:s.id});
      await refresh();
    },'bad'));
    card.append(actions);grid.append(card);
  }
  filterRoster();
  page.append(grid);
}
function chooseSeedling(business){
  const dialog=$('editor'), title=el('h2','Assign to '+business);
  title.id='editorTitle';
  dialog.replaceChildren(title);
  for(const s of profiles.seedlings){
    if(!s.profile.businesses.some(b=>b.business===business)){
      dialog.append(button(seedlingLabel(s.profile),()=>{dialog.close();editSeedling(s,business)}));
    }
  }
  dialog.append(button('+ New Seedling',()=>{dialog.close();editSeedling(null,business)},'primary'),
    button('Cancel',()=>dialog.close()));
  dialog.showModal();
}
function progressInput(value){
  const n=el('input');
  n.type='number';n.min=0;n.max=100;n.step=1;
  n.placeholder='—';n.value=value??'';
  return n;
}

// The profile and editor share a single ordered tree. Only recorded levels
// are saved. A missing parent never invents or removes a child's level.
function skillSection(entries,catalog,profile){
  const editing=Boolean(profile);
  const box=el('section',undefined,editing?'group skillSection':'skillSection');
  const tree=el('div',undefined,'skillTree'), manual=el('div');
  const known=new Map(), custom=[], controls=new Map(), folds=[];
  const keyFor=e=>catalog?profileSkill(catalog,e)?.key:skillName(e.skill);
  for(const entry of entries){
    const match=catalog&&profileSkill(catalog,entry);
    if(match&&match.level!==null&&!known.has(match.key)){
      known.set(match.key,{...entry,skillKey:match.key,skill:match.skill.name,level:String(match.level)});
    }else custom.push(entry);
  }

  function branchToggle(name,body){
    const toggle=button('+',()=>setOpen(body.hidden),'branchToggle');
    function setOpen(open){
      body.hidden=!open;
      toggle.setAttribute('aria-expanded',String(open));
      toggle.setAttribute('aria-label',(open?'Collapse ':'Expand ')+name);
      toggle.textContent=open?'−':'+';
    }
    setOpen(false);
    folds.push(setOpen);
    return {toggle,setOpen};
  }
  function buildNode(key,depth){
    const skill=catalog.skills.get(key), saved=known.get(key);
    const branch=el('div',undefined,depth?'skillChild':'skillRoot');
    const line=el('div',undefined,'skillLine'), body=el('div',undefined,'skillChildren');
    const children=catalog.tree.children.get(key)||[];
    const fold=children.length?branchToggle(skill.name,body):null;
    const label=editing?illustrate(el('span',skill.name),skill):skillAnchor(key,skill,saved?.level,false);
    label.classList.add('skillName');
    if(fold){
      line.append(fold.toggle);
      if(editing)label.onclick=()=>fold.toggle.click();
    }
    const desc=el('div',undefined,'skillDesc'), requirement=el('small',undefined,'skillRequirement');
    desc.append(label,requirement);
    line.append(desc);
    const item={requirement,line,fold};
    controls.set(key,item);
    if(editing){
      const level=el('select'), percent=progressInput(saved?.progress);
      level.setAttribute('aria-label',skill.name+' level');
      percent.setAttribute('aria-label',skill.name+' progress percent');
      option(level,'','—');
      for(let n=0;n<=skill.max;n++)option(level,n,'Lvl '+n);
      level.value=saved?.level??'';
      percent.disabled=!level.value;
      level.onchange=()=>{
        percent.disabled=!level.value;
        percent.value=level.value===saved?.level?saved.progress??'':'';
        requirements();
      };
      percent.oninvalid=()=>reveal(key);
      const pct=el('span',undefined,'skillPercent');
      pct.append(percent,'%');
      line.append(level,pct);
      item.level=level;item.percent=percent;
    }else{
      line.append(el('span',saved?'Lvl '+saved.level:'—',saved?'skillBadge':'muted'),
        el('span',saved?.progress!=null?saved.progress+'%':'','skillPct'));
    }
    branch.append(line);
    let others;
    for(const child of children){
      if(catalog.tree.extra.has(child)&&!known.has(child)){
        if(!others){
          others=el('details',undefined,'extraSkills');
          others.append(el('summary','Other catalog skills'),el('small','No linked recipes or training books.'));
          body.append(others);
        }
        others.append(buildNode(child,depth+1));
      }else body.append(buildNode(child,depth+1));
    }
    if(children.length)branch.append(body);
    return branch;
  }
  function reveal(key){
    const extra=controls.get(key).line.closest('.extraSkills');
    if(extra)extra.open=true;
    for(const [parent] of skillPath(catalog.skills,key).slice(0,-1)){
      controls.get(parent).fold.setOpen(true);
    }
  }
  function requirements(){
    const level=key=>editing?controls.get(key)?.level.value:known.get(key)?.level;
    for(const [key,{requirement,line}] of controls){
      const skill=catalog.skills.get(key), parent=catalog.skills.get(skill.parent);
      if(!parent||skill.level==null)continue;
      const value=level(skill.parent), missing=value==null||value==='';
      const locked=!missing&&Number(value)<skill.level;
      const needs=missing||locked;
      requirement.hidden=!needs;
      if(needs)requirement.textContent=(locked?'Requires ':'Verify ')+parent.name+' '+skill.level;
      line.classList.toggle('skillLocked',locked);
    }
  }
  function addManual(entry={}){
    if(!editing){
      manual.append(note([entry.skill,entry.level,entry.progress!=null?entry.progress+'%':''].filter(Boolean).join(' · ')));
      return;
    }
    const name=el('input'), level=el('input'), progress=progressInput(entry.progress);
    name.required=true;name.maxLength=level.maxLength=256;
    name.value=entry.skill||'';level.value=entry.level||'';
    const line=row(labeled('Skill',name),labeled('Level',level),labeled('Progress %',progress));
    line.classList.add('skillRow');
    const remove=button('×',()=>line.remove());
    remove.setAttribute('aria-label','Remove skill');
    line.append(remove);manual.append(line);
    line.readSkill=()=>{
      const record={skill:name.value.trim(),level:level.value.trim()};
      if(entry.skillKey&&record.skill===entry.skill&&record.level===entry.level)record.skillKey=entry.skillKey;
      if(progress.value!=='')record.progress=progress.valueAsNumber;
      return record;
    };
  }
  function read(){
    const result=[];
    for(const [key,{level,percent}] of controls){
      if(!level.value)continue;
      const record={skillKey:key,skill:catalog.skills.get(key).name,level:level.value};
      if(percent.value!=='')record.progress=percent.valueAsNumber;
      result.push(record);
    }
    for(const line of manual.children)result.push(line.readSkill());
    return result;
  }
  function scanSkills(){
    const current=read();
    scanDialog('skills',current,selected=>{
      const update=new Map(selected.map(e=>[keyFor(e),e]));
      if(update.size!==selected.length)throw Error('Select just one level per skill.');
      if(current.filter(e=>!update.has(keyFor(e))).length+update.size>200)throw Error('Limit of 200 skills per Seedling.');
      for(const line of [...manual.children])if(update.has(keyFor(line.readSkill())))line.remove();
      for(const entry of selected){
        const fields=controls.get(entry.skillKey);
        if(!fields){addManual(entry);continue}
        fields.level.value=entry.level;fields.percent.disabled=false;
        fields.percent.value=entry.progress??'';
        reveal(entry.skillKey);
      }
      requirements();
      box.dispatchEvent(new Event('change',{bubbles:true}));
    },catalog);
  }
  const toolbar=el('div',undefined,'skillTools');
  if(editing)toolbar.append(el('h3','Skills'),button('Scan skills',scanSkills));
  if(catalog?.skills.size){
    for(const root of catalog.tree.children.get(null)||[])tree.append(buildNode(root,0));
    requirements();
    toolbar.append(button('Expand all',()=>folds.forEach(open=>open(true))),
      button('Collapse all',()=>folds.forEach(open=>open(false))));
  }
  box.append(toolbar);
  if(editing)box.append(el('small',controls.size?
    'Expand a skill to enter its specialties. Choose — to clear a level. Progress is optional.':
    'Catalog unavailable. You can still record skills manually.'));
  box.append(tree);
  for(const entry of custom)addManual(entry);
  if(custom.length&&controls.size)box.append(el('h4','Other recorded skills'));
  box.append(manual);
  if(editing)box.append(button(controls.size?'+ Custom skill':'+ Add skill',()=>addManual()));
  return {box,collect(){
    profile.skills=read();
    if(!catalog)return;
    const seen=new Set();
    for(const entry of profile.skills){
      const match=profileSkill(catalog,entry);
      if(!match)continue;
      if(seen.has(match.key))throw Error('Keep one level for '+match.skill.name+' in Skills.');
      seen.add(match.key);
    }
  }};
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
      if(name==='employer')control.setAttribute('list','seedlingEmployers');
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
  return {box,collect,add};
}
function toBase64(file){
  return new Promise((resolve,reject)=>{
    const reader=new FileReader();
    reader.onerror=()=>reject(Error('Could not read the portrait.'));
    reader.onload=()=>resolve(reader.result.split(',')[1]);
    reader.readAsDataURL(file);
  });
}
function editSeedling(s,business,scheduleOnly=false,selectedEvent){
  const dialog=$('editor'), form=el('form'), p=s?.profile||{}, profile=scheduleOnly?{...p}:{};
  const title=el('h2',scheduleOnly?seedlingLabel(p)+' · Scheduler':s?'Edit Seedling':'New Seedling');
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
  const [paste,pasteStatus]=pasteControl(file,form);
  form.append(title,importGuide('Seedling portrait',
    'Crop a screenshot to your Seedling, then upload or paste it. Save Seedling sends the portrait for Host approval.',photoHint+'.'),
    row(preview,labeled('Portrait',file),paste,remove,pasteStatus));
  const basic=el('div',undefined,'options');
  const societies=el('datalist'), employers=el('datalist');
  societies.id='seedlingSocieties';
  employers.id='seedlingEmployers';
  for(const entry of profiles.directory){
    option(entry.kind==='society'?societies:employers,entry.entity,entry.entity);
  }
  const cultivators=el('datalist');
  const level=cultivatorLevelInput();
  let originalLevel=null;
  cultivators.id='seedlingCultivators';
  for(const name of profiles.cultivators)option(cultivators,name,name);
  basic.append(societies,employers,cultivators);
  for(const [key,label,limit] of [['name','Name',100],['cultivator','Cultivator',100],['age','Age'],['stage','Stage of life',80],['society','Society',256],['notes','Notes',4000]]){
    const control=fields[key]=el(key==='notes'?'textarea':'input');
    if(key==='age'){control.type='number';control.step='any';control.min=0}
    else control.maxLength=limit;
    if(key==='name')control.required=true;
    if(key==='society')control.setAttribute('list',societies.id);
    control.value=p[key]??'';
    if(key==='cultivator'){
      control.setAttribute('list',cultivators.id);
      control.placeholder='Choose or enter a SEED username';
      control.autocomplete='off';
      const selected=new URLSearchParams(location.hash.split('?')[1]).get('cultivator');
      if(!s&&profiles.cultivators.includes(selected))control.value=selected;
    }
    basic.append(labeled(label,control));
    if(key==='cultivator'){
      const levelField=labeled('Cultivator Level',level);
      levelField.append(el('small','Shared by all Seedlings of this Cultivator.'));
      basic.append(levelField);
      control.oninput=()=>{
        const name=control.value.trim().toLowerCase();
        const match=profiles.cultivators.find(n=>n.toLowerCase()===name);
        originalLevel=match?profiles.cultivatorLevels[match]:null;
        level.value=originalLevel??'';
        level.disabled=!name;
      };
      control.oninput();
    }
  }
  if(scheduleOnly)form.replaceChildren(title);
  else form.append(basic);
  const groups=[];
  const schedule=scheduleEditor(p.schedules||[],profiles.scheduleNames,selectedEvent);
  for(const [key,keys] of Object.entries(groupFields)){
    if(key==='schedules'||scheduleOnly)continue;
    const entries=[...(p[key]||[])];
    if(key==='businesses'&&business)entries.push({business});
    const group=key==='skills'?skillSection(entries,profileCatalog,profile):groupEditor(key,keys,entries,profile);
    form.append(group.box);groups.push(group);
  }
  form.append(schedule.box);
  const save=el('button',scheduleOnly?'Save schedule':'Save Seedling','primary'), error=el('span','','bad');
  error.role='alert';
  const actions=row(save,button('Cancel',()=>dialog.close()),error);
  actions.classList.add('saveBar');form.append(actions);
  form.onsubmit=async event=>{
    event.preventDefault();save.disabled=true;
    try{
      if(!scheduleOnly){
        for(const [key,control] of Object.entries(fields))profile[key]=control.value;
        profile.age=profile.age===''?null:Number(profile.age);
        for(const group of groups)group.collect();
      }
      const {blocks,changes}=schedule.collect();
      profile.schedules=blocks;
      const data={id:s?.id,profile,scheduleNames:changes}, selected=!scheduleOnly&&file.files[0];
      if(!scheduleOnly&&!level.disabled){
        const value=level.value===''?null:level.valueAsNumber;
        if(value!==originalLevel)data.cultivatorLevel=value;
      }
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
  dialog.showModal();
  if(!scheduleOnly)fields.name.focus();
  dialog.scrollTop=0;
}

function artBrief(s){
  const prompt=el('details'),subject=(s.headline+' '+s.body).toLowerCase();
  prompt.append(el('summary','Forge Neo · Art direction'));
  const scenes=[
    [/avestivus|festival|holiday pole/,'A bare metal festival pole surrounded by small parcels, a solitary snowman standing guard in a snowy village square, festive winter twilight'],
    [/snow|blizzard/,'Fresh snow dusting a terraced settlement, boot prints leading across the snow, a little yellow hovering cargo drone leaving no trail, apricot dawn'],
    [/copper pipe/,'Inside a freight depot, neat bundles of drawn copper pipes with circular ends facing the foreground, a lone worker inspecting cargo, brushed steel and copper reflections'],
    [/\b(?:ore|mine|mining|quarry|chalcopyrite)\b/,'A hopper full of iridescent golden chalcopyrite ore at a quarry, a compact loader and distant ore-processing towers'],
    [/ingot|copper plate/,'Stacks of copper stock in a machine shop, heavy rollers and worn metal benches, amber light on polished edges'],
    [/rubber/,'Three small industrial rubber rolls on a cargo pallet, a curious neighbour peering around the warehouse door, subtle visual humour'],
    [/\bjobs?\b|vacanc|employment|\bopenings\b|hiring/,'Adult settlers in colourful work jackets arriving at a workshop at shift change, small groups talking under a covered walkway, green rooftops beyond'],
    [/health|clinic|hospital/,'A sunlit neighbourhood clinic with rounded windows, orderly treatment bays and a medic in teal scrubs'],
  ];
  const scene=scenes.find(([pattern])=>pattern.test(subject))?.[1]||
    'Environmental editorial illustration about '+s.headline.slice(0,120)+', a candid moment in a lived-in settlement';
  const presets=[
    ['DreamShaper XL v2.1 Turbo','DPM++ SDE',6,2,'Stylised 3D editorial illustration, gently exaggerated proportions, soft bounced light'],
    ['Juggernaut XL Ragnarok','DPM++ 2M',30,4,'Documentary photography, 35mm lens, natural light, realistic materials']
  ];
  const pick=el('select'),positive=el('textarea'),negative=el('textarea'),settings=note('');
  pick.setAttribute('aria-label','Art model');
  presets.forEach(([name],i)=>pick.add(new Option(name,String(i))));
  function set(){
    const [,sampler,steps,cfg,style]=presets[Number(pick.value)];
    positive.value=scene+'. '+style+'. Avesta, optimistic frontier science fiction, modular low-rise architecture, moss green and warm ochre, wide cinematic composition, one clear subject, no visible lettering.';
    settings.textContent='1216 × 832 · '+sampler+' · Karras · '+steps+' steps · CFG '+cfg+' · Seed '+(121700+s.id);
  }
  pick.onchange=set;set();
  negative.value='text, lettering, labels, signs, logo, watermark, newsprint, page layout, interface, captions, collage, illegible symbols';
  function field(name,input){
    const label=el('label',name);
    input.rows=input===positive?5:2;
    const copy=button('Copy '+name.toLowerCase(),async()=>{await navigator.clipboard.writeText(input.value);copy.textContent='Copied'});
    input.oninput=()=>copy.textContent='Copy '+name.toLowerCase();
    label.append(input);
    prompt.append(label,copy);
  }
  prompt.append(pick,settings);
  field('Prompt',positive);field('Negative prompt',negative);
  return prompt;
}

async function pressPreview(id,page){
  const data=await api('/api/admin/editorial/proof');
  if(id!==routeId)return;
  const paper=el('div',undefined,'editionProof');
  const title=el('div','The Avesta Dispatch','paperName'),strap=el('div','INDEPENDENT PRESS    /    AVESTA    /    ISSUE 01','paperStrap');
  const edit=node=>{node.contentEditable='plaintext-only';return node};
  paper.append(edit(strap),edit(title));
  if(!data.stories.length){page.append(note('No stories to preview. Select a draft on the editorial desk.'));return}
  page.append(importGuide(data.selected?'Add artwork to your selected stories':'Add artwork to a sample proof',
    'Choose a PNG, JPEG or WebP for each story. Edit the photo credit and text here, then use Print / Save PDF before switching tabs.',
    'Changes stay in this preview only. Upload the saved PDF under Issues to prepare it for publication.'),
    button('Print / Save PDF',()=>window.print()),paper);
  for(const s of data.stories){
    const story=el('div',undefined,'printStory'),art=el('input'),image=el('img'),caption=el('div','Illustration · Add credit','paperCaption');
    art.type='file';art.accept='image/png,image/jpeg,image/webp';
    art.setAttribute('aria-label','Choose artwork for '+s.headline);
    image.hidden=caption.hidden=true;
    art.onchange=()=>{
      const file=art.files[0];
      if(!file)return;
      if(!['image/png','image/jpeg','image/webp'].includes(file.type))return problem(Error('Choose a PNG, JPEG or WebP image.'));
      const url=URL.createObjectURL(file);
      image.onload=()=>{URL.revokeObjectURL(url);image.hidden=caption.hidden=false};
      image.onerror=()=>{URL.revokeObjectURL(url);problem(Error('Image unavailable.'))};
      image.src=url;
    };
    const controls=row(art,button('Remove art',()=>{image.hidden=caption.hidden=true;art.value=''}),
      button('Make lead',()=>title.after(story)));
    controls.classList.add('proofTools');
    story.append(controls,el('div',s.beat,'paperBeat'),edit(el('div',s.headline,'paperHeadline')),
      edit(el('div','By '+s.byline,'paperByline')),image,edit(caption),edit(el('div',s.body,'paperCopy')));
    paper.append(story);
  }
}

async function editorialPage(id,params){
  const path='/api/admin/editorial',page=$('newsroom');
  const mode=params.get('tab')||'desk',offset=Math.max(0,Number(params.get('offset'))||0);
  const tabs=[['desk','Editorial desk'],['press','Press preview'],['issues','Issues'],['staff','Staff & memory'],['sources','Inbox'],['archive','Archive']];
  const menu=row(el('h2','Newsroom'),...tabs.map(([key,label])=>link(label,'newsroom?tab='+key)),
    button('Refresh',()=>refresh()));
  menu.querySelectorAll('a')[Math.max(0,tabs.findIndex(t=>t[0]===mode))].setAttribute('aria-current','page');
  page.replaceChildren(menu);
  if(mode==='press')return pressPreview(id,page);
  if(mode==='issues')return manageIssues(id,page);
  if(['sources','archive'].includes(mode))return newsroomPage(id,mode==='archive',params.get('before'));
  const data=await api(path+'?offset='+offset);
  if(id!==routeId)return;
  const people=Object.fromEntries(data.staff.map(p=>[p.id,p]));
  if(mode==='staff'){
    page.append(note('Private notebooks · Each writer remembers their own work. The editor sees all beats. Your notes guide future assignments.'));
    const grid=el('div',undefined,'staffGrid');
    for(const person of data.staff){
      const card=el('article'),details=el('details'),memo=el('textarea');
      card.append(el('small',person.beat),el('h3',person.name),el('p',person.voice));
      details.append(el('summary','Recent coverage ('+person.previous.length+')'));
      for(const p of person.previous){
        details.append(el('strong',p.headline),note(p.excerpt+' · Editor '+p.verdict+' · Publisher '+p.decision));
      }
      memo.value=person.note;memo.rows=3;memo.maxLength=1200;
      memo.placeholder='What should '+person.name.split(' ')[0]+' remember?';
      memo.setAttribute('aria-label',person.name+' notebook');
      const save=button('Save note',async()=>{
        await post(path,{staff:person.id,note:memo.value});save.textContent='Saved';
      });
      memo.oninput=()=>save.textContent='Save note';
      card.append(details,memo,save);
      grid.append(card);
    }
    page.append(grid);return;
  }
  page.append(note('Private drafts · '+people.editor.name+' reviews every story. Only you choose what goes in the paper. Selecting a draft keeps it private.'));
  if(!data.stories.length)page.append(note('No drafts on this page. The local worker checks for new material every three minutes.'));
  const names={shortlist:'Recommended',hold:'Needs verification',pass:'Passed over',
    selected:'Selected',rejected:'Rejected',pending:'Pending'};
  function storyCard(s,message=''){
    const author=people[s.reporter],card=el('article',undefined,'editorialStory '+s.verdict);
    const text=el('p',s.body,'wireText'),evidence=el('details'),heading=el('h3',s.headline);
    const label=s.decision==='pending'?names[s.verdict]:'Publisher · '+(s.decision==='hold'?'On hold':names[s.decision]);
    card.append(row(el('strong',label),el('span',author.name+' · '+author.beat),el('small','#'+s.id+' · '+s.written+' UTC')),
      heading,text);
    const review=el('div',undefined,'editorNote');
    review.append(el('strong',people.editor.name+' · '+names[s.verdict]),el('p',s.reason));
    evidence.append(el('summary','Check source · '+s.source),el('p',s.evidence,'wireText'));
    const copy=button('Copy story',async()=>{
      await navigator.clipboard.writeText(s.headline+'\nBy '+author.name+'\n\n'+s.body);copy.textContent='Copied';
    });
    const actions=row(), queued=s.refresh?.state==='queued';
    const status=note(message||(queued?'Queued for the local reporter and editor. Checking for updates…':s.refresh?.message||''));
    status.setAttribute('role','status');
    const replace=(next,msg)=>{
      if(id===routeId&&card.isConnected)card.replaceWith(storyCard(next,msg));
    };
    const submit=async action=>{
      const result=await post(path,{action,id:s.id,request:s.refresh?.id});
      replace(result.story,result.message);
    };
    if(s.canRefresh){
      if(queued){
        actions.append(button('Cancel update',()=>submit('cancel')));
        const poll=async()=>{
          if(id!==routeId||!card.isConnected)return;
          try{
            const latest=await api(path+'?story='+s.id);
            if(latest.refresh?.state!=='queued'||latest.refresh.id!==s.refresh.id)return replace(latest);
            status.textContent='Queued since '+s.refresh.requested+' UTC. The local worker checks every three minutes when idle.';
          }catch(e){status.textContent='Could not check the update. Retrying…'}
          if(id===routeId&&card.isConnected)setTimeout(poll,8000);
        };
        setTimeout(poll,5000);
      }else{
        const reanalyze=button('Reanalyze',()=>{
          if(s.decision!=='pending'&&!confirm('A successful update returns this story to Pending. The previous draft and decision stay in version history. Continue?'))return;
          return submit('reanalyze');
        });
        reanalyze.title='Check the latest reports and ask the reporter and editor to update this private draft';
        actions.append(reanalyze);
      }
    }
    if(s.versions){
      const history=el('details');
      history.append(el('summary','Previous drafts ('+s.versions+')'));
      history.ontoggle=async()=>{
        if(!history.open||history.children.length>1)return;
        const waiting=note('Loading previous drafts…');
        history.append(waiting);
        try{
          const result=await api(path+'?story='+s.id+'&history=1');
          for(const old of result.history){
            const version=el('details');
            version.append(el('summary',old.written+' UTC · '+old.headline),
              el('p',old.body,'wireText'),note(old.source),el('p',old.evidence,'wireText'),
              note('Editor · '+names[old.verdict]+' · '+old.reason),note('Publisher · '+old.decision));
            history.append(version);
          }
        }catch(e){problem(e)}finally{waiting.remove()}
      };
      card.append(review,evidence,history);
    }else card.append(review,evidence);
    for(const [decision,title] of [['selected','Select for paper'],['hold','Hold'],['rejected','Reject'],['pending','Reopen']]){
      if(queued||decision===s.decision)continue;
      actions.append(button(title,async()=>{
        await post(path,{id:s.id,decision,versions:s.versions});
        if(id===routeId)await refresh();
      }));
    }
    actions.append(copy);
    card.append(artBrief(s));
    if(status.textContent)card.append(status);
    card.append(actions);
    return card;
  }
  for(const s of data.stories)page.append(storyCard(s));
  const pager=row();
  if(offset)pager.append(link('← Previous','newsroom?offset='+Math.max(0,offset-12)));
  if(data.more)pager.append(link('Next →','newsroom?offset='+(offset+12)));
  page.append(pager);
}

async function newsroomPage(id,archive,before=''){
  const path='/api/admin/newsroom';
  const data=await api(path+'?archive='+Number(archive)+(before?'&before='+before:''));
  if(id!==routeId)return;
  const page=$('newsroom');
  if(!archive)page.append(importGuide('Import sources through the Discord relay',
    'On a connected server, forward the whole message to the configured intake channel. Keep pages together and include photo credits separately.',
    'Only the Host sees this inbox. Check scanned text against the original pages before quoting.'));
  else page.append(note('Private sources · Host only. Check scanned text against the original pages before quoting.'));
  if(data.ideas.length){
    const leads=el('div',undefined,'wireLeads');
    page.append(el('h3','From the SSM datafeed'),note('Drafts for review · Anonymous freight totals and selected local metrics. Refreshed from your reports.'),leads);
    for(const idea of data.ideas){
      const panel=el('details');
      const copy=button('Copy draft',async()=>{
        await navigator.clipboard.writeText(idea.title+'\n\n'+idea.body);
        copy.textContent='Copied';
      });
      panel.append(el('summary',idea.title),el('p',idea.body,'wireText'),note(idea.evidence),copy);
      leads.append(panel);
    }
  }
  page.append(el('h3',archive?'Archived sources':'Source inbox'));
  if(!data.items.length)page.append(note(archive?'No archived sources.':'No sources awaiting review.'));
  const desks={'unn-newswire':'UNN Daily','news-tips':'News tip','press-photos':'Press photo',
    'press-releases':'Press release','editorial-ideas':'Editorial idea'};
  for(const item of data.items){
    const card=el('article'), top=row(el('h3',desks[item.desk]),note(new Date(item.sent).toLocaleString()));
    const source=el('a',item.forwarded?'View forward in Discord ↗':'View in Discord ↗');
    source.href='https://discord.com/channels/'+item.guild+'/'+item.channel+'/'+item.message;
    source.target='_blank';source.rel='noopener noreferrer';
    top.append(source);
    card.append(top);
    if(item.body)card.append(el('p',item.body,'wireText'));
    const pages=el('div',undefined,'wirePages');
    item.pages.forEach((image,i)=>{
      const figure=el('div'), open=el('a'), pic=el('img');
      open.href=path+'/page?id='+image.id;
      open.target='_blank';open.rel='noopener noreferrer';
      pic.alt=desks[item.desk]+' · Image '+(i+1);
      pic.src=open.href;pic.loading='lazy';
      open.append(pic,el('span','Open image '+(i+1)+' of '+item.pages.length+' ↗'));
      figure.append(open);
      if(image.transcript){
        const scan=el('details');
        scan.append(el('summary','Scanned text'),el('p',image.transcript,'wireText'));
        figure.append(scan);
      }else if(item.desk!=='press-photos')figure.append(note('No text detected. Review the image directly.'));
      pages.append(figure);
    });
    card.append(pages,button(archive?'Restore to inbox':'Archive source',async()=>{
      await post(path,{id:item.id,archive:!archive});
      if(id===routeId)await refresh();
    }));
    page.append(card);
  }
  if(data.more)page.append(link('Older sources →','newsroom?tab='+(archive?'archive':'sources')+'&before='+data.items.at(-1).id));
}

async function refresh(name,kind){
  const id=++routeId;
  const [hash,query]=location.hash.split('?');
  const active=sections.find(a=>!a.hidden&&a.hash===hash)||sections[0];
  const target=new URLSearchParams(query).get('profile');
  const next=active.hash.slice(1), changed=next!==current||target!==null||!$('entityProfile').hidden;
  current=next;
  $('problem').textContent='';
  ++state.request;
  if(changed){
    show('backupPanel',false);
    $('backupList').replaceChildren();
    $('directory').hidden=true;
    window.scrollTo(0,0);
    $('start').value=$('end').value=$('files').value='';
    $('notice').textContent='Use the same entity name for overlapping reports.';
    $('passwordForm').reset();$('assignedPassword').value='';
    state.rawQuery='';state.rawTable='';
    if($('editor').open)$('editor').close();
    if($('deleteDialog').open)$('deleteDialog').close();
    if($('chartDialog').open)$('chartDialog').close();
  }
  for(const a of sections){
    if(a===active)a.setAttribute('aria-current','page');
    else a.removeAttribute('aria-current');
  }
  const directoryKind={businesses:'business',societies:'society'}[current];
  document.title=active.textContent+' · SSM';
  for(const key of ['dashboard','directory','settings','user','seedlings','jobs','government','departments','market','properties','maps','entityProfile','crafting','projects','newsroom']){
    $(key).hidden=key!==current;
  }
  $('newsroom').replaceChildren();
  $('jobs').replaceChildren();
  $('government').replaceChildren();
  $('departments').replaceChildren();
  $('market').replaceChildren();
  if(current==='market')return marketPage(id,new URLSearchParams(query));
  if(current==='government'||current==='departments')return governmentPage(id,current,new URLSearchParams(query));
  $('properties').replaceChildren();
  $('maps').replaceChildren();
  if(current==='maps')return mapPage(id,new URLSearchParams(query));
  if(current==='newsroom'&&host){
    const params=new URLSearchParams(query);
    if(params.get('archive')==='1')params.set('tab','archive');
    return editorialPage(id,params);
  }
  if(current==='projects')return projects.page(id,new URLSearchParams(query).get('society'));
  if(current==='crafting'){
    preferred=undefined;
    return craftingPage(id,new URLSearchParams(query));
  }
  if(directoryKind&&target!==null){
    preferred=undefined;
    return showEntityProfile(id,current,directoryKind,target);
  }
  const result=await Promise.all([api('/api/profiles'),api('/api/entities'),
    host&&current==='businesses'?api('/api/admin/owners'):null,
    current==='seedlings'||current==='businesses'?getCrafting().catch(()=>null):null]);
  if(id!==routeId)return;
  [profiles,state.allEntities,owners,profileCatalog]=result;
  $('mini').replaceChildren(photo(session.user.username,profiles.avatar&&picture('avatar')));
  if(directoryKind){
    $('directory').hidden=false;
    reportPage(directoryKind,kind===directoryKind?name:preferred,new URLSearchParams(query).get('tab'));
  }
  else if(current==='dashboard')dashboard();
  else if(current==='user')account();
  else if(current==='seedlings')roster(new URLSearchParams(query));
  else if(current==='jobs')await jobsPage(id,profiles);
  else if(current==='properties')await propertyPage(id,new URLSearchParams(query));
  else if(current==='settings'){
    $('registrationStatus').textContent='';
    if(session.registrationCount!=null)await registrationQueue(id);
    if(host&&id===routeId){
      $('reviewPanel').hidden=false;
      $('showcasePanel').hidden=false;
      await Promise.all([imageQueue(id),showcaseSettings(id),mapUploadSettings(id)]);
    }
  }
  preferred=undefined;
}
async function start(){
  session=await api('/api/session');
  if(!session.user)return location.replace('/');
  host=session.user.role==='host';
  if(session.registrationCount!=null)registrationCount(session.registrationCount);
  $('sections').querySelector('a[href="#newsroom"]').hidden=!host||demoMode;
  $('signedIn').textContent=session.user.username+' · '+labelFor(session.user.role);
  show('accountBar',true);show('adminToggle',host);show('updateToggle',host);
  show('backupToggle',host);
  if(demoMode){
    $('demoStrip').hidden=false;
    $('sections').querySelector('a[href="#properties"]').hidden=true;
    $('sections').querySelector('a[href="#jobs"]').hidden=true;
    $('sections').querySelector('a[href="#government"]').hidden=true;
    $('sections').querySelector('a[href="#departments"]').hidden=true;
    $('sections').querySelector('a[href="#market"]').hidden=true;
    $('sections').querySelector('a[href="#maps"]').hidden=true;
    $('logout').textContent='Exit demo';
    $('sections').querySelector('a[href="#settings"]').hidden=true;
    document.querySelector('h1 a').href='/demo/';
  }
  window.addEventListener('hashchange',()=>refresh().catch(problem));
  await refresh();
}
async function loadBackups(){
  const list=$('backupList');
  list.replaceChildren();
  const copies=await api('/api/admin/backups');
  if(!copies.length)list.append(note('No manual backups yet.'));
  for(const copy of copies){
    const entry=el('div'), title=el('span',new Date(copy.created).toLocaleString(),'grow');
    const size=el('small',fmt(copy.size)+' bytes');
    const form=el('form',undefined,'row'), password=el('input');
    form.hidden=true;
    form.method='post';
    password.type='password';password.autocomplete='current-password';password.required=true;
    const save=el('button','Download SQLite','primary'), result=el('small');
    result.role='status';
    form.append(labeled('Current Host password',password),save,result);
    form.onsubmit=async event=>{
      event.preventDefault();
      const body=JSON.stringify({name:copy.name,password:password.value});
      password.value='';save.disabled=true;result.textContent='Preparing download…';
      try{
        const response=await fetch('/api/admin/backups/download',{method:'POST',body,
          headers:{'Content-Type':'application/json','X-SSM-Request':'1'}});
        if(!response.ok)throw Error((await response.json()).error);
        saveFile(await response.blob(),copy.name,60000);
        result.textContent='Download started. Store this copy privately.';
      }catch(e){result.textContent=e.message}
      finally{save.disabled=false}
    };
    entry.append(row(title,size,button('Download',()=>{
      password.value='';result.textContent='';form.hidden=!form.hidden;
      if(!form.hidden)password.focus();
    })),form);
    list.append(entry);
  }
}
$('backupToggle').onclick=async()=>{
  const open=$('backupPanel').classList.toggle('hidden')===false;
  $('backupStatus').textContent='';
  $('backupList').replaceChildren();
  if(open)try{await loadBackups()}catch(e){problem(e)}
};
$('createBackup').onclick=async()=>{
  const action=$('createBackup'), status=$('backupStatus');
  action.disabled=true;status.textContent='Creating and verifying the database copy…';
  try{
    await post('/api/admin/backups');
    status.textContent='Backup verified and saved on the server.';
    await loadBackups();
  }catch(e){status.textContent=e.message}
  finally{action.disabled=false}
};
start().catch(problem);

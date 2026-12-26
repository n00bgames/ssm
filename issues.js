'use strict';

async function latestIssueCard(box){
  try{
    const response=await fetch('/api/issues?latest=1');
    if(!response.ok)return;
    const [issue]=await response.json();
    if(!issue)return;
    const cover=document.createElement('img'),read=document.createElement('a'),
      archive=document.createElement('a'),label=document.createElement('small'),
      title=document.createElement('h2'),copy=document.createElement('div');
    label.textContent='Latest issue  ·  '+issue.published.slice(0,10);
    title.textContent=issue.title;
    cover.src='/api/issues/page?id='+issue.id+'&page=0';
    cover.alt='';
    read.href='/issues/'+issue.id;
    archive.href='/issues';
    archive.textContent='All issues →';
    copy.append(label,title);
    if(issue.summary){
      const intro=document.createElement('p');
      intro.textContent=issue.summary;
      copy.append(intro);
    }
    read.append(cover,copy);
    box.replaceChildren(read,archive);
    box.hidden=false;
  }catch{/* A newspaper outage must never interrupt sign-in. */}
}
if(document.getElementById('latestIssue'))latestIssueCard(document.getElementById('latestIssue'));

async function manageIssues(id,page){
  const path='/api/admin/issues',issues=await api(path);
  if(id!==routeId)return;
  function open(label,url){
    const a=el('a',label);
    a.href=url;a.target='_blank';a.rel='noopener';
    return a;
  }
  const box=el('article'),title=el('input'),summary=el('textarea'),files=el('input'),
    ordered=el('ol'),status=el('p'),form=el('div',undefined,'issueForm');
  box.append(row(el('h3','New issue'),open('Public archive ↗','/issues')),
    importGuide('Import a newspaper',
      'Choose one PDF or upload PNG, JPEG or WebP pages. Put the cover first, check the order and save a private draft. Preview before publishing to the front page, archive and /ssm news.',
      'Up to 24 pages and 32 MiB total. Image pages can be up to 24 MP each. Only rendered pages are saved.'));
  title.maxLength=120;title.required=true;summary.maxLength=400;summary.rows=2;
  files.type='file';files.multiple=true;files.accept='application/pdf,image/png,image/jpeg,image/webp';
  for(const [caption,input] of [['Issue title',title],['Short description (optional)',summary],['One PDF or ordered images',files]]){
    const label=el('label',caption);
    label.append(input);form.append(label);
  }
  status.setAttribute('role','status');
  let selected=[];
  function showOrder(){
    ordered.replaceChildren();
    selected.forEach((file,i)=>{
      const item=el('li'),move=delta=>{
        const j=i+delta;
        [selected[i],selected[j]]=[selected[j],selected[i]];
        showOrder();
      };
      const controls=row(el('span',file.name));
      if(i)controls.append(button('↑ Earlier',()=>move(-1)));
      if(i<selected.length-1)controls.append(button('↓ Later',()=>move(1)));
      controls.append(button('Remove',()=>{selected.splice(i,1);showOrder()}));
      item.append(controls);ordered.append(item);
    });
  }
  files.onchange=()=>{selected.push(...files.files);files.value='';showOrder()};
  const save=button('Save private draft',async()=>{
    if(!title.reportValidity())return;
    if(!selected.length||selected.length>24||selected.reduce((sum,f)=>sum+f.size,0)>33554432)
      throw Error('Choose up to 24 pages, 32 MiB total.');
    const meta=JSON.stringify({title:title.value,summary:summary.value,sizes:selected.map(f=>f.size)});
    status.textContent='Preparing pages…';
    try{
      await api(path+'/upload',{method:'POST',body:new Blob([meta+'\n',...selected])});
      await refresh();
    }finally{status.textContent=''}
  });
  box.append(form,ordered,row(save,status));
  page.append(box,el('h3','Issues · '+issues.length));
  for(const issue of issues){
    const card=el('article',undefined,'issueEntry'),img=el('img'),body=el('div'),live=!!issue.published;
    img.src=path+'/page?id='+issue.id+'&page=0';img.alt='';img.loading='lazy';
    body.append(el('small',(live?'Published':'Private draft')+' · '+(issue.published||issue.created).slice(0,10)+' · '+issue.pages+' pp.'),
      el('h3',issue.title),note(issue.summary));
    const change=(action,question)=>async()=>{
      if(!confirm(question+'\n\n'+issue.title))return;
      await post(path,{action,id:issue.id});await refresh();
    };
    const actions=row(open(live?'Read issue ↗':'Preview ↗',live?'/issues/'+issue.id:path+'/preview?id='+issue.id));
    if(live)actions.append(button('Withdraw',change('withdraw','Remove this issue from public access? Copies already saved by readers cannot be recalled.')));
    else actions.append(button('Publish',change('publish','Make every page visible to anyone, including signed-out visitors?')),
      button('Delete draft',change('delete','Permanently delete this draft and its pages?'),'danger'));
    body.append(actions);card.append(img,body);page.append(card);
  }
}

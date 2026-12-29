'use strict';

async function governmentPage(id,section,params){
  const page=$(section),gov=section==='government',path='/api/government';
  const scopes=await api(path);
  if(id!==routeId)return;
  const society=el('select'),head=row(el('h2',gov?'Government':'Departments','grow'));
  page.append(head);
  if(!scopes.length){page.append(note('No societies available to this account.'));return}
  for(const s of scopes)option(society,s.entity,s.entity);
  const entity=scopes.find(s=>s.entity===params.get('society'))?.entity||scopes[0].entity;
  society.value=entity;
  const url=(target,other={})=>target+'?'+new URLSearchParams({society:entity,...other});
  society.onchange=()=>location.hash=section+'?'+new URLSearchParams({society:society.value});
  head.append(labeled('Society',society),link(gov?'Departments →':'Government →',url(gov?'departments':'government'),'more'));
  const data=await api(path+'?'+new URLSearchParams({entity}));
  if(id!==routeId)return;
  const {positions,departments,manage}=data;
  const selected=departments.find(d=>String(d.id)===params.get('department'))||departments[0];
  function panel(name){
    const box=el('section',undefined,'panel civicPanel');
    box.append(el('h2',name));page.append(box);return box;
  }
  async function act(action,fields={}){
    const result=await post(path,{action,entity,...fields});
    if(id!==routeId)return;
    if(action==='department'&&!fields.id)location.hash=url('departments',{department:result.id});
    else await refresh();
  }
  function text(value='',hint='',max=150){
    const input=el('input');input.maxLength=max;input.value=value;input.placeholder=hint;return input;
  }
  if(gov){
    const box=panel('Government type');
    if(manage){
      const type=text(data.type,'e.g. Parliamentary republic');
      box.append(row(labeled('Type',type),button('Save type',()=>act('type',{type:type.value}),'primary')));
    }else box.append(note(data.type||'No government configured yet.'));
    if(!data.type){if(manage)box.append(note('Save a type to create positions and departments.'));return}
    const offices=panel('Positions & duties');
    function edit(position={}){
      const title=text(position.title,'e.g. Health Minister'),duties=el('textarea');
      duties.maxLength=5000;duties.rows=4;duties.value=position.duties||'';
      duties.placeholder='Enter one responsibility per line.';
      const form=el('div',undefined,'civicForm');
      form.append(labeled('Position title',title),labeled('Duties',duties),
        row(button('Cancel',()=>form.remove()),button('Save position',()=>act('position',
          {id:position.id,title:title.value,duties:duties.value}),'primary')));
      offices.querySelector('.civicForm')?.remove();offices.children[0].after(form);title.focus();
    }
    if(manage)offices.append(button('Add position',()=>edit(),'primary'));
    if(!positions.length)offices.append(note('No positions yet.'));
    for(const p of positions){
      const detail=el('article',undefined,'civicRecord'),line=row(el('h3',p.title,'grow'));
      if(manage)line.append(button('Edit',()=>edit(p)),button('Remove',()=>{
        if(confirm('Remove this position? Its holders will stay in their departments.'))return act('removePosition',{id:p.id});
      },'bad'));
      detail.append(line,el('p',p.duties,'civicDuties'));
      const holders=departments.flatMap(d=>d.members.filter(m=>m.position===p.id).map(m=>[m,d]));
      for(const [m,d] of holders)detail.append(link(m.name+' · '+d.name,url('departments',{department:d.id}),'entry'));
      if(!holders.length)detail.append(note('Vacant'));
      offices.append(detail);
    }
    offices.append(link('Manage departments and appointments →',url('departments'),'more'));
    return;
  }
  if(!data.type){page.append(note('Set a government type before adding departments.'),link('Open Government',url('government'),'more'));return}
  const box=panel(data.type),picker=el('select');
  for(const dept of departments)option(picker,dept.id,dept.name);
  if(selected){
    picker.value=selected.id;picker.onchange=()=>location.hash=url('departments',{department:picker.value});
    const controls=row(labeled('Department',picker));
    if(manage)controls.append(button('Rename',()=>{
      const name=prompt('Department name',selected.name);
      if(name)return act('department',{id:selected.id,name});
    }),button('Remove',()=>{
      if(confirm('Remove this empty department?'))return act('removeDepartment',{id:selected.id});
    },'bad'));
    box.append(controls);
  }else box.append(note('No departments yet.'));
  if(manage){
    const name=text('','e.g. Public Works',200);
    box.append(row(labeled('New department',name),button('Add department',()=>act('department',{name:name.value}),'primary')));
  }
  if(!selected)return;
  const dept=selected.id,staff=panel(selected.name+' · Members');
  function positionSelect(value){
    const list=el('select');
    option(list,'','No position');
    for(const p of positions)option(list,p.id,p.title);
    list.value=value||'';return list;
  }
  if(manage){
    const person=el('select'),position=positionSelect();
    option(person,'','Choose a Seedling or Cultivator');
    data.candidates.forEach((p,i)=>option(person,i,p.name+(p.parent?' · '+p.parent:'')+
      (p.seedling?' · Seedling':' · Cultivator')+' · '+p.account));
    staff.append(row(labeled('Seedling or Cultivator',person),labeled('Position',position),button('Assign',()=>{
      const p=data.candidates[person.value];
      if(!p)throw Error('Select a Seedling or Cultivator.');
      return act('assign',{department:dept,owner:p.owner,seedling:p.seedling,cultivator:p.cultivator,position:Number(position.value)||null});
    },'primary')));
  }
  const jobs=selected.members.some(m=>m.mine)?await api('/api/jobs'):[];
  if(id!==routeId)return;
  if(!selected.members.length)staff.append(note('No members assigned.'));
  for(const m of selected.members){
    const record=el('article',undefined,'civicRecord');
    const line=row(el('h3',m.name+' · '+(m.cultivator?'Cultivator':'Seedling')+(m.mine?' · Yours':''),'grow'));
    if(manage){
      const role=positionSelect(m.position);
      line.append(labeled('Position',role),button('Update position',()=>act('appoint',{id:m.id,position:Number(role.value)||null})),
        button('Unassign',()=>{
          if(confirm('Remove this assignment and its job links? The original jobs will stay saved.'))return act('removeMember',{id:m.id});
        },'bad'));
    }else line.append(el('strong',positions.find(p=>p.id===m.position)?.title||'Member'));
    record.append(line);
    for(const j of m.jobs){
      const line=row(el('span',j.title+' · '+j.business,'grow'));
      if(m.mine)line.append(button('Unlink',()=>act('unlink',{id:m.id,job:j.id})));
      record.append(line);
    }
    if(m.mine){
      const available=jobs.filter(j=>!m.jobs.some(other=>other.id===j.id));
      record.append(note('Link a job to share its title and business with this society. Your shifts and JSON stay private.'));
      if(available.length){
        const choices=el('select');
        for(const j of available)option(choices,j.id,j.title+' · '+j.business);
        record.append(row(labeled('My jobs',choices),button('Link job',()=>act('link',{id:m.id,job:Number(choices.value)}))));
      }
      record.append(link('Open Jobs →','jobs','more'));
    }
    staff.append(record);
  }
  if(!selected.finance)return;
  const finance=panel('Department finances'),file=el('input'),summary=el('div'),status=el('small');
  file.type='file';file.accept='.zip,application/zip';status.role='status';
  finance.append(note('Each finance ZIP is a separate snapshot. Overlapping periods are never added together. Sender and recipient names are omitted.'),
    row(labeled('Finance ZIP · up to 20 MiB',file),button('Import finances',async()=>{
      const source=file.files[0];if(!source)throw Error('Choose a finance ZIP.');
      if(source.size>20*1024*1024)throw Error('Choose a ZIP up to 20 MiB.');
      const result=await api(path+'/finance?'+new URLSearchParams({entity,department:dept,filename:source.name}),{method:'POST',body:source});
      status.textContent=result.status;file.value='';await render({report:result.id});
    },'primary')),status,summary);
  let request=0;
  async function render(filters={}){
    const step=++request;
    const f=await api(path+'?'+new URLSearchParams({entity,finance:dept,...filters}));
    if(step!==request||id!==routeId)return;
    if(!f.reports.length){summary.replaceChildren(note('No finance snapshots yet.'));return}
    const snapshots=el('select');
    for(const r of f.reports)option(snapshots,r.id,'Tau '+r.first_tau+'–'+Math.floor(r.last_hour/24)+' · Hour '+r.last_hour+' · Imported '+r.imported+' UTC');
    snapshots.value=f.report;snapshots.onchange=()=>render({report:snapshots.value}).catch(problem);
    const daily=el('details');
    daily.append(el('summary','Daily balances and flows'),table(f.daily));
    const pages=row(el('h3','Transactions · '+f.count,'grow'));
    const move=delta=>render({report:f.report,offset:f.offset+delta});
    if(f.offset)pages.append(button('Previous 50',()=>move(-50)));
    if(f.offset+50<f.count)pages.append(button('Next 50',()=>move(50)));
    summary.replaceChildren(labeled('Snapshot',snapshots),
      cards([['Closing balance',f.balance],['Income',f.income],['Expenditure',f.expenditure],['Net flow',f.income-f.expenditure]]),
      el('h3','Categories'),table(f.categories),daily,pages,table(f.transactions));
  }
  await render();
}

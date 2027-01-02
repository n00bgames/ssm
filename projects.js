'use strict';

const projects=(()=>{
  const endpoint='/api/projects';
  const hash=entity=>'projects?'+new URLSearchParams({society:entity});
  const num=n=>n.toLocaleString();
  let draft;
  const clinic={
    id:1,title:'Restock the clinic',product:'Cold Compress',units:90,status:'active',holds:{},
    tasks:[
      {title:'Gather cooling herbs',units:90,skill:'garden',level:3},
      {title:'Prepare herbal packs',units:90,skill:'brew',level:5,station:'Clinic workbench'},
      {title:'Deliver cold compresses',units:90,station:'Willow Basin clinic'}
    ]
  };
  function prepare(data){
    draft=data;
    location.hash=hash(data.entity);
  }
  function restock(entity,product,target){
    prepare({entity,product,target});
  }
  function fromPlan(c,target,p,stock,readings){
    const name=k=>c.items.get(k).name;
    const tasks=[];
    for(const [k] of p.source)tasks.push({title:'Source '+name(k),units:p.remaining.get(k)});
    for(const step of p.steps){
      const r=step.recipe;
      tasks.push({title:'Make '+[...step.products].map(name).join(' + '),units:step.runs,
        station:[step.station?name(step.station):'Station unknown','recipe '+r.id,'runs'].join(' · '),
        ...(step.known&&r.level>0?{skill:r.skill,level:r.level}:{})});
    }
    const holds=Object.fromEntries([...p.used].filter(([k])=>k!==target)
      .map(([k,n])=>[readings.get(k).resource,n]));
    prepare({entity:stock.entity,product:name(target),units:p.remaining.get(target),tasks,holds,
      snapshot:stock.snapshot,returnTo:location.hash.slice(1)});
  }

  function field(value='',numeric=false){
    const input=el('input');
    input.required=true;
    if(numeric){input.type='number';input.min=1;input.max=1000000000}
    else input.maxLength=160;
    input.value=value;
    return input;
  }
  function reservations(panel,stock,previous={},proposed=previous){
    const rows=el('div'), choose=el('select'), entries=new Map();
    option(choose,'','Choose a supply');
    const free=new Map(stock.items.map(i=>[i.resource,stock.stale?0:
      Math.max(0,i.quantity-i.reserved+(Object.hasOwn(previous,i.resource)?previous[i.resource]:0))]));
    const add=(name,n)=>{
      if(!name||entries.has(name))return;
      const max=free.get(name)||0;
      const count=field(n,true);
      count.max=max;
      entries.set(name,count);
      const line=row(labeled(name+' · '+num(max)+' available',count),
        button('Remove',()=>{entries.delete(name);line.remove()}));
      rows.append(line);
    };
    for(const [name,n] of Object.entries(proposed))add(name,n);
    for(const [name,n] of free)if(n)option(choose,name,name+' · '+num(n));
    choose.onchange=()=>{add(choose.value,1);choose.value=''};
    panel.append(el('h4','Reserve materials'),note(stock.stale?
      'Stock is stale. Remove holds or import a current report before reserving supplies.':
      'Reservations reduce what other plans can use in SSM. They never move items in SEED.'),rows);
    if(choose.options.length>1)panel.append(labeled('Add a reservation',choose));
    else if(!rows.children.length)panel.append(note('No stock available to reserve.'));
    return ()=>Object.fromEntries([...entries].map(([name,input])=>[name,input.valueAsNumber]));
  }
  function requirement(c,t){
    return [t.station,t.skill?(c?.skills.get(t.skill)?.name||'Skill unavailable')+' Lv '+t.level:''].filter(Boolean).join(' · ');
  }
  function edit(panel,board,c,send,initial={},review=false){
    const form=el('form',undefined,'panel projectForm');
    const {stock}=board;
    const cancel=button('Discard',()=>panel.replaceChildren());
    form.append(row(el('h3',review?'Review inventory':'New project','grow'),cancel));
    panel.replaceChildren(form);
    if(initial.returnTo)form.append(link('← Back to Progressions',initial.returnTo));
    if(!review&&initial.snapshot&&stock.snapshot!==initial.snapshot){
      form.append(note('Inventory changed. Refresh the original plan before starting this project.'));
      return;
    }
    const fields=new Map();
    const product=field(initial.product);
    const item=stock.items.find(i=>i.resource===initial.product);
    const amount=initial.target?initial.target-(item?.quantity||0):initial.units;
    if(initial.target&&(!item||stock.stale||amount<=0)){
      form.append(note('The shortage changed. Check the latest stockpile before starting this project.'));
      return;
    }
    const units=field(amount??1,true), title=field(initial.product?'Restock '+initial.product:'');
    function add(t={}){
      const task=field(t.title), count=field(t.units??1,true);
      const line=row(labeled('Task',task),labeled(t.station?.endsWith('· runs')?'Runs':'Units',count),
        button('Remove',()=>{line.remove();fields.delete(task)}));
      if(t.station||t.skill)line.append(el('small',requirement(c,t)));
      fields.set(task,()=>({...t,title:task.value,units:count.valueAsNumber}));
      lines.append(line);
    }
    const lines=el('div');
    if(!review){
      form.append(note('Visible to everyone with report access for '+board.entity+'. Enter only the extra units needed.'),
        row(labeled('Project name',title),labeled('Finished item',product),labeled('Units needed',units)));
      if(initial.target)form.append(note(num(initial.target)+' target − '+num(item.quantity)+' observed = '+num(amount)+' needed.'));
      form.append(el('h4','Work order'),lines,button('+ Add task',()=>add()));
      if(initial.tasks){
        form.append(note('Recipe quantities count runs. Sourcing and delivery quantities count items. Check each route and reservation before creating.'));
        for(const task of initial.tasks)add(task);
      }
      add({title:initial.product?'Deliver '+initial.product:'',units:amount??1});
    }else form.append(note('Compare current counts with your holds. Delivery records will stay unchanged.'));
    const holds=reservations(form,stock,review?initial.holds:{},initial.holds||{});
    const save=button(review?'Confirm review':'Create project',async()=>{
      if(!form.reportValidity())return;
      const data={holds:holds(),snapshot:stock.snapshot};
      if(review)return send('review',initial,data);
      return send('create',null,{...data,title:title.value,product:product.value,units:units.valueAsNumber,
        tasks:[...fields.values()].map(read=>read())});
    },'primary');
    form.onsubmit=e=>{e.preventDefault();save.click()};
    form.append(save);
    if(!review)title.focus({preventScroll:true});
    form.scrollIntoView({block:'nearest'});
  }

  function taskRow(t,index,project,board,c,roster,send){
    const line=el('div',undefined,'projectTask'), description=el('div',undefined,'grow');
    const running=project.status==='active';
    description.append(el('strong',num(t.units)+' × '+t.title));
    if(t.station||t.skill)description.append(el('small',requirement(c,t)));
    const state=t.delivered?'Delivered':t.volunteer?'Promised':'Open';
    description.append(el('small',state+(t.volunteer?' · '+t.volunteer:''),t.delivered?'good':t.volunteer?'pledged':'muted'));
    line.append(description);
    if(!running||!board.participate)return line;
    if(!t.volunteer&&roster.length){
      const choices=el('select');
      choices.setAttribute('aria-label','Volunteer for '+t.title);
      const matches=c&&t.skill?matchRecipe(c.skills,t,roster):null;
      if(matches)description.append(el('small',matches.ready.length?'Skills met · '+matches.ready.join(', '):'No verified skill match'));
      const sorted=[...roster].sort((a,b)=>Number(matches?.ready.includes(b.name))-Number(matches?.ready.includes(a.name)));
      for(const s of sorted)option(choices,s.name,s.label);
      line.append(choices,button('Claim',()=>send('claim',project,{index,name:choices.value}),'primary'));
    }else if(t.volunteer&&(t.mine||board.manage)){
      if(t.delivered)line.append(button('Undo delivery',()=>send('undo',project,{index})));
      else line.append(button('Release',()=>send('release',project,{index})),
        button('Mark delivered',()=>send('deliver',project,{index}),'primary'));
    }
    return line;
  }
  function card(p,board,c,roster,send){
    const active=p.status==='active', {stock}=board;
    const panel=el('article',undefined,'panel projectCard');
    panel.id='project-'+p.id;
    panel.tabIndex=-1;
    const done=p.tasks.filter(t=>t.delivered).length;
    const promised=p.tasks.filter(t=>t.volunteer&&!t.delivered).length;
    const observed=stock.items.find(i=>i.resource===p.product);
    const meter=el('progress');
    meter.max=p.tasks.length;meter.value=done;
    meter.setAttribute('aria-label','Tasks delivered');
    const caption=demoMode?'Willow Basin · Goal of 150':active?'Work order · '+p.id:p.status==='complete'?'Completed':'Cancelled';
    panel.append(el('small',caption,'projectKicker'),el('h3',p.title),
      withItemIcon(el('p',num(p.units)+' × '+p.product+' requested · '+(observed?num(observed.quantity)+' observed'+
        (observed.reserved?' · '+num(observed.reserved)+' reserved':''):'No matching stock count')),p.product),
      meter,el('strong',done+' delivered · '+promised+' promised · '+(p.tasks.length-promised-done)+' open','projectTally'));
    const holds=Object.entries(p.holds);
    if(holds.length){
      const reserved=note('Reserved here');
      for(const [name,n] of holds)reserved.append(' · ',withItemIcon(el('span',num(n)+' × '+name),name));
      panel.append(reserved);
    }
    if(active&&stock.snapshot!==p.snapshot)panel.append(el('p','Inventory changed. Review reservations before using this plan. Deliveries are unchanged.','bad'));
    for(const [i,t] of p.tasks.entries())panel.append(taskRow(t,i,p,board,c,roster,send));
    if(board.manage&&active){
      const editor=el('div'), actions=row(button('Review inventory',()=>edit(editor,board,c,send,p,true)),
        button('Cancel project',()=>{if(confirm('Cancel this project and release all reservations?'))return send('cancel',p)}));
      if(done===p.tasks.length)actions.append(button('Complete project',()=>send('complete',p),'primary'));
      panel.append(actions,editor);
    }
    return panel;
  }

  async function page(id,requested,focus){
    const root=$('projects');
    root.replaceChildren(el('h2','Society Projects'),note('Loading projects…'));
    const scopes=demoMode?[{entity:'Willow Basin'}]:await api(endpoint);
    if(id!==routeId)return;
    root.lastChild.remove();
    if(!scopes.length){
      root.append(note('You need society report access to view projects. Ask your Host to grant it.'),link('Explore societies','societies'));
      return;
    }
    const entity=demoMode?scopes[0].entity:requested||scopes[0].entity, picker=el('select');
    for(const s of scopes)option(picker,s.entity,s.entity);
    picker.value=entity;
    picker.onchange=()=>{location.hash=hash(picker.value)};
    const controls=row(labeled('Society',picker),button('Refresh',()=>refresh()));
    if(!demoMode)root.append(controls);
    if(!picker.value){root.append(note('Society unavailable. Choose another society.'));return}
    const query=new URLSearchParams({entity});
    const [board,people,c]=await Promise.all([
      demoMode?api('/api/stockpiles/planning?kind=society&'+query).then(stock=>{
        clinic.snapshot=stock.snapshot;
        return {entity,stock,participate:true,projects:[clinic]};
      }):api(endpoint+'?'+query),
      api('/api/profiles?view=skills'),getCrafting().catch(()=>null)
    ]);
    if(id!==routeId)return;
    const roster=people.map(p=>({name:p.name,label:seedlingLabel(p),levels:c?skillLevels(c,p.skills):new Map()}));
    const {stock}=board;
    const editor=el('div');
    if(board.manage)controls.append(button('New project',()=>edit(editor,board,c,send),'primary'));
    if(demoMode)root.append(note('Practice with fictional supplies and skills. Claim a task and mark it delivered. Reload to reset.'));
    else if(!board.participate)root.append(note('Read-only access'));
    else if(!people.length)root.append(link('Add a Seedling to volunteer →','seedlings'));
    else root.append(note('Skill matches are private. Claiming shares the selected Seedling’s name with society report viewers.'));
    root.append(editor);
    if(stock.latest!=null)root.append(el('p','Inventory · τ '+Math.floor(stock.latest/24)+(stock.stale?' · Stale snapshot':''),'muted'));
    const archive=el('details',undefined,'projectArchive');
    archive.append(el('summary','Past projects'));
    const active=board.projects.filter(p=>p.status==='active');
    if(!active.length)root.append(note('No active projects for '+entity+'.'));
    for(const p of board.projects)(p.status==='active'?root:archive).append(card(p,board,c,roster,send));
    if(archive.children.length>1)root.append(archive);
    if(board.manage&&draft?.entity===entity){
      const initial=draft;draft=null;
      edit(editor,board,c,send,initial);
    }
    if(focus){
      const target=$('project-'+focus);
      if(target?.parentElement===archive)archive.open=true;
      target?.focus({preventScroll:true});
      target?.scrollIntoView({block:'nearest'});
    }
    async function send(action,p,data={}){
      if(id!==routeId)return;
      let result=p;
      if(demoMode){
        const t=p.tasks[data.index];
        if(action==='claim'){t.mine=true;t.volunteer=data.name}
        if(action==='release'){delete t.mine;delete t.volunteer}
        if(action==='deliver'||action==='undo')t.delivered=action==='deliver';
        const next=card(p,board,c,roster,send);
        $('project-'+p.id).replaceWith(next);
        next.querySelectorAll('.projectTask')[data.index].querySelector('button')?.focus();
        return;
      }else{
        result=await post(endpoint,{entity,action,id:p?.id,revision:p?.revision,...data});
      }
      if(id===routeId){
        $('problem').textContent='';
        await page(++routeId,entity,result.id);
      }
    }
  }
  return {page,restock,fromPlan};
})();

'use strict';

function renderStockpiles(target,range,property=null){
  const view=el('div',undefined,'stockView'), heading=el('div'), periods=el('div',undefined,'row');
  const intro=el('div',undefined,'panel'), body=el('div');
  const labels={empty:'Out of stock',low:'Below minimum',risk:'≤7 tau left',refill:'Below target',
    missing:'No reading',stale:'Stale',met:'At target',observed:'In stock'};
  const preferences=state.stockPrefs??={window:7};
  let data,serial=0,selected='',term='',filter='all',order='priority',branch=null;
  const business=!property&&state.data.entity_kind==='business',directory=el('div');
  const endpoint=property?'/api/properties/stockpiles':'/api/stockpiles';
  const report=property?{entity:property.name,entity_kind:property.kind}:state.data;
  heading.append(el('h2','Stockpiles'),note(property?'Counts and targets for this '+property.kind+' only.':'Shared targets for '+report.entity));
  for(const period of [7,30,90]){
    const b=button(period+' tau',async()=>{
      preferences.window=period;
      await refreshStock();
    });
    b.dataset.period=period;
    periods.append(b);
  }
  const top=row(heading,periods);
  top.classList.add('stockHead');
  intro.append(top);
  view.append(directory,intro,body);
  target.append(view);
  const tau=h=>h==null?'—':'τ '+Math.floor(h/24)+(business||property?'':' · '+String(h%24).padStart(2,'0')+':00');
  const eta=x=>x.remaining==null?'—':x.remaining===0?'0':x.remaining<.1?'<0.1':fmt(Math.round(x.remaining*10)/10);
  const severity=x=>Object.keys(labels).indexOf(x.status);
  const flag=x=>el('span',labels[x.status],'stockFlag '+x.status);
  const priority=(a,b)=>Number(!!b.goal)-Number(!!a.goal)||severity(a)-severity(b)||
    (b.replenish||0)-(a.replenish||0)||a.resource.localeCompare(b.resource);

  async function refreshStock(){
    const run=++serial;
    for(const b of periods.children)b.setAttribute('aria-pressed',Number(b.dataset.period)===preferences.window);
    body.replaceChildren(note('Reading inventory snapshots…'));
    try{
      const response=await api(endpoint+'?'+range+'&window='+preferences.window+(branch?'&branch='+branch:''));
      if(run!==serial||!view.isConnected||(!property&&range!==state.appliedRange))return;
      data=response;
      if(property){
        property.revision=data.property.revision;
        const panel=el('section',undefined,'panel branchPanel');
        directory.replaceChildren(panel);
        renderCounts(directory,panel,data,property,()=>refreshStock(),row(el('h2',property.name+' · Storage')));
      }
      if(business){
        branch=data.branch;
        renderBranches(directory,data,async id=>{
          branch=id;selected=term='';filter='all';await refreshStock();
        });
        intro.hidden=!branch;
        if(!branch){body.replaceChildren();return}
        heading.replaceChildren(el('h2',data.branches.find(b=>b.id===branch).name+' · Stockpiles'),note('Targets apply only to this branch.'));
      }
      draw();
    }catch(e){
      if(run===serial)body.replaceChildren(el('p',e.message,'bad'),button('Retry',refreshStock));
    }
  }

  function draw(){
    const watched=data.items.filter(x=>x.goal),urgent=data.items.filter(x=>['empty','low','risk'].includes(x.status));
    const metrics=cards([['Watched',watched.length,property?'This '+property.kind:business?'This branch':'Shared by this society'],
      ['Needs attention',urgent.length,'Below minimum, empty or ≤7 tau left'],
      ['Below target',watched.filter(x=>x.replenish>0).length,'Known shortfalls'],
      ['Check data',data.items.filter(x=>['stale','missing'].includes(x.status)).length,'Missing or stale readings']]);
    const freshness=el('div',undefined,'stockDates');
    freshness.append(el('strong','Inventory '+tau(data.latest)));
    if(!property)freshness.append(
      el('span',business?'Latest business count '+tau(data.clocks.counts):'Latest statistics '+tau(data.clocks.statistics)),el('span','Latest finance '+tau(data.clocks.finance)));
    if(data.latest!=null)freshness.append(el('span',data.observed+' / '+data.days+' tau observed'));
    intro.replaceChildren(top,freshness);
    if(data.latest==null)intro.append(note(property?'Finish a count to see supplies and set targets. Drafts stay out of inventory.':business?'No finished count in this range. Check the dates or record a count for this branch.':'No inventory snapshots in this range. Check the dates or import a society statistics ZIP.'));
    if(data.stale)intro.append(el('p','The inventory is at least 48 simulation hours behind the last report in this range. Restock and depletion estimates are paused.','bad'));
    if(data.through<Math.max(...Object.values(data.clocks)))intro.append(note('Historical view. Targets are shared with the current watchlist.'));
    const info=el('details'),help=el('summary','How estimates work');
    info.append(help,note('The window ends at the last stock snapshot in your report range. Each tau uses its final snapshot. A missing item is unknown, even when an earlier snapshot listed it.'),
      note('Net per tau divides the change from first to last observation by elapsed simulation hours and scales it to 24 hours. Tau left assumes that decline continues from the last reading. It needs at least three observations covering at least half of the window. A dash means no estimate.'),
      note('To restock is the gap to your target. Forecasts and gaps use snapshots only. '+(property?'Each property has independent counts.':business?'Sales do not establish on-hand inventory.':'The Resources tab lists production, consumption and decay separately.')));
    intro.append(info);
    body.replaceChildren(metrics);
    if(!data.items.length)return;
    const toolbar=el('div',undefined,'row'),search=el('input'),pick=el('select'),sort=el('select'),
      list=el('div',undefined,'panel'),wrap=el('div',undefined,'tablewrap'),detail=el('div'),count=note('');
    search.type='search';search.placeholder='Find a supply';search.value=term;
    for(const [value,title] of [['all','All supplies'],['watched','Watchlist'],['urgent','Needs attention'],
      ['refill','Restock list'],['falling','Declining'],['unknown','Missing or stale']])option(pick,value,title);
    for(const [value,title] of [['priority','Watchlist first'],['eta','Shortest supply'],['gap','Largest shortfall'],
      ['stock','Most in stock'],['name','Name']])option(sort,value,title);
    pick.value=filter;sort.value=order;
    toolbar.append(labeled('Search',search),labeled('Show',pick),labeled('Sort',sort));
    const hint=data.editable?'Select a supply to inspect its history or set a minimum and target.':
      demoMode?'Example watchlist · Select a supply to explore its history. The demo is read-only.':
      'Select a supply to inspect its history. The Host can grant editing in Settings.';
    list.append(toolbar,note(hint),count,wrap);
    body.append(detail,list);

    function details(item,focus){
      selected=item.resource;
      const box=el('div',undefined,'panel'),title=el('h2',item.resource),first=item.history[0],last=item.history.at(-1);
      withItemIcon(title,item.resource);
      title.tabIndex=-1;
      const close=button('Close',()=>{selected='';detail.replaceChildren();search.focus({preventScroll:true})});
      const head=row(title,flag(item),close);head.classList.add('stockHead');
      box.append(head);
      if(item.replenish>0)box.append(el('p','Restock '+fmt(item.replenish)+' units to reach '+fmt(item.goal.target)+'.','stockCallout'));
        if(!property&&!business&&item.replenish>0&&!data.stale&&data.through>=Math.max(...Object.values(data.clocks))){
          if(demoMode)head.insertBefore(link('View projects','projects'),close);
          else if(data.canOrganize){
            head.insertBefore(button('Start project',()=>projects.restock(data.entity,item.resource,item.goal.target)),close);
          }
        }
        if(!property&&item.replenish>0&&item.goal.target<=1000000&&data.through>=Math.max(...Object.values(data.clocks))){
        const scope={entity:data.entity,kind:business?'business':'society',branch};
        getCrafting().then(c=>{
          if(!c||!box.isConnected)return;
          const key=progressions.findItem(c,item.resource);
          if(key&&c.made.has(key)){
            head.insertBefore(button('Plan restock',()=>progressions.start(key,item.goal.target,scope),'primary'),close);
          }
        }).catch(()=>{ /* Stock history remains usable without a catalog. */ });
      }
      if(last){
        box.append(note('Last seen '+fmt(last[1])+' units at '+tau(last[0])+' · '+item.history.length+' of '+data.days+' tau observed'));
        if(item.quantity==null)box.append(note('Missing from the latest snapshot. Previous units are excluded from restock calculations.'));
        else if(!data.stale&&item.quantity>0){
          if(!item.sufficient)box.append(note('Too few observations to estimate depletion.'));
          else if(item.rate>=0)box.append(note('Stock was stable or rising over the observed period.'));
          else box.append(note('At this rate, about '+eta(item)+' tau of supply remained at the last snapshot.'));
        }
        if(item.history.length>1)box.append(note('From '+fmt(first[1])+' at '+tau(first[0])+' · Net '+signed(item.change)+' units · '+signed(item.rate)+' per tau'));
        if(item.goal?.minimum>0&&item.remaining>0&&item.quantity>item.goal.minimum){
          const until=(item.quantity-item.goal.minimum)/-item.rate;
          box.append(note('Estimated time to the minimum of '+fmt(item.goal.minimum)+' units · '+eta({remaining:until})+' tau.'));
        }
        const points=new Map(item.history.map(([hour,units])=>[Math.floor(hour/24),{sim_hour:hour,units}]));
        const rows=Array.from({length:data.days},(_,i)=>{
          const day=Math.floor(data.first/24)+i;
          return {sim_day:day,...points.get(day)};
        });
        box.append(chart(rows,'units',report));
      }else box.append(note('No stock readings for this supply in the selected period.'));
      if(data.editable){
        const form=el('form',undefined,'row'),minimum=el('input'),goal=el('input'),error=el('p','','bad');
        error.setAttribute('role','alert');
        for(const input of [minimum,goal]){
          input.type='number';input.required=true;input.max=1000000000;input.step=1;
        }
        minimum.min=0;minimum.value=item.goal?.minimum??'';
        goal.min=1;goal.value=item.goal?.target??'';
        const save=el('button',item.goal?'Save changes':'Add to watchlist','primary');
        const update=async action=>{
          const scope=property?{property:property.id}:{entity:data.entity,kind:business?'business':'society',branch};
          const payload={...scope,resource:item.resource,revision:item.goal?.revision,
            action,minimum:minimum.valueAsNumber,target:goal.valueAsNumber};
          for(const b of form.querySelectorAll('button'))b.disabled=true;
          try{
            await post(endpoint,payload);
            if(view.isConnected)await refreshStock();
          }catch(e){
            error.textContent=e.message;
            for(const b of form.querySelectorAll('button'))b.disabled=false;
          }
        };
        form.append(labeled('Minimum',minimum),labeled('Target',goal),save);
        if(item.goal)form.append(button('Remove target',async()=>{
          if(confirm('Remove '+item.resource+' from the watchlist? Stock history will be kept.'))await update('remove');
        }));
        form.onsubmit=e=>{
          e.preventDefault();
          if(minimum.valueAsNumber>goal.valueAsNumber){error.textContent='Target must be at least the minimum.';return}
          update('save');
        };
        box.append(el('h3',property?'Property watchlist':'Shared watchlist'),note('Below the minimum triggers a warning. The target sets the desired quantity.'),form,error);
      }
      detail.replaceChildren(box);
      if(focus){title.focus({preventScroll:true});box.scrollIntoView({block:'start'})}
    }

    function results(){
      const rows=data.items.filter(x=>x.resource.toLowerCase().includes(term.trim().toLowerCase())&&(
        filter==='all'||filter==='watched'&&x.goal||filter==='urgent'&&urgent.includes(x)||
        filter==='refill'&&x.replenish>0||filter==='falling'&&x.quantity!=null&&x.rate<0||
        filter==='unknown'&&['missing','stale'].includes(x.status)));
      const compare={priority,name:(a,b)=>a.resource.localeCompare(b.resource),
        stock:(a,b)=>(b.quantity??-1)-(a.quantity??-1),gap:(a,b)=>(b.replenish??-1)-(a.replenish??-1),
        eta:(a,b)=>(a.remaining??Infinity)-(b.remaining??Infinity)};
      rows.sort((a,b)=>compare[order](a,b)||priority(a,b));
      count.textContent=rows.length+' of '+data.items.length+' supplies';
      if(!rows.length){wrap.replaceChildren(note('No matching supplies.'));return}
      const grid=el('table'),head=el('thead'),header=el('tr'),tbody=el('tbody');
      for(const label of ['Supply','Status','In stock','Minimum','Target','To restock','Net / tau','Tau left','Readings'])
        header.append(el('th',label,header.children.length>1?'num':''));
      head.append(header);
      for(const x of rows){
        const tr=el('tr'),name=el('td'),status=el('td');
        const open=button(x.resource,()=>details(x,true),'stockOpen');
        if(x.goal)open.title='On the watchlist';
        name.append(withItemIcon(open,x.resource));status.append(flag(x));tr.append(name,status);
        for(const value of [x.quantity,x.goal?.minimum,x.goal?.target,x.replenish,x.rate==null?'—':signed(x.rate),eta(x),x.history.length+'/'+data.days]){
          tr.append(el('td',fmt(value),'num'));
        }
        tbody.append(tr);
      }
      grid.append(head,tbody);wrap.replaceChildren(grid);
    }
    search.oninput=()=>{term=search.value;results()};
    pick.onchange=()=>{filter=pick.value;results()};
    sort.onchange=()=>{order=sort.value;results()};
    results();
    const item=data.items.find(x=>x.resource===selected);
    if(item)details(item,false);
  }
  refreshStock();
}

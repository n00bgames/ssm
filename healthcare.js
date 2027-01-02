'use strict';

function healthSum(records,key){
  const values=records.map(r=>r[key]).filter(v=>v!=null);
  return values.length?values.reduce((a,b)=>a+b,0):null;
}

function healthStamp(hour){
  return hour==null?'No snapshot':'τ '+Math.floor(hour/24)+' · Sim hour '+hour;
}

function supplyDetail(point,key,full){
  const view=el('div'), sales=key==='Sold'||key==='Revenue';
  const items=Object.entries(point.items).filter(([name])=>!point.filter||name===point.filter)
    .map(([Supply,r])=>({Supply,...r})).filter(r=>r[key]!=null).sort((a,b)=>b[key]-a[key]);
  if(point.filter)view.append(el('small',point.filter));
  if(key==='Stock')view.append(el('small',healthStamp(point.stock_hour)));
  if(sales&&point.finance&&point[key]===0&&!point.sales.some(r=>!point.filter||point.filter===r.Supply)){
    view.append(el('small','No matching sales recorded this day.'));
  }else if(full&&sales){
    const receipts=point.sales.filter(r=>!point.filter||point.filter===r.Supply);
    view.append(note('Completed sales grouped by seller and supply.'),table(receipts.map(r=>({
      Seller:r.Seller,Type:labelFor(r.Type),Supply:r.Supply,'Units sold':r.Units,Sales:r.Sales,Revenue:r.Revenue
    }))));
    if(receipts.some(r=>r.MissingQty))view.append(note('Units include only recorded quantities.'));
  }else if(full){
    view.append(table(items.map(r=>({Supply:r.Supply,[key]:r[key]}))));
  }else if(!items.length){
    view.append(el('small','No recorded quantity for this day.'));
  }else{
    for(const item of items.slice(0,3)){
      const line=el('div',undefined,'paymentLine');
      line.append(withItemIcon(el('span',item.Supply),item.Supply),el('strong',fmt(item[key])));
      view.append(line);
    }
    if(items.length>3||sales)view.append(el('small',sales?'Open for seller details':'Open for all supplies'));
  }
  return view;
}

function supplyTrends(data,report,society){
  const metrics=el('select'), supply=el('select'), slot=el('div');
  const keys=society?['Used','Made','Decayed','Stock','Sold','Revenue']:['Sold','Revenue'];
  const shown=keys.filter(key=>data.supplies.some(r=>r[key]!=null));
  if(!shown.length)return null;
  for(const key of shown)option(metrics,key,key==='Sold'?'Units sold':key);
  option(supply,'','All medical supplies');
  for(const name of data.supplies.map(r=>r.Supply).sort())option(supply,name,name);
  const content=el('div');
  content.append(row(labeled('Metric',metrics),labeled('Supply',supply)),slot);
  const refresh=()=>{
    const key=metrics.value, filter=supply.value;
    const points=data.days.map(day=>{
      const entries=filter?[day.items[filter]||{}]:Object.values(day.items);
      const noSales=(key==='Sold'||key==='Revenue')&&day.finance&&!entries.some(r=>r.Sales);
      return {...day,filter,[key]:noSales?0:healthSum(entries,key)};
    });
    slot.replaceChildren(chart(points,key,report,supplyDetail));
  };
  supply.onchange=metrics.onchange=refresh;
  refresh();
  return panel('Daily medical supplies',content);
}

function sellerPanel(data,society){
  const content=el('div');
  content.append(note('Gross sales count completed incoming Item Purchase entries. Units come from the resource quantity. Refunds, delivery charges and taxes are excluded.'));
  if(society)content.append(note('Includes this society and currently linked businesses whose reports you can view. Dates show the first and last finance observations per seller.'));
  if(!data.sellers.length){
    content.append(note('No finance observations in this range. Import a finance ZIP to see sales.'));
    return panel('Medical sales',content);
  }
  const missing=healthSum(data.sellers,'MissingQty');
  if(missing)content.append(el('p',fmt(missing)+(missing===1?' sale lacks':' sales lack')+' a quantity. Unit totals include known quantities only.','bad'));
  content.append(table(data.sellers.map(s=>({Seller:s.Seller,Type:labelFor(s.Type),
    'First τ':s.FirstTau,'Last τ':s.LastTau,'Units sold':s.Sold,Sales:s.Sales,Revenue:s.Revenue}))));
  const seller=el('select'), items=el('div');
  option(seller,'','All visible sellers');
  data.sellers.forEach((s,i)=>option(seller,i,s.Seller+' · '+labelFor(s.Type)));
  const refresh=()=>{
    const selected=data.sellers[seller.value], totals=new Map();
    for(const day of data.days)for(const sale of day.sales){
      if(selected&&(sale.Seller!==selected.Seller||sale.Type!==selected.Type))continue;
      const total=totals.get(sale.Supply)||{Supply:sale.Supply,'Units sold':null,Sales:0,Revenue:0};
      if(sale.Units!=null)total['Units sold']=(total['Units sold']??0)+sale.Units;
      total.Sales+=sale.Sales;
      total.Revenue+=sale.Revenue;
      totals.set(sale.Supply,total);
    }
    const rows=[...totals.values()].sort((a,b)=>b['Units sold']-a['Units sold']);
    items.replaceChildren(rows.length?table(rows):note('No matching medical sales were recorded.'));
  };
  if(data.sellers.length>1)content.append(labeled('Sales breakdown by seller',seller));
  else content.append(el('h3','Sales by supply'));
  seller.onchange=refresh;
  refresh();
  content.append(items);
  return panel('Medical sales',content);
}

function clinicalPanels(data,report){
  const skills=el('div'), mood=el('div');
  skills.append(el('small',healthStamp(data.skill_hour)),note('A Seedling can have several skills. Counts describe skill holders and do not establish who is working as a doctor.'));
  skills.append(data.skills.length?table(data.skills.map(s=>({Skill:s.skill,Seedlings:s.seedling_count,
    'Average level':s.avg_level,'Highest level':s.max_level}))):note('No medical skills in the latest skill snapshot.'));
  const last=data.days.find(d=>d.sim_hour===data.mood_hour);
  mood.append(el('small',healthStamp(data.mood_hour)),
    note('The CharacterHealth mood source records negative contributions and thought counts. A Seedling can have multiple thoughts.'));
  const keys=['MoodImpact','HealthThoughts'];
  if(data.days.some(d=>keys.some(k=>d[k]!=null))){
    const metrics=el('select'), slot=el('div');
    for(const k of keys)option(metrics,k,chartLabel(k));
    const views=data.days.map(({sim_day,sim_hour,MoodImpact,HealthThoughts})=>({sim_day,sim_hour,MoodImpact,HealthThoughts}));
    const refresh=()=>slot.replaceChildren(chart(views,metrics.value,report,(p,key,full)=>{
      const details=el('div');
      details.append(el('small',healthStamp(p.sim_hour)));
      if(full)details.append(note('Mood impact · '+fmt(p.MoodImpact)),note('Health thoughts · '+fmt(p.HealthThoughts)));
      return details;
    }));
    metrics.onchange=refresh;
    mood.append(el('p','Latest impact '+fmt(last?.MoodImpact)+'  ·  Health thoughts '+fmt(last?.HealthThoughts),'healthReadout'),
      labeled('Daily snapshot',metrics),slot);
    refresh();
  }else mood.append(note('No health-related mood observations in this range.'));
  const group=el('div',undefined,'clinicalColumns');
  group.append(panel('Medical skills',skills),panel('Health and mood',mood));
  return group;
}

// Keep snapshots and flows separate. Missing rows must stay missing, even when
// the same day includes a sale or use of another item.
function activityWindow(days,span,complete){
  const recorded=days.filter(d=>d.needs_hour!=null||d.activity_hours||d.stock_hour!=null||d.sim_hour!=null);
  const end=recorded.filter(d=>!complete||d.activity_hours===24).at(-1)?.sim_day;
  if(end==null)return [];
  return recorded.filter(d=>d.sim_day<=end&&(!span||d.sim_day>end-span));
}

function activityRanks(days,medical){
  const metrics=new Map();
  for(const day of days){
    const entries=medical?day.items:day.needs;
    for(const [name,row] of Object.entries(entries||{})){
      const value=medical?row.Used:row.satisfaction;
      if(value==null&&(!medical||row.Made==null&&row.Stock==null))continue;
      if(!metrics.has(name))metrics.set(name,{name,total:0,n:0,crisisDays:0,observed:0});
      const m=metrics.get(name);
      if(value==null)continue;
      m.total+=value;m.n++;
      if(row.crises!=null){m.observed++;if(row.crises>0)m.crisisDays++}
    }
  }
  return Array.from(metrics.values(),m=>({...m,value:medical?(m.n?m.total:null):m.total*100/m.n}))
    .sort((a,b)=>(medical?(b.value??-1)-(a.value??-1):a.value-b.value)||a.name.localeCompare(b.name));
}

function activityRows(days,medical,selected,resource){
  return days.map(d=>{
    if(medical){
      const entries=selected?[d.items[selected]||{}]:Object.values(d.items);
      return {tau:d.sim_day,hours:d.activity_hours,values:[
        healthSum(entries,'Used'),healthSum(entries,'Made'),healthSum(entries,'Stock'),d.HealthThoughts
      ]};
    }
    const need=d.needs?.[selected];
    return {tau:d.sim_day,hours:d.activity_hours,values:[
      need?.satisfaction==null?null:need.satisfaction*100,need?.crises,d.used?.[resource]
    ]};
  });
}

const activityValue=(n,pct=false)=>n==null?'—':pct?n.toFixed(1)+'%':fmt(n);

// One time axis, independent scales. The cursor also visits gaps between exports.
function activityPlot(rows,labels,medical){
  const plot=el('div',undefined,'activityPlot'), readout=el('div',undefined,'activityReadout');
  const canvas=el('canvas'), slider=el('input'), stamp=el('strong');
  const first=rows[0].tau,last=rows.at(-1).tau,span=last-first;
  const byDay=new Map(rows.map(r=>[r.tau,r]));
  const palette=['#8bd8ed','#ffac79','#bddb76','#d3aff5'];
  const lanes=labels.map((title,i)=>{
    const values=rows.map(r=>r.values[i]).filter(v=>v!=null);
    const pct=!medical&&i===0, line=pct||medical&&i>=2;
    const box=el('div'), value=el('strong');
    box.style.color=palette[i];
    box.append(el('small',title),value);readout.append(box);
    const top=values.length?Math.max(...values):0, bottom=values.length?Math.min(...values):0;
    return {value,line,pct,has:values.length>0,color:palette[i],
      max:pct?Math.max(10,Math.ceil(top/5)*5):Math.max(1,top),
      min:pct?Math.max(0,Math.floor(bottom/5)*5-5):0};
  });
  const height=lanes.length*101+25;
  canvas.style.height=height+'px';
  canvas.setAttribute('aria-hidden','true');
  slider.type='range';slider.min=first;slider.max=last;slider.value=last;
  slider.setAttribute('aria-label','Inspect tau');
  const footer=el('div',undefined,'activityCursor');
  footer.append(stamp,slider);
  plot.append(readout,canvas,footer);
  const left=50,right=20;
  function inspect(){
    const tau=Number(slider.value), day=byDay.get(tau);
    const coverage=day?(day.hours==null?'no activity hours':day.hours+'/24 activity hours'):'no observations';
    stamp.textContent='τ '+tau+' · '+coverage;
    lanes.forEach(({value,pct},i)=>value.textContent=activityValue(day?.values[i],pct));
    slider.setAttribute('aria-valuetext',[stamp.textContent,...lanes.map((l,i)=>labels[i]+' '+l.value.textContent)].join(', '));
    draw();
  }
  function draw(){
    const width=canvas.clientWidth;
    if(width<=left+right)return;
    canvas.width=width*devicePixelRatio;canvas.height=height*devicePixelRatio;
    const ctx=canvas.getContext('2d'), w=width-left-right;
    ctx.scale(devicePixelRatio,devicePixelRatio);
    ctx.font='11px "Segoe UI", sans-serif';
    const x=t=>left+(span?(t-first)/span:.5)*w;
    for(let k=1;k<rows.length;k++){
      const prev=rows[k-1].tau,next=rows[k].tau;
      if(next-prev<=1)continue;
      ctx.fillStyle='#ffffff0c';
      ctx.fillRect(x(prev+.5),0,x(next-.5)-x(prev+.5),height-25);
    }
    lanes.forEach(({color,min,max,has,pct,line},i)=>{
      const base=i*101+87, y=v=>base-(v-min)/(max-min)*60;
      ctx.textAlign='left';ctx.fillStyle=color;
      ctx.fillText(labels[i],left,base-70);
      ctx.textAlign='right';
      for(const v of [min,max]){
        ctx.fillStyle='#494943';ctx.fillRect(left,y(v),w,1);
        ctx.fillStyle='#c3c1b7';
        if(has)ctx.fillText(fmt(v)+(pct?'%':''),left-10,y(v)+4,left-12);
      }
      if(!has){ctx.textAlign='left';ctx.fillText('No observations',left+6,base-25);return}
      ctx.fillStyle=ctx.strokeStyle=color;ctx.lineWidth=1.8;ctx.lineJoin='round';
      let prior;
      const bw=Math.max(1,Math.min(14,.68*w/Math.max(1,span)));
      ctx.beginPath();
      for(const r of rows){
        const v=r.values[i];
        if(v==null)continue;
        const px=x(r.tau), py=y(v);
        if(line){
          if(prior===r.tau-1)ctx.lineTo(px,py);
          else ctx.moveTo(px,py);
          ctx.fillRect(px-1.4,py-1.4,2.8,2.8);
        }else ctx.fillRect(px-bw/2,py,bw,Math.max(1.6,base-py));
        prior=r.tau;
      }
      ctx.stroke();
    });
    ctx.fillStyle='#c3c1b7';ctx.textAlign='center';
    for(const t of dayTicks(first,last,w,String(last).length*7+9))ctx.fillText('τ '+t,x(t),height-5);
    const cursor=Number(slider.value);
    ctx.fillStyle='#ffcd59';ctx.fillRect(x(cursor)-.5,4,1,height-29);
  }
  canvas.onpointermove=canvas.onpointerdown=e=>{
    if(e.pointerType==='touch'&&e.type==='pointermove')return;
    const pos=(e.clientX-canvas.getBoundingClientRect().left-left)/(canvas.clientWidth-left-right);
    const tau=Math.round(first+pos*span);
    if(tau!==Number(slider.value)){slider.value=tau;inspect()}
  };
  slider.oninput=inspect;
  new ResizeObserver(draw).observe(canvas);
  inspect();
  return plot;
}

function activityPanel(source,medical){
  const content=el('div',undefined,'activity'), period=el('select'), resource=el('select');
  const status=el('p',undefined,'muted'), grid=el('div',undefined,'activityGrid');
  const ranks=el('div',undefined,'activityRanks'), view=el('div',undefined,'activityView');
  const controls=row(labeled('Time window',period));
  option(period,'0','Whole report');
  for(const n of [7,30,90])option(period,n,'Last '+n+' τ');
  option(period,'full','30 τ ending at last 24-hour day');
  const names=[...new Set(source.flatMap(d=>Object.keys(d.used||{})))].sort();
  if(!medical&&names.length){
    for(const name of names)option(resource,name,name);
    if(names.includes('Clean Water (750ml)'))resource.value='Clean Water (750ml)';
    controls.append(labeled('Resource used',resource));
  }
  grid.append(ranks,view);
  content.append(controls,status,grid);
  let selected=medical?'':source.some(d=>d.needs?.Water)?'Water':null;
  function refresh(){
    const full=period.value==='full';
    const days=activityWindow(source,full?30:Number(period.value),full);
    ranks.replaceChildren();view.replaceChildren();
    if(!days.length){status.textContent='No matching statistics in this window.';return}
    const first=days[0].sim_day,last=days.at(-1).sim_day;
    const ranked=activityRanks(days,medical);
    const partial=days.filter(d=>d.activity_hours!=null&&d.activity_hours<24).length;
    status.textContent='τ '+first+'–'+last+'  ·  '+days.length+' of '+(last-first+1)+' τ observed  ·  '+partial+' with partial resource activity';
    if(!medical&&!ranked.length){view.append(note('No needs recorded in this window.'));return}
    if(!ranked.some(r=>r.name===selected))selected=medical?'':ranked[0].name;
    const max=medical?Math.max(1,...ranked.map(r=>r.value)):100;
    ranks.append(el('h3',medical?'Medical supplies used':'Mean satisfaction'));
    if(medical)ranks.append(choice('', 'All supplies',healthSum(ranked,'value')));
    else ranks.append(el('small','Right column · τ with crises / observed'));
    function choice(name,title,value,ratio){
      const b=el('button'), bar=el('i');
      b.type='button';b.dataset.name=name;
      b.setAttribute('aria-pressed',String(name===selected));
      const label=el('span',title);
      if(medical&&name)withItemIcon(label,name);
      b.append(label,el('strong',activityValue(value,!medical)));
      if(!medical)b.append(el('small',ratio));
      if(name&&value!=null){bar.style.width=Math.min(100,100*value/max)+'%';b.append(bar)}
      b.onclick=()=>{
        selected=name;
        for(const other of ranks.querySelectorAll('button'))other.setAttribute('aria-pressed',String(other===b));
        update();
      };
      return b;
    }
    for(const r of ranked)ranks.append(choice(r.name,chartLabel(r.name),r.value,r.observed?r.crisisDays+' / '+r.observed:'—'));
    function update(){
      const points=activityRows(days,medical,selected,resource.value);
      const labels=medical?['Units used','Units made','Stock','Health thoughts']:['Satisfaction','Crises','Units used'];
      const title=medical?selected||'All medical supplies':chartLabel(selected)+(resource.value?'  ·  '+resource.value:'');
      const detail=el('details');
      detail.append(el('summary','Daily values'));
      detail.ontoggle=()=>{
        if(!detail.open||detail.children.length>1)return;
        detail.append(table(points.map(p=>({'τ':p.tau,...Object.fromEntries(labels.map((k,i)=>
          [k+(i===0&&!medical?' (%)':''),p.values[i]??null])), 'Activity hours':p.hours??null}))));
      };
      view.replaceChildren(el('h3',title),activityPlot(points,labels,medical),detail);
    }
    resource.onchange=update;
    update();
  }
  period.onchange=refresh;refresh();
  content.append(note((medical?'Health thoughts cover the whole society. Supply use can include self-care. ':
    'Select a need and any resource to compare their timing. Recorded use can include production. ')+
    'Each chart has its own scale. Snapshots use the last reading in each τ. A dash or gap means no reading. Activity hours count hours with any resource flow.'));
  return panel(medical?'Medical consumption and stock':'Needs and consumption',content);
}

function healthView(data,report){
  const society=report.entity_kind==='society', box=el('div',undefined,'healthView');
  const supplies=data.supplies, sellers=data.sellers;
  const demand=healthSum(supplies,'Used'), produced=healthSum(supplies,'Made');
  const sold=healthSum(sellers,'Sales')?healthSum(supplies,'Sold'):healthSum(sellers,'Sold');
  const totals=[
    ['Units sold',sold,
      healthSum(sellers,'MissingQty')?'Some quantities missing':'Recorded quantities'],
    ['Sales revenue',healthSum(sellers,'Revenue'),'Gross receipts']
  ];
  if(society){
    box.append(el('h2','Healthcare · '+report.entity),
      note('Supply use can include self-care or other activity. Exports do not identify treatments, patients, providers or outcomes.'));
    totals.unshift(['Used',demand,'Units in range'],['Made',produced,'Units in range'],
      ['Decayed',healthSum(supplies,'Decayed'),'Units in range'],
      ['In stock',healthSum(supplies,'Stock'),healthStamp(data.stock_hour)]);
  }else{
    box.append(el('h2','Medical sales · '+report.entity));
    totals.push(['Sales',healthSum(sellers,'Sales'),'Completed purchases']);
  }
  const metrics=cards(totals);
  if(!society)metrics.classList.add('salesCards');
  box.append(metrics);
  if(society&&!demoMode)box.append(hospitalStock(report.entity));
  if(society&&data.stock_hour==null&&data.skill_hour==null&&data.mood_hour==null&&demand==null&&produced==null&&healthSum(supplies,'Decayed')==null){
    box.append(note('No society statistics observed here. Check the date range or import a society statistics ZIP.'));
  }
  if(society)box.append(activityPanel(data.days,true));
  const trends=supplyTrends(data,report,society);
  if(trends)box.append(trends);
  if(society){
    const inventory=el('div');
    inventory.append(note('Stock uses the last inventory snapshot in the range. Used, made and decayed are sums of recorded activity. A dash means no observation. Only recognized medical item names appear.'));
    inventory.append(table(supplies.map(s=>({Supply:s.Supply,Stock:s.Stock,Used:s.Used,
      Made:s.Made,Decayed:s.Decayed,'Units sold':s.Sold,Revenue:s.Revenue}))));
    box.append(panel('Supply inventory and activity',inventory));
  }
  box.append(sellerPanel(data,society));
  if(society)box.append(clinicalPanels(data,report));
  return box;
}

async function renderHealthcare(target,report,range,needs=false){
  const status=note(needs?'Loading needs and consumption…':'Loading healthcare data…');
  target.append(status);
  try{
    const data=await api('/api/healthcare?'+range);
    if(status.isConnected)status.replaceWith(needs?activityPanel(data.days,false):healthView(data,report));
  }catch(e){status.className='bad';status.textContent=e.message}
}

// Scanner counts use their own import times. They never enter chart totals.
function hospitalStock(entity){
  const url='/api/hospital-stock', body=el('div',undefined,'hospitalStock');
  const status=note('Loading linked inventories…'), view=el('div');
  status.role='status';
  body.append(status,view);
  let request=0;
  async function load(query={},message=''){
    const id=++request;
    view.replaceChildren();
    status.className='muted';
    status.textContent='Loading linked inventories…';
    try{
      const data=await api(url+'?'+new URLSearchParams({entity,...query}));
      if(id!==request)return;
      status.textContent=message;
      render(data,id);
    }catch(e){
      if(id!==request)return;
      status.className='bad';status.textContent=e.message;
      view.append(button('Reload Hospital Stock',()=>load()));
    }
  }
  function render(data,id){
    const {links,link,history,revision,selected}=data;
    const {kind,key}=link, scope={entity,kind,key}, current=selected===revision;
    const kindSelect=el('select'), destination=el('select'), dates=el('select');
    const label=c=>c.name+(['seedling','building'].includes(c.kind)?' · #'+c.key:'');
    for(const type of ['society','business','building','seedling','cultivator']){
      const available=links.some(c=>c.kind===type);
      option(kindSelect,type,labelFor(type)+(available?'':' · none available'));
      kindSelect.lastChild.disabled=!available;
    }
    kindSelect.value=kind;
    const fill=()=>{
      destination.replaceChildren();
      for(const c of links.filter(c=>c.kind===kindSelect.value).sort((a,b)=>a.name.localeCompare(b.name)))
        option(destination,c.key,label(c));
    };
    fill();destination.value=key;
    kindSelect.onchange=()=>{fill();destination.onchange()};
    destination.onchange=()=>load({kind:kindSelect.value,key:destination.value});
    const controls=row(labeled('Link to',kindSelect),labeled('Linked record',destination));
    view.append(controls);
    if(history.length){
      for(const h of history)option(dates,h.id,(h.id===revision?'Latest · ':'')+
        new Date(h.imported.replace(' ','T')+'Z').toLocaleString());
      dates.value=String(selected);
      dates.onchange=()=>load({...scope,snapshot:dates.value});
      controls.append(labeled('Imported · all dates',dates));
    }
    const visibility=link.private?'Private to your account.':link.business?
      'Visible to readers of both '+entity+' and '+link.business+'.':'Visible to readers of '+entity+'.';
    view.append(note(visibility+' Scanner snapshots are separate from society statistics and the report date range.'));
    const output=el('div'), start=el('div'), feedback=el('p','','bad');
    feedback.role='alert';
    view.append(start,feedback,output);
    const send=(action,csv)=>post(url,{...scope,link,revision,action,csv});
    const remove=button('Remove latest',async()=>{
      if(confirm('Remove the latest Hospital Stock snapshot for '+label(link)+'? Earlier snapshots will remain.')){
        const result=await send('remove');
        if(id===request)await load(scope,result.message);
      }
    },'danger');
    if(link.editable&&current){
      const file=el('input');
      file.type='file';file.accept='.csv,text/csv';
      const preview=button('Preview CSV',async()=>{
        feedback.textContent='';
        const source=file.files[0];
        if(!source){feedback.textContent='Choose the stock CSV from Medical Supplies.';return}
        if(source.size>128*1024){feedback.textContent='Choose a CSV up to 128 KiB.';return}
        file.disabled=remove.disabled=true;
        try{
          const csv=await source.text(), result=await send('preview',csv);
          if(id!==request)return;
          if(result.message){status.textContent=result.message;return}
          start.hidden=true;
          for(const s of [kindSelect,destination,dates])s.disabled=true;
          const save=button('Import snapshot',async()=>{
            cancel.disabled=true;
            try{
              const result=await send('import',csv);
              if(id===request)await load(scope,result.message);
            }catch(e){feedback.textContent=e.message}
            finally{cancel.disabled=false}
          },'primary');
          const cancel=button('Cancel preview',()=>load(scope));
          output.replaceChildren(el('h3','Preview · '+labelFor(kind)+' · '+label(link)),
            note('This becomes the latest count for this record. Only rows in the file are included. Earlier snapshots stay in history.'),
            row(save,cancel),hospitalTable(result.rows,data.rows));
        }catch(e){feedback.textContent=e.message}
        finally{file.disabled=remove.disabled=false}
      },'primary');
      start.append(row(labeled('SMSS · Export stock CSV',file),preview,...(revision?[remove]:[])));
    }else if(!current)start.append(button('Go to latest snapshot',()=>load(scope)));
    else start.append(note('Read only. Importing requires stockpile access for this record.'));
    output.append(data.rows.length?hospitalTable(data.rows):note('No Hospital Stock snapshot for this record yet.'));
  }
  load();
  return panel('Hospital Stock',body);
}

function hospitalTable(items,previous){
  const box=el('div'), filters=row(), filter=el('select'), type=el('select'), search=el('input'), results=el('div');
  const available=items.filter(r=>r.count>0).length, units=items.reduce((s,r)=>s+r.count,0);
  const before=new Map((previous||[]).map(r=>[r.supply.toLowerCase(),r.count]));
  for(const value of ['All supplies','In stock','Missing'])option(filter,value,value);
  for(const value of ['All types',...new Set(items.map(r=>r.type))])option(type,value,value);
  search.type='search';search.placeholder='Find a supply';
  const draw=()=>{
    const rows=items.filter(r=>(type.selectedIndex===0||r.type===type.value)&&
      (filter.selectedIndex===0||Boolean(r.count)===(filter.selectedIndex===1))&&
      r.supply.toLowerCase().includes(search.value.trim().toLowerCase())).map(r=>{
        const record={Supply:r.supply,Type:r.type,'On hand':r.count,Status:r.count?'In stock':'Missing'};
        const old=before.get(r.supply.toLowerCase());
        if(before.size)record.Change=old==null?null:r.count-old;
        return record;
      });
    results.replaceChildren(rows.length?table(rows):note('No supplies match these filters.'));
  };
  filter.onchange=type.onchange=search.oninput=draw;
  filters.append(labeled('Stock status',filter),labeled('Supply type',type),labeled('Search',search));
  box.append(cards([['Units',units],['In stock',available,'Supply types'],['Missing',items.length-available,'Zero counted']]),
    note('Missing means zero counted in this scan. Unlisted items are unknown.'+(before.size?' Change compares with the latest saved count.':'')),
    filters,results);
  draw();
  return box;
}

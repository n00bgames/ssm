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
      line.append(el('span',item.Supply),el('strong',fmt(item[key])));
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
  if(society&&data.stock_hour==null&&data.skill_hour==null&&data.mood_hour==null&&demand==null&&produced==null&&healthSum(supplies,'Decayed')==null){
    box.append(note('No society statistics observed here. Check the date range or import a society statistics ZIP.'));
  }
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

async function renderHealthcare(target,report,range){
  const status=note('Loading healthcare data…');
  target.append(status);
  try{
    const data=await api('/api/healthcare?'+range);
    if(status.isConnected)status.replaceWith(healthView(data,report));
  }catch(e){status.className='bad';status.textContent=e.message}
}

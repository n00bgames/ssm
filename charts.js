'use strict';

const financeLabels={
  income:'Income',expenditure:'Expenditure',net:'Net cash flow',events:'Transactions',
  closing_balance:'Closing balance'
};
const chartLabel=key=>financeLabels[key]||key.replace(/([a-z])([A-Z])/g,'$1 $2');
const signed=value=>(value>0?'+':'')+fmt(value);

// Try every day first, then every second, third, etc. Always label both ends.
// Drop a penultimate tick when the final partial interval is too narrow.
function dayTicks(first,last,width,labelWidth){
  const span=last-first;
  if(!span)return [first];
  const step=Math.max(1,Math.ceil(span*(labelWidth+8)/width));
  const days=[first];
  for(let day=first+step;day<last;day+=step){
    if((last-day)*width/span>=labelWidth+8)days.push(day);
  }
  days.push(last);
  return days;
}

function pointHeading(point,previous,key){
  const heading=el('div',undefined,'pointHeading');
  heading.append(el('strong','τ '+point.sim_day),el('span',chartLabel(key)+' · '+fmt(point[key])));
  if(previous&&previous[key]!=null&&point[key]!=null){
    const change=point[key]-previous[key];
    heading.append(el('small',signed(change)+' since τ '+previous.sim_day));
  }
  return heading;
}

function paymentParties(item,full){
  const fields=['sender','recipient'].filter(key=>Object.hasOwn(item,key));
  const value=key=>item[key]?.trim()||'—';
  if(!full&&fields.length===2)return value('sender')+' → '+value('recipient');
  return fields.map(key=>(key==='sender'?'Sender':'Recipient')+' · '+value(key)).join('   /   ');
}

function paymentLine(item,full){
  const incoming=item.direction==='in';
  const parties=paymentParties(item,full);
  const commodity=item.resource&&[item.resource_amount==null?'':fmt(item.resource_amount)+' × ',item.resource].join('');
  const row=el('div',undefined,'paymentLine'), desc=el('div');
  desc.append(el('span',item.category||(incoming?'Payment received':'Payment sent')));
  if(parties)desc.append(el('span',parties));
  const meta=[commodity];
  if(full)meta.push('Sim hour '+item.sim_hour,item.status);
  if(meta.some(Boolean))desc.append(withItemIcon(el('small',meta.filter(Boolean).join(' · ')),item.resource));
  row.append(desc,el('strong',(incoming?'+':'−')+fmt(item.amount),incoming?'good':'bad'));
  return row;
}

function paymentList(result,key,full){
  const list=el('div',undefined,'paymentList');
  if(!result.count){
    list.append(el('small','No matching transactions recorded.'));
    return list;
  }
  if(key==='net'||key==='closing_balance'||key==='events'){
    const summary=el('div',undefined,'flowSummary');
    summary.append(el('span','In +'+fmt(result.income),'good'),
      el('span','Out −'+fmt(result.expenditure),'bad'),
      el('span','Net '+signed(result.income-result.expenditure)));
    list.append(summary);
  }
  const items=full?result.items:result.items.slice(0,3);
  for(const item of items)list.append(paymentLine(item,full));
  if(!full)list.append(el('small',result.count>items.length?
    'Largest '+items.length+' of '+fmt(result.count)+' · Click to view all':'Click for transaction details'));
  return list;
}

function addCategories(args,categories){
  for(const name of categories)args.append('category',name);
  return args;
}

function categoryFilter(names,selected,onChange){
  const box=el('div',undefined,'categoryFilter');
  box.setAttribute('role','group');
  box.setAttribute('aria-label','Transaction categories');
  const choices=[null,...names.slice().sort((a,b)=>a.localeCompare(b))];
  function mark(){
    choices.forEach((name,i)=>box.children[i].setAttribute('aria-pressed',
      name===null?selected.size===0:selected.has(name)));
  }
  for(const name of choices){
    const choice=el('button',name===null?'All categories':name.trim()||'Uncategorized');
    choice.type='button';
    choice.onclick=()=>{
      if(name===null)selected.clear();
      else if(!selected.delete(name))selected.add(name);
      mark();
      onChange();
    };
    box.append(choice);
  }
  mark();
  return box;
}

function transactionPage(report,point,key,offset,signal,categories=[]){
  const args=new URLSearchParams({entity:report.entity,kind:report.entity_kind,
    day:point.sim_day,metric:key,offset});
  return api('/api/chart-transactions?'+addCategories(args,categories),{signal});
}

function openDay(report,point,previous,key,detail){
  const dialog=$('chartDialog'), title=el('h2',report.entity+' · '+labelFor(report.entity_kind));
  title.id='chartTitle';
  const close=button('Close',()=>dialog.close());
  const content=el('div',undefined,'dayPayments'), controls=row();
  dialog.replaceChildren(row(title,close),pointHeading(point,previous,key),content,controls);
  let controller, picker;
  const selected=new Set();
  dialog.onclose=()=>controller?.abort();
  dialog.showModal();
  if(detail){
    content.append(detail(point,key,true));
    return;
  }
  if(!financeLabels[key]){
    content.append(note('Society snapshot · Sim hour '+point.sim_hour));
    return;
  }
  async function page(offset){
    controller?.abort();
    controller=new AbortController();
    const {signal}=controller;
    controls.replaceChildren();
    content.replaceChildren(note('Loading transactions…'));
    try{
      const data=await transactionPage(report,point,key,offset,signal,selected);
      if(signal.aborted)return;
      if(!picker&&data.categories.length){
        picker=categoryFilter(data.categories,selected,()=>page(0));
        content.before(picker);
      }
      const end=offset+data.items.length;
      content.replaceChildren(paymentList(data,key,true));
      if(selected.size){
        const total=key==='income'?data.income:key==='expenditure'?data.expenditure:null;
        content.prepend(el('small','Filtered transactions · '+fmt(data.count)+
          (total===null?'':' · '+chartLabel(key)+' '+fmt(total))));
      }
      content.scrollTop=0;
      if(!data.count)return;
      controls.append(el('small',fmt(offset+1)+'–'+fmt(end)+' of '+fmt(data.count)+' · Largest first','grow'));
      if(offset)controls.append(button('Previous',()=>page(Math.max(0,offset-25))));
      if(end<data.count)controls.append(button('Next',()=>page(end)));
    }catch(e){
      if(!signal.aborted)content.replaceChildren(el('p',e.message,'bad'));
    }
  }
  page(0);
}

// The preview is anchored to the plotted point. It never intercepts pointer movement.
function inspectChart(frame,canvas,rows,key,report,detail){
  const guide=el('div',undefined,'dayGuide'), dot=el('i'), tip=el('div',undefined,'pointTip');
  guide.append(dot);
  tip.role='status';
  frame.append(guide,tip);
  let plot,index=-1,timer,request;
  const cache=new Map();
  function hide(){
    clearTimeout(timer);
    request?.abort();
    tip.hidden=guide.hidden=true;
    index=-1;
  }
  function showPoint(i){
    if(!plot||i<0||i>=rows.length||i===index)return;
    hide();
    index=i;
    const point=rows[i], x=plot.X(point.sim_day);
    guide.hidden=tip.hidden=false;
    guide.style.left=x+'px';
    dot.hidden=point[key]==null;
    if(!dot.hidden)dot.style.top=plot.Y(point[key])+'px';
    tip.replaceChildren(pointHeading(point,rows[i-1],key));
    const maxLeft=frame.clientWidth-tip.offsetWidth;
    tip.style.left=Math.max(0,Math.min(maxLeft,x>frame.clientWidth/2?x-tip.offsetWidth-16:x+16))+'px';
    if(detail){
      tip.append(detail(point,key,false));
      return;
    }
    if(!financeLabels[key]){
      tip.append(el('small','Society snapshot · Sim hour '+point.sim_hour));
      return;
    }
    const details=el('div');
    tip.append(details);
    const display=result=>details.replaceChildren(paymentList(result,key,false));
    if(cache.has(i)){display(cache.get(i));return}
    details.append(el('small','Loading transactions…'));
    timer=setTimeout(async()=>{
      request=new AbortController();
      const {signal}=request;
      try{
        const data=await transactionPage(report,point,key,0,signal);
        if(signal.aborted||!canvas.isConnected)return;
        // A later hover must recheck access before showing names again.
        if(!data.items.some(item=>'sender' in item||'recipient' in item)){
          if(cache.size>=32)cache.delete(cache.keys().next().value);
          cache.set(i,data);
        }
        display(data);
      }catch(e){
        if(!signal.aborted)details.replaceChildren(el('small',e.message,'bad'));
      }
    },85);
  }
  function nearest(event){
    const x=event.clientX-canvas.getBoundingClientRect().left;
    let a=0,b=rows.length-1;
    while(a<b){
      const mid=Math.floor((a+b)/2);
      if(plot.X(rows[mid].sim_day)<x)a=mid+1;
      else b=mid;
    }
    if(a&&x-plot.X(rows[a-1].sim_day)<plot.X(rows[a].sim_day)-x)return a-1;
    return a;
  }
  function open(i){
    hide();
    openDay(report,rows[i],rows[i-1],key,detail);
  }
  canvas.tabIndex=0;
  canvas.onpointermove=e=>{if(plot&&e.pointerType!=='touch')showPoint(nearest(e))};
  canvas.onpointerleave=canvas.onblur=hide;
  canvas.onclick=e=>{if(plot)open(nearest(e))};
  canvas.onfocus=()=>{if(canvas.matches(':focus-visible'))showPoint(rows.length-1)};
  canvas.onkeydown=e=>{
    if(!plot)return;
    const last=rows.length-1;
    if(e.key==='Escape')hide();
    else if(e.key==='ArrowRight')showPoint(index+1);
    else if(e.key==='ArrowLeft')showPoint(index<0?last:Math.max(0,index-1));
    else if(e.key==='Home')showPoint(0);
    else if(e.key==='End')showPoint(last);
    else if(e.key==='Enter'||e.key===' ')open(index<0?last:index);
    else return;
    e.preventDefault();
  };
  hide();
  return axes=>{hide();plot=axes};
}

function chart(rows,key,report,detail){
  const box=el('div'), canvas=el('canvas'), legend=el('div',undefined,'chartLegend');
  const valid=r=>r[key]!=null&&Number.isFinite(Number(r[key]));
  const data=rows.filter(valid);
  if(!data.length){
    box.append(el('p','No observations','muted'));
    return box;
  }
  let low=Infinity,high=-Infinity,mean=0;
  data.forEach((r,i)=>{
    const value=Number(r[key]);
    low=Math.min(low,value);
    high=Math.max(high,value);
    mean+=(value-mean)/(i+1);
  });
  const constant=low===high;
  const pad=Math.max(1,Math.abs(mean)*.01);
  const ymin=constant?mean-pad:low, ymax=constant?mean+pad:high;
  const colors=['#ff605b','#ff962f','#ffdf45','#86ddff','#558cff','#a6ed83','#30ce64'];
  const mid=constant ? 0.5 : Math.max(0,Math.min(1,(mean-low)/(high-low)));
  const stops=[0,mid/3,2*mid/3,mid,mid+(1-mid)/3,mid+2*(1-mid)/3,1];
  const swatch=el('span',undefined,'meanScale');
  swatch.style.background=constant?colors[3]:'linear-gradient(to right,'+
    colors.map((color,i)=>color+' '+(stops[i]*100)+'%').join(',')+')';
  const help=el('small',financeLabels[key]?'Hover for transactions · Click or tap for details':'Hover or tap for details');
  legend.append(help,swatch,el('span','Mean '+fmt(mean)));
  canvas.setAttribute('role','button');
  canvas.setAttribute('aria-label',chartLabel(key)+' · minimum '+fmt(low)+' · mean '+fmt(mean)+' · maximum '+fmt(high)+
    ' · Use arrow keys to explore days and Enter to open details.');
  const frame=el('div',undefined,'chartFrame');
  frame.append(canvas);
  box.append(legend,frame);
  const setAxes=inspectChart(frame,canvas,rows,key,report,detail);
  function draw(){
    const width=canvas.clientWidth, height=240;
    if(!width)return;
    canvas.width=width*devicePixelRatio;
    canvas.height=height*devicePixelRatio;
    const ctx=canvas.getContext('2d');
    ctx.scale(devicePixelRatio,devicePixelRatio);
    const style=getComputedStyle(canvas), color=name=>style.getPropertyValue('--'+name).trim();
    ctx.font='11px system-ui';
    const ticks=Array.from({length:5},(_,i)=>ymin+(ymax-ymin)*i/4);
    const L=Math.min(width*.36,Math.max(48,...ticks.map(v=>ctx.measureText(fmt(v)).width+14)));
    const xmin=rows[0].sim_day,xmax=rows.at(-1).sim_day;
    const dayWidth=ctx.measureText('0'.repeat(String(xmax).length)).width;
    const R=width-Math.max(12,Math.ceil(dayWidth/2)+2),T=18,B=height-32;
    const X=x=>xmin===xmax?(L+R)/2:L+(x-xmin)/(xmax-xmin)*(R-L);
    const Y=y=>B-(y-ymin)/(ymax-ymin)*(B-T);
    function horizontal(value){
      ctx.beginPath();ctx.moveTo(L,Y(value));ctx.lineTo(R,Y(value));ctx.stroke();
    }
    ctx.fillStyle=color('muted');ctx.strokeStyle=color('grid');
    for(const y of ticks){
      horizontal(y);
      ctx.fillText(fmt(y),2,Y(y)+4,L-8);
    }
    ctx.textAlign='center';
    ctx.fillText('τ',L/2,B+21);
    for(const day of dayTicks(xmin,xmax,R-L,dayWidth)){
      const x=X(day);
      ctx.beginPath();ctx.moveTo(x,B);ctx.lineTo(x,B+5);ctx.stroke();
      ctx.fillText(String(day),x,B+21);
    }
    setAxes({X,Y});
    const gradient=ctx.createLinearGradient(0,B,0,T);
    stops.forEach((offset,i)=>gradient.addColorStop(offset,colors[i]));
    ctx.strokeStyle=colors[3];
    ctx.setLineDash([5,5]);ctx.globalAlpha=.62;
    horizontal(mean);
    ctx.setLineDash([]);ctx.globalAlpha=1;
    ctx.strokeStyle=constant?colors[3]:gradient;
    ctx.lineWidth=3;ctx.lineJoin='round';ctx.lineCap='round';
    ctx.beginPath();
    let move=true;
    for(const r of rows){
      if(!valid(r)){move=true;continue}
      if(move)ctx.moveTo(X(r.sim_day),Y(r[key]));
      else ctx.lineTo(X(r.sim_day),Y(r[key]));
      move=false;
    }
    ctx.stroke();
    if(data.length<=40||data.length<rows.length){
      ctx.fillStyle=ctx.strokeStyle;
      for(const r of data){
        ctx.beginPath();ctx.arc(X(r.sim_day),Y(r[key]),3.5,0,Math.PI*2);ctx.fill();
      }
    }
  }
  const observer=new ResizeObserver(draw);
  observer.observe(canvas);
  return box;
}

function metricChart(rows,keys,title){
  const widget=el('div'), select=el('select'), slot=el('div'), report=state.data;
  select.setAttribute('aria-label',title+' metric');
  for(const key of keys)option(select,key,chartLabel(key));
  widget.append(select,slot);
  function refresh(){slot.replaceChildren(chart(rows,select.value,report))}
  select.onchange=refresh;
  refresh();
  return panel(title,widget);
}

'use strict';

// Plans live in this page only. Repository keys and recipe objects are the identities,
// since catalog names and numeric IDs need not be unique.
const progressions=(()=>{
  const pathFor=typeof module==='undefined'?skillPath:require('./crafting.js').skillPath;

  function routes(c,key){
    return [...(c.made.get(key)||[])].filter(r=>r.outputs.some(([k,,p])=>k===key&&p===100))
      .sort((a,b)=>Number(!a.machines.length)-Number(!b.machines.length)||
        Number(a.outputs[0][0]!==key)-Number(b.outputs[0][0]!==key));
  }
  function checked(n){
    if(!Number.isSafeInteger(n)||n<0)throw new RangeError('This plan is too large. Try fewer units.');
    return n;
  }
  function add(map,key,n){
    map.set(key,checked((map.get(key)||0)+n));
  }

  // Reports identify supplies by display name. Never assign one reading to
  // several catalog entries or silently combine conflicting spellings.
  const normalized=s=>s.trim().toLowerCase().replace(/\s+/g,' ');
  function itemNames(c){
    const names=new Map();
    for(const [key,item] of c.items){
      const label=normalized(item.name);
      names.set(label,names.has(label)?null:key);
    }
    return names;
  }
  function matchStock(c,snapshot){
    const names=itemNames(c), counts=new Map(), readings=new Map(), skipped=[];
    for(const item of snapshot.items){
      const label=normalized(item.resource);
      counts.set(label,(counts.get(label)||0)+1);
    }
    for(const item of snapshot.items){
      const label=normalized(item.resource), key=names.get(label);
      if(!key||counts.get(label)>1||!Number.isSafeInteger(item.quantity)||item.quantity<0)skipped.push(item.resource);
      else readings.set(key,item);
    }
    return {readings,skipped};
  }
  function available(snapshot,readings,target,{limits=new Map(),protect=false,allowStale=false}={}){
    const stock=new Map();
    if(snapshot.latest==null||snapshot.stale&&!allowStale)return stock;
    for(const [k,{quantity,minimum,reserved=0}] of readings){
      const usable=Math.max(0,quantity-reserved-(protect&&k!==target?minimum:0));
      stock.set(k,Math.min(usable,limits.get(k)??usable));
    }
    return stock;
  }

  function plan(c,target,quantity,{recipes=new Map(),stations=new Map(),build=new Map(),buildAll=false,stock=new Map()}={}){
    if(!c.items.has(target)||!Number.isInteger(quantity)||quantity<1||quantity>1000000)
      throw new RangeError('Enter a whole number from 1 to 1,000,000.');
    const blocked=new Map(), starting=new Set(), supplied=new Set(), selected=new Map(recipes);
    // A cycle can pass through ingredients AND equipment. Restart with the
    // offending station supplied externally so its unrelated inputs disappear too.
    function graph(){
      const steps=[], nodes=new Map(), source=new Map(), equipment=new Map(), stack=[];
      function visit(key,machine=false){
        const choices=routes(c,key);
        const recipe=choices[selected.get(key)??0];
        if(machine){
          equipment.set(key,!(build.get(key)??buildAll)?'available':starting.has(key)?'cycle':
            !choices.length||supplied.has(key)?'missing':'build');
          if(equipment.get(key)!=='build')return;
        }
        if(supplied.has(key)||!recipe){
          source.set(key,supplied.has(key)?'cycle':choices.length?'external':c.made.has(key)?'chance':'missing');
          return;
        }
        const at=stack.findIndex(x=>x.recipe===recipe);
        if(at>=0){
          const loop=[...stack.slice(at+1),{key,machine}];
          // Try an unused route before asking for a starting supply. Explicit
          // choices stay pinned, and each retry advances a finite route list.
          const equipmentLoop=loop.some(x=>x.machine);
          for(const [i,entry] of stack.slice(at).entries()){
            if(equipmentLoop&&!loop[i].machine)continue;
            const k=entry.key;
            if(recipes.has(k))continue;
            const next=routes(c,k).findIndex((r,j)=>j>(selected.get(k)??0)&&
              !r.inputs.some(([id])=>stack.some(x=>x.key===id))&&
              (!equipmentLoop||r.machines.length&&!r.machines.includes(loop[i].key)));
            if(next>=0){
              selected.set(k,next);
              return false;
            }
          }
          // Break at the innermost workstation. One shared starting tool can
          // unblock many later machines that would otherwise all look missing.
          const cut=[...loop].reverse().find(x=>x.machine)||loop.find(x=>x.key!==target)||loop[0];
          if(cut.machine){
            starting.add(cut.key);
            // With this machine available, retry the original recipes. An
            // earlier detour may be unnecessary or require outside supplies.
            supplied.clear();
            selected.clear();
            for(const [k,index] of recipes)selected.set(k,index);
          }else supplied.add(cut.key);
          blocked.set(cut.key,[...stack.slice(at).map(x=>x.key),key]);
          return false;
        }
        if(nodes.has(recipe)){
          nodes.get(recipe).products.add(key);
          return;
        }
        const station=recipe.machines.includes(stations.get(recipe))?stations.get(recipe):recipe.machines[0];
        const step={key,recipe,station,products:new Set([key])};
        nodes.set(recipe,step);
        stack.push({key,recipe,machine});
        for(const [input] of recipe.inputs)if(visit(input)===false)return false;
        if(station&&visit(station,true)===false)return false;
        stack.pop();
        steps.push(step);
      }
      return visit(target)===false?null:{steps,source,equipment};
    }

    let result;
    do{result=graph()}while(!result);
    const {steps,source,equipment}=result;
    const demand=new Map([[target,quantity]]), raw=new Map(), surplus=new Map(), skills=new Map();
    const used=new Map(), remaining=new Map(), activeStations=new Set();
    function allocate(k){
      const need=demand.get(k)||0, amount=Math.min(need,checked(stock.get(k)??0));
      if(amount)used.set(k,amount);
      if(need)remaining.set(k,need-amount);
      return need-amount;
    }
    const times={manual:0,auto:0};
    // Consumers precede suppliers in this pass. Each shared recipe runs just
    // enough times for its most demanding guaranteed output, including coproducts.
    for(let i=steps.length-1;i>=0;i--){
      const step=steps[i], r=step.recipe, yields=new Map();
      for(const [k,n,p] of r.outputs)if(p===100)add(yields,k,n);
      step.products=new Set([...step.products].filter(k=>allocate(k)>0));
      if(!step.products.size)continue;
      step.key=step.products.values().next().value;
      step.runs=Math.max(...[...step.products].map(k=>Math.ceil(remaining.get(k)/yields.get(k))));
      // A workstation is reusable. Only request it when at least one consumer
      // actually runs, after applying stock for the finished goods.
      if(step.station&&!activeStations.has(step.station)){
        activeStations.add(step.station);
        if(equipment.get(step.station)==='build')add(demand,step.station,1);
      }
      step.inputs=r.inputs.map(([key,n])=>[key,checked(n*step.runs)]);
      step.outputs=r.outputs.map(([key,n,p])=>[key,checked(n*step.runs),p]);
      for(const [key,n] of step.inputs)add(demand,key,n);
      for(const [key,n] of yields){
        const extra=checked(n*step.runs)-(step.products.has(key)?remaining.get(key):0);
        if(extra)add(surplus,key,extra);
      }
      if(!r.inputs.length)for(const k of step.products)raw.set(k,remaining.get(k));
      for(const mode of ['manual','auto']){
        times[mode]=r[mode]==null||times[mode]==null?null:checked(times[mode]+r[mode]*step.runs);
      }
      step.path=pathFor(c.skills,r.skill,r.level);
      step.known=step.path.length>0&&!c.skills.get(step.path[0][0])?.parent&&
        step.path.every(([k,n])=>Number.isInteger(n)&&n>=0&&n<=c.skills.get(k)?.max);
      if(step.known)for(const [k,n] of step.path)skills.set(k,Math.max(n,skills.get(k)??0));
    }
    for(const k of source.keys()){
      const missing=allocate(k);
      if(missing)raw.set(k,missing);
      else source.delete(k);
    }
    for(const [k,mode] of equipment){
      if(!activeStations.has(k))equipment.delete(k);
      else if(mode==='build'&&!remaining.get(k))equipment.set(k,'stock');
    }
    for(const k of blocked.keys())if(equipment.get(k)!=='cycle'&&source.get(k)!=='cycle')blocked.delete(k);
    return {steps:steps.filter(s=>s.runs),source,equipment,raw,demand,used,remaining,surplus,skills,times,blocked,selected};
  }

  const drafts=new Map();
  const fresh=()=>({quantity:1,recipes:new Map(),stations:new Map(),build:new Map(),buildAll:false,
    view:'Build order',sourceId:'',protect:false,limits:new Map()});
  const sourceId=s=>JSON.stringify([s.kind,s.entity,s.branch]);
  const findItem=(c,name)=>itemNames(c).get(normalized(name));
  function start(key,quantity,source){
    // Carry the total target, never the shortfall. The latest snapshot will
    // be fetched under the current user's rights and subtracted once.
    drafts.set(key,{...fresh(),quantity,sourceId:sourceId(source),view:'Inventory'});
    location.hash='crafting?'+new URLSearchParams({tab:'progressions',key});
  }
  function render(content,c,target,ui,sources){
    const {comparison,itemLink,skillLink,path,group,line,where}=ui;
    const name=k=>c.items.get(k).name;
    const fmt=n=>n.toLocaleString();
    const duration=n=>n==null?'Incomplete':craftTime(n,1);
    const state=drafts.get(target)||fresh();
    drafts.set(target,state);
    const qty=el('input'), reset=button('Reset plan',()=>{
      Object.assign(state,fresh());
      qty.value='1';
      picker.value='';
      loadInventory();
    });
    qty.type='number';qty.min='1';qty.max='1000000';qty.value=state.quantity;
    const top=el('div',undefined,'craftTop planControls'), body=el('div',undefined,'planBody');
    const picker=el('select'), info=el('div',undefined,'planSnapshot');
    info.role='status';
    option(picker,'','No inventory');
    for(const src of sources||[])option(picker,sourceId(src),src.kind==='society'?'Society · '+src.entity:
      'Branch · '+src.entity+' / '+src.name);
    const refresh=button('Refresh',()=>loadInventory());
    refresh.title='Reload inventory';
    picker.value=state.sourceId;
    const inventoryLabel=labeled('Inventory source',picker);
    inventoryLabel.classList.add('planSource');
    top.append(labeled('Target units',qty),inventoryLabel,refresh,reset);
    content.append(top,info,body);
    let snapshot=null, matched=null, serial=0, allowStale=false, loading=false;
    picker.onchange=()=>{
      state.sourceId=picker.value;
      state.limits.clear();
      state.protect=false;
      loadInventory();
    };
    async function loadInventory(){
      const request=++serial, src=sources?.find(s=>sourceId(s)===state.sourceId);
      snapshot=matched=null;
      allowStale=false;
      loading=!!src;
      refresh.hidden=!src;
      info.replaceChildren();
      if(!src){
        if(!sources||state.sourceId)info.append(el('p','Inventory source unavailable. No stock deducted. Reopen Progressions to retry.','bad'));
        else if(!sources.length)info.append(note('No accessible societies or branches with reports. Planning without stock.'));
        picker.value='';
        update();
        return;
      }
      body.replaceChildren();
      info.append(note('Reading latest inventory…'));
      const params=new URLSearchParams({kind:src.kind,entity:src.entity});
      if(src.kind==='business')params.set('branch',src.branch);
      try{
        const data=await api('/api/stockpiles/planning?'+params);
        if(request!==serial||!content.isConnected)return;
        if(sourceId(data)!==sourceId(src))throw Error('Inventory changed. Reopen Progressions.');
        matched=matchStock(c,data);
        snapshot=data;
        info.replaceChildren();
        if(data.latest==null){
          info.append(note(src.branch?'No finished count for this branch. No stock deducted.':'No society inventory snapshot. No stock deducted.'));
        }else{
          const stamp=h=>'τ '+Math.floor(h/24)+(src.branch?'':' · '+String(h%24).padStart(2,'0')+':00');
          info.append(el('strong',(src.branch?src.name+' · Finished count · ':'Society stock · ')+stamp(data.latest)));
          if(data.stale){
            const accept=el('input'), label=el('label',undefined,'craftCheck');
            accept.type='checkbox';
            accept.onchange=()=>{allowStale=accept.checked;update()};
            label.append(accept,'Use this stale snapshot for this estimate');
            info.append(el('p','Stale inventory · '+fmt(data.through-data.latest)+' simulation hours behind the latest report or count. Deductions paused unless selected.','bad'),label);
          }
          if(matched.skipped.length){
            const list=el('details');
            list.append(el('summary',fmt(matched.skipped.length)+' unmatched or ambiguous supplies excluded'),note(matched.skipped.join(' · ')));
            info.append(list);
          }
        }
      }catch(e){
        if(request!==serial)return;
        info.replaceChildren(el('p','Could not load inventory. No stock deducted. '+e.message,'bad'));
      }
      if(request===serial){loading=false;update()}
    }
    qty.oninput=()=>update();

    function update(focus){
      body.replaceChildren();
      if(loading)return;
      const active=snapshot?.latest!=null&&(!snapshot.stale||allowStale);
      const stock=active?available(snapshot,matched.readings,target,{...state,allowStale}):new Map();
      let p;
      try{
        p=plan(c,target,qty.valueAsNumber,{...state,stock});
      }catch(e){
        if(!(e instanceof RangeError))throw e;
        body.append(el('p',e.message,'bad'));
        return;
      }
      state.quantity=qty.valueAsNumber;
      const {steps,equipment,source,skills,raw,selected,demand}=p;
      if(active){
        const left=p.remaining.get(target), used=p.used.get(target)||0;
        const balance=el('div',undefined,'planBalance');
        balance.role='status';
        balance.append(el('strong',left?fmt(left)+' still needed':'Target covered',left?'planGap':'good'),
          el('span',fmt(used)+' of '+fmt(state.quantity)+' target units from stock'),
          el('small',fmt(p.used.size)+' supplies applied · Planning only. No stock reserved.'));
        body.append(balance);
      }
      if(snapshot?.canOrganize&&p.remaining.get(target)>0&&(!snapshot.stale||allowStale)){
        body.append(button('Review as project',()=>projects.fromPlan(c,target,p,snapshot,matched.readings),'primary'));
      }
      const producers=new Map();
      steps.forEach((s,i)=>{
        s.number=i+1;
        for(const k of s.products)producers.set(k,s);
      });
      const unknown=steps.filter(s=>!s.known||!s.station);
      const cycles=[...p.blocked];
      const options=[...demand.keys()].filter(k=>routes(c,k).length>1);
      const multi=steps.filter(s=>s.recipe.machines.length>1);
      const stationCount=[...equipment.values()].filter(v=>v==='build').length;
      const metrics=el('div',undefined,'planMetrics');
      metrics.role='status';
      for(const [n,label] of [[steps.length,'Steps'],[raw.size,'Materials'],[equipment.size,'Machines'],[skills.size,'Skills']]){
        const cell=el('div');
        cell.append(el('strong',fmt(n)),el('small',label));
        metrics.append(cell);
      }
      body.append(metrics);
      const times=el('div',undefined,'planTimes');
      if(steps.length){
        times.append(el('span','Manual · '+duration(p.times.manual)),el('span','Automatic · '+duration(p.times.auto)));
        body.append(times,el('small','Base simulation time, one step at a time. Missing times make a total incomplete.'));
      }
      const status=el('details',undefined,'planWarnings');
      const missing=[...equipment].filter(([,v])=>v==='missing');
      if(cycles.length||unknown.length||missing.length){
        status.append(el('summary','Check before starting · '+(cycles.length+unknown.length+missing.length)));
        for(const [k,loop] of cycles){
          status.append(line(itemLink(k),equipment.get(k)==='cycle'?'Needs an existing machine':'Source externally'),
            note('Circular dependency · '+loop.map(name).join(' → ')));
        }
        for(const [k] of missing)status.append(line(itemLink(k),'No build recipe. Supply this machine.'));
        for(const s of unknown)status.append(line(itemLink(s.key),s.station?'Skill unknown':
          group(where(s.recipe),...(!s.known?['Skill unknown']:[]))));
        body.append(status);
      }
      const nav=el('div',undefined,'planNav'), panel=el('div',undefined,'planPanel');
      const views={'Build order':order,Tree:tree,Materials:materials,Inventory:inventory,Machines:machines,Skills:training,Routes:choices};
      for(const title of Object.keys(views)){
        const tab=button(title,()=>{
          state.view=title;
          draw();
        });
        tab.dataset.view=title;
        nav.append(tab);
      }
      body.append(nav,panel);
      function draw(){
        for(const b of nav.children)b.setAttribute('aria-pressed',String(b.dataset.view===state.view));
        panel.replaceChildren();
        views[state.view]();
      }
      draw();
      if(focus){
        const next=[...panel.querySelectorAll('[data-control]')].find(n=>n.dataset.control===focus);
        (next||nav.querySelector('[aria-pressed=true]')).focus();
      }

      function reason(k){
        if(p.remaining.get(k)===0)return 'Covered by inventory';
        return {cycle:'Source externally · circular recipe',chance:'Chance output only · source externally',
          missing:'No production recipe listed',external:'Source externally'}[source.get(k)];
      }
      function station(s){
        return s.station?name(s.station):'Machine unknown';
      }
      function jump(s){
        return button('Step '+s.number,()=>{
          state.view='Build order';
          draw();
          const detail=panel.querySelectorAll('.planStep')[s.number-1];
          detail.open=true;
          detail.firstChild.focus();
          detail.scrollIntoView({block:'center'});
        },'planJump');
      }
      function order(){
        for(const [k] of source)panel.append(line(itemLink(k,p.remaining.get(k)),reason(k)));
        if(!steps.length)return;
        panel.append(note('Open any step for the recipe, skill path and Seedling matches. '+
          (stationCount?'Includes '+stationCount+' machine builds.':'Assumes existing machines. Change this under Machines.')));
        for(const s of steps){
          const r=s.recipe, row=el('details',undefined,'planStep'), summary=el('summary');
          const title=el('span'), amount=s.outputs.reduce((sum,[k,n,p])=>sum+(k===s.key&&p===100?n:0),0);
          title.append(el('strong',name(s.key)),el('small',station(s)+' · '+fmt(s.runs)+(s.runs===1?' batch':' batches')));
          summary.append(el('span',s.number,'planIndex'),illustrate(title,c.items.get(s.key),36),el('strong','× '+fmt(amount),'good'));
          row.append(summary);
          row.ontoggle=()=>{
            if(!row.open||row.childElementCount>1)return;
            const box=el('div',undefined,'planInside');
            box.append(line('Recipe #'+r.id,s.station?itemLink(s.station):where(r)),
              line('Required skills',s.known?path(r.skill,r.level):'Incomplete skill data'));
            if(!s.inputs.length)box.append(note('No inputs listed. Gather or extract this material.'));
            for(const [k,n] of s.inputs)box.append(line(itemLink(k,n),producers.has(k)?jump(producers.get(k)):reason(k)));
            if(s.station&&equipment.get(s.station)==='build')box.append(line('Build '+station(s),jump(producers.get(s.station))));
            box.append(el('h4','Batch outputs'));
            for(const [k,n,chance] of s.outputs)box.append(line(itemLink(k,n),chance===100?'Guaranteed':chance+'% per batch'));
            box.append(line('Manual / automatic',craftTime(r.manual,s.runs)+' / '+craftTime(r.auto,s.runs)),comparison(r));
            row.append(box);
          };
          panel.append(row);
        }
      }
      function tree(){
        panel.append(note('Expand ingredients to trace each branch. Step numbers refer to shared batches in the build order.'));
        function branch(k,n,depth,equip=false){
          const s=producers.get(k), label=(equip?'Machine · ':fmt(n)+' × ')+name(k);
          if(!s||equip&&equipment.get(k)!=='build')return line(itemLink(k,n),equip&&equipment.get(k)!=='stock'?
            (equipment.get(k)==='available'?'Existing machine':'Supply this machine'):reason(k));
          const node=el('details',undefined,'planBranch'), summary=el('summary');
          summary.append(illustrate(el('span',label),c.items.get(k)),el('small','Step '+s.number));
          node.append(summary);
          const fill=()=>{
            if(node.childElementCount>1)return;
            const box=el('div',undefined,'planChildren');
            box.append(line(station(s)+' · '+fmt(s.runs)+(s.runs===1?' batch':' batches')+' across plan',jump(s)));
            if(p.used.has(k))box.append(note(fmt(p.used.get(k))+' from inventory across all branches of this recipe.'));
            if(s.known)box.append(path(s.recipe.skill,s.recipe.level));
            for(const [id,qty] of s.inputs)box.append(branch(id,qty,depth+1));
            if(s.station)box.append(branch(s.station,1,depth+1,true));
            node.append(box);
          };
          node.ontoggle=()=>{if(node.open)fill()};
          if(depth===0){node.open=true;fill()}
          return node;
        }
        panel.append(branch(target,state.quantity,0));
      }
      function inventory(){
        if(!active){
          panel.append(note(snapshot?.stale?'Deductions are paused for this stale count.':'Select a society or branch with current stock to compare against your target.'));
          return;
        }
        const protect=el('input'), check=el('label',undefined,'craftCheck');
        protect.type='checkbox';protect.checked=state.protect;protect.dataset.control='protect';
        protect.onchange=()=>{state.protect=protect.checked;update('protect')};
        check.append(protect,'Keep watchlist minimums for ingredients and machines');
        panel.append(check,note('Set a limit in “Use up to” or leave it blank to use all available stock. A dash means no reading. Each row combines demand across steps.'));
        const grid=el('div',undefined,'planStock');
        const titles=['Needed','On hand','Use up to','Applied','Still needed'];
        const head=el('div',undefined,'planStockRow planStockHead');
        for(const label of ['Item',...titles])head.append(el('strong',label));
        grid.append(head);
        for(const [k,n] of demand){
          const r=matched.readings.get(k), row=el('div',undefined,'planStockRow');
          const title=el('div');
          title.append(itemLink(k));
          if(r?.reserved)title.append(el('small','Reserved '+fmt(r.reserved)));
          if(state.protect&&k!==target&&r?.minimum)title.append(el('small','Minimum '+fmt(r.minimum)));
          row.append(title);
          function cell(index,value,cls){
            const box=el('div',undefined,cls);
            box.append(el('small',titles[index]),value);
            row.append(box);
          }
          cell(0,fmt(n));
          cell(1,r?fmt(r.quantity):'—');
          if(r?.quantity){
            const cap=el('input');
            cap.type='number';cap.min=0;cap.max=r.quantity;cap.step=1;
            cap.placeholder=String(Math.max(0,r.quantity-(r.reserved||0)-(state.protect&&k!==target?r.minimum:0)));
            cap.value=state.limits.has(k)?Math.min(r.quantity,state.limits.get(k)):'';
            cap.dataset.control='limit-'+k;
            cap.setAttribute('aria-label','Use up to for '+name(k));
            cap.onchange=()=>{
              if(!cap.validity.valid){
                cap.reportValidity();
                cap.value=state.limits.has(k)?Math.min(r.quantity,state.limits.get(k)):'';
                return;
              }
              if(cap.value==='')state.limits.delete(k);
              else state.limits.set(k,cap.valueAsNumber);
              update(cap.dataset.control);
            };
            cap.onkeydown=e=>{if(e.key==='Enter')cap.blur()};
            cell(2,cap);
          }else cell(2,'—');
          cell(3,fmt(p.used.get(k)||0));
          const left=p.remaining.get(k);
          cell(4,fmt(left),left?'planGap':'good');
          grid.append(row);
        }
        panel.append(grid);
      }
      function materials(){
        panel.append(note(active?'Remaining supplies after inventory deductions and shared batch rounding.':'Starting quantities combine all branches before batch rounding. Inventory is not deducted.'));
        const list=group(el('h3','Gather or supply'));
        if(!raw.size)list.append(note('No additional starting materials needed.'));
        for(const [k,n] of raw)list.append(line(itemLink(k,n),source.has(k)?reason(k):jump(producers.get(k))));
        panel.append(list);
        const extras=group(el('h3','Surplus and byproducts'));
        for(const [k,n] of p.surplus)extras.append(line(itemLink(k),fmt(n)));
        if(!p.surplus.size)extras.append(note('No guaranteed surplus.'));
        panel.append(extras);
        const bonus=group(el('h3','Chance outputs excluded from totals'));
        for(const s of steps)for(const [k,n,chance] of s.outputs)if(chance!==100)
          bonus.append(line(itemLink(k,n/s.runs),chance+'% per batch · '+fmt(s.runs)+' rolls'));
        if(bonus.childElementCount>1)panel.append(bonus);
      }
      function machines(){
        const all=el('input'), toggle=el('label',undefined,'craftCheck');
        all.type='checkbox';all.checked=state.buildAll;all.dataset.control='all';
        all.onchange=()=>{state.buildAll=all.checked;state.build.clear();update('all')};
        toggle.append(all,'Build all required machines first');
        panel.append(toggle,note('Count each workstation once. Changing the default clears individual overrides. Check Routes for alternatives.'));
        for(const [k,mode] of equipment){
          const box=el('div'), check=el('input'), label=el('label',undefined,'craftCheck');
          check.type='checkbox';check.checked=state.build.get(k)??state.buildAll;
          check.dataset.control='machine-'+k;
          check.setAttribute('aria-label','Build '+name(k)+' first');
          check.onchange=()=>{state.build.set(k,check.checked);update(check.dataset.control)};
          label.append(check,'Build first');
          box.append(itemLink(k),el('small',({cycle:'Requires a starting machine · circular dependency',
            missing:'Supply externally · no build recipe',available:'Already available',stock:'Covered by inventory',build:'Build once'})[mode]));
          if(mode==='build')box.append(jump(producers.get(k)));
          panel.append(line(box,label));
        }
        for(const s of steps)if(!s.station)panel.append(line(itemLink(s.key),where(s.recipe)));
        if(!steps.length)panel.append(note('No specific machines listed.'));
      }
      function training(){
        panel.append(note('Highest required level across all steps, including parent unlocks. Different Seedlings can handle different steps.'));
        for(const {key} of c.tree.ordered)if(skills.has(key)){
          const stepsUsing=steps.filter(s=>s.known&&s.path.some(([k])=>k===key));
          const links=el('details');
          links.append(el('summary',stepsUsing.length+(stepsUsing.length===1?' step':' steps')));
          for(const s of stepsUsing)links.append(line(name(s.key),jump(s)));
          panel.append(line(skillLink(key,skills.get(key)),links));
        }
        if(!skills.size)panel.append(note('No complete skill paths listed.'));
      }
      function choices(){
        panel.append(note('Choose a recipe per material and a workstation per recipe. Automatic choices try to avoid circular dependencies. Check Materials after changing a route.'));
        if(!options.length&&!multi.length)panel.append(note('No alternate routes listed for this plan.'));
        function selectFor(title,id,values,value,change){
          const select=el('select');
          values.forEach(([k,label])=>option(select,String(k),label));
          select.value=value;select.dataset.control=id;
          select.onchange=()=>{change(select.value);update(id)};
          const field=labeled(title,select);
          if(values.length>1)field.append(el('small',select.selectedOptions[0].textContent));
          panel.append(field);
        }
        for(const k of options){
          const rr=routes(c,k);
          const describe=r=>r.inputs.map(([id,n])=>fmt(n)+' × '+name(id)).join(' + ')+
            (r.inputs.length?' → ':'')+r.outputs.filter(([id,,chance])=>id===k&&chance===100).map(([,n])=>fmt(n)+' × '+name(k)).join(' + ')+
            ' · '+(r.machines.map(name).join(' or ')||'Machine unknown')+' · #'+r.id;
          const labels=rr.map((r,i)=>[i,describe(r)]);
          labels.unshift(['','Auto · '+(state.recipes.has(k)?'Choose for me':describe(rr[selected.get(k)??0]))]);
          selectFor(name(k),'recipe-'+k,labels,state.recipes.get(k)??'',v=>v===''?state.recipes.delete(k):state.recipes.set(k,Number(v)));
        }
        for(const s of multi)selectFor(name(s.key)+' · workstation','station-'+s.key,
          s.recipe.machines.map(k=>[k,name(k)]),s.station,v=>state.stations.set(s.recipe,v));
      }
    }
    loadInventory();
  }

  return {plan,routes,render,findItem,matchStock,available,start};
})();
if(typeof module!=='undefined')module.exports=progressions;

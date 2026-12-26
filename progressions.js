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

  function plan(c,target,quantity,{recipes=new Map(),stations=new Map(),build=new Map(),buildAll=false}={}){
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
    for(const k of blocked.keys())if(equipment.get(k)!=='cycle'&&source.get(k)!=='cycle')blocked.delete(k);
    const demand=new Map([[target,quantity]]), raw=new Map(), surplus=new Map(), skills=new Map();
    const times={manual:0,auto:0};
    for(const [key,state] of equipment)if(state==='build')add(demand,key,1);
    // Consumers precede suppliers in this pass. Each shared recipe runs just
    // enough times for its most demanding guaranteed output, including coproducts.
    for(let i=steps.length-1;i>=0;i--){
      const step=steps[i], r=step.recipe, yields=new Map();
      for(const [k,n,p] of r.outputs)if(p===100)add(yields,k,n);
      step.runs=Math.max(...[...step.products].map(k=>Math.ceil(demand.get(k)/yields.get(k))));
      step.inputs=r.inputs.map(([key,n])=>[key,checked(n*step.runs)]);
      step.outputs=r.outputs.map(([key,n,p])=>[key,checked(n*step.runs),p]);
      for(const [key,n] of step.inputs)add(demand,key,n);
      for(const [key,n] of yields){
        const extra=checked(n*step.runs)-(step.products.has(key)?demand.get(key):0);
        if(extra)add(surplus,key,extra);
      }
      if(!r.inputs.length)for(const k of step.products)raw.set(k,demand.get(k));
      for(const mode of ['manual','auto']){
        times[mode]=r[mode]==null||times[mode]==null?null:checked(times[mode]+r[mode]*step.runs);
      }
      step.path=pathFor(c.skills,r.skill,r.level);
      step.known=step.path.length>0&&!c.skills.get(step.path[0][0])?.parent&&
        step.path.every(([k,n])=>Number.isInteger(n)&&n>=0&&n<=c.skills.get(k)?.max);
      if(step.known)for(const [k,n] of step.path)skills.set(k,Math.max(n,skills.get(k)??0));
    }
    for(const k of source.keys())raw.set(k,demand.get(k));
    return {...result,raw,demand,surplus,skills,times,blocked,selected};
  }

  const drafts=new Map();
  function render(content,c,target,ui){
    const {comparison,itemLink,skillLink,path,group,line,where}=ui;
    const name=k=>c.items.get(k).name;
    const fmt=n=>n.toLocaleString();
    const duration=n=>n==null?'Incomplete':craftTime(n,1);
    const fresh=()=>({quantity:1,recipes:new Map(),stations:new Map(),build:new Map(),buildAll:false,view:'Build order'});
    const state=drafts.get(target)||fresh();
    drafts.set(target,state);
    const qty=el('input'), reset=button('Reset plan',()=>{
      Object.assign(state,fresh());
      qty.value='1';
      update();
    });
    qty.type='number';qty.min='1';qty.max='1000000';qty.value=state.quantity;
    const top=el('div',undefined,'craftTop planControls'), body=el('div',undefined,'planBody');
    top.append(labeled('Units needed',qty),reset);
    content.append(top,body);
    qty.oninput=()=>update();

    function update(focus){
      body.replaceChildren();
      let p;
      try{
        p=plan(c,target,qty.valueAsNumber,state);
      }catch(e){
        if(!(e instanceof RangeError))throw e;
        body.append(el('p',e.message,'bad'));
        return;
      }
      state.quantity=qty.valueAsNumber;
      const {steps,equipment,source,skills,raw,selected,demand}=p;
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
      const views={'Build order':order,Tree:tree,Materials:materials,Machines:machines,Skills:training,Routes:choices};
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
        for(const [k] of source)panel.append(line(itemLink(k,demand.get(k)),reason(k)));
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
          if(!s||equip&&equipment.get(k)!=='build')return line(itemLink(k,n),equip?
            (equipment.get(k)==='available'?'Existing machine':'Supply this machine'):reason(k));
          const node=el('details',undefined,'planBranch'), summary=el('summary');
          summary.append(illustrate(el('span',label),c.items.get(k)),el('small','Step '+s.number));
          node.append(summary);
          const fill=()=>{
            if(node.childElementCount>1)return;
            const box=el('div',undefined,'planChildren');
            box.append(line(station(s)+' · '+fmt(s.runs)+(s.runs===1?' batch':' batches')+' across plan',jump(s)));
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
      function materials(){
        panel.append(note('Starting quantities combine all branches before batch rounding. Inventory is not deducted.'));
        const list=group(el('h3','Gather or supply'));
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
            missing:'Supply externally · no build recipe',available:'Already available',build:'Build once'})[mode]));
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
    update();
  }

  return {plan,routes,render};
})();
if(typeof module!=='undefined')module.exports=progressions;

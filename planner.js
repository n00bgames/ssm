'use strict';

// The planner works on a copy. Only the fields below enter a saved plan.
const seedlingPlanner=(()=>{
  const pools={
    Physical:['Strength','Agility','Dexterity','Perception','Stamina','Resilience'],
    Mental:['Intelligence','Willpower','Intuition','Charisma','Creativity','Memory']
  };
  const names=Object.values(pools).flat(), format='ssm-plan-1';
  const fixed=value=>Object.fromEntries(names.map(name=>[name,value]));
  const total=(stats,pool)=>pool.reduce((n,key)=>n+stats[key],0);
  const matches=typeof module==='undefined'?profileSkill:require('./crafting.js').profileSkill;
  function vocations(c){
    const groups=new Map();
    for(const {key} of c.tree.ordered){
      const skill=c.skills.get(key), name=skill.category||'Other';
      if(!groups.has(name))groups.set(name,{name,keys:[],checks:[]});
      const group=groups.get(name);
      group.keys.push(key);
      for(const check of skill.checks||[]){
        const stats=check.stats.filter(s=>names.includes(s));
        if(stats.length)group.checks.push({...check,key,stats});
      }
    }
    const allChecks=[...groups.values()].flatMap(g=>g.checks);
    const byName=new Map();
    for(const check of allChecks){
      const recipe=c.recipes[check.recipe];
      const labels=recipe?recipe.outputs.map(([id])=>'Produce '+c.items.get(id).name):
        [check.activity||c.items.get(check.treatment)?.name];
      for(const label of labels){
        if(!label)continue;
        if(!byName.has(label))byName.set(label,new Set());
        byName.get(label).add(check);
      }
    }
    for(const [name,group] of c.interests){
      // Repeated labels can represent distinct machines. Only include variants
      // when the observed count agrees with all matching catalog outcomes.
      const tasks=group.contributors?.length?group.contributors.flatMap(label=>{
        const matches=byName.get(label);
        if(matches?.size!==(group.variants?.[label]??1))return [{label}];
        return [...matches].map(check=>({label,check}));
      }):null;
      const linked=group.skills.map(skill=>c.names.get(skill.trim().toLowerCase())).filter(Boolean);
      const checks=tasks?[...new Set(tasks.map(t=>t.check).filter(Boolean))]:allChecks.filter(check=>linked.includes(check.key));
      const keys=[...new Set([...linked,...checks.map(x=>x.key)])];
      const category=groups.get(name);
      if(!category)groups.set(name,{name,keys,checks,tasks});
      else if(tasks){
        category.tasks=tasks;
        category.keys=[...new Set([...category.keys,...keys])];
        if(checks.length)category.checks=checks;
      }
    }
    return [...groups.values()].sort((a,b)=>a.name.localeCompare(b.name));
  }
  function usage(checks){
    const hits=fixed(0);
    for(const check of checks)for(const s of check.stats)hits[s]++;
    return Object.entries(hits).filter(([,n])=>n).sort((a,b)=>b[1]-a[1]);
  }
  function preset(checks){
    // Favor frequent checks with diminishing returns, then balance spare points.
    const weights=new Map(usage(checks)), stats=fixed(1);
    for(const pool of Object.values(pools)){
      const value=s=>stats[s]<6?(weights.get(s)||0)/stats[s]:0;
      for(let i=pool.length;i<18;i++){
        const [key]=[...pool].sort((a,b)=>value(b)-value(a)||stats[a]-stats[b]);
        stats[key]++;
      }
    }
    return stats;
  }
  function read(c,source){
    const object=x=>x&&typeof x==='object'&&!Array.isArray(x);
    const string=(s,max=256)=>typeof s==='string'&&s.trim()&&s.length<=max;
    const data=source?.profile??source;
    if(!object(data)||(data.format!=null&&data.format!==format)||
        (!data.skills&&!data.stats&&!data.perks&&data.format!==format)){
      throw Error('Choose an SSM Seedling export or a saved planner JSON file.');
    }
    if(data.name!=null&&data.name!==''&&!string(data.name,100))throw Error('Check the Seedling name.');
    const plan={format,name:data.name?.trim()||'',stats:null,skills:[],perks:[],interests:[],goal:''};
    if(data.stats!=null){
      const stats=data.stats;
      if(!object(stats)||Object.keys(stats).length!==names.length||
          names.some(s=>!Number.isInteger(stats[s])||stats[s]<1||stats[s]>10)||
          Object.values(pools).some(pool=>total(stats,pool)>18)){
        throw Error('Use all 12 base stats from 1 to 10 with up to 18 points in each pool.');
      }
      plan.stats={...stats};
    }
    const skills=object(data.skills)?Object.entries(data.skills).map(([skill,level])=>
      ({skill,level,...(c.skills.has(skill)?{skillKey:skill}:{})})):data.skills??[];
    if(!Array.isArray(skills)||skills.length>200)throw Error('Check the skill list.');
    const seen=new Set(), skipped=[];
    for(const e of skills){
      if(!object(e)||!string(e.skill)||(e.skillKey!=null&&!string(e.skillKey))||
          !['number','string'].includes(typeof e.level)||String(e.level).length>256||
          (e.progress!=null&&(!Number.isInteger(e.progress)||e.progress<0||e.progress>100))){
        throw Error('Check skill names, levels and progress.');
      }
      const result=matches(c,e);
      if(result&&seen.has(result.key))throw Error('Keep one level per skill for '+e.skill+'.');
      if(result?.level==null)skipped.push(e.skill);
      else seen.add(result.key);
      plan.skills.push({skill:e.skill,level:String(e.level),...(e.skillKey?{skillKey:e.skillKey}:{}),
        ...(e.progress!=null?{progress:e.progress}:{})});
    }
    const perks=data.perks??[];
    if(!Array.isArray(perks)||perks.length>200)throw Error('Check the list of earned perks.');
    for(const p of perks){
      const {perk,effect=''}=typeof p==='string'?{perk:p}:p||{};
      if(!string(perk)||typeof effect!=='string'||effect.length>256)throw Error('Check perk names and effects.');
      plan.perks.push({perk,effect});
    }
    const interests=data.interests??[];
    if(!Array.isArray(interests)||interests.length>3||interests.some(i=>!string(i,60))||
        new Set(interests.map(i=>i.trim().toLowerCase())).size!==interests.length){
      throw Error('Choose up to three different interests.');
    }
    plan.interests=interests.map(i=>i.trim());
    if(data.goal){
      if(!vocations(c).some(v=>v.name===data.goal))throw Error('This vocation is missing from the installed catalog.');
      plan.goal=data.goal;
    }
    return {plan,skipped};
  }
  function rank(c,groups,plan){
    const levels=new Map();
    for(const e of plan.skills){
      const m=matches(c,e);
      if(m?.level!=null)levels.set(m.key,m.level+(e.progress||0)/100);
    }
    const trained=[...levels.values()].some(n=>n>0);
    const measureStats=plan.stats&&groups.some(g=>g.checks.length)&&names.some(s=>plan.stats[s]>1);
    const mastery=key=>Math.min(1,(levels.get(key)||0)/(c.skills.get(key).max||1));
    function score(keys,checks,interest=false){
      const learned=interest&&checks.length?
        checks.reduce((n,check)=>n+mastery(check.key),0)/checks.length:Math.max(0,...keys.map(mastery));
      // Compare to the feasible preset. A vocation with only two relevant
      // stats should not automatically beat one that needs five.
      let affinity=null;
      if(measureStats&&checks.length){
        const target=preset(checks);
        let earned=0,possible=0;
        for(const [s,count] of usage(checks)){
          possible+=count*(target[s]-1);
          earned+=count*(Math.min(plan.stats[s],target[s])-1);
        }
        affinity=possible?earned/possible:null;
      }
      // Missing checks must not make an unmeasured field outrank measured ones.
      if(affinity===null&&!learned)return null;
      return 100*((affinity??0)*(trained ? .6 : 1)+learned*(measureStats ? .4 : 1));
    }
    const ranked=groups.map(group=>{
      const {checks,keys}=group;
      const specialties=keys.map(key=>({key,score:score([key],checks.filter(x=>x.key===key))}))
        .filter(item=>item.score!=null).sort((a,b)=>b.score-a.score||mastery(b.key)-mastery(a.key));
      return {...group,specialties,score:score(keys,checks,Boolean(group.tasks)),hits:usage(checks)};
    }).sort((a,b)=>(b.score??-1)-(a.score??-1)||b.checks.length-a.checks.length);
    return {ranked,levels,trained,measureStats};
  }
  function open(page,c,roster,selected){
    const back=link('← Seedlings','seedlings','more');
    page.replaceChildren(back,el('h2','Seedling planner'));
    if(!c?.skills.size){
      page.append(note('The planner needs the crafting catalog. Ask the Host to install it or retry.'));
      return;
    }
    const groups=vocations(c),hasChecks=groups.some(g=>g.checks.length);
    const shell=el('div',undefined,'seedPlan'),nav=el('div',undefined,'planSteps'),
      content=el('div',undefined,'panel'),aside=el('aside',undefined,'panel planFit'),
      grid=el('div',undefined,'planGrid'),error=el('p',undefined,'bad'),body=el('div'),foot=row();
    const steps=['Start','Base stats','Skills & perks','Interests','Review'];
    let plan,step=0,collect=()=>{},dirty=false,source='',skipped=[];
    grid.append(content,aside);
    error.role='alert';
    content.append(body,error,foot);
    shell.append(nav,grid);
    page.append(shell);
    if(!hasChecks)shell.prepend(note('This catalog has no stat checks. Rankings use learned levels. Ask the Host to rebuild the catalog for stat presets.'));
    function safely(fn){
      error.textContent='';
      try{fn()}catch(e){error.textContent=e.message;error.scrollIntoView({block:'nearest'})}
    }
    function load(data,label,next){
      const parsed=read(c,data);
      if(dirty&&!confirm('Replace this draft? Save a plan JSON first to keep your edits.'))return;
      ({plan,skipped}=parsed);
      source=label;
      dirty=false;
      show(next);
    }
    function sync(){
      for(const control of body.querySelectorAll('input,select'))if(!control.reportValidity())throw Error('Check the highlighted field.');
      collect();
      ({plan,skipped}=read(c,plan));
    }
    function go(i){safely(()=>{sync();show(i)})}
    function show(i){
      step=i;collect=()=>{};
      nav.replaceChildren();
      steps.forEach((name,j)=>{
        const tab=button((j+1)+' · '+name,()=>go(j));
        if(i===j)tab.setAttribute('aria-current','step');
        nav.append(tab);
      });
      body.replaceChildren();foot.replaceChildren();error.textContent='';
      [start,stats,experience,interests,review][i]();
      if(i)foot.append(button('Back',()=>go(i-1)));
      if(i<4)foot.append(button('Next · '+steps[i+1],()=>go(i+1),'primary'));
      else foot.append(button('Save plan JSON',()=>safely(()=>{
        sync();
        saveFile(new Blob([JSON.stringify(plan,null,2)],{type:'application/json'}),
          (plan.name||'Seedling').replace(/[^\p{L}\p{N} _-]/gu,'_')+' - plan.json',30000);
      }),'primary'));
      refresh();
      if(shell.getBoundingClientRect().top<0)shell.scrollIntoView({block:'start'});
    }
    function title(text){body.append(el('h3',text,'planTitle'))}
    function start(){
      title('Plan a new Seedling or check your roster');
      const file=el('input'),pick=el('select'),name=el('input'),goal=el('select');
      file.type='file';file.accept='.json,application/json';
      file.onchange=async()=>{
        const f=file.files[0];if(!f)return;
        file.value='';
        if(f.size>512*1024){error.textContent='Choose a JSON file up to 512 KiB.';return}
        try{
          const parsed=JSON.parse(await f.text());
          if(body.contains(file))safely(()=>load(parsed,'Imported JSON',4));
        }catch{error.textContent='Could not read JSON. Choose an SSM profile or saved plan.'}
      };
      option(pick,'','Choose a saved Seedling');
      roster.forEach((s,i)=>option(pick,i,seedlingLabel(s.profile)));
      pick.onchange=()=>{
        const s=roster[pick.value];pick.value='';
        if(s)safely(()=>load(s.profile,'Roster copy',4));
      };
      const help=importGuide('Where do I get the JSON?',
        'In SSM, open Seedlings and choose Export JSON on a card. You can also open a plan saved here. Use Plan on a card to skip the file.',
        'This planner reads files locally. It never changes your roster. SSM profiles include private details, so keep the original file private.');
      help.append(row(labeled('Import profile or plan',file)));
      if(roster.length)body.append(row(labeled('Use an existing Seedling',pick)));
      body.append(help);
      title(source+' · '+(plan.name||'Untitled'));
      name.maxLength=100;name.value=plan.name;name.placeholder='Name this build';
      name.oninput=()=>{plan.name=name.value;dirty=true};
      option(goal,'','Explore all vocations');
      for(const g of groups)option(goal,g.name,g.name);
      goal.value=plan.goal;
      goal.onchange=()=>{plan.goal=goal.value;dirty=true;refresh()};
      body.append(row(labeled('Seedling name',name),labeled('Target vocation',goal)),
        note('A target guides your build without boosting its ranking. Choose a preset in Base stats or enter your own values.'),
        button('Start fresh',()=>safely(()=>load({skills:[],stats:fixed(1)},'New build',0))));
    }
    function stats(){
      title('Base stats');
      body.append(note('Use base values before temporary effects. For an existing Seedling, leave stats off until you know them. Changes here only simulate a build.'));
      const toggle=button(plan.stats?'Ignore base stats':'Enter base stats',()=>{
        plan.stats=plan.stats?null:fixed(1);dirty=true;show(1);
      });
      body.append(toggle);
      if(!plan.stats)return;
      const pick=el('select');
      option(pick,'','Choose a vocation preset');
      for(const g of groups)if(g.checks.length)option(pick,g.name,g.name);
      if(groups.some(g=>g.name===plan.goal&&g.checks.length))pick.value=plan.goal;
      function replace(stats){plan.stats=stats;dirty=true;show(1)}
      const controls=row(button('Balanced',()=>replace(fixed(3))),button('Reset to 1',()=>replace(fixed(1))));
      if(hasChecks)controls.prepend(labeled('Build for',pick),button('Apply preset',()=>{
        const g=groups.find(g=>g.name===pick.value);
        if(!g){error.textContent='Choose a vocation first.';return}
        plan.goal=g.name;replace(preset(g.checks));
      }));
      body.append(controls,note('Presets favor frequently checked stats up to 6, then spread spare points. This is a planning rule. Each pool allows 18 points.'));
      const columns=el('div',undefined,'planPools');
      for(const [group,pool] of Object.entries(pools)){
        const box=el('section'),head=el('h4');
        const update=()=>head.textContent=group+' · '+total(plan.stats,pool)+' / 18';
        update();box.append(head);
        for(const stat of pool){
          const slider=el('input'),value=el('b',plan.stats[stat]),label=el('label',stat);
          slider.type='range';slider.min=1;slider.max=10;slider.value=plan.stats[stat];
          slider.setAttribute('aria-label',stat);
          slider.oninput=()=>{
            const max=18-total(plan.stats,pool)+plan.stats[stat];
            error.textContent=Number(slider.value)>max?'Lower another '+group.toLowerCase()+' stat to free up points.':'';
            plan.stats[stat]=Math.min(max,Number(slider.value));slider.value=plan.stats[stat];
            value.textContent=slider.value;dirty=true;update();refresh();
          };
          label.append(value,slider);box.append(label);
        }
        columns.append(box);
      }
      body.append(columns);
    }
    function experience(){
      title('What has this Seedling learned?');
      body.append(note('Leave new builds blank. Scan a Skills screenshot or enter levels and progress. Earned perks are saved for reference and do not change your base stats or score.'));
      const skills=skillSection(plan.skills,c,plan),perks=groupEditor('perks',groupFields.perks,plan.perks,plan);
      if(c.interests.size){
        const buttons=new Map();
        function update(){
          perks.collect();
          const earned=new Set(plan.perks.map(e=>e.perk.trim().toLowerCase()));
          for(const [add,perk] of buttons){
            add.disabled=earned.has(perk.toLowerCase());
            add.textContent=(add.disabled?'✓ ':'+ ')+perk;
          }
        }
        perks.box.addEventListener('input',update);
        perks.box.addEventListener('click',update);
        body.append(el('h4','Associated perks'),note('After satisfying an interest, pick one of three random offers in SEED. Here, add only perks already earned.'));
        for(const [name,group] of c.interests){
          const list=el('details'),cards=el('div',undefined,'planPerks');
          list.open=name===plan.goal||plan.interests.includes(name)||c.interests.size===1;
          list.append(el('summary',name+' · '+Object.keys(group.perks).length),cards);
          for(const [perk,effect] of Object.entries(group.perks)){
            const card=el('div');
            const add=el('button');
            add.type='button';
            add.onclick=()=>{
              perks.add({perk,effect});dirty=true;update();
            };
            buttons.set(add,perk);
            card.append(add,el('small',effect||'Effect not yet recorded'));
            if(group.descriptions?.[perk]){
              const detail=el('details');
              detail.append(el('summary','Description'),note(group.descriptions[perk]));
              card.append(detail);
            }
            cards.append(card);
          }
          body.append(list);
        }
        update();
      }
      body.append(perks.box,skills.box);
      collect=()=>{skills.collect();perks.collect()};
      skills.box.onchange=()=>safely(()=>{skills.collect();dirty=true;refresh()});
    }
    function interestHelp(){
      body.append(importGuide('Where to pursue an interest',
        'Schedule Pursue Interest where the Seedling can use suitable equipment. Try a weight bench for Sports or a Carpentry Station for Woodworking.',
        'These are player tips. Progress outside scheduled blocks is unconfirmed. Skill requirements below apply to skills, not perks.'));
    }
    function interests(){
      title('Life stage interests');
      body.append(note('Record up to three interests using the names in your game. These are planning notes. SSM has no complete interest or perk list in this catalog.'));
      interestHelp();
      const fields=row(),inputs=[],list=el('datalist');
      list.id='interestExamples';
      for(const name of new Set([...c.interests.keys(),...c.interestActivities.keys(),'Cooking','Engineering','Medicine']))option(list,name,name);
      for(let i=0;i<3;i++){
        const input=el('input');
        input.maxLength=60;input.value=plan.interests[i]||'';input.setAttribute('list',list.id);
        fields.append(labeled('Interest '+(i+1),input));inputs.push(input);
      }
      body.append(fields,list);
      if(c.interestActivities.size){
        const tags=el('details');
        tags.append(el('summary','Game data · tagged activities for '+c.interestActivities.size+' interests'),
          note('These activities have explicit interest tags. The catalog does not tag production recipes by interest.'));
        for(const [name,activities] of c.interestActivities){
          tags.append(el('strong',name),note(activities.join(' · ')));
        }
        body.append(tags);
      }
      const references=el('div');
      function update(){
        references.replaceChildren();
        const chosen=inputs.map(i=>i.value.trim().toLowerCase());
        for(const [name,activities] of c.interestActivities){
          if(chosen.includes(name.toLowerCase()))references.append(note(name+' · '+activities.join(' · ')));
        }
        for(const g of groups)if(g.tasks&&chosen.includes(g.name.toLowerCase())&&plan.goal!==g.name){
          references.append(contributors(g));
        }
      }
      fields.oninput=update;
      update();body.append(references);
      collect=()=>{plan.interests=inputs.map(input=>input.value.trim()).filter(Boolean)};
      if(plan.goal)body.append(guide(rank(c,groups,plan),plan.goal));
    }
    function contributors(g){
      const box=el('details'),list=el('div',undefined,'planTasks'),search=el('input'),count=el('small');
      const places=new Set(),tagged=new Set(c.interestActivities.get(g.name)||[]);
      const rows=g.tasks.map(({label,check})=>{
        const recipe=c.recipes[check?.recipe];
        const stations=recipe?.machines.map(id=>c.items.get(id).name)||[];
        for(const station of stations)places.add(station);
        const fields=check?[...stations,c.skills.get(check.key).name,check.stats.join(' + ')]:
          [tagged.has(label)?'No stat check':'Catalog check unconfirmed'];
        return [label,...fields,tagged.has(label)?'Game tag + screenshot':'Screenshot'].join(' · ');
      });
      search.type='search';search.placeholder='Activity, station or skill';
      function filter(){
        const q=search.value.trim().toLowerCase();
        const found=rows.filter(r=>r.toLowerCase().includes(q));
        list.replaceChildren(...found.map(text=>note(text)));
        count.textContent=found.length+' of '+rows.length+' routes · '+new Set(g.tasks.map(t=>t.label)).size+' distinct activity names';
      }
      search.oninput=filter;
      box.ontoggle=()=>{if(box.open)filter()};
      box.append(el('summary',g.name+' · Contributing activities ('+rows.length+')'),
        note('Confirmed in game screenshots. Repeated names can use different workstations.'),
        labeled('Find a contributing activity',search),count,list);
      const section=el('div');
      if(places.size)section.append(note('Workstations · '+[...places].sort().join(', ')));
      section.append(box);
      return section;
    }
    function guide(result,goal){
      const g=result.ranked.find(v=>v.name===goal);
      const box=el('div',undefined,'planGuide');
      box.append(el('h3',g.name+' · training route','planTitle'));
      const interest=c.interests.get(goal);
      if(interest){
        if(g.tasks)box.append(contributors(g));
        else box.append(note('Player-reported interest · related skills are SSM suggestions.'));
        const list=el('details');
        list.append(el('summary','Associated perks · '+goal));
        for(const [name,effect] of Object.entries(interest.perks)){
          const earned=plan.perks.some(p=>p.perk.toLowerCase()===name.toLowerCase());
          list.append(note((earned?'Earned · ':'')+name+' — '+(effect||'Effect not yet recorded')));
          if(interest.descriptions?.[name])list.append(el('small',interest.descriptions[name]));
        }
        box.append(list);
      }
      if(g.hits.length){
        const target=preset(g.checks);
        box.append(note('Stat checks across '+g.checks.length+' tasks · '+g.hits.map(([s,n])=>s+' '+n).join(' · ')),
          note('Suggested base stats · '+g.hits.map(([s])=>s+' '+target[s]).join(' · ')));
      }else box.append(note('No stat checks recorded for this vocation.'));
      const explain=el('details');
      explain.append(el('summary','See the tasks behind the score'));
      const tasks=el('div',undefined,'planTasks');
      explain.ontoggle=()=>{
        if(!explain.open||tasks.childElementCount)return;
        for(const check of g.checks){
          const recipe=c.recipes[check.recipe];
          const name=check.activity||c.items.get(check.treatment)?.name||
            recipe?.outputs.map(([id])=>c.items.get(id)?.name).join(', ');
          const machines=recipe?.machines.map(id=>c.items.get(id)?.name).join(', ');
          tasks.append(note([name,machines,c.skills.get(check.key).name,check.stats.join(' + ')].filter(Boolean).join(' · ')));
        }
      };
      explain.append(tasks);
      if(g.checks.length&&!g.tasks)box.append(explain);
      if(g.keys.length)box.append(note('The examples below train skills. Check the contributing activities for interest progress. Open a skill in a new tab for the full guide.'));
      const order=[...new Set([...g.specialties.map(x=>x.key),...g.keys])];
      if(g.tasks)order.sort((a,b)=>g.checks.filter(t=>t.key===b).length-g.checks.filter(t=>t.key===a).length);
      for(const key of order){
        const skill=c.skills.get(key),line=el('div',undefined,'planRoute');
        const anchor=skillAnchor(key,skill,null);
        anchor.target='_blank';anchor.rel='noopener';
        const level=result.levels.get(key);
        line.append(anchor,el('strong',level==null?'Level unrecorded':'Level '+Math.floor(level)));
        if(g.tasks)line.append(note('Used in '+g.checks.filter(t=>t.key===key).length+' of '+g.checks.length+' matched routes.'));
        const path=skillPath(c.skills,key,0).slice(0,-1);
        const missing=path.filter(([parent,n])=>n>(result.levels.get(parent)??0));
        if(missing.length)line.append(note('First reach '+missing.map(([k,n])=>c.skills.get(k).name+' '+n).join(' → ')+'.'));
        const checked=[...(skill.activities||[]),...[...(c.remedies.get(key)||[])].map(id=>c.items.get(id).name)];
        if(checked.length)line.append(note('Related tasks · '+checked.slice(0,4).join(', ')));
        const recipes=trainingRecipes(c,key);
        const examples=recipes.slice(0,3).map(r=>{
          const item=c.items.get(r.outputs[0][0]).name,station=c.items.get(r.machines[0])?.name;
          const required=c.skills.get(r.skill)?.name;
          return item+(station?' at '+station:'')+(required?' ('+required+' '+(r.level??0)+')':'');
        });
        if(examples.length)line.append(note('Train with · '+examples.join(' · ')));
        if(!examples.length&&!checked.length){
          const book=[...(c.books.get(key)||[])][0];
          line.append(note(book?'Look for '+c.items.get(book).name+'.':'No training source recorded.'));
        }
        box.append(line);
      }
      return box;
    }
    function review(){
      const result=rank(c,groups,plan);
      title(plan.name||'Seedling plan');
      body.append(note(source+' · '+plan.skills.length+' recorded skills · '+plan.perks.length+' earned perks'));
      if(plan.skills.length)body.append(note(plan.skills.map(e=>e.skill+' '+e.level+(e.progress!=null?' ('+e.progress+'%)':'')).join(' · ')));
      if(skipped.length)body.append(note('Excluded from scoring · '+skipped.join(', ')+'. Verify names and levels in Skills & perks.'));
      if(plan.stats){
        for(const [group,pool] of Object.entries(pools)){
          const n=total(plan.stats,pool);
          body.append(el('strong',group+' · '+n+' / 18'+(n<18?' · '+(18-n)+' unspent':'')),
            note(pool.map(s=>s+' '+plan.stats[s]).join(' · ')));
        }
      }else body.append(note('Base stats are unknown. Add them in Base stats to see which tasks suit this Seedling.'));
      if(plan.interests.length)body.append(note('Interests · '+plan.interests.join(', ')));
      for(const p of plan.perks)body.append(note([p.perk,p.effect].filter(Boolean).join(' · ')));
      const goal=plan.goal||result.ranked.find(g=>g.score>0)?.name;
      if(goal){
        const picker=el('select');
        option(picker,'','Follow best match');
        for(const v of groups)option(picker,v.name,v.name);
        picker.value=plan.goal;
        picker.onchange=()=>{plan.goal=picker.value;dirty=true;show(4)};
        body.append(labeled('Explore a vocation',picker),guide(result,goal));
      }else body.append(note('Choose a target on Start or add stats or skills to get recommendations.'));
      interestHelp();
      body.append(note('Save a private JSON copy to reopen here. Leaving this page discards unsaved changes. Your roster stays unchanged.'));
    }
    function refresh(){
      const {ranked,trained,levels,measureStats:useStats}=rank(c,groups,plan);
      aside.replaceChildren(el('small','CATALOG '+(c.version||'')+'  /  SSM ESTIMATE'),el('h3','Vocation matches','planTitle'));
      if(plan.goal)aside.append(note('Target · '+plan.goal));
      const desc=el('details');
      desc.append(el('summary','How the score works'),
        note('SSM groups skills by catalog category and documented interest. Stat fit measures points above 1 up to each preset target, weighted by how often the stat is checked.'),
        note('With both inputs, stats contribute 60 points and skills 40. A single input gets all 100. SSM uses the strongest skill relative to its maximum for each category. For interests with recorded activities it averages proficiency across the matched routes.'),
        note('Ties favor broader evidence. Selected interests, perks and target choices never boost the score. Small samples are less reliable. Fit does not predict success odds or XP.'));
      const scored=ranked.filter(g=>g.score>0);
      if(!scored.length){
        aside.append(note('No clear favorite yet. Add skill levels or vary your base stats to compare vocations.'));
      }else{
        aside.append(note(trained&&useStats?'Base stats + learned skills':trained?'Learned skills only':'Base stats only'));
        for(const g of scored){
          const item=el('div',undefined,'planMatch'),meter=el('progress');
          const score=Math.round(g.score*10)/10;
          meter.max=100;meter.value=g.score;meter.setAttribute('aria-label',g.name+' fit');
          const pick=button(g.name,()=>safely(()=>{sync();plan.goal=g.name;dirty=true;show(4)}));
          item.append(row(pick,el('strong',score+' / 100')),meter);
          const skills=g.specialties.slice(0,3).map(({key})=>c.skills.get(key).name+
            (levels.has(key)?' '+Math.floor(levels.get(key)):''));
          item.append(el('small',skills.join(' · ')));
          if(useStats&&g.hits.length)item.append(el('small',g.checks.length+(g.checks.length===1?' task':' tasks')+' · '+g.hits.slice(0,2).map(([s])=>s+' '+plan.stats[s]).join(' · ')));
          aside.append(item);
        }
      }
      aside.append(desc);
    }
    body.oninput=()=>{if(step!==0)dirty=true};
    try{load(selected?.profile||{skills:[],stats:fixed(1)},selected?'Roster copy':'New build',selected?4:0)}
    catch(e){load({skills:[],stats:fixed(1)},'New build',0);error.textContent=e.message}
  }
  return {open,rank,vocations,read,preset,pools};
})();
if(typeof module!=='undefined')module.exports=seedlingPlanner;

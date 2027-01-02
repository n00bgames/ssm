'use strict';

// Reports and scans have display names, not the catalog's repository keys.
// Never use a guessed recipe, category or first match for conflicting art.
const iconName=name=>name.normalize('NFC').trim().toLowerCase().replace(/\s+/g,' ').replace(/(\d) ml\)/g,'$1ml)');
function indexItemIcons(items){
  const icons=new Map();
  for(const item of items.values()){
    if(!item.icon||!item.name)continue;
    const name=iconName(item.name);
    icons.set(name,icons.has(name)&&icons.get(name)!==item.icon?null:item.icon);
  }
  return icons;
}

function itemIconKey(icons,value){
  if(typeof value!=='string')return null;
  const name=iconName(value);
  if(icons.has(name))return icons.get(name);
  // The scanner occasionally reads the lower-case L in a volume as I or 1.
  const volume=name.replace(/\s*\((\d+)\s*m[i1l]\)$/, ' ($1ml)');
  return icons.get(volume)??null;
}

function itemColumn(key){
  return /^(item|resource|supply|product)$/i.test(key);
}

// Index by repository identifier, since numeric IDs and display names can collide.
function indexCrafting(data){
  const items=new Map(Object.entries(data.items)), skills=new Map(Object.entries(data.skills));
  const made=new Map(), used=new Map(), machines=new Map(), unlocks=new Map(), books=new Map();
  const training=new Map(),remedies=new Map();
  function add(map,key,value){
    if(!map.has(key))map.set(key,new Set());
    map.get(key).add(value);
  }
  for(const recipe of data.recipes){
    for(const [key] of recipe.outputs)add(made,key,recipe);
    for(const [key] of recipe.inputs)add(used,key,recipe);
    for(const key of recipe.machines)add(machines,key,recipe);
    if(recipe.skill)add(unlocks,recipe.skill,recipe);
    if(recipe.xpMultiplier==null||recipe.xpMultiplier>0){
      for(const key of recipe.trains||[])if(skills.has(key))add(training,key,recipe);
    }
  }
  for(const [key,item] of items){
    if(item.book)add(books,item.book.skill,key);
    if(item.treatmentSkill)add(remedies,item.treatmentSkill,key);
  }
  const names=new Map();
  for(const [key,skill] of skills){
    const name=skillName(skill.name);
    names.set(name,names.has(name)?null:key);
  }
  const linked=new Set([...unlocks.keys(),...books.keys()]);
  for(const r of data.recipes)for(const key of r.trains||[])linked.add(key);
  const tree=skillTree(skills,linked);
  return {items,itemIcons:indexItemIcons(items),skills,names,tree,made,used,machines,unlocks,training,remedies,books,recipes:data.recipes,
    interestRevisions:new Map(Object.entries(data.interestRevisions||{})),
    interests:new Map(Object.entries(data.interests||{})),interestActivities:new Map(Object.entries(data.interestActivities||{})),
    version:data.version,count:data.recipes.length};
}

// A recipe can require one specialty and train several different skills.
function trainingRecipes(c,key,query='',bonusFirst=false){
  const q=query.trim().toLowerCase();
  const name=id=>c.items.get(id)?.name||'';
  const rows=[...(c.training.get(key)||[])];
  return rows.filter(r=>!q||[...r.outputs.map(([id])=>name(id)),...r.machines.map(name),
    ...(r.unresolved||[]).map(s=>s.replaceAll('_',' ')),c.skills.get(r.skill)?.name]
    .some(v=>v?.toLowerCase().includes(q)))
    .sort((a,b)=>(bonusFirst?(b.xpMultiplier??0)-(a.xpMultiplier??0):0)||
      (a.level??-1)-(b.level??-1)||(b.xpMultiplier??0)-(a.xpMultiplier??0)||
      name(a.outputs[0][0]).localeCompare(name(b.outputs[0][0])));
}

// Keys identify nodes. Numeric IDs only determine display order within a tier.
function skillTree(skills,linked){
  const children=new Map(), ordered=[], seen=new Set(), extra=new Set();
  for(const [key,skill] of skills){
    const parent=skills.has(skill.parent)?skill.parent:null;
    if(!children.has(parent))children.set(parent,[]);
    children.get(parent).push(key);
  }
  for(const [parent,keys] of children){
    // Keep unreferenced leaves accessible in branches with production data.
    // A whole specialty branch may legitimately have no recipes or books.
    if(parent&&keys.some(key=>linked.has(key))){
      for(const key of keys)if(!linked.has(key)&&!children.has(key))extra.add(key);
    }
    keys.sort((a,b)=>{
      const left=skills.get(a),right=skills.get(b);
      return Number(extra.has(a))-Number(extra.has(b))||(left.level??0)-(right.level??0)||
        left.id-right.id||left.name.localeCompare(right.name);
    });
  }
  function visit(key,depth){
    if(seen.has(key))return;
    seen.add(key);
    ordered.push({key,depth});
    for(const child of children.get(key)||[])visit(child,depth+1);
  }
  for(const root of children.get(null)||[])visit(root,0);
  for(const key of skills.keys())if(!seen.has(key))visit(key,0);
  return {children,ordered,extra};
}

const skillName=name=>name.trim().replace(/\s+/g,' ').toLowerCase();
function profileSkill(c,entry){
  // Only fall back to names for profiles created before stable keys were saved.
  const key=entry.skillKey??c.names.get(skillName(entry.skill));
  const skill=c.skills.get(key);
  if(!skill)return null;
  const raw=String(entry.level??'').trim(), n=Number(raw);
  const level=/^\d+$/.test(raw)&&Number.isSafeInteger(n)&&n>=0&&n<=skill.max?n:null;
  return {key,skill,level};
}

function skillLevels(c,entries){
  const levels=new Map();
  for(const entry of entries){
    const match=profileSkill(c,entry);
    if(!match||match.level===null)continue;
    const {key,level}=match;
    // Conflicting legacy entries need review before claiming readiness.
    levels.set(key,levels.has(key)&&levels.get(key)!==level?null:level);
  }
  return levels;
}

function seedlingLabel(profile){
  return profile.cultivator?profile.name+' ('+profile.cultivator+')':profile.name;
}

function matchRecipe(skills,recipe,roster){
  const path=skillPath(skills,recipe.skill,recipe.level);
  if(!path.length||skills.get(path[0][0])?.parent||path.some(([key,min])=>
    !skills.has(key)||!Number.isInteger(min)||min<0||min>skills.get(key).max))return null;
  const ready=[], learning=[];
  for(const {name,levels} of roster){
    const gaps=[];
    for(const [key,required] of path){
      const current=levels.get(key);
      // A level-zero step needs no training. Still check every parent unlock.
      if(required>0&&(current==null||current<required))gaps.push({key,current,required});
    }
    if(gaps.length)learning.push({name,gaps});
    else ready.push(name);
  }
  return {ready,learning};
}

function skillPath(skills,key,level){
  const path=[], seen=new Set();
  while(key && !seen.has(key)){
    seen.add(key);
    path.unshift([key,level]);
    const skill=skills.get(key);
    key=skill?.parent;
    level=skill?.level;
  }
  return path;
}

function craftBatch(recipe,key,target){
  const guaranteed=recipe.outputs.reduce((n,[id,amount,chance])=>n+(id===key&&chance===100?amount:0),0);
  const runs=guaranteed ? Math.ceil(target/guaranteed) : 1;
  return {guaranteed,runs,total:guaranteed*runs,
    inputs:recipe.inputs.map(([id,n])=>[id,n*runs]),
    outputs:recipe.outputs.map(([id,n,p])=>[id,n*runs,p])};
}

function craftTime(seconds,runs){
  if(seconds==null)return 'Unknown';
  if(seconds===0)return '0 s listed';
  const n=seconds*runs;
  return [Math.floor(n/3600)+'h',Math.floor(n%3600/60)+'m',n%60+'s'].filter(v=>!/^0[hms]$/.test(v)).join(' ');
}

if(typeof module!=='undefined')module.exports={indexCrafting,trainingRecipes,skillPath,craftBatch,craftTime,profileSkill,skillLevels,matchRecipe,
  indexItemIcons,itemIconKey,itemColumn};

let pendingCatalog;
async function getCrafting(){
  try{
    pendingCatalog??=api('/api/crafting').then(data=>data&&indexCrafting(data));
    const catalog=await pendingCatalog;
    if(!catalog)pendingCatalog=null;
    return catalog;
  }catch(error){
    pendingCatalog=null;
    throw error;
  }
}

function illustrate(node,record,size=24){
  if(!record?.icon)return node;
  const img=el('img',undefined,'craftIcon');
  img.width=img.height=size;
  img.alt='';img.decoding='async';
  if(size<64)img.loading='lazy';
  img.onerror=()=>img.remove();
  img.src=scopedUrl('/api/crafting/icon?id='+encodeURIComponent(record.icon));
  node.prepend(img);
  return node;
}

// Leave text and accessible names intact. Reuse the catalog promise and the
// existing lazy, session-scoped image loader (including the isolated demo).
function itemBadge(name){
  const badge=el('span',undefined,'itemBadge');
  badge.setAttribute('aria-hidden','true');
  if(name?.trim())getCrafting().then(catalog=>{
    const icon=catalog&&itemIconKey(catalog.itemIcons,name);
    if(icon&&badge.isConnected)illustrate(badge,{icon},24);
  }).catch(()=>{}); // The package silhouette also works without a catalog.
  return badge;
}

function withItemIcon(node,name){
  if(typeof name==='string'&&name.trim())node.prepend(itemBadge(name));
  return node;
}

function itemField(input){
  const wrap=el('span',undefined,'itemField');
  wrap.append(itemBadge(input.value),input);
  input.addEventListener('input',()=>wrap.firstChild.replaceWith(itemBadge(input.value)));
  return wrap;
}

function skillAnchor(key,skill,level,showLevel=true){
  const params=new URLSearchParams({tab:'skills',key});
  if(level!=null)params.set('level',level);
  return illustrate(link(skill.name+(level==null||!showLevel?'':' '+level),'crafting?'+params),skill);
}

const craftingPage=(()=>{
  const tabs={items:'Items',machines:'Machines',progressions:'Progressions',skills:'Skill progression'};
  const filters=new Map();
  function href(tab,key){
    const params=new URLSearchParams(key?{tab,key}:{tab});
    return 'crafting?'+params;
  }
  const count=n=>n.toLocaleString();
  const group=(...children)=>{
    const box=el('div',undefined,'craftGroup');
    box.append(...children);
    return box;
  };
  function pieces(nodes,separator=' · '){
    const span=el('span');
    nodes.forEach((n,i)=>{if(i)span.append(separator);span.append(n)});
    return span;
  }
  function line(title,value){
    const node=el('div',undefined,'craftLine');
    node.append(typeof title==='string'?el('span',title):title,value);
    return node;
  }

  function details(c,tab,key,goal,roster,sources){
    const {items,skills,made,used,machines,unlocks,books}=c;
    const skillLink=(id,level)=>skills.has(id)?skillAnchor(id,skills.get(id),level):el('span',id||'Unspecified');
    const itemLink=(id,n)=>illustrate(link((n!=null?count(n)+' × ':'')+items.get(id).name,href('items',id)),items.get(id));
    const path=(id,level)=>id?pieces(skillPath(skills,id,level).map(([s,l])=>skillLink(s,l)),' → '):note('No requirement listed');
    const where=r=>{
      const names=r.machines.map(m=>illustrate(link(items.get(m).name,href('machines',m)),items.get(m)));
      for(const tag of r.unresolved)names.push(el('span',tag.replace(/^TAG_MACHINE_/,'').replaceAll('_',' ').toLowerCase()+' (model unknown)','muted'));
      return names.length?pieces(names,' or '):el('span','Not specified','muted');
    };
    function improvement(){
      const section=group(el('h3','How to improve '+record.name));
      section.classList.add('skillTraining');
      const tips=s=>(s.description||'').split(/\n\s*\n/).slice(1)
        .filter(text=>/\b(train|training|XP|direct control)\b/i.test(text));
      const notes=tips(record);
      for(const text of notes)section.append(el('p',text));
      // Some specialties describe a bonus to their parent in prose only.
      for(const id of c.tree.children.get(key)||[]){
        for(const text of tips(skills.get(id))){
          if(text.toLowerCase().includes(record.name.toLowerCase()+' xp'))
            section.append(line(skillLink(id),el('span',text)));
        }
      }
      const guides=[...(books.get(key)||[])].sort((a,b)=>items.get(a).book.high-items.get(b).book.high);
      const actions=record.activities||[],remedies=[...(c.remedies.get(key)||[])];
      if(actions.length||remedies.length){
        section.append(el('h4','Where this skill is used'));
        if(actions.length)section.append(el('p',actions.join(' · ')));
        if(remedies.length)section.append(line('Treatments using',pieces(remedies.map(id=>itemLink(id)))));
        section.append(note('This skill affects these outcomes. The catalog does not confirm XP for each use.'));
      }
      if(guides.length){
        section.append(el('h4','Training books'));
        for(const id of guides){
          const b=items.get(id).book;
          section.append(line(b.low==null?'Up to level '+(b.high??'—'):'Levels '+b.low+'–'+(b.high??'—'),itemLink(id)));
        }
      }
      const total=c.training.get(key)?.size||0;
      if(!total){
        if(!notes.length&&!guides.length&&!actions.length&&!remedies.length)
          section.append(note('No training recipe, book or activity is linked to '+record.name+' in this catalog. Its XP source is unconfirmed.'));
        else section.append(note('No recipe in this catalog explicitly awards '+record.name+' XP.'));
        return section;
      }
      section.append(el('h4','Recipes that train this skill · '+count(total)),
        note('Choose a product for ingredients and batch sizes. Each row shows the workstation and required skill. XP multipliers apply to the recipe.'));
      const query=el('input'),sort=el('select'),table=el('div'),status=el('small');
      query.type='search';query.placeholder='Product, workstation or skill';
      query.setAttribute('aria-label','Search training recipes');
      sort.setAttribute('aria-label','Sort training recipes');
      option(sort,'level','Lowest required level first');
      option(sort,'bonus','Highest XP multiplier first');
      status.role='status';
      const controls=row(query,sort);
      controls.classList.add('trainingControls');
      if(total>1)section.append(controls);
      let rows,shown;
      function more(){
        const batch=rows.slice(shown,shown+10);
        for(const r of batch){
          const output=el('div'),requirement=el('div');
          output.append(pieces(r.outputs.map(([id,n,p])=>{
            const link=itemLink(id,n);
            if(p!=null&&p!==100)link.append(' ('+p+'%)');
            return link;
          }),' + '),el('br'),where(r));
          requirement.append(r.skill?skillLink(r.skill,r.level):el('small','No skill listed'));
          if(r.xpMultiplier!=null)requirement.append(el('span',r.xpMultiplier+'× XP',r.xpMultiplier>1?'good':'muted'));
          table.append(line(output,requirement));
        }
        shown+=batch.length;
        next.hidden=shown>=rows.length;
        status.textContent=!shown?'No training recipes match.':rows.length>10?'Showing '+shown+' of '+rows.length:'';
      }
      const next=button('Show more recipes',more);
      function refresh(){
        rows=trainingRecipes(c,key,query.value,sort.value==='bonus');
        shown=0;table.replaceChildren();more();
      }
      query.oninput=sort.onchange=refresh;
      const recipes=el('div',undefined,'trainingResults');
      recipes.append(table,status,next);
      section.append(recipes);refresh();
      return section;
    }
    function productList(title,recipes){
      const box=group(el('h3',title+' · '+recipes.length));
      const sorted=recipes.sort((a,b)=>(a.level??-1)-(b.level??-1)||
        items.get(a.outputs[0][0]).name.localeCompare(items.get(b.outputs[0][0]).name));
      for(const r of sorted){
        const [id,n]=r.outputs[0], product=itemLink(id,n);
        const txt=el('div');
        txt.append(product);
        if(tab!=='machines')txt.append(el('br'),where(r));
        box.append(line(txt,r.skill?skillLink(r.skill,r.level):el('small','Skill unspecified')));
      }
      return box;
    }
    function ingredient(id,n,ancestors){
      const row=el('div',undefined,'craftInput');
      row.append(itemLink(id,n));
      if(!made.has(id))return row;
      if(ancestors.has(id)){
        row.append(el('small','Already in this chain'));
        return row;
      }
      if(!Number.isSafeInteger(n)||n>1e12||ancestors.size>=16){
        row.append(el('small','Open item to continue'));
        return row;
      }
      const branch=el('details'), chain=new Set(ancestors).add(id);
      branch.append(el('summary','Make '+items.get(id).name));
      branch.ontoggle=()=>{
        if(!branch.open||branch.childElementCount>1)return;
        for(const r of made.get(id))branch.append(recipeCard(r,id,n,chain));
      };
      row.append(branch);
      return row;
    }
    function comparison(r){
      const box=el('section',undefined,'craftRoster'), top=el('div',undefined,'craftTop');
      top.append(el('strong',demoMode?'Example Seedlings':'My Seedlings'),link(demoMode?'View profiles':'Edit skills','seedlings'));
      box.append(top);
      function message(text){
        box.append(note(text));
        return box;
      }
      if(!roster)return message('Could not load your Seedlings. Try refreshing.');
      if(!roster.length)return message('Add a Seedling and record its skills to compare this recipe.');
      const match=matchRecipe(skills,r,roster);
      if(!match)return message('The catalog lacks a complete skill requirement for this recipe.');
      const {ready,learning}=match;
      box.append(el('div',ready.length?'Skills met · '+ready.join(', '):'No confirmed matches',ready.length?'good':'muted'));
      if(learning.length){
        const list=el('details');
        list.open=learning.length<=4;
        list.append(el('summary','Skills to learn or verify · '+learning.length));
        for(const {name,gaps} of learning){
          const steps=el('div');
          for(const {key,current,required} of gaps){
            const step=el('div');
            const info=current===null?'conflicting levels':current===undefined?'unrecorded':'level '+current+' · +'+(required-current);
            step.append(skillLink(key,required),el('small',' ('+info+')'));
            steps.append(step);
          }
          list.append(line(name,steps));
        }
        box.append(list);
      }
      box.append(el('small','Skills for this step only. Check the workstation and supplies separately.'+
        (r.level===0?' Level 0 needs no training once prerequisites are met.':'')));
      return box;
    }
    function recipeCard(r,id,target,ancestors){
      const {runs,total,guaranteed,inputs,outputs}=craftBatch(r,id,target);
      const box=el('article',undefined,'craftRecipe');
      const heading=el('div',undefined,'craftTop');
      heading.append(el('strong',count(runs)+(runs===1?' batch':' batches'),'good'),
        el('small','Recipe #'+r.id));
      box.append(heading,line('Workstation',where(r)),line('Skill path',path(r.skill,r.level)),comparison(r));
      if(!guaranteed)box.append(note('Chance output only. Showing a single batch.'));
      if(guaranteed&&total>target)box.append(note(count(total-target)+' extra from whole batches.'));
      const flow=el('div',undefined,'craftFlow'), left=el('div'), right=el('div');
      left.append(el('h4','Ingredients'));
      if(!inputs.length)left.append(note('No inputs listed'));
      for(const [item,n] of inputs)left.append(ingredient(item,n,ancestors));
      right.append(el('h4','Outputs'));
      for(const [item,n,p] of outputs){
        const out=el('div',undefined,'craftInput');
        out.append(itemLink(item,n));
        if(p!==100)out.append(el('small',p+'% chance per batch'));
        right.append(out);
      }
      flow.append(left,right);
      box.append(flow);
      const times=el('div',undefined,'craftTimes');
      for(const [label,time] of [['Manual',r.manual],['Automatic',r.auto]]){
        const cell=el('div');
        cell.append(el('small',label+' · base time'),el('strong',craftTime(time,runs)));
        if(time>0)cell.append(el('small',count(time)+' s per batch'));
        times.append(cell);
      }
      box.append(times);
      if(r.trains?.length&&r.xpMultiplier!==0)box.append(line('Trains'+(r.xpMultiplier!=null?' · '+r.xpMultiplier+'× XP':''),
        pieces(r.trains.map(s=>skillLink(s)))));
      return box;
    }
    const isSkill=tab==='skills', record=(isSkill?skills:items).get(key);
    const content=el('div',undefined,'panel craftDetail');
    const header=el('div',undefined,'craftTop');
    header.append(el('small',[record.category,record.subtype].filter((v,i,a)=>v&&a.indexOf(v)===i).join(' / ')),
      el('small','#'+record.id));
    content.append(header,illustrate(el('h2',record.name),record,72));
    if(tab==='progressions'){
      progressions.render(content,c,key,{comparison,itemLink,skillLink,path,group,line,where},sources);
      return content;
    }
    if(!isSkill)content.append(link('Plan full progression →',href('progressions',key),'more'));
    if(record.description)content.append(note(record.description.split('\n\n')[0]));
    const facts=el('div',undefined,'craftFacts');
    const fact=(label,value)=>{if(value!=null)facts.append(el('span',label+' '+value))};
    if(isSkill){
      fact('Max level',record.max);
      fact('Base XP / sim hour',record.xp);
      if(record.bonus!=null)fact('Speed / level',Number((record.bonus*100).toFixed(3))+'%');
      content.append(facts,group(el('h3','Progression path'),path(key,goal)));
      if(!record.parent)content.append(note('No prerequisite listed.'));
      content.append(improvement());
      const next=(c.tree.children.get(key)||[]).map(child=>[child,skills.get(child)]);
      if(next.length){
        const list=group(el('h3','Skills unlocked'));
        for(const [child,s] of next)list.append(line('Level '+(s.level??'—'),skillLink(child)));
        content.append(list);
      }
      if(unlocks.has(key)){
        const required=el('details',undefined,'craftGroup');
        required.append(el('summary','Recipes by required level · '+count(unlocks.get(key).size)));
        required.ontoggle=()=>{
          if(required.open&&required.children.length===1)
            required.append(productList('Requires '+record.name,[...unlocks.get(key)]));
        };
        content.append(required);
      }
      else content.append(note('No recipes directly require this skill in this snapshot.'));
    }else{
      fact('Volume',record.volume);
      fact('Max uses',record.uses);
      if(record.lifespan!=null)fact('Lifespan',record.lifespan+' τ');
      content.append(facts);
      if(record.book)content.append(line('Teaches',skillLink(record.book.skill)),
        line('Minimum level',String(record.book.low??'Unspecified')),line('Through level',String(record.book.high??'Unspecified')));
      if(tab==='machines'){
        content.append(link('View machine as an item →',href('items',key),'more'));
        if(machines.has(key))content.append(productList('Production recipes',[...machines.get(key)]));
        else content.append(note('No recipes explicitly match this machine in the snapshot.'));
      }else{
        if(record.machine)content.append(link('See what this machine makes →',href('machines',key),'more'));
        if(made.has(key)){
          const qty=el('input'), results=el('div'), heading=el('div',undefined,'craftTop');
          qty.type='number';qty.min='1';qty.max='1000000';qty.value='1';
          heading.append(el('h3','Crafting · '+made.get(key).size+' '+(made.get(key).size===1?'recipe':'recipes')),labeled('Units needed',qty));
          const update=()=>{
            results.replaceChildren();
            if(!qty.value||!qty.validity.valid){
              results.append(note('Enter a whole number from 1 to 1,000,000.'));
              return;
            }
            for(const r of made.get(key))results.append(recipeCard(r,key,qty.valueAsNumber,new Set([key])));
          };
          qty.oninput=update;update();
          content.append(group(heading,results,note('Each recipe is a separate option. Times use simulation hours, minutes and seconds for this step only. Ingredient branches round up independently. Zero seconds is a source value, not a promise of instant production.')));
        }else content.append(note('No production recipe is listed for this item.'));
        if(used.has(key))content.append(productList('Used in',[...used.get(key)]));
      }
    }
    return content;
  }

  return async function open(id,query){
    const root=$('crafting');
    if(!pendingCatalog)root.replaceChildren(note('Loading crafting data…'));
    const tab=Object.hasOwn(tabs,query.get('tab'))?query.get('tab'):'items';
    let c,roster,sources;
    try{
      const [catalog,people,inventory]=await Promise.all([getCrafting(),
        ['items','progressions'].includes(tab)?api('/api/profiles?view=skills').catch(()=>null):null,
        tab==='progressions'?api('/api/stockpiles/planning').catch(()=>null):null]);
      sources=inventory;
      c=catalog;
      if(c&&people)roster=people.map(p=>({name:seedlingLabel(p),levels:skillLevels(c,p.skills)}));
    }catch(error){
      if(id===routeId)root.replaceChildren(note('Could not load crafting data. '+error.message));
      return;
    }
    if(id!==routeId)return;
    if(!c){
      root.replaceChildren(el('h2','Crafting'),note('This server has no game data installed yet.'));
      if(host){
        const guide=importGuide('Install the crafting catalog',
          'Extract the TacoSeed snapshot into game_data in the SSM checkout. For Docker, run this command on the host and reload Crafting.',
          'The installed catalog is available to all signed-in users.');
        guide.append(el('code','python ssm_crafting.py game_data --docker'));
        root.append(guide);
      }
      return;
    }
    const all=tab==='skills'?c.tree.ordered.map(({key})=>[key,c.skills.get(key)]):
      [...c.items].filter(([,v])=>tab!=='machines'||v.machine)
      .sort((a,b)=>a[1].name.localeCompare(b[1].name));
    const requested=query.get('key'), filtersNow=filters.get(tab)||{q:'',category:'',only:tab==='progressions'};
    const head=el('div',undefined,'craftTop'), nav=el('nav',undefined,'craftTabs');
    head.append(el('h2','Crafting'),el('small',(demoMode?'Fictional examples':c.version?'SEED '+c.version:'Local snapshot')+' · '+count(c.count)+' recipes'));
    nav.setAttribute('aria-label','Crafting database');
    for(const [name,title] of Object.entries(tabs)){
      const a=link(title,href(name));
      if(tab===name)a.setAttribute('aria-current','page');
      nav.append(a);
    }
    const grid=el('div',undefined,'craftGrid'), sidebar=el('div',undefined,'panel craftSide');
    const search=el('input'), select=el('select'), only=el('input'), total=el('small'), list=el('div',undefined,'craftList');
    search.type='search';search.placeholder='Name or numeric ID';search.value=filtersNow.q;
    select.setAttribute('aria-label','Filter by category');
    option(select,'','All categories');
    const category=v=>tab==='machines'?v.subtype||'Other':v.category;
    for(const cat of [...new Set(all.map(([,v])=>category(v)))].sort())option(select,cat,cat);
    select.value=filtersNow.category;
    only.type='checkbox';only.checked=filtersNow.only;
    total.role='status';
    sidebar.append(labeled(tab==='progressions'?'Find an item or machine':'Search '+tabs[tab].toLowerCase(),search),select);
    if(tab==='items'||tab==='progressions'){
      const check=el('label',undefined,'craftCheck');
      check.append(only,'With a recipe');
      sidebar.append(check);
    }
    sidebar.append(total,list);
    grid.append(sidebar);
    root.replaceChildren(head,nav,grid);
    function draw(explicit){
      function matches(){
        const q=search.value.trim().toLowerCase();
        return all.filter(([key,v])=>(!select.value||select.value===category(v))&&
          (!only.checked||c.made.has(key))&&[v.name,v.id,key,v.subtype].join(' ').toLowerCase().includes(q));
      }
      let found=matches();
      if(explicit&&!found.some(([key])=>key===explicit)){
        search.value='';select.value='';only.checked=false;found=all;
      }
      filters.set(tab,{q:search.value,category:select.value,only:only.checked});
      const chosen=found.find(([key])=>key===explicit)||found[0];
      list.replaceChildren();
      total.textContent=count(found.length)+' of '+count(all.length);
      grid.querySelector('.craftDetail')?.remove();
      if(!chosen){
        grid.append(el('p','No matches. Try a different name or clear the filters.','panel craftDetail'));
        return;
      }
      const selected=chosen[0];
      const fragment=document.createDocumentFragment();
      for(const [key,v] of found){
        const a=illustrate(link(v.name,href(tab,key)),v,40);
        if(tab==='skills'&&!search.value.trim())a.style.paddingInlineStart=(12+16*(skillPath(c.skills,key).length-1))+'px';
        const label=tab==='skills'?(v.parent?'Requires '+(c.skills.get(v.parent)?.name||v.parent)+' '+(v.level??''):'Starting skill'):
          tab==='machines'?(c.machines.get(key)?.size||0)+' recipes':v.subtype||v.category;
        a.append(el('small',label+' · #'+v.id));
        if(key===selected)a.setAttribute('aria-current','true');
        fragment.append(a);
      }
      list.append(fragment);
      const active=list.querySelector('[aria-current]');
      list.scrollTop=active.offsetTop-list.clientHeight/3;
      const level=query.get('level');
      const goal=tab==='skills'&&explicit===selected&&/^\d+$/.test(level)&&Number(level)<=chosen[1].max?Number(level):null;
      const detail=details(c,tab,selected,goal,roster,sources);
      grid.append(detail);
      document.title=chosen[1].name+' · Crafting · SSM';
      if(explicit&&requested===selected){
        if(matchMedia('(max-width:760px)').matches)detail.scrollIntoView({block:'start'});
        else if(grid.getBoundingClientRect().top<0)nav.scrollIntoView({block:'start'});
      }
    }
    function filter(){
      if(location.hash.includes('key='))history.replaceState(null,'','#'+href(tab));
      draw(null);
    }
    search.oninput=select.onchange=only.onchange=filter;
    draw(requested);
  };
})();

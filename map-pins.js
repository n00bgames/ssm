'use strict';

// Coordinates are relative to the saved layout. A game grid reference is
// optional because individual stitched maps have no common geographic origin.
const mapPins=(()=>{
  const presets=new Map([
    ['General',['pin','#ffc21a']],['Resources',['resource','#99d65d']],
    ['Businesses',['business','#65baff']],['Residential',['home','#c3a0ff']],
    ['Public services',['public','#ffda58']],['Hazards',['hazard','#ff7365']],
    ['Infrastructure',['power','#ffa344']],['Healthcare',['health','#5ce5cd']]
  ]);
  const paths={
    pin:'M12 22S4 14 4 10a8 8 0 1 1 16 0c0 4-8 12-8 12ZM15 10a3 3 0 1 1-6 0a3 3 0 1 1 6 0',
    resource:'M2 9L7 3H17L22 9L12 21ZM2 9H22M12 21L8 9L12 3L16 9L12 21',
    business:'M4 11V21H20V11M2 9L5 3H19L22 9Q20 14 16 10Q12 14 8 10Q4 14 2 9ZM9 21V15H15V21',
    home:'M2 11L12 2L22 11M5 9V21H10V15H14V21H19V9',
    public:'M2 8L12 2L22 8ZM5 11V18M12 11V18M19 11V18M2 21H22',
    hazard:'M12 2L23 21H1ZM12 9V14M12 17V17.5',
    power:'M14 1L3 14H11L10 23L21 9H13Z',
    health:'M9 2H15V9H22V15H15V22H9V15H2V9H9Z',
    water:'M12 2C9 7 5 10 5 15a7 7 0 1 0 14 0C19 10 15 7 12 2ZM9 15q0 3 3 3',
    tree:'M12 2L5 11H8L3 18H21L16 11H19ZM12 18V22',
    star:'M12 2L15 9L22 9L17 14L18 21L12 17L6 21L7 14L2 9L9 9Z',
    flag:'M5 22V3Q9 1 13 4T21 4V14Q18 16 13 13T5 13'
  };
  const shapes=new Map(Object.entries(paths).map(([key,path])=>[key,new Path2D(path)]));
  const category=p=>p.category||'General';
  const color=p=>p.color||'#ffc21a';
  function marker(ctx,x,y,p,selected=false){
    ctx.save();ctx.translate(x,y);
    ctx.beginPath();ctx.arc(0,0,selected?16:13,0,2*Math.PI);
    ctx.fillStyle=color(p);ctx.fill();
    ctx.lineWidth=2;ctx.strokeStyle='#171917';ctx.stroke();
    if(selected){ctx.beginPath();ctx.arc(0,0,19,0,2*Math.PI);ctx.strokeStyle='#fff';ctx.stroke()}
    const rgb=parseInt(color(p).slice(1),16);
    ctx.strokeStyle=((rgb>>16)*299+((rgb>>8)&255)*587+(rgb&255)*114)>138000?'#121514':'#fff';
    ctx.lineCap=ctx.lineJoin='round';ctx.lineWidth=2.5;ctx.scale(.73,.73);ctx.translate(-12,-12);
    ctx.stroke(shapes.get(p.icon||'pin'));ctx.restore();
  }
  function badge(p){
    const c=el('canvas',undefined,'pinBadge');c.width=c.height=60;
    c.setAttribute('aria-hidden','true');
    const ctx=c.getContext('2d');ctx.scale(2,2);marker(ctx,15,15,p);
    return c;
  }
  function profile(target){
    const business=target.kind==='business';
    const path=business?'businesses?'+new URLSearchParams({profile:target.name}):
      'properties?'+new URLSearchParams({tab:target.kind+'s',id:target.id});
    const a=link('Open '+target.kind+' · '+target.name+' ↗',path,'entityLink');
    a.target='_blank';a.rel='noopener';return a;
  }
  function editor(pin,layerIndex,data,targets,onApply){
    const dlg=el('dialog',undefined,'pinEditor'),form=el('form'),error=el('p','','bad');
    const existing=data.layers[layerIndex].pins.includes(pin);
    const title=existing?'Edit pin':'Place pin';
    dlg.setAttribute('aria-label',title);error.role='alert';
    function text(value,max,tag='input'){
      const field=el(tag);field.value=value||'';field.maxLength=max;return field;
    }
    function coord(value){
      const field=el('input');field.type='number';field.min=-100000;field.max=100000;
      field.step='any';field.required=true;field.value=value.toFixed(2);
      return field;
    }
    const name=text(pin.label,80),desc=text(pin.description,400,'textarea'),grid=text(pin.grid,48);
    const x=coord(pin.x),y=coord(pin.y),layer=el('select'),group=el('select'),custom=text('',40);
    name.required=true;desc.rows=3;grid.placeholder='Optional, e.g. 82, 160';
    data.layers.forEach((l,i)=>option(layer,i,l.name));layer.value=layerIndex;
    const styles=new Map(presets);
    for(const l of data.layers)for(const p of l.pins){
      if(!styles.has(category(p)))styles.set(category(p),[p.icon||'pin',color(p)]);
    }
    for(const key of styles.keys())option(group,key,key);
    option(group,'','+ New category');group.value=category(pin);
    const newGroup=labeled('New category name',custom);newGroup.hidden=true;
    const swatch=el('input'),icons=el('div',undefined,'pinChoices');
    swatch.type='color';swatch.value=color(pin);let icon=pin.icon||'pin';
    icons.setAttribute('role','group');icons.setAttribute('aria-label','Pin icon');
    function refresh(){
      for(const b of icons.children){
        b.setAttribute('aria-pressed',String(b.dataset.icon===icon));
        b.replaceChildren(badge({icon:b.dataset.icon,color:swatch.value}));
      }
    }
    for(const key of shapes.keys()){
      const b=button('',()=>{icon=key;refresh()});
      b.dataset.icon=key;b.title=key[0].toUpperCase()+key.slice(1);
      b.setAttribute('aria-label',b.title+' icon');icons.append(b);
    }
    swatch.oninput=refresh;refresh();
    group.onchange=()=>{
      newGroup.hidden=!!group.value;custom.required=!group.value;
      if(group.value){[icon,swatch.value]=styles.get(group.value);refresh()}
      else custom.focus();
    };
    const target=el('select');option(target,'','No profile');
    for(const [key,v] of Object.entries(targets)){
      option(target,key,(v.kind==='business'?'Business':v.kind==='lot'?'Lot':'Building')+' · '+v.name+(v.id?' (#'+v.id+')':''));
    }
    target.value=targets[pin.target]?pin.target:'';
    const hint=note('');
    function describe(){
      hint.textContent=pin.target&&!targets[pin.target]&&!target.value?
        'This profile is unavailable. Applying without a replacement will unlink this pin.':
        targets[target.value]?.id?'All Hosts can edit map pins. Only members with property access see this pin after publication.':
        'Published labels, coordinates and notes are visible to all signed-in members.';
    }
    target.onchange=describe;describe();
    const submit=el('button',existing?'Apply changes':'Add pin','primary');submit.type='submit';
    const head=row(el('h2',title),button('Cancel',()=>dlg.close()));
    const coords=el('div',undefined,'pinCoords');
    coords.append(labeled('Map X',x),labeled('Map Y',y),labeled('Game grid',grid));
    form.append(head,labeled('Pin label',name),row(labeled('Category',group),labeled('Layer',layer)),newGroup,
      row(labeled('Pin color',swatch),icons),labeled('Description',desc),coords,
      labeled('Linked profile',target),hint,error,submit);
    form.onsubmit=e=>{
      e.preventDefault();
      if(!name.value.trim()||(!group.value&&!custom.value.trim())){
        error.textContent='Enter a pin label and category.';return;
      }
      const cat=group.value||custom.value.trim();
      const result={label:name.value.trim(),category:[...styles.keys()].find(k=>k.toLowerCase()===cat.toLowerCase())||cat,
        icon,color:swatch.value,description:desc.value.trim(),grid:grid.value.trim(),
        x:x.value===pin.x.toFixed(2)?pin.x:x.valueAsNumber,y:y.value===pin.y.toFixed(2)?pin.y:y.valueAsNumber};
      if(target.value)result.target=target.value;
      onApply(result,Number(layer.value));dlg.close();
    };
    dlg.onclose=()=>dlg.remove();dlg.append(form);$('maps').append(dlg);dlg.showModal();name.focus();
  }
  return {category,marker,badge,profile,editor};
})();

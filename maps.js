'use strict';

const mapSettingsUrl='/api/admin/map-settings';
async function mapUploadSettings(route){
  const panel=$('mapSettings');
  panel.hidden=true;
  const limits=await api(mapSettingsUrl);
  if(route!==routeId)return;
  const field=el('input'),status=el('small'),form=el('form',undefined,'row');
  field.type='number';field.min=1;field.max=limits.maximumMiB;field.step=1;
  field.value=limits.uploadMiB;field.required=true;
  const save=el('button','Save map limit','primary');
  save.type='submit';status.role='status';
  field.oninput=()=>{status.textContent=''};
  form.onsubmit=async e=>{
    e.preventDefault();
    field.disabled=save.disabled=true;status.textContent='Saving…';
    try{
      const result=await post(mapSettingsUrl,{uploadMiB:field.valueAsNumber});
      status.textContent='Saved · '+result.uploadMiB+' MiB per map image. Reload any open map editors.';
    }catch(err){status.textContent=err.message}
    finally{field.disabled=save.disabled=false}
  };
  form.append(labeled('Maximum file size (MiB)',field),save,status);
  panel.replaceChildren(el('h2','Map uploads'),
    note('Set a limit of 1–'+limits.maximumMiB+' MiB per map image for all Hosts. Other uploads keep their own limits.'),
    form,note('For a large combined map, use Screenshot in the map editor. SSM resizes the selected area on this device before uploading it.'));
  panel.hidden=false;
}

function checkMapFile(file,limit){
  if(!file||!['image/png','image/jpeg','image/webp'].includes(file.type))
    throw Error('Choose a PNG, JPEG or WebP image. For a .sam project, choose Optimize SAM.');
  if(file.size>limit*1024*1024)
    throw Error('This file is '+(file.size/1048576).toFixed(1)+' MiB. The limit is '+limit+' MiB. Change it in Settings → Map uploads.');
}

// Crop on the user's device. Pixels outside the selected rectangle never leave the browser.
async function mapCrop(file,upload,limit){
  checkMapFile(file,limit);
  const image=new Image(),url=URL.createObjectURL(file);
  image.src=url;
  try{await image.decode()}catch{throw Error('Could not open this image. Try a smaller PNG, JPEG or WebP.')}
  finally{URL.revokeObjectURL(url)}
  const w=image.naturalWidth,h=image.naturalHeight;
  const dlg=el('dialog',undefined,'mapCrop'),preview=el('canvas'),error=el('p','','bad');
  const info=el('small'),progress=el('p','','muted');
  progress.role='status';
  function outputSize(width,height){
    const ratio=Math.min(1,5120/Math.max(width,height),Math.sqrt(24000000/(width*height)));
    return [Math.max(1,Math.floor(width*ratio)),Math.max(1,Math.floor(height*ratio))];
  }
  const factor=Math.min(1,1400/w,800/h);
  preview.width=Math.max(1,Math.round(w*factor));preview.height=Math.max(1,Math.round(h*factor));
  const ctx=preview.getContext('2d');
  let start,rect,busy=false;
  function render(x=0,y=0,width=w,height=h){
    rect=[x,y,width,height];
    info.textContent='Selected '+width+' × '+height+' px · Upload '+outputSize(width,height).join(' × ')+' px · Saved as compressed WebP';
    ctx.setTransform(preview.width/w,0,0,preview.height/h,0,0);
    ctx.drawImage(image,0,0);ctx.fillStyle='#000b';ctx.fillRect(0,0,w,h);
    ctx.drawImage(image,...rect,...rect);
    ctx.lineWidth=3/factor;ctx.strokeStyle='#b4dc66';ctx.strokeRect(...rect);
  }
  function point(e){
    const box=preview.getBoundingClientRect();
    return [Math.min(w,Math.max(0,Math.round(w*(e.clientX-box.left)/box.width))),
            Math.min(h,Math.max(0,Math.round(h*(e.clientY-box.top)/box.height)))];
  }
  preview.onpointerdown=e=>{
    if(busy)return;
    start=point(e);preview.setPointerCapture(e.pointerId);
  };
  preview.onpointermove=e=>{
    if(!start||busy)return;
    const [x,y]=point(e),[a,b]=start;
    if(x!==a&&y!==b)render(Math.min(a,x),Math.min(b,y),Math.abs(a-x),Math.abs(b-y));
  };
  preview.onlostpointercapture=()=>{start=null};
  dlg.oncancel=e=>{if(busy)e.preventDefault()};
  dlg.onclose=()=>dlg.remove();
  const save=button('Add to draft',async()=>{
    busy=true;error.textContent='';
    try{
      const canvas=el('canvas');
      progress.textContent='Preparing map on this device…';
      [canvas.width,canvas.height]=outputSize(rect[2],rect[3]);
      const context=canvas.getContext('2d');
      context.imageSmoothingQuality='high';
      context.drawImage(image,...rect,0,0,canvas.width,canvas.height);
      const blob=await new Promise(resolve=>canvas.toBlob(resolve,'image/webp',0.96));
      canvas.width=1;
      if(!blob)throw Error('Could not prepare the map. Try a smaller area.');
      checkMapFile(blob,limit);
      progress.textContent='Saving map to the draft…';
      await upload(blob);dlg.close();
    }catch(e){error.textContent=e.message}
    finally{busy=false;progress.textContent=''}
  },'primary');
  dlg.append(el('h2','Crop screenshot'),note('Drag a rectangle around the area to keep. Exclude chat, portraits and private details. Adding a screenshot also saves your current draft.'),
    preview,info,progress,error,row(button('Reset crop',()=>{if(!busy)render()}),button('Cancel',()=>{if(!busy)dlg.close()}),save));
  render();document.body.append(dlg);dlg.showModal();
}

async function mapPage(route,params){
  const page=$('maps'),key=params.get('id'),endpoint='/api/maps';
  const response=await api(endpoint+(key?'?id='+encodeURIComponent(key):''));
  if(route!==routeId)return;
  if(!key){
    const box=el('section',undefined,'panel');
    box.append(el('h2','Maps'));
    if(host){
      const input=el('input');
      input.maxLength=80;input.placeholder='Town or society';
      box.append(row(labeled('Map name',input),button('Create map',async()=>{
        const created=await post(endpoint,{action:'create',name:input.value});
        location.hash='maps?id='+created.id;
      },'primary'),button('Optimize SAM & daylight',()=>mapStudio())),note('Drafts are private to Hosts. Publishing makes every layer available to all signed-in members.'));
    }
    if(!response.length)box.append(note(host?'Create a map to start stitching screenshots.':'No maps have been published yet.'));
    for(const map of response){
      const entry=row(link(map.name,'maps?id='+map.id,'more'));
      if(host)entry.append(el('small',map.published?'Published':'Draft'));
      box.append(entry);
    }
    page.append(box);return;
  }
  const limit=host?(await api(mapSettingsUrl)).uploadMiB:null;
  if(route!==routeId)return;
  let {data,revision,published,changed,pinTargets}=response;
  const id=response.id,images=new Map(),canvas=el('canvas'),ctx=canvas.getContext('2d');
  const panel=el('section',undefined,'panel mapPanel'),tools=el('div'),side=el('aside'),stage=el('div');
  const title=el('h2',data.name),status=el('small'),notice=el('p','','bad'),mode=el('select');
  const zoomText=el('small'),grid=el('div',undefined,'mapGrid'),legend=el('div');
  let cx=0,cy=0,z=1,width,height,drag,layerIndex=0,tileIndex=0,dirty=false,busy=false,ghost=false;
  const layer=()=>data.layers[layerIndex],tile=()=>layer().tiles[tileIndex];
  const category=el('select'),search=el('input'),labels=el('input'),details=el('section',undefined,'pinDetails');
  const count=el('small'),filters=el('div',undefined,'pinFilters'),directory=el('div',undefined,'pinDirectory');
  let chosen=null,hits=[];
  function matchesPin(p){
    const target=pinTargets[p.target];
    return (!category.value||mapPins.category(p)===category.value)&&
      [p.label,p.description,p.grid,mapPins.category(p),target?.name].join(' ').toLowerCase().includes(search.value.trim().toLowerCase());
  }
  function pinInfo(){
    details.replaceChildren();details.hidden=!chosen;
    if(!chosen)return;
    const {pin,l}=chosen;
    const close=button('Close',()=>{chosen=null;pinInfo();draw()});
    const title=el('strong',pin.label,'grow');
    details.append(row(mapPins.badge(pin),title,close),
      el('small',[mapPins.category(pin),l.name,'X '+pin.x.toFixed(2)+' · Y '+pin.y.toFixed(2),
        pin.grid?'Grid '+pin.grid:''].filter(Boolean).join('  /  ')));
    if(pin.description)details.append(el('p',pin.description));
    const target=pinTargets[pin.target];
    if(target)details.append(mapPins.profile(target));
    if(host){
      if(pin.target&&!target)details.append(note('Profile unavailable. Edit the pin to choose a new profile or unlink it.'));
      details.append(row(button('Edit pin',()=>editPin(pin,l)),button('Remove pin',()=>{
        if(!confirm('Remove '+pin.label+' from the draft?'))return;
        l.pins.splice(l.pins.indexOf(pin),1);chosen=null;controls();edit();
      },'danger')));
    }
  }
  function editPin(pin,l){
    mapPins.editor(pin,data.layers.indexOf(l),data,pinTargets,(next,index)=>{
      const dest=data.layers[index],old=l.pins.indexOf(pin);
      if(old>=0&&dest===l)l.pins[old]=next;
      else{
        if(old>=0)l.pins.splice(old,1);
        dest.pins.push(next);
      }
      dest.visible=true;if(!dest.opacity)dest.opacity=1;
      if(layerIndex!==index){layerIndex=index;tileIndex=0;ghost=false}
      category.value=search.value='';mode.value='pan';chosen={pin:next,l:dest};
      if(pin.x!==next.x||pin.y!==next.y){cx=next.x;cy=next.y}
      controls();edit();
    });
  }
  function showPins(){
    directory.replaceChildren();
    let total=0,shown=0,selected=false;
    for(const l of data.layers){
      total+=l.pins.length;
      for(const pin of l.pins){
        if(!matchesPin(pin)||(!host&&(!l.visible||!l.opacity)))continue;
        shown++;
        const entry=button('',()=>{
          cx=pin.x;cy=pin.y;z=Math.max(z,0.8);mode.value='pan';
          chosen={pin,l};
          if(!l.visible||!l.opacity){l.visible=true;if(!l.opacity)l.opacity=1;controls();edit()}
          else{pinInfo();draw()}
          canvas.scrollIntoView({block:'center'});
        },'pinEntry');
        if(chosen?.pin===pin&&l.visible&&l.opacity)selected=true;
        const text=el('span');text.append(el('strong',pin.label),
          el('small',mapPins.category(pin)+' · '+l.name+(!l.visible||!l.opacity?' · hidden':'')));
        entry.append(mapPins.badge(pin),text);directory.append(entry);
      }
    }
    count.textContent=shown+' of '+total+' pins';
    if(!selected)chosen=null;
    pinInfo();
    if(!shown)directory.append(note(total?'No pins match the current filters and layers.':'No pins yet.'));
  }
  function pinControls(){
    const prior=category.value;
    category.replaceChildren();option(category,'','All categories');
    const categories=new Set(data.layers.flatMap(l=>l.pins.map(mapPins.category)));
    for(const name of [...categories].sort((a,b)=>a.localeCompare(b)))option(category,name,name);
    if(categories.has(prior))category.value=prior;
    showPins();
  }
  search.type='search';search.placeholder='Find a pin, grid or profile';
  search.setAttribute('aria-label','Find pins');category.setAttribute('aria-label','Filter pins by category');
  search.oninput=category.onchange=()=>{showPins();draw()};
  labels.type='checkbox';labels.checked=true;labels.onchange=draw;
  const labelSwitch=el('label',undefined,'mapToggle');labelSwitch.append(labels,'Labels');
  filters.append(search,category,labelSwitch,count);
  legend.append(directory);
  function warn(e){if(dirty&&panel.isConnected){e.preventDefault();e.returnValue=''}}
  if(host)window.addEventListener('beforeunload',warn);
  const visible=()=>data.layers.filter(l=>l.visible&&l.opacity>0);
  function report(){
    status.textContent=host?(dirty?'Unsaved edits':published?(changed?'Published · draft has changes':'Published'):'Saved draft'):'';
  }
  function edit(){
    if(host){dirty=true;report()}
    draw();
  }
  function fit(){
    const tiles=visible().flatMap(l=>l.tiles);
    if(tiles.length){
      const left=Math.min(...tiles.map(t=>t.x)),top=Math.min(...tiles.map(t=>t.y));
      const right=Math.max(...tiles.map(t=>t.x+t.w*t.scale)),bottom=Math.max(...tiles.map(t=>t.y+t.h*t.scale));
      cx=(left+right)/2;cy=(top+bottom)/2;
      z=Math.min(3,width/(right-left),height/(bottom-top))*0.94;
    }
    draw();
  }
  function zoom(factor,x=0,y=0){
    const next=Math.min(10,Math.max(0.001,z*factor));
    cx+=x*(1/z-1/next);cy+=y*(1/z-1/next);z=next;draw();
  }
  function draw(){
    if(!canvas.isConnected||!width)return;
    ctx.setTransform(canvas.width/width,0,0,canvas.height/height,0,0);
    ctx.clearRect(0,0,width,height);
    const X=x=>(x-cx)*z+width/2,Y=y=>(y-cy)*z+height/2;
    zoomText.textContent=Math.round(z*1000)/10+'%';
    const layers=visible();
    for(const l of layers){
      for(const t of l.tiles){
        const x=X(t.x),y=Y(t.y),w=t.w*t.scale*z,h=t.h*t.scale*z;
        if(x>width||x+w<0||y>height||y+h<0)continue;
        let img=images.get(t.id);
        if(!img){
          img=new Image();images.set(t.id,img);img.onload=draw;
          img.onerror=()=>{notice.textContent='A screenshot could not load. Reload the map.'};
          img.src=endpoint+'/tile?id='+id+'&tile='+t.id;
        }
        const selected=host&&mode.value==='move'&&tile()===t;
        ctx.globalAlpha=l.opacity*(selected&&ghost?0.48:1);
        if(img.complete&&img.naturalWidth)ctx.drawImage(img,x,y,w,h);
        ctx.globalAlpha=1;
        if(selected){ctx.strokeStyle='#ffca39';ctx.lineWidth=2;ctx.strokeRect(x,y,w,h)}
      }
    }
    hits=[];
    ctx.font='600 13px system-ui';ctx.textAlign='center';
    for(const l of layers)for(const pin of l.pins){
      if(!matchesPin(pin))continue;
      const x=X(pin.x),y=Y(pin.y),w=Math.min(width-14,ctx.measureText(pin.label).width+18);
      if(x<0||x>width||y<0||y>height)continue;
      const ax=Math.min(width-w/2-3,Math.max(w/2+3,x)),ay=y<46?y+21:y-44;
      const label=labels.checked||chosen?.pin===pin;
      if(label){
        ctx.fillStyle='#181a17ed';ctx.beginPath();ctx.roundRect(ax-w/2,ay,w,23,6);ctx.fill();
        ctx.fillStyle='#faf7e8';ctx.fillText(pin.label,ax,ay+16,w-10);
      }
      hits.push({x,y,ax,ay,w,pin,l,label});
    }
    for(const h of hits)mapPins.marker(ctx,h.x,h.y,h.pin,chosen?.pin===h.pin);
    if(!layers.some(l=>l.tiles.length||l.pins.length)){
      ctx.fillStyle='#c3c1b7';ctx.fillText(host?'Add a screenshot or show a layer':'Show a layer to explore',width/2,height/2,width-20);
    }
  }
  function resize(){
    const first=!width;
    width=canvas.clientWidth;height=canvas.clientHeight;
    const d=Math.min(devicePixelRatio,2);
    canvas.width=width*d;canvas.height=height*d;
    if(first)fit();else draw();
  }
  function offset(e){
    const r=canvas.getBoundingClientRect();
    return {x:e.clientX-r.left-width/2,y:e.clientY-r.top-height/2};
  }
  canvas.onwheel=e=>{
    e.preventDefault();const {x,y}=offset(e);zoom(e.deltaY>0?0.85:1/0.85,x,y);
  };
  canvas.onpointerdown=e=>{
    if(!e.isPrimary||e.button!==0||busy)return;
    const {x,y}=offset(e);
    if(host&&mode.value==='pin'){
      if(data.layers.reduce((sum,l)=>sum+l.pins.length,0)>=300){
        notice.textContent='This map already has 300 pins.';return;
      }
      notice.textContent='';mode.value='pan';
      editPin({x:cx+x/z,y:cy+y/z},layer());return;
    }
    const px=x+width/2,py=y+height/2;
    const hit=mode.value==='pan'&&(hits.findLast(h=>Math.hypot(h.x-px,h.y-py)<=17)||
      hits.findLast(h=>h.label&&Math.abs(h.ax-px)<=h.w/2&&py>=h.ay&&py<=h.ay+23));
    const moving=host&&(hit?hit.pin:mode.value==='move'&&layer().visible&&tile());
    drag={x,y,hit,moving,left:moving?moving.x:cx,top:moving?moving.y:cy};
    canvas.setPointerCapture(e.pointerId);
  };
  canvas.onpointermove=e=>{
    if(!drag||busy||!canvas.hasPointerCapture(e.pointerId))return;
    const {x,y}=offset(e),dx=(x-drag.x)/z,dy=(y-drag.y)/z;
    if(drag.hit&&!drag.moved&&Math.hypot(x-drag.x,y-drag.y)<5)return;
    drag.moved=true;
    if(drag.moving){
      const clamp=v=>Math.max(-100000,Math.min(100000,v));
      drag.moving.x=clamp(drag.left+dx);drag.moving.y=clamp(drag.top+dy);edit();
    }else{cx=drag.left-dx;cy=drag.top-dy;draw()}
  };
  canvas.onpointerup=()=>{
    if(drag?.hit&&(!drag.moved||host)){
      chosen=drag.hit;pinInfo();draw();
    }
    drag=null;
  };
  canvas.onlostpointercapture=()=>{drag=null};
  canvas.onkeydown=e=>{
    const delta={ArrowUp:[0,-1],ArrowDown:[0,1],ArrowLeft:[-1,0],ArrowRight:[1,0]}[e.key];
    if(!delta||busy)return;
    e.preventDefault();
    if(host&&mode.value==='move'&&tile()&&layer().visible){
      tile().x+=delta[0];tile().y+=delta[1];edit();
    }else{cx+=delta[0]*24/z;cy+=delta[1]*24/z;draw()}
  };
  // Render the selected layer without pins, other overlays or editor fades.
  async function mapReference(){
    const tiles=layer().tiles;
    const x=Math.min(...tiles.map(t=>t.x)),y=Math.min(...tiles.map(t=>t.y));
    const w=Math.max(...tiles.map(t=>t.x+t.w*t.scale))-x;
    const h=Math.max(...tiles.map(t=>t.y+t.h*t.scale))-y;
    const density=Math.min(3200/Math.max(w,h),Math.sqrt(8000000/(w*h)),
                           Math.max(...tiles.map(t=>1/t.scale)));
    const raster=el('canvas');
    raster.width=Math.ceil(w*density);raster.height=Math.ceil(h*density);
    const context=raster.getContext('2d');
    for(const t of tiles){
      let img=images.get(t.id);
      if(!img){
        img=new Image();img.src=endpoint+'/tile?id='+id+'&tile='+t.id;
      }
      await img.decode();
      context.drawImage(img,(t.x-x)*density,(t.y-y)*density,t.w*t.scale*density,t.h*t.scale*density);
    }
    return {raster,density,x,y};
  }
  async function persist(action,blob,placement){
    if(busy||route!==routeId)throw Error('Reopen the map to continue.');
    busy=true;panel.inert=true;
    try{
      if(action==='upload'&&dirty){
        const saved=await post(endpoint,{action:'save',id,revision,data});
        revision=saved.revision;changed=saved.changed;dirty=false;report();
      }
      const hadTiles=data.layers.some(l=>l.tiles.length);
      const coords=placement?.replace?placement:placement?{extend:1,...placement}:{x:cx,y:cy};
      const result=blob?await api(endpoint+'/tile?'+new URLSearchParams({id,revision,layer:layerIndex,...coords}),
        {method:'POST',body:blob}):await post(endpoint,{action,id,revision,data});
      if(route!==routeId)return;
      if(action==='delete'){dirty=false;location.hash='maps';return}
      ({data,revision,published,changed,pinTargets}=result);
      chosen=null;
      dirty=false;title.textContent=data.name;report();
      if(placement?.replace){
        mode.value='pan';ghost=false;images.delete(placement.replace);
      }else if(placement){
        tileIndex=0;mode.value='pan';ghost=false;fit();
      }else if(blob){
        tileIndex=layer().tiles.length-1;mode.value=hadTiles?'move':'pan';ghost=hadTiles;
        if(!hadTiles)fit();
      }else{mode.value='pan';ghost=false}
      controls();draw();
    }finally{panel.inert=false;busy=false}
  }
  function controls(){
    side.replaceChildren(el('h3','Layers'));tools.replaceChildren();
    for(const [i,l] of data.layers.entries()){
      const checkbox=el('input'),range=el('input'),label=el('label',undefined,'mapToggle');
      checkbox.type='checkbox';checkbox.checked=l.visible;
      checkbox.onchange=()=>{l.visible=checkbox.checked;edit();controls()};
      label.append(checkbox,l.name);
      range.type='range';range.min=0;range.max=100;range.value=l.opacity*100;
      range.setAttribute('aria-label',l.name+' opacity');
      range.oninput=()=>{const was=!!l.opacity;l.opacity=range.value/100;if(was!==!!l.opacity)showPins();edit()};
      const line=el('div',undefined,'mapLayer');line.append(label,range);
      if(host){
        const select=button(i===layerIndex?'Editing':'Edit',()=>{
          layerIndex=i;tileIndex=0;mode.value='pan';ghost=false;controls();draw();
        });
        select.disabled=i===layerIndex;line.append(select);
      }
      side.append(line);
    }
    pinControls();
    if(!host)return;
    const l=layer();
    side.append(button('Add layer',()=>{
      const name=prompt('New layer name')?.trim();
      if(!name)return;
      if(data.layers.length>=16)throw Error('Use up to 16 layers.');
      data.layers.push({name:name.slice(0,80),opacity:1,visible:true,tiles:[],pins:[]});
      layerIndex=data.layers.length-1;tileIndex=0;mode.value='pan';edit();controls();
    }));
    const input=imageInput(),[paste,hint]=pasteControl(input,panel,true);
    input.onchange=async()=>{
      const file=input.files[0];input.value='';notice.textContent='';
      try{await mapCrop(file,blob=>persist('upload',blob),limit)}
      catch(e){notice.textContent=e.message}
    };
    const rename=button('Rename layer',()=>{
      const name=prompt('Layer name',l.name)?.trim();
      if(name){l.name=name.slice(0,80);edit();controls()}
    });
    const remove=button('Remove layer',()=>{
      if(!confirm('Remove this layer and all its screenshots and pins from the draft?'))return;
      data.layers.splice(layerIndex,1);layerIndex=tileIndex=0;mode.value='pan';edit();controls();
    });
    remove.disabled=data.layers.length===1;
    const imports=row(labeled('Screenshot',input),paste,
      button('Auto-stitch & clean',()=>mapImport(l.name,blob=>persist('upload',blob),limit),tile()?'':'primary'),
      button('Optimize SAM & daylight',()=>mapStudio({layer:l.name,limit,upload:blob=>persist('upload',blob)})));
    if(tile())imports.append(button('Extend layer',()=>{
      mapImport(l.name,(blob,placement)=>persist('upload',blob,placement),limit,mapReference);
    },'primary'));
    tools.append(row(el('strong',l.name),rename,remove),imports,hint);
    tools.append(note('Optimize SAM & daylight processes sweeps on this device. Choose Trim overlapping sweeps for slow pans, or keep original pixels and export a single PNG.'));
    tools.append(note('PNG, JPEG or WebP · '+limit+' MiB per file. Use Screenshot for a combined map. Change the limit in Settings → Map uploads.'));
    if(tile())tools.append(note('Extend layer matches new shots to this layer, fills gaps and expands the edges. Existing tiles and pins stay in place.'));
    if(tile()){
      const list=el('select'),scale=el('input'),blend=el('input');
      l.tiles.forEach((t,i)=>option(list,i,'Tile '+(i+1)+' · '+t.w+' × '+t.h));
      list.value=tileIndex;list.onchange=()=>{tileIndex=Number(list.value);mode.value='move';controls();draw()};
      scale.type='number';scale.min=10;scale.max=500;scale.step=0.1;scale.value=+(tile().scale*100).toFixed(2);
      scale.oninput=()=>{
        if(!scale.value||!scale.validity.valid)return;
        const t=tile(),next=Number(scale.value)/100;
        t.x+=t.w*(t.scale-next)/2;t.y+=t.h*(t.scale-next)/2;t.scale=next;edit();
      };
      blend.type='checkbox';blend.checked=ghost;
      blend.onchange=()=>{ghost=blend.checked;mode.value='move';draw()};
      const fade=el('label',undefined,'mapToggle');fade.append(blend,'Fade selected tile for alignment');
      tools.append(row(labeled('Selected tile',list),labeled('Scale (%)',scale),fade,
        button('Daylight adjustment',()=>{
          const key=tile().id;
          return mapStudio({layer:l.name,limit,tile:{id:key,url:endpoint+'/tile?id='+id+'&tile='+key},
            upload:blob=>persist('upload',blob,{replace:key})});
        }),
        button('Bring to front',()=>{
          const selected=l.tiles.splice(tileIndex,1)[0];l.tiles.push(selected);
          tileIndex=l.tiles.length-1;edit();controls();
        }),
        button('Remove tile',()=>{
          if(!confirm('Remove this screenshot from the draft?'))return;
          l.tiles.splice(tileIndex,1);tileIndex=0;mode.value='pan';edit();controls();
        })));
    }
    const name=el('input');name.value=data.name;name.maxLength=80;
    name.oninput=()=>{data.name=name.value;edit()};
    const actions=row(labeled('Map name',name),button('Save draft',()=>persist('save')),
      button('Publish map',()=>{
        if(confirm('Publish all layers, including hidden ones, and pins to signed-in members? Pins linked to lots or buildings require access to that property.'))return persist('publish');
      },'primary'));
    if(published)actions.append(button('Unpublish',()=>{
      if(dirty)throw Error('Save your draft before unpublishing.');
      if(confirm('Hide the map from members and keep the draft?'))return persist('unpublish');
    }));
    actions.append(button('Delete map',()=>{
      if(prompt('Delete this map and all screenshots permanently? Type DELETE to confirm.')==='DELETE')return persist('delete');
    },'danger'));
    tools.append(actions);
  }
  option(mode,'pan','Pan map');option(mode,'move','Move tile');option(mode,'pin','Place pin');
  mode.onchange=draw;
  const bar=row(button('−',()=>zoom(0.8)),zoomText,button('+',()=>zoom(1.25)),button('Fit map',fit));
  if(host)bar.append(labeled('Tool',mode));
  canvas.tabIndex=0;canvas.setAttribute('aria-label','Map of the settlement. Use the arrow keys to pan or move the selected tile.');
  stage.append(bar,canvas,details,notice);
  stage.append(note(host?'Choose Place pin, then click the map. In Pan map, click a pin to edit or drag it to move it. Save the draft before leaving.':
    'Select a pin on the map or in the list to see its details.'));
  grid.append(stage,side);status.role='status';
  panel.append(row(link('← Maps','maps','more'),title,status),filters,grid,legend,tools);
  if(host)panel.append(importGuide('Stitch screenshots',
    'Keep zoom and camera angle fixed and overlap shots by about half. Use Auto-stitch & clean for a batch, or paste one shot here for manual cropping. Check for names and chat before adding to the draft.',
    'Pan to the next area before adding another shot. Align roads and lot corners using Move tile, fade and scale. Save draft before leaving. Publish only after reviewing every layer, even hidden ones.'));
  page.append(panel);report();controls();resize();
  const observer=new ResizeObserver(()=>{
    if(canvas.isConnected)resize();
    else{observer.disconnect();window.removeEventListener('beforeunload',warn)}
  });
  observer.observe(canvas);
}

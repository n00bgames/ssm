'use strict';

// Originals remain local. Only the reviewed composite goes to the normal draft endpoint.
function mapImport(layerName,upload,getReference){
  const dlg=el('dialog',undefined,'mapImport'),files=imageInput(),mode=el('select');
  const status=el('p','','muted'),error=el('p','','bad'),editor=el('div'),result=el('div');
  const inputBar=el('fieldset'),group=el('select'),shot=el('select'),preview=el('canvas'),source=el('canvas');
  const summary=el('p'),metrics=el('small'),confirmReview=el('input'),review=el('label',undefined,'mapToggle');
  const zoom=el('input'),viewport=el('div',undefined,'stitchPreview');
  let worker,images=[],boxes=[],initial=[],parts=[],start,working=false,saving=false;
  let reference,placement;
  const patch=el('canvas'),comparison=el('select');
  option(comparison,'combined','Combined map');
  option(comparison,'highlight','Highlight additions');
  option(comparison,'before','Existing coverage');
  option(comparison,'after','New coverage only');
  function compare(view){
    const {raster}=reference;
    const {x,y,s}=placement;
    const left=Math.min(0,x),top=Math.min(0,y);
    const w=Math.max(raster.width,x+s*patch.width)-left;
    const h=Math.max(raster.height,y+s*patch.height)-top;
    const scale=Math.min(1,4600/Math.max(w,h),Math.sqrt(12000000/(w*h)));
    preview.width=Math.ceil(w*scale);preview.height=Math.ceil(h*scale);
    const ctx=preview.getContext('2d');
    ctx.scale(scale,scale);ctx.translate(-left,-top);
    if(view!=='before'){
      ctx.drawImage(patch,x,y,s*patch.width,s*patch.height);
      if(view==='highlight'){
        ctx.globalCompositeOperation='source-atop';
        ctx.fillStyle='rgba(177,255,58,.75)';ctx.fillRect(x,y,patch.width*s,patch.height*s);
        ctx.globalCompositeOperation='source-over';
      }
    }
    if(view!=='after')ctx.drawImage(raster,0,0);
  }
  comparison.onchange=()=>compare(comparison.value);
  files.multiple=true;status.role='status';error.role='alert';
  option(mode,'0.91','Angled SEED camera');option(mode,'0','Flat screenshots');
  dlg.setAttribute('aria-label',getReference?'Extend layer':'Auto-stitch and clean');
  function lock(message=''){
    status.textContent=message;working=!!message;
    inputBar.disabled=working;editor.inert=working;result.inert=working;
  }
  function fail(message){
    error.textContent=message;lock();
  }
  function clear(){
    worker?.terminate();
    for(const image of images)URL.revokeObjectURL(image.src);
    images=[];parts=[];boxes=[];start=null;
    result.hidden=editor.hidden=true;
    source.width=preview.width=patch.width=1;
    reference=placement=null;
  }
  dlg.oncancel=e=>{if(saving)e.preventDefault()};
  dlg.onclose=()=>{clear();dlg.remove()};
  const close=button('Close',()=>{if(!saving)dlg.close()});
  function selection(){
    return boxes[Number(shot.value)];
  }
  function drawSource(extra){
    const img=images[Number(shot.value)];
    source.width=img.naturalWidth;source.height=img.naturalHeight;
    const ctx=source.getContext('2d');
    ctx.drawImage(img,0,0);
    ctx.fillStyle='rgba(5,12,9,.73)';ctx.strokeStyle='#ffc21a';
    ctx.lineWidth=Math.max(2,source.width/600);
    for(const rect of selection()){ctx.fillRect(...rect);ctx.strokeRect(...rect)}
    if(extra){ctx.strokeStyle='#c2f573';ctx.strokeRect(...extra)}
  }
  function change(){
    result.hidden=true;confirmReview.checked=false;start=null;drawSource();
    status.textContent='Masks or perspective changed. Rebuild to review the new result.';
  }
  function point(e){
    const b=source.getBoundingClientRect();
    return [Math.max(0,Math.min(source.width,Math.round((e.clientX-b.left)*source.width/b.width))),
            Math.max(0,Math.min(source.height,Math.round((e.clientY-b.top)*source.height/b.height)))];
  }
  function rectangle(e){
    const [x,y]=point(e),[a,b]=start;
    return [Math.min(x,a),Math.min(y,b),Math.abs(a-x),Math.abs(b-y)];
  }
  source.onpointerdown=e=>{
    if(e.isPrimary&&!working){start=point(e);source.setPointerCapture(e.pointerId)}
  };
  source.onpointermove=e=>{if(start&&e.isPrimary)drawSource(rectangle(e))};
  source.onpointercancel=()=>{start=null;drawSource()};
  source.onpointerup=e=>{
    if(!start||!e.isPrimary)return;
    const [x,y,w,h]=rectangle(e),list=selection();
    if(w>=4&&h>=4)list.push([x,y,w,h]);
    else{
      const index=list.findLastIndex(([a,b,c,d])=>x>=a&&x<a+c&&y>=b&&y<b+d);
      if(index>=0)list.splice(index,1);
    }
    change();
  };
  shot.onchange=()=>drawSource();
  mode.onchange=()=>{if(images.length&&boxes.length)change()};
  function align(){
    error.textContent='';result.hidden=true;
    lock('Checking shared landmarks on this device…');
    worker.postMessage({action:'align',boxes,tilt:Number(mode.value)});
  }
  function render(){
    confirmReview.checked=false;add.disabled=download.disabled=true;
    placement=null;error.textContent='';
    lock(getReference?'Matching this group to existing coverage…':'Combining visible pixels…');
    worker.postMessage({action:'render',index:Number(group.value)});
  }
  group.onchange=render;
  function receive({data}){
    if(!dlg.open)return;
    if(data.error){fail(data.error);return}
    if(data.boxes){
      boxes=data.boxes;initial=structuredClone(boxes);
      shot.replaceChildren();images.forEach((_,i)=>option(shot,i,'Shot '+(i+1)));
      editor.hidden=false;drawSource();align();
    }else if(data.components){
      parts=data.components;group.replaceChildren();
      for(const [i,part] of parts.entries()){
        const ids=part.tiles.map(t=>t.index+1).sort((a,b)=>a-b);
        option(group,i,(ids.length===1?'Shot ':'Shots ')+ids.join(', '));
      }
      render();
    }else{
      const target=getReference?patch:preview;
      const part=parts[Number(group.value)];
      if(data.reason){
        result.hidden=false;summary.textContent=data.reason;metrics.textContent='';
        comparison.parentElement.hidden=viewport.hidden=review.hidden=true;
        add.disabled=download.disabled=true;
        lock();return;
      }
      target.width=data.w;target.height=data.h;
      target.getContext('2d').putImageData(new ImageData(data.data,data.w,data.h),0,0);
      comparison.parentElement.hidden=!getReference;viewport.hidden=review.hidden=false;
      summary.textContent=parts.length>1?
        (part.conflict?'Conflicting positions. ':'')+parts.length+' separate groups. Add a bridging shot with more shared ground or review each group separately.':
        part.tiles.length>1?'All shots connected. Check roads and building edges for seams.':'One screenshot. Review the masked areas.';
      metrics.textContent=part.links.map(l=>'Shots '+(l.a+1)+' ↔ '+(l.b+1)+' · '+l.zones+' matching areas · median offset error '+l.residual.toFixed(1)+' px').join('  /  ');
      if(getReference){
        placement=data.placement;
        comparison.value='highlight';compare('highlight');
        summary.textContent='Green marks new coverage. Compare the edges and landmarks before saving.'+
          (parts.length>1?' This batch has '+parts.length+' groups. Only the selected group will be added.':'');
        metrics.textContent=placement.zones+' matching areas · median offset error '+placement.residual.toFixed(1)+' px';
      }
      result.hidden=false;download.disabled=false;add.disabled=true;
      zoom.value=100;zoom.oninput();viewport.scrollTo(0,0);
      lock();status.textContent='Ready for review. Nothing uploaded.';
    }
  }
  files.onchange=async()=>{
    if(working||!files.files.length)return;
    clear();lock('Opening screenshots locally…');error.textContent='';
    try{
      const batch=Array.from(files.files);
      files.value='';
      if(batch.length>8)throw Error('Select up to eight screenshots.');
      const frames=[];
      let total=0;
      for(const file of batch){
        if(file.size>16*1024*1024||!files.accept.split(',').includes(file.type))
          throw Error('Choose PNG, JPEG or WebP screenshots up to 16 MiB each.');
        const im=new Image();images.push(im);im.src=URL.createObjectURL(file);
        await im.decode();
        if(!dlg.open)return;
        const w=im.naturalWidth,h=im.naturalHeight;
        total+=w*h;
        if(total>28000000||w*h>12000000)throw Error('Use a smaller batch. Limit each shot to 12 MP and the batch to 28 MP.');
        if(w<240||h<140||h>w*1.2)throw Error('Choose landscape game screenshots at least 240 × 140.');
        const canvas=el('canvas');canvas.width=w;canvas.height=h;
        const ctx=canvas.getContext('2d');ctx.drawImage(im,0,0);
        frames.push({w,h,data:ctx.getImageData(0,0,w,h).data});
        canvas.width=1;
      }
      let base;
      if(getReference){
        lock('Reading the existing layer…');
        reference=await getReference();
        if(!dlg.open)return;
        const {raster}=reference,w=raster.width,h=raster.height;
        base={w,h,data:raster.getContext('2d').getImageData(0,0,w,h).data};
      }
      worker=new Worker('map-stitch.js');
      worker.onerror=()=>fail('Stitching failed. Try fewer screenshots or crop manually.');
      worker.onmessage=receive;
      const buffers=frames.map(f=>f.data.buffer);
      if(base)buffers.push(base.data.buffer);
      worker.postMessage({action:'load',frames,base},buffers);
    }catch(e){clear();fail(e.message)}
  };
  zoom.type='range';zoom.min=100;zoom.max=500;zoom.step=25;
  zoom.oninput=()=>{preview.style.width=zoom.value+'%'};
  const encode=(type,target=preview)=>new Promise((resolve,reject)=>target.toBlob(b=>b?resolve(b):reject(Error('Unable to export this image.')),type,0.96));
  const download=button('Download PNG',async()=>{
    try{
      if(getReference)compare('combined');
      const png=encode('image/png');
      if(getReference)compare(comparison.value);
      const a=el('a');a.href=URL.createObjectURL(await png);
      a.download='map-group-'+(Number(group.value)+1)+'.png';a.click();
      setTimeout(()=>URL.revokeObjectURL(a.href),30000);
    }catch(e){fail(e.message)}
  });
  const add=button(getReference?'Extend draft':'Add group to draft',async()=>{
    if(!confirmReview.checked||working||(getReference&&!placement))return;
    saving=true;lock('Saving this group…');error.textContent='';
    try{
      const blob=await encode('image/webp',getReference?patch:preview);
      if(blob.size>16*1024*1024)throw Error('Use a smaller group for the draft.');
      if(getReference){
        const {x,y,density}=reference;
        await upload(blob,{x:x+placement.x/density,y:y+placement.y/density,width:patch.width*placement.s/density});
        dlg.close();return;
      }
      await upload(blob);
      lock();status.textContent='Saved to the draft. Review placement on the map before publishing.';
      confirmReview.checked=false;
      // The shared button helper re-enables the button after the action.
      setTimeout(()=>{add.disabled=!confirmReview.checked},0);
    }catch(e){fail(e.message)}
    finally{saving=false}
  },'primary');
  confirmReview.type='checkbox';
  confirmReview.onchange=()=>{add.disabled=!confirmReview.checked};
  review.append(confirmReview,'I checked the seams, labels and private details.');
  viewport.append(preview);
  inputBar.append(row(labeled('Screenshots',files),labeled('Perspective',mode)));
  const masks=el('details');
  masks.append(el('summary','Review and edit masks'),note('Gold outlines mark excluded pixels. Click a mask to restore an area or drag a rectangle to hide more. Rebuild after changes.'),
    row(labeled('Original',shot),button('Clear masks on shot',()=>{boxes[Number(shot.value)]=[];change()}),
      button('Reset masks on shot',()=>{boxes[Number(shot.value)]=structuredClone(initial[Number(shot.value)]);change()})),source);
  editor.append(masks,button('Rebuild preview',align));
  result.append(summary,row(labeled('Group',group),labeled('Comparison',comparison),labeled('Zoom',zoom)),metrics,viewport,
    note('The checkerboard marks missing coverage. Nothing is painted into gaps. Angled roofs and trees can shift relative to the ground.'),
    review,row(add,download));
  editor.hidden=result.hidden=true;
  dlg.append(row(el('h2',(getReference?'Extend layer · ':'Auto-stitch · ')+layerName),close),
    note((getReference?'Choose 1–8 new shots overlapping this layer. Only new coverage is saved, behind existing tiles. ':'Choose 1–8 shots with about half the ground in common. ')+
      'Keep zoom, angle and lighting consistent. Review the suggested masks for chat, portraits and labels. Originals stay on this device. Adding a group also saves pending map edits.'),
    inputBar,status,error,editor,result);
  document.body.append(dlg);dlg.showModal();
}

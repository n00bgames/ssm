'use strict';

async function mapStudio({layer,limit,upload,tile}={}){
  const dlg=el('dialog',undefined,'mapImport mapStudio'),form=el('fieldset'),status=el('p'),error=el('p','','bad');
  const file=el('input'),source=el('select'),mode=el('select'),summary=el('small'),preview=el('canvas');
  const strength=el('input'),percent=el('strong'),before=el('input'),actions=el('div',undefined,'row');
  const close=button('Close',()=>dlg.close());
  const header=el('h2',tile?'Daylight · '+layer:'Optimize SAM & daylight');
  dlg.setAttribute('aria-label',header.textContent);
  let project,model,image,stem,frame,grid,box,selection,locked=false;
  const ctx=preview.getContext('2d',{willReadFrequently:true});
  status.role='status';error.role='alert';
  file.type='file';file.accept='.sam,image/png,image/jpeg,image/webp';
  option(mode,'exact','Keep original pixels');
  option(mode,'sweep','Trim overlapping sweeps');
  option(mode,'original','Keep every frame');
  strength.type='range';strength.min=0;strength.max=100;strength.step=1;
  strength.value=tile?80:0;before.type='checkbox';
  const compare=el('label',undefined,'mapToggle');compare.append(before,'Before');
  const filters=row(labeled('SAM view',source),labeled('Frame handling',mode));
  const controls=row(labeled('Daylight strength',strength),percent,compare);
  const caution=note('Sweep trimming keeps coverage, the first and last frame, and frames with OCR labels. Later views may replace earlier lighting or objects in overlaps.');
  const noteLine=note('Daylight lifts dim terrain and reduces color casts. Check shadows and scan colors. PNG and draft images use this setting. SAM copies keep original colors, layers and labels.');
  const panel=el('div');
  const size=(w,h,edge,pixels)=>{
    const r=Math.min(1,edge/Math.max(w,h),Math.sqrt(pixels/(w*h)));
    return [Math.max(1,Math.floor(w*r)),Math.max(1,Math.floor(h*r))];
  };
  function check(){if(!dlg.open)throw new DOMException('Stopped','AbortError')}
  function tick(i,n){check();status.textContent='Reading frame '+i+' of '+n+'…'}
  function save(blob,ext){
    check();
    const a=el('a');a.href=URL.createObjectURL(blob);a.download=stem+ext;a.click();
    setTimeout(()=>URL.revokeObjectURL(a.href),60000);
  }
  async function run(fn){
    if(locked)return;
    locked=true;form.disabled=true;status.textContent=error.textContent='';
    try{await fn()}catch(e){
      status.textContent='';error.textContent=e.name==='AbortError'?'':e.message||'Could not process this map.';
    }finally{form.disabled=false;locked=false}
  }
  async function draw(canvas,dims){
    const [w,h]=dims;
    canvas.width=w;canvas.height=h;
    const out=canvas.getContext('2d');out.imageSmoothingQuality='high';
    if(image){out.drawImage(image,0,0,w,h);return}
    const total=selection.reduce((n,l)=>n+l.Tiles.length,0);
    let index=0;
    const sx=w/box.w,sy=h/box.h;
    for(const l of selection){
      // Apply layer opacity once. The first frame wins within each SAM layer.
      const alpha=source.value==='all'?l.Opacity:1;
      const buffer=alpha===1?canvas:el('canvas');
      if(buffer!==canvas){buffer.width=w;buffer.height=h}
      const dest=buffer.getContext('2d');dest.imageSmoothingQuality='high';
      for(const t of [...l.Tiles].reverse()){
        tick(++index,total);
        const bitmap=await createImageBitmap(await project.frame(t));
        try{
          check();
          const x=(t.X-box.x)*sx,y=(t.Y-box.y)*sy;
          dest.drawImage(bitmap,Math.floor(x),Math.floor(y),Math.ceil(x+t.W*sx)-Math.floor(x),Math.ceil(y+t.H*sy)-Math.floor(y));
        }finally{bitmap.close()}
      }
      if(buffer!==canvas){
        out.globalAlpha=alpha;out.drawImage(buffer,0,0);out.globalAlpha=1;buffer.width=1;
      }
    }
  }
  function paint(){
    if(!frame)return;
    percent.textContent=before.checked?'Before':strength.value+'%';
    png.disabled=before.checked;
    send.disabled=before.checked||!!tile&&!+strength.value;
    const pixels=new ImageData(frame.data.slice(),frame.width,frame.height);
    if(!before.checked)mapLight.apply(pixels,0,frame.height,grid,+strength.value/100);
    ctx.putImageData(pixels,0,0);
  }
  strength.oninput=()=>{before.checked=false;paint()};before.onchange=paint;
  const pngSize=()=>size(box.w,box.h,16384,100000000);
  const draftSize=()=>size(box.w,box.h,5120,24000000);
  async function render(draft){
    const canvas=el('canvas');
    try{
      await draw(canvas,draft?draftSize():pngSize());
      check();
      status.textContent='Rendering image…';
      const out=canvas.getContext('2d');
      if(+strength.value)for(let y=0;y<canvas.height;y+=256){
        const strip=out.getImageData(0,y,canvas.width,Math.min(256,canvas.height-y));
        mapLight.apply(strip,y,canvas.height,grid,+strength.value/100);
        out.putImageData(strip,0,y);
        await new Promise(r=>setTimeout(r,0));check();
      }
      const blob=await new Promise(r=>canvas.toBlob(r,draft?'image/webp':'image/png',.96));
      check();
      if(!blob)throw Error('Could not encode this image. Try a smaller map or a single layer.');
      return blob;
    }finally{canvas.width=1}
  }
  const png=button('Download PNG',()=>run(async()=>{
    const blob=await render(false);
    save(blob,+strength.value?'-daylight.png':'-map.png');
    status.textContent='PNG ready · '+mib(blob.size);
  }));
  const archive=button('Download SAM copy',()=>run(async()=>{
    const blob=await samSweep.archive(project,model,tick);
    save(blob,'-optimized.sam');status.textContent='SAM copy ready · '+mib(blob.size)+' · Original colors';
  }));
  const send=button(tile?'Replace tile in draft':'Add to draft',()=>run(async()=>{
    const blob=await render(true);checkMapFile(blob,limit);
    close.disabled=true;status.textContent='Saving to draft…';
    try{await upload(blob);dlg.close()}finally{close.disabled=false}
  }),'primary');
  function mib(n){return (n/1048576).toFixed(1)+' MiB'}
  async function refresh(){
    panel.hidden=true;frame=null;before.checked=false;
    filters.hidden=!project;caution.hidden=!project||mode.value!=='sweep';archive.hidden=!project;
    let text='';
    if(project){
      model=samSweep.compact(project.model,mode.value);
      const all=model.Layers.flatMap(l=>l.Tiles),n=project.model.Layers.reduce((a,l)=>a+l.Tiles.length,0);
      const kept=all.reduce((a,t)=>a+project.length(t),0);
      text='Project · '+all.length+' of '+n+' frames kept · '+mib(project.bytes-kept)+' removed · ';
      if(all.length===n&&mode.value==='sweep')text+='No redundant frames. Download PNG to flatten overlaps. ';
      selection=source.value==='all'?model.Layers.filter(l=>l.Visible&&l.Opacity>0):[model.Layers[+source.value]];
      const ts=selection.flatMap(l=>l.Tiles);
      const x=Math.min(...ts.map(t=>t.X)),y=Math.min(...ts.map(t=>t.Y));
      box={x,y,w:Math.max(...ts.map(t=>t.X+t.W))-x,h:Math.max(...ts.map(t=>t.Y+t.H))-y};
    }else box={w:image.width,h:image.height};
    summary.textContent=text+'Source '+box.w+' × '+box.h+' · PNG '+pngSize().join(' × ')+(upload?' · Draft '+draftSize().join(' × '):'');
    await draw(preview,size(box.w,box.h,1280,1200000));check();
    frame=ctx.getImageData(0,0,preview.width,preview.height);
    grid=mapLight.profile(frame);paint();panel.hidden=false;status.textContent='';
  }
  async function open(f){
    panel.hidden=filters.hidden=caution.hidden=true;
    image?.close();image=project=frame=null;
    stem=f.name.replace(/\.[^.]+$/,'').slice(0,140);
    strength.value=tile?80:0;
    status.textContent='Opening on this device…';
    if(/\.sam$/i.test(f.name)){
      project=await samSweep.read(f);check();source.replaceChildren();
      const layers=project.model.Layers;
      if(layers.some(l=>l.Visible&&l.Opacity>0&&l.Tiles.length))option(source,'all','Visible layers');
      layers.forEach((l,i)=>{if(l.Tiles.length)option(source,String(i),l.Name+' · '+l.Tiles.length+' frames')});
      mode.value='exact';
    }else{
      if(!['image/png','image/jpeg','image/webp'].includes(f.type)||f.size>256*1048576)throw Error('Choose a .sam project or a PNG, JPEG or WebP up to 256 MiB.');
      image=await createImageBitmap(f);
      if(!dlg.open||image.width*image.height>100000000){image.close();throw Error('Use an image up to 100 megapixels.')}
    }
    await refresh();
  }
  file.onchange=()=>{const f=file.files[0];file.value='';if(f)run(()=>open(f))};
  source.onchange=mode.onchange=()=>run(refresh);
  actions.append(png,archive);
  panel.append(preview,summary,controls,noteLine);
  if(upload){
    actions.append(send);
    panel.append(note((tile?'Replaces only the selected tile in ':'Adds a compressed image to ')+layer+'. This saves pending draft edits. Review private details before publishing.'));
  }
  panel.append(actions);
  if(!tile)form.append(note('Local processing · Choose a SAM project with up to 1 GiB of frames, or a finished map image. Only a draft image you explicitly add goes to SSM.'),labeled('Project or image',file));
  else noteLine.textContent='Daylight lifts dim terrain and reduces color casts. Check shadows and scan colors before replacing the draft tile. Download at 0% to keep a copy of the original.';
  panel.hidden=filters.hidden=caution.hidden=true;
  form.append(filters,caution,panel);dlg.append(row(header,close),form,status,error);
  dlg.oncancel=e=>{if(close.disabled)e.preventDefault()};
  dlg.onclose=()=>{image?.close();preview.width=1;dlg.remove()};
  document.body.append(dlg);dlg.showModal();
  if(tile)await run(async()=>{
    const r=await fetch(tile.url);
    if(!r.ok)throw Error('Could not open the selected tile.');
    await open(new File([await r.blob()],'tile-'+tile.id+'.webp',{type:'image/webp'}));
  });
}

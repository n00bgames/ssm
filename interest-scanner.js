'use strict';

const interestScanner=(()=>{
  const key=s=>s.trim().replace(/\s+/g,' ').toLowerCase();
  function draft(group={}){
    return {
      skills:group.skills||[],
      perks:Object.entries(group.perks||{}).map(([name,effect])=>({name,effect,
        description:group.descriptions?.[name]||''})),
      activities:(group.contributors||[]).map(name=>({name,count:group.variants?.[name]||1}))
    };
  }
  function merge(data,scan){
    // One screen can show several stations. Repeated captures are never additive.
    const counts=new Map();
    for(const name of scan.activities){
      const id=key(name);
      const count=(counts.get(id)||0)+1;
      counts.set(id,count);
      const old=data.activities.find(a=>key(a.name)===id);
      if(!old)data.activities.push({name,count});
      else if(count>old.count)old.count=count;
    }
    for(const p of scan.perks){
      const old=data.perks.find(e=>key(e.name)===key(p.name));
      if(!old){data.perks.push({...p});continue}
      for(const field of ['effect','description']){
        if(!old[field])old[field]=p[field];
        else if(p[field]&&key(p[field])!==key(old[field]))old['alternative'+field]=p[field];
      }
    }
  }
  function sources(c){
    const index=new Map();
    function add(name,route){
      const id=key(name);
      if(!index.has(id))index.set(id,{name,routes:new Set()});
      index.get(id).routes.add(route);
    }
    for(const r of c.recipes){
      for(const [id] of r.outputs)add('Produce '+c.items.get(id).name,r);
    }
    for(const s of c.skills.values())for(const name of s.activities||[])add(name,name);
    for(const names of c.interestActivities.values())for(const name of names)add(name,name);
    return index;
  }
  function difference(a,b){
    if(!a||!b)return Infinity;
    let n=0;
    for(let i=0;i<a.length;i+=4)n+=Math.abs(a[i]-b[i])+Math.abs(a[i+1]-b[i+1])+Math.abs(a[i+2]-b[i+2]);
    return n/(a.length*.75);
  }

  // Keep the selected stream local. Only a stable, explicitly marked rectangle
  // is encoded. No audio, video file, system hooks or game client integration.
  function recorder(box,enqueue,report,changed){
    const video=el('video'),preview=el('div',undefined,'capturePreview'),mark=el('div');
    const crop=el('canvas'),thumb=el('canvas'),hint=el('p');
    const small=thumb.getContext('2d',{willReadFrequently:true});
    thumb.width=128;thumb.height=96;
    video.muted=true;video.playsInline=true;
    let stream,region,start,timer,last,previous,writing=false,captured=0,epoch=0;
    const share=button('Choose window',async()=>{
      const id=++epoch;
      try{
        const selected=await navigator.mediaDevices.getDisplayMedia({video:true,audio:false});
        if(id!==epoch){selected.getTracks().forEach(t=>t.stop());return}
        stream=selected;
        stream.getVideoTracks()[0].onended=stop;
        video.srcObject=stream;
        await video.play();
        if(id!==epoch)return;
        share.hidden=true;end.hidden=preview.hidden=record.hidden=false;
        hint.textContent='Drag a box around only the game panel. Check the outline before recording.';
        changed();
      }catch(e){
        if(id===epoch){stop();report('Window capture stopped or unavailable. You can paste screenshots instead.')}
      }
    });
    const record=button('Record selection',()=>{
      if(!region||timer)return;
      captured=0;last=previous=null;
      timer=setInterval(tick,320);
      record.hidden=true;
      hint.textContent='Recording the selected area. Hold each page still for about two seconds.';
      changed();
    },'primary');
    const end=button('Stop sharing',stop,'bad');
    function stop(){
      epoch++;
      clearInterval(timer);timer=null;
      if(stream)for(const track of stream.getTracks()){track.onended=null;track.stop()}
      stream=null;video.srcObject=null;region=start=null;
      preview.hidden=mark.hidden=record.hidden=end.hidden=record.disabled=true;
      share.hidden=false;
      hint.textContent=captured?'Stopped after '+captured+' captures.':'';
      changed();
    }
    function point(e){
      const b=video.getBoundingClientRect();
      return [Math.min(1,Math.max(0,(e.clientX-b.left)/b.width)),Math.min(1,Math.max(0,(e.clientY-b.top)/b.height))];
    }
    preview.onpointerdown=e=>{
      if(timer)return;
      preview.setPointerCapture(e.pointerId);start=point(e);
      region=null;record.disabled=mark.hidden=true;
    };
    preview.onpointermove=e=>{
      if(!start)return;
      const [x,y]=point(e),left=Math.min(x,start[0]),top=Math.min(y,start[1]);
      const w=Math.abs(x-start[0]),h=Math.abs(y-start[1]);
      mark.hidden=false;
      Object.assign(mark.style,{left:left*100+'%',top:top*100+'%',width:w*100+'%',height:h*100+'%'});
      const width=Math.round(w*video.videoWidth),height=Math.round(h*video.videoHeight);
      record.disabled=width<100||height<40||width*height>3000000;
      region=record.disabled?null:[Math.round(left*video.videoWidth),Math.round(top*video.videoHeight),width,height,
        video.videoWidth,video.videoHeight];
      hint.textContent=width+' × '+height+(region?' · Only this crop will go to SSM for OCR.':' · Select a panel from 100 × 40 up to 3 MP.');
    };
    preview.onpointerup=e=>{preview.onpointermove(e);start=null};
    preview.onpointercancel=()=>{start=null;region=null;record.disabled=mark.hidden=true};
    async function tick(){
      if(!region||writing||video.readyState<2)return;
      const id=epoch,[x,y,w,h,vw,vh]=region;
      if(vw!==video.videoWidth||vh!==video.videoHeight){stop();report('Window resized. Select the panel again.');return}
      writing=true;
      try{
        small.drawImage(video,x,y,w,h,0,0,thumb.width,thumb.height);
        const sample=small.getImageData(0,0,thumb.width,thumb.height).data;
        const steady=difference(sample,previous)<1.25;
        previous=sample;
        if(!steady||difference(sample,last)<2)return;
        crop.width=w;crop.height=h;crop.getContext('2d').drawImage(video,x,y,w,h,0,0,w,h);
        const blob=await new Promise(resolve=>crop.toBlob(resolve,'image/png'));
        if(epoch!==id)return;
        if(!blob||!enqueue(blob)){stop();return}
        last=sample;captured++;
        hint.textContent='Recording · '+captured+' distinct panels. Pause on each page before moving on.';
        if(captured>=100){stop();report('100 panels captured. Review before recording again.')}
      }catch{stop();report('Capture failed. Paste the panel instead.')}
      finally{writing=false}
    }
    preview.append(video,mark);
    preview.hidden=mark.hidden=end.hidden=record.hidden=record.disabled=true;
    if(navigator.mediaDevices?.getDisplayMedia)box.append(row(share,record,end),hint,preview);
    else box.append(note('Window recording is unavailable here. Paste screenshots or choose files.'));
    return {stop,active:()=>Boolean(stream)};
  }

  function open(c){
    if(!host||demoMode||!c)return;
    const dlg=el('dialog',undefined,'interestScan'),intro=el('div'),work=el('div');
    const controller=new AbortController(),signal=controller.signal;
    const pick=el('input'),names=el('datalist'),mode=el('select'),files=imageInput(),capture=el('div');
    const stats=el('strong'),status=el('small'),failures=el('div'),review=el('div'),title=el('h3');
    const choices=el('datalist'),catalog=sources(c);
    const queue=[];
    let data,name,busy=false,publishing=false,pending=0,processed=0,dirty=false,device;
    const report=msg=>failures.append(el('p',msg,'bad'));
    const close=button('Close',()=>{
      if(!publishing&&(!dirty||confirm('Discard the unpublished interest draft?')))dlg.close();
    });
    const save=button('Publish to planner',publish,'primary');
    function update(){
      save.disabled=publishing||busy||!data||Boolean(device?.active());
      status.textContent=processed+' processed · '+(queue.length+Number(busy))+' pending';
      if(data)stats.textContent=data.perks.length+' perks · '+data.activities.length+' activities';
    }
    function enqueue(blob){
      if(!data||publishing||signal.aborted)return false;
      if(blob.size>8*1024*1024){report('Choose an image up to 8 MiB.');return false}
      if(queue.length>=50||pending+blob.size>64*1024*1024){report('Scan queue full. Wait for it to drain before continuing.');return false}
      queue.push({blob,type:mode.value});pending+=blob.size;
      dirty=true;
      if(!busy)drain();
      update();return true;
    }
    async function drain(){
      busy=true;update();
      while(queue.length&&!signal.aborted){
        const {blob,type}=queue.shift();
        try{
          const result=await api('/api/admin/interests/scan?mode='+type,{method:'POST',body:blob,signal});
          if(signal.aborted)return;
          if(!result.perks.length&&!result.activities.length)report('Panel '+(processed+1)+' had no readable entries. Try a tighter crop or choose a panel type.');
          else merge(data,result);
        }catch(e){if(!signal.aborted)report('Panel '+(processed+1)+' · '+e.message)}
        pending-=blob.size;processed++;
        if(!queue.length||processed%5===0)render();
        update();
      }
      busy=false;update();
    }
    function input(obj,field,label,max=256){
      const control=el(field==='description'?'textarea':'input');
      control.setAttribute('aria-label',label);control.maxLength=max;
      control.value=obj[field]??'';
      control.oninput=()=>{obj[field]=control.value;dirty=true};
      return control;
    }
    function render(){
      const perks=el('div'),activities=el('div');
      function remove(list,item){
        return button('Remove',()=>{list.splice(list.indexOf(item),1);dirty=true;render()});
      }
      for(const item of data.perks){
        const box=el('div',undefined,'scanPerk');
        box.append(row(labeled('Perk',input(item,'name','Perk')),labeled('Effect',input(item,'effect','Effect')),
          remove(data.perks,item)),labeled('Description',input(item,'description','Description',1000)));
        for(const field of ['effect','description']){
          const alt='alternative'+field;
          if(item[alt])box.append(row(note('Different scanned '+field+' · '+item[alt]),
            button('Use scanned text',()=>{item[field]=item[alt];delete item[alt];render()}),
            button('Keep existing',()=>{delete item[alt];render()})));
        }
        perks.append(box);
      }
      for(const item of data.activities){
        const label=input(item,'name','Activity'),count=input(item,'count','Routes'),hint=el('small');
        const accept=button('Use catalog count',()=>{
          const hit=catalog.get(key(item.name));
          if(!hit)return;
          item.name=label.value=hit.name;
          item.count=hit.routes.size;count.value=item.count;dirty=true;match();
        });
        label.setAttribute('list',choices.id);
        count.type='number';count.min=1;count.max=50;
        function match(){
          const hit=catalog.get(key(item.name));
          const exact=hit&&hit.name===item.name&&hit.routes.size===Number(item.count);
          hint.textContent=exact?'Matched':hit?'':'No catalog match';
          hint.className=exact?'':'pending';
          if(hit&&!exact){
            accept.textContent=hit.routes.size===Number(item.count)?'Use catalog spelling':'Use '+hit.routes.size+' catalog routes';
            hint.append(accept);
          }
        }
        label.addEventListener('input',match);count.addEventListener('input',match);
        match();
        const line=row(label,count,hint,remove(data.activities,item));
        line.classList.add('activityEdit');activities.append(line);
      }
      function add(list,record,area){
        list.push(record);dirty=true;render();
        review.querySelectorAll(area+' input')[0]?.focus();
      }
      perks.className='scannedPerks';activities.className='scannedActivities';
      review.replaceChildren(row(el('h3','Perks'),button('+ Perk',()=>add(data.perks,{name:'',effect:'',description:''},'.scannedPerks>div:last-child'))),
        perks,row(el('h3','Contributing activities'),button('+ Activity',()=>add(data.activities,{name:'',count:1},'.scannedActivities>div:last-child'))),
        note('Repeats across panels are merged. Check route counts against distinct workstations. Unmatched labels remain visible as notes.'),
        activities);
      update();
    }
    async function publish(){
      if(!data||busy||device.active()||publishing)return;
      if(data.perks.some(item=>item.alternativeeffect||item.alternativedescription)){
        report('Resolve the different perk readings before publishing.');failures.scrollIntoView();return;
      }
      const check=data.activities.filter(a=>{
        const hit=catalog.get(key(a.name));
        return hit?.routes.size!==Number(a.count)||hit?.name!==a.name;
      }).length;
      if(!confirm('Publish '+name+' to all signed-in users?\n'+stats.textContent+
        '\n'+check+' unmatched labels or route counts to review. This replaces the previous list, including removals.'))return;
      publishing=true;update();work.inert=true;
      try{
        const result=await post('/api/admin/interests',{name,revision:c.interestRevisions.get(name)||0,
          skills:data.skills,perks:data.perks,activities:data.activities.map(a=>({...a,count:Number(a.count)}))});
        c.interests.set(name,result.group);c.interestRevisions.set(name,result.revision);
        dirty=false;dlg.close();
        const page=$('seedlings');
        const saved=note('Published '+name+' · '+stats.textContent+'. Open the Seedling planner to use it.');
        saved.role='status';page.prepend(saved);
      }catch(e){report(e.message);failures.scrollIntoView({block:'nearest'})}
      finally{publishing=false;work.inert=false;update()}
    }
    names.id='knownInterests';choices.id='knownContributors';
    for(const n of new Set([...c.interestActivities.keys(),...c.interests.keys()]))option(names,n,n);
    for(const hit of catalog.values())option(choices,hit.name,hit.name);
    pick.setAttribute('list',names.id);pick.placeholder='Choose or type an interest';pick.maxLength=60;
    const begin=button('Open draft',()=>{
      if(!pick.value.trim()){pick.focus();return}
      name=[...c.interests.keys(),...c.interestActivities.keys()].find(n=>key(n)===key(pick.value))||pick.value.trim();
      data=draft(c.interests.get(name));
      intro.hidden=true;work.hidden=false;
      title.textContent=name+' · Host draft';
      render();
    },'primary');
    pick.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();begin.click()}};
    intro.append(note('Start a new interest or open its existing perks and activities. Changes stay in this draft until you publish.'),
      row(labeled('Interest',pick),begin),names);
    files.multiple=true;
    for(const [value,label] of [['auto','Auto detect'],['detail','Perk details'],['grid','Associated perks'],['activities','Contributing activities']])option(mode,value,label);
    const [paste,message]=pasteControl(files,dlg,true);
    files.onchange=()=>{for(const file of files.files)if(!enqueue(file))break;files.value=''};
    status.role='status';failures.role='alert';
    device=recorder(capture,enqueue,report,update);
    work.hidden=true;
    work.append(title,importGuide('Paste, choose files or record a panel',
      'Capture the perk grid, open each perk with its Effects section, then scroll through Contributing Activities. Share the game window, drag around one panel and choose Record selection. Hold each view still for two seconds. Stop and reselect if the panel moves.',
      'Only selected images go to this SSM host for temporary OCR. No audio or video file is saved. PNG, JPEG or WebP · 8 MiB and 3 MP each. Check text, counts and removals before publishing.'),
      row(labeled('Panel type',mode),labeled('Screenshots',files),paste),message,capture,failures,review,choices);
    const bar=row(stats,status,close,save);bar.classList.add('saveBar');
    dlg.setAttribute('aria-label','Interest scanner');
    dlg.append(el('h2','Interest scanner'),intro,work,bar);
    document.body.append(dlg);
    dlg.oncancel=e=>{e.preventDefault();close.click()};
    function dispose(){
      controller.abort();device.stop();queue.length=0;dlg.remove();
    }
    dlg.onclose=dispose;
    window.addEventListener('pagehide',dispose,{signal});
    window.addEventListener('hashchange',dispose,{signal});
    dlg.showModal();pick.focus();update();
  }
  return {open,merge,draft,sources,difference};
})();
if(typeof module!=='undefined')module.exports=interestScanner;

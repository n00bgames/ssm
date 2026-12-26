'use strict';

// All coordinates are in source pixels unless noted. A shared, one-parameter
// ground projection followed by translation cannot locally warp a building.
function projection(w,h,tilt){
  const k=tilt/w;
  const factor=y=>1/(1+k*(y-h/2));
  const top=-h/2*factor(0),bottom=h/2*factor(h);
  return {top,bottom,half:w/2*factor(0),k};
}

function maskPixels(frame){
  const {w,h,boxes}=frame,mask=new Uint8Array(w*h);
  for(const [x,y,width,height] of boxes){
    const left=Math.max(0,x),right=Math.min(x+width,w);
    for(let j=Math.max(y,0);j<Math.min(y+height,h);j++)mask.fill(1,j*w+left,j*w+right);
  }
  for(let p=0;p<mask.length;p++)if(frame.data[p*4+3]===0)mask[p]=1;
  return mask;
}

// Sample texture on the ground plane. Masked areas never vote for alignment.
function features(frame,tilt,res=1050,limit=480){
  const {w,h,data,mask}=frame,{k,top,bottom,half}=projection(w,h,tilt);
  const step=Math.max(1,w/res,h/res),W=Math.ceil(2*half/step),H=Math.ceil((bottom-top)/step);
  const gray=new Int16Array(W*H).fill(-1);
  for(let j=0;j<H;j++){
    const v=top+j*step,s=1/(1-k*v),y=Math.round(h/2+v*s);
    if(y<0||y>=h)continue;
    for(let i=0;i<W;i++){
      const x=Math.round(w/2+(i*step-half)*s),p=y*w+x;
      if(x<0||x>=w||mask[p])continue;
      gray[j*W+i]=(data[p*4]+data[p*4+1]*2+data[p*4+2])>>2;
    }
  }
  // Minimum eigenvalue of the local gradient matrix suppresses long edges.
  const candidates=[];
  for(let j=12;j<H-12;j+=2)for(let i=12;i<W-12;i+=2){
    const p=j*W+i;
    let a=0,b=0,c=0;
    for(let dy=-2;dy<=2;dy+=2)for(let dx=-2;dx<=2;dx+=2){
      const t=p+W*dy+dx,u=gray[t+1]-gray[t-1],v=gray[t+W]-gray[t-W];
      a+=u*u;b+=v*v;c+=u*v;
    }
    const score=a+b-Math.sqrt((a-b)**2+4*c*c);
    if(score>550)candidates.push({i,j,score});
  }
  candidates.sort((a,b)=>b.score-a.score);
  const used=new Uint8Array(gray.length),points=[];
  next:for(const {i,j} of candidates){
    if(used[j*W+i])continue;
    const patch=new Float32Array(64);
    let sum=0,sum2=0,n=0;
    for(let y=-11;y<=10;y+=3)for(let x=-11;x<=10;x+=3){
      const p=(j+y)*W+i+x;
      let value=0;
      for(let t=p-W;t<=p+W;t+=W){
        if(gray[t-1]<0||gray[t]<0||gray[t+1]<0)continue next;
        value+=gray[t-1]+gray[t]+gray[t+1];
      }
      patch[n++]=value;sum+=value;sum2+=value*value;
    }
    const norm=Math.sqrt(sum2-sum*sum/64);
    if(norm<300)continue;
    for(let t=0;t<64;t++)patch[t]=(patch[t]-sum/64)/norm;
    for(let y=j-7;y<=j+7;y++)used.fill(1,y*W+i-7,y*W+i+8);
    points.push({x:i*step-half,y:top+j*step,patch});
    if(points.length===limit)break;
  }
  return points;
}

function matches(A,B){
  const pairs=[],reverse=new Float32Array(B.length),index=new Int32Array(B.length);
  for(let i=0;i<A.length;i++){
    const a=A[i].patch;
    let best=0,next=0,target=-1;
    for(let j=0;j<B.length;j++){
      const b=B[j].patch;
      let dot=0;
      for(let t=0;t<64;t+=4)dot+=a[t]*b[t]+a[t+1]*b[t+1]+a[t+2]*b[t+2]+a[t+3]*b[t+3];
      if(dot>reverse[j]){reverse[j]=dot;index[j]=i}
      if(dot>best){next=best;best=dot;target=j}
      else if(dot>next)next=dot;
    }
    if(best>0.61&&1-best<0.95*(1-next))pairs.push({i,target,best});
  }
  return pairs.filter(p=>index[p.target]===p.i).map(({i,target,best})=>({
    x:A[i].x-B[target].x,y:A[i].y-B[target].y,u:A[i].x,v:A[i].y,score:best
  }));
}

function median(values){
  values.sort((a,b)=>a-b);
  return values[values.length>>1];
}

function consensus(pairs,tolerance){
  const near=(a,b,r)=>Math.hypot(a.x-b.x,a.y-b.y)<r;
  let best=[],second=0,anchor;
  for(const p of pairs){
    const group=pairs.filter(q=>near(p,q,tolerance));
    if(group.length>best.length){best=group;anchor=p}
  }
  if(!best.length)return null;
  const x=median(best.map(p=>p.x)),y=median(best.map(p=>p.y));
  best=pairs.filter(p=>near(p,{x,y},tolerance));
  const others=pairs.filter(p=>!near(p,anchor,tolerance*2));
  for(const p of others)second=Math.max(second,others.filter(q=>near(p,q,tolerance)).length);
  const span=key=>Math.max(...best.map(p=>p[key]))-Math.min(...best.map(p=>p[key]));
  const residual=median(best.map(p=>Math.hypot(p.x-x,p.y-y)));
  const zones=new Set(best.map(p=>[Math.floor(p.u/(8*tolerance)),Math.floor(p.v/(8*tolerance))].join(','))).size;
  return {x,y,zones,n:best.length,second,span:Math.hypot(span('u'),span('v')),residual};
}

// Detect the game's bottom HUD and solid nameplates. Keep these as editable
// rectangles so a Host can inspect both missed UI and false positives.
function detectUI({w,h,data}){
  const unit=w/2350;
  const boxes=[];
  function box(x,y,width,height){
    const left=Math.max(0,Math.floor(x)),top=Math.max(0,Math.floor(y));
    const right=Math.min(w,Math.ceil(x+width)),bottom=Math.min(h,Math.ceil(y+height));
    if(right>left&&bottom>top)boxes.push([left,top,right-left,bottom-top]);
  }
  box(0,h-Math.min(h*.27,255*unit),w*.176,h);
  box(w*.68,h-Math.min(h*.15,148*unit),w,h);
  // Also omit the selected character indicator near the bottom edge.
  box(w*.245,h-Math.min(h*.07,68*unit),w*.075,h);
  const type=new Uint8Array(w*h);
  for(let p=0;p<type.length;p++){
    const r=data[4*p],g=data[4*p+1],b=data[4*p+2];
    if((r>200&&r-g>110&&r-b>110)||(b>210&&b-g>72&&b-r>40))type[p]=1;
    else if((r>160&&r-g>48&&r-b>32)||(r>92&&r-g>25&&b-g>4&&r>b+5))type[p]=3;
    else if(r>=32&&r<=76&&Math.max(r,g,b)-Math.min(r,g,b)<12)type[p]=2;
  }
  const queue=new Int32Array(w*h);
  for(let p=0;p<type.length;p++){
    const kind=type[p];
    if(!kind)continue;
    let left=w,right=0,top=h,bottom=0,tail=1;
    queue[0]=p;type[p]=0;
    for(let i=0;i<tail;i++){
      const k=queue[i],x=k%w,y=(k/w)|0;
      left=Math.min(left,x);right=Math.max(right,x);top=Math.min(top,y);bottom=Math.max(bottom,y);
      for(const j of [k-1,k+1,k-w,k+w]){
        if(type[j]===kind&&Math.abs(j%w-x)<=1){queue[tail++]=j;type[j]=0}
      }
    }
    const width=right-left+1,height=bottom-top+1;
    if(width<55*unit||height<16*unit||height>120*unit||width<1.6*height||tail<width*height*.27)continue;
    let white=0;
    for(let y=top;y<=bottom;y++)for(let x=left;x<=right;x++){
      const j=(y*w+x)*4;
      if(data[j]>210&&data[j+1]>210&&data[j+2]>210)white++;
    }
    if(kind===2&&white<width*height*.012)continue;
    if(kind===3&&white===0&&tail<width*height*.62)continue;
    box(left-6*unit,top-5*unit,width+12*unit,height+16*unit);
    if(kind===2){
      // Portraits sit over a dark nameplate; a building plate ends in a pointer.
      const center=(left+right)>>1;
      let bright=0;
      for(let y=Math.max(0,top-Math.round(74*unit));y<top;y++)
        for(let x=center-Math.round(33*unit);x<center+Math.round(33*unit);x++){
          const j=(y*w+x)*4;
          if(data[j]>201&&data[j+1]>196&&data[j+2]>187)bright++;
        }
      if(bright>550*unit*unit||height>47*unit)
        box(left-10*unit,top-116*unit,width+20*unit,118*unit);
    }
  }
  // Translucent red plaques can look blue at night. Look for a long,
  // paired step in red minus green across both rounded horizontal edges.
  const chroma=p=>data[4*p]-data[4*p+1];
  const step=Math.max(2,Math.round(3*unit));
  const seen=new Int32Array(w);
  for(let y=step;y<h-40*unit-step;y++){
    for(let x=0;x<w;x++){
      if(seen[x]>y)continue;
      const p=y*w+x;
      if(chroma(p+step*w)-chroma(p-step*w)<15)continue;
      const height=Math.round(37*unit),end=p+height*w;
      if(chroma(end-step*w)-chroma(end+step*w)<15)continue;
      let hits=0,last=x;
      for(let i=x;i<w&&i-last<20*unit;i++){
        const a=p+i-x,b=end+i-x;
        if(chroma(a+step*w)-chroma(a-step*w)>=14&&chroma(b-step*w)-chroma(b+step*w)>=14){
          hits++;last=i;
        }
      }
      if(hits>=94*unit&&hits>(last-x)*.7){
        if(!boxes.some(([a,b,c,d])=>a<=x&&a+c>=last&&b<=y&&b+d>=y+height))
          box(x-24*unit,y-5*unit,last-x+48*unit,height+18*unit);
        seen.fill(y+height,x,last+1);
      }
      x=last;
    }
  }
  return boxes;
}

// Only join when different parts of the overlap agree, a second offset
// is substantially weaker, and alignment error is small at this resolution.
function align(frames,tilt){
  const scales=[820,1050,1260];
  const sets=scales.map(res=>frames.map(f=>features(f,tilt,res)));
  const edges=[];
  for(let a=0;a<frames.length;a++)for(let b=a+1;b<frames.length;b++){
    const width=Math.min(frames[a].w,frames[b].w);
    const tolerance=Math.max(3,width*.0055);
    const pairs=sets.flatMap(F=>matches(F[a],F[b]));
    const m=consensus(pairs,tolerance);
    if(!m||m.n<10||m.n<1.5*m.second||m.span<width*.21||m.zones<4||m.residual>tolerance*.62)continue;
    edges.push({a,b,...m});
  }
  return groups(frames.length,edges);
}

// Grow a maximum-support tree. Reject contradictory loops rather than
// averaging an inconsistent cycle into an apparently plausible map.
function groups(count,edges){
  const components=[],used=new Set();
  edges.sort((a,b)=>b.n-a.n);
  for(let start=0;start<count;start++){
    if(used.has(start))continue;
    const tiles=[{index:start,x:0,y:0}],links=[];
    used.add(start);
    for(;;){
      const link=edges.find(e=>used.has(e.a)!==used.has(e.b));
      if(!link)break;
      const dir=used.has(link.a)?1:-1;
      const from=tiles.find(t=>t.index===(dir===1?link.a:link.b));
      const index=dir===1?link.b:link.a;
      tiles.push({index,x:from.x+link.x*dir,y:from.y+link.y*dir});
      links.push(link);used.add(index);
    }
    const conflict=edges.some(e=>{
      const a=tiles.find(t=>t.index===e.a),b=tiles.find(t=>t.index===e.b);
      return a&&b&&Math.hypot(a.x+e.x-b.x,a.y+e.y-b.y)>Math.max(6,3*e.residual);
    });
    if(conflict){
      for(const t of tiles)components.push({tiles:[{...t,x:0,y:0}],links:[],conflict:true});
    }else components.push({tiles,links});
  }
  return components.sort((a,b)=>b.tiles.length-a.tiles.length);
}

// Inverse-map each output pixel to a real, unmasked source pixel. Prefer
// central ground in overlaps. Never synthesize a fill or blend two roofs.
function compose(frames,group,tilt){
  const sources=group.tiles.map(t=>{
    const frame=frames[t.index];
    return {...t,...projection(frame.w,frame.h,tilt),frame};
  });
  const left=Math.min(...sources.map(s=>s.x-s.half)),right=Math.max(...sources.map(s=>s.x+s.half));
  const top=Math.min(...sources.map(s=>s.y+s.top)),bottom=Math.max(...sources.map(s=>s.y+s.bottom));
  const width=right-left,height=bottom-top;
  const scale=Math.min(1,6500/Math.max(width,height),Math.sqrt(12000000/(width*height)));
  const w=Math.floor(width*scale),h=Math.floor(height*scale);
  const data=new Uint8ClampedArray(w*h*4),score=new Float32Array(w*h);
  for(const s of sources){
    const f=s.frame;
    for(let j=0;j<h;j++){
      const v=top+j/scale-s.y;
      if(v<s.top||v>=s.bottom)continue;
      const factor=1/(1-v*s.k),y=Math.round(f.h/2+v*factor);
      if(y<0||y>=f.h)continue;
      const base=left-s.x,dy=Math.abs(y-f.h/2)/f.h;
      const begin=Math.max(0,Math.floor((-f.w/2/factor-base)*scale));
      const end=Math.min(w,Math.ceil((f.w/2/factor-base)*scale));
      for(let i=begin;i<end;i++){
        const x=Math.round(f.w/2+(base+i/scale)*factor);
        if(x<0||x>=f.w)continue;
        const src=y*f.w+x,p=j*w+i;
        if(f.mask[src])continue;
        const cost=dy**2+((x-f.w/2)/f.w)**2;
        if(score[p]&&score[p]<=1+cost)continue;
        score[p]=1+cost;
        data[p*4]=f.data[src*4];data[p*4+1]=f.data[src*4+1];
        data[p*4+2]=f.data[src*4+2];data[p*4+3]=255;
      }
    }
  }
  return {data,w,h,left,top,scale};
}


// Register a rectified group against a saved layer. Both may have been
// resized independently. Only a uniform scale and translation are allowed.
function register(base,patch,frames,group,tilt){
  const describe=frame=>{
    const size=Math.max(frame.w,frame.h);
    const raster={...frame,mask:maskPixels({...frame,boxes:[]})};
    return [680,880,1140,1480,1920].filter((n,i,a)=>!i||size>a[i-1])
      .map(n=>features(raster,0,n,frame===base?950:480));
  };
  const A=describe(base),B=describe(patch);
  for(const t of group.tiles)for(const n of [820,1050,1260]){
    B.push(features(frames[t.index],tilt,n).map(p=>({patch:p.patch,
      x:(p.x+t.x-patch.left)*patch.scale-patch.w/2,y:(p.y+t.y-patch.top)*patch.scale-patch.h/2})));
  }
  const votes=[];
  for(const a of A)for(const b of B){
    for(const p of matches(a,b)){
      if(p.score>.77)votes.push({x:p.u-p.x,y:p.v-p.y,u:p.u,v:p.v,score:p.score});
    }
  }
  return fitPlacement(votes,base,patch);
}

function fitPlacement(votes,base,patch){
  votes.sort((a,b)=>b.score-a.score);
  const extent=Math.max(base.w,base.h);
  const tolerance=Math.max(2.5,extent*.0036);
  const stride=4*tolerance;
  const occupied=new Set();
  const pairs=[];
  for(const p of votes){
    const key=[Math.round(p.u/tolerance),Math.round(p.v/tolerance),Math.round(p.x/tolerance),Math.round(p.y/tolerance)].join('/');
    if(!occupied.has(key)){occupied.add(key);pairs.push(p)}
    if(pairs.length>=1900)break;
  }
  const error=(p,t)=>Math.hypot(p.u-t.x-t.s*p.x,p.v-t.y-t.s*p.y);
  const predict=(p,q)=>{
    const dx=p.x-q.x,dy=p.y-q.y;
    const s=((p.u-q.u)*dx+(p.v-q.v)*dy)/(dx*dx+dy*dy);
    return {s,x:p.u-s*p.x,y:p.v-s*p.y};
  };
  const hypotheses=[];
  for(let i=0;i<Math.min(pairs.length,360);i++){
    // Reserve the wider search for sparse overlaps on larger saved maps.
    if(i===170&&hypotheses.some(t=>t.n>50))break;
    for(let j=0;j<i;j++){
      const a=pairs[i],b=pairs[j];
      if(Math.hypot(a.u-b.u,a.v-b.v)<stride*2.5)continue;
      const t=predict(a,b);
      if(!(t.s>=.08&&t.s<=6)||error(b,t)>tolerance)continue;
      let n=0;
      for(const p of pairs)if(error(p,t)<tolerance)n++;
      if(n<10)continue;
      // Reject votes confined to one small structure before comparing alternatives.
      const evidence=pairs.filter(p=>error(p,t)<tolerance);
      const edge=Math.floor(evidence.length*.10);
      const reach=k=>{
        const coords=evidence.map(p=>p[k]).sort((a,b)=>a-b);
        return coords[n-edge-1]-coords[edge];
      };
      if(Math.hypot(reach('u'),reach('v'))>=Math.min(extent,Math.max(patch.w,patch.h)*t.s)*.16)
        hypotheses.push({...t,n});
    }
  }
  hypotheses.sort((a,b)=>b.n-a.n);
  const best=hypotheses[0];
  if(!best)return null;
  const size=Math.max(patch.w,patch.h);
  const inconsistent=hypotheses.some(t=>t.n>best.n*.76&&
    (Math.hypot(t.x-best.x,t.y-best.y)>4*tolerance||Math.abs(t.s-best.s)*size>9*tolerance));
  if(inconsistent)return null;
  let t=best,inliers;
  for(let i=0;i<3;i++){
    inliers=pairs.filter(p=>error(p,t)<tolerance);
    const mean=k=>inliers.reduce((sum,p)=>sum+p[k],0)/inliers.length;
    const center={x:mean('x'),y:mean('y'),u:mean('u'),v:mean('v')};
    let dot=0,norm=0;
    for(const p of inliers){
      const dx=p.x-center.x,dy=p.y-center.y;
      dot+=dx*(p.u-center.u)+dy*(p.v-center.v);norm+=dx*dx+dy*dy;
    }
    const s=dot/norm;
    if(!(s>=.08&&s<=6))return null;
    t={s,x:center.u-s*center.x,y:center.v-s*center.y};
  }
  const span=k=>Math.max(...inliers.map(p=>p[k]))-Math.min(...inliers.map(p=>p[k]));
  const zones=new Set(inliers.map(p=>[Math.floor(p.u/stride),Math.floor(p.v/stride)].join('/'))).size;
  const residual=median(inliers.map(p=>error(p,t)));
  const required=Math.min(extent,size*t.s);
  // A single repeated prefab can generate dozens of strong matches.
  // Ignore isolated outliers when measuring how far the evidence reaches.
  function spread(key){
    const values=inliers.map(p=>p[key]).sort((a,b)=>a-b);
    const edge=Math.floor(values.length*.10);
    return values[values.length-1-edge]-values[edge];
  }
  if(Math.hypot(spread('u'),spread('v'))<required*.16)return null;
  if(inliers.length<10||zones<6||Math.hypot(span('u'),span('v'))<required*.20||
     Math.min(span('u'),span('v'))<required*.035||residual>tolerance*.65)return null;
  return {...t,n:inliers.length,zones,residual};
}

// Store only new coverage. A strict alpha test protects even partly
// transparent edges. Keep the old layer and its coordinate system intact.
function fillGaps(base,patch,match){
  if(!match)return {reason:'No reliable match. Include more shared terrain or a bridging shot, and check the perspective.'};
  const {s,x,y}=match;
  const left=base.w/2+x-patch.w*s/2,top=base.h/2+y-patch.h*s/2;
  let count=0,minX=patch.w,minY=patch.h,maxX=-1,maxY=-1;
  const runs=new Int32Array(patch.w+1);
  let largest=0;
  for(let j=0;j<patch.h;j++){
    const v=Math.round(top+j*s);
    let diagonal=0;
    for(let i=0;i<patch.w;i++){
      const u=Math.round(left+i*s),p=(j*patch.w+i)*4;
      const above=runs[i+1];
      if(!patch.data[p+3]||(v>=0&&u>=0&&v<base.h&&u<base.w&&base.data[(v*base.w+u)*4+3])){
        patch.data.fill(0,p,p+4);runs[i+1]=0;
      }else{
        runs[i+1]=1+Math.min(above,runs[i],diagonal);
        largest=Math.max(largest,runs[i+1]);
        count++;
        minX=Math.min(minX,i);minY=Math.min(minY,j);
        maxX=Math.max(maxX,i);maxY=Math.max(maxY,j);
      }
      diagonal=above;
    }
  }
  // Tiny fringes caused by interpolation are not a new survey.
  if(largest<5||count<64)return {reason:'No new coverage. This part of the map is already filled.'};
  const w=maxX-minX+1,h=maxY-minY+1;
  const data=new Uint8ClampedArray(w*h*4);
  for(let j=0;j<h;j++){
    const start=((j+minY)*patch.w+minX)*4;
    data.set(patch.data.subarray(start,start+4*w),4*w*j);
  }
  return {w,h,data,placement:{x:left+minX*s,y:top+minY*s,s,count,zones:match.zones,residual:match.residual}};
}

if(typeof module!=='undefined')module.exports={align,groups,compose,detectUI,maskPixels,register,fillGaps};
else{
  let frames=[],components=[],tilt,base;
  self.onmessage=({data})=>{
    try{
      if(data.action==='load'){
        frames=data.frames;base=data.base;
        self.postMessage({boxes:frames.map(detectUI)});
      }else if(data.action==='align'){
        tilt=data.tilt;
        frames.forEach((f,i)=>{f.boxes=data.boxes[i];f.mask=maskPixels(f)});
        components=align(frames,tilt);
        self.postMessage({components});
      }else if(data.action==='render'){
        const group=components[data.index],patch=compose(frames,group,tilt);
        const output=base?fillGaps(base,patch,register(base,patch,frames,group,tilt)):patch;
        self.postMessage(output,output.data?[output.data.buffer]:[]);
      }
    }catch(e){self.postMessage({error:'Unable to combine those shots. Try a smaller batch.'})}
  };
}

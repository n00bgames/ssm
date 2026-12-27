'use strict';

// SAM v1 uses a small JSON manifest and uncompressed PNG entries in a ZIP.
// Read ranges of the local File. Never inflate an entire survey into memory.
const samSweep=(()=>{
  const MiB=1048576,maxFrames=4096,encoder=new TextEncoder();
  function requireValid(ok){
    if(!ok)throw Error('Invalid or unsupported SAM project. Open it in SAM and save a version 1 copy.');
  }
  const crcTable=Uint32Array.from({length:256},(_,n)=>{
    for(let i=0;i<8;i++)n=(n>>>1)^((n&1)?0xedb88320:0);
    return n;
  });
  function crc32(bytes){
    let crc=-1;
    for(let i=0;i<bytes.length;i++)crc=(crc>>>8)^crcTable[(crc^bytes[i])&255];
    return (~crc)>>>0;
  }
  // Only accept SAM's flat, sequential schema. No filesystem extraction.
  async function read(file){
    if(file.size>1044*MiB)throw Error('SAM supports up to 1 GiB of frame data plus project metadata.');
    const view=async(pos,len)=>{
      requireValid(pos>=0&&pos+len<=file.size);
      return new DataView(await file.slice(pos,pos+len).arrayBuffer());
    };
    const end=await view(file.size-22,22),count=end.getUint16(10,true);
    const dir=end.getUint32(16,true),size=end.getUint32(12,true);
    requireValid(end.getUint32(0,true)===0x06054b50&&count>=2&&count<=maxFrames+1&&
      size<=2*MiB&&dir+size===file.size-22);
    const index=await view(dir,size),entries=[],decoder=new TextDecoder('utf-8',{fatal:true});
    let bytes=0;
    for(let i=0,p=0;i<count;i++){
      requireValid(p+46<=size&&index.getUint32(p,true)===0x02014b50);
      const u=k=>index.getUint16(p+k,true),v=k=>index.getUint32(p+k,true);
      const offset=v(42),method=u(10),packed=v(20),length=v(24),crc=v(16);
      const name=i?'tiles/'+(i-1)+'.png':'map.json';
      requireValid(!(u(8)&1)&&u(28)===name.length&&p+46+u(28)<=size&&
        decoder.decode(new Uint8Array(index.buffer,p+46,u(28)))===name&&length>0&&
        (method===0&&packed===length||!i&&method===8));
      if(i){bytes+=length;requireValid(length>=33&&length<=96*MiB&&bytes<=1024*MiB)}
      else requireValid(length<=16*MiB&&packed<=17*MiB);
      entries.push({offset,packed,length,method,crc});
      p+=46+u(28)+u(30)+u(32);
    }
    async function payload(i){
      const entry=entries[i],head=await view(entry.offset,30);
      const start=entry.offset+30+head.getUint16(26,true)+head.getUint16(28,true);
      requireValid(head.getUint32(0,true)===0x04034b50&&head.getUint16(8,true)===entry.method&&
        start+entry.packed<=(entries[i+1]?.offset??dir));
      return file.slice(start,start+entry.packed);
    }
    const manifest=await payload(0),raw=new Uint8Array(entries[0].length);
    let used=0;
    const stream=entries[0].method===8?manifest.stream().pipeThrough(new DecompressionStream('deflate-raw')):manifest.stream();
    const reader=stream.getReader();
    try{
      for(;;){
        const {done,value}=await reader.read();if(done)break;
        requireValid(used+value.length<=raw.length);raw.set(value,used);used+=value.length;
      }
    }finally{await reader.cancel()}
    requireValid(used===raw.length&&crc32(raw)===entries[0].crc);
    const model=JSON.parse(decoder.decode(raw)),layers=model?.Layers;
    requireValid(model?.Version===1&&Array.isArray(layers)&&layers.length>=4&&layers.length<=16&&
      Number.isInteger(model.Active)&&!!layers[model.Active]&&Number.isFinite(model.Interval)&&model.Interval>=.25&&model.Interval<=60);
    let i=0;
    const refs=new Map();
    for(const l of layers){
      requireValid(typeof l.Name==='string'&&l.Name.length<=80&&Array.isArray(l.Tiles)&&
        typeof l.Visible==='boolean'&&Number.isFinite(l.Opacity)&&l.Opacity>=0&&l.Opacity<=1);
      for(const t of l.Tiles){
        requireValid(++i<count&&[t.X,t.Y,t.W,t.H].every(Number.isInteger)&&Math.abs(t.X)<=1e6&&Math.abs(t.Y)<=1e6&&
          t.W>=1&&t.H>=1&&t.W<=16000&&t.H<=16000&&t.W*t.H<=24000000&&Array.isArray(t.Labels));
        refs.set(t,i);
      }
    }
    requireValid(i===count-1);
    async function frame(t){
      const i=refs.get(t),blob=await payload(i);
      const b=new Uint8Array(await blob.arrayBuffer()),h=new DataView(b.buffer);
      requireValid(h.getUint32(0)===0x89504e47&&h.getUint32(4)===0x0d0a1a0a&&h.getUint32(12)===0x49484452&&
        h.getUint32(16)===t.W&&h.getUint32(20)===t.H&&b[25]===2&&crc32(b)===entries[i].crc);
      return blob;
    }
    return {model,bytes,frame,length:t=>entries[refs.get(t)].length,crc:t=>entries[refs.get(t)].crc};
  }

  // Subtract other retained rectangles from this frame. Even a one-pixel
  // uncovered strip keeps the frame. Bound fragmentation by keeping it too.
  function covered(tile,tiles,i,removed,earlierOnly){
    let gaps=[[tile.X,tile.Y,tile.X+tile.W,tile.Y+tile.H]];
    for(let step=1;step<tiles.length;step++){
      if(i-step<0&&(earlierOnly||i+step>=tiles.length))break;
      for(const j of earlierOnly?[i-step]:[i-step,i+step]){
        const t=tiles[j];if(!t||removed.has(t))continue;
        const x=t.X,y=t.Y,r=x+t.W,b=y+t.H;
        if(x>=tile.X+tile.W||y>=tile.Y+tile.H||r<=tile.X||b<=tile.Y)continue;
        const next=[];
        for(const g of gaps){
          const [l,u,h,d]=g;
          if(x>=h||y>=d||r<=l||b<=u){next.push(g);continue}
          if(u<y)next.push([l,u,h,y]);
          if(d>b)next.push([l,b,h,d]);
          if(l<x)next.push([l,Math.max(u,y),x,Math.min(d,b)]);
          if(h>r)next.push([r,Math.max(u,y),h,Math.min(d,b)]);
        }
        if(!next.length)return true;
        if(next.length>256)return false;
        gaps=next;
      }
    }
    return false;
  }
  function compact(model,mode){
    if(mode==='original')return model;
    return {...model,Layers:model.Layers.map(l=>{
      const removed=new Set(),ts=l.Tiles;
      // Keep the opening anchor, latest view for resuming capture and all OCR.
      for(let i=ts.length-2;i>0;i--){
        if(!ts[i].Labels.length&&covered(ts[i],ts,i,removed,mode==='exact'))removed.add(ts[i]);
      }
      return {...l,Tiles:ts.filter(t=>!removed.has(t))};
    })};
  }

  // Reindex retained entries without re-encoding pixels. Blob slices reference
  // the source File, so the full output need not fit in a JS ArrayBuffer.
  async function archive(project,model,tick){
    const parts=[],central=[],tiles=model.Layers.flatMap(l=>l.Tiles);
    let position=0,dirSize=0;
    function add(name,blob,crc){
      const local=new DataView(new ArrayBuffer(30)),dir=new DataView(new ArrayBuffer(46));
      const key=encoder.encode(name);
      local.setUint32(0,0x04034b50,true);dir.setUint32(0,0x02014b50,true);dir.setUint16(4,20,true);
      for(const [h,o] of [[local,0],[dir,2]]){
        h.setUint16(o+4,20,true);h.setUint16(o+12,33,true);h.setUint32(o+14,crc,true);
        h.setUint32(o+18,blob.size,true);h.setUint32(o+22,blob.size,true);h.setUint16(o+26,key.length,true);
      }
      dir.setUint32(42,position,true);
      parts.push(local,key,blob);central.push(dir,key);
      position+=30+key.length+blob.size;dirSize+=46+key.length;
    }
    const manifest=encoder.encode(JSON.stringify(model));
    requireValid(manifest.length<=16*MiB);
    add('map.json',new Blob([manifest]),crc32(manifest));
    for(const [i,t] of tiles.entries()){
      tick(i+1,tiles.length);
      add('tiles/'+i+'.png',await project.frame(t),project.crc(t));
    }
    const end=new DataView(new ArrayBuffer(22));
    end.setUint32(0,0x06054b50,true);end.setUint16(8,tiles.length+1,true);end.setUint16(10,tiles.length+1,true);
    end.setUint32(12,dirSize,true);end.setUint32(16,position,true);
    return new Blob([...parts,...central,end],{type:'application/octet-stream'});
  }
  return {read,compact,archive};
})();
if(typeof module!=='undefined')module.exports=samSweep;

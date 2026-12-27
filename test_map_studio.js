'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const sweep=require('./sam-sweep');
const light=require('./map-light');
const {crc32}=require('node:zlib');

const tile=(X,Y=0,W=100,H=100)=>({X,Y,W,H,Labels:[]});
function model(tiles){
  return {Version:1,Name:'Town',Seed:'A',Active:0,Interval:1,Layers:['Terrain','Resources','Plots','Grid'].map((Name,i)=>
    ({Name,Visible:i===0,Opacity:1,Definition:'',Tiles:i?[]:tiles}))};
}
test('trim only fully covered frames on the same layer, retaining OCR and continuation anchors',()=>{
  const m=model([tile(-50),tile(0),tile(50),tile(50)]);
  m.Layers[1].Tiles=[tile(0)];
  assert.deepEqual(sweep.compact(m,'sweep').Layers[0].Tiles,[m.Layers[0].Tiles[0],m.Layers[0].Tiles[3]]);
  assert.equal(sweep.compact(m,'exact').Layers[0].Tiles.length,4);
  m.Layers[0].Tiles[0].X=-51;
  assert.equal(sweep.compact(m,'sweep').Layers[0].Tiles.length,3);
  m.Layers[0].Tiles[2].Labels.push({Text:'Port',X:5,Y:2});
  assert.equal(sweep.compact(m,'sweep').Layers[0].Tiles.length,4);
  assert.equal(sweep.compact(model([tile(0),tile(0),tile(5)]),'exact').Layers[0].Tiles.length,2);
});
test('generated uneven sweeps have identical coverage after compaction',()=>{
  let seed=841;
  const rand=n=>((seed=(Math.imul(seed,1664525)+1013904223)>>>0)%n);
  for(let i=0;i<60;i++){
    const m=model(Array.from({length:35},()=>tile(rand(25),rand(25),1+rand(12),1+rand(12))));
    function raster(project){
      const pixels=new Uint16Array(40*40);
      for(const t of project.Layers[0].Tiles)
        for(let y=t.Y;y<t.Y+t.H;y++)for(let x=t.X;x<t.X+t.W;x++){
          pixels[y*40+x]||=m.Layers[0].Tiles.indexOf(t)+1;
        }
      return pixels;
    }
    const original=raster(m);
    assert.deepEqual(raster(sweep.compact(m,'exact')),original);
    assert.deepEqual(raster(sweep.compact(m,'sweep')).map(Boolean),original.map(Boolean));
  }
});
test('project copy round trip, checksum, dimensions and invalid archives',async()=>{
  // Synthetic header exercises the archive reader independently of the browser decoder.
  const header=Buffer.alloc(33);
  header.write('89504e470d0a1a0a0000000d4948445200000064000000640802','hex');
  const project={frame:()=>new Blob([header]),crc:()=>crc32(header)};
  const original=model([tile(-1),tile(1)]),noop=()=>{};
  const file=await sweep.archive(project,original,noop);
  const copy=await sweep.read(file);
  assert.deepEqual(copy.model,original);
  assert.equal((await copy.frame(copy.model.Layers[0].Tiles[1])).size,33);
  const wrong=await sweep.read(await sweep.archive({...project,crc:()=>1},original,noop));
  await assert.rejects(wrong.frame(wrong.model.Layers[0].Tiles[0]));
  const changed=await sweep.read(await sweep.archive(project,model([tile(0,0,110)]),noop));
  await assert.rejects(changed.frame(changed.model.Layers[0].Tiles[0]));
  await assert.rejects(sweep.read(new Blob(['invalid'])));
  await assert.rejects(sweep.read(file.slice(0,-1)));
  await assert.rejects(sweep.read({size:1100*1048576}),/1 GiB/);
});
test('daylight lifts dim cool areas, retains alpha, daylight and highlight values and supports bands',()=>{
  const width=160,height=80,data=new Uint8ClampedArray(width*height*4);
  for(let p=0;p<width*height;p++)data.set(p%width<80?[57,70,87,255]:[197,203,208,255],4*p);
  data.set([25,32,56,0],4);data.set([240,247,255,199],8);
  const img={width,height,data},profile=light.profile(img),original=data.slice();
  light.apply(img,0,height,profile,0);assert.deepEqual(data,original);
  light.apply(img,0,height,profile,1);
  assert.ok(data[0]>150&&data[1]>165&&Math.abs(data[1]-data[2])<15);
  assert.deepEqual(data.slice(4,12),original.slice(4,12));
  for(let i=3;i<data.length;i+=4)assert.equal(data[i],original[i]);
  assert.deepEqual(data.slice(4*100,4*150),original.slice(4*100,4*150));
  const start=4*width*30,strip=original.slice(start);
  light.apply({width,data:strip},30,height,profile,1);assert.deepEqual(strip,data.slice(start));
});

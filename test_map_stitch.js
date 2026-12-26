'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const {align,groups,compose,detectUI,maskPixels,register,fillGaps}=require('./map-stitch');

function terrain(offset=0,seed=1){
  const w=640,h=360,data=new Uint8ClampedArray(w*h*4);
  for(let y=0;y<h;y++)for(let x=0;x<w;x++){
    const p=(y*w+x)*4;
    const n=Math.sin(Math.floor((x+offset)/7)*97+Math.floor(y/6)*481+seed)*22345;
    const v=(n-Math.floor(n))*255;
    data.set([v,v,0,255],p);
  }
  return {w,h,data,boxes:[],mask:new Uint8Array(w*h)};
}

test('flat, overlapping views register at the true translation in either order',()=>{
  const a=terrain(),b=terrain(224);
  for(const [frames,x] of [[[a,b],224],[[b,a],-224]]){
    const parts=align(frames,0);
    assert.equal(parts.length,1);
    const tile=parts[0].tiles[1];
    assert.equal(tile.x,x);
    assert.equal(tile.y,0);
    const out=compose(frames,parts[0],0);
    assert.equal(out.w,864);
    assert.equal(out.h,360);
  }
});

test('unrelated terrain and low-detail frames stay separate',()=>{
  const blank=terrain();blank.data.fill(120);
  assert.equal(align([terrain(),terrain(0,91),blank],0).length,3);
});

function extend(base,frame){
  const group={tiles:[{index:0,x:0,y:0}]};
  const patch=compose([frame],group,0);
  return fillGaps(base,patch,register(base,patch,[frame],group,0));
}

test('extensions fill a masked hole and expand the edge without replacing existing pixels',()=>{
  const base=terrain();
  for(let y=100;y<140;y++)for(let x=300;x<340;x++)base.data[(y*base.w+x)*4+3]=0;
  base.data[(120*base.w+320)*4+3]=1;
  const original=base.data.slice(),added=extend(base,terrain(224));
  assert.deepEqual(base.data,original);
  assert(!added.reason,added.reason);
  const {x,y,s}=added.placement;
  assert(Math.abs(x-300)<1&&Math.abs(y)<1&&Math.abs(s-1)<.002);
  const alpha=(u,v)=>added.data[4*(Math.round((v-y)/s)*added.w+Math.round((u-x)/s))+3];
  assert.equal(alpha(310,120),255);
  assert.equal(alpha(320,120),0);
  assert.equal(alpha(510,120),0);
  assert.equal(alpha(720,120),255);
});

test('duplicate and unrelated screenshots cannot add a tile',()=>{
  assert.match(extend(terrain(),terrain()).reason,/No new coverage/);
  assert.match(extend(terrain(),terrain(0,91)).reason,/No reliable match/);
});

test('overlap reveals real pixels and absent coverage remains transparent',()=>{
  const a=terrain(),b=terrain(224);
  a.boxes=[[0,0,60,60],[320,0,64,180]];
  a.mask=maskPixels(a);
  const out=compose([a,b],{tiles:[{index:0,x:0,y:0},{index:1,x:224,y:0}]},0);
  assert.deepEqual(Array.from(out.data.slice(0,4)),[0,0,0,0]);
  assert.deepEqual(out.data.slice(340*4,341*4),b.data.slice(116*4,117*4));
});

test('mutually inconsistent registrations cannot move a building',()=>{
  const parts=groups(3,[[0,1,100],[1,2,100],[0,2,340]].map(([a,b,x])=>({a,b,x,y:0,n:20,residual:1})));
  assert.equal(parts.length,3);assert(parts.every(p=>p.conflict));
});

test('mask red labels, portrait and chat regions without hiding the entire scene',()=>{
  const frame=terrain();
  for(let y=85;y<97;y++)for(let x=340;x<404;x++)frame.data.set([255,50,45,255],(y*frame.w+x)*4);
  frame.boxes=detectUI(frame);
  const mask=maskPixels(frame),covered=(x,y)=>mask[frame.w*y+x];
  assert(covered(375,90));assert(covered(30,350));assert(covered(550,350));
  assert(!covered(124,150));
});

function ground(cx,cy){
  const w=920,h=444,data=new Uint8ClampedArray(w*h*4);
  for(let y=0;y<h;y++)for(let x=0;x<w;x++){
    const factor=1/(1+0.91*(y-h/2)/w);
    const u=(x-w/2)*factor+cx,v=(y-h/2)*factor+cy;
    const n=Math.sin(Math.floor(u/9)*97+Math.floor(v/8)*481+1)*22345;
    const b=(n-Math.floor(n))*255;
    data.set([b,b,b,255],(y*w+x)*4);
  }
  return {w,h,data,mask:new Uint8Array(w*h)};
}
test('ground projection recovers a shuffled bridge without moving the reference',()=>{
  const frames=[ground(0,0),ground(85,-540),ground(43,-270)];
  assert.equal(align(frames.slice(0,2),.91).length,2);
  const result=align(frames,.91);
  assert.equal(result.length,1);
  const {tiles}=result[0];
  assert.deepEqual(tiles[0],{index:0,x:0,y:0});
  const end=tiles.find(t=>t.index===1);
  assert(Math.abs(end.x-85)<4&&Math.abs(end.y+540)<4);
});

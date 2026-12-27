'use strict';

// Estimate the local tint from low-chroma terrain in the preview. Reuse the
// resulting grid at export resolution. No inpainting or geometric transforms.
const mapLight=(()=>{
  const clamp=x=>Math.max(0,Math.min(1,x));
  function profile({width:w,height:h,data}){
    const step=Math.max(10,Math.ceil(Math.max(w,h)/70)),cols=Math.ceil(w/step)+1,rows=Math.ceil(h/step)+1;
    const gains=new Float32Array(rows*cols*3);
    for(let y=0;y<rows;y++)for(let x=0;x<cols;x++){
      const hist=new Uint32Array(768);
      let count=0,opaque=0;
      for(let j=Math.max(0,(y-1)*step);j<Math.min(h,(y+1)*step);j+=2){
        for(let i=Math.max(0,(x-1)*step);i<Math.min(w,(x+1)*step);i+=2){
          const k=4*(j*w+i),r=data[k],g=data[k+1],b=data[k+2];
          if(data[k+3]<230)continue;
          opaque++;
          if(g<32||g>242||Math.abs(r-g)>42||b-g>54||g-b>24||g-r>36)continue;
          hist[r]++;hist[256+g]++;hist[512+b]++;count++;
        }
      }
      if(count<8||count<opaque*.08)continue;
      function quantile(offset){
        let n=count*.64;
        for(let i=0;i<256;i++)if((n-=hist[offset+i])<=0)return i;
        return 255;
      }
      const rgb=[quantile(0),quantile(256),quantile(512)],mid=rgb[1];
      if(mid>=190)continue;
      const confidence=clamp((190-mid)/16)*clamp(count/(opaque*.25));
      for(let c=0;c<3;c++){
        const source=mid+.96*(rgb[c]-mid);
        gains[(y*cols+x)*3+c]=confidence*Math.min(2.25,Math.max(-.1,(196+c*4)/source-1));
      }
    }
    return {gains,cols,sx:w/step,sy:h/step};
  }
  function apply({data,width:w},top,height,{gains:g,cols,sx,sy},strength){
    if(!strength)return;
    for(let i=0,k=0;i<data.length/(4*w);i++){
      const y=(top+i)*sy/height,j=Math.floor(y),v=y-j;
      for(let x=0;x<w;x++,k+=4){
        if(!data[k+3])continue;
        const col=x*sx/w,l=Math.floor(col),u=col-l;
        const a=(j*cols+l)*3,b=a+cols*3;
        // Roll off highlights and protect saturated map symbols.
        const max=Math.max(data[k],data[k+1],data[k+2]),min=Math.min(data[k],data[k+1],data[k+2]);
        let weight=strength*clamp((250-max)/48)*(1-.7*clamp((max-min-48)/75));
        // At a day/night join, prefer nearby terrain with similar brightness
        // over interpolating two exposures across an abrupt boundary.
        let anchor=-1;
        const green=data[k+1],lo=Math.min(g[a+1],g[a+4],g[b+1],g[b+4]),hi=Math.max(g[a+1],g[a+4],g[b+1],g[b+4]);
        if(hi-lo>.19&&max-min<45&&green>40){
          let best=30;
          for(let p=a;p<=b;p+=cols*3)for(let q=p;q<=p+3;q+=3){
            const diff=Math.abs(green-200/(1+g[q+1]));
            if(diff<best){best=diff;anchor=q}
          }
        }
        if(max-min<34&&green>176)weight*=clamp((195-green)/19);
        for(let c=0;c<3;c++){
          let gain=(1-v)*((1-u)*g[a+c]+u*g[a+3+c])+v*((1-u)*g[b+c]+u*g[b+3+c]);
          if(anchor>=0)gain=.1*gain+.9*g[anchor+c];
          data[k+c]+=weight*gain*data[k+c];
        }
      }
    }
  }
  return {profile,apply};
})();
if(typeof module!=='undefined')module.exports=mapLight;

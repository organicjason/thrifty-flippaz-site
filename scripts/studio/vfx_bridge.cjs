// Local Studio adapter. All drawing remains in the existing 31-node VFX kit.
// Studio supplies the actual rendered frame(s); this process returns one RGBA
// layer for the existing Studio _over compositor. No independent timeline/encoder.
const fs=require('fs');
const path=require('path'),{createRequire}=require('module');
const kit=path.join(process.env.TF_VFX_LIBRARY,'kit');
const load=createRequire(path.join(kit,'package.json'));
const {createCanvas,ImageData}=load('@napi-rs/canvas');
if(load('@napi-rs/canvas/package.json').version!=='0.1.100')throw Error('VFX canvas dependency revision mismatch');
const base=load('./components.cjs'),fx=load('./cinematic.cjs');
const W=1080,H=1920,BYTES=W*H*4, cv=createCanvas(W,H),ctx=cv.getContext('2d'),
   src=createCanvas(W,H),other=createCanvas(W,H);
const header=Buffer.alloc(4);
const read=(b)=>{let n=0;while(n<b.length){let k=fs.readSync(0,b,n,b.length-n,null);if(!k)return n===0?false:(()=>{throw Error('Truncated request')})();n+=k}return true};
const write=(b)=>{let n=0;while(n<b.length)n+=fs.writeSync(1,b,n,b.length-n)};
const raw=Buffer.alloc(BYTES), second=Buffer.alloc(BYTES);
const sourceData=new ImageData(new Uint8ClampedArray(raw.buffer,raw.byteOffset,raw.byteLength),W,H), otherData=new ImageData(new Uint8ClampedArray(second.buffer,second.byteOffset,second.byteLength),W,H);function image(buf,dst){const d=buf===raw?sourceData:otherData;d.data.set(buf);dst.getContext('2d').putImageData(d,0,0)}
async function main(){await fx.init();let frames=0;while(read(header)){let sz=header.readUInt32LE(),msg=Buffer.alloc(sz);read(msg);let request=JSON.parse(msg.toString());read(raw);image(raw,src);if(request.dual){read(second);image(second,other)}
ctx.resetTransform();ctx.clearRect(0,0,W,H);ctx.scale(2,2);
if(request.portal){ctx.save();ctx.globalAlpha=request.portal;base.clipNode(ctx,'card.catalog',{x:0,y:0,w:540,h:960,anchor:[0,0]});ctx.drawImage(other,0,0,540,960);ctx.restore();}
for(const n of request.nodes){const {id,...props}=n;if(fx.byId.has(id))fx.draw(ctx,id,{...props,source:src,next:request.dual?other:undefined});else base.drawNode(ctx,id,props)}
const out=ctx.getImageData(0,0,W,H).data;write(Buffer.from(out.buffer,out.byteOffset,out.byteLength));if(++frames%3===0)global.gc?.();}}
main().catch(e=>{console.error(e);process.exit(1)})

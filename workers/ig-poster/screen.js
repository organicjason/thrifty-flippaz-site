export const html=String.raw`<!doctype html>
<html lang="en"><head><title>Daily review · Thrifty Flippaz</title>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<style>
*{box-sizing:border-box}body{margin:0;background:#F6EBCD;color:#0B3D24;font:16px/1.45 system-ui,sans-serif}
main,footer>div{max-width:900px;margin:auto;padding:18px 16px}main{padding-bottom:150px}h1{font-size:clamp(30px,6vw,46px);letter-spacing:-.045em;margin:8px 0}h2{font-size:20px;margin:8px 0}
small,b{font-size:13px;letter-spacing:.06em;font-weight:800}nav,.line,.buttons{display:flex;align-items:center;gap:10px;flex-wrap:wrap}nav,.line{justify-content:space-between}button,input{font:inherit;border:1px solid #0B3D24;border-radius:10px;padding:10px;background:#FFF6E0;color:inherit}button{font-weight:700;cursor:pointer;min-height:44px}
button:disabled{opacity:.5}button.primary,button[aria-pressed=true]{color:#FFF6E0;background:#0B3D24}
article,section{padding:16px;background:#FFF6E0;border-radius:15px;margin:14px 0;border:1px solid #0B3D2426}
article{display:grid;grid-template-columns:minmax(0,2fr) minmax(0,3fr);gap:16px}
.strip{display:flex;overflow-x:auto;scroll-snap-type:x mandatory;align-items:center;border-radius:10px;background:#F6EBCD}
img,video{object-fit:contain;flex:0 0 100%;width:100%;height:320px;display:block;scroll-snap-align:start}
label{display:inline-flex;gap:6px;align-items:center;min-height:44px;padding-right:10px;font-weight:600;font-size:14px}
input[type=checkbox]{width:20px;height:20px;accent-color:#0B3D24}input[type=password]{width:100%;margin:8px 0 16px}
p{white-space:pre-wrap;overflow-wrap:anywhere;margin:9px 0}footer{position:fixed;bottom:0;left:0;right:0;background:#0B3D24;color:#FFF6E0;z-index:1;padding-bottom:env(safe-area-inset-bottom)}
footer button{background:#FFC72C;color:#0B3D24;width:100%}footer>div{padding:10px 16px}#message{font-size:14px;margin-bottom:7px}#login{max-width:450px;margin:8vh auto}
.warn{color:#7A3218}hr{border:0;border-top:1px solid #0B3D2426}a{color:inherit}a.primary{display:inline-block;background:#FFC72C;padding:12px;border-radius:10px;text-decoration:none;font-weight:700} [hidden]{display:none!important}
@media(max-width:620px){article{display:block}img,video{height:280px}article>.info{margin-top:10px}article,section{padding:12px}}
</style></head><body><main>
<nav><b>THRIFTY FLIPPAZ</b><button hidden id="logout">Sign out</button></nav>
<h1>Daily review</h1>
<section hidden id="login"><h2>Connect this phone once</h2>
<p>Use Safari on your own phone. Sign in to GitHub as organicjason and submit the prefilled pairing request. Check that the code matches this screen.</p>
<p><b id="code"></b></p><a class="primary" href="#" target="_blank" rel="noreferrer" id="pair">Pair with GitHub</a>
<p>Come back here after submitting. Pairing does not publish anything. Close the pairing issue to revoke access.</p>
<button id="check">Check connection</button><p class="warn" id="loginmsg"></p></section>
<div hidden id="app"><p><a href="/day/studio">Group camera-roll media</a></p><nav><div class="buttons"><button id="today">Today</button><button id="tomorrow">Tomorrow</button></div><button id="refresh">Refresh</button></nav>
<p id="date"></p><p id="intro"></p><div id="list"></div></div>
</main><footer hidden><div><div id="message" role="status"></div><button id="action"></button></div></footer>
<script>
const $=s=>document.querySelector(s), list=$("#list"), action=$("#action"), msg=$("#message");
const el=(tag,value,parent)=>{const n=document.createElement(tag);n.textContent=value;parent.append(n);return n};
let loading=false,next=0,batch,rows=[],date,gen=0,urls=[];
const time=m=>((Math.floor(m/60)+11)%12+1)+":"+String(m%60).padStart(2,"0")+(m>=720?" PM":" AM");
async function api(name,data){
 const r=await fetch("/day/"+name,data?{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)}:{});
 if(r.status===401){
  const pair=await fetch("/day/pair",{method:"POST",headers:{"Content-Type":"application/json"},body:"{}"});
  if(!pair.ok)throw Error("Pairing unavailable");
  const {fingerprint}=await pair.json(),code=fingerprint.slice(0,12).toUpperCase();
  $("#code").textContent="Device code · "+code;
  const msg="This permanently authorizes this browser to approve Thrifty Flippaz social posts until revoked or expired. Only submit if YOU started pairing and the code shown on your device is "+code+". Close this issue to revoke. No content is approved by this request.";
  $("#pair").href="https://github.com/organicjason/thrifty-flippaz-site/issues/new?"+new URLSearchParams({title:"Pair publisher "+fingerprint,body:msg});
  $("#login").hidden=false;$("#app").hidden=$("#logout").hidden=$("footer").hidden=true}
 const d=await r.json(); if(!r.ok)throw Error(d.error||"Please refresh.");return d;
}
function tally(){
 if(loading)return;
 const n=rows.filter(r=>r.targets.size).length;action.disabled=!n;
 action.textContent="Approve "+n+(n===1?" slot":" slots")+" for "+date;
 msg.textContent=rows.reduce((n,r)=>n+r.targets.size,0)+" deliveries selected · Pacific time";
}
function receipt(b){
 batch=b;list.replaceChildren();$("#intro").textContent="You can leave this page. Refresh to check each destination.";
 for(const r of b.rows){
   const card=el("section","",list);el("b",time(r.minute)+" · "+r.channel+" "+r.slot,card);
   el("h2",r.label,card);el("p",r.state+(r.reason?" · "+r.reason:"")+(r.remote?" · "+r.remote:""),card);
   if(/^https:\/\/(www\.)?(instagram|facebook)\.com\//.test(r.link||"")){const a=el("a","View publication",card);a.href=r.link;a.rel="noreferrer"}
 }
 msg.textContent=b.stopped?"Remaining deliveries cancelled.":"Approved · "+b.rows.filter(x=>x.state==="published").length+" of "+b.rows.length+" verified";
 action.textContent=b.stopped?"Review remaining slots":"Cancel pending deliveries";action.disabled=false;
}
async function render(id,minute,parent,g){
 const q=await api("item?id="+encodeURIComponent(id));
 if(g!==gen)return;
 const row={id,minute,revision:q.revision,media:{},targets:new Set()};
 const media=el("div","",parent), strip=el("div","",media);strip.className="strip";
 const info=el("div","",parent);info.className="info";el("b",time(minute)+" PT · "+(q.video?"REEL":q.images.length>1?"CAROUSEL":"PHOTO"),info);
 el("p",q.caption,info);const controls=el("div","",info);
 function channel(target,title,yes){
   const l=el("label","",controls),c=el("input","",l);c.type="checkbox";c.checked=yes;
   l.append(title);if(yes)row.targets.add(target);
   c.onchange=()=>{if(c.checked)row.targets.add(target);else row.targets.delete(target);tally()};
 }
 if(q.video){
   const v=el("video","",strip);v.src="/day/movie?id="+id;v.controls=v.playsInline=true;v.preload="metadata";
   await new Promise((ok,fail)=>{v.onloadedmetadata=ok;v.onerror=fail});
 }else{
   for(const url of new Set(q.images.concat(q.story))){
     const r=await fetch("/day/photo?url="+encodeURIComponent(url));if(!r.ok)throw Error("Image unavailable");
     const blob=await r.blob();row.media[url]=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",await blob.arrayBuffer())),x=>x.toString(16).padStart(2,"0")).join("");
     if(g!==gen)return;
     const src=URL.createObjectURL(blob);urls.push(src);const im=el("img","",strip);im.src=src;im.alt=url===q.story?"Story":"Post";await im.decode();
   }
   el("small","Swipe · "+q.images.length+" post image(s), then Story",media);
 }
 if(g!==gen)return;
 const slot=q.video?"reel":"feed";channel("instagram:"+slot,"Instagram",true);channel("facebook:"+slot,"Facebook",true);
 el("hr","",controls);channel("instagram:story","IG Story",true);channel("facebook:story","FB Story",false);
 rows.push(row);
}
async function load(){
 loading=true;const g=++gen;urls.forEach(url=>URL.revokeObjectURL(url));urls=[];list.replaceChildren();rows=[];batch=null;
 action.disabled=true;action.textContent="Preparing review…";msg.textContent="Checking the live queue…";
 try{
 const d=await api("list?next="+next);if(g!==gen)return;
 $("#login").hidden=true;$("#logout").hidden=$("#app").hidden=$("footer").hidden=false;
 $("#today").setAttribute("aria-pressed",String(!next));$("#tomorrow").setAttribute("aria-pressed",String(!!next));
 date=d.date;$("#date").textContent=date+" · Santa Cruz, Pacific time";
 if(d.batch&&!d.batch.stopped)return receipt(d.batch);
 $("#intro").textContent="Review the exact posts and destinations below. Uncheck any you want to skip. Each slot opens at the time shown. Stories use the last image or the same video, without the feed caption.";
 let minute=d.first;
 for(const id of d.ids){
  if(minute>1320 || g!==gen)break;
  const card=el("article","",list);
  try{await render(id,minute,card,g);minute+=60;if(g===gen)msg.textContent="Checked "+rows.length+" slots · loading the day…"}catch{card.remove();el("p","One draft could not load and is excluded.",list)}
 }
 if(g!==gen)return;loading=false;tally();
 if(!rows.length)msg.textContent=d.first>1320?"Today’s posting window has closed. Choose Tomorrow.":"No unposted drafts ready.";
 }catch(e){if(g===gen){msg.textContent=e.message;$("#loginmsg").textContent=e.message;if($("#login").hidden)$("footer").hidden=false}}
}
$("#check").onclick=()=>load();
$("#logout").onclick=async()=>{await api("logout",{});location.reload()};
$("#today").onclick=()=>{next=0;load()};$("#tomorrow").onclick=()=>{next=1;load()};$("#refresh").onclick=load;
action.onclick=async()=>{
 if(batch?.stopped)return load();
 if(batch&&!confirm("Cancel all remaining deliveries? Live or already sending posts cannot be recalled."))return;
 const g=gen;loading=true;action.disabled=true;msg.textContent="Saving…";
 try{
 const b=batch?await api("stop",{date,revision:batch.revision}):await api("approve",{date,rows:rows.filter(x=>x.targets.size).map(x=>({...x,targets:[...x.targets]}))});
 if(g===gen){receipt(b);window.scrollTo(0,0)}
 }catch(e){msg.textContent=e.message+" Refresh to check saved approvals."}
};
load();
</script></body></html>`;


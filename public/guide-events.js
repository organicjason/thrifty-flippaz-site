// One shared site tracker, with no persistent identifiers or cookies.
const roots=new Set(["thriftyflippaz.com","www.thriftyflippaz.com"]);
export function publicPath(p){
  p=p.endsWith("/")?p:p+"/";
  return p.length<=220&&/^\/(?:[a-z0-9][a-z0-9-]*\/){0,4}$/.test(p)&&!/^\/(?:ops|api|admin|assets|feeds|cdn-cgi)(?:\/|$)/.test(p)?p:null;
}
const isHost=(host,domain)=>host===domain||host.endsWith("."+domain);
export function channelFor(ref,source,ownHost){
  const aliases={fb:"facebook",facebook:"facebook",ig:"instagram",instagram:"instagram",google:"google",bing:"bing",tiktok:"tiktok"};
  if(Object.hasOwn(aliases,source||""))return aliases[source];
  if(!ref)return "direct";
  try{
    const h=new URL(ref).hostname;
    if(h===ownHost||roots.has(h))return "internal";
    if(isHost(h,"facebook.com")||isHost(h,"fb.com")||isHost(h,"fb.me"))return "facebook";
    if(isHost(h,"instagram.com"))return "instagram";
    if(isHost(h,"google.com"))return "google";
    if(isHost(h,"bing.com"))return "bing";
    if(isHost(h,"tiktok.com"))return "tiktok";
  }catch{}
  return "other";
}
export function destination(raw,base){
  try{
    const u=new URL(raw,base),h=u.hostname;
    if(u.protocol==="sms:")return ["contact_sms","sms"];
    if(u.protocol==="tel:")return ["contact_phone","phone"];
    if(u.protocol==="mailto:")return ["contact_email","email"];
    if(!["http:","https:"].includes(u.protocol)||u.username||u.password)return null;
    if(u.origin===new URL(base).origin||roots.has(h)){
      const p=publicPath(u.pathname);if(!p)return null;
      if(u.hash&&u.pathname===new URL(base).pathname&&u.search===new URL(base).search)return ["section_jump","section"];
      return [p.startsWith("/shop/")?"internal_shop":p.startsWith("/guides/")?"internal_guide":"internal_navigation",p];
    }
    if(isHost(h,"ebay.com")){
      const id=u.pathname.match(/^\/itm\/(?:[^/]+\/)?(\d{8,15})\/?$/)?.[1];
      return ["external_other",id?"ebay.com/itm/"+id:h];
    }
    if(isHost(h,"facebook.com")){
      const id=u.pathname.match(/^\/marketplace\/item\/(\d{6,20})\/?$/)?.[1];
      return ["external_other",id?"facebook.com/marketplace/item/"+id:h];
    }
    return [h==="m.me"||isHost(h,"messenger.com")?"contact_messenger":"external_other",h];
  }catch{return null}
}
function start(){
  if(!roots.has(location.hostname)||navigator.globalPrivacyControl||navigator.doNotTrack==="1"||window.doNotTrack==="1")return;
  let page=null, key=null, channel="direct", matched="no", count=0, engaged=false,timer=null;
  const emit=(action,dest="")=>{
    if(!page||count>=40||navigator.globalPrivacyControl||navigator.doNotTrack==="1"||window.doNotTrack==="1")return;
    count++;
    const body=new URLSearchParams({v:"2",page,action,dest,channel,matched});
    try{if(navigator.sendBeacon?.("/api/guide-event",body))return}catch{}
    fetch("/api/guide-event",{method:"POST",body,keepalive:true}).catch(()=>{});
  };
  const stop=()=>{clearTimeout(timer);timer=null};
  const watch=()=>{stop();if(page&&!engaged&&!document.hidden)timer=setTimeout(()=>{engaged=true;emit("engaged")},15000)};
  const loadPage=()=>{
    const next=location.pathname+location.search;
    if(next===key)return;
    const initial=key===null;key=next;
    page=publicPath(location.pathname);stop();count=0;engaged=false;
    matched=document.querySelector("[data-guide-slug]")?.dataset.shopMatch==="yes"?"yes":"no";
    channel=initial?channelFor(document.referrer,new URLSearchParams(location.search).get("utm_source"),location.hostname):"internal";
    emit("page_view");watch();
  };
  document.addEventListener("astro:before-swap",stop);
  document.addEventListener("astro:page-load",loadPage);
  document.addEventListener("visibilitychange",watch);
  document.addEventListener("click",event=>{
    if(!event.isTrusted||!page)return;
    const el=event.target.closest?.("a[href],button[data-tf-action]");
    if(!el)return;
    const custom=el.dataset.tfAction;
    if(el.tagName==="BUTTON"){if(custom==="contact_open")emit(custom,"contact");if(custom==="share_intent")emit(custom,"share");return}
    const result=destination(el.getAttribute("href"),location.href);
    if(!result)return;
    let [action,dest]=result;
    if(custom)action=custom;
    else if(el.closest(".offer-actions")&&page.startsWith("/guides/")){action="guide_seller_cta";if(dest==="section")dest=page}
    else if(el.closest('[aria-label="From the shop"]')&&dest.startsWith("/shop/")&&dest!=="/shop/")action="guide_product";
    else if(action==="external_other"&&el.closest(".tf-comps__item"))action="external_reference";
    else if(action==="external_other"&&page.startsWith("/sales-calendar/"))action="calendar_link";
    emit(action,dest);
  },{capture:true});
  if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",loadPage,{once:true});else loadPage();
}
if(typeof document!=="undefined")start();

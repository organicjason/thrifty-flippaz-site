import {studioBundleReview} from "./studio-bundles.js";
import {BASE,clock,book,hash,validHash,calendarPrior,calendarWeek,requireThat as need} from "./day.js";
import {html} from "./screen.js";
const headers={"Cache-Control":"private,no-store","Referrer-Policy":"no-referrer","X-Robots-Tag":"noindex",
  "X-Content-Type-Options":"nosniff","Content-Security-Policy":"default-src 'none'; img-src 'self' blob:; media-src 'self' blob:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"};
const json=(v,status=200)=>Response.json(v,{status,headers});
const validId=id=>typeof id==="string" && /^[a-z0-9][a-z0-9_-]{0,196}$/i.test(id);
const kinds={item:"shop",sold:"what_sold",comps:"comps",guide:"guide",sales:"sales",film:"film"};

export async function freshJSON(url){
  const r=await fetch(url,{cache:"no-store",headers:{"Cache-Control":"no-cache"},redirect:"manual"});
  need(r.ok,"Cannot refresh live feed");
  return r.json();
}
const liveIDs=async env=>freshJSON(env.SITE+"/feeds/ig-ids.json");
export const photos=(q,slot)=>slot==="story"?[q.story_url||q.image_url]:
  q.images?.length>1?q.images.slice(0,8):[q.image_url];
export function safePhoto(id){
  const u=new URL(id);
  return u.protocol==="https:" && !u.port && !u.username && !u.password &&
    ["thriftyflippaz.com","www.thriftyflippaz.com","i.ebayimg.com"].includes(u.hostname);
}
async function candidates(env){
  const rows=await env.STATE.get("day:films","json")||[];
  return rows.filter(r=>validHash(r.sha)&&r.id==="film-"+r.sha && r.kind==="film" &&
    r.expires>Date.now()+36*3600000 && Number.isSafeInteger(r.size) && r.size>0 && r.size<=64000000);
}
async function loadItem(env,id,ids,films){
  need(validId(id));
  if(id.startsWith("film-")){
    const v=films.find(f=>f.id===id);need(v,"Draft no longer available");return v;
  }
  need(ids.includes(id),"This post is no longer in the live feed");
  const q=await freshJSON(env.SITE+"/feeds/ig/"+id+".json");
  need(q.id===id && Object.hasOwn(kinds,q.kind) && q.kind!=="film" && q.caption?.trim());
  return q;
}
export function receiptBody(r){
  return JSON.stringify({approved_by:r.approved_by,approved_on:r.approved_on,caption:r.caption,
    channel:r.channel,media:r.media.map(m=>[m.id,m.sha256]),purpose:r.purpose,subject:r.subject});
}
export async function approveBatch(env,input){
  const {date,rows}=input;
  need([clock().date,clock(Date.now()+86400000).date].includes(date) && Array.isArray(rows) && rows.length>0 && rows.length<=16);
  const [ids,films,posted]=await Promise.all([liveIDs(env),candidates(env),env.STATE.get("posted","json")]);
  need(posted && typeof posted==="object","Posting history unavailable");
  const jobs=[],seen=new Set();
  let last=360;
  for(const row of rows){
    const {id,minute,targets}=row;
    need(!seen.has(id) && Number.isInteger(minute) && minute-last>=60 && minute<=1320);
    seen.add(id);last=minute;
    need(Array.isArray(targets)&&targets.length&&targets.length<=4 && new Set(targets).size===targets.length);
    const q=await loadItem(env,id,ids,films);
    need(row.revision===await hash(JSON.stringify(q)),"Draft changed. Reload to review it.");
    const video=q.kind==="film";
    for(const target of targets){
      need(/^(instagram|facebook):(story|feed|reel)$/.test(target));
      const [channel,slot]=target.split(":");
      need(slot==="story" || slot===(video?"reel":"feed"));
      const old=posted[id]||{};
      const prior=slot==="story"?(channel==="instagram"?old.story_id:old.fb_story_id):
        (channel==="instagram"?old.media_id:old.fb_id);
      need((!prior||prior==="off")&&!calendarPrior(posted,id,channel,slot),"Already posted. Refresh the day.");
      const media=video?[{id:q.id,sha256:q.sha}]:photos(q,slot).map(url=>({id:url,sha256:row.media[url]}));
      need(media.length && new Set(media.map(x=>x.sha256)).size===media.length &&
        media.every(m=>validHash(m.sha256)&&(video||safePhoto(m.id))),"Wait for all selected media to load.");
      const purpose=kinds[q.kind]+(slot==="feed"?"":"_"+slot);
      const receipt={subject:id,purpose,channel,media,approved_by:"Jay",approved_on:new Date(Date.now()).toISOString().slice(0,10),
        id:[purpose,id,channel].join(":"),caption:slot==="story"?"":q.caption};
      receipt.digest=await hash(receiptBody(receipt));
      jobs.push({minute,channel,slot,receipt,state:"scheduled",revisionHash:row.revision,
        label:q.caption.split("\n")[0].slice(0,85),video:video?q:null});
    }
  }
  const revision=await hash(JSON.stringify([date,jobs]));
  const result=await book(env,"approve",{date,revision,jobs});
  // Same v1 receipt schema as approved_queue.py. The transactional day owns
  // scheduling and revocation. The KV copy is only a compatibility snapshot.
  await env.STATE.put("approved_queue",JSON.stringify({version:1,date,revision,
    approvals:jobs.map(j=>j.receipt)}),{expirationTtl:3*86400});
  return result;
}
export async function movie(env,v,range,head){
  const total=v.size;
  const m=range && /^bytes=(\d+)-(\d*)$/.exec(range);
  let first=m?Number(m[1]):0, last=m&&m[2]?Math.min(Number(m[2]),total-1):total-1;
  if((range&&!m)||first>last) return new Response(null,{status:416,headers:{"Content-Range":"bytes */"+total}});
  const h={...headers,"Content-Type":"video/mp4","Accept-Ranges":"bytes","Content-Length":String(last-first+1)};
  if(m)h["Content-Range"]="bytes "+first+"-"+last+"/"+total;
  const stream=head?null:new ReadableStream({async pull(controller){
    const i=Math.floor(first/8000000);
    const part=await env.STATE.get("film:"+v.sha+":"+i,"arrayBuffer");
    if(!part||await hash(part)!==v.parts[i]){controller.error(new Error("Draft unavailable"));return;}
    const start=first%8000000,count=Math.min(last-first+1,part.byteLength-start);
    if(count<=0){controller.error(new Error("Invalid part"));return;}
    controller.enqueue(new Uint8Array(part,start,count));first+=count;
    if(first>last)controller.close();
  }});
  return new Response(stream,{status:m?206:200,headers:h});
}
export async function review(req,env) {
  const u=new URL(req.url), path=u.pathname, post=req.method==="POST";
  if(u.origin!==BASE) return json({},403);
  if(path==="/day/studio"||path.startsWith("/day/studio/"))return studioBundleReview(req,env);
  if(path==="/day" && req.method==="GET") return new Response(html,{headers:{...headers,"Content-Type":"text/html; charset=utf-8"}});
  if(post && (req.headers.get("Origin")!==BASE || req.headers.get("Content-Type")!=="application/json" ||
     Number(req.headers.get("Content-Length"))>100000))return json({},403);
  const body=post?await req.json():{};
  const key=(req.headers.get("Cookie")||"").match(/(?:^|; *)__Host-tfday=([a-f0-9]{64})(?:;|$)/)?.[1];
  if(post && (path==="/day/pair" || path==="/day/logout")){
    // The device secret stays in a Secure, HTTP-only cookie. Only the
    // non-secret SHA-256 fingerprint appears in an owner-created pairing issue.
    const token=path==="/day/pair"?(key||await hash(crypto.randomUUID()+crypto.randomUUID())):"";
    return Response.json(token?{fingerprint:await hash(token)}:{},{headers:{...headers,
      "Set-Cookie":"__Host-tfday="+token+"; Secure; HttpOnly; SameSite=Strict; Path=/; Max-Age="+(token?15552000:0)}});
  }
  if(path==="/day/transfer" && ["GET","HEAD"].includes(req.method)){
    const params=Object.fromEntries(u.searchParams);
    if(!validHash(params.sha)||!validHash(params.revision)||!/^\d{4}-\d\d-\d\d$/.test(params.date)||
      !/^[a-f0-9-]{36}$/.test(params.claim)||!await book(env,"media",params))return json({},403);
    const v=(await candidates(env)).find(v=>v.sha===params.sha);
    return v?movie(env,v,req.headers.get("range"),req.method==="HEAD"):json({},404);
  }
  if(!key || await hash(key)!==await env.STATE.get("day:owner"))
    return json({error:"This browser is not paired yet."},401);
  if(post && path==="/day/approve")return json(await approveBatch(env,body));
  if(post && path==="/day/stop"){
    need(validHash(body.revision));
    const result=await book(env,"stop",{date:body.date,revision:body.revision});
    need(result,"Refresh this schedule.");
    const prior=await env.STATE.get("approved_queue","json");
    if(prior?.revision===body.revision)await env.STATE.delete("approved_queue");
    return json(result);
  }
  if(req.method!=="GET" && req.method!=="HEAD")return json({},405);
  if(path==="/day/photo"){
    const url=u.searchParams.get("url");need(safePhoto(url));
    const r=await fetch(url,{redirect:"manual",cache:"no-store"});
    if(!r.ok||!/^image\/(jpeg|png|webp)/.test(r.headers.get("content-type")))return json({},404);
    return new Response(r.body,{headers:{...headers,"Content-Type":r.headers.get("content-type")}});
  }
  const films=await candidates(env);
  if(path==="/day/movie"){
    const v=films.find(x=>x.id===u.searchParams.get("id"));
    return v?movie(env,v,req.headers.get("range"),req.method==="HEAD"):json({},404);
  }
  if(path==="/day/item"){
    const q=await loadItem(env,u.searchParams.get("id"),await liveIDs(env),films);
    return json({id:q.id,video:q.kind==="film",caption:q.caption,revision:await hash(JSON.stringify(q)),
      images:q.kind==="film"?[]:photos(q,"feed"),story:q.kind==="film"?null:photos(q,"story")[0]});
  }
  if(path==="/day/list"){
    const now=clock(),date=u.searchParams.get("next")==="1"?clock(Date.now()+86400000).date:now.date;
    const [batch,posted,ids]=await Promise.all([book(env,"view",{date}),env.STATE.get("posted","json"),liveIDs(env)]);
    need(posted && Array.isArray(ids),"Posting history unavailable");
    const other=date===now.date?clock(Date.now()+86400000).date:now.date;
    const reserved=new Set(await book(env,"reserved",{date:other}));
    const weeks=new Set([...reserved].map(calendarWeek).filter(Boolean));
    const eligible=id=>!reserved.has(id)&&!weeks.has(calendarWeek(id))&&!posted[id]?.media_id&&!posted[id]?.fb_id&&!posted[id]?.attempt_at&&!posted[id]?.fb_attempt_at&&
      !calendarPrior(posted,id,"instagram")&&!calendarPrior(posted,id,"facebook");
    const pool=ids.filter(eligible);
    for(const f of films.filter(f=>eligible(f.id)).slice(0,3).reverse())pool.unshift(f.id);
    return json({date,batch,first:date===now.date?Math.max(420,Math.ceil((now.minute+10)/10)*10):420,ids:pool.slice(0,20)});
  }
  return json({},404);
}


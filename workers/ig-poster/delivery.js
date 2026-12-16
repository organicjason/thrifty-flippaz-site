import {clock,hash,IG,PAGE,BASE,book,calendarPrior,previousPace,requireThat as need} from "./day.js";
import {freshJSON,receiptBody} from "./review.js";

const GRAPH="https://graph.facebook.com/v24.0";
const get=async (path,tok)=> {
  const res=await fetch(GRAPH+"/"+path,{headers:{Authorization:"Bearer "+tok},cache:"no-store",redirect:"manual"});
  const data=await res.json();need(res.ok&&!data.error,"Cannot verify destination");return data;
};
const urlFor=j=>BASE+"/day/transfer?"+new URLSearchParams({sha:j.video.sha,date:j.date,revision:j.revision,claim:j.grant});
const context=j=>({date:j.date,revision:j.revision,claim:j.claim});
const match=async (env,job,send=false)=>{
  need(await book(env,send?"send":"guard",context(job)),"No current approval");
};
async function verify(j,page,token,id){
  if(j.channel==="instagram"){
    const data=await get(id+"?fields=id,media_type,permalink",token);
    return {verified:data.id===id&&(j.slot!=="reel"||data.media_type==="VIDEO"),link:data.permalink};
  }
  if(j.video && j.slot==="reel"){
    const data=await get(id+"?fields=status,permalink_url",page.access_token);
    return {verified:data.id===id && data.status?.publishing_phase?.status==="complete",link:data.permalink_url};
  }
  if(j.slot==="story"){
    const data=await get(PAGE+"/stories?fields=id&limit=50",page.access_token);
    return {verified:data.data?.some(r=>r.id===id||id.endsWith("_"+r.id))===true};
  }
  const data=await get(id+"?fields=id,permalink_url",page.access_token);
  return {verified:data.id===id,link:data.permalink_url};
}
async function moviePost(j,page,tok,call,guard){
  const story=j.slot==="story",url=urlFor(j);
  if(j.channel==="instagram"){
    let cid=j.container;
    if(!cid){
      await guard();
      const c=await call(GRAPH+"/"+IG+"/media",{video_url:url,access_token:tok,
        ...(story?{media_type:"STORIES"}:{media_type:"REELS",caption:j.receipt.caption,share_to_feed:"true"})});
      if(!c.id)return {error:c.error};cid=c.id;
    }
    for(let i=0;i<6;i++){
      const data=await get(cid+"?fields=status_code",tok);
      if(data.status_code==="FINISHED"){
        await guard(true);
        return call(GRAPH+"/"+IG+"/media_publish",{creation_id:cid,access_token:tok});
      }
      if(["ERROR","EXPIRED"].includes(data.status_code))return {error:{code:data.status_code}};
      await new Promise(resolve=>setTimeout(resolve,5000));
    }
    return {container:cid,retry:true,reason:"Instagram processing"};
  }
  const path=GRAPH+"/"+PAGE+(story?"/video_stories":"/video_reels");
  const access_token=page.access_token;
  await guard();
  const session=await call(path,{upload_phase:"start",access_token});
  if(!session.video_id || !session.upload_url)return {error:session.error};
  need(new URL(session.upload_url).origin==="https://rupload.facebook.com");
  await guard();
  const upload=await fetch(session.upload_url,{method:"POST",redirect:"manual",
    headers:{Authorization:"OAuth "+access_token,file_url:url}});
  const ack=await upload.json();
  if(!upload.ok || !ack.success)return {error:ack.error};
  await guard(true);
  const finish=await call(path,{access_token,upload_phase:"finish",video_id:session.video_id,
    ...(story?{}:{video_state:"PUBLISHED",description:j.receipt.caption})});
  return finish.success||finish.post_id?{id:finish.post_id||session.video_id}:{error:finish.error};
}
async function duplicates(j,page,tok){
  if(j.slot!=="feed")return false;
  const ig=j.channel==="instagram";
  const recent=await get(ig?IG+"/media?fields=id,caption&limit=15":PAGE+"/posts?fields=id,message&limit=15",ig?tok:page.access_token);
  const head=j.receipt.caption.split("\n")[0].slice(0,60);
  return recent.data.some(x=>(x.caption||x.message||"").startsWith(head));
}
async function attempt(env,j,tools){
  const {call,guardFor,stories,postFacebook,postInstagram}=tools;
  const tok=env.IG_TOKEN;
  const account=await get("me/accounts?fields=id,access_token,instagram_business_account&limit=100",tok);
  const page=account.data.find(p=>p.id===PAGE && p.instagram_business_account?.id===IG);
  need(page?.access_token,"Check linked Meta account");
  if(j.state==="checking")return verify(j,page,tok,j.remote);
  const r=j.receipt, log=[];
  need(r.digest===await hash(receiptBody(r)) && r.approved_by==="Jay" && !r.revoked);
  const posted=await env.STATE.get("posted","json");need(posted);
  const prior=posted[r.subject]||{},ig=j.channel==="instagram";
  const id=j.slot==="story"?(ig?prior.story_id:prior.fb_story_id):(ig?prior.media_id:prior.fb_id);
  if((id&&id!=="off")||calendarPrior(posted,r.subject,j.channel,j.slot)||await duplicates(j,page,tok))return {reason:"Already posted"};
  let result;
  if(j.video){
    const guard=async final=>{
      const films=await env.STATE.get("day:films","json");
      const v=films?.find(v=>v.id===r.subject);
      need(v && await hash(JSON.stringify(v))===j.revisionHash && v.expires>Date.now()+3600000 &&
        v.sha===r.media[0].sha256 && v.id===r.media[0].id,"Video changed or expired");
      await match(env,j,final);
    };
    result=await moviePost(j,page,tok,call,guard);
    if(result.retry)return result;
  }else{
    const q=await freshJSON(env.SITE+"/feeds/ig/"+encodeURIComponent(r.subject)+".json");
    need(q.id===r.subject && await hash(JSON.stringify(q))===j.revisionHash,"Post changed");
    // Pass the exact receipt claimed from the serialized approval queue into the
    // existing poster. Check the authoritative revocation state before each write.
    const gate=await guardFor(env,q,j.channel,j.slot,async()=>{await match(env,j);return [r]});
    need(gate,"Media or approval changed");
    const guard=async final=>{
      if(calendarPrior(await env.STATE.get("posted","json"),r.subject,j.channel,j.slot))throw Error("Already posted");
      if(final)await gate(true);
      await match(env,j,final);
    };
    await gate();
    if(j.slot==="story"&&ig){
      result={id:await stories(q,IG,tok,log,guard)};
    }else if(j.slot==="story"){
      await guard();
      const ph=await call(GRAPH+"/"+PAGE+"/photos",{url:q.story_url||q.image_url,published:"false",access_token:page.access_token});
      if(!ph.id)return {reason:"Facebook declined Story photo"};
      await guard(true);
      result=await call(GRAPH+"/"+PAGE+"/photo_stories",{photo_id:ph.id,access_token:page.access_token});
    }else if(ig){
      const wrote=await postInstagram(q,IG,tok,null,log,guard);
      result={id:wrote?.[0],link:wrote?.[1]};
    }else result=await postFacebook(q,page,guard);
  }
  const remote=result.post_id||result.id;
  if(!remote){
    const code=result.error?.code;
    const pause=[4,17,32,2207051,613].includes(code)||/request limit|restrict certain activity/.test(log.join(" "));
    return {pause,reason:"Meta did not confirm"+(code?" ("+code+")":"")};
  }
  let proof={};
  try{proof=await verify(j,page,tok,remote);}catch{/* Next tick verifies the ID without publishing again. */}
  return {remote,link:result.link,...proof};
}
export function confirmedFilmProof(j,result,remote,now){
  const id=j.receipt?.subject||"",sha=j.receipt?.media?.[0]?.sha256;
  if(result.verified!==true||j.slot!=="reel"||!j.video||!/^film-[a-f0-9]{64}$/.test(id)||
     sha!==id.slice(5)||j.video.sha!==sha||typeof remote!=="string"||!remote)return null;
  return {sha256:sha,remote,at:now};
}
export async function record(env,j,result){
  const posted=await env.STATE.get("posted","json");need(posted);
  const id=j.receipt.subject,rec=posted[id]||{},now=Math.floor(Date.now()/1000);
  const remote=result.remote||j.remote;
  if(j.slot==="story"){
    rec[j.channel==="instagram"?"story_id":"fb_story_id"]=remote;
  }else if(j.channel==="instagram"){
    Object.assign(rec,{media_id:remote,at:rec.at||now,permalink:result.link||rec.permalink||"",
      format:j.video?"reel":j.receipt.media.length>1?"carousel":"photo",via:"cloudflare"});
  }else Object.assign(rec,{fb_id:remote,fb_published_at:rec.fb_published_at||now});
  const proof=confirmedFilmProof(j,result,remote,now);
  if(proof)rec.film_confirmed=proof;
  posted[id]=rec;
  await env.STATE.put("posted",JSON.stringify(posted));
  if(j.slot!=="story"){
    const meta=await env.STATE.get("meta","json")||{};
    await env.STATE.put("meta",JSON.stringify({...meta,next_gap_min:j.gap?j.gap/60000:meta.next_gap_min,last_post_at:now,last_run:{at:now,log:[j.channel+" "+j.slot+" · "+(result.verified?"verified":"awaiting confirmation")]}}));
  }
}
export async function dispatch(env,tools,wait=ms=>new Promise(r=>setTimeout(r,ms))){
  const [meta,posted]=await Promise.all([env.STATE.get("meta","json"),env.STATE.get("posted","json")]);
  const j=await book(env,"claim",{date:clock().date,prior:previousPace(meta,posted)});
  if(!j)return ["No due approved delivery"];
  let result;
  try{if(j.delay)await wait(j.delay*1000);result=await attempt(env,j,tools);}
  catch(e){
    const reason=["Already posted","No current approval","Check linked Meta account","Video changed or expired","Post changed","Media or approval changed","approval or stock changed","media changed"].includes(e.message)?e.message:null;
    result={reason:reason||"Check interrupted",retry:!reason};
  }
  try{
    await book(env,"finish",{...context(j),result});
    if(result.remote||j.remote)await record(env,j,result);
  }finally{await book(env,"paceRelease",{token:j.claim});}
  return [j.channel+" "+j.slot+" · "+(result.verified?"verified":result.reason||"confirming")];
}


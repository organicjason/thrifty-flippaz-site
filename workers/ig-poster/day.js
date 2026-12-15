// The existing poster owns dispatch. One transactional record serializes approval,
// cancellation and per-destination claims across timer invocations and devices.
export const ZONE = "America/Los_Angeles";
export const BASE = "https://tf-ig-poster.thriftyflippaz.workers.dev";
export const PAGE = "1445882415278612", IG = "17841462711395491";
export const clock = (t=Date.now()) => {
  const {year,month,day,hour,minute}=parts(t);
  return {date:[year,month,day].join("-"), minute:Number(hour)*60+Number(minute)};
};
const pacific = new Intl.DateTimeFormat("en-US",{timeZone:ZONE,year:"numeric",month:"2-digit",day:"2-digit",
  hour:"2-digit",minute:"2-digit",hourCycle:"h23"});
function parts(t) {return Object.fromEntries(pacific.formatToParts(t).map(p=>[p.type,p.value]));}
export const hash = async b => Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",
  typeof b==="string"?new TextEncoder().encode(b):b)),x=>x.toString(16).padStart(2,"0")).join("");
export const validHash = s=>typeof s==="string" && /^[a-f0-9]{64}$/.test(s);
export function requireThat(ok,msg="Invalid selection") { if (!ok) throw new Error(msg); }
export function report(batch) {
  if(!batch) return null;
  return {date:batch.date,revision:batch.revision,stopped:!!batch.stopped,rows:batch.jobs.map(j=>({
    label:j.label,minute:j.minute,slot:j.slot,channel:j.channel,state:j.state,reason:j.reason,remote:j.remote,link:j.link
  }))};
}
const reply=(data,status=200)=>Response.json(data??null,{status});
const eligible=(b,j,now)=> b && j && !b.stopped && b.date===now.date && now.minute>=j.minute && now.minute<1380;
export class DayBook {
  constructor(ctx) { this.ctx=ctx; }
  async fetch(req) {
    const op=new URL(req.url).pathname.slice(1), data=await req.json();
    const store=this.ctx.storage;
    return store.transaction(async tx=>{
      const now=clock(), key="day:"+data.date;
      const batch=await tx.get(key);
      if(op==="view") return reply(report(batch));
      if(op==="reserved") return reply(batch && !batch.stopped ?
        [...new Set(batch.jobs.filter(j=>j.state!=="held").map(j=>j.receipt.subject))]:[]);
      if(op==="approve") {
        if(batch?.revision===data.revision) return reply(report(batch));
        if(batch && !batch.stopped) return reply({error:"Day already approved. Refresh before making changes."},409);
        if(!data.jobs.length || data.jobs.some(j=>j.minute<420||j.minute>=1380||
          (now.date===data.date && j.minute<now.minute))) return reply({error:"The first slot has passed. Reload the day."},409);
        const other=await tx.get("day:"+(data.date===now.date?clock(Date.now()+86400000).date:now.date));
        if(other&&!other.stopped&&other.jobs.some(x=>x.state!=="held"&&data.jobs.some(j=>j.receipt.subject===x.receipt.subject)))
          return reply({error:"Already scheduled. Refresh to select different content."},409);
        const next={...data,created:Date.now()};
        if(batch) await tx.put("archive:"+batch.revision,batch);
        await tx.put(key,next);
        return reply(report(next));
      }
      if(!batch) return reply(null);
      if(op==="stop" && batch.revision===data.revision) {
        batch.stopped=true;
        for(const job of batch.jobs) if(["scheduled","preparing","processing"].includes(job.state)) job.state="cancelled";
        await tx.put(key,batch);
        return reply(report(batch));
      }
      if(op==="claim") {
        if(batch.date!==now.date) return reply(null);
        const at=Date.now();
        for(const j of batch.jobs) {
          if(["preparing","sending","checking"].includes(j.state) && at-j.started>15*60000) {
            j.state=j.state==="sending"?"uncertain":j.state==="checking"?"confirming":"scheduled";
            j.reason="Previous attempt interrupted";
          }
        }
        // A missed response after a publish call can never authorize a second publish.
        const throttled=await tx.get("pace")||{};
        const due=
          batch.jobs.find(j=>eligible(batch,j,now) && ["scheduled","processing"].includes(j.state)
            && (j.next||0)<=at && (throttled[j.channel]||0)<=at &&
            (j.slot==="story" || (throttled[j.channel+"Next"]||0)<=at)) ||
          batch.jobs.find(j=>j.state==="confirming" && (j.checks||0)<6);
        if(!due){await tx.put(key,batch);return reply(null);}
        if(due.state!=="confirming" && await tx.get("sent:"+due.receipt.id)) {
          due.state="held"; due.reason="Already attempted";
          await tx.put(key,batch);return reply(null);
        }
        due.state=due.state==="confirming"?"checking":"preparing";
        due.started=at; due.claim=crypto.randomUUID();
        if(due.video && !due.grant){due.grant=crypto.randomUUID();due.granted=at;}
        due.tries=(due.tries||0)+1;
        await tx.put(key,batch);
        return reply({...due,date:batch.date,revision:batch.revision});
      }
      if(data.revision!==batch.revision) return reply(null);
      const j=batch.jobs.find(x=>op==="media"?x.grant&&x.grant===data.claim:x.claim && x.claim===data.claim);
      if(!j) return reply(null);
      if(op==="media") return reply(!!(j.video && j.video.sha===data.sha && j.granted>Date.now()-3600000 &&
        ["preparing","processing","sending","confirming","checking","published"].includes(j.state) && !batch.stopped));
      if(op==="guard" || op==="send"){
        if(!eligible(batch,j,now)||j.state!=="preparing") return reply(false);
        if(op==="send"){
          const sent="sent:"+j.receipt.id;
          if(await tx.get(sent)) return reply(false);
          await tx.put(sent,{revision:batch.revision,at:Date.now()});
          if(j.slot!=="story"){
            const pace=await tx.get("pace")||{};
            pace[j.channel+"Next"]=Date.now()+45*60000;
            await tx.put("pace",pace);
          }
          j.state="sending";await tx.put(key,batch);
        }
        return reply(true);
      }
      if(op!=="finish" || !["preparing","checking","sending"].includes(j.state)) return reply(null);
      const result=data.result;
      if(result.pause) {
        const pace=await tx.get("pace")||{};pace[j.channel]=Date.now()+86400000;await tx.put("pace",pace);
      }
      if(j.state==="sending" && !result.remote) {
        j.state="uncertain"; j.reason="Check Meta before any retry";
      } else if(j.state==="checking"){
        j.checks=(j.checks||0)+1;
        j.state=result.verified?"published":j.checks>=6?"unverified":"confirming";
        if(result.link) j.link=result.link;
        j.reason=result.verified?"":"Awaiting Meta confirmation";
      } else if(result.remote){
        j.remote=result.remote;j.state=result.verified?"published":"confirming";
        j.link=result.link||"";j.reason=result.verified?"":"Awaiting Meta confirmation";
      } else {
        if(result.container) j.container=result.container;
        j.state=result.retry && j.tries<4?"processing":"held";
        j.reason=result.reason||"Approval, media or inventory changed";
        j.next=Date.now()+5*60000;
      }
      await tx.put(key,batch);
      return reply(report(batch));
    });
  }
}
export async function book(env,op,data) {
  const obj=env.DAY.get(env.DAY.idFromName("tf-ig-state"));
  const res=await obj.fetch("https://internal/"+op,{method:"POST",body:JSON.stringify(data)});
  const result=await res.json();
  if(!res.ok) throw new Error(result.error);
  return result;
}

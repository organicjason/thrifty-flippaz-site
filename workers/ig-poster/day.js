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
// Calendar cards have a rolling start date, but represent the same Pacific week.
// Keep the original subject and receipts intact; only the duplicate identity is stable.
export function calendarWeek(id) {
  const m=/^sales-\d{4}-\d{2}-\d{2}-to-(\d{4}-\d{2}-\d{2})$/.exec(id);
  return m ? "sales-week-ending-"+m[1] : null;
}
const subjectKey=id=>calendarWeek(id)||id;
export function calendarPrior(posted,id,channel,slot="feed",otherOnly=false) {
  const week=calendarWeek(id);
  if(!week)return false;
  const ig=channel==="instagram",story=slot==="story";
  return Object.entries(posted||{}).some(([key,r])=>{
    if((otherOnly&&key===id)||calendarWeek(key)!==week||!r)return false;
    const remote=r[story?(ig?"story_id":"fb_story_id"):(ig?"media_id":"fb_id")];
    return !!(remote&&remote!=="off")||(!story&&!!r[ig?"attempt_at":"fb_attempt_at"]);
  });
}
function sentKeys(j) {
  const r=j.receipt,week=calendarWeek(r.subject);
  const keys=["sent:"+r.id];
  if(week)keys.push("sent:"+[r.purpose,week,r.channel].join(":"));
  return keys;
}
async function sentBefore(tx,j) {
  for(const key of sentKeys(j))if(await tx.get(key))return true;
  // Also recognize pre-upgrade DayBook claims under any daily ID that week.
  const r=j.receipt,week=calendarWeek(r.subject);
  if(week){
    const end=week.slice(-10),stamp=Date.parse(end+"T00:00:00Z");
    if(Number.isFinite(stamp))for(let days=0;days<7;days++){
      const from=new Date(stamp-days*86400000).toISOString().slice(0,10);
      if(await tx.get("sent:"+[r.purpose,"sales-"+from+"-to-"+end,r.channel].join(":")))return true;
    }
  }
  return false;
}
export const validHash = s=>typeof s==="string" && /^[a-f0-9]{64}$/.test(s);
export function requireThat(ok,msg="Invalid selection") { if (!ok) throw new Error(msg); }
export function report(batch) {
  if(!batch) return null;
  return {date:batch.date,revision:batch.revision,stopped:!!batch.stopped,rows:batch.jobs.map(j=>({
    label:j.label,minute:j.minute,slot:j.slot,channel:j.channel,state:j.state,reason:j.reason,remote:j.remote,link:j.link
  }))};
}
// Both publisher paths reserve one subject group in the SAME transaction.
export const PACES={A:[55,75],B:[45,60]};
export function postingPace(t=Date.now()){
  const hour=Math.floor(clock(t).minute/60);
  const day=Math.floor((t/1000-8*3600)/86400);
  return (day+(hour>=19||hour<7?1:0))%2===0?"B":"A";
}
const rand=(a,b)=>a+Math.floor(Math.random()*(b-a+1));
export function previousPace(meta,posted){
  const last=Math.max(meta?.last_post_at||0,...Object.values(posted||{}).map(r=>Math.max(r.at||0,r.fb_published_at||0,r.at_last_repost||0)));
  const gap=meta?.next_gap_min;
  return (last+(Number.isFinite(gap)&&gap>=45&&gap<=75?gap:45)*60)*1000;
}
async function groupState(tx,prior){
  const group=await tx.get("groupPace")||{next:Number.isFinite(prior)?prior:0};
  if(group.token&&group.busyUntil<=Date.now()){
    // A crashed/ambiguous writer could have published just before its lease
    // expired. Conservatively wait the full gap from that latest possible time.
    return {subject:group.subject,next:group.check?group.next:Math.max(group.next,group.busyUntil+group.gap)};
  }
  return group;
}
function canStart(group,subject,at,check=false){
  return !(group.busyUntil>at) && (check || group.subject===subject || !(group.next>at));
}
async function groupStart(tx,group,subject,at,token,check=false){
  if(!canStart(group,subject,at,check))return null;
  const companion=group.subject===subject&&group.next>at;
  const delay=check||companion?0:rand(0,540);
  if(!check && clock(at+delay*1000).minute>=1380)return null;
  const gap=check?0:rand(...PACES[postingPace(at+delay*1000)])*60000;
  await tx.put("groupPace",{...group, ...(check?{}:{subject,next:Math.max(group.next||0,at+delay*1000+gap)}),
    token,busyUntil:at+delay*1000+15*60000,gap,check});
  return {token,delay,gap};
}
async function groupRelease(tx,token,at){
  const group=await tx.get("groupPace");
  if(!group||group.token!==token)return false;
  // Reserve the full original randomized gap after even an ambiguous attempt.
  await tx.put("groupPace",{subject:group.subject,next:group.check?group.next:Math.max(group.next,at+group.gap)});
  return true;
}
const reply=(data,status=200)=>Response.json(data??null,{status});
const eligible=(b,j,now)=> b && j && !b.stopped && b.date===now.date && now.minute>=j.minute && now.minute<1380;
export class DayBook {
  constructor(ctx) { this.ctx=ctx; }
  async fetch(req) {
    const op=new URL(req.url).pathname.slice(1), data=await req.json();
    const store=this.ctx.storage;
    return store.transaction(async tx=>{
      // The legacy loop has already checked the exact approved receipt, stock
      // and bytes. Share the same atomic calendar send claim as the day queue.
      if(op==="calendarSend"){
        const r=data.receipt;
        if(!r||!calendarWeek(r.subject)||!["sales","sales_story"].includes(r.purpose)||
           !["instagram","facebook"].includes(r.channel)||
           r.id!==[r.purpose,r.subject,r.channel].join(":"))return reply(false);
        const job={receipt:r};
        if(await sentBefore(tx,job))return reply(false);
        for(const key of sentKeys(job))await tx.put(key,{at:Date.now()});
        return reply(true);
      }
      if(op==="paceRelease")return reply(await groupRelease(tx,data.token,Date.now()));
      if(op==="paceGuard"){
        const group=await tx.get("groupPace"), at=Date.now(), now=clock(at);
        return reply(!!(group?.token===data.token&&group.busyUntil>at&&now.minute>=420&&now.minute<1380));
      }
      if(op==="legacyStart"){
        const at=Date.now(), now=clock(at), subject=typeof data.subject==="string"?subjectKey(data.subject):null;
        if(!subject||now.minute<420||now.minute>=1380)return reply(null);
        // An existing DayBook approval still owns its subject, even tomorrow.
        for(const date of [now.date,clock(at+86400000).date]){
          const b=await tx.get("day:"+date);
          if(b&&!b.stopped&&b.jobs.some(j=>j.state!=="held"&&subjectKey(j.receipt.subject)===subject))return reply(null);
        }
        return reply(await groupStart(tx,await groupState(tx,data.prior),subject,at,crypto.randomUUID()));
      }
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
        if(other&&!other.stopped&&other.jobs.some(x=>x.state!=="held"&&data.jobs.some(j=>subjectKey(j.receipt.subject)===subjectKey(x.receipt.subject))))
          return reply({error:"Already scheduled. Refresh to select different content."},409);
        const group=await tx.get("groupPace");
        if(group?.busyUntil>Date.now()&&data.jobs.some(j=>subjectKey(j.receipt.subject)===group.subject))
          return reply({error:"This item is already being delivered. Refresh."},409);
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
        const group=await groupState(tx,data.prior);
        const due=
          batch.jobs.find(j=>eligible(batch,j,now) && ["scheduled","processing"].includes(j.state)
            && (j.next||0)<=at && (throttled[j.channel]||0)<=at && canStart(group,subjectKey(j.receipt.subject),at) &&
            (j.slot==="story" || (throttled[j.channel+"Next"]||0)<=at)) ||
          batch.jobs.find(j=>j.state==="confirming" && (j.checks||0)<6 && canStart(group,subjectKey(j.receipt.subject),at,true));
        if(!due){await tx.put(key,batch);return reply(null);}
        if(due.state!=="confirming" && await sentBefore(tx,due)) {
          due.state="held"; due.reason="Already attempted";
          await tx.put(key,batch);return reply(null);
        }
        const token=crypto.randomUUID();
        const reservation=await groupStart(tx,group,subjectKey(due.receipt.subject),at,token,due.state==="confirming");
        if(!reservation)return reply(null);
        due.state=due.state==="confirming"?"checking":"preparing";
        due.started=at; due.claim=token;
        if(due.video && !due.grant){due.grant=crypto.randomUUID();due.granted=at;}
        due.tries=(due.tries||0)+1;
        await tx.put(key,batch);
        return reply({...due,date:batch.date,revision:batch.revision,delay:reservation.delay,gap:reservation.gap});
      }
      if(data.revision!==batch.revision) return reply(null);
      const j=batch.jobs.find(x=>op==="media"?x.grant&&x.grant===data.claim:x.claim && x.claim===data.claim);
      if(!j) return reply(null);
      if(op==="media") return reply(!!(j.video && j.video.sha===data.sha && j.granted>Date.now()-3600000 &&
        ["preparing","processing","sending","confirming","checking","published"].includes(j.state) && !batch.stopped));
      if(op==="guard" || op==="send"){
        const group=await tx.get("groupPace");
        if(!eligible(batch,j,now)||j.state!=="preparing"||group?.token!==j.claim||group.busyUntil<=Date.now()) return reply(false);
        if(op==="send"){
          if(await sentBefore(tx,j)) return reply(false);
          for(const sent of sentKeys(j))await tx.put(sent,{revision:batch.revision,at:Date.now()});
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


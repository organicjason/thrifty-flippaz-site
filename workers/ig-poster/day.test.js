import {test} from "node:test";
import assert from "node:assert/strict";
import worker,* as tools from "./index.js";
import {clock,hash,book,BASE,IG,PAGE,DayBook,calendarPrior,calendarWeek} from "./day.js";
import {approveBatch,review,movie} from "./review.js";
import {dispatch as dispatchReal} from "./delivery.js";
const dispatch=(env,tools)=>dispatchReal(env,tools,async()=>{});
const realTime=Date.now, network=globalThis.fetch;
const start=Date.parse("2026-12-15T16:00:00Z");
const item={kind:"item",id:"shirt",caption:"Tag and dimensions",image_url:"https://thriftyflippaz.com/a.jpg",
  story_url:"https://thriftyflippaz.com/b.jpg",images:[]};
function fixture(){
 let now=start; Date.now=()=>now;
 const data=new Map([["posted",{}]]),db=new Map();
 let chain=Promise.resolve();
 const obj=new DayBook({storage:{transaction:fn=>{
   const result=chain.then(()=>fn({get:k=>structuredClone(db.get(k)),put:(k,v)=>db.set(k,structuredClone(v))}));
   chain=result.catch(()=>{});return result;
 }}});
 const env={SITE:"https://local.test",IG_TOKEN:"invalid",DAY:{idFromName:()=>1,get:()=>({fetch:(url,opts)=>obj.fetch(new Request(url,opts))})},
   STATE:{get:async(k,type)=>{const v=structuredClone(data.get(k));return type||v===undefined?v:JSON.stringify(v)},put:async(k,v)=>data.set(k,JSON.parse(v)),delete:async k=>data.delete(k)}};
 const calls=[],active={stock:true,changed:false,ambiguous:false,item,items:null,ids:null,photo:"picture",
   fbPosts:[],fbPostsError:false,fbPhotoError:false};
 globalThis.fetch=async(url,opts={})=>{
    const u=new URL(url),args=Object.fromEntries(opts.body||[]);calls.push([u.pathname,args]);
    if(url.endsWith("ig-ids.json"))return Response.json(active.stock?(active.ids||[active.item.id]):[]);
    if(url.includes("/feeds/ig/")){
      const id=u.pathname.split("/").pop().replace(/\.json$/,"");
      const q=active.items?.[id]||active.item;
      return Response.json(active.changed?{...q,caption:"edited"}:q);
    }
    if(url.endsWith(".jpg"))return new Response(active.photo,{headers:{"content-type":"image/jpeg"}});
    if(u.pathname.endsWith("/me/accounts"))return Response.json({data:[{id:PAGE,instagram_business_account:{id:IG},access_token:"invalid"}]});
    if(u.hostname==="rupload.facebook.com")return Response.json({success:true});
    if(u.pathname.endsWith("/media_publish")&&active.ambiguous)throw Error("lost response");
    if(!opts.method && u.pathname.endsWith("/posts"))return active.fbPostsError
      ? Response.json({error:{message:"lookup unavailable"}},{status:503})
      : Response.json({data:active.fbPosts});
    if(!opts.method && u.pathname.endsWith("/media"))return Response.json({data:[]});
    if(u.pathname.endsWith("/stories"))return Response.json({data:[{id:"401"}]});
    if(u.pathname.endsWith("/media")&&args.access_token)return Response.json({id:"container"});
    if(u.pathname.endsWith("/container"))return Response.json({status_code:"FINISHED"});
    if(args.upload_phase==="start")return Response.json({upload_url:"https://rupload.facebook.com/test",video_id:"401"});
    if(args.upload_phase==="finish")return Response.json({success:true,post_id:"401"});
    if(u.pathname.endsWith("/photos")&&active.fbPhotoError)
      return Response.json({error:{message:"facebook failed"}},{status:500});
    if(args.access_token)return Response.json({id:"401",post_id:"401"});
    if(u.pathname.endsWith("/401"))return Response.json({id:"401",media_type:"VIDEO",status:{publishing_phase:{status:"complete"}}});
    throw Error("Unexpected request");
 };
 const view=()=>book(env,"view",{date:clock().date});
 const row=async(q=item,targets=["instagram:feed"])=>({id:q.id,revision:await hash(JSON.stringify(q)),minute:480,targets,
    media:{[item.image_url]:await hash("picture"),[item.story_url]:await hash("picture")}});
 const approve=async(q,targets)=>approveBatch(env,{date:clock().date,rows:[await row(q,targets)]});
 return {env,calls,active,data,db,view,approve,row,advance:(minutes=10)=>now+=minutes*60000};
}
test.afterEach(()=>{Date.now=realTime;globalThis.fetch=network});
test("no public access to approval, previews or API, no approval from a GET",async()=>{
 const {env,view}=fixture();
 for(const path of ["list","movie","approve","login","transfer"])assert.ok((await worker.fetch(new Request(BASE+"/day/"+path),env)).status>=400);
 assert.equal((await review(new Request(BASE+"/day/login",{method:"POST",body:"{}"}),env)).status,403);
 assert.equal(await view(),null);
});
test("one approval creates four independent deliveries, no replay",async()=>{
 const {env,view,approve,advance,data,calls}=fixture();
 const targets=["instagram:feed","facebook:feed","instagram:story","facebook:story"];
 const approved=await approve(item,targets);
 assert.equal((await approve(item,targets)).revision,approved.revision);
 assert.equal(data.get("approved_queue").approvals.length,4);
 assert.equal(calls.filter(([p])=>p.endsWith("/media_publish")).length,0);
 for(let i=0;i<5;i++){await dispatch(env,tools);advance()}
 assert.deepEqual((await view()).rows.map(x=>x.state),Array(4).fill("published"));
 assert.equal(calls.filter(([p])=>p.endsWith("/media_publish")).length,2);
 assert.equal(data.get("posted").shirt.fb_story_id,"401");
});
test("two slots, second cannot run early or after cancellation",async()=>{
 const {env,view,advance,row,data}=fixture();
 const q={kind:"film",id:"film-"+"a".repeat(64),sha:"a".repeat(64),caption:"Hunt",size:3,expires:start+7*86400000};
 data.set("day:films",[q]);
 const a=await approveBatch(env,{date:clock().date,rows:[await row(),{...await row(q,["instagram:reel"]),minute:540}]});
 await dispatch(env,tools);advance();await dispatch(env,tools);
 assert.equal((await view()).rows[1].state,"scheduled");
 await book(env,"stop",{date:a.date,revision:a.revision});for(let i=0;i<6;i++)advance();
 await dispatch(env,tools); assert.equal((await view()).rows[1].state,"cancelled");
});
test("channels verify Reel and video Story IDs independently",async()=>{
 const {env,view,data,approve,calls,advance}=fixture();
 const q={id:"film-"+"b".repeat(64),sha:"b".repeat(64),caption:"Hunt",kind:"film",size:3,expires:start+7*86400000};
 data.set("day:films",[q]);await approve(q,["instagram:reel","facebook:reel","instagram:story","facebook:story"]);
 for(let i=0;i<4;i++){await dispatch(env,tools);advance()}
 assert.deepEqual((await view()).rows.map(x=>x.state),Array(4).fill("published"));
 assert.equal(calls.filter(([p,a])=>p.endsWith("/video_reels")&&a.upload_phase==="finish").length,1);
 assert.equal(calls.filter(([,a])=>a.media_type==="REELS").length,1);
 assert.ok(calls.find(([,a])=>a.media_type==="STORIES"&&a.video_url));
});
test("changed stock or caption prevents the write",async()=>{
 for(const key of ["stock","changed"]){
   const {env,view,active,approve,calls}=fixture();
   await approve();active[key]=!active[key];await dispatch(env,tools);
   assert.equal((await view()).rows[0].state,"held");
   assert.equal(calls.filter(([p])=>p.endsWith("/media_publish")).length,0);
 }
});
test("ambiguous publication is never repeated",async()=>{
 const {env,active,view,approve,calls,advance}=fixture();await approve();active.ambiguous=true;
 await dispatch(env,tools);advance();await dispatch(env,tools);
 assert.equal((await view()).rows[0].state,"uncertain");
 assert.equal(calls.filter(([p])=>p.endsWith("/media_publish")).length,1);
});
test("owner preview byte ranges are bound to staged hashes",async()=>{
 const {env,data}=fixture();
 const bytes=new TextEncoder().encode("abc");data.set("film:t:0",bytes.buffer);
 const v={sha:"t",parts:[await hash(bytes)],size:3};
 const r=await movie(env,v,"bytes=1-2");assert.equal(r.status,206);assert.equal(await r.text(),"bc");
 assert.equal((await movie(env,v,"bytes=9-10")).status,416);
});
test("the timer respects the owner stop switch; when enabled it still runs the generic poster alongside approved videos",async()=>{
 const {env,calls,data}=fixture();
 const status=await worker.fetch(new Request(BASE+"/ops-publisher-switch"),env);
 const {enabled}=await status.json();
 assert.equal(typeof enabled,"boolean");
 Date.now=()=>Date.parse("2026-12-16T08:00:00Z");   // midnight Pacific: the generic poster reports its hours
 const logs=[],log=console.log;console.log=(...a)=>logs.push(a.join(" "));
 try{
   const bindings=enabled?env:new Proxy({}, {get(){throw Error("paused timer must not access worker bindings")}});
   await worker.scheduled({},bindings,{});
 }finally{console.log=log;}
 if(enabled) assert.match(logs.join("\n"),/outside posting hours/);
 else{
   assert.deepEqual(logs,["paused"]);
   assert.equal(calls.length,0);
   assert.deepEqual(data.get("posted"),{});
 }
});

const oldCalendar="sales-2026-12-14-to-2026-12-20";
const newCalendar="sales-2026-12-15-to-2026-12-20";
const nextCalendar="sales-2026-12-21-to-2026-12-27";
test("calendar identity preserves prior destination IDs and permits next week",()=>{
 const history={[oldCalendar]:{media_id:"123",story_id:"456",fb_story_id:"off"}};
 assert.equal(calendarWeek(oldCalendar),calendarWeek(newCalendar));
 assert.equal(calendarPrior(history,newCalendar,"instagram"),true);
 assert.equal(calendarPrior(history,newCalendar,"instagram","story"),true);
 assert.equal(calendarPrior(history,newCalendar,"facebook"),false);
 assert.equal(calendarPrior(history,newCalendar,"facebook","story"),false);
 assert.equal(calendarPrior(history,nextCalendar,"instagram"),false);
 assert.equal(calendarPrior(history,"shirt","instagram"),false);
 history[oldCalendar].fb_attempt_at=1;
 assert.equal(calendarPrior(history,newCalendar,"facebook"),true);
 assert.equal(calendarPrior(history,oldCalendar,"facebook","feed",true),false);
});
test("day approval and dispatch both reject a previously delivered calendar alias",async()=>{
 const {env,active,approve,data,view,calls}=fixture();
 const q={...item,id:newCalendar,kind:"sales"};active.item=q;
 data.set("posted",{[oldCalendar]:{media_id:"old"}});
 await assert.rejects(approve(q),/Already posted/);
 data.set("posted",{});
 await approve(q);
 data.set("posted",{[oldCalendar]:{media_id:"old"}});
 await dispatch(env,tools);
 assert.equal((await view()).rows[0].state,"held");
 assert.equal(calls.filter(([p])=>p.endsWith("/media_publish")).length,0);
 assert.deepEqual(data.get("posted"),{[oldCalendar]:{media_id:"old"}});
});
test("legacy timer skips both previously posted calendar destinations during posting hours",async()=>{
 const {env,active,approve,data,calls}=fixture();
 const q={...item,id:newCalendar,kind:"sales"};active.item=q;
 await approve(q,["instagram:feed","facebook:feed"]);
 data.set("posted",{[oldCalendar]:{media_id:"ig-old",fb_id:"fb-old"}});

 const logs=[],log=console.log;console.log=(...a)=>logs.push(a.join(" "));
 try{await dispatch(env,tools);logs.push(...await tools.run(env,async()=>{}));}finally{console.log=log;}
 assert.match(logs.join("\n"),/no due routine revision/);
 assert.equal(calls.filter(([p])=>p.endsWith("/media_publish")).length,0);
 assert.deepEqual(data.get("posted"),{[oldCalendar]:{media_id:"ig-old",fb_id:"fb-old"}});
});

test("ambiguous day send cannot reappear under tomorrow's calendar ID",async()=>{
 const {env,active,approve,view,calls}=fixture();
 let q={...item,id:oldCalendar,kind:"sales"};active.item=q;
 await approve(q);active.ambiguous=true;
 await dispatch(env,tools);
 assert.equal((await view()).rows[0].state,"uncertain");
 Date.now=()=>start+86400000;
 q={...q,id:newCalendar};active.item=q;active.ambiguous=false;
 await approve(q);await dispatch(env,tools);
 assert.equal((await view()).rows[0].state,"held");
 assert.equal(calls.filter(([p])=>p.endsWith("/media_publish")).length,1);
});
test("legacy claim and scheduled claim share a weekly lock without changing other destinations",async()=>{
 const {env,active,approve,data,view,calls}=fixture();
 const q={...item,id:newCalendar,kind:"sales"};active.item=q;
 await approve(q);
 const r=data.get("approved_queue").approvals[0];
 const receipt={...r,subject:oldCalendar,id:"sales:"+oldCalendar+":instagram"};
 assert.equal(await book(env,"calendarSend",{receipt}),true);
 assert.equal(await book(env,"calendarSend",{receipt}),false);
 await dispatch(env,tools);
 assert.equal((await view()).rows[0].state,"held");
 assert.equal(calls.filter(([p])=>p.endsWith("/media_publish")).length,0);
 assert.equal(await book(env,"calendarSend",{receipt:{...receipt,channel:"facebook",id:"sales:"+oldCalendar+":facebook"}}),true);
});


test("routine feed posts during posting hours with empty owner queue, preserving companion destinations",async()=>{
 const {env,calls,data}=fixture();
 const log=await tools.run(env,async()=>{});
 assert.ok(data.get("posted").shirt.media_id,log.join(" "));
 assert.ok(data.get("posted").shirt.fb_id);
 assert.ok(data.get("posted").shirt.story_id);
 assert.equal(data.get("posted").shirt.fb_story_id,"off");
 assert.equal(data.get("approved_queue"),undefined);
 assert.ok(calls.some(([p])=>p.endsWith("/media_publish")));
});
test("old shared preclaim recovers the Facebook companion exactly once",async()=>{
 const {env,calls,data}=fixture();
 const old=Math.floor(Date.now()/1000)-600;
 data.set("posted",{shirt:{attempt_at:old,fb_attempt_at:old,media_id:"ig-existing",
   permalink:"https://instagram.test/existing",story_id:"story-existing"}});
 const log=await tools.run(env,async()=>{});
 const rec=data.get("posted").shirt;
 assert.equal(rec.media_id,"ig-existing");
 assert.equal(rec.fb_id,"401",log.join(" "));
 assert.equal(rec.fb_story_id,"off");
 assert.ok(rec.fb_attempt_at>old);
 assert.equal(calls.filter(([p])=>p.endsWith("/photos")).length,1);
 assert.equal(calls.filter(([p])=>p.endsWith("/media_publish")).length,0);
});
test("old shared preclaim adopts a matching live Facebook post without writing",async()=>{
 const {env,calls,data,active}=fixture();
 const old=Math.floor(Date.now()/1000)-600;
 data.set("posted",{shirt:{attempt_at:old,fb_attempt_at:old,media_id:"ig-existing",
   permalink:"https://instagram.test/existing",story_id:"story-existing"}});
 active.fbPosts=[{id:"fb-existing",message:item.caption+"\n\nAlready live"}];
 const log=await tools.run(env,async()=>{});
 const rec=data.get("posted").shirt;
 assert.equal(rec.fb_id,"fb-existing",log.join(" "));
 assert.equal(rec.fb_story_id,"skipped (found live)");
 assert.equal(calls.filter(([p,a])=>p.endsWith("/photos")&&a.access_token).length,0);
});
test("old shared preclaim holds when Facebook lookup cannot confirm a miss",async()=>{
 const {env,calls,data,active}=fixture();
 const old=Math.floor(Date.now()/1000)-600;
 data.set("posted",{shirt:{attempt_at:old,fb_attempt_at:old,media_id:"ig-existing",
   permalink:"https://instagram.test/existing",story_id:"story-existing"}});
 active.fbPostsError=true;
 const log=await tools.run(env,async()=>{});
 assert.match(log.join(" "),/recovery held/);
 assert.equal(data.get("posted").shirt.fb_id,undefined);
 assert.equal(data.get("posted").shirt.fb_recovery_after,Math.floor(Date.now()/1000)+2*3600);
 assert.equal(calls.filter(([p,a])=>p.endsWith("/photos")&&a.access_token).length,0);
});
test("an unavailable legacy Facebook lookup defers that item so the next subject advances",async()=>{
 const {env,calls,data,active,advance}=fixture();
 const old=Math.floor(Date.now()/1000)-600;
 const boots={...item,id:"boots",caption:"Boots and dimensions"};
 active.ids=["shirt","boots"];
 active.items={shirt:item,boots};
 active.fbPostsError=true;
 data.set("posted",{shirt:{attempt_at:old,fb_attempt_at:old,media_id:"ig-existing",
   permalink:"https://instagram.test/existing",story_id:"story-existing"}});

 let log=await tools.run(env,async()=>{});
 assert.match(log.join(" "),/facebook recovery held/);
 assert.equal(data.get("posted").boots,undefined);
 const retryAt=data.get("posted").shirt.fb_recovery_after;

 advance(80);
 log=await tools.run(env,async()=>{});
 assert.match(log.join(" "),/item: boots/);
 assert.ok(data.get("posted").boots.media_id,log.join(" "));
 assert.equal(data.get("posted").shirt.fb_id,undefined);

 advance(80);
 log=await tools.run(env,async()=>{});
 assert.ok(Math.floor(Date.now()/1000)>retryAt);
 assert.match(log.join(" "),/item: shirt/);
 assert.match(log.join(" "),/facebook recovery held/);
 assert.equal(data.get("posted").shirt.fb_id,undefined);
 assert.equal(calls.filter(([p,a])=>p.endsWith("/photos")&&a.access_token).length,1);
});
test("a fresh failed Facebook claim cannot masquerade as an old shared preclaim",async()=>{
 const {env,calls,data,active,advance}=fixture();
 active.fbPhotoError=true;
 let log=await tools.run(env,async()=>{});
 let rec=data.get("posted").shirt;
 assert.equal(rec.fb_claim,"local",log.join(" "));
 assert.ok(rec.fb_attempt_at);
 assert.equal(rec.fb_id,undefined);
 assert.equal(calls.filter(([p,a])=>p.endsWith("/photos")&&a.access_token).length,1);
 active.fbPhotoError=false;advance(120);
 log=await tools.run(env,async()=>{});
 assert.match(log.join(" "),/no due routine revision/);
 rec=data.get("posted").shirt;
 assert.equal(rec.fb_id,undefined);
 assert.equal(calls.filter(([p,a])=>p.endsWith("/photos")&&a.access_token).length,1);
});
test("a genuine recent Facebook attempt keeps the anti-hammer hold",async()=>{
 const {env,calls,data}=fixture();
 const now=Math.floor(Date.now()/1000);
 data.set("posted",{shirt:{attempt_at:now-1200,fb_attempt_at:now-600,media_id:"ig-existing",
   permalink:"https://instagram.test/existing",story_id:"story-existing"}});
 const log=await tools.run(env,async()=>{});
 assert.match(log.join(" "),/no due routine revision/);
 assert.equal(data.get("posted").shirt.fb_id,undefined);
 assert.equal(calls.filter(([p])=>p.endsWith("/photos")).length,0);
});
test("future DayBook receipt cannot authorize or be consumed as routine content",async()=>{
 const {env,calls,row,data}=fixture();
 await approveBatch(env,{date:clock(Date.now()+86400000).date,rows:[await row()]});
 const log=await tools.run(env,async()=>{});
 assert.match(log.join(" "),/no due routine revision/);
 assert.equal(calls.filter(([p])=>p.endsWith("/media_publish")).length,0);
 assert.deepEqual(data.get("posted"),{});
});
test("both paths share the subject lock and randomized group gap; same-item companions allowed",async()=>{
 const {env,data,view,approve,advance,db,calls}=fixture();
 const q={id:"film-"+"c".repeat(64),sha:"c".repeat(64),caption:"Hunt",kind:"film",size:3,expires:start+7*86400000};
 data.set("day:films",[q]);await approve(q,["instagram:reel","instagram:story"]);
 const a=await book(env,"legacyStart",{subject:"shirt",prior:0});
 assert.ok(a.delay>=0&&a.delay<=540);assert.ok(a.gap>=45*60000&&a.gap<=75*60000);
 assert.equal(await book(env,"legacyStart",{subject:"other",prior:0}),null);
 await dispatch(env,tools);assert.equal((await view()).rows[0].state,"scheduled");
 await book(env,"paceRelease",{token:a.token});
 const before=db.get("groupPace").next;
 await dispatch(env,tools);assert.equal((await view()).rows[0].state,"scheduled");
 Date.now=()=>before-1;assert.equal(await book(env,"legacyStart",{subject:"other",prior:0}),null);
 Date.now=()=>before+1;await dispatch(env,tools);
 assert.equal((await view()).rows[0].state,"published");
 assert.equal(await book(env,"legacyStart",{subject:"shirt",prior:0}),null);
 Date.now=()=>before+600000;await dispatch(env,tools);
 assert.equal((await view()).rows[1].state,"published");
 assert.equal(await book(env,"legacyStart",{subject:"other",prior:0}),null);
});
test("overlapping legacy starts serialize atomically and last pre-deploy post seeds gap",async()=>{
 const {env}=fixture();
 const prior=Date.now()+45*60000;
 assert.equal(await book(env,"legacyStart",{subject:"shirt",prior}),null);
 Date.now=()=>prior;
 const starts=await Promise.all([book(env,"legacyStart",{subject:"shirt",prior}),book(env,"legacyStart",{subject:"other",prior})]);
 assert.equal(starts.filter(Boolean).length,1);
});
test("routine gate rejects private video, stale stock and replaced image bytes",async()=>{
 const {env,active}=fixture();
 assert.equal(await tools.routineGuard(env,{...item,kind:"film"},"instagram","feed"),null);
 const guard=await tools.routineGuard(env,item,"instagram","feed");
 assert.ok(guard);
 active.stock=false;await assert.rejects(guard(true),/stock changed/);
 active.stock=true;active.photo="changed";await assert.rejects(guard(true),/media changed/);
 assert.equal(await tools.routineGuard(env,item,"facebook","story"),null);
});

test("normal routine run then approved video cannot start until prior group gap, and vice versa",async()=>{
 const {env,data,approve,view,db}=fixture();
 const q={id:"film-"+"d".repeat(64),sha:"d".repeat(64),caption:"Hunt",kind:"film",size:3,expires:start+7*86400000};
 data.set("day:films",[q]);await approve(q,["instagram:reel"]);
 await tools.run(env,async()=>{});
 assert.ok(data.get("posted").shirt.media_id);
 await dispatch(env,tools);assert.equal((await view()).rows[0].state,"scheduled");
 const next=db.get("groupPace").next;
 Date.now=()=>next+1;
 await dispatch(env,tools);assert.equal((await view()).rows[0].state,"published");
 assert.equal(await book(env,"legacyStart",{subject:"third",prior:0}),null);
});
test("interrupted writer holds through a full gap after lease expiration",async()=>{
 const {env,db}=fixture();
 const a=await book(env,"legacyStart",{subject:"shirt",prior:0});
 const group=db.get("groupPace");
 Date.now=()=>group.busyUntil+1;
 assert.equal(await book(env,"legacyStart",{subject:"other",prior:0}),null);
 Date.now=()=>group.busyUntil+a.gap+1;
 assert.ok(await book(env,"legacyStart",{subject:"other",prior:0}));
});


test("stale guide backlog cannot flood either feed; unrelated fresh inventory advances",async()=>{
 const {env,active,data,calls}=fixture();
 const t=Math.floor(Date.now()/1000)-7200;
 const guide=id=>({...item,id,kind:"guide",category:"guide",caption:id});
 active.items={"guide-next":guide("guide-next"),"guide-next2":guide("guide-next2"),shirt:{...item,category:"clothes"}};
 active.ids=["guide-next","guide-next2","shirt"];
 const history=Object.fromEntries(Array.from({length:9},(_,i)=>["guide-old-"+i,{category:"guide",media_id:"ig-"+i,fb_id:"fb-"+i,at:t+i}]));
 data.set("posted",history);
 const log=await tools.run(env,async()=>{});
 assert.match(log.join(" "),/item: shirt/);
 assert.ok(data.get("posted").shirt.media_id,log.join(" "));
 assert.ok(data.get("posted").shirt.fb_id,log.join(" "));
 assert.equal(data.get("posted")["guide-next"],undefined);
 assert.equal(data.get("posted")["guide-next2"],undefined);
 assert.ok(!calls.some(([p])=>p.includes("/feeds/ig/guide-next")));
});
test("one new guide uses its slot on each feed, second guide idles even with stale queue",async()=>{
 const {env,active,data,calls,advance}=fixture();
 const t=Math.floor(Date.now()/1000)-7200;
 const guide=id=>({...item,id,kind:"guide",category:"guide",caption:id});
 active.items={"guide-first":guide("guide-first"),"guide-second":guide("guide-second")};
 active.ids=["guide-first","guide-second"];
 data.set("posted",Object.fromEntries(Array.from({length:5},(_,i)=>["diverse-"+i,{category:"clothes",media_id:"ig-"+i,fb_id:"fb-"+i,at:t+i,fb_published_at:t+i}])));
 let log=await tools.run(env,async()=>{});
 assert.ok(data.get("posted")["guide-first"].media_id,log.join(" "));
 assert.ok(data.get("posted")["guide-first"].fb_id,log.join(" "));
 const writes=calls.filter(([p])=>p.endsWith("/media_publish")).length;
 advance(80);
 log=await tools.run(env,async()=>{});
 assert.match(log.join(" "),/no due routine revision/);
 assert.equal(data.get("posted")["guide-second"],undefined);
 assert.equal(calls.filter(([p])=>p.endsWith("/media_publish")).length,writes);
});
test("a guide companion is held on the destination without credit, even if the other already received it",async()=>{
 const {env,active,data}=fixture();
 const t=Math.floor(Date.now()/1000)-7200;
 const q={...item,id:"guide-delayed",kind:"guide",category:"guide"};
 active.item=q;active.ids=[q.id];
 data.set("posted",{[q.id]:{category:"guide",media_id:"old-ig",at:t,story_id:"story"}, "guide-fb-last":{category:"guide",fb_id:"last-fb",fb_published_at:t+1}});
 const log=await tools.run(env,async()=>{});
 assert.match(log.join(" "),/no due routine revision/);
 assert.equal(data.get("posted")[q.id].fb_id,undefined);
});
test("recheck guide credit immediately before a final irreversible write",async()=>{
 const {env,active,data}=fixture();
 const t=Math.floor(Date.now()/1000)-7200;
 const q={...item,id:"guide-current",kind:"guide",category:"guide"};
 active.item=q;active.ids=[q.id];
 const p=Object.fromEntries(Array.from({length:5},(_,i)=>["diverse-"+i,{category:"clothes",media_id:"ig-"+i,at:t+i}]));
 data.set("posted",p);
 const guard=await tools.routineGuard(env,q,"instagram","feed");
 assert.ok(guard);
 data.set("posted",{...p,"guide-recent":{category:"guide",media_id:"posted-now",at:t+6}});
 await assert.rejects(guard(true),/approval or stock changed/);
});

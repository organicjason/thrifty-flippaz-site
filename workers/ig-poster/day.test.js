import {test} from "node:test";
import assert from "node:assert/strict";
import worker,* as tools from "./index.js";
import {clock,hash,book,BASE,IG,PAGE,DayBook} from "./day.js";
import {approveBatch,review,movie} from "./review.js";
import {dispatch} from "./delivery.js";
const realTime=Date.now, network=globalThis.fetch;
const start=Date.parse("2026-12-15T16:00:00Z");
const item={kind:"item",id:"shirt",caption:"Tag and dimensions",image_url:"https://thriftyflippaz.com/a.jpg",
  story_url:"https://thriftyflippaz.com/b.jpg",images:[]};
function fixture(){
 let now=start; Date.now=()=>now;
 const data=new Map([["posted",{}]]),db=new Map();
 const obj=new DayBook({storage:{transaction:async fn=>fn({get:k=>structuredClone(db.get(k)),put:(k,v)=>db.set(k,structuredClone(v))})}});
 const env={SITE:"https://local.test",IG_TOKEN:"invalid",DAY:{idFromName:()=>1,get:()=>({fetch:(url,opts)=>obj.fetch(new Request(url,opts))})},
   STATE:{get:async k=>structuredClone(data.get(k)),put:async(k,v)=>data.set(k,JSON.parse(v)),delete:async k=>data.delete(k)}};
 const calls=[],active={stock:true,changed:false,ambiguous:false};
 globalThis.fetch=async(url,opts={})=>{
    const u=new URL(url),args=Object.fromEntries(opts.body||[]);calls.push([u.pathname,args]);
    if(url.endsWith("ig-ids.json"))return Response.json(active.stock?[item.id]:[]);
    if(url.includes("/feeds/ig/"))return Response.json(active.changed?{...item,caption:"edited"}:item);
    if(url.endsWith(".jpg"))return new Response("picture",{headers:{"content-type":"image/jpeg"}});
    if(u.pathname.endsWith("/me/accounts"))return Response.json({data:[{id:PAGE,instagram_business_account:{id:IG},access_token:"invalid"}]});
    if(u.hostname==="rupload.facebook.com")return Response.json({success:true});
    if(u.pathname.endsWith("/media_publish")&&active.ambiguous)throw Error("lost response");
    if(!opts.method && /\/(media|posts)$/.test(u.pathname))return Response.json({data:[]});
    if(u.pathname.endsWith("/stories"))return Response.json({data:[{id:"401"}]});
    if(u.pathname.endsWith("/media")&&args.access_token)return Response.json({id:"container"});
    if(u.pathname.endsWith("/container"))return Response.json({status_code:"FINISHED"});
    if(args.upload_phase==="start")return Response.json({upload_url:"https://rupload.facebook.com/test",video_id:"401"});
    if(args.upload_phase==="finish")return Response.json({success:true,post_id:"401"});
    if(args.access_token)return Response.json({id:"401",post_id:"401"});
    if(u.pathname.endsWith("/401"))return Response.json({id:"401",media_type:"VIDEO",status:{publishing_phase:{status:"complete"}}});
    throw Error("Unexpected request");
 };
 const view=()=>book(env,"view",{date:clock().date});
 const row=async(q=item,targets=["instagram:feed"])=>({id:q.id,revision:await hash(JSON.stringify(q)),minute:480,targets,
    media:{[item.image_url]:await hash("picture"),[item.story_url]:await hash("picture")}});
 const approve=async(q,targets)=>approveBatch(env,{date:clock().date,rows:[await row(q,targets)]});
 return {env,calls,active,data,view,approve,row,advance:()=>now+=600000};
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
test("the timer still runs the automatic generic poster alongside approved videos",async()=>{
 const {env}=fixture();
 Date.now=()=>Date.parse("2026-12-16T08:00:00Z");   // midnight Pacific: the generic poster reports its hours
 const logs=[],log=console.log;console.log=(...a)=>logs.push(a.join(" "));
 try{await worker.scheduled({},env,{});}finally{console.log=log;}
 assert.match(logs.join("\n"),/outside posting hours/);
});

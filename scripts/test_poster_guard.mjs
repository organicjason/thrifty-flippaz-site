// Exercise the production gate with in-memory responses. No Meta endpoint or live credentials.
import {readFileSync} from "node:fs";
import assert from "node:assert/strict";
const code=readFileSync(new URL("../workers/ig-poster/index.js",import.meta.url),"utf8");
const {guardFor,sha}=await import("data:text/javascript;base64,"+Buffer.from(code+"\nexport {guardFor,sha}").toString("base64"));
const item={id:"sample",kind:"item",caption:"A coat. #local",image_url:"https://example.invalid/cover"};
let stock=true, current=item, bytes="one", queue=[];
const env={SITE:"https://example.invalid",STATE:{get:async()=>({version:1,approvals:queue})}};
globalThis.fetch=async(url,init)=>{
  assert.equal(init.cache,"no-store");
  assert.equal(init.method,undefined);
  if(url===item.image_url) return new Response(bytes,{headers:{"Content-Type":"image/jpeg"}});
  if(url.endsWith("ig-ids.json")) return Response.json(stock?[item.id]:[]);
  if(url.endsWith("sample.json")) return Response.json(current);
  throw Error("no external requests");
};
for(const channel of ["instagram","facebook"]) for(const slot of ["feed","repost","story"]) {
  const purpose=slot==="feed"?"shop":"shop_"+slot;
  const guard=()=>guardFor(env,item,channel,slot);
  assert.equal(await guard(),null);
  const media=[[item.image_url,await sha(new TextEncoder().encode(bytes))]];
  const body={approved_by:"Jay",approved_on:new Date().toISOString().slice(0,10),caption:slot==="story"?"":item.caption,channel,media,purpose,subject:item.id};
  queue=[{...body,id:purpose+":"+item.id+":"+channel,media:[{id:item.image_url,sha256:media[0][1]}],
    digest:await sha(new TextEncoder().encode(JSON.stringify(body)))}];
  const check=await guard();
  await check(true);
  stock=false;
  await assert.rejects(check(true),/stock changed/);
  stock=true;
  current={...item,caption:"Changed #tags"};
  await assert.rejects(check(true),/stock changed/);
  current=item;
  bytes="changed";
  await assert.rejects(check(true),/media changed/);
  bytes="one";
  queue=[];
  await assert.rejects(check(true),/approval/);
}
console.log("Verified both channels across feed, repost and story against revocation, sold items, edits and swapped bytes");

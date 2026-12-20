import test from "node:test";
import assert from "node:assert/strict";
import {admitted, privateRoute} from "./access.js";
import {webcrypto} from "node:crypto";

test("unconfigured routes stay private and do not touch stored data",async()=>{
 const h=privateRoute(()=>assert.fail());
 for(const path of ["/ops","/api/ops-live"]) {
   const r=await h({request:new Request("https://example.org"+path),env:{}});
   assert.equal(r.status,403);assert.match(r.headers.get("cache-control"),/no-store/);
 }
});
test("requires an unexpired signed Access assertion for the configured application",async()=>{
 const pair=await webcrypto.subtle.generateKey({name:"RSASSA-PKCS1-v1_5",modulusLength:2048,publicExponent:new Uint8Array([1,0,1]),hash:"SHA-256"},true,["sign","verify"]);
 const jwk={...await webcrypto.subtle.exportKey("jwk",pair.publicKey),kid:"test"};
 const env={OPS_ACCESS_ISSUER:"https://demo.cloudflareaccess.com",OPS_ACCESS_AUD:"dashboard"};
 const keys=async()=>Response.json({keys:[jwk]});
 const token=async(claims)=>{
   const enc=v=>Buffer.from(JSON.stringify(v)).toString("base64url");
   const payload=enc({alg:"RS256",kid:"test"})+"."+enc(claims);
   const sig=await webcrypto.subtle.sign("RSASSA-PKCS1-v1_5",pair.privateKey,Buffer.from(payload));
   return new Request("https://example.org/ops",{headers:{"Cf-Access-Jwt-Assertion":payload+"."+Buffer.from(sig).toString("base64url")}});
 };
 const claims={iss:env.OPS_ACCESS_ISSUER,aud:["dashboard"],exp:Date.now()/1000+60};
 assert.equal(await admitted(await token(claims),env,keys),true);
 for(const patch of [{exp:0},{aud:["another"]},{iss:"https://other.cloudflareaccess.com"}])
   assert.equal(await admitted(await token({...claims,...patch}),env,keys),false);
});

test("anonymous guide telemetry records view and match but never counts a CTA as an inquiry",async()=>{
 const {onRequest}=await import("../functions/api/guide-event.js");
 const records=[];
 const env={GUIDE_EVENTS:{writeDataPoint:r=>records.push(r)}};
 const origin="https://thriftyflippaz.com";
 const send=async(type,originHeader=origin)=>{
   const body=new URLSearchParams({slug:"denim",type,matched:"no"}).toString();
   return onRequest({env,request:new Request(origin+"/api/guide-event",{method:"POST",headers:{Origin:originHeader,Referer:origin+"/guides/denim/","Content-Type":"application/x-www-form-urlencoded","Content-Length":String(body.length)},body})});
 };
 assert.equal((await send("view")).status,204);
 assert.equal((await send("seller_cta")).status,204);
 assert.equal((await send("inquiry")).status,400);
 assert.equal((await send("view","https://unrelated.example")).status,403);
 assert.deepEqual(records.map(r=>r.blobs.slice(0,3)),[["denim","view","no"],["denim","seller_cta","no"]]);
});


test("outbound events are bounded, privacy-preserving and QA-separated",async()=>{
 const {onRequest}=await import("../functions/api/guide-event.js");
 const records=[], env={GUIDE_EVENTS:{writeDataPoint:r=>records.push(r)}}, origin="https://thriftyflippaz.com";
 const make=(payload,ref=origin+"/shop/example/",headers={})=>new Request(origin+"/api/guide-event",{
  method:"POST",headers:{Origin:origin,Referer:ref,"Content-Type":"application/x-www-form-urlencoded",...headers},
  body:new URLSearchParams(payload)});
 const normal={type:"outbound",platform:"ebay",source:"/shop/example/"};
 assert.equal((await onRequest({request:make(normal),env})).status,204); // no Content-Length works, bounded stream
 assert.deepEqual(records[0].blobs,["/shop/example/","outbound","no","ebay","/shop/example/",""]);
 const test="tfqa-abcdef1234567890";
 assert.equal((await onRequest({request:make({...normal,test},origin+"/shop/example/?tf_analytics_test="+test),env})).status,204);
 assert.deepEqual(records[1].blobs.slice(1),["qa_outbound","no","ebay","/shop/example/",test]);
 assert.equal((await onRequest({request:make({...normal,test}),env})).status,400);
 assert.equal((await onRequest({request:make({...normal,platform:"unknown"}),env})).status,400);
 assert.equal((await onRequest({request:make({...normal,source:"/shop/wrong/"}),env})).status,400);
 assert.equal((await onRequest({request:make({...normal,junk:"x".repeat(600)}),env})).status,413);
 assert.equal((await onRequest({request:make(normal,origin+"/ops/"),env})).status,400);
 assert.equal((await onRequest({request:make(normal,origin+"/shop/example/",{"Sec-GPC":"1"}),env})).status,204);
 assert.equal((await onRequest({request:make(normal),env:{}})).status,503);
 assert.equal(records.length,2);
});
test("delegated browser telemetry handles Astro navigation and marketplace destinations once",async()=>{
 const {installTelemetry,marketplaceFor}=await import("../public/guide-events.js");
 assert.equal(marketplaceFor("https://www.facebook.com/marketplace/item/123","https://thriftyflippaz.com"),"facebook_marketplace");
 assert.equal(marketplaceFor("https://www.facebook.com/thriftyflippaz","https://thriftyflippaz.com"),"");
 assert.equal(marketplaceFor("https://www.depop.com/shop/test/","https://thriftyflippaz.com"),"depop");
 assert.equal(marketplaceFor("https://ebay.com.evil.example/","https://thriftyflippaz.com"),"");
 const listeners={},events=[],loc={origin:"https://thriftyflippaz.com",href:"https://thriftyflippaz.com/guides/denim/",pathname:"/guides/denim/"};
 const guide={dataset:{guideSlug:"denim",shopMatch:"yes"}};
 let current=guide;
 const doc={querySelector:()=>current,addEventListener:(type,fn)=>listeners[type]=fn};
 const nav={sendBeacon:(url,body)=>{assert.equal(url,"/api/guide-event");events.push(Object.fromEntries(body));return true;}};
 installTelemetry(doc,loc,nav);
 listeners["astro:page-load"]();assert.equal(events.length,1);
 current=null;loc.href="https://thriftyflippaz.com/shop/test/?tf_analytics_test=tfqa-abcdef1234567890";loc.pathname="/shop/test/";
 listeners["astro:page-load"]();
 const a={getAttribute:()=> "https://www.ebay.com/itm/123",closest:()=>null};
 listeners.click({type:"click",isTrusted:true,button:0,target:{closest:()=>a}});
 assert.deepEqual(events[1],{type:"outbound",platform:"ebay",source:"/shop/test/",test:"tfqa-abcdef1234567890"});
 listeners.click({type:"click",isTrusted:false,button:0,target:{closest:()=>a}});assert.equal(events.length,2);
 nav.globalPrivacyControl=true;listeners.click({type:"click",isTrusted:true,button:0,target:{closest:()=>a}});assert.equal(events.length,2);
});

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
 assert.deepEqual(records.map(r=>r.blobs),[["denim","view","no"],["denim","seller_cta","no"]]);
});

test("v2 captures page and marketplace intent without query strings or contacts",async()=>{
 const {onRequest}=await import("../functions/api/guide-event.js");
 const {destination,channelFor,publicPath}=await import("../public/guide-events.js");
 const origin="https://thriftyflippaz.com", records=[];
 const env={GUIDE_EVENTS:{writeDataPoint:r=>records.push(r)}};
 const send=(patch={},headers={},scope=env)=> {
  const body=new URLSearchParams({v:"2",page:"/shop/coat/",action:"buy_ebay",dest:"ebay.com/itm/123456789012",channel:"facebook",matched:"no",...patch});
  return onRequest({env:scope,request:new Request(origin+"/api/guide-event",{method:"POST",headers:{Origin:origin,Referer:origin+"/shop/coat/?private=secret","Content-Type":"application/x-www-form-urlencoded",...headers},body})});
 };
 assert.equal((await send()).status,204);
 assert.deepEqual(records[0].blobs,["","buy_ebay","no","/shop/coat/","buy_ebay","ebay.com/itm/123456789012","facebook","v2"]);
 assert.equal((await send({action:"page_view",dest:""})).status,204);
 assert.equal((await send({action:"buy_sms",dest:"sms"})).status,204);
 assert.equal((await send({action:"buy_sms",dest:"sms:+15551234567?body=secret"})).status,400);
 assert.equal((await send({dest:"ebay.com/itm/123456789012?secret=1"})).status,400);
 assert.equal((await send({page:"/other/"})).status,400);
 assert.equal((await send({action:"sale"})).status,400);
 assert.equal((await send({},{"Sec-GPC":"1"})).status,204);
 assert.equal((await send({},{"DNT":"1"})).status,204);
 assert.equal((await send({}, {},{})).status,503);
 assert.equal(records.length,3);
 assert.equal(publicPath("/ops/private"),null);
 assert.equal(publicPath("/shop/coat"),"/shop/coat/");
 assert.deepEqual(destination("sms:+15551234567?body=secret",origin),["contact_sms","sms"]);
 assert.deepEqual(destination("https://www.ebay.com/itm/title/123456789012?secret=1",origin),["external_other","ebay.com/itm/123456789012"]);
 assert.deepEqual(destination("https://other.example/private?secret=x#x",origin),["external_other","other.example"]);
 assert.deepEqual(destination("/shop/coat/?category=secret",origin),["internal_shop","/shop/coat/"]);
 assert.equal(channelFor("https://l.facebook.com/x",null,"thriftyflippaz.com"),"facebook");
 assert.equal(channelFor("", "secret-value","thriftyflippaz.com"),"direct");
});

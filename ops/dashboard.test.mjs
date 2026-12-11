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

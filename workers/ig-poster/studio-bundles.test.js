import test from "node:test";
import assert from "node:assert/strict";
import {phonePicker} from "./studio-upload.js";
import {readFileSync,writeFileSync} from "node:fs";
import path from "node:path";
import {studioBundleReview,confirmSheet} from "./studio-bundles.js";
const base="https://tf-ig-poster.thriftyflippaz.workers.dev";
const key="a".repeat(64), date="2026-12-15", revision="b".repeat(64);
const A="c".repeat(64),B="d".repeat(64),C="e".repeat(64);
const hash=async s=>Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",new TextEncoder().encode(s))),n=>n.toString(16).padStart(2,"0")).join("");
const sheet={version:1,date,revision,rows:[{number:1,sha:A,captured:1,kind:"photo",time:"8:00 AM"},
  {number:2,sha:B,captured:2,kind:"screenshot",time:"8:01 AM"},{number:3,sha:C,captured:3,kind:"video",time:"8:02 AM"}]};
async function fixture(){
  const db=new Map([["day:owner",await hash(key)],["studio:sheet:latest:"+date,{revision}],["studio:sheet:"+revision,sheet]]);
  const env={STATE:{get:async(k,t)=>db.get(k),put:async(k,v)=>db.set(k,JSON.parse(v))}};
  const req=(path,body,auth=true,origin=base)=>new Request(base+"/day/studio"+path,{method:body?"POST":"GET",
    headers:{...(auth?{Cookie:"__Host-tfday="+key}:{}),...(body?{Origin:origin,"Content-Type":"application/json"}:{})},...(body?{body:JSON.stringify(body)}:{})});
  return {db,env,req};
}
test("all endpoints independently require paired owner",async()=>{
  const {env,req}=await fixture();
  for(const p of ["","/list?date="+date,"/thumb?date="+date+"&sha="+A])
    assert.equal((await studioBundleReview(req(p,null,false),env)).status,401);
  assert.equal((await studioBundleReview(req("/save",{date,revision,selected:[A],note:"Context"},false),env)).status,401);
});
test("camera-roll order stays unchanged and no private source ID returned from list",async()=>{
  const {env,req}=await fixture();
  const r=await studioBundleReview(req("/list?date="+date),env);
  const d=await r.json();
  assert.deepEqual(d.rows.map(x=>x.sha),[A,B,C]);
  assert.equal(d.rows[1].kind,"screenshot");
  assert.equal(r.headers.get("Cache-Control"),"private,no-store");
});
test("one group saved in capture order even with reverse tap order; repeated save idempotent",async()=>{
  const {env,req,db}=await fixture();
  const input={date,revision,selected:[C,A],note:"Owner's context"};
  const r=await studioBundleReview(req("/save",input),env);
  const body=await r.json();
  assert.equal(body.saved,true);
  const id=body.id;
  assert.deepEqual(db.get("studio:bundle:"+id).selected,[A,C]);
  const r2=await studioBundleReview(req("/save",{...input,selected:[A,C]}),env);
  assert.equal((await r2.json()).id,id);
  assert.equal([...db.keys()].filter(k=>k.startsWith("studio:bundle:")).length,1);
  assert.ok(!db.has("approved_queue"));
});
test("stale sheet, duplicates, bad selection, cross-origin blocked",async()=>{
  const {env,req}=await fixture();
  const data={date,revision,selected:[C,A],note:"Owner context"};
  for(const selection of [[],[A,A],[A,"f".repeat(64)]])
    assert.equal((await studioBundleReview(req("/save",{...data,selected:selection}),env)).status,400);
  assert.equal((await studioBundleReview(req("/save",{...data,revision:"f".repeat(64)}),env)).status,409);
  assert.equal((await studioBundleReview(req("/save",data,true,"https://elsewhere.example"),env)).status,403);
});
test("one selected original or all originals are valid bundles",async()=>{
  assert.equal((await confirmSheet(sheet,{date,revision,selected:[B],note:"one"})).selected.length,1);
  assert.equal((await confirmSheet(sheet,{date,revision,selected:[C,B,A],note:"all"})).selected.length,3);
});

test("phone picker requires context and sends the original files with one batch note",async()=>{
  const {env,db}=await fixture();
  env.STATE.put=async(k,v)=>db.set(k,v);
  const originals=["asolo-acadia-mid-gtx-wide-front.jpg","asolo-acadia-mid-gtx-wide-size-label.jpg"];
  const files=originals.map(name=>new File([readFileSync(new URL("../../public/assets/"+name,import.meta.url))],name));
  const ui=Object.fromEntries(["phoneFiles","uploadBatch","uploadNote","uploadStatus","dictateBatch"].map(k=>[k,{value:""}]));
  ui.phoneFiles.files=files;
  const saved={document:globalThis.document,window:globalThis.window,fetch:globalThis.fetch};
  globalThis.document={getElementById:k=>ui[k]};globalThis.window={};
  globalThis.fetch=async(p,options)=>{
    const request=new Request(base+p,{...options,headers:{...options.headers,Origin:base,Cookie:"__Host-tfday="+key,
      "Content-Length":String(typeof options.body==="string"?Buffer.byteLength(options.body):options.body.byteLength)}});
    return studioBundleReview(request,env);
  };
  try{
    phonePicker();assert.equal(ui.uploadBatch.disabled,true);
    await ui.uploadBatch.onclick();assert.equal(db.size,3);
    ui.uploadNote.value="Integration test: pair and tongue label belong in the same boot batch.";
    ui.uploadNote.oninput();assert.equal(ui.uploadBatch.disabled,false);
    await ui.uploadBatch.onclick();assert.match(ui.uploadStatus.textContent,/Received 2 files/);
    const [receiptKey,raw]=[...db].find(([k])=>k.startsWith("studio:phone-upload:"));
    const record=JSON.parse(raw);
    assert.deepEqual(record.files.map(f=>f.name),originals);
    assert.equal(record.note,"Integration test: pair and tongue label belong in the same boot batch.");
    for(const [i,f] of record.files.entries()){
      const bytes=Buffer.concat(f.parts.map(h=>Buffer.from(db.get("studio:upload-part:"+h))));
      assert.deepEqual(bytes,Buffer.from(await files[i].arrayBuffer()));
    }
    if(process.env.STUDIO_UPLOAD_TEST_DIR){
      const dir=process.env.STUDIO_UPLOAD_TEST_DIR;
      writeFileSync(path.join(dir,receiptKey.split(":").at(-1)+".json"),raw);
      for(const [k,v] of db)if(k.startsWith("studio:upload-part:"))writeFileSync(path.join(dir,k.split(":").at(-1)),Buffer.from(v));
    }
  }finally{Object.assign(globalThis,saved);}
});

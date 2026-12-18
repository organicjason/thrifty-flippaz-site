import {test} from "node:test";
import assert from "node:assert/strict";
import {record,confirmedFilmProof} from "./delivery.js";

test("archive callback eligibility appears in the existing ledger only after a verified reel",async()=>{
  const sha="a".repeat(64),id="film-"+sha;
  const state=new Map([["posted","{}"]]);
  const env={STATE:{get:async(k)=>JSON.parse(state.get(k)||"null"),put:async(k,v)=>state.set(k,v)}};
  const j={receipt:{subject:id,media:[{sha256:sha}]},channel:"instagram",slot:"reel",video:{sha},remote:"remote-1"};
  await record(env,j,{verified:false,remote:"remote-1"});
  assert.equal(JSON.parse(state.get("posted"))[id].film_confirmed,undefined);
  await record(env,j,{verified:true,remote:"remote-1"});
  const proof=JSON.parse(state.get("posted"))[id].film_confirmed;
  assert.equal(proof.sha256,sha);assert.equal(proof.remote,"remote-1");
  assert.ok(proof.at>0);
  assert.equal(confirmedFilmProof({...j,slot:"story"},{verified:true},"r",1),null);
  assert.equal(confirmedFilmProof({...j,video:{sha:"b".repeat(64)}},{verified:true},"r",1),null);
});

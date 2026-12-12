import assert from "node:assert/strict";
import test from "node:test";
import {execFileSync, spawnSync} from "node:child_process";
import {mkdtempSync, mkdirSync, writeFileSync, readFileSync, rmSync} from "node:fs";
import {tmpdir} from "node:os";
import path from "node:path";
import {fileURLToPath} from "node:url";

const verifier = fileURLToPath(new URL("./guide_verify_live.mjs", import.meta.url));
test("live verifier checks scheduled provenance, skips a diagnostic run, and resumes", t => {
  const cwd = mkdtempSync(path.join(tmpdir(), "guide-verifier-"));
  t.after(() => rmSync(cwd,{recursive:true,force:true}));
  const git = (...args) => execFileSync("git",args,{cwd,encoding:"utf8"}).trim();
  git("init","--quiet");
  mkdirSync(path.join(cwd,"data/guide-quality"),{recursive:true});
  mkdirSync(path.join(cwd,"src/content/guide-data"),{recursive:true});
  for (const [id,slug] of [["11","one"],["12","two"]]) {
    const stages = Object.fromEntries(["research","revision","photos","screenshots","independentReview"].map(stage =>
      [stage,{result:"pass",runId:id,checkedAt:"2020-01-01",artifact:stage+".json"}]));
    const record = {guideSlug:slug, productionUrl:`https://thriftyflippaz.com/guides/${slug}/`,exactQuery:slug,
      status:"review_ready",pipeline:{mode:"automatic",manualSteps:0,stages},searchConsoleBaseline:{searchType:"Web"}};
    writeFileSync(path.join(cwd,"data/guide-quality",slug+".json"),JSON.stringify(record));
    writeFileSync(path.join(cwd,"src/content/guide-data",slug+".json"),JSON.stringify({slug,title:"Reader's guide: "+slug,answer:"A & B"}));
  }
  git("add",".");
  git("-c","user.name=Fixture","-c","user.email=fixture@example.invalid","commit","--quiet","-m","offline verified content");
  const sha = git("rev-parse","HEAD");
  const mock = path.join(cwd,"fixture.mjs");
  writeFileSync(mock,`
    import {createHash} from "node:crypto";
    import {readFileSync} from "node:fs";
    const sha=process.env.FIXTURE_SHA, repo="org/site", origin="https://thriftyflippaz.com";
    const items=[["11","one"],["12","two"]];
    globalThis.fetch=async (input,options={})=>{
      const url=new URL(input);
      if(url.origin===origin && url.pathname==="/hosting-revision.txt") return new Response(sha);
      if(url.origin===origin && url.pathname.startsWith("/guides/")) {
        const slug=url.pathname.split("/")[2];
        const fault=slug==="two"?process.env.FAULT:"";
        const hash=createHash("sha256").update(readFileSync("src/content/guide-data/"+slug+".json")).digest("hex");
        const canonical='<link rel="canonical" href="'+(fault==="canonical"?origin:url.href)+'">';
        return new Response('<head>'+canonical+(fault==="duplicate"?canonical:"")+'</head><body><a href="'+url.href+'">link</a>'+
          '<h1>Reader&#39;s guide: <em>'+(fault==="heading"?"wrong":slug)+'</em></h1>'+
          '<div data-guide-slug="'+(fault==="slug"?"wrong":slug)+'" data-guide-sha256="'+(fault==="stale"?"0".repeat(64):hash)+'">'+
          '<div class="snippet-box"><span>In short</span> '+(fault==="answer"?"Unrelated":"A &amp; B")+'</div>'+
          (fault==="body"?"":'<div class="guide-body"><h2>Check one</h2><p>Detail</p></div>')+'</div></body>');
      }
      if(url.hostname==="searchconsole.googleapis.com"){
        const [query,page]=JSON.parse(options.body).dimensionFilterGroups[0].filters;
        return Response.json({rows:[{keys:[query.expression,page.expression],clicks:0,impressions:5,ctr:0,position:22}]});
      }
      if(url.hostname!=="api.github.com") throw new Error("unexpected request");
      const route=url.pathname.replace("/repos/org/site","");
      for(const [id,slug] of items){
        const run="/actions/runs/"+id;
        if(route===run) return Response.json({id:Number(id),event:id==="12" && process.env.DIAGNOSTIC==="1"?"workflow_dispatch":"schedule",
          run_attempt:2,head_branch:"main",status:"completed",conclusion:"success",repository:{full_name:repo},path:".github/workflows/guide-improve.yml"});
        if(route===run+"/jobs") {
          const jobs=["build-guide","open-candidate","promote-candidate"].map(name=>({name,conclusion:"success"}));
          const fault = id==="12" ? process.env.FAULT : "";
          if(url.searchParams.get("filter")==="all" && fault!=="missing-check"){
            const check={name:"check-candidate / check",id:777,run_id:Number(id),run_attempt:1,
              status:"completed",conclusion:"success",completed_at:"2020-01-02"};
            jobs.push(check);
            if(fault==="failed-retry") jobs.push({...check,id:778,run_attempt:2,conclusion:"failure"});
            if(fault==="duplicate-check") jobs.push(check);
          }
          return Response.json({jobs,total_count:jobs.length+(fault==="truncated"?1:0)});
        }
        if(route===run+"/artifacts") return Response.json({artifacts:[{id:Number(id),name:"guide-head-"+sha+"-"+id,size_in_bytes:41}]});
      }
      if(route==="/commits/"+sha+"/pulls") return Response.json(items.map(([id,slug])=>({number:Number(id),merged_at:"2020-01-03",
        merge_commit_sha:sha,base:{ref:"production/cloudflare",repo:{full_name:repo}},head:{sha,ref:"deepseek/guide-"+slug+"-"+id,repo:{full_name:repo}}})));
      throw new Error("unexpected route "+route);
    };
  `);
  function run(diagnostic, fault="") {
    const child=spawnSync(process.execPath,["--import",mock,verifier],{cwd,encoding:"utf8",env:{
      PATH:process.env.PATH,GITHUB_REPOSITORY:"org/site",GITHUB_RUN_ID:"99",GSC_ACCESS_TOKEN:"fixture",
      GH_TOKEN:"fixture",FIXTURE_SHA:sha,DIAGNOSTIC:diagnostic?"1":"0",FAULT:fault}});
    const receipt=JSON.parse(readFileSync(path.join(cwd,"guide-live-verification.json"),"utf8"));
    return [child.status,receipt];
  }
  const [blocked,mixed]=run(true);
  assert.equal(blocked,1);
  assert.deepEqual(mixed.status.passingGuides,["one"]);
  assert.match(mixed.outcomes.find(r=>r.slug==="two").reason,/scheduled guide build/);
  for (const fault of ["canonical","duplicate","heading","slug","stale","answer","body"]) {
    const [code, receipt]=run(false,fault);
    assert.equal(code,1,fault);
    assert.deepEqual(receipt.status.passingGuides,["one"],fault);
    assert.match(receipt.outcomes.find(r=>r.slug==="two").reason,/Live guide/,fault);
  }
  for (const fault of ["missing-check","failed-retry","duplicate-check","truncated"]) {
    const [code, receipt]=run(false,fault);
    assert.equal(code,1,fault);
    assert.deepEqual(receipt.status.passingGuides,["one"],fault);
  }
  const [ok,verified]=run(false);
  assert.equal(verified.outcomes[1].build.checkJobId,777);
  assert.equal(verified.outcomes[1].build.checkAttempt,1);
  assert.equal(ok,0,JSON.stringify(verified.outcomes));
  assert.equal(verified.status.certified,true);
  assert.equal(verified.outcomes[1].build.prNumber,12);
  assert.match(verified.outcomes[1].guideSha256,/^[a-f0-9]{64}$/);
});

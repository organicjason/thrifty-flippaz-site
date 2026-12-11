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
    writeFileSync(path.join(cwd,"src/content/guide-data",slug+".json"),JSON.stringify({slug}));
  }
  git("add",".");
  git("-c","user.name=Fixture","-c","user.email=fixture@example.invalid","commit","--quiet","-m","offline verified content");
  const sha = git("rev-parse","HEAD");
  const mock = path.join(cwd,"fixture.mjs");
  writeFileSync(mock,`
    const sha=process.env.FIXTURE_SHA, repo="org/site", origin="https://thriftyflippaz.com";
    const items=[["11","one"],["12","two"]];
    globalThis.fetch=async (input,options={})=>{
      const url=new URL(input);
      if(url.origin===origin && url.pathname==="/hosting-revision.txt") return new Response(sha);
      if(url.origin===origin && url.pathname.startsWith("/guides/")) return new Response("<h1>Guide</h1>"+url.href);
      if(url.hostname==="searchconsole.googleapis.com"){
        const [query,page]=JSON.parse(options.body).dimensionFilterGroups[0].filters;
        return Response.json({rows:[{keys:[query.expression,page.expression],clicks:0,impressions:5,ctr:0,position:22}]});
      }
      if(url.hostname!=="api.github.com") throw new Error("unexpected request");
      const route=url.pathname.replace("/repos/org/site","");
      for(const [id,slug] of items){
        const run="/actions/runs/"+id;
        if(route===run) return Response.json({id:Number(id),event:id==="12" && process.env.DIAGNOSTIC==="1"?"workflow_dispatch":"schedule",
          status:"completed",conclusion:"success",repository:{full_name:repo},path:".github/workflows/guide-improve.yml"});
        if(route===run+"/jobs") return Response.json({jobs:["build-guide","open-candidate","promote-candidate"].map(name=>({name,conclusion:"success"}))});
        if(route===run+"/artifacts") return Response.json({artifacts:[{id:Number(id),name:"guide-head-"+sha+"-"+id,size_in_bytes:41}]});
      }
      if(route==="/commits/"+sha+"/pulls") return Response.json(items.map(([id,slug])=>({number:Number(id),merged_at:"2020-01-03",
        merge_commit_sha:sha,base:{ref:"production/cloudflare",repo:{full_name:repo}},head:{sha,ref:"deepseek/guide-"+slug+"-"+id,repo:{full_name:repo}}})));
      throw new Error("unexpected route "+route);
    };
  `);
  function run(diagnostic) {
    const child=spawnSync(process.execPath,["--import",mock,verifier],{cwd,encoding:"utf8",env:{
      PATH:process.env.PATH,GITHUB_REPOSITORY:"org/site",GITHUB_RUN_ID:"99",GSC_ACCESS_TOKEN:"fixture",
      GH_TOKEN:"fixture",FIXTURE_SHA:sha,DIAGNOSTIC:diagnostic?"1":"0"}});
    const receipt=JSON.parse(readFileSync(path.join(cwd,"guide-live-verification.json"),"utf8"));
    return [child.status,receipt];
  }
  const [blocked,mixed]=run(true);
  assert.equal(blocked,1);
  assert.deepEqual(mixed.status.passingGuides,["one"]);
  assert.match(mixed.outcomes.find(r=>r.slug==="two").reason,/scheduled guide build/);
  const [ok,verified]=run(false);
  assert.equal(ok,0,JSON.stringify(verified.outcomes));
  assert.equal(verified.status.certified,true);
  assert.equal(verified.outcomes[1].build.prNumber,12);
});

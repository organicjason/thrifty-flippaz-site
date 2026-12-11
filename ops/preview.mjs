import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";
import {chromium} from "playwright";
import {page as shell} from "./page.js";

const browser = await chromium.launch({headless:true});
try {
  for(const width of [390,1280]){
    const p=await browser.newPage({viewport:{width,height:880}});
    await p.route("https://preview.test/ops/",r=>r.fulfill({body:shell,contentType:"text/html"}));
    const script=await readFile("public/ops/dashboard.js","utf8");
    await p.route("https://preview.test/ops/dashboard.js",r=>r.fulfill({body:script,contentType:"text/javascript"}));
    await p.route("https://preview.test/api/ops-live",r=>r.fulfill({json:{snapshot:{
      asOf:new Date().toISOString(),budgetDay:new Date().toISOString().slice(0,10),budgets:{openai:{combined:0,held:0,actual:0}},
      coverage:{activeSales:12,detailsComplete:5,zeroResultCoreZones:Array(9).fill("fixture")},
      attention:["Search Console credential"],readiness:{scheduledGenerationEnabled:false}},events:[]}}));
    await p.goto("https://preview.test/ops/");
    await p.locator("#holds").getByText("Search Console credential").waitFor();
    if(width===390)await p.getByRole("button",{name:"Conversion"}).click();
    assert.match(await p.locator("#channels").innerText(),/5 \/ 14/);
    assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await p.screenshot({path:`ops-preview-${width}.png`,fullPage:true});
    await p.close();
  }
} finally { await browser.close(); }

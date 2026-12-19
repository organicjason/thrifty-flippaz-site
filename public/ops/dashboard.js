const $=id=>document.getElementById(id);
const elem=(tag,value,cls)=>{const e=document.createElement(tag);if(value!=null)e.textContent=value;if(cls)e.className=cls;return e};
const na="Unavailable", val=v=>v==null?na:String(v), money=v=>v==null?na:"$"+Number(v).toFixed(4);
const pt=t=>t?new Date(t).toLocaleString("en-US",{timeZone:"America/Los_Angeles",month:"short",day:"numeric",hour:"numeric",minute:"2-digit"}):na;
const row=(parent,k,v)=>{const r=elem("div",null,"row");r.append(elem("span",k),elem("span",val(v)));parent.append(r)};
const clear=id=>{const e=$(id);e.replaceChildren();return e};
const line=(e,t)=>e.append(elem("p",t));
const badge=v=>v==null?na:v?"ON":"OFF";
function budget(name,b,current){
  const e=clear(name);line(e,current?money(b?.combined)+" / $1.50 today":"No current UTC-day ledger");
  const bar=elem("progress");bar.max=1.5;if(current&&b?.combined!=null){bar.value=b.combined;e.append(bar)}
  row(e,"Reserved",current?money(b?.held):na);row(e,"Reconciled",current?money(b?.actual):na);
  row(e,"Days at daily cap",b?.balance!=null?Math.floor(b.balance/1.5):null);
}
const actionLabels={page_view:"Page views",engaged:"Visible 15+ seconds",guide_product:"Guide → shop",guide_seller_cta:"Guide seller CTA",buy_ebay:"Buy on eBay",buy_marketplace:"Buy on Marketplace",buy_sms:"Text to buy",product_question:"Product questions",contact_sms:"Text contact",contact_phone:"Call contact",contact_email:"Email contact",contact_messenger:"Messenger contact",contact_open:"Contact menu opened",share_intent:"Share intent",internal_shop:"Shop navigation",internal_guide:"Guide navigation",internal_navigation:"Other site navigation",section_jump:"Section jumps",external_reference:"Comparable/reference link",external_other:"External link",calendar_link:"Sales calendar link"};
const actionName=a=>actionLabels[a]??a;
function website(data){
 const root=clear("website");
 line(root,"Anonymous browser events · last 7 / 28 days · sampled estimates, not unique people or completed transactions.");
 if(!data||data.status==="disabled"||data.status==="unavailable"){line(root,data?.status==="disabled"?"Event queries disabled.":"Event data unavailable (check dataset and read permission).");return}
 if(data.status==="collecting"){line(root,"Waiting for first v2 observations; no earlier link-click history.");return}
 if(data.status==="partial")line(root,"Partial results; unavailable breakdowns are marked below.");
 function table(title,rows,label,initial=false){
  const box=elem("details");box.open=initial;box.append(elem("summary",title));root.append(box);
  if(rows==null){line(box,"Unavailable");return}
  if(!rows.length){line(box,"No recorded events");return}
  const t=elem("table"),head=elem("tr");
  for(const name of ["Metric / destination","7 days","28 days"])head.append(elem("th",name));
  t.append(head);for(const r of rows){const tr=elem("tr");for(const v of [label(r),r.d7,r.d28])tr.append(elem("td",val(v)));t.append(tr)}box.append(t);
 }
 table("Action totals",data.actions,r=>actionName(r.action),true);
 table("Referral source (page views)",data.sources,r=>r.source,true);
 table("Top pages (views and engaged)",data.pages,r=>r.page+" · "+actionName(r.action));
 table("Top clicked links (source → destination)",data.links,r=>r.page+" → "+(r.target||"—")+" · "+actionName(r.action),true);
 line(root,"Cloudflare Web Analytics remains the visit-count source. Link clicks are intent, not sent messages or sales; off-site purchases need separate transaction evidence.");
}
function render({snapshot:s,events=[],social},now=Date.now()){
 s=s??{};const ready=s.readiness??{},channel=s.channels??{},current=s.budgetDay===new Date(now).toISOString().slice(0,10);
 $("sync").textContent=s.asOf?"Snapshot "+pt(s.asOf)+" PT"+(now-Date.parse(s.asOf)>5400000?" · stale":""):"Waiting for first snapshot";
 for(const name of ["openai","deepseek"])budget(name,s.budgets?.[name],current);
 let e=clear("holds");for(const a of s.attention??[])line(e,a);
 if(!s.attention?.length)line(e,s.asOf?"No owner action recorded":"Awaiting evidence");
 e=clear("controls");row(e,"Manual OpenAI pilot authorization",badge(ready.openaiAuthorized));row(e,"Scheduled guides",badge(ready.scheduledGenerationEnabled));row(e,"Scheduled Sales Hub fetch",badge(s.salesFetch));row(e,"Social publisher",badge(s.socialEnabled));row(e,"Marketplace today",channel.marketplace==null?na:channel.marketplace+" / 8 · "+s.pacificDay);
 e=clear("pulse");for(const r of s.active??[])line(e,r.job+" · "+r.stage+" · "+Math.max(0,Math.floor((Date.parse(s.asOf)-Date.parse(r.since))/1000))+"s at snapshot"+(r.reserved!=null?" · "+money(r.reserved)+" reserved":""));
 for(const ev of events){const entry=elem("details");entry.append(elem("summary",pt(ev.time)+" · "+ev.stage+" · "+ev.status));line(entry,ev.slug||ev.job);
 if(ev.query)line(entry,ev.query+" · position "+val(ev.baseline?.averagePosition)+" · "+val(ev.baseline?.impressions)+" impressions");
 for(const c of ev.competitors??[])line(entry,(c.opened?"Opened":"Blocked")+" · "+c.url);
 for(const g of ev.gaps??[])line(entry,g);
 if(ev.tokens!=null)line(entry,ev.tokens+" tokens · "+money(ev.cost));
 e.append(entry)}
 if(!e.children.length)line(e,"No active job or heartbeat recorded");
 e=clear("clocks");row(e,"Verified guides",s.liveStatus?.passingGuides?.length!=null?s.liveStatus.passingGuides.length+" / 2":null);
 for(const c of s.clocks??[]){const age=(now-Date.parse(c.merged))/86400000;line(e,c.slug+" · "+(age<3&&!c.verified?"awaiting delivery proof · ":"")+(age<14?"performance locked":age<21?"14–21 day review window":"eligible for performance review"))}
 if(!s.clocks?.length)line(e,"No merged guide candidates in sampled PR history");
 e=clear("recover");row(e,"Confirmed resumes today",s.resumed);row(e,"Prevented duplicates",s.duplicates);row(e,"Verified savings",money(s.saved));
 for(const d of s.recovery?.decisions??[])line(e,d.workflow+" · "+d.action+" · "+(d.reason||""));
 for(const x of s.sourceErrors??[])line(e,x);
 e=clear("times");for(const [name,period,offset] of [["Recovery",60,37],["Hunt watcher",120,23],["Guide",1440,677]]){
 const minute=Math.floor(now/60000),next=minute+((offset-minute%period+period)%period||period);row(e,name,pt(next*60000)+" PT · "+(next-minute)+"m")}
 website(s.websiteAnalytics);
 e=clear("funnel");if(s.guides?.length){const tbl=elem("table");const h=elem("tr");for(const k of ["Guide / query","Impressions","Clicks","Views · 28d","Match rate","Product clicks","Seller CTA","Inquiries"])h.append(elem("th",k));tbl.append(h);
 for(const g of s.guides){const tr=elem("tr");for(const v of [g.slug+(g.metrics?" · "+g.metrics.exactQuery+" · "+g.metrics.startDate+" – "+g.metrics.endDate:""),g.metrics?.impressions,g.metrics?.clicks,g.views,g.shopMatchRate,g.productClicks,g.sellerClicks,g.inquiries])tr.append(elem("td",val(v)));tbl.append(tr)}e.append(tbl)}else line(e,"No exact page/query metrics received.");
 line(e,"Shop matches and CTA clicks use 28-day browser observations. Completed inquiries need a seller intake receipt.");
 e=clear("channels");row(e,"In-stock eBay records",channel.active);row(e,"Availability holds",channel.held);
 row(e,"IG feed posts today",social?.instagram==null?na:social.instagram+" / ~20");
 row(e,"FB feed posts today",social?.facebook==null?na:social.facebook+" / ~20");
 row(e,"Top IG interactions",channel.top?channel.top[1]+" · "+channel.top[0]:null);
 const c=s.coverage??{};row(e,"Active / complete events",c.activeSales==null?na:c.activeSales+" / "+c.detailsComplete);
 row(e,"Core zones populated",Array.isArray(c.zeroResultCoreZones)?(14-c.zeroResultCoreZones.length)+" / 14":null);
 if(c.generatedAt)line(e,"Coverage as of "+pt(c.generatedAt)+" PT");
}
let timer;
async function refresh(){
 clearTimeout(timer);
 if(document.hidden)return;
 try{const r=await fetch("/api/ops-live",{cache:"no-store",signal:AbortSignal.timeout(12000)});if(!r.ok)throw Error("HTTP "+r.status);render(await r.json())}
 catch(e){$("sync").textContent="Feed unavailable · "+e.message}
 timer=setTimeout(refresh,30000)
}
document.addEventListener("visibilitychange",()=>{clearTimeout(timer);if(!document.hidden)refresh()});
for(const b of document.querySelectorAll("[data-tab]"))b.onclick=()=>{for(const s of document.querySelectorAll("[data-group]"))s.toggleAttribute("data-active",s.dataset.group===b.dataset.tab);for(const e of document.querySelectorAll("[data-tab]"))e.setAttribute("aria-pressed",String(b===e))};
refresh();

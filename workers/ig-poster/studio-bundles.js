import {receiveUpload,phonePicker} from "./studio-upload.js";
// Owner-only camera-roll contact sheet. Independent of DayBook and Meta delivery.
// Route under the existing /day owner origin only after coordinated review.
const SHA=/^[a-f0-9]{64}$/;
const DATE=/^\d{4}-\d{2}-\d{2}$/;
const HEADERS={"Cache-Control":"private,no-store","Referrer-Policy":"no-referrer","X-Robots-Tag":"noindex",
  "X-Content-Type-Options":"nosniff","Content-Security-Policy":"default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"};
const json=(value,status=200)=>Response.json(value,{status,headers:HEADERS});
const hash=async value=>Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",typeof value==="string"?new TextEncoder().encode(value):value)),n=>n.toString(16).padStart(2,"0")).join("");
const NS="/day/studio";
const BASE="https://tf-ig-poster.thriftyflippaz.workers.dev";
const today=()=>new Intl.DateTimeFormat("en-CA",{timeZone:"America/Los_Angeles",year:"numeric",month:"2-digit",day:"2-digit"}).format(new Date());
function validateSheet(sheet,day,rev) {
  return sheet?.version===1 && sheet.date===day && sheet.revision===rev && Array.isArray(sheet.rows) &&
    sheet.rows.every((x,i)=>SHA.test(x.sha)&&Number.isFinite(x.captured)&&x.number===i+1&&
      (i===0||sheet.rows[i-1].captured<=x.captured)) &&
    new Set(sheet.rows.map(x=>x.sha)).size===sheet.rows.length;
}
async function sheetFor(env,day,rev=null) {
  if(!DATE.test(day))return null;
  const current=await env.STATE.get("studio:sheet:latest:"+day,"json");
  const key=rev||current?.revision;
  if(!SHA.test(key||"")||current?.revision!==key)return null;
  const sheet=await env.STATE.get("studio:sheet:"+key,"json");
  return validateSheet(sheet,day,key)?sheet:null;
}
export async function confirmSheet(sheet,body) {
  if(!Array.isArray(body?.selected)||!body.selected.length||!body.selected.every(x=>typeof x==="string"&&SHA.test(x))||
    new Set(body.selected).size!==body.selected.length||typeof body.note!=="string"||!body.note.trim()||
    body.note.trim().length>2000||body.date!==sheet.date||body.revision!==sheet.revision)return null;
  const wanted=new Set(body.selected), selected=sheet.rows.filter(x=>wanted.has(x.sha)).map(x=>x.sha);
  if(selected.length!==wanted.size)return null;
  const note=body.note.trim();
  const id=await hash(JSON.stringify([sheet.date,sheet.revision,selected,note]));
  return {version:1,id,date:sheet.date,revision:sheet.revision,selected,note};
}
export async function studioBundleReview(req,env,body=null) {
  const u=new URL(req.url),path=u.pathname;
  if(u.origin!==BASE||!(path===NS||path.startsWith(NS+"/")))return json({},403);
  // Re-check the existing pairing independently; no new password or cookie.
  const key=(req.headers.get("Cookie")||"").match(/(?:^|; *)__Host-tfday=([a-f0-9]{64})(?:;|$)/)?.[1];
  if(!key||await hash(key)!==await env.STATE.get("day:owner"))return json({error:"Open your paired Daily Review first."},401);
  if(path.startsWith(NS+"/upload/"))return receiveUpload(req,env,json);
  if(req.method==="GET"&&path===NS)return new Response(HTML,{headers:{...HEADERS,"Content-Type":"text/html; charset=utf-8"}});
  if(req.method==="GET"&&path===NS+"/list"){
    const day=u.searchParams.get("date")||today(),sheet=await sheetFor(env,day);
    if(!sheet)return json({date:day,rows:[],waiting:true});
    return json({date:sheet.date,revision:sheet.revision,undated:sheet.undated,
      rows:sheet.rows.map(({sha,kind,number,time,thumb_sha,order_uncertain})=>({sha,kind,number,time,thumb:SHA.test(thumb_sha||""),
        order_uncertain:Boolean(order_uncertain)}))});
  }
  if(req.method==="GET"&&path===NS+"/thumb"){
    const sheet=await sheetFor(env,u.searchParams.get("date")||"",u.searchParams.get("revision"));
    const row=sheet?.rows.find(r=>r.sha===u.searchParams.get("sha"));
    if(!SHA.test(row?.thumb_sha||""))return json({},404);
    const bytes=await env.STATE.get("studio:thumb:"+row.thumb_sha,"arrayBuffer");
    if(!bytes||await hash(bytes)!==row.thumb_sha)return json({},404);
    return new Response(bytes,{headers:{...HEADERS,"Content-Type":"image/jpeg"}});
  }
  if(req.method==="POST"&&path===NS+"/save"){
    if(req.headers.get("Origin")!==BASE||req.headers.get("Content-Type")!=="application/json"||
      Number(req.headers.get("Content-Length")||0)>100000)return json({},403);
    const input=body??await req.json();
    const sheet=await sheetFor(env,input.date||"",input.revision);
    if(!sheet)return json({error:"The camera roll changed; refresh and confirm."},409);
    const receipt=await confirmSheet(sheet,input);
    if(!receipt)return json({error:"Pick a group and add its context."},400);
    // Same receipt ID on retry. Stored bytes are identical; this is not a posting approval.
    const dest="studio:bundle:"+receipt.id;
    await env.STATE.put(dest,JSON.stringify(receipt));
    return json({id:receipt.id,selected:receipt.selected.length,saved:true});
  }
  return json({},404);
}
const HTML=`<!doctype html><html lang="en"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Thrifty Flippaz Studio</title><style>
*{box-sizing:border-box}body{margin:0;background:#111b17;color:#f9f5e7;font:16px system-ui,sans-serif;padding:14px 12px 170px}
header{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:16px}h1{font-size:21px;margin:0}
input,textarea,button{font:inherit}input[type=date]{background:#1c2b24;color:#fff;border:1px solid #627267;border-radius:7px;padding:8px;min-width:0}
.grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:7px}
.tile{background:#25352d;border:2px solid transparent;padding:0;color:#fff;position:relative;border-radius:9px;overflow:hidden;text-align:left;min-width:0}
.tile:focus-visible{outline:2px solid #ffd65d}.tile.selected{border-color:#f5c843}.tile.selected:after{content:'✓';position:absolute;top:6px;right:6px;background:#ffce4d;color:#142017;padding:3px 6px;border-radius:50%;font-weight:bold}
.thumb{width:100%;aspect-ratio:3/4;object-fit:cover;background:#36463d;display:grid;place-items:center;color:#aab9af;font-size:12px}
.meta{padding:5px;font-size:11px;display:flex;justify-content:space-between;gap:2px}.kind{font-size:10px;opacity:.8}
.bar{position:fixed;bottom:0;left:0;right:0;background:#1b3025;border-top:1px solid #536b59;padding:12px 14px calc(12px + env(safe-area-inset-bottom))}
textarea{width:100%;min-height:62px;resize:vertical;max-height:130px;background:#101b15;color:#fff;border:1px solid #65766c;border-radius:8px;padding:9px}
.actions{display:flex;align-items:center;justify-content:space-between;gap:10px;margin-top:7px}.save{background:#f5c843;color:#16261e;padding:10px 19px;border:0;border-radius:7px;font-weight:750}.save:disabled{opacity:.4}.clear{border:0;color:#f7f4e6;background:transparent;padding:8px}
#status{font-size:13px;color:#c5dbc9;margin:6px 0 12px;min-height:20px}#progress{font-weight:650}small{font-size:11px;opacity:.8}a{color:#ffdc79}
</style><header><div><h1>Studio bundles</h1><small>Camera-roll order · Pacific</small></div><input type="date" id="date" aria-label="Capture date"></header>
<section aria-label="Phone upload"><label style="display:inline-block;background:#f5c843;color:#16261e;border-radius:8px;padding:12px;font-weight:bold;cursor:pointer">Pick photos and videos<input id="phoneFiles" type="file" accept="image/*,video/*" multiple style="width:1px;opacity:0"></label><p><label for="uploadNote">Talk me through this batch like you just got back. What caught your eye or happened here? Point out anything in the photos I might miss. If you already know what you want to do with it, say that too.</label></p><button type="button" id="dictateBatch">Dictate batch note</button><textarea id="uploadNote" maxlength="2000" required placeholder="Tap here and dictate using the keyboard microphone"></textarea><button class="save" id="uploadBatch" disabled>Upload batch to Studio</button><p id="uploadStatus" role="status" aria-live="polite"></p></section><hr><div id="status" role="status" aria-live="polite"></div><div id="grid" class="grid"></div>
<div class="bar"><textarea id="note" placeholder="Dictate or type why these go together…" aria-label="Story context" maxlength="2000"></textarea><div class="actions"><span id="progress">0 selected</span><button class="clear" id="clear">Clear</button><button class="save" id="save" disabled>Bundle</button></div></div>
<script>
const $=id=>document.getElementById(id), base="/day/studio";
let sheet=null, selected=new Set(), loading=false;
const say=s=>{$("status").textContent=s};
function sync(){
  $("progress").textContent=selected.size+" selected";
  $("save").disabled=loading||!sheet?.revision||!selected.size||!$("note").value.trim();
}
function draw(){
  const grid=$("grid");grid.replaceChildren();
  for(const item of sheet.rows){
    const tile=document.createElement("button");tile.type="button";tile.className="tile"+(selected.has(item.sha)?" selected":"");tile.setAttribute("aria-pressed",String(selected.has(item.sha)));
    tile.setAttribute("aria-label",item.number+" "+item.kind+" "+item.time);
    const img=document.createElement(item.thumb?"img":"div");img.className="thumb";
    if(item.thumb){
      img.alt=item.kind+" "+item.time;img.loading="lazy";
      img.src=base+"/thumb?"+new URLSearchParams({date:sheet.date,revision:sheet.revision,sha:item.sha});
      img.addEventListener("error",()=>{img.removeAttribute("src");img.alt="Preview unavailable"});
    }else img.textContent="Preview unavailable";
    const meta=document.createElement("div");meta.className="meta";meta.textContent=item.time+(item.order_uncertain?"*":"");
    const kind=document.createElement("span");kind.className="kind";kind.textContent=item.kind==="screenshot"?"SCREEN":item.kind.toUpperCase();meta.append(kind);
    tile.append(img,meta);tile.onclick=()=>{selected.has(item.sha)?selected.delete(item.sha):selected.add(item.sha);tile.classList.toggle("selected",selected.has(item.sha));tile.setAttribute("aria-pressed",String(selected.has(item.sha)));sync()};
    grid.append(tile);
  }
  sync();
}
async function load(day,keep=false){
  loading=true;sync();say("Loading captured media…");
  try{
    const r=await fetch(base+"/list"+(day?"?date="+encodeURIComponent(day):""),{cache:"no-store"});
    const data=await r.json();if(!r.ok)throw new Error(data.error||"Cannot load the private camera roll");
    sheet=data;$("date").value=sheet.date;
    if(!keep)selected.clear();else selected=new Set([...selected].filter(x=>sheet.rows.some(r=>r.sha===x)));
    say(sheet.waiting?"No indexed captures for this date yet.":sheet.rows.length+" captures"+(sheet.rows.some(x=>x.order_uncertain)?" · * exact order within a timestamp not recorded":""));
    draw();
  }catch(e){say(e.message)}finally{loading=false;sync()}
}
$("date").onchange=()=>{if(selected.size&&!window.confirm("Change date and clear the current selection?")){$("date").value=sheet.date;return}load($("date").value)};
$("note").oninput=sync;
$("clear").onclick=()=>{selected.clear();draw()};
$("save").onclick=async()=>{
  if(!sheet||!selected.size)return;
  loading=true;sync();say("Saving your story context…");
  try{
    const r=await fetch(base+"/save",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({date:sheet.date,revision:sheet.revision,selected:[...selected],note:$("note").value})});
    const a=await r.json();if(!r.ok){if(r.status===409){await load(sheet.date,true);say("New captures arrived. Your note and selections are preserved; confirm again.");return}throw new Error(a.error||"Bundle not saved")}
    selected.clear();$("note").value="";draw();say("Bundle saved. "+a.selected+" media references; originals unchanged.");
  }catch(e){say(e.message)}finally{loading=false;sync()}
};
(${phonePicker.toString()})();
load("");
</script></html>`;

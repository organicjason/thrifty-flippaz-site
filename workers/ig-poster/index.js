import {review,safePhoto} from "./review.js";
import {dispatch} from "./delivery.js";
import {book,calendarWeek,calendarPrior,clock,previousPace,IG,PAGE} from "./day.js";
export {DayBook} from "./day.js";
export {sha,guardFor,routineGuard,postInstagram,postFacebook,stories,call,run};

// Single Cloudflare publisher. DayBook serializes owner-approved deliveries.
// A private draft or an old unscheduled receipt alone grants no permission.
const FB = "https://graph.facebook.com/v24.0";
const UA = { "User-Agent": "Mozilla/5.0 (compatible; tf-ig-poster/1.0; +https://www.thriftyflippaz.com)" };
const START_HOUR = 7, END_HOUR = 23;          // Pacific
const MAX_PHOTOS = 8;                         // keeps one run under the free plan's 50 requests
const MEDIA = "https://tf-media.pages.dev";   // Reels + SOLD cards (scripts/make_media.py)
const REPOST_EVERY = 6;                       // every 6th post slot is a winner repost, when there are any

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const rand = (a,b) => a+Math.floor(Math.random()*(b-a+1));

async function call(url, data) {
  const init = { headers: { ...UA } };
  if (data) {
    init.method = "POST";
    init.body = new URLSearchParams(data);
  }
  try {
    const r = await fetch(url, init);
    const j = await r.json().catch(() => ({}));
    return r.ok ? j : { error: j.error || { code: r.status } };
  } catch (e) {
    return { error: { message: String(e) } };
  }
}

function pacific(ts) {
  const d = new Date(ts * 1000);
  const parts = Object.fromEntries(new Intl.DateTimeFormat("en-US", {
    timeZone: "America/Los_Angeles", hour: "numeric", hourCycle: "h23", weekday: "short",
  }).formatToParts(d).map((p) => [p.type, p.value]));
  return { hour: Number(parts.hour), weekday: parts.weekday };
}

// 12-hour blocks starting 7 AM Pacific; the pace flips each block and the pattern shifts daily.
function pace(ts) {
  const { hour } = pacific(ts);
  const day = Math.floor((ts - 8 * 3600) / 86400);   // Pacific-ish day number
  const evening = hour >= 19 || hour < 7 ? 1 : 0;
  return (day + evening) % 2 === 0 ? "B" : "A";
}

// Consume the private approved_queue.py receipt format. The old media manifest
// auto-approves templates, so its IDs alone are never permission to publish.
async function fresh(url) {
  const r = await fetch(url, {cache:"no-store", headers:{...UA, "Cache-Control":"no-cache"}});
  if (!r.ok) throw Error("current inventory unavailable");
  return r.json();
}
async function sha(bytes) {
  const d = await crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(d), n => n.toString(16).padStart(2,"0")).join("");
}
const approvedQueue = async env => {
  const q = await env.STATE.get("approved_queue", "json");
  return q?.version === 1 && Array.isArray(q.approvals) && q.approvals.every(r=>r && typeof r.purpose==="string") ? q.approvals : [];
};
function purpose(q, slot) {
  const kind = {item:"shop",sold:"what_sold",comps:"comps",guide:"guide",sales:"sales",sold_card:"sold_card"}[q.kind];
  return kind && (slot === "feed" ? kind : kind + "_" + slot);
}
function receiptFor(rows, q, channel, slot) {
  const purposeId = purpose(q,slot);
  if (!purposeId) return;
  const id = [purposeId,q.id,channel].join(":");
  const match = rows.filter(r => r.id === id);
  const r = match[0];
  if (match.length !== 1 || r.approved_by !== "Jay" || r.purpose !== purposeId ||
      r.subject !== q.id || r.channel !== channel || r.revoked || !Array.isArray(r.media) ||
      r.caption !== (slot === "story" ? "" : q.caption) || !/^\d{4}-\d{2}-\d{2}$/.test(r.approved_on)) return;
  const age = Date.now() - Date.parse(r.approved_on+"T00:00:00Z");
  if (age >= 0 && age < 7*86400000) return r;
}
async function guardFor(env,q,channel,slot,read=approvedQueue) {
  if(calendarWeek(q.id)&&(slot==="repost"||calendarPrior(await env.STATE.get("posted","json"),q.id,channel,slot,true)))return null;
  const receipt = receiptFor(await read(env),q,channel,slot);
  if (!receipt) return null;
  const urls = slot === "story" ? [q.story_url || q.image_url] :
    q.images?.length > 1 ? q.images.slice(0,MAX_PHOTOS) : [q.image_url];
  if (urls.length !== receipt.media.length || new Set(urls).size !== urls.length ||
      new Set(receipt.media.map(m=>m.sha256)).size !== urls.length) return null;
  const canonical = r => JSON.stringify({approved_by:r.approved_by,approved_on:r.approved_on,
    caption:r.caption,channel:r.channel,media:r.media.map(m=>[m.id,m.sha256]),purpose:r.purpose,subject:r.subject});
  if (await sha(new TextEncoder().encode(canonical(receipt))) !== receipt.digest) return null;
  const bytesMatch = async () => {
    for (const [i,url] of urls.entries()) {
      if (receipt.media[i].id !== url || !url.startsWith("https://")) return false;
      const photo = await fetch(url,{cache:"no-store",redirect:"manual"});
      if (!photo.ok || !photo.headers.get("Content-Type")?.startsWith("image/") ||
          await sha(await photo.arrayBuffer()) !== receipt.media[i].sha256) return false;
    }
    return true;
  };
  // Check bytes before staging and again before publication. Re-read the authorization
  // and the live queue after all long operations, including the container wait.
  if (!await bytesMatch()) return null;
  return async (final = false) => {
    if(calendarWeek(q.id)&&calendarPrior(await env.STATE.get("posted","json"),q.id,channel,slot,true))
      throw Error("Already posted");
    if (final && !await bytesMatch()) throw Error("media changed");
    const sold = q.kind === "sold_card";
    const [rows,ids,item] = await Promise.all([read(env),
      fresh(env.SITE + (sold ? "/feeds/sold.json" : "/feeds/ig-ids.json")),
      fresh(sold ? MEDIA + "/manifest.json" : env.SITE + "/feeds/ig/" + encodeURIComponent(q.id) + ".json")]);
    const latest = receiptFor(rows,q,channel,slot);
    const current = sold ? ids.some(r=>r.slug===q.slug && r.date===q.date) &&
      item.approved?.includes(q.id) && item.sold?.some(r=>r.slug===q.slug && r.date===q.date && r.url===q.image_url) :
      Array.isArray(ids) && ids.includes(q.id) && JSON.stringify(item)===JSON.stringify(q);
    if (!current || !latest || latest.digest!==receipt.digest || canonical(latest)!==canonical(receipt))
      throw Error("approval or stock changed");
    if(final && read===approvedQueue && calendarWeek(q.id) &&
      !await book(env,"calendarSend",{receipt}))throw Error("Already posted");
  };
}

// Jay's standing authority is the live generated routine feed, not a DayBook
// receipt. No private film, old Ready to Post export, or manifest grants this.
// Keep the exact current queue, caption and bytes checks at every irreversible write.
const routineKinds=new Set(["item","sold","comps","guide","sales"]);
const subjectKey=id=>calendarWeek(id)||id;
async function routineReserved(env){
  const t=Date.now(),days=[clock(t).date,clock(t+86400000).date];
  return new Set((await Promise.all(days.map(date=>book(env,"reserved",{date})))).flat().map(subjectKey));
}
async function routineGuard(env,q,channel,slot,token){
  if(!routineKinds.has(q.kind)||!["feed","story"].includes(slot)||
     (slot==="story" && channel!=="instagram")||!["instagram","facebook"].includes(channel)||
     !/^[a-z0-9][a-z0-9_-]{0,196}$/i.test(q.id)||!q.caption?.trim())return null;
  const urls=slot==="story"?[q.story_url||q.image_url]:q.images?.length>1?q.images.slice(0,MAX_PHOTOS):[q.image_url];
  if(!urls.length||new Set(urls).size!==urls.length||!urls.every(u=>{try{return safePhoto(u)}catch{return false}}))return null;
  const current=async()=>{
    const [ids,item,reserved,posted]=await Promise.all([fresh(env.SITE+"/feeds/ig-ids.json"),
      fresh(env.SITE+"/feeds/ig/"+encodeURIComponent(q.id)+".json"),routineReserved(env),env.STATE.get("posted","json")]);
    return Array.isArray(ids)&&ids.includes(q.id)&&JSON.stringify(item)===JSON.stringify(q)&&
      !reserved.has(subjectKey(q.id))&&!calendarPrior(posted,q.id,channel,slot,true);
  };
  const hashes=async()=>{
    const out=[];
    for(const url of urls){
      const r=await fetch(url,{cache:"no-store",redirect:"manual"});
      if(!r.ok||!r.headers.get("Content-Type")?.startsWith("image/"))throw Error("media changed");
      out.push(await sha(await r.arrayBuffer()));
    }
    return out;
  };
  if(!await current()||(token&&!await book(env,"paceGuard",{token})))return null;
  const expected=await hashes();
  if(new Set(expected).size!==expected.length)return null;
  return async(final=false)=>{
    if(final&&token&&!await book(env,"paceGuard",{token}))throw Error("posting gap claim expired");
    if(final&&!await current())throw Error("approval or stock changed");
    if(final&&JSON.stringify(await hashes())!==JSON.stringify(expected))throw Error("media changed");
    if(final&&calendarWeek(q.id)){
      const p=purpose(q,slot),receipt={subject:q.id,channel,purpose:p,id:[p,q.id,channel].join(":")};
      if(!await book(env,"calendarSend",{receipt}))throw Error("Already posted");
    }
  };
}
// Historical explicit non-DayBook receipts may still authorize the old optional
// repost/sold-card paths. The mirror of a dated approval is never legacy authority.
async function standaloneApprovals(env){
  const q=await env.STATE.get("approved_queue","json");
  return q?.version===1&&!q.date&&!q.revision&&Array.isArray(q.approvals)?q.approvals:[];
}

async function publish(cid, igId, tok, log, check) {
  let st = null;
  for (let i = 0; i < 4; i++) {
    st = (await call(`${FB}/${cid}?fields=status_code&access_token=${tok}`)).status_code;
    if (["FINISHED", "ERROR", "EXPIRED"].includes(st)) break;
    await sleep(5000);
  }
  if (st !== "FINISHED") { log.push(`container status ${st}`); return null; }
  await check(true);
  const p = await call(`${FB}/${igId}/media_publish`, { creation_id: cid, access_token: tok });
  if (!p.id) { log.push(`publish failed: ${JSON.stringify(p.error).slice(0, 200)}`); return null; }
  return p.id;
}

async function postInstagram(q, igId, tok, locId, log, check) {
  if (!check) return null;
  const imgs = (q.images || []).slice(0, MAX_PHOTOS);
  const base = { caption: q.caption, access_token: tok };
  if (locId) base.location_id = locId;
  let c = null;
  if (imgs.length > 1) {
    const kids = [];
    for (const u of imgs) {
      await check();
      const k = await call(`${FB}/${igId}/media`, { image_url:u, is_carousel_item:"true", access_token:tok });
      if (!k.id) return null;
      kids.push(k.id);
    }
    await check();
    c = await call(`${FB}/${igId}/media`, {...base, media_type:"CAROUSEL", children:kids.join(",")});
  } else {
    const single = { ...base, image_url:q.image_url };
    if (q.alt_text) single.alt_text=q.alt_text;
    await check();
    c = await call(`${FB}/${igId}/media`, single);
  }
  if (!c.id) { log.push(`instagram create failed: ${JSON.stringify(c.error).slice(0, 200)}`); return null; }
  const mid = await publish(c.id, igId, tok, log, check);
  if (!mid) return null;
  const link = (await call(`${FB}/${mid}?fields=permalink&access_token=${tok}`)).permalink || "";
  return [mid, link];
}

// Video transfers use the same approval book. Never substitute a photo on failure.
async function stories(q, igId, tok, log, check) {
  if (!check) return null;
  await check();
  const c = await call(`${FB}/${igId}/media`, { image_url:q.story_url || q.image_url, media_type:"STORIES", access_token:tok });
  return c.id ? publish(c.id,igId,tok,log,check) : null;
}

async function postFacebook(q, page, check) {
  if (!check) return {error:{message:"no approved Facebook revision"}};
  const tok = page.access_token;
  const imgs = (q.images || []).slice(0, MAX_PHOTOS);
  if (imgs.length > 1) {
    const data = { message:q.caption, access_token:tok };
    for (const [i,u] of imgs.entries()) {
      await check();
      const x = await call(`${FB}/${page.id}/photos`, {url:u,published:"false",access_token:tok});
      if (!x.id) return x;
      data[`attached_media[${i}]`] = JSON.stringify({media_fbid:x.id});
    }
    await check(true);
    return call(`${FB}/${page.id}/feed`, data);
  }
  await check(true);
  return call(`${FB}/${page.id}/photos`, {url:q.image_url,message:q.caption,access_token:tok});
}

// "Just sold" Stories: one per waiting run, for verified sales in the last 14 days (cards from make_media.py).
async function soldStory(env, meta, now, prior, wait) {
  if (meta.last_sold_story && now - meta.last_sold_story < 20 * 60) return [];
  const manifest = await call(`${MEDIA}/manifest.json`);
  const doneSold = JSON.parse((await env.STATE.get("sold_done")) || "[]");
  const rows = await standaloneApprovals(env);
  const q = (manifest.sold || []).map(x => ({id:"sold:"+x.slug,kind:"sold_card",slug:x.slug,date:x.date,image_url:x.url}))
    .find(x => !doneSold.includes(x.slug) && receiptFor(rows,x,"instagram","story"));
  if (!q) return [];
  const check = await guardFor(env,q,"instagram","story",standaloneApprovals);
  if (!check) return [];
  const tok = env.IG_TOKEN;
  const acc = await call(`${FB}/me/accounts?fields=access_token,instagram_business_account&access_token=${tok}`);
  const page = (acc.data || []).find((a) => a.id===PAGE && a.instagram_business_account?.id===IG);
  if (!page) return ["sold story: no page"];
  const reservation=await book(env,"legacyStart",{subject:q.id,prior});
  if(!reservation)return [];
  try{
    if(reservation.delay)await wait(reservation.delay*1000);
    const log = [];
    const ig = await stories(q,page.instagram_business_account.id,tok,log,async final=>{
      if(!await book(env,"paceGuard",{token:reservation.token}))throw Error("posting gap claim expired");
      await check(final);
    });
    if (!ig) return log;
    doneSold.push(q.slug);
    await env.STATE.put("sold_done", JSON.stringify(doneSold.slice(-200)));
    await env.STATE.put("meta", JSON.stringify({ ...meta, last_sold_story: now }));
    return ["approved sold story posted", ...log];
  }finally{await book(env,"paceRelease",{token:reservation.token});}
}

async function run(env, wait=sleep) {
  const log = [];
  const now = Math.floor(Date.now() / 1000);
  const { hour } = pacific(now);
  if (hour < START_HOUR || hour >= END_HOUR) return ["outside posting hours"];

  let posted = JSON.parse((await env.STATE.get("posted")) || "{}");
  const meta = JSON.parse((await env.STATE.get("meta")) || "{}");
  if (meta.busy_until && meta.busy_until > now) return ["another run is posting"];
  // Meta said "request limit reached / we restrict certain activity": stop everything for 24 h, no retries.
  // Jay 2026-12-03: a Meta limit pauses only the channel that hit it. Instagram paused -> Facebook keeps posting,
  // and Instagram catches up on those posts after the pause. (blocked_until = Instagram pause, kept for old state.)
  const igBlocked = !!(meta.blocked_until && meta.blocked_until > now);
  if (meta.fb_blocked_until && meta.fb_blocked_until > now && igBlocked) return [`Instagram and Facebook both paused by Meta (IG until ${new Date(meta.blocked_until * 1000).toISOString()})`];
  const fbBlocked = !!(meta.fb_blocked_until && meta.fb_blocked_until > now);
  // The transactional group clock is authoritative. Keep old meta timing only
  // as the migration baseline; it cannot grant an independent start.
  const prior=previousPace(meta,posted);
  let reservation;

  try {
    const tok = env.IG_TOKEN;
    // tiny id list + one item (the full list costs too much CPU for the free plan's 10 ms)
    const rows = await standaloneApprovals(env);
    const live = await fresh(`${env.SITE}/feeds/ig-ids.json`);
    if (!Array.isArray(live)) return ["could not read the post queue"];
    const reserved=await routineReserved(env);
    const ids=live.filter(id=>typeof id==="string"&&!reserved.has(subjectKey(id)));
    // done = posted on both; also skip a post attempted in the last 24 h that didn't finish (never hammer one post)
    const recent = (t) => !!t && now - t < 86400;
    // Before companion claims were destination-local, the timer stamped both
    // attempts before starting Instagram. A long carousel/Story could then
    // end the invocation before Facebook was reached, while the shared stamp
    // suppressed Facebook for 24 hours. Recover that old shape once; a real
    // Facebook retry gets its own later stamp and retains the anti-hammer hold.
    const legacyFbPreclaim = (r) => !!r.media_id && !r.fb_id && !r.fb_claim &&
      !!r.attempt_at && r.fb_attempt_at === r.attempt_at;
    const laterInstagramDelivery = (id, after) => Object.entries(posted).some(([other,r]) =>
      other !== id && !!r.media_id && r.at > after);
    const recoveryNeedsInstagram = (id, r) => legacyFbPreclaim(r) &&
      !!r.fb_recovery_needs_ig_after && !laterInstagramDelivery(id,r.fb_recovery_needs_ig_after);
    const needsInstagram = (id) => {
      const r=posted[id] || {};
      return !r.media_id && !igBlocked && !recent(r.attempt_at) && !calendarPrior(posted,id,"instagram");
    };
    const instagramQid = ids.find(needsInstagram);
    // Keep the release barrier in posting history, not only in the current
    // feed. A temporarily removed failed item must not let another legacy
    // recovery jump ahead of unrelated Instagram work.
    const waitingForInstagram = Object.entries(posted).some(([id,r]) => recoveryNeedsInstagram(id,r));
    const done = (id) => {
      const r = posted[id] || {};
      const igDone = !!r.media_id || igBlocked || recent(r.attempt_at) || calendarPrior(posted,id,"instagram");
      // A failed recovery waits for its backoff. After that it still yields to
      // due Instagram work, but can retry when no Instagram delivery is due.
      // This avoids both starvation and stranding the final companion forever.
      const recoveryDeferred = legacyFbPreclaim(r) &&
        (r.fb_recovery_after > now || (recoveryNeedsInstagram(id,r) && !!instagramQid));
      const fbDone = !!r.fb_id || fbBlocked || recoveryDeferred || (!legacyFbPreclaim(r) && recent(r.fb_attempt_at)) || calendarPrior(posted,id,"facebook");
      return igDone && fbDone;
    };
    const reposts = JSON.parse((await env.STATE.get("reposts")) || "[]");
    const nPosts = Object.values(posted).filter((r) => r.media_id).length;
    const due = ids.filter(id => !done(id));
    // Once any recovery lookup fails, the next unrelated Instagram subject
    // wins over every legacy Facebook recovery (including one that has not
    // failed yet). Its real delivery is the release receipt for later retries.
    let qid = waitingForInstagram && instagramQid ? instagramQid : due[0];
    let repost = false;
    const rid = reposts.find(id => !calendarWeek(id) && ids.includes(id) && posted[id] && rows.some(r=>r.subject===id && r.purpose.endsWith("_repost")));   // still for sale
    if (rid && !igBlocked && !fbBlocked && (!qid || nPosts % REPOST_EVERY === REPOST_EVERY - 1)) { qid = rid; repost = true; }
    if (!qid) return [igBlocked ? "Instagram paused; nothing left for Facebook" : "no due routine revision",
      ...(!igBlocked&&rows.length?await soldStory(env,meta,now,prior,wait):[])];
    if (igBlocked) log.push(`Instagram paused by Meta until ${new Date(meta.blocked_until * 1000).toISOString()}: Facebook only`);
    const q = await fresh(`${env.SITE}/feeds/ig/${qid}.json`);
    if (q.id !== qid || !q.caption?.trim()) return ["held: invalid post"];
    const caption = q.caption;

    const acc = await call(`${FB}/me/accounts?fields=name,access_token,instagram_business_account,location&access_token=${tok}`);
    const page = (acc.data || []).find((a) => a.id===PAGE && a.instagram_business_account?.id===IG);
    if (!page) return [`token can't see the Page/Instagram: ${JSON.stringify(acc.error || {}).slice(0, 200)}`];
    const igId = page.instagram_business_account.id;
    const locId = page.location && page.location.city ? page.id : null;

    // Reserve before any Meta write. Even overlapping timer invocations share
    // the one subject lease; same-item destinations finish within it.
    reservation=await book(env,"legacyStart",{subject:q.id,prior});
    if(!reservation)return ["waiting: shared posting gap or reservation"];
    if(reservation.delay)await wait(reservation.delay*1000);
    posted=await env.STATE.get("posted","json");
    if(!posted||!await book(env,"paceGuard",{token:reservation.token}))return ["held: posting history or claim unavailable"];

    if (repost) {
      const rec = posted[q.id];
      log.push(`repost: ${q.id}`);
      const igCheck = await guardFor(env,q,"instagram","repost",standaloneApprovals);
      const fbCheck = await guardFor(env,q,"facebook","repost",standaloneApprovals);
      if (!igCheck && !fbCheck) return ["held: repost needs approval"];
      // Consume the slot before writing, even on an ambiguous network result.
      await env.STATE.put("reposts", JSON.stringify(reposts.filter(id=>id!==q.id)));
      const r = await postInstagram(q,igId,tok,locId,log,igCheck);
      const f = await postFacebook(q,page,fbCheck);
      const at = Math.floor(Date.now() / 1000);
      (rec.reposts = rec.reposts || []).push({ at, media_id: r && r[0], permalink: r && r[1], fb_id: f.post_id || f.id || null });

      if (r) { rec.at_last_repost = at; log.push(`instagram: ${r[1]}`); }
      await env.STATE.put("posted", JSON.stringify(posted));
      await env.STATE.put("meta", JSON.stringify({ ...meta, next_gap_min: reservation.gap/60000, busy_until: 0, last_post_at: at, last_run: { at, log } }));
      return log;
    }
    const rec = posted[q.id] || {};
    const recoverFbPreclaim = legacyFbPreclaim(rec);
    const igCheck = !rec.media_id && !igBlocked && !recent(rec.attempt_at) && !calendarPrior(posted,q.id,"instagram") && await routineGuard(env,q,"instagram","feed",reservation.token);
    let fbCheck = !rec.fb_id && rec.format!=="reel" && !fbBlocked && (recoverFbPreclaim || !recent(rec.fb_attempt_at)) && !calendarPrior(posted,q.id,"facebook") && await routineGuard(env,q,"facebook","feed",reservation.token);
    if (!igCheck && !fbCheck) return ["held: no current routine feed revision"];
    log.push(`item: ${q.id} ($${q.price})`);
    const head = caption.split("\n")[0].slice(0, 60);
    if (!rec.media_id && igCheck) {
      // Always look before posting: an earlier attempt may have gone live without being recorded
      // (Meta sometimes publishes and still returns an error). Never post the same caption twice.
      const recent = await call(`${FB}/${igId}/media?fields=id,caption,permalink,timestamp&limit=15&access_token=${tok}`);
      const hit = (recent.data || []).find((m) => (m.caption || "").startsWith(head));
      if (hit) { Object.assign(rec, { media_id: hit.id, permalink: hit.permalink, at: Math.floor(Date.parse(hit.timestamp) / 1000) || now, found_live: true, story_id: rec.story_id || "skipped (found live)" }); log.push(`instagram: already live, not posting again: ${hit.permalink}`); }
    }
    if (!rec.fb_id && fbCheck) {
      const fbHead = caption.split("\n")[0].slice(0, 60);
      const recentFb = await call(`${FB}/${page.id}/posts?fields=id,message&limit=15&access_token=${page.access_token}`);
      if (recoverFbPreclaim && !Array.isArray(recentFb.data)) {
        fbCheck = null;
        // A fail-closed lookup must not pin this legacy item at the front of
        // every later queue window. Defer only this companion until another
        // subject actually delivers on Instagram, then require the lookup again.
        rec.fb_recovery_after = now + 2 * 3600;
        rec.fb_recovery_needs_ig_after = now;
        posted[q.id] = rec;
        await env.STATE.put("posted", JSON.stringify(posted));
        log.push("facebook recovery held: recent post lookup unavailable");
      } else {
        const fhit = Array.isArray(recentFb.data) && recentFb.data.find((m) => (m.message || "").startsWith(fbHead));
        delete rec.fb_recovery_after;
        delete rec.fb_recovery_needs_ig_after;
        if (fhit) { rec.fb_id = fhit.id; rec.fb_story_id = rec.fb_story_id || "skipped (found live)"; log.push(`facebook: already live, not posting again: ${fhit.id}`); }
      }
    }
    if (!rec.media_id && igCheck) {
      rec.attempt_at = now;
      posted[q.id] = rec;
      await env.STATE.put("posted", JSON.stringify(posted));   // saved before posting, so a crash can't cause a repeat
    }
    if (!rec.media_id && igCheck) {
      let r = null, format = (q.images || []).length > 1 ? "carousel" : "photo";
      r = await postInstagram(q,igId,tok,locId,log,igCheck);
      if (r) {
        const at = Math.floor(Date.now() / 1000); const t = pacific(at);
        Object.assign(rec, { media_id: r[0], permalink: r[1], at, hour_pt: t.hour, weekday: t.weekday,
          category: q.category, price: q.price, tags: (caption.match(/#\w+/g) || []), photos: (q.images || []).length,
          pace: pace(at), format, tagset: (caption.match(/#\w+/g) || []).join(" "),
          via: "cloudflare" });
        log.push(`instagram: ${r[1]}`);
      }
    }
    if (rec.media_id) {
      posted[q.id] = rec;
      await env.STATE.put("posted", JSON.stringify(posted));
      if (!rec.story_id && !igBlocked) {
        const check = await routineGuard(env,q,"instagram","story",reservation.token);
        if (check) {
          rec.story_id = await stories(q,igId,tok,log,check) || "failed";
          await env.STATE.put("posted", JSON.stringify(posted));
        }
      }
    }
    if (!rec.fb_id && fbCheck) {
      // Claim Facebook immediately before its own irreversible write. This
      // keeps crash safety without pre-claiming it during Instagram work.
      delete rec.fb_recovery_after;
      delete rec.fb_recovery_needs_ig_after;
      rec.fb_attempt_at = Math.floor(Date.now() / 1000);
      rec.fb_claim = "local";
      posted[q.id] = rec;
      await env.STATE.put("posted", JSON.stringify(posted));
      const r = await postFacebook(q,page,fbCheck);
      if (r.post_id || r.id) { rec.fb_id = r.post_id || r.id; rec.fb_published_at = Math.floor(Date.now() / 1000); log.push(`facebook: https://www.facebook.com/${rec.fb_id}`); posted[q.id] = rec; await env.STATE.put("posted", JSON.stringify(posted)); }
      else log.push(`facebook failed: ${JSON.stringify(r.error).slice(0, 200)}`);
    }
    if (rec.fb_id && !rec.fb_story_id) rec.fb_story_id = "off";   // Jay 2026-12-03: no Facebook Stories
    if (Object.keys(rec).length) posted[q.id] = rec;
    await env.STATE.put("posted", JSON.stringify(posted));
    const lastLog = { at: now, log };
    // a Meta limit pauses only the channel that hit it, for 24 h
    const LIMIT = /request limit|restrict certain activity|2207051|"code":4[,}]|"code":32[,}]|"code":17[,}]/i;
    const fbLimit = log.find((l) => l.startsWith("facebook") && LIMIT.test(l));
    const igLimit = log.find((l) => !l.startsWith("facebook") && LIMIT.test(l));
    const extra = {
      ...(igLimit ? { blocked_until: now + 86400, blocked_reason: igLimit.slice(0, 160) } : {}),
      ...(fbLimit ? { fb_blocked_until: now + 86400, fb_blocked_reason: fbLimit.slice(0, 160) } : {}),
    };
    // last_post_at on every attempt (success or not), so a failure still waits the full gap
    await env.STATE.put("meta", JSON.stringify({ ...meta, ...extra, next_gap_min: reservation.gap/60000, busy_until: 0, last_post_at: now, last_run: lastLog }));
    return log;
  } catch (e) {
    return [...log, "held: posting check failed"];
  } finally {
    if(reservation)await book(env,"paceRelease",{token:reservation.token});
  }
}

// ---- Comment replies (Jay 2026-12-05: "automated follow system", no follow/like bots) ----
// Answers questions under our own Instagram + Facebook Page posts, from the item's own feed data only
// (price + link + phone). Never likes, follows or DMs anyone. Human pace: one pass every 20 min,
// 7 AM–11 PM PT, max 3 replies a pass and 20 a day, comments 5 min–3 days old, 30–120 s between replies.
// Turns itself on only when the token has the comment permissions (checked every 6 h).
const REPLY_PERMS = { ig: ["instagram_manage_comments"], fb: ["pages_manage_engagement", "pages_read_user_content"] };
const ASKS = /\?|\$|\b(price|how much|cost|available|avail|still|size|measure|measurements|ship|shipping|sold|buy|interested|want it|dm|pm|info|offer|trade|hold|pick ?up|local|where)\b/i;
const SHOP = "https://thriftyflippaz.com/shop/";

function money(p) {
  const n = Number(p);
  return Number.isFinite(n) && n > 0 ? `$${n % 1 ? n.toFixed(2) : n}` : null;
}

async function replyText(env, qid, user) {
  const at = user ? `@${user} ` : "";
  const q = qid ? await call(`${env.SITE}/feeds/ig/${qid}.json`) : {};
  const price = q && q.kind === "item" ? money(q.price) : null;
  if (price) return `${at}Thanks for asking! It's ${price}. Photos, size and details: ${SHOP}${q.id}/ or text 707-560-3071.`;
  return `${at}Thanks! Text 707-560-3071 or message us anytime. What's for sale right now: ${SHOP}`;
}

async function replies(env) {
  const now = Math.floor(Date.now() / 1000);
  const { hour } = pacific(now);
  if (hour < START_HOUR || hour >= END_HOUR) return ["replies: outside hours"];
  const meta = JSON.parse((await env.STATE.get("meta")) || "{}");
  const r = meta.replies || {};
  if (r.at && now - r.at < 20 * 60) return ["replies: checked recently"];
  const tok = env.IG_TOKEN;
  let perms = r.perms;
  if (!perms || now - (r.perms_at || 0) > 6 * 3600) {
    const pj = await call(`${FB}/me/permissions?access_token=${tok}`);
    perms = (pj.data || []).filter((x) => x.status === "granted").map((x) => x.permission);
    r.perms_at = now;
  }
  const igOn = REPLY_PERMS.ig.every((x) => perms.includes(x));
  const fbOn = REPLY_PERMS.fb.every((x) => perms.includes(x));
  const day = new Date((now - 8 * 3600) * 1000).toISOString().slice(0, 10);
  if (r.day !== day) { r.day = day; r.today = 0; }
  const log = [];
  const save = async () => {
    const m = JSON.parse((await env.STATE.get("meta")) || "{}");
    await env.STATE.put("meta", JSON.stringify({ ...m, replies: { ...r, perms, at: now, ig_on: igOn, fb_on: fbOn,
      missing: [...REPLY_PERMS.ig, ...REPLY_PERMS.fb].filter((x) => !perms.includes(x)), last: log } }));
  };
  if (!igOn && !fbOn) { log.push("off: token lacks comment permissions"); await save(); return log; }

  const replied = new Set(JSON.parse((await env.STATE.get("replied")) || "[]"));
  const posted = JSON.parse((await env.STATE.get("posted")) || "{}");
  const byIg = {}, byFb = {};
  for (const [id, rec] of Object.entries(posted)) {
    if (rec.media_id) byIg[rec.media_id] = id;
    if (rec.fb_id) { byFb[rec.fb_id] = id; byFb[String(rec.fb_id).split("_").pop()] = id; }
  }
  const acc = await call(`${FB}/me/accounts?fields=access_token,instagram_business_account{id,username}&access_token=${tok}`);
  const page = (acc.data || []).find((a) => a.id===PAGE && a.instagram_business_account?.id===IG);
  if (!page) { log.push("can't see the Page"); await save(); return log; }
  const me = page.instagram_business_account.username;
  const fresh = (iso) => { const t = Date.parse(iso) / 1000; return now - t > 300 && now - t < 3 * 86400; };
  const todo = [];   // {where, id, text}
  if (igOn) {
    const m = await call(`${FB}/${page.instagram_business_account.id}/media?fields=id,comments.limit(25){id,text,username,timestamp,replies{username}}&limit=12&access_token=${tok}`);
    for (const post of m.data || []) for (const c of (post.comments && post.comments.data) || []) {
      if (replied.has(c.id) || c.username === me || !fresh(c.timestamp) || /https?:\/\//i.test(c.text || "") || !ASKS.test(c.text || "")) continue;
      if (((c.replies && c.replies.data) || []).some((x) => x.username === me)) { replied.add(c.id); continue; }
      todo.push({ where: "ig", id: c.id, qid: byIg[post.id], user: c.username });
    }
  }
  if (fbOn) {
    const f = await call(`${FB}/${page.id}/feed?fields=id,comments.limit(25){id,message,from,created_time,comments.limit(10){from}}&limit=12&access_token=${page.access_token}`);
    for (const post of f.data || []) for (const c of (post.comments && post.comments.data) || []) {
      if (replied.has(c.id) || (c.from && c.from.id === page.id) || !fresh(c.created_time) || /https?:\/\//i.test(c.message || "") || !ASKS.test(c.message || "")) continue;
      if (((c.comments && c.comments.data) || []).some((x) => x.from && x.from.id === page.id)) { replied.add(c.id); continue; }
      todo.push({ where: "fb", id: c.id, qid: byFb[post.id] || byFb[post.id.split("_").pop()] });
    }
  }
  let n = 0;
  for (const t of todo) {
    if (n >= 3 || r.today >= 20) break;
    if (n) await sleep(rand(30, 120) * 1000);
    const text = await replyText(env, t.qid, t.where === "ig" ? t.user : null);
    const res = t.where === "ig"
      ? await call(`${FB}/${t.id}/replies`, { message: text, access_token: tok })
      : await call(`${FB}/${t.id}/comments`, { message: text, access_token: page.access_token });
    replied.add(t.id);   // one attempt per comment, success or not
    if (res.id) { n++; r.today++; log.push(`${t.where} reply`); }
    else { log.push(`${t.where} error ${JSON.stringify(res.error || {}).slice(0, 120)}`); if (res.error && [4, 17, 32, 613].includes(res.error.code)) break; }
  }
  await env.STATE.put("replied", JSON.stringify([...replied].slice(-1000)));
  if (!todo.length) log.push("nothing to answer");
  await save();
  return log;
}

const PAUSED = false; // Jay 2026-12-03: resume after the duplicate fix, with a test post

export default {
  // Await the run directly: scheduled() may run up to 15 min, but ctx.waitUntil() work is cut
  // off after ~30 s (Cloudflare docs), which killed every post during its random-minute wait.
  async scheduled(event, env, ctx) {
    // PAUSED = true stops every post (feed posts and Stories).
    if (PAUSED) { console.log("paused"); return; }
    // Jay 2026-12-15: generic posts and carousels keep their own automatic schedule (run).
    // The /day approval page is only for real content videos (dispatch). Both run every tick.
    const day = await dispatch(env,{call,guardFor,stories,postFacebook,postInstagram})
      .catch(e => [`day queue error: ${String(e).slice(0, 200)}`]);
    const rl = await replies(env).catch(() => ["Replies unavailable"]);
    const log = await run(env);
    console.log([...day, ...rl, ...log].join(" | "));
  },
  async fetch(req, env) {
    const url = new URL(req.url);
    if(url.pathname==="/day" || url.pathname.startsWith("/day/")){
      try {return await review(req,env);}
      catch {return Response.json({error:"Cannot complete this request. Refresh to check the current schedule."},
        {status:409,headers:{"Cache-Control":"private,no-store"}});}
    }
    // Only the owner-private dashboard holds the read capability. Store its SHA-256 verifier here.
    if (url.pathname === "/api/ops-live") {
      const headers = {"Cache-Control":"private, no-store", "X-Robots-Tag":"noindex"};
      const authorization = req.headers.get("Authorization") || "";
      if (req.method !== "GET" || !/^Bearer [A-Za-z0-9_-]{64}$/.test(authorization)) return new Response("Forbidden", {status:403,headers});
      const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(authorization.slice(7)));
      if (Array.from(new Uint8Array(digest), n=>n.toString(16).padStart(2,"0")).join("") !== "a527f22cea21c68d95624276afef920fe23f02221e2d7c9f1e7ede65a5f15ffe") return new Response("Forbidden", {status:403,headers});
      const [snapshot, list] = await Promise.all([env.STATE.get("tfops:snapshot","json"),env.STATE.list({prefix:"tfops:event:",limit:25})]);
      const events = await Promise.all(list.keys.map(k=>env.STATE.get(k.name,"json")));
      return Response.json({asOf:new Date().toISOString(),snapshot,events:events.filter(Boolean)}, {headers});
    }
    if (url.pathname === "/ops-publisher-switch") return Response.json({enabled: !PAUSED});
    if (url.pathname === "/posted.json") {
      return new Response((await env.STATE.get("posted")) || "{}", { headers: { "Content-Type": "application/json" } });
    }
    if (url.pathname === "/dry") {   // read-only check: what would post next (posts nothing)
      const posted = JSON.parse((await env.STATE.get("posted")) || "{}");
      const ids = await call(`${env.SITE}/feeds/ig-ids.json`);
      const qid = Array.isArray(ids) ? ids.find((id) => !(posted[id] && posted[id].media_id && posted[id].fb_id)) : null;
      const q = qid ? await call(`${env.SITE}/feeds/ig/${qid}.json`) : {};
      const manifest = await call(`${MEDIA}/manifest.json`);
      const meta = JSON.parse((await env.STATE.get("meta")) || "{}");
      return Response.json({ queue: Array.isArray(ids) ? ids.length : ids, next: qid, photos: (q.images || []).length,
        reel_ready: !!(manifest.reels && manifest.reels[qid]), auto_video: "approved videos only; generic posts automatic", routine_feed: routineKinds.has(q.kind), feed_receipt: !!receiptFor(await approvedQueue(env),q,"instagram","feed"),
        pace_now: pace(Math.floor(Date.now() / 1000)), meta });
    }
    if (url.pathname === "/status") {
      return new Response((await env.STATE.get("meta")) || "{}", { headers: { "Content-Type": "application/json" } });
    }
    return new Response("Thrifty Flippaz poster. /posted.json, /status\n");
  },
};


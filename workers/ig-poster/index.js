// Thrifty Flippaz Instagram + Facebook Page poster, on Cloudflare's timer (free, doesn't skip).
// Same rules as scripts/ig_publish.py, which stands down once this is live:
//   - posts 7 AM–11 PM Pacific, one post at a time, random minute. Pace (Jay, 2026-12-03: "between
//     one and two" an hour) alternates in 12-hour blocks: "B" 30–45 min apart, "A" 40–60 min apart. 7 AM–7 PM and 7 PM–7 AM
//     swap pace every day, so every hour gets both paces and the stats can compare them.
//   - carousel from the item's eBay photos (feed "images"), else the site photo
//   - Instagram post + Story, Facebook Page post (all photos) + Story, Page location tag
//   - records hour/day/type/price/tags per post for the what-hits stats
// State lives in KV (binding STATE): "posted" (same shape as data/ig/posted.json), "meta".
// Secrets: IG_TOKEN (Meta token, set by the deploy job from GitHub's METATOKEN2). Never logged.
// Read-only endpoint: /posted.json (used by the nightly stats job and the GitHub publisher).
// Also answers questions in comments on our own posts (replies(), below); status under meta.replies in /status.

const FB = "https://graph.facebook.com/v21.0";
const UA = { "User-Agent": "Mozilla/5.0 (compatible; tf-ig-poster/1.0; +https://www.thriftyflippaz.com)" };
const START_HOUR = 7, END_HOUR = 23;          // Pacific
const PACES = { A: [55, 75], B: [45, 60] };   // minutes between posts: ~1 an hour while restarting after the Dec 3 limit (Jay asked 1–2/h)
const GAP_MIN = PACES.B[0];
const MAX_PHOTOS = 8;                         // keeps one run under the free plan's 50 requests
const MEDIA = "https://tf-media.pages.dev";   // Reels + SOLD cards (scripts/make_media.py)
// Hashtag test: the two place tags rotate per post; stats rank the sets (tagset field).
const TAGSETS = [["#santacruzvintage", "#bayareavintage"], ["#vintagefinds", "#thriftfinds"], ["#vintageshop", "#resellercommunity"]];
const REPOST_EVERY = 6;                       // every 6th post slot is a winner repost, when there are any

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const rand = (a, b) => a + Math.floor(Math.random() * (b - a + 1));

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

async function publish(cid, igId, tok, log) {
  let st = null;
  for (let i = 0; i < 4; i++) {
    st = (await call(`${FB}/${cid}?fields=status_code&access_token=${tok}`)).status_code;
    if (["FINISHED", "ERROR", "EXPIRED"].includes(st)) break;
    await sleep(5000);
  }
  if (st !== "FINISHED") { log.push(`container status ${st}`); return null; }
  const p = await call(`${FB}/${igId}/media_publish`, { creation_id: cid, access_token: tok });
  if (!p.id) { log.push(`publish failed: ${JSON.stringify(p.error).slice(0, 200)}`); return null; }
  return p.id;
}

async function postInstagram(q, igId, tok, locId, log) {
  const imgs = (q.images || []).slice(0, MAX_PHOTOS);
  const base = { caption: q.caption, access_token: tok };
  if (locId) base.location_id = locId;
  let c = null;
  if (imgs.length > 1) {
    const kids = [];
    for (const u of imgs) {
      const k = await call(`${FB}/${igId}/media`, { image_url: u, is_carousel_item: "true", access_token: tok });
      if (k.id) kids.push(k.id);
    }
    if (kids.length >= 2) {
      c = await call(`${FB}/${igId}/media`, { ...base, media_type: "CAROUSEL", children: kids.join(",") });
      if (c.error && JSON.stringify(c.error).toLowerCase().includes("location")) {
        delete base.location_id;
        c = await call(`${FB}/${igId}/media`, { ...base, media_type: "CAROUSEL", children: kids.join(",") });
      }
      if (c.id) log.push(`carousel: ${kids.length} photos`);
    }
  }
  if (!c || !c.id) {
    const single = { ...base, image_url: q.image_url };
    if (q.alt_text) single.alt_text = q.alt_text;
    c = await call(`${FB}/${igId}/media`, single);
    if (c.error && JSON.stringify(c.error).toLowerCase().includes("location")) {
      delete single.location_id; c = await call(`${FB}/${igId}/media`, single);
    }
    if (c.error && JSON.stringify(c.error).includes("alt_text")) {
      delete single.alt_text; c = await call(`${FB}/${igId}/media`, single);
    }
  }
  if (!c.id) { log.push(`instagram create failed: ${JSON.stringify(c.error).slice(0, 200)}`); return null; }
  const mid = await publish(c.id, igId, tok, log);
  if (!mid) return null;
  const link = (await call(`${FB}/${mid}?fields=permalink&access_token=${tok}`)).permalink || "";
  return [mid, link];
}

async function postReel(q, url, caption, igId, tok, locId, log) {
  const p = { media_type: "REELS", video_url: url, caption, share_to_feed: "true", access_token: tok };
  if (locId) p.location_id = locId;
  let c = await call(`${FB}/${igId}/media`, p);
  if (c.error && JSON.stringify(c.error).toLowerCase().includes("location")) { delete p.location_id; c = await call(`${FB}/${igId}/media`, p); }
  if (!c.id) { log.push(`reel create failed: ${JSON.stringify(c.error).slice(0, 200)}`); return null; }
  let st = null;
  for (let i = 0; i < 20; i++) {           // video processing: up to ~5 min
    await sleep(15000);
    st = (await call(`${FB}/${c.id}?fields=status_code&access_token=${tok}`)).status_code;
    if (["FINISHED", "ERROR", "EXPIRED"].includes(st)) break;
  }
  if (st !== "FINISHED") { log.push(`reel status ${st}`); return null; }
  const r = await call(`${FB}/${igId}/media_publish`, { creation_id: c.id, access_token: tok });
  if (!r.id) { log.push(`reel publish failed: ${JSON.stringify(r.error).slice(0, 200)}`); return null; }
  return [r.id, (await call(`${FB}/${r.id}?fields=permalink&access_token=${tok}`)).permalink || ""];
}

async function stories(imageUrl, igId, tok, page, log) {
  const c = await call(`${FB}/${igId}/media`, { image_url: imageUrl, media_type: "STORIES", access_token: tok });
  const ig = c.id ? (await publish(c.id, igId, tok, log)) || "failed" : "failed";
  // Jay 2026-12-03: no Facebook Stories (they repeat the feed post right next to them). Instagram only.
  return [ig, "off"];
}

const fbText = (cap) => cap.replace(/(Shop it|Read it|Full calendar with links): (thriftyflippaz\.com\/\S+) \(link in bio\)/, "$1: https://$2");

async function postFacebook(q, page) {
  const tok = page.access_token;
  const imgs = (q.images || []).slice(0, MAX_PHOTOS);
  if (imgs.length > 1) {
    const ids = [];
    for (const u of imgs) {
      const x = await call(`${FB}/${page.id}/photos`, { url: u, published: "false", access_token: tok });
      if (x.id) ids.push(x.id);
    }
    if (ids.length >= 2) {
      const data = { message: fbText(q.caption), access_token: tok };
      ids.forEach((id, i) => { data[`attached_media[${i}]`] = JSON.stringify({ media_fbid: id }); });
      const r = await call(`${FB}/${page.id}/feed`, data);
      if (r.id) return r;
    }
  }
  return call(`${FB}/${page.id}/photos`, { url: q.image_url, message: fbText(q.caption), access_token: tok });
}

// "Just sold" Stories: one per waiting run, for verified sales in the last 14 days (cards from make_media.py).
async function soldStory(env, meta, now) {
  if (meta.last_sold_story && now - meta.last_sold_story < 20 * 60) return [];
  const manifest = await call(`${MEDIA}/manifest.json`);
  const doneSold = JSON.parse((await env.STATE.get("sold_done")) || "[]");
  const approved = manifest.approved || [];
  const s = (manifest.sold || []).find((x) => !doneSold.includes(x.slug) && approved.includes("sold:" + x.slug));
  if (!s) return [];
  const tok = env.IG_TOKEN;
  const acc = await call(`${FB}/me/accounts?fields=access_token,instagram_business_account&access_token=${tok}`);
  const page = (acc.data || []).find((a) => a.instagram_business_account);
  if (!page) return ["sold story: no page"];
  const log = [];
  let ig, fb;
  if (AUTO_VIDEO && s.video) {   // motion SOLD story on Instagram; Facebook gets the still card
    const igId = page.instagram_business_account.id;
    const c = await call(`${FB}/${igId}/media`, { media_type: "STORIES", video_url: s.video, access_token: tok });
    let st = null;
    for (let i = 0; c.id && i < 16; i++) {
      await sleep(15000);
      st = (await call(`${FB}/${c.id}?fields=status_code&access_token=${tok}`)).status_code;
      if (["FINISHED", "ERROR", "EXPIRED"].includes(st)) break;
    }
    const pub = st === "FINISHED" ? await call(`${FB}/${igId}/media_publish`, { creation_id: c.id, access_token: tok }) : {};
    ig = pub.id || "failed";
    if (!pub.id) log.push(`sold video story: ${st || JSON.stringify(c.error || {}).slice(0, 150)}`);
    fb = "off";   // no Facebook Stories
  } else {
    [ig, fb] = await stories(s.url, page.instagram_business_account.id, tok, page, log);
  }
  doneSold.push(s.slug);
  await env.STATE.put("sold_done", JSON.stringify(doneSold.slice(-200)));
  await env.STATE.put("meta", JSON.stringify({ ...meta, last_sold_story: now }));
  return [`sold story ${s.slug}: instagram ${ig === "failed" ? "skipped" : "posted"}, facebook ${fb === "failed" ? "skipped" : "posted"}`, ...log];
}

async function run(env, force = false) {
  const log = [];
  const now = Math.floor(Date.now() / 1000);
  const { hour } = pacific(now);
  if (!force && (hour < START_HOUR || hour >= END_HOUR)) return ["outside posting hours"];

  const posted = JSON.parse((await env.STATE.get("posted")) || "{}");
  const meta = JSON.parse((await env.STATE.get("meta")) || "{}");
  const last = Math.max(meta.last_post_at || 0, ...Object.values(posted).map((r) => r.at || 0));
  const gap = (meta.next_gap_min || GAP_MIN) * 60;
  if (meta.busy_until && meta.busy_until > now) return ["another run is posting"];
  // Meta said "request limit reached / we restrict certain activity": stop everything for 24 h, no retries.
  // Jay 2026-12-03: a Meta limit pauses only the channel that hit it. Instagram paused -> Facebook keeps posting,
  // and Instagram catches up on those posts after the pause. (blocked_until = Instagram pause, kept for old state.)
  const igBlocked = !!(meta.blocked_until && meta.blocked_until > now);
  if (meta.fb_blocked_until && meta.fb_blocked_until > now && igBlocked) return [`Instagram and Facebook both paused by Meta (IG until ${new Date(meta.blocked_until * 1000).toISOString()})`];
  const fbBlocked = !!(meta.fb_blocked_until && meta.fb_blocked_until > now);
  if (!force && now - last < gap) {
    const w = [`waiting: last post ${Math.round((now - last) / 60)} min ago, gap ${gap / 60}`];
    return w.concat(await soldStory(env, meta, now).catch((e) => [`sold story error: ${e}`]));
  }
  await env.STATE.put("meta", JSON.stringify({ ...meta, busy_until: now + 600 }));

  try {
    const tok = env.IG_TOKEN;
    // tiny id list + one item (the full list costs too much CPU for the free plan's 10 ms)
    const ids = await call(`${env.SITE}/feeds/ig-ids.json`);
    if (!Array.isArray(ids)) return ["could not read the post queue"];
    // done = posted on both; also skip a post attempted in the last 24 h that didn't finish (never hammer one post)
    const recent = (t) => !!t && now - t < 86400;
    const done = (id) => {
      const r = posted[id] || {};
      const igDone = !!r.media_id || igBlocked || recent(r.attempt_at);
      const fbDone = !!r.fb_id || fbBlocked || recent(r.fb_attempt_at);
      return igDone && fbDone;
    };
    const reposts = JSON.parse((await env.STATE.get("reposts")) || "[]");
    const nPosts = Object.values(posted).filter((r) => r.media_id).length;
    let qid = ids.find((id) => !done(id));
    let repost = false;
    const rid = reposts.find((id) => ids.includes(id));   // still for sale
    if (rid && !igBlocked && !fbBlocked && (!qid || nPosts % REPOST_EVERY === REPOST_EVERY - 1)) { qid = rid; repost = true; }
    if (!qid) return [igBlocked ? "Instagram paused; nothing left for Facebook" : "queue empty: everything is posted"];
    if (igBlocked) log.push(`Instagram paused by Meta until ${new Date(meta.blocked_until * 1000).toISOString()}: Facebook only`);
    const q = await call(`${env.SITE}/feeds/ig/${qid}.json`);
    if (!q.id) return [`could not read item ${qid}`];
    // hashtag test: swap the place-tag pair
    const tagset = (nPosts % TAGSETS.length);
    const caption = (repost ? "Still available.\n" : "") + q.caption.replace(TAGSETS[0].join(" "), TAGSETS[tagset].join(" "));
    const manifest = await call(`${MEDIA}/manifest.json`);
    // Jay reviews generated media first: only ids in manifest.approved may post.
    const approved = manifest.approved || [];
    // Jay 2026-11-30: videos are posted by Jay in the Instagram app (he adds the music); never automatically.
    const reelUrl = AUTO_VIDEO && !repost && approved.includes(q.id) && manifest.reels && manifest.reels[q.id];
    const track = reelUrl && manifest.music && manifest.music[q.id];
    const reelCaption = track && track.license !== "cc0"   // CC BY music needs a credit line
      ? `${caption}\n\nMusic: "${track.title}" by ${track.creator} (CC BY, ${track.foreign_landing_url})` : caption;

    const acc = await call(`${FB}/me/accounts?fields=name,access_token,instagram_business_account,location&access_token=${tok}`);
    const page = (acc.data || []).find((a) => a.instagram_business_account);
    if (!page) return [`token can't see the Page/Instagram: ${JSON.stringify(acc.error || {}).slice(0, 200)}`];
    const igId = page.instagram_business_account.id;
    const locId = page.location && page.location.city ? page.id : null;

    // random minute: wait 0–9 min (wall-clock wait is free on Workers)
    if (!force) await sleep(rand(0, 540) * 1000);

    if (repost) {
      const rec = posted[q.id];
      log.push(`repost: ${q.id}`);
      const r = await postInstagram({ ...q, caption }, igId, tok, locId, log);
      const f = await postFacebook({ ...q, caption }, page);
      const at = Math.floor(Date.now() / 1000);
      (rec.reposts = rec.reposts || []).push({ at, media_id: r && r[0], permalink: r && r[1], fb_id: f.post_id || f.id || null });
      await env.STATE.put("reposts", JSON.stringify(reposts.filter((id) => id !== q.id)));
      if (r) { rec.at_last_repost = at; log.push(`instagram: ${r[1]}`); }
      await env.STATE.put("posted", JSON.stringify(posted));
      const p = PACES[pace(at)];
      await env.STATE.put("meta", JSON.stringify({ ...meta, next_gap_min: rand(p[0], p[1]), busy_until: 0, last_post_at: at, last_run: { at, log } }));
      return log;
    }
    const rec = posted[q.id] || {};
    log.push(`item: ${q.id} ($${q.price})`);
    const head = caption.split("\n")[0].slice(0, 60);
    if (!rec.media_id && !igBlocked) {
      // Always look before posting: an earlier attempt may have gone live without being recorded
      // (Meta sometimes publishes and still returns an error). Never post the same caption twice.
      const recent = await call(`${FB}/${igId}/media?fields=id,caption,permalink,timestamp&limit=15&access_token=${tok}`);
      const hit = (recent.data || []).find((m) => (m.caption || "").startsWith(head));
      if (hit) { Object.assign(rec, { media_id: hit.id, permalink: hit.permalink, at: Math.floor(Date.parse(hit.timestamp) / 1000) || now, found_live: true, story_id: rec.story_id || "skipped (found live)" }); log.push(`instagram: already live, not posting again: ${hit.permalink}`); }
    }
    if (!rec.fb_id && !fbBlocked) {
      const fbHead = fbText(caption).split("\n")[0].slice(0, 60);
      const recentFb = await call(`${FB}/${page.id}/posts?fields=id,message&limit=15&access_token=${page.access_token}`);
      const fhit = (recentFb.data || []).find((m) => (m.message || "").startsWith(fbHead));
      if (fhit) { rec.fb_id = fhit.id; rec.fb_story_id = rec.fb_story_id || "skipped (found live)"; log.push(`facebook: already live, not posting again: ${fhit.id}`); }
    }
    if ((!rec.media_id && !igBlocked) || (!rec.fb_id && !fbBlocked)) {
      if (!rec.media_id && !igBlocked) rec.attempt_at = now;
      if (!rec.fb_id && !fbBlocked) rec.fb_attempt_at = now;
      posted[q.id] = rec;
      await env.STATE.put("posted", JSON.stringify(posted));   // saved before posting, so a crash can't cause a repeat
    }
    if (!rec.media_id && !igBlocked) {
      let r = null, format = (q.images || []).length > 1 ? "carousel" : "photo";
      if (reelUrl) {
        r = await postReel(q, reelUrl, reelCaption, igId, tok, locId, log);
        if (r) { format = "reel"; log.push("format: reel"); }
      }
      if (!r) r = await postInstagram({ ...q, caption }, igId, tok, locId, log);
      if (r) {
        const at = Math.floor(Date.now() / 1000); const t = pacific(at);
        Object.assign(rec, { media_id: r[0], permalink: r[1], at, hour_pt: t.hour, weekday: t.weekday,
          category: q.category, price: q.price, tags: (caption.match(/#\w+/g) || []), photos: (q.images || []).length,
          pace: pace(at), format, tagset: TAGSETS[tagset].join(" "),
          via: "cloudflare" });
        log.push(`instagram: ${r[1]}`);
      }
    }
    if (rec.media_id && !rec.story_id) {
      const c = await call(`${FB}/${igId}/media`, { image_url: q.story_url || q.image_url, media_type: "STORIES", access_token: tok });
      rec.story_id = c.id ? (await publish(c.id, igId, tok, log)) || "failed" : "failed";
      log.push(`instagram story: ${rec.story_id === "failed" ? "skipped" : "posted"}`);
    }
    if (!rec.fb_id && !fbBlocked) {
      const r = rec.format === "reel"
        ? await call(`${FB}/${page.id}/videos`, { file_url: reelUrl, description: fbText(caption), access_token: page.access_token })
        : await postFacebook({ ...q, caption }, page);
      if (r.post_id || r.id) { rec.fb_id = r.post_id || r.id; rec.fb_published_at = Math.floor(Date.now() / 1000); log.push(`facebook: https://www.facebook.com/${rec.fb_id}`); posted[q.id] = rec; await env.STATE.put("posted", JSON.stringify(posted)); }
      else log.push(`facebook failed: ${JSON.stringify(r.error).slice(0, 200)}`);
    }
    if (rec.fb_id && !rec.fb_story_id) rec.fb_story_id = "off";   // Jay 2026-12-03: no Facebook Stories
    if (Object.keys(rec).length) posted[q.id] = rec;
    await env.STATE.put("posted", JSON.stringify(posted));
    const lastLog = { at: now, log };
    const p = PACES[pace(Math.floor(Date.now() / 1000))];
    // a Meta limit pauses only the channel that hit it, for 24 h
    const LIMIT = /request limit|restrict certain activity|2207051|"code":4[,}]|"code":32[,}]|"code":17[,}]/i;
    const fbLimit = log.find((l) => l.startsWith("facebook") && LIMIT.test(l));
    const igLimit = log.find((l) => !l.startsWith("facebook") && LIMIT.test(l));
    const extra = {
      ...(igLimit ? { blocked_until: now + 86400, blocked_reason: igLimit.slice(0, 160) } : {}),
      ...(fbLimit ? { fb_blocked_until: now + 86400, fb_blocked_reason: fbLimit.slice(0, 160) } : {}),
    };
    // last_post_at on every attempt (success or not), so a failure still waits the full gap
    await env.STATE.put("meta", JSON.stringify({ ...meta, ...extra, next_gap_min: rand(p[0], p[1]), busy_until: 0, last_post_at: now, last_run: lastLog }));
    return log;
  } catch (e) {
    await env.STATE.put("meta", JSON.stringify({ ...meta, busy_until: 0 }));
    return [...log, `error: ${String(e).slice(0, 200)}`];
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
  const page = (acc.data || []).find((a) => a.instagram_business_account);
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

const AUTO_VIDEO = false; // Jay 2026-11-30: no automatic Reels or video Stories; he posts videos himself with in-app music
const PAUSED = false; // Jay 2026-12-03: resume after the duplicate fix, with a test post

export default {
  // Await the run directly: scheduled() may run up to 15 min, but ctx.waitUntil() work is cut
  // off after ~30 s (Cloudflare docs), which killed every post during its random-minute wait.
  async scheduled(event, env, ctx) {
    // PAUSED = true stops every post (feed posts and Stories).
    if (PAUSED) { console.log("paused"); return; }
    const rl = await replies(env).catch((e) => [`replies error: ${String(e).slice(0, 200)}`]);
    const log = await run(env);
    console.log([...rl, ...log].join(" | "));
  },
  async fetch(req, env) {
    const url = new URL(req.url);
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
        reel_ready: !!(manifest.reels && manifest.reels[qid]), reel_approved: (manifest.approved || []).includes(qid),
        pace_now: pace(Math.floor(Date.now() / 1000)), meta });
    }
    if (url.pathname === "/status") {
      return new Response((await env.STATE.get("meta")) || "{}", { headers: { "Content-Type": "application/json" } });
    }
    return new Response("Thrifty Flippaz poster. /posted.json, /status\n");
  },
};

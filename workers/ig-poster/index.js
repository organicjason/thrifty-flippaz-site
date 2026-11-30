// Thrifty Flippaz Instagram + Facebook Page poster, on Cloudflare's timer (free, doesn't skip).
// Same rules as scripts/ig_publish.py, which stands down once this is live:
//   - posts 7 AM–11 PM Pacific, one item at a time, random minute. Pace alternates in 12-hour
//     blocks (Jay, 2026-11-29): "B" 20–30 min apart, "A" 30–45 min apart. 7 AM–7 PM and 7 PM–7 AM
//     swap pace every day, so every hour gets both paces and the stats can compare them.
//   - carousel from the item's eBay photos (feed "images"), else the site photo
//   - Instagram post + Story, Facebook Page post (all photos) + Story, Page location tag
//   - records hour/day/type/price/tags per post for the what-hits stats
// State lives in KV (binding STATE): "posted" (same shape as data/ig/posted.json), "meta".
// Secrets: IG_TOKEN (Meta token, set by the deploy job from GitHub's METATOKEN2). Never logged.
// Read-only endpoint: /posted.json (used by the nightly stats job and the GitHub publisher).

const FB = "https://graph.facebook.com/v21.0";
const UA = { "User-Agent": "Mozilla/5.0 (compatible; tf-ig-poster/1.0; +https://www.thriftyflippaz.com)" };
const START_HOUR = 7, END_HOUR = 23;          // Pacific
const PACES = { A: [30, 45], B: [20, 30] };   // minutes between posts
const GAP_MIN = PACES.B[0];
const MAX_PHOTOS = 8;                         // keeps one run under the free plan's 50 requests
const MEDIA = "https://tf-media.pages.dev";   // Reels + SOLD cards (scripts/make_media.py)
// Hashtag test: the two place tags rotate per post; stats rank the sets (tagset field).
const TAGSETS = [["#santacruzvintage", "#bayareavintage"], ["#vintagefinds", "#thriftfinds"], ["#vintageshop", "#resellercommunity"]];
const REPOST_EVERY = 6;                       // every 6th post slot is a winner repost, when there are any

// Daily GitHub jobs, started by this timer (GitHub's own schedule skipped almost every run:
// 4 timed runs in 2 days across all jobs, 2026-11-28..30). Pacific time; each fires once a day
// between its time and 7 AM. Skips a job that already ran since its time today (GitHub's own
// schedule or a manual run), so the two never double up. Needs Worker secret GH_DISPATCH
// (fine-grained token, this repo only, Actions: write), set by ig-worker-deploy.yml.
const REPO = "organicjason/thrifty-flippaz-site";
const KICKS = [
  { wf: "ebay-nightly.yml", h: 1, m: 17 },
  { wf: "media.yml", h: 4, m: 47 },
  { wf: "ig-stats.yml", h: 5, m: 13 },
  { wf: "indexnow.yml", h: 6, m: 23 },
];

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

function pacificClock(ts) {
  const parts = Object.fromEntries(new Intl.DateTimeFormat("en-CA", {
    timeZone: "America/Los_Angeles", year: "numeric", month: "2-digit", day: "2-digit",
    hour: "numeric", minute: "numeric", hourCycle: "h23",
  }).formatToParts(new Date(ts * 1000)).map((p) => [p.type, p.value]));
  return { day: `${parts.year}-${parts.month}-${parts.day}`, min: Number(parts.hour) * 60 + Number(parts.minute) };
}

// Start each due GitHub job once a day. Result per job is kept in KV "kicks" and shown on /status.
async function kicks(env) {
  const now = Math.floor(Date.now() / 1000);
  const { day, min } = pacificClock(now);
  if (min >= START_HOUR * 60) return;   // only before posting hours: keeps posting runs under the request cap
  const due = KICKS.filter((k) => min >= k.h * 60 + k.m);
  if (!due.length) return;
  const state = JSON.parse((await env.STATE.get("kicks")) || "{}");
  const todo = due.filter((k) => !(state[k.wf] && state[k.wf].day === day));
  if (!todo.length) return;
  const gh = { ...UA, Accept: "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28" };
  for (const k of todo) {
    const at = new Date(now * 1000).toISOString();
    if (!env.GH_DISPATCH) { state[k.wf] = { day, at, result: "no GitHub key yet (secret GH_DISPATCH)" }; continue; }
    const h = { ...gh, Authorization: `Bearer ${env.GH_DISPATCH}` };
    const since = new Date((now - (min - (k.h * 60 + k.m)) * 60) * 1000).toISOString();
    let result;
    try {
      const r = await fetch(`https://api.github.com/repos/${REPO}/actions/workflows/${k.wf}/runs?per_page=1&created=%3E%3D${since}`, { headers: h });
      const j = await r.json().catch(() => ({}));
      if (r.ok && j.total_count > 0) result = `already ran: ${j.workflow_runs[0].html_url}`;
      else {
        const d = await fetch(`https://api.github.com/repos/${REPO}/actions/workflows/${k.wf}/dispatches`,
          { method: "POST", headers: { ...h, "Content-Type": "application/json" }, body: JSON.stringify({ ref: "main" }) });
        const dj = await d.json().catch(() => ({}));
        result = d.ok ? `started${dj.html_url ? ": " + dj.html_url : ""}` : `failed ${d.status}: ${String(dj.message || "").slice(0, 120)}`;
      }
    } catch (e) { result = `failed: ${String(e).slice(0, 120)}`; }
    // a failed start is retried on the next timer tick (up to 7 AM); started/skipped counts as done today
    state[k.wf] = { day: result.startsWith("failed") ? null : day, at, result };
  }
  await env.STATE.put("kicks", JSON.stringify(state));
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
  const ph = await call(`${FB}/${page.id}/photos`, { url: imageUrl, published: "false", access_token: page.access_token });
  const st = ph.id ? await call(`${FB}/${page.id}/photo_stories`, { photo_id: ph.id, access_token: page.access_token }) : ph;
  return [ig, st.post_id || (st.success ? "ok" : "failed")];
}

const fbText = (cap) => cap.replace(/Shop it: (thriftyflippaz\.com\/\S+) \(link in bio\)/, "Shop it: https://$1");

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
  if (s.video) {   // motion SOLD story on Instagram; Facebook gets the still card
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
    const ph = await call(`${FB}/${page.id}/photos`, { url: s.url, published: "false", access_token: page.access_token });
    const fs = ph.id ? await call(`${FB}/${page.id}/photo_stories`, { photo_id: ph.id, access_token: page.access_token }) : ph;
    fb = fs.post_id || (fs.success ? "ok" : "failed");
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
    const done = (id) => { const r = posted[id] || {}; return !!r.media_id && !!r.fb_id; };
    const reposts = JSON.parse((await env.STATE.get("reposts")) || "[]");
    const nPosts = Object.values(posted).filter((r) => r.media_id).length;
    let qid = ids.find((id) => !done(id));
    let repost = false;
    const rid = reposts.find((id) => ids.includes(id));   // still for sale
    if (rid && (!qid || nPosts % REPOST_EVERY === REPOST_EVERY - 1)) { qid = rid; repost = true; }
    if (!qid) return ["queue empty: everything is posted"];
    const q = await call(`${env.SITE}/feeds/ig/${qid}.json`);
    if (!q.id) return [`could not read item ${qid}`];
    // hashtag test: swap the place-tag pair
    const tagset = (nPosts % TAGSETS.length);
    const caption = (repost ? "Still available.\n" : "") + q.caption.replace(TAGSETS[0].join(" "), TAGSETS[tagset].join(" "));
    const manifest = await call(`${MEDIA}/manifest.json`);
    // Jay reviews generated media first: only ids in manifest.approved may post.
    const approved = manifest.approved || [];
    const reelUrl = !repost && approved.includes(q.id) && manifest.reels && manifest.reels[q.id];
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
    if (!rec.media_id) {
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
      const c = await call(`${FB}/${igId}/media`, { image_url: q.image_url, media_type: "STORIES", access_token: tok });
      rec.story_id = c.id ? (await publish(c.id, igId, tok, log)) || "failed" : "failed";
      log.push(`instagram story: ${rec.story_id === "failed" ? "skipped" : "posted"}`);
    }
    if (!rec.fb_id) {
      const r = rec.format === "reel"
        ? await call(`${FB}/${page.id}/videos`, { file_url: reelUrl, description: fbText(caption), access_token: page.access_token })
        : await postFacebook({ ...q, caption }, page);
      if (r.post_id || r.id) { rec.fb_id = r.post_id || r.id; log.push(`facebook: https://www.facebook.com/${rec.fb_id}`); }
      else log.push(`facebook failed: ${JSON.stringify(r.error).slice(0, 200)}`);
    }
    if (rec.fb_id && !rec.fb_story_id) {
      const ph = await call(`${FB}/${page.id}/photos`, { url: q.image_url, published: "false", access_token: page.access_token });
      const st = ph.id ? await call(`${FB}/${page.id}/photo_stories`, { photo_id: ph.id, access_token: page.access_token }) : ph;
      rec.fb_story_id = st.post_id || (st.success ? "ok" : "failed");
      log.push(`facebook story: ${rec.fb_story_id === "failed" ? "skipped" : "posted"}`);
    }
    if (Object.keys(rec).length) posted[q.id] = rec;
    await env.STATE.put("posted", JSON.stringify(posted));
    const lastLog = { at: now, log };
    const p = PACES[pace(Math.floor(Date.now() / 1000))];
    await env.STATE.put("meta", JSON.stringify({ ...meta, next_gap_min: rand(p[0], p[1]), busy_until: 0, last_run: lastLog }));
    return log;
  } catch (e) {
    await env.STATE.put("meta", JSON.stringify({ ...meta, busy_until: 0 }));
    return [...log, `error: ${String(e).slice(0, 200)}`];
  }
}

export default {
  // Await the run directly: scheduled() may run up to 15 min, but ctx.waitUntil() work is cut
  // off after ~30 s (Cloudflare docs), which killed every post during its random-minute wait.
  async scheduled(event, env, ctx) {
    await kicks(env).catch((e) => console.log(`kicks error: ${e}`));
    const log = await run(env);
    console.log(log.join(" | "));
  },
  async fetch(req, env) {
    const url = new URL(req.url);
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
      const meta = JSON.parse((await env.STATE.get("meta")) || "{}");
      const k = JSON.parse((await env.STATE.get("kicks")) || "{}");
      return Response.json({ ...meta, kicks: k, github_key: !!env.GH_DISPATCH });
    }
    return new Response("Thrifty Flippaz poster. /posted.json, /status\n");
  },
};

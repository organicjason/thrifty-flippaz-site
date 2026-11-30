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

async function run(env, force = false) {
  const log = [];
  const now = Math.floor(Date.now() / 1000);
  const { hour } = pacific(now);
  if (!force && (hour < START_HOUR || hour >= END_HOUR)) return ["outside posting hours"];

  const posted = JSON.parse((await env.STATE.get("posted")) || "{}");
  const meta = JSON.parse((await env.STATE.get("meta")) || "{}");
  const last = Math.max(0, ...Object.values(posted).map((r) => r.at || 0));
  const gap = (meta.next_gap_min || GAP_MIN) * 60;
  if (!force && now - last < gap) return [`waiting: last post ${Math.round((now - last) / 60)} min ago, gap ${gap / 60}`];
  if (meta.busy_until && meta.busy_until > now) return ["another run is posting"];
  await env.STATE.put("meta", JSON.stringify({ ...meta, busy_until: now + 600 }));

  try {
    const tok = env.IG_TOKEN;
    const queue = await call(`${env.SITE}/feeds/instagram.json`);
    if (!Array.isArray(queue)) return ["could not read the post queue"];
    const done = (q) => { const r = posted[q.id] || {}; return !!r.media_id && !!r.fb_id; };
    const q = queue.find((x) => !done(x));
    if (!q) return ["queue empty: everything is posted"];

    const acc = await call(`${FB}/me/accounts?fields=name,access_token,instagram_business_account,location&access_token=${tok}`);
    const page = (acc.data || []).find((a) => a.instagram_business_account);
    if (!page) return [`token can't see the Page/Instagram: ${JSON.stringify(acc.error || {}).slice(0, 200)}`];
    const igId = page.instagram_business_account.id;
    const locId = page.location && page.location.city ? page.id : null;

    // random minute: wait 0–9 min (wall-clock wait is free on Workers)
    if (!force) await sleep(rand(0, 540) * 1000);

    const rec = posted[q.id] || {};
    log.push(`item: ${q.id} ($${q.price})`);
    if (!rec.media_id) {
      const r = await postInstagram(q, igId, tok, locId, log);
      if (r) {
        const at = Math.floor(Date.now() / 1000); const t = pacific(at);
        Object.assign(rec, { media_id: r[0], permalink: r[1], at, hour_pt: t.hour, weekday: t.weekday,
          category: q.category, price: q.price, tags: (q.caption.match(/#\w+/g) || []), photos: (q.images || []).length,
          pace: pace(at),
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
      const r = await postFacebook(q, page);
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
    await env.STATE.put("meta", JSON.stringify({ next_gap_min: rand(p[0], p[1]), busy_until: 0, last_run: lastLog }));
    return log;
  } catch (e) {
    await env.STATE.put("meta", JSON.stringify({ ...meta, busy_until: 0 }));
    return [...log, `error: ${String(e).slice(0, 200)}`];
  }
}

export default {
  async scheduled(event, env, ctx) {
    ctx.waitUntil(run(env).then((log) => console.log(log.join(" | "))));
  },
  async fetch(req, env) {
    const url = new URL(req.url);
    if (url.pathname === "/posted.json") {
      return new Response((await env.STATE.get("posted")) || "{}", { headers: { "Content-Type": "application/json" } });
    }
    if (url.pathname === "/status") {
      return new Response((await env.STATE.get("meta")) || "{}", { headers: { "Content-Type": "application/json" } });
    }
    return new Response("Thrifty Flippaz poster. /posted.json, /status\n");
  },
};

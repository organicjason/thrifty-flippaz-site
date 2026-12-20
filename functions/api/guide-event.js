// Anonymous site observations. No cookies, visitor IDs, raw referrers, IPs or external URLs.
const HOSTS = new Set(["https://thriftyflippaz.com", "https://www.thriftyflippaz.com"]);
const PLATFORMS = new Set(["ebay", "facebook_marketplace", "depop", "offerup", "craigslist", "nextdoor"]);
const GUIDE_KINDS = new Set(["view", "product", "seller_cta"]);
const QA = /^tfqa-[a-f0-9]{16}$/;
export function publicPath(path) {
  const p = path.endsWith("/") ? path : path + "/";
  if (p.length > 220 || !/^\/(?:[a-z0-9][a-z0-9-]*\/)*$/.test(p) ||
      /^\/(?:ops|api|card|post-card|post-pack|insert)(?:\/|$)/.test(p)) return null;
  return p;
}
const response = code => new Response(null, {status:code, headers:{"Cache-Control":"no-store"}});
async function boundedBody(request) {
  // sendBeacon can omit Content-Length. Bound streamed input as well as known sizes.
  const length = request.headers.get("Content-Length");
  if (length !== null && (!/^\d+$/.test(length) || Number(length) > 512 || Number(length) === 0)) return null;
  if (!request.body) return null;
  const reader = request.body.getReader();
  const decoder = new TextDecoder(); let bytes = 0, text = "";
  try {
    while (true) {
      const {done,value} = await reader.read();
      if (done) break;
      bytes += value.byteLength;
      if (bytes > 512) { await reader.cancel(); return null; }
      text += decoder.decode(value, {stream:true});
    }
    return bytes ? text + decoder.decode() : null;
  } finally { reader.releaseLock(); }
}
export async function onRequest({request,env}) {
  const origin = new URL(request.url).origin;
  if (request.method !== "POST") return response(405);
  if (!HOSTS.has(origin) || request.headers.get("Origin") !== origin ||
      !request.headers.get("Content-Type")?.startsWith("application/x-www-form-urlencoded") ||
      (request.headers.get("Sec-Fetch-Site") && request.headers.get("Sec-Fetch-Site") !== "same-origin")) return response(403);
  // Honor the same preference on the server as on the browser.
  if (request.headers.get("Sec-GPC")==="1" || request.headers.get("DNT")==="1") return response(204);
  let ref;
  try {ref = new URL(request.headers.get("Referer") || "");} catch {return response(400);}
  const source = publicPath(ref.pathname);
  if (ref.origin !== origin || !source) return response(400);
  const payload = await boundedBody(request);
  if (!payload) return response(413);
  const data = new URLSearchParams(payload);
  const kind = data.get("type"), slug = data.get("slug") || "", matched = data.get("matched") || "no";
  const platform = data.get("platform") || "", qa = data.get("test") || "";
  if (qa && (!QA.test(qa) || ref.searchParams.get("tf_analytics_test") !== qa)) return response(400);
  if (GUIDE_KINDS.has(kind)) {
    if (!/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(slug) || slug.length > 180 ||
        !["yes","no"].includes(matched) || source !== "/guides/"+slug+"/" || platform) return response(400);
  } else if (kind === "outbound") {
    if (!PLATFORMS.has(platform) || (data.get("source") && publicPath(data.get("source")) !== source) || slug) return response(400);
  } else return response(400);
  // Do not silently acknowledge a missing production dependency.
  if (!env.GUIDE_EVENTS) return response(503);
  try {
    // Old guide rows retain their original first three fields. QA rows never match business reports.
    env.GUIDE_EVENTS.writeDataPoint({indexes:[(slug || source).slice(0,96)], blobs:[slug || source, qa ? "qa_"+kind : kind,
      matched, platform, source, qa]});
  } catch {return response(503);}
  return response(204);
}

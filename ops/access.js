// Access protects both routes. Validate its signed assertion even on pages.dev aliases.
export async function admitted(request, env, get = fetch) {
  const issuer = env.OPS_ACCESS_ISSUER?.replace(/\/$/, "");
  const audience = env.OPS_ACCESS_AUD;
  if (!/^https:\/\/[a-z0-9-]+\.cloudflareaccess\.com$/.test(issuer || "") || !audience) return false;
  try {
    const token = request.headers.get("Cf-Access-Jwt-Assertion") || "";
    if (token.length > 16000) return false;
    const parts = token.split(".");
    if (parts.length !== 3) return false;
    const bytes = s => Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/")), c => c.charCodeAt(0));
    const json = s => JSON.parse(new TextDecoder().decode(bytes(s)));
    const header = json(parts[0]), claims = json(parts[1]), now = Date.now()/1000;
    if (header.alg !== "RS256" || !header.kid || claims.iss !== issuer ||
        !(Array.isArray(claims.aud) ? claims.aud : [claims.aud]).includes(audience) ||
        !Number.isFinite(claims.exp) || claims.exp <= now || (claims.nbf != null && !(claims.nbf <= now))) return false;
    const res = await get(issuer + "/cdn-cgi/access/certs", {cf:{cacheTtl:300,cacheEverything:true},signal:AbortSignal.timeout(5000)});
    if (!res.ok) return false;
    const jwk = (await res.json()).keys.find(k => k.kid === header.kid && k.kty === "RSA");
    if (!jwk) return false;
    const key = await crypto.subtle.importKey("jwk", jwk, {name:"RSASSA-PKCS1-v1_5",hash:"SHA-256"}, false, ["verify"]);
    return crypto.subtle.verify("RSASSA-PKCS1-v1_5", key, bytes(parts[2]), new TextEncoder().encode(parts.slice(0,2).join(".")));
  } catch { return false; }
}

export function privateRoute(handler) {
  return async ({request,env}) => {
    const headers = {"Cache-Control":"private, no-store","X-Robots-Tag":"noindex, nofollow","X-Content-Type-Options":"nosniff","Referrer-Policy":"no-referrer"};
    if (request.method !== "GET") return new Response(null,{status:405,headers});
    if (!await admitted(request,env)) return new Response("Private operations dashboard",{status:403,headers});
    try { return await handler(env,headers); }
    catch { return new Response("Operations data unavailable",{status:503,headers}); }
  };
}

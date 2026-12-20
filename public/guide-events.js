// One delegated listener survives Astro ClientRouter navigation. Never delays an outbound link.
export function marketplaceFor(href, base) {
  let url; try {url=new URL(href,base);} catch {return "";}
  if (url.protocol!=="https:" && url.protocol!=="http:") return "";
  const h=url.hostname.toLowerCase(), domain=d=>h===d || h.endsWith("."+d);
  if (domain("ebay.com") || h==="ebay.us") return "ebay";
  if (domain("facebook.com") && /^\/marketplace(?:\/|$)/i.test(url.pathname)) return "facebook_marketplace";
  if (domain("depop.com")) return "depop";
  if (domain("offerup.com")) return "offerup";
  if (domain("craigslist.org")) return "craigslist";
  if (domain("nextdoor.com")) return "nextdoor";
  return "";
}
export function installTelemetry(doc, loc, nav) {
  const allowed = () => !nav.globalPrivacyControl && nav.doNotTrack !== "1" &&
      ["https://thriftyflippaz.com","https://www.thriftyflippaz.com"].includes(loc.origin);
  const root = () => doc.querySelector("[data-guide-slug]");
  const emit = (type, fields={}) => {
    if (!allowed()) return;
    const test = new URL(loc.href).searchParams.get("tf_analytics_test");
    const body=new URLSearchParams({type,...fields});
    if (/^tfqa-[a-f0-9]{16}$/.test(test||"")) body.set("test",test);
    nav.sendBeacon?.("/api/guide-event",body);
  };
  const guideEvent = (type,g) => emit(type,{slug:g.dataset.guideSlug,matched:g.dataset.shopMatch});
  let lastPath;
  function view() {
    const current=loc.pathname;
    if(lastPath===current) return;
    lastPath=current;
    const g=root(); if(g) guideEvent("view",g);
  }
  function click(e) {
    if (!e.isTrusted || (e.type==="auxclick"?e.button!==1:e.button!==0)) return;
    const a=e.target.closest?.("a[href]");
    if(!a) return;
    const g=root(), href=a.getAttribute("href")||"";
    if(g && a.closest('[aria-label="From the shop"]') && href.startsWith("/shop/") && a.pathname!=="/shop/") guideEvent("product",g);
    if(g && a.closest(".offer-actions")) guideEvent("seller_cta",g);
    const platform=marketplaceFor(href,loc.href);
    if(platform) emit("outbound",{platform,source:loc.pathname});
  }
  doc.addEventListener("astro:page-load",view);
  doc.addEventListener("click",click);
  doc.addEventListener("auxclick",click);
  view();
}
if(typeof document!=="undefined") installTelemetry(document,location,navigator);

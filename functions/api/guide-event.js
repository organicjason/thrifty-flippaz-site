// Aggregate anonymous observations only. No cookie, visitor ID, IP, query, or message is stored.
const hosts=new Set(["thriftyflippaz.com","www.thriftyflippaz.com"]);
const pathOK=s=>typeof s==="string" && s.length<=220 &&
  /^\/(?:[a-z0-9][a-z0-9-]*\/){0,4}$/.test(s) &&
  !/^\/(?:ops|api|admin|assets|feeds|cdn-cgi)(?:\/|$)/.test(s);
const normalize=p=>p.endsWith("/")?p:p+"/";
const guideSlug=p=>p.match(/^\/guides\/([a-z0-9-]+)\/$/)?.[1]||"";
const channels=new Set(["direct","internal","facebook","instagram","google","bing","tiktok","other"]);
const actions=new Set(["page_view","engaged","guide_product","guide_seller_cta","internal_shop","internal_guide","internal_navigation","section_jump","buy_ebay","buy_marketplace","buy_sms","product_question","contact_sms","contact_phone","contact_email","contact_messenger","contact_open","share_intent","external_reference","external_other","calendar_link"]);
const hostOK=s=>/^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,25}$/.test(s)&&s.length<=120;
const internal=new Set(["guide_product","internal_shop","internal_guide","internal_navigation"]);
const external=new Set(["buy_ebay","buy_marketplace","contact_messenger","external_reference","external_other","calendar_link"]);
const fixed={page_view:"",engaged:"",section_jump:"section",buy_sms:"sms",product_question:"sms",contact_sms:"sms",contact_phone:"phone",contact_email:"email",contact_open:"contact",share_intent:"share"};
const reply=status=>new Response(null,{status,headers:{"Cache-Control":"no-store"}});
export async function onRequest({request,env}){
  const url=new URL(request.url), origin=url.origin;
  if(request.method!=="POST")return reply(405);
  if(!hosts.has(url.hostname)||request.headers.get("Origin")!==origin||!request.headers.get("Content-Type")?.startsWith("application/x-www-form-urlencoded"))return reply(403);
  if(request.headers.get("Sec-GPC")==="1"||request.headers.get("DNT")==="1")return reply(204);
  const size=request.headers.get("Content-Length");
  if(size!==null && (!/^\d+$/.test(size)||Number(size)>900))return reply(413);
  // Read at most 900 bytes even when Content-Length is absent.
  let raw="", length=0;
  const reader=request.body?.getReader(), decoder=new TextDecoder();
  if(!reader)return reply(400);
  try {
    while(true){const {value,done}=await reader.read();if(done)break;length+=value.byteLength;if(length>900){await reader.cancel();return reply(413)}raw+=decoder.decode(value,{stream:true});}
    raw+=decoder.decode();
  }catch{return reply(400)}
  const data=new URLSearchParams(raw);
  let ref;
  try{ref=new URL(request.headers.get("Referer")||"")}catch{return reply(400)}
  if(ref.origin!==origin)return reply(400);
  const source=normalize(ref.pathname);
  if(!pathOK(source))return reply(400);
  if(!env.GUIDE_EVENTS)return reply(503);
  if(data.get("v")!=="2"){
    const slug=data.get("slug"), kind=data.get("type"), matched=data.get("matched");
    if(!slug||slug!==guideSlug(source)||!["view","product","seller_cta"].includes(kind)||!["yes","no"].includes(matched))return reply(400);
    env.GUIDE_EVENTS.writeDataPoint({indexes:[slug],blobs:[slug,kind,matched]});
    return reply(204);
  }
  const action=data.get("action"), dest=data.get("dest"), channel=data.get("channel"), matched=data.get("matched"), page=data.get("page"), slug=guideSlug(source);
  if(page!==source||!actions.has(action)||!channels.has(channel)||!["yes","no"].includes(matched)||[...data.keys()].some(k=>!["v","action","dest","channel","matched","page"].includes(k)))return reply(400);
  if(internal.has(action)&&!pathOK(dest))return reply(400);
  if(external.has(action)&&!(hostOK(dest||"")||/^ebay\.com\/itm\/\d{8,15}$/.test(dest||"")||/^facebook\.com\/marketplace\/item\/\d{6,20}$/.test(dest||"")))return reply(400);
  if(action in fixed&&dest!==fixed[action])return reply(400);
  if(action==="guide_seller_cta"&&!(dest==="sms"||dest==="phone"||dest==="email"||pathOK(dest)||hostOK(dest||"")))return reply(400);
  if(["guide_product","guide_seller_cta"].includes(action)&&!slug)return reply(400);
  const kind=action==="page_view"&&slug?"view":action==="guide_product"?"product":action==="guide_seller_cta"?"seller_cta":action;
  env.GUIDE_EVENTS.writeDataPoint({indexes:[slug||source],blobs:[slug,kind,slug?matched:"no",source,action,dest,channel,"v2"]});
  return reply(204);
}

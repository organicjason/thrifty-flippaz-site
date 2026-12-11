// Aggregate anonymous client observations; contact details and visitor IDs are never collected.
export async function onRequest({request,env}){
  const origin=new URL(request.url).origin;
  if(request.method!=="POST")return new Response(null,{status:405});
  if(request.headers.get("Origin")!==origin || !request.headers.get("Content-Type")?.startsWith("application/x-www-form-urlencoded"))return new Response(null,{status:403});
  if(!env.GUIDE_EVENTS)return new Response(null,{status:204});
  const size=Number(request.headers.get("Content-Length"));
  if(!Number.isInteger(size)||size<=0||size>512)return new Response(null,{status:413});
  const data=new URLSearchParams(await request.text());
  const slug=data.get("slug"), kind=data.get("type"), matched=data.get("matched");
  const ref=request.headers.get("Referer");
  if(!/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(slug||"")||slug.length>180 ||
    !["view","product","seller_cta"].includes(kind)||!["yes","no"].includes(matched)||
    !ref || new URL(ref).origin!==origin || new URL(ref).pathname!=="/guides/"+slug+"/")return new Response(null,{status:400});
  env.GUIDE_EVENTS.writeDataPoint({indexes:[slug],blobs:[slug,kind,matched]});
  return new Response(null,{status:204,headers:{"Cache-Control":"no-store"}});
}

import {privateRoute} from "../../ops/access.js";
export const onRequest = privateRoute(async (env,headers) => {
  if (!env.OPS_STATE) throw Error("Missing KV");
  const [snapshot, history, posted] = await Promise.all([
    env.OPS_STATE.get("tfops:snapshot","json"),
    env.OPS_STATE.list({prefix:"tfops:event:",limit:25}),
    env.OPS_STATE.get("posted","json")
  ]);
  const keys=history.keys.map(k=>k.name);
  const values=keys.length ? await env.OPS_STATE.get(keys,"json") : new Map();
  const day=new Intl.DateTimeFormat("en-CA",{timeZone:"America/Los_Angeles"});
  const today=day.format(new Date());
  const isToday=t=>typeof t==="number" && day.format(t*1000)===today;
  const rows=Object.values(posted||{});
  const social={instagram:posted?rows.filter(r=>r.media_id && isToday(r.at)).length:null,
    facebook:posted && !rows.some(r=>r.fb_id && !r.fb_published_at && isToday(r.fb_attempt_at)) ?
      rows.filter(r=>r.fb_id && isToday(r.fb_published_at)).length:null};
  return Response.json({snapshot,events:keys.map(k=>values.get(k)).filter(Boolean),social,asOf:new Date().toISOString()},{headers});
});

import {privateRoute} from "../../ops/access.js";
import {page} from "../../ops/page.js";
export const onRequest = privateRoute((env,headers) => new Response(page,{
  headers:{...headers,"Content-Type":"text/html; charset=utf-8","Content-Security-Policy":"default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'"}
}));

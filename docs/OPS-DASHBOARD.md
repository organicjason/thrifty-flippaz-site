# Private Operations & Conversion dashboard

Open /ops/ after configuring the Thrifty Flippaz Cloudflare Pages **production** environment. The HTML and /api/ops-live both verify a signed Cloudflare Access assertion. Without the configured issuer, audience and a valid assertion they return HTTP 403, including on alternate Pages hostnames. The crosslister still uses its existing public /ops/* resources.

1. In Zero Trust, protect the specific /ops and /ops/ page and /api/ops-live endpoint on the site hostname with one self-hosted Access application. Allow only the owner's identity. Avoid a wildcard on /ops/*, which also serves the crosslister. Keep preview hosts closed.
2. Bind the existing tf-ig-state KV namespace to the Pages production environment as OPS_STATE. Set OPS_ACCESS_ISSUER to the HTTPS team origin and OPS_ACCESS_AUD to that application's audience. Redeploy with the normal production workflow after changing bindings.
3. Open the page with the approved identity and confirm the snapshot timestamp, guide research evidence, and newest event. An anonymous visit to both routes must still fail. The pipeline can write snapshots while access setup is pending.

The feed polls every 30 seconds while the tab is visible. Each guide checkpoint gets a separate short-lived KV key. Reads display at most the latest 25 events; older keys expire after three days. KV propagation and the time required to start a runner affect freshness. The UI timestamps snapshots and pulses. GitHub PRs, run artifacts, the guide-worker-state branch and provider receipts remain authoritative.

The UTC-day budget limit is $1.50 per provider. DeepSeek reconciles at the repository's conservative rate. Earlier OpenAI totals that combine charges and holds stay unsplit until an unambiguous accounting day. Optional GitHub variables OPENAI_AVAILABLE_BALANCE_USD and DEEPSEEK_AVAILABLE_BALANCE_USD are operator-supplied balance snapshots. Runway divides the supplied balance by the daily cap. It does not assume that both accounts have $84.

The conversion table reads exact query/page windows. Per-view shop matches, product clicks, confirmed seller inquiries, duplicate prevention and dollar savings require attributable observations. Unknown values are shown explicitly. A seller CTA click cannot establish that the message was sent. Delivery and performance windows are separate; the 14–21 day performance indicator is advisory. It does not change guide selection.

The operations collector performs no model, Google Search, Meta publishing or paid provider call. Worker traffic, KV volume and GitHub runner minutes consume the account's existing quotas. The dashboard leaves the Actions workflow's core jobs independent of optional heartbeat failures.

## Optional conversion observations

For measured guide views, shop matches, product clicks and seller CTA clicks, bind GUIDE_EVENTS to the tf_guide_events Analytics Engine dataset, enable OPS_ANALYTICS_ENABLED in Actions and grant the snapshot credential Analytics read access. Without that binding the endpoint discards the observation. There are no user IDs, message contents, IPs or cookies in data points. Browser observations are best effort and can be sampled. Confirm plan headroom before enabling. Completed inquiries require a separate intake receipt; changing counts of clicks cannot supply one.

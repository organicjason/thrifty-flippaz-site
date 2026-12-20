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


## Daily one-shot system health

The existing Cloudflare pipeline clock dispatches `ops-snapshot.yml` only at 00:33 UTC (4:33 PM PST / 5:33 PM PDT). The ordinary intake clock is unchanged. No push or workflow transition starts monitoring, and no model, rerun, issue/PR write or additional scheduled service is allowed. Manual diagnostics are available, but do not prove the clock. A duplicate, stale, busy or failed dispatch is dropped with one terminal clock receipt.

The collector reads the registered Actions workflows and bounded recent run histories. It distinguishes disabled/retired workflows, event/manual workflows with no required schedule, actual recent failures, stale runs and stuck executions. Inventory freshness requires a clock-stamped run title, not a manual validation. Video and joint auto-merge have legacy dispatches without a unique clock marker; their freshness is based on schedule or dispatch history, not proof of clock origin. Cadence thresholds include grace windows; a new scheduled workflow without a threshold is flagged. Recent history truncation and API failures fail closed. Nonproduction PR checks are excluded.

The same private `tfops:snapshot` key includes all workflow health rows and attention alerts. Successful runs write and read back the exact snapshot; an unhealthy run also writes its receipt and exits nonzero. The Actions summary reports one aggregated status and workflow error codes only; private ledger figures remain in KV. Native GitHub failure delivery depends on the owner's notification settings. The existing ledger's combined UTC-day committed/held totals trigger a warning at 80% of $1.50; missing figures are unknown, not zero. This is a monitor threshold, not a new spend authorization. No provider API calls. No agent work is queued.


## Marketplace conversion measurement

Production Pages uses the existing GUIDE_EVENTS binding to tf_guide_events. The shared site layout installs one delegated listener for eBay, Facebook Marketplace, Depop, OfferUp, Craigslist and Nextdoor links; guide view/product/CTA observations remain intact across Astro navigation. Only the destination category, normalized public source path, event type and guide match flag are stored. No raw external URL, query parameters, customer details, visitor ID, cookies or IP are recorded; DNT and GPC disable tracking. Marketplace link clicks are not purchases.

The daily existing private operations snapshot reads 24-hour and 7-day marketplace counts plus 28-day guide observations. Missing data or a failed SQL response is unavailable, not zero; zero is only shown after a successful aggregate read. Set OPS_ANALYTICS_ENABLED=false to turn off the rollups. No separate schedule, service or AI call. Cloudflare Web Analytics remains the source of actual page visits; do not add overlapping property totals.

One labeled browser-click diagnostic can use a public site URL query tf_analytics_test=tfqa-<16 hex characters>. The endpoint verifies this label against the same-origin referrer and saves qa_ events, never mixing them into ordinary reports. Pass the same marker to analytics_test_marker on a manual operations snapshot to verify exactly one eBay QA click in the existing dataset. The normal daily snapshot needs no marker, and never writes test traffic. A failed diagnostic terminates without a retry queue.

"""One-shot queries against the existing Cloudflare Analytics Engine dataset."""
import json
import os
import re
import urllib.request

PLATFORMS = ("ebay", "facebook_marketplace", "depop", "offerup", "craigslist", "nextdoor")
GUIDES = """SELECT blob1 AS slug, sumIf(_sample_interval,blob2='view') AS views,
sumIf(_sample_interval,blob2='view' AND blob3='yes') AS matches,
sumIf(_sample_interval,blob2='product') AS products, sumIf(_sample_interval,blob2='seller_cta') AS seller
FROM tf_guide_events WHERE timestamp >= NOW() - INTERVAL '28' DAY
AND blob2 IN ('view','product','seller_cta') GROUP BY blob1 ORDER BY views DESC LIMIT 150 FORMAT JSON"""
OUTBOUND = """SELECT blob4 AS platform, sumIf(_sample_interval,timestamp >= NOW() - INTERVAL '24' HOUR) AS clicks24h,
sum(_sample_interval) AS clicks7d FROM tf_guide_events WHERE timestamp >= NOW() - INTERVAL '7' DAY
AND blob2='outbound' GROUP BY blob4 FORMAT JSON"""
def query(sql):
    addr = "https://api.cloudflare.com/client/v4/accounts/" + os.environ["CF_ACCOUNT_ID"] + "/analytics_engine/sql"
    req = urllib.request.Request(addr, data=sql.encode(), headers={"Authorization":"Bearer "+os.environ["OPS_CF_TOKEN"].strip()})
    with urllib.request.urlopen(req, timeout=15) as response:
        rows = json.load(response)["data"]
    if not isinstance(rows,list):
        raise ValueError("ANALYTICS_INVALID_RESPONSE")
    return rows

def outbound(query_fn=query):
    rows = query_fn(OUTBOUND)
    counts = {p: {"clicks24h":0,"clicks7d":0} for p in PLATFORMS}
    for r in rows:
        p = r["platform"]
        if p not in counts:
            raise ValueError("ANALYTICS_UNKNOWN_PLATFORM")
        day, week = int(r["clicks24h"]), int(r["clicks7d"])
        if not 0 <= day <= week:
            raise ValueError("ANALYTICS_INVALID_COUNT")
        counts[p] = {"clicks24h":day,"clicks7d":week}
    return counts

def probe(marker,query_fn=query):
    if not re.fullmatch(r"tfqa-[a-f0-9]{16}",marker):
        raise ValueError("ANALYTICS_INVALID_TEST_MARKER")
    # Marker is tightly constrained; only the single browser-origin QA click is eligible.
    rows = query_fn("SELECT count() AS events FROM tf_guide_events WHERE timestamp >= NOW() - INTERVAL '1' HOUR AND blob2='qa_outbound' AND blob4='ebay' AND blob6='"+marker+"' FORMAT JSON")
    if len(rows)!=1 or int(rows[0]["events"])!=1:
        raise ValueError("ANALYTICS_CLICK_RECEIPT_MISSING_OR_DUPLICATE")
    return "VERIFIED"

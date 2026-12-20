"""Production seller OAuth. No listing writes, no buyer or token data in output."""
import base64
import datetime as dt
import getpass
import hmac
import json
import os
import re
import secrets
import subprocess
import sys
import warnings
import webbrowser
from decimal import Decimal
from urllib import error, parse, request

REPO = "organicjason/thrifty-flippaz-site"
API = "https://api.ebay.com"
AUTH = "https://auth.ebay.com/oauth2/authorize"
SCOPES = " ".join(API + "/oauth/api_scope/" + name for name in (
    "sell.inventory", "sell.account.readonly", "sell.fulfillment.readonly"))
ENDPOINTS = {
    "inventory": ("/sell/inventory/v1/inventory_item?limit=1", "inventoryItems"),
    "orders": ("/sell/fulfillment/v1/order?limit=1", "orders"),
    "policies": ("/sell/account/v1/fulfillment_policy?marketplace_id=EBAY_US", "fulfillmentPolicies"),
}


class Hold(Exception):
    """Only constant messages and validated numbers may reach the job log."""


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise Hold("redirect refused")


def call(stage, auth, form=None, *, opener=None):
    if stage == "oauth" and form:
        path = "/identity/v1/oauth2/token"
    elif stage in ENDPOINTS and form is None:
        path = ENDPOINTS[stage][0]
    else:
        raise Hold("unexpected operation")
    req = request.Request(API + path, data=parse.urlencode(form).encode() if form else None,
                          headers={"Authorization": auth, "Accept": "application/json",
                                   "Content-Language": "en-US"})
    try:
        client = opener or request.build_opener(NoRedirect())
        with client.open(req, timeout=25) as response:
            result = json.load(response)
    except error.HTTPError as exc:
        label = {401: "check credentials", 403: "check grant and account permissions",
                 429: "rate limited"}.get(exc.code, "request failed")
        if stage == "oauth":
            try:
                key = json.load(exc).get("error")
                if key in ("invalid_grant", "invalid_client", "invalid_scope", "invalid_request"):
                    label = key
            except (ValueError, AttributeError, OSError):
                pass
        raise Hold(f"{stage} HTTP {exc.code} ({label})") from None
    except (ValueError, OSError):
        raise Hold(stage + " transport or JSON failure") from None
    if not isinstance(result, dict) or result.get("errors"):
        raise Hold(stage + " invalid response")
    return result


def grant(client_id, secret, **fields):
    cred = base64.b64encode(f"{client_id}:{secret}".encode()).decode()
    value = call("oauth", "Basic " + cred, fields)
    for field in (["access_token", "refresh_token"] if fields["grant_type"] == "authorization_code"
                  else ["access_token"]):
        if not isinstance(value.get(field), str) or not value[field].strip():
            raise Hold("incomplete OAuth response")
    return value


def check(client_id, secret, refresh):
    if not client_id or not secret:
        raise Hold("missing production application credentials")
    if not refresh:
        raise Hold("missing EBAY_REFRESH_TOKEN; seller setup pending")
    token = grant(client_id, secret, grant_type="refresh_token",
                  refresh_token=refresh, scope=SCOPES)["access_token"]
    print("Seller refresh succeeded")
    for stage, (_, field) in ENDPOINTS.items():
        result = call(stage, "Bearer " + token)
        total = result.get("total")
        rows = result.get(field, [])
        if (type(total) is not int or total < 0 or not isinstance(rows, list)
                or bool(total) != bool(rows) or len(rows) > total
                or any(not isinstance(row, dict) for row in rows)):
            raise Hold(stage + " unexpected response shape")
        print(f"{stage} read OK, reported count {total}")
    print("Seller API checks passed. No listing changes.")


def consent_url(client_id, runame, state):
    return AUTH + "?" + parse.urlencode(dict(client_id=client_id, redirect_uri=runame,
        response_type="code", scope=SCOPES, state=state))


def extract_code(url, state):
    parsed = parse.urlsplit(url)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.fragment
            or not parsed.hostname.endswith(".ebay.com")):
        raise Hold("expected the full HTTPS eBay default success URL")
    fields = parse.parse_qs(parsed.query, keep_blank_values=True)
    if "error" in fields:
        raise Hold("consent declined or failed")
    if len(fields.get("state", [])) != 1 or not hmac.compare_digest(fields["state"][0], state):
        raise Hold("missing or mismatched consent state")
    if len(fields.get("code", [])) != 1 or not fields["code"][0]:
        raise Hold("missing or ambiguous authorization code")
    return fields["code"][0]


def setup():
    if os.getenv("CI") or not sys.stdin.isatty():
        raise Hold("connect only from a trusted interactive terminal")
    warnings.simplefilter("error", getpass.GetPassWarning)
    gh = ["gh", "secret"]
    subprocess.run(gh + ["list", "--repo", REPO], check=True, stdout=subprocess.DEVNULL)
    client = getpass.getpass("Master sync production App ID (hidden): ").strip()
    secret = getpass.getpass("Production Cert ID (hidden): ").strip()
    runame = input("Production OAuth RuName using eBay default success URL: ").strip()
    if not client or not secret or not re.fullmatch(r"[A-Za-z0-9_.-]+", runame):
        raise Hold("missing credentials or invalid RuName")
    state = secrets.token_urlsafe(32)
    url = consent_url(client, runame, state)
    print("Open this seller consent link in your browser if it does not open automatically.")
    print(url)
    webbrowser.open(url)
    code = extract_code(getpass.getpass("Paste FULL eBay success URL here (hidden): ").strip(), state)
    result = grant(client, secret, grant_type="authorization_code", code=code, redirect_uri=runame)
    refresh = result["refresh_token"]
    check(client, secret, refresh)
    if input(f"Set or replace EBAY_REFRESH_TOKEN in {REPO}? Type YES: ") != "YES":
        raise Hold("secret unchanged")
    subprocess.run(gh + ["set", "EBAY_REFRESH_TOKEN", "--repo", REPO],
                   input=refresh.encode(), check=True, stdout=subprocess.DEVNULL)
    print("GitHub secret saved. Checking through the production workflow.")
    subprocess.run(["gh", "workflow", "run", "ebay-seller.yml", "--ref",
                    "production/cloudflare", "--repo", REPO], check=True)


def usd_cents(value, *, zero=False):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,8}(?:[.][0-9]{1,2})?", value):
        raise Hold("MISSING_OR_INVALID_PRICE_FACT")
    cents = int(Decimal(value) * 100)
    if cents == 0 and not zero:
        raise Hold("MISSING_OR_INVALID_PRICE_FACT")
    return cents


def price_preview(sku, offer_id, old, new, floor=None, cost=None, expenses=None, state=None):
    """Offline only. Expenses must bound all seller fees, shipping and payouts."""
    if state != "LISTED":
        raise Hold("NOT_VERIFIED_LISTED")
    if not isinstance(sku, str) or not sku.strip() or not isinstance(offer_id, str) or not re.fullmatch(r"[0-9]+", offer_id):
        raise Hold("MISSING_VERIFIED_SKU_OR_OFFER_ID")
    current, proposed, minimum = (usd_cents(v) for v in (old, new, floor))
    basis = usd_cents(cost, zero=True) + usd_cents(expenses, zero=True)
    if proposed >= current:
        raise Hold("NO_PRICE_REDUCTION")
    if proposed < max(minimum, basis):
        raise Hold("BELOW_PRICE_FLOOR_OR_TOTAL_COST")
    return {"dry_run": True, "state": "COMPLETED", "expected_current_usd": old, "requests": [
        {"sku": sku, "offers": [{"offerId": offer_id, "price": {
            "currency": "USD", "value": format(Decimal(proposed) / 100, ".2f")}}]}]}


def price_date(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise Hold("MISSING_OR_INVALID_PRICE_DATE")
    try:
        return dt.date.fromisoformat(value)
    except ValueError:
        raise Hold("MISSING_OR_INVALID_PRICE_DATE") from None


def markdown_preview(sku, offer_id, old, floor, cost, expenses, listed, last_change, as_of, state=None):
    """One bounded 30-day markdown; no write or offer submission.
    All inputs must come from the existing verified private records or seller.
    A missing last-change date is not permission to discount: 'never' must be
    positively confirmed. Use a conservative upper bound on all expenses.
    """
    current = usd_cents(old)
    minimum = max(usd_cents(floor), usd_cents(cost, zero=True) + usd_cents(expenses, zero=True))
    first, today = price_date(listed), price_date(as_of)
    prior = first if last_change == "never" else price_date(last_change)
    if not first <= prior <= today:
        raise Hold("INVALID_PRICE_DATE_ORDER")
    if (today - prior).days < 30:
        raise Hold("MARKDOWN_COOLDOWN")
    # Round upward to whole cents: no more than 10%, also never below either floor.
    proposed = max(minimum, (current * 9 + 9) // 10)
    return price_preview(sku, offer_id, old, format(Decimal(proposed) / 100, ".2f"),
                         floor, cost, expenses, state)


def main(args):
    if args == ["connect"]:
        setup()
    elif args == ["check"]:
        check(*(os.getenv(k, "").strip() for k in
                ("EBAY_CLIENT_ID", "EBAY_CLIENT_SECRET", "EBAY_REFRESH_TOKEN")))
    elif len(args) == 9 and args[0] == "preview":
        print(json.dumps(price_preview(*args[1:])))
    elif len(args) == 11 and args[0] == "markdown-preview":
        print(json.dumps(markdown_preview(*args[1:])))
    else:
        raise Hold("MISSING_VERIFIED_PRICE_FACTS_OR_INVALID_COMMAND")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except Hold as exc:
        sys.exit(("FAILED: " if len(sys.argv) > 1 and sys.argv[1] in ("preview", "markdown-preview") else "BLOCKED: ") + str(exc))
    except (Exception, KeyboardInterrupt):
        sys.exit("BLOCKED: setup or check interrupted; details withheld for privacy")

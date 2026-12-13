"""Production seller OAuth. No listing writes, no buyer or token data in output."""
import base64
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


def price_preview(sku, offer_id, old, new):
    """Offline preview for a known US Inventory API offer. Never submits."""
    if not sku.strip() or not re.fullmatch(r"[0-9]+", offer_id):
        raise Hold("SKU and Inventory API offer ID required")
    if not all(re.fullmatch(r"[0-9]{1,8}(?:[.][0-9]{1,2})?", s)
               and Decimal(s) > 0 for s in (old, new)) or Decimal(old) == Decimal(new):
        raise Hold("expected distinct positive USD prices")
    return {"dry_run": True, "expected_current_usd": old, "requests": [
        {"sku": sku, "offers": [{"offerId": offer_id, "price": {
            "currency": "USD", "value": format(Decimal(new), ".2f")}}]}]}


def main(args):
    if args == ["connect"]:
        setup()
    elif args == ["check"]:
        check(*(os.getenv(k, "").strip() for k in
                ("EBAY_CLIENT_ID", "EBAY_CLIENT_SECRET", "EBAY_REFRESH_TOKEN")))
    elif len(args) == 5 and args[0] == "preview":
        print(json.dumps(price_preview(*args[1:])))
    else:
        raise Hold("use connect, check or preview SKU OFFER_ID CURRENT_USD PROPOSED_USD")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except Hold as exc:
        sys.exit("BLOCKED: " + str(exc))
    except (Exception, KeyboardInterrupt):
        sys.exit("BLOCKED: setup or check interrupted; details withheld for privacy")

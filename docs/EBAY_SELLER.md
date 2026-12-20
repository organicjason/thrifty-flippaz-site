# Connect eBay seller access

[Seller checks](https://github.com/organicjason/thrifty-flippaz-site/actions/workflows/ebay-seller.yml) · [Workbench](https://github.com/organicjason/thrifty-flippaz-site/issues/5)

The independent seller job runs on request and daily at 09:47 UTC; production code changes run the offline tests only. It reads EBAYCLIENTID and CLIENTSECRET from the existing Browse setup, plus EBAY_REFRESH_TOKEN. The public listing audit continues independently. A blocked seller job cannot alter shop holds, change listings, send messages or buy labels.

## Owner setup once

If the production check already passes, skip this step. Use a trusted computer with Python 3.10+, Git and the GitHub CLI signed in to github.com with access to manage this repository's Actions secrets and dispatch workflows. Use a fresh directory.

1. Open [Production keys](https://developer.ebay.com/my/keys) for Master sync. Use the same production application that supplies the existing GitHub credentials. Its App ID and Cert ID are entered locally and hidden. No developer secrets in chat, screenshots or workflow inputs.
2. Under User Tokens find the Production OAuth redirect name (RuName). Use an OAuth-enabled entry with the eBay default accepted URL. If the existing entry is Auth'n'Auth only, keep it intact and set up a separate OAuth redirect. Do not use the Test Sign-In URL or the application token. The helper creates a fresh consent link with a random state.
3. Run on your own computer.

```sh
gh auth status
gh repo clone organicjason/thrifty-flippaz-site tf-ebay-connect -- --branch production/cloudflare --depth 1 --filter=blob:none --sparse
cd tf-ebay-connect
git sparse-checkout set scripts
python3 -I scripts/ebay_seller.py connect
```

4. Enter the requested production details. Sign in to the intended seller account in the browser opened by the helper. Review inventory management, read-only account settings and read-only fulfillment. Only approve if the app and scopes match. This grants inventory write capability to the app, although this checker only reads. Copy the complete resulting eBay address immediately from the browser address bar into the hidden terminal prompt. The URL contains a short-lived code. Never post it anywhere. If state or code is missing, stop and check the OAuth redirect configuration.
5. The helper exchanges the code, renews the access token and checks all three reads. Type YES after the checks pass to set or replace only EBAY_REFRESH_TOKEN via gh using stdin. It then requests a seller check. If dispatch fails after saving, run the check from Actions. The production app credentials already stored in GitHub must match the grant.

## Interpret results

- A passing seller job requires successful refresh, inventory, order and US shipping policy reads. Only aggregate counts appear in the log. Order counts use eBay's default query window. A zero inventory count can be valid for listings outside the Inventory API. Confirm the seller account during consent. A pass does not certify every existing listing is editable.
- A missing grant blocks live verification. For invalid_client check production key pairing. For invalid_grant verify the application and renew consent if expired or revoked. For 403 verify account permissions and business policy enrollment. For 429 wait for the rate limit to clear. Raw response bodies never go into logs.
- If a refresh token was already issued securely for this exact app and scopes, the owner can instead set EBAY_REFRESH_TOKEN in [Actions secrets](https://github.com/organicjason/thrifty-flippaz-site/settings/secrets/actions) and run the check directly. Do not enter an access token or legacy Auth'n'Auth token.
- Offline-only, single-pass synthetic test: `python3 -I scripts/ebay_seller.py markdown-preview TEST 123 100 95 20 10 2026-10-01 never 2026-12-19 LISTED` returns a $95.00 preview (10% cut clamped at floor). Arguments: SKU, verified Inventory API offer ID, current price, owner minimum, acquisition cost, upper bound on all expenses including shipping/platform fees/consignment payout, listed date, positively known last price-change date (or explicitly verified never), today's date, verified lifecycle state. Explicit manual price preview: `python3 -I scripts/ebay_seller.py preview TEST 123 35 30 25 10 5 LISTED`. Missing facts, unverified state, cooldown, no reduction or a price below the higher of minimum and total cost must fail, with no payload. Inputs are assertions from verified existing records/private source; no API ownership, actual price or state is verified by this offline tool. No live create, revise, end, watcher offer or order mutation path is enabled.
- Actual input coverage (2026-12-19): existing Browse audit has in-stock items and current prices but no listing start/last price-change timestamps, Inventory API offer IDs or watchers. Platform ledger contains verified channel receipts but no owner floor or total cost on those rows; intake keeps the pricing facts in the original private note. Automated live markdowns, watcher offers and bundles are blocked/not built, not a pending queue. No price changes were made.

[OAuth reference](https://developer.ebay.com/develop/guides/sell/authorization)

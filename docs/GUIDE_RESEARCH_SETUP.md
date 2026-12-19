# Connect guide research

Use a trusted desktop with GitHub CLI signed in to github.com as a repository administrator, Python 3.10+ and Git. Keep all keys and Google JSON outside the repository and chat.

## Existing Windsor connection (preferred when Google Cloud setup is blocked)

The existing Windsor.ai Search Console connection described in `docs/HANDOFF.md` can supply the same page/query evidence. Windsor offers a free plan limited to one source/account and the last 30 days. Verify that the configured source is Search Console for `sc-domain:thriftyflippaz.com` and that the requested dates are within its available history. No new service or subscription is required if the connection is still active.

1. Obtain the existing key from your Windsor.ai account ([API documentation](https://windsor.ai/documentation/reference/api/)). In the repository's [Actions secrets settings](https://github.com/organicjason/thrifty-flippaz-site/settings/secrets/actions), save it as `WINDSOR_API_KEY`. Do not paste it into chat, a PR, a log or a public URL. The pipeline uses the read-only Search Console endpoint, requests only the exact page, property, Web search type, query and date window, and verifies returned rows; no aggregated site-wide position or approximate query/page data qualifies. Windsor selects the exact connected property with `select_accounts=sc-domain:thriftyflippaz.com`, but returns its `site` as `thriftyflippaz.com` (verified Dec 17 in the real preview). Query filters are case-sensitive; use the exact returned query text. It derives CTR from clicks and impressions. The same provider is used for post-merge metrics.
2. Keep `SERPER_API_KEY` or the existing Google CSE pair configured for actual rank 1–3 searches. No rank or URL is substituted when a result is unavailable.
3. Run the existing [readiness diagnostic](https://github.com/organicjason/thrifty-flippaz-site/actions/workflows/guide-improve.yml) with a nonempty `readiness_slot`. This checks the current exact Search Console row without any search-provider or model job. Verify the recorded provider and returned metrics. Credential presence alone is not a successful query.

Direct Google OAuth, when fully configured, takes precedence; Windsor is selected only when direct Google access is not configured. Provider failures do not silently fall through to another source. Writer permissions and the full guide benchmark remain unchanged.

## Direct Google OAuth alternative

1. In the [Google project](https://console.cloud.google.com/apis/library/searchconsole.googleapis.com), enable Google Search Console API. In [Clients](https://console.cloud.google.com/auth/clients), create a Desktop OAuth client for this project and download its JSON. Use an account that can read the Search Console domain property for thriftyflippaz.com. Leave the existing Drive client alone.
2. Have a [Serper](https://serper.dev/) API key available, or keep a configured Google CSE pair. This helper makes no paid search or writing requests. Never paste keys into an issue, command line argument or chat.
3. In a terminal on that computer, from a directory with no existing tf-guide-connect checkout, run the following commands.

```sh
gh auth status
gh repo clone organicjason/thrifty-flippaz-site tf-guide-connect -- --branch production/cloudflare --depth 1 --filter=blob:none --sparse
cd tf-guide-connect
git sparse-checkout set scripts
python3 -m venv .venv
.venv/bin/python -m pip install 'google-auth-oauthlib>=1.2,<2'
.venv/bin/python -I scripts/connect_guide_research.py
```

The commands use macOS/Linux paths. On Windows substitute the virtual environment's Scripts/python.exe for .venv/bin/python. Enter the JSON path at the prompt, sign in to Google, review the read-only scope, and enter the search key at the hidden prompt. Either input can be skipped to retain existing credentials (including Windsor). Approve the listed changes only when the repository is correct. Each secret is saved separately. After an interruption, check the saved names before resuming.

The helper tests refresh and property access before writing Google credentials and then requests [a diagnostic](https://github.com/organicjason/thrifty-flippaz-site/actions/workflows/guide-improve.yml). Look for a matching query/page row with actual position, clicks and impressions. The provider presence check does not prove API quota. Generation and schedule permissions remain unchanged. An authorized full run still needs one enabled writer and an actual successful comparison search. Keep the existing budgets. Verify the public page and follow-up metrics before counting delivery.

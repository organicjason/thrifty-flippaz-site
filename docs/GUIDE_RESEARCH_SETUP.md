# Connect guide research

Use a trusted desktop with GitHub CLI signed in to github.com as a repository administrator, Python 3.10+ and Git. Keep all keys and Google JSON outside the repository and chat.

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

The commands use macOS/Linux paths. On Windows substitute the virtual environment's Scripts/python.exe for .venv/bin/python. Enter the JSON path at the prompt, sign in to Google, review the read-only scope, and enter the search key at the hidden prompt. Either input can be skipped to retain existing credentials. Approve the listed changes only when the repository is correct. Each secret is saved separately. After an interruption, check the saved names before resuming.

The helper tests refresh and property access before writing Google credentials and then requests [a diagnostic](https://github.com/organicjason/thrifty-flippaz-site/actions/workflows/guide-improve.yml). Look for a matching query/page row with actual position, clicks and impressions. The provider presence check does not prove API quota. Generation and schedule permissions remain unchanged. An authorized full run still needs one enabled writer and an actual successful comparison search. Keep the existing budgets. Verify the public page and follow-up metrics before counting delivery.

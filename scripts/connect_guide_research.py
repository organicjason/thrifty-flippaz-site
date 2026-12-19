"""One-time Thrifty Flippaz setup for a trusted owner's local computer only."""
from datetime import datetime, timezone
from getpass import getpass, GetPassWarning
import json
import os
from pathlib import Path
import subprocess
import sys
import warnings

REPO = "organicjason/thrifty-flippaz-site"
SCOPE = "https://www.googleapis.com/auth/webmasters.readonly"
PROPERTY = "sc-domain:thriftyflippaz.com"


def credentials_for(client, login, verify):
    installed = client.get("installed", {})
    keys = ("client_id", "client_secret")
    if not all(isinstance(installed.get(k), str) and installed[k].strip() for k in keys):
        raise ValueError("Desktop OAuth client required")
    # Never take request destinations from a downloaded configuration.
    config = {"installed": {**{k:installed[k] for k in keys},
        "auth_uri":"https://accounts.google.com/o/oauth2/auth",
        "token_uri":"https://oauth2.googleapis.com/token"}}
    grant = login(config)
    if not grant.refresh_token or not verify(grant):
        raise ValueError("No offline property access")
    return {"GSC_CLIENT_ID": installed["client_id"], "GSC_CLIENT_SECRET": installed["client_secret"],
            "GSC_REFRESH_TOKEN": grant.refresh_token}


def login(config):
    from google_auth_oauthlib.flow import InstalledAppFlow
    flow = InstalledAppFlow.from_client_config(config, scopes=[SCOPE], autogenerate_code_verifier=True)
    return flow.run_local_server(host="127.0.0.1", port=0, timeout_seconds=240, prompt="consent",
        access_type="offline", authorization_prompt_message="Finish read-only Google consent in your browser.")


def verify(grant):
    from google.auth.transport.requests import AuthorizedSession, Request
    grant.refresh(Request())
    with AuthorizedSession(grant) as session:
        response = session.get("https://www.googleapis.com/webmasters/v3/sites/sc-domain%3Athriftyflippaz.com",
                               timeout=20, allow_redirects=False)
        if response.status_code != 200:
            return False
        site = response.json()
        return site.get("siteUrl") == PROPERTY and site.get("permissionLevel") in (
            "siteOwner", "siteFullUser", "siteRestrictedUser")


def gh(*args, value=None):
    return subprocess.run(["gh", *args, "--repo", REPO], check=True, capture_output=True,
                          input=value.encode() if value else None).stdout.decode()


def save(values):
    if not values or any(k not in {"GSC_CLIENT_ID","GSC_CLIENT_SECRET","GSC_REFRESH_TOKEN","SERPER_API_KEY"}
                         or not v or "\n" in v for k,v in values.items()):
        raise ValueError("Invalid input")
    for name,value in values.items():
        gh("secret","set",name,value=value)
        print("Saved",name)


def main():
    if os.getenv("CI") or not sys.stdin.isatty():
        raise RuntimeError("Interactive setup required")
    warnings.simplefilter("error", GetPassWarning)
    gh("secret","list")
    values = {}
    path = input("Google Desktop OAuth JSON path (Enter to keep existing Google settings): ").strip().strip('"')
    if path:
        values = credentials_for(json.loads(Path(path).expanduser().read_text()),login,verify)
        print("Verified offline read access to",PROPERTY)
    key = getpass("Serper key (hidden, Enter to keep existing provider settings): ").strip()
    if key:
        values["SERPER_API_KEY"] = key
    if values:
        print("Set or replace in",REPO,":",", ".join(values))
        if input("Type YES to save these Actions secrets: ") != "YES":
            print("Cancelled, nothing saved.")
            return
        save(values)
    # The existing workflow excludes nonempty readiness slots from writer dispatch.
    slot = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    gh("workflow","run","guide-improve.yml","--ref","production/cloudflare","-f","readiness_slot="+slot)
    print("Requested a diagnostic only. Review https://github.com/"+REPO+"/actions/workflows/guide-improve.yml")


if __name__ == "__main__":
    try:
        main()
    except (Exception, KeyboardInterrupt) as exc:
        sys.exit("Setup stopped ("+type(exc).__name__+"). Check GitHub CLI access, Desktop JSON, "
                 "Google consent and property permissions. Only names printed as Saved were updated.")

#!/usr/bin/env python3
"""Download authorized sale-alert email as temporary RFC822 files.

Requires a dedicated Gmail OAuth refresh token with readonly scope. The script
does not modify messages and never writes credentials or private email metadata
to the normalized public dataset.
"""

from __future__ import annotations

import argparse
import base64
import email
import json
import os
import re
import urllib.parse
import urllib.request
from email import policy
from email.utils import parseaddr
from pathlib import Path
from urllib.parse import urlparse


def request_json(url: str, *, token: str | None = None, data: dict | None = None) -> dict:
    body = urllib.parse.urlencode(data).encode() if data else None
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, data=body, headers=headers)
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read())


def access_token() -> str:
    required = ["SALES_GMAIL_CLIENT_ID", "SALES_GMAIL_CLIENT_SECRET", "SALES_GMAIL_REFRESH_TOKEN"]
    missing = [name for name in required if not os.environ.get(name)]
    if missing:
        raise SystemExit(f"Missing Gmail readonly configuration: {', '.join(missing)}")
    payload = request_json("https://oauth2.googleapis.com/token", data={
        "client_id": os.environ["SALES_GMAIL_CLIENT_ID"],
        "client_secret": os.environ["SALES_GMAIL_CLIENT_SECRET"],
        "refresh_token": os.environ["SALES_GMAIL_REFRESH_TOKEN"],
        "grant_type": "refresh_token",
    })
    return payload["access_token"]


def source_for(raw: bytes, sources: list[dict]) -> str:
    message = email.message_from_bytes(raw, policy=policy.default)
    sender = parseaddr(str(message.get("from") or ""))[1].lower()
    subject = str(message.get("subject") or "").lower()
    if subject.startswith("[tf sale submission]"):
        return "direct-submission"
    sender_domain = sender.rsplit("@", 1)[-1]
    if sender_domain == "craigslist.org" or sender_domain.endswith(".craigslist.org"):
        ids = {source["id"] for source in sources}
        if "monterey" in subject or "salinas" in subject:
            return "craigslist-monterey" if "craigslist-monterey" in ids else "craigslist-santa-cruz"
        if "south bay" in subject or "san jose" in subject:
            return "craigslist-south-bay" if "craigslist-south-bay" in ids else "craigslist-santa-cruz"
        if "craigslist-santa-cruz" in ids:
            return "craigslist-santa-cruz"
    for source in sources:
        host = urlparse(source.get("url", "")).hostname or ""
        host = host.removeprefix("www.").lower()
        if host and (sender_domain == host or sender_domain.endswith(f".{host}")):
            return source["id"]
        name_words = [word for word in re.findall(r"[a-z0-9]+", source["name"].lower()) if len(word) >= 5]
        if name_words and sum(word in subject for word in name_words) >= min(2, len(name_words)):
            return source["id"]
    return "unmatched"


def default_query(sources: list[dict]) -> str:
    """Find authorized source senders even when a Gmail filter failed to label them."""
    domains = set()
    for source in sources:
        if not source.get("automationPermitted") or source.get("adapter") != "email" or source["id"] == "direct-submission":
            continue
        host = (urlparse(source.get("url", "")).hostname or "").removeprefix("www.")
        if host.endswith(".craigslist.org"):
            host = "craigslist.org"
        if host:
            domains.add(host)
    return 'newer_than:21d {label:tf-sales-sources subject:"[TF SALE SUBMISSION]" ' + " ".join("from:" + domain for domain in sorted(domains)) + "}"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sources", default="data/sales/sources.json")
    parser.add_argument("--output", default="build/sales-email-inbox")
    parser.add_argument("--query", default=os.environ.get("SALES_GMAIL_QUERY"))
    parser.add_argument("--limit", type=int, default=200)
    args = parser.parse_args()
    sources = json.loads(Path(args.sources).read_text())["sources"]
    token = access_token()
    query = urllib.parse.quote(args.query or default_query(sources))
    messages = []
    page_token = ""
    while len(messages) < args.limit:
        url = f"https://gmail.googleapis.com/gmail/v1/users/me/messages?q={query}&maxResults={min(args.limit - len(messages), 500)}"
        if page_token:
            url += "&pageToken=" + urllib.parse.quote(page_token)
        listing = request_json(url, token=token)
        messages.extend(listing.get("messages", []))
        page_token = listing.get("nextPageToken", "")
        if not page_token:
            break
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    matched = unmatched = 0
    for item in messages[:args.limit]:
        message = request_json(f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{item['id']}?format=raw", token=token)
        raw = base64.urlsafe_b64decode(message["raw"] + "=" * (-len(message["raw"]) % 4))
        source_id = source_for(raw, [source for source in sources if source.get("automationPermitted") and source.get("adapter") == "email"])
        (output / f"{source_id}-{item['id']}.eml").write_bytes(raw)
        matched += source_id != "unmatched"
        unmatched += source_id == "unmatched"
    print(f"downloaded={matched + unmatched} matched={matched} unmatched={unmatched} truncated={bool(page_token)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

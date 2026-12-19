# Marketplace autopilot in Muse (Dash)

> **Dash: the rules in [AGENTS.md](../../AGENTS.md) bind you like every other coder** (start with its "Start here" list and §11). This file only covers the Marketplace hooks.

Scripts and task texts for Dash (Jay's Meta assistant, in Muse) to list Thrifty Flippaz inventory on Facebook
Marketplace, answer routine buyer questions and report back. Built Dec 8 from Dash's capability brief.
The repo holds the only copy: Dash installs from here, so a fix lands everywhere.

**Nothing here is live until Jay sends Dash his green-light.** Every hook starts disabled. Dry-run each one
first, then enable it, and watch the first live write of each kind.

## Jay's green-light (as recommended Dec 8; Jay still has to send it to Dash)

1. **Posting:** each morning Dash sends the day's picks (max 8) in one message. One "yes" approves all of them. The poster hook then posts them, 3–10 minutes apart.
2. **Buyer questions:** answered without asking Jay. Price comes from the live listing.
3. **Offers:** at or above `OFFER_FLOOR_PCT` (90) of the listed price, accept. Below it, counter once at the listed price. The first buyer to set a pickup time gets the item. Others are told it's pending, and that they'll get a message if it falls through.
4. **Sold:** a sale counts only when the messages prove payment or pickup. Dash's existing sales recorder handles this. Don't rebuild it.
5. **Prices:** the live listing wins over the site. Every mismatch goes in the evening summary.
6. **Background runs:** back on for Marketplace posting and the evening summary only.

Limits that no setting changes:
- At most 8 new listings a day, 3–10 minutes apart.
- No drug-related or nude designs.
- Never change a price or add a fact the feed doesn't have.
- The only phone number Dash gives out is 707-560-3071, never the real line.
- Pickup at People's Coffee, 17th & Brommer.
- Messages to Jay only 6:30 AM–9:30 PM Pacific.
- Stop on any 429 or block. Never retry through another route.

## What runs where (credit cost)

| Piece | Mechanism | Credits |
|---|---|---|
| `marketplace_picks.py` + `mp_live.sh` | run inside the morning picks task | 1 agent run/day |
| `mp_poster_hook.sh` | hook, every 5 min; posts with `facebook-cli` itself | 0 (wakes Dash only on a problem, or after each post while `MP_POSTER_WATCH=1`) |
| `mp_questions_hook.sh` | hook, every 5 min; sends "Yes" to bare "is this available?" | 0; wakes Dash for anything else |
| `mp_summary.sh` | run inside the evening task | 1 agent run/day |
| sales recorder | Dash's existing `messenger-inbox-watch` + worker | unchanged |

Files: `mp_fb.sh` holds every `facebook-cli` call in one place. `mp_queue.sh` holds the queue and its state. `mp_record.sh` writes the posted file to the repo.

## Install (once; run it again to update)

```bash
mkdir -p ~/tf && cd ~/tf
for f in automation/muse/mp_fb.sh automation/muse/mp_live.sh automation/muse/mp_queue.sh automation/muse/mp_record.sh \
         automation/muse/mp_poster_hook.sh automation/muse/mp_questions_hook.sh automation/muse/mp_summary.sh \
         scripts/marketplace_picks.py data/marketplace/fb-categories.json; do
  gh api "repos/organicjason/thrifty-flippaz-site/contents/$f?ref=production/cloudflare" --jq .content | base64 -d > "$(basename "$f")"
done
chmod +x *.sh
```
Hooks: `hooks.add` both `~/tf/mp_poster_hook.sh` and `~/tf/mp_questions_hook.sh` at 300 s, with the poster hook's timeout at 600 s (a create with several photos can take minutes; at 120 s the run was killed mid-post, Dec 8). Then `hooks.dry_run` each, and `hooks.enable` only after Jay's green-light. Hook settings (environment): `MP_POSTER_WATCH=1` for the first days, then 0. `MP_REPLY_SEND=0` until the first watched reply, then 1. `SELF_NAMES="Jay Sunshine"` (the sender name Jay's messages show in the CLI).

## Check before enabling: `mp_fb.sh`

Claude wrote the `facebook-cli` calls from Dash's brief without seeing their JSON output. Check each one once against `--help` and a real read, and fix it in `mp_fb.sh`. Every script picks up the fix.
- `fb_live_listings` and `fb_details`: checked against the real CLI by Dash on Dec 8 and fixed (paging is `--after`, the id flag is `--listing-id`, a bogus id now fails).
- `fb_create` / `fb_created_id`: the argument spellings, and where the new id appears in the create output.
- `fb_details`: whether the id goes as `--id <id>` or positionally.
- `hatch_messenger_cli send --cid <id> --text-stdin`: first live send should be one low-stakes "Yes", and watched.
- **Category names** in `data/marketplace/fb-categories.json`. Only names in `verified` get posted. Today that's just "Antiques & Collectibles". The CLI has no category list and no dry run, so a name is confirmed only by a real post. To get there, the picks include **one** item a day with an unconfirmed name, marked `category_test`, and Jay approves it with the rest.
  - When it posts: add its `fb_category` to `verified` and write the file back on `main` (same `gh api` PUT pattern as `mp_record.sh`). `sync-from-main.yml` carries it to the site.
  - When the create fails on the category: the poster holds it like any other unclear create. Fix the name in `items` (the CLI may spell it differently), then `mp_queue.sh clear <slug>`.
  - Names still to confirm: "Men's Clothing & Shoes", "Women's Clothing & Shoes", "Toys & Games", "Cameras & Photo", "Home Decor", "Jewelry & Watches", "Auto Parts & Accessories", "Health & Beauty".

## Task 1: Morning picks (cron, daily 8:30 AM Pacific, timeout 10 min)

1. Refresh the categories: `gh api "repos/organicjason/thrifty-flippaz-site/contents/data/marketplace/fb-categories.json?ref=main" --jq .content | base64 -d > ~/tf/fb-categories.json`, then run `~/tf/mp_live.sh` (writes `~/tf/live.json`).
2. `python3 ~/tf/marketplace_picks.py --live ~/tf/live.json --out ~/tf/picks.json`
3. For each `already_up` row, run `~/tf/mp_record.sh posted <slug> <url>`. Those items are up but the repo didn't know.
4. Send Jay one message:
   - the numbered picks (title, price, category); mark the `category_test` one "(new category test)"
   - how many are in `needs_hand_category`
   - closing line: "Reply yes to post all, or name the ones to leave out."
5. When Jay answers yes: `~/tf/mp_queue.sh skip <slug> "Jay"` for each one he left out, then `~/tf/mp_queue.sh approve ~/tf/picks.json`. The hook posts from there.

If the picks script says "feed has no items", tell Jay the site feed is empty today. It isn't "nothing to list".

## Wake: "marketplace item posted" (only while MP_POSTER_WATCH=1)

Open the listing link. Check the title, price, photos and category, and that it's live. If something is wrong, edit it or delete it, run `mp_record.sh ended <slug> <url> "<why>"`, and tell Jay.

## Wake: "marketplace poster needs a check"

The create ran but no listing id came back. Check `my-listings` for the title before anything else:
- If it posted, run `~/tf/mp_queue.sh done <slug> <url>`.
- If it didn't, run `~/tf/mp_queue.sh clear <slug>`.

Never post it again by hand while the hook is holding it.

## Wake: "marketplace poster stopped"

Facebook refused with a rate limit or block. Posting is stopped for the rest of the day. Tell Jay in one line. Don't retry by any other route.

## Wake: "marketplace buyer questions"

Each item comes with `conversation_id`, `name`, `slug` (or null) and the recent messages. Reply in Jay's voice (`~/workspace/your_files/jay-marketplace-voice.md`): short texts, one counter and then done.
- **Questions:** answer price (live listing), size, measurements, condition and shipping from the listing and the feed entry. Include the item link `https://www.thriftyflippaz.com/shop/<slug>/` when it helps. If you don't know an answer, say Jay will get back to them, and put it in the summary. Never guess.
- **Offer at or above 90%:** accept, and set the pickup at People's Coffee, 17th & Brommer. Once a time is agreed, add the item to `~/hooks/state/mp-pending.json` as `{"<slug>": "<buyer>, <day time>"}`. The hook then stops saying "Yes" to other buyers.
- **Offer below 90%:** counter once at the listed price.
- **Item pending:** tell the buyer it's pending, and that you'll message them if it falls through.
- **`slug` is null:** the item is no longer for sale on the site. Check before answering.
- **Pickup happens or falls through:** remove the item from `mp-pending.json`. The sales recorder records the sale.

## Task 2: Evening summary (cron, daily 8:45 PM Pacific, timeout 5 min)

Send Jay the output of `~/tf/mp_summary.sh`, plus any questions waiting on him. Keep it as is: short.

## How it reaches the site

`mp_record.sh` writes `data/marketplace/marketplace-posted.json` on `main` through the GitHub contents API, the same pattern as the sales file. Then:
1. `sync-from-main.yml` copies it to the live branch.
2. `scripts/apply_marketplace_posted.py` records each listing in `src/data/platform-listings.json`, and its listing id in `data/sales/marketplace-map.json`.
3. The next build of `/ops/local-feed.json` shows the item as posted, so tomorrow's picks skip it.

When a listing is deleted or expires unsold, run `mp_record.sh ended <slug> <url> "<why>"`. The item comes back as a pick later.

# Marketplace autopilot in Muse (Dash)

Scripts and agent tasks for Dash, Jay's Meta assistant, to list Thrifty Flippaz inventory on Facebook
Marketplace, answer buyers and report back. The repo is the one copy: Dash downloads these files from here,
so a fix lands everywhere at once.

## Jay's green lights (the only ones; settings below)

1. **Posting:** each morning Dash sends the day's picks (max 8) in one message. One "yes" approves all of them. Dash then posts them on its own, 3–10 minutes apart.
2. **Buyer questions:** answered without asking Jay.
3. **Offers:** accepted at `OFFER_FLOOR_PCT` of the listed price or more. Below that, Dash counters at the listed price. With no floor set, offers go to Jay.
4. **Sold:** a sale counts only when the messages prove payment or pickup. Facebook's own "sold" label is not proof.
5. **Prices:** when the site and the live listing disagree, `PRICE_SOURCE` wins, and every mismatch goes in the evening summary.

```
OFFER_FLOOR_PCT=      # Jay fills in, e.g. 80. Empty = every offer goes to Jay.
PRICE_SOURCE=live     # live = the price buyers see on the listing; site = thriftyflippaz.com
SELF_NAMES="Jay Sunshine"
```

Hard limits that no setting changes: at most **8 new listings a day**, **3–10 minutes apart**. Never list drug-related (cannabis, mushroom, psychedelic) or nude designs on Marketplace. Never change a price, and never add a fact the feed or the listing doesn't state. The only phone number Dash gives out is **707-560-3071**.

## Install (once)

```bash
mkdir -p ~/tf && cd ~/tf
for f in automation/muse/mp_record.sh automation/muse/mp_queue.sh automation/muse/mp_poster_hook.sh \
         automation/muse/mp_questions_hook.sh scripts/marketplace_picks.py; do
  gh api "repos/organicjason/thrifty-flippaz-site/contents/$f?ref=production/cloudflare" --jq .content | base64 -d > "$(basename "$f")"
done
chmod +x *.sh
```
Register two hooks, every 5 minutes: `~/tf/mp_poster_hook.sh` and `~/tf/mp_questions_hook.sh`. The existing sales watcher stays as it is. Run the install again to pick up updates.

## Task 1: Daily picks (scheduled, 8:30 AM Pacific)

1. Save Jay's live Marketplace listings as `~/tf/live.json`: `[{"title","price","listing_id","url"}]`, active listings only.
2. Run `python3 ~/tf/marketplace_picks.py --live ~/tf/live.json --out ~/tf/picks.json`.
3. For each row in `already_up`, run `~/tf/mp_record.sh posted <slug> <url>`. These are items Jay already has up that the site didn't know about.
4. Send Jay **one** message: numbered picks with title, price and photo count, plus any `category_note`. End with "Reply yes to post all, or name the ones to leave out."
5. When Jay says yes, run `~/tf/mp_queue.sh approve ~/tf/picks.json` (first drop anything he named with `mp_queue.sh skip <slug> "Jay"`). The poster hook does the rest.

If the script exits with "feed has no items", tell Jay the site feed is empty today and stop. It's not "nothing to list".

## Task 2: Poster (woken by mp_poster_hook: "post next marketplace item")

The wake carries one `item`. Post it on Jay's personal profile with the item's own title, price (`PRICE_SOURCE` doesn't apply to new listings: use the feed price), condition, description and photos, in that order of photos. Pick the category from the title. If `category_note` is set, use the closest category and mention it in the evening summary. Location Santa Cruz.
- Posted: run `~/tf/mp_queue.sh done <slug> <listing url>`. That records it in the repo and spaces the next post.
- Failed: run `~/tf/mp_queue.sh skip <slug> "<reason>"`. Never retry the same item the same day.

## Task 3: Buyer replies (woken by mp_questions_hook: "marketplace buyer questions")

For each thread, find the item: the listing in the thread, matched to the site feed by title. Answer from the listing and the feed only (price per `PRICE_SOURCE`, size, measurements, condition, pickup in Santa Cruz, shipping if the item page offers it). Include `https://www.thriftyflippaz.com/shop/<slug>/`.
- **Offer at or above the floor:** accept, and ask them to text 707-560-3071 to set a pickup time.
- **Offer below the floor:** counter at the listed price, politely, once.
- **No floor set:** say you'll check with Jay, and put the offer in the evening summary.
- **Two buyers:** the first to set a pickup time gets the item. Tell the others it's pending, and that you'll message them if it falls through.
- If you don't know the answer, say Jay will reply, and put it in the summary. Never guess.

## Task 4: Evening summary (scheduled, 8:45 PM Pacific)

One message to Jay:
- what was posted today, with links (`mp_queue.sh status`)
- offers and pickups waiting on him
- questions Dash couldn't answer
- price mismatches (from the day's `picks.json`)
- skipped items and why

## How it reaches the site

`mp_record.sh` writes `data/marketplace/marketplace-posted.json` on `main`. `sync-from-main.yml` copies it to the live branch, and `scripts/apply_marketplace_posted.py` records each listing in `src/data/platform-listings.json`. The next build's `/ops/local-feed.json` shows the item as posted, so tomorrow's picks skip it. Use `mp_record.sh ended <slug> <url> "<why>"` when a listing is deleted or expires without selling. Sales keep going through Dash's existing `data/sales/marketplace-detected.json`.

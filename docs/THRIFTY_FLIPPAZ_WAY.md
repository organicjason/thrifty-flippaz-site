# The Thrifty Flippaz Way

**Jay, 2026-12-15: "Everything needs to be unified. Everything needs to say the same thing, everything needs to point to the same places … we are going to lock this in."**

This is the one standard for everything Thrifty Flippaz *creates*: videos, posts, cards, captions, listings copy and guides. Every coder (Claude, Codex, DeepSeek, any other) and every script follows it. Where any other doc, config, prompt, comment or past instruction says something different about what we make, **this file wins**. Fix the other place in the same PR. `AGENTS.md` stays the rulebook for *how coders work*. This file is *what the work must produce*.

## Live today vs target

This is the production standard. A rule here does not by itself mean a deployment passed. Use [#296](https://github.com/organicjason/thrifty-flippaz-site/issues/296) for the latest evidence. The pre-#301 camera preview proved intake and private delivery only. It failed the finished-video standard.

[#301](https://github.com/organicjason/thrifty-flippaz-site/pull/301) routes new Studio work to private previews and shares the daily reservation ledger with intake. The first automated Studio B profile covers eligible Hunt footage. A missing speaker approval leaves speech silent. Instagram and Facebook must hold when a current, channel-specific approval or stock evidence is missing. Marketplace and other profiles still require separate verification.

## 1. The end product

- **Quality bar: Patina and Major Score.** Every video is judged side by side against them ([benchmarks](VIDEO_BENCHMARKS.md)). The look and quality are constant. Subject, story, tone, humor, order, pacing and payoff change with each video.
- **What every finished video has:**
  - a hook in the first 2.5 s;
  - real evidence beats (tags, details, the find);
  - the house type: heavy white line, gold second line, gold mono kicker `PLACE / DATE` or `SOURCE / PRICE`;
  - the logo;
  - Jay's own words as captions when he speaks;
  - one payoff;
  - a punchline ending, never a call-to-action slide.
- **Format:** 1080×1920 vertical, **24 fps**, cuts on the 1.25 s grid (30 frames), 15–30 s. Music: until a better option is chosen, use royalty-free tracks in the house genre (funk, soul, lo-fi) that Jay has approved. Candidates already land in `03_GOLDEN_SNAPSHOTS/music_candidates`, and the approved ones rotate per style. With no approved track, the export is silent and Jay adds music in Instagram. A better music source is a later project, not a blocker.
- **Voice:** first person, dry, specific, in on the joke. Jay is the punchline. The people he buys from, works for and sells to are never the target ([running jokes](../config/running_jokes.json)).
- **Real numbers only:** every price, date and total comes from a record (a purchase note or receipt, a sale record, a verified comp). If the record is missing, the beat is cut. It is never guessed and never left out silently.

## Live today vs target (keep this honest; update it in the PR that changes it)

| Area | Target (this file) | Live on 2026-12-15 |
|---|---|---|
| Finished video | Patina/Major Score bar, §1 checks | Phone pipeline makes private review cuts only. No story cut has passed §1 yet. The 16:27 Capture_Review proves intake and delivery, not a finished video. |
| Labels | AI labels every new clip under the cap | Pending #301. Until it merges, new clips are `unknown`. The 11 clips indexed on Dec 15 need a versioned relabel (#296). |
| Captions in Jay's words | Verified owner speech bound to frames | Transcription support only (#301). Phone uploads need an owner-speech check before captions appear. |
| Paid-AI cap | $2/day shared by labelling and Studio | Labelling only (#301). Studio `direct.py` still calls OpenAI directly, uncapped. |
| Approval queue | Everything is a private draft until Jay approves | Studio writes straight to `04_READY_TO_POST`. The IG worker posts photos and carousels without `manifest.approved`, rewrites hashtags, and can post up to 9 min after selecting. |
| Inventory check | Fresh sold/held/listed check right before every post, repost and Facebook retry | Feed membership only. Not yet checked at write time. |
| 24 fps | Everywhere | Studio, haul and edit examples are at 24 fps. The phone pipeline templates are still at 30 fps. |

## 2. Where each part of the standard lives (one place each)

| What | The one source | Notes |
|---|---|---|
| Look, layout, pieces, review checks | [VIDEO_BENCHMARKS.md](VIDEO_BENCHMARKS.md) | The capability library: title card, hook, chip, callout, tag, gag card, price ladder, sold reveal, stat bars, sticker, sign-off |
| Techniques and episode recipes | [EDIT_LIBRARY.md](EDIT_LIBRARY.md) (generated from `templates/edit_library.json`) | Morning grind, sourcing run, product doc, sale reveal, weekly haul |
| Series, beats, content types | [`config/story_bible.json`](../config/story_bible.json) | Every format maps to these series. There is no other story vocabulary. |
| Voice, running jokes, threads | [`config/running_jokes.json`](../config/running_jokes.json) | |
| Measured reference edits | [EDIT_EXAMPLES.md](EDIT_EXAMPLES.md), [HAUL.md](HAUL.md) | Become engine profiles, not separate tools |
| Privacy and screens | This file, §5 | |
| How it runs | [VIDEO_PIPELINE.md](VIDEO_PIPELINE.md), [#296](https://github.com/organicjason/thrifty-flippaz-site/issues/296) | One intake, one engine, one approval queue |

## 3. One system

- **One intake:** TF Intake is the phone drop. The Thrifty Flippaz library is the base. Clips are labelled and indexed in place. Chapter notes from the Tag Clip shortcut give context ([#289](https://github.com/organicjason/thrifty-flippaz-site/issues/289)).
- **One engine:** every format comes from the same plan and the same pieces: reels, cards, carousels and captions. The rules pick the recipe and make every cut. AI labels what is in each clip and may suggest an alternate cut on request ("rules + AI suggests", Jay 2026-12-15).
- **One approval queue:** every output is a private draft until Jay approves it. Publishers (the IG worker, Marketplace, the site) only publish from that queue and never create or rewrite content.
- **Nothing is stranded:** no existing piece is retired until the engine reproduces its output from the same inputs. Status lives in the #296 ledger.

## 4. Done means the result, verified

A job is finished only when the result is checked at its destination against this standard. "The job exited 0" is not finished.

| Output | Done when |
|---|---|
| Video draft | A new playable draft in Drive passes the §1 checks (hook, evidence, type, captions, payoff, ending, grid, format), and every number traces to a record |
| Post or repost | Published post ID, plus a fresh inventory check right before posting: sold stops it, held suspends it, already listed is never duplicated, uncertain is withheld |
| Listing | Correct listing verified at its public URL |
| Research | Sourced, dated findings saved where the engine can read them |

A bare cut with no graphics, captions or story **fails**, and is reported as a failure.

## 5. Privacy

- No private details on screen: phone numbers, emails, addresses, card, account and order numbers, last names, large photos of other people. First names and small avatars may stay ([#294](https://github.com/organicjason/thrifty-flippaz-site/issues/294)).
- Screens are POV footage only once the redaction above has been applied. If a frame can't be read clearly, it isn't used.
- A shelf item never proves a purchase. A screen never proves a sale.

## 6. Paid AI and work

- **Caps:** OpenAI $2/day, shared by labelling and Studio (`scripts/openai_budget.py`). DeepSeek $1.50/day (`scripts/deepseek_budget.py`). When the cap is hit, work waits for the next day. It never fails into a retry loop.
- **Who does what:** DeepSeek researches and gathers evidence ([#298](https://github.com/organicjason/thrifty-flippaz-site/issues/298)). Claude and Codex build, review and verify. One owner per task.
- **No waste:** a task that fails the same way twice stops and gets diagnosed, never re-run blind. A weekly report compares spend against verified output.

## 7. What Jay supplies (the engine cannot invent it)

- **Footage:** enough coverage per outing. The hook shot, the find, tag and detail close-ups, the purchase, the reaction.
- **Tag Clip notes:** what's happening, and **"bought …" for purchases with the price**. Without them, a find is never shown as bought.
- **Final approval** of every draft before posting.

## 8. Formats standard today and formats that need Jay

- **Standard now** (fully specified by benchmarks and recipes): product doc (Patina), sale reveal (Major Score), sourcing run, weekly haul and multi-find haul, morning grind.
- **Need Jay's input to reach a template** (the engine holds them as review drafts until then): storage unit, empty-handed, from the same box, record-breaking non-movement, guides video, community.

## 9. Superseded instructions (resolved toward the end product)

| Older instruction | Now |
|---|---|
| "Editing is script-only, no AI" (2026-12-13) | Rules make every cut. AI labels clips and suggests on request (2026-12-15). |
| TF Intake is the only clip source (#288) | Library is the base, TF Intake is the drop (#289, #296) |
| 01 Inbox is the only drop (2026-12-13) | TF Intake is the drop |
| The_Hunt "visual only: no item names, prices or claims" | Names and prices appear when a record backs them (purchase note, receipt, sale). Otherwise they are cut. |
| Music added only by Jay in Instagram | Jay-approved royalty-free tracks are used. Silent plus Instagram music only when none is approved. |
| Pipeline templates at 30 fps | 24 fps, the benchmark grid. Templates convert when they fold into the engine. |
| AI labelling removed from the video workflow (#288) | Restored under the $2/day cap (#296) |
| Feed posts without approval | Every output goes through the one approval queue |

# The Thrifty Flippaz Way

**Jay, 2026-12-15: "Everything needs to be unified. Everything needs to say the same thing, everything needs to point to the same places … we are going to lock this in."**

This is the one standard for everything Thrifty Flippaz *creates*: videos, posts, cards, captions, listings copy and guides. Every coder (Claude, Codex, DeepSeek, any other) and every script follows it. Where any other doc, config, prompt, comment or past instruction says something different about what we make, **this file wins**. Fix the other place in the same PR. `AGENTS.md` stays the rulebook for *how coders work*. This file is *what the work must produce*.

## 1. The end product

- **Quality bar: every finished video** (Jay, 2026-12-25: "It's not just two samples"). Patina and Major Score are the two with measured timing ([benchmarks](VIDEO_BENCHMARKS.md)); the notes on how the others were built are in `scripts/story_history/approved_creative.json` and `config/jays_voice.json`, and `next_episode.py` hands all of them to each new video. The look and quality are constant. Subject, story, tone, humor, order, pacing and payoff change with each video.
- **What every finished video has:**
  - a hook in the first 2.5 s;
  - real evidence beats (tags, details, the find);
  - the house type: heavy white line, gold second line, gold mono kicker `PLACE / DATE` or `SOURCE / PRICE`;
  - the logo;
  - Jay's own words as captions when he speaks;
  - one payoff;
  - an earned ending: a punchline if the story warrants it, otherwise the actual result, discovery or human connection; no generic call-to-action slide.
- **Format:** 1080×1920 vertical, **30 fps** (Jay, 2026-12-25; the 24 fps benchmarks keep their timing in seconds), frame-authored cuts (the reference 1.25 s grid is optional), generally 15–30 s when the story warrants it. The Director chooses the sequence, shot count, timing and techniques; source/audio safety and graphic readability constrain execution, not storytelling. Music: until a better option is chosen, use royalty-free tracks in the house genre (funk, soul, lo-fi) that Jay has approved. Candidates already land in `03_GOLDEN_SNAPSHOTS/music_candidates`, and the approved ones rotate per style. With no approved track, the export is silent and Jay adds music in Instagram. A better music source is a later project, not a blocker.
- **Jay's own words while filming** (Jay, 2026-12-25) are one more source for that voice: context that shows what a story is, what he cares about and how he'd say it. Quote, paraphrase, answer or build on them freely where they help, or leave them out. Never a word-for-word script or a required line; the finished copy is Thrifty Flippaz.
- **Voice:** first person, conversational, dry, specific and genuinely enthusiastic. The contradiction is funny, not Jay’s competence or the legitimacy of his business. A joke is optional; useful information, art and community can stand sincerely. The people he buys from, works for and sells to are never the target. Use [the shared running-jokes rules](../config/running_jokes.json) for the actual creative decision, source evidence and delivery. Jay’s Dec 20 corrections override older broad “Jay is the punchline” and mandatory-punchline language, including in the old benchmark prompt; no generic reseller jokes.
- **Real numbers only:** every price, date and total comes from a record (a purchase note or receipt, a sale record, a verified comp). If the record is missing, the beat is cut. It is never guessed and never left out silently.

## Live today vs target

Use [#296](https://github.com/organicjason/thrifty-flippaz-site/issues/296) for production evidence. The 16:27 camera preview proved private delivery only. [#301](https://github.com/organicjason/thrifty-flippaz-site/pull/301) deployed these changes on December 15.

| Area | Production behavior | Evidence still required |
|---|---|---|
| Finished video | The Hunt and the Morning Grind opening use Studio B at 30 fps on eligible windows. Other legacy templates still have their earlier timebases. | Verify the new private MP4 against §1. |
| Labels | Intake indexes originals in place. The first paid pass held nine generic unknowns and excluded two screens. | Exclude tests first. Use notes as context, then check privacy and visible windows. Store B-roll trims without changing the original. |
| Captions | Only approved sole-speaker intervals on the exact source can supply captions. Unknown speakers stay silent. | Verify complete caption cues on selected frames. |
| Budget | Intake and Studio share one serialized $2 daily OpenAI reservation ledger. Owner-confirmed Studio bundles are counted in it but not deferred by the cap (Jay 2026-12-16); labelling and other routine callers stay capped. | Use private receipts for totals. |
| Approvals | New Studio drafts go to private previews. The poster requires a private receipt for each channel and revision. | No public test post. Only Jay approves publication. |
| Inventory | The worker checks fresh feed membership and media bytes again before publishing, including reposts and Facebook retries. | The deployed feed must reflect current stock. |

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

- **One intake:** TF Intake is the phone drop. The Thrifty Flippaz library is the base. Clips are labelled and indexed in place. Timestamped notes in TF Intake give chapter context ([#289](https://github.com/organicjason/thrifty-flippaz-site/issues/289)).
- **One engine:** every format comes from the same plan and the same pieces: reels, cards, carousels and captions. Shared creative intelligence guides the Director; the Director makes the owner-confirmed edit, and the same deterministic renderer executes it. No predetermined scene count, capture-order lock, or fixed timing grid. The automatic rules-based path remains for routine activity previews.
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

### Voice acceptance (owner calibration, 2026-12-20)

Use the actual approved Major Score, Patina, Morning Grind, Corporate HQ, Just Looking, Lowered Expectations and Meditative Moments references; the owner’s PSA concept is a story-direction example, not a video approval. The shared voice rules are in the existing running-jokes file. The held-out judgement cases are in the [offline benchmark](../scripts/editorial/voice_benchmark.json), with provenance and expected decisions; never inject those labelled cases into the generating prompt.

Run the existing editorial script locally, without model credentials:

```sh
python3 scripts/editorial/continuity.py --voice-cases > /tmp/tf-voice-cases.json
python3 scripts/editorial/continuity.py --score-voice /path/to/independent-verdicts.json
python3 -m unittest discover -s scripts/editorial -p test_continuity.py
python3 -m unittest discover -s scripts/studio -p test_creative_brief.py
```

An independent reviewer receives only the blind cases (not the labelled fixture), and returns a JSON array of decisions with id, verdict (accept or reject) and reason for each. One false acceptance or less than 90% of positive cases recognized fails; incomplete or duplicate decisions fail. This first benchmark measures judgement on known premises, not new-script naturalness or final-video delivery. The next owner-authorized existing Studio run must use an unseen real source packet, keep the actual rendered MP4 private, and compare its wording, story, evidence, timing, audio and visual delivery against matched approved content; record specific failures and never publish or retry on benchmark failure. Do not consume extra model calls or change a review receipt merely to report a pass. The rules and offline scorer are not, by themselves, a final-render gate.


## 5. Editorial use of screen footage (Jay, 2026-12-16)

- All footage Jay intentionally uploads is source material for content. Do not classify whole videos as private because they show people, messages, names, or a sales/account screen. Use each source according to its editorial purpose; the normal final-cut approval still applies.
- Real buyer conversations and sales reports are POV evidence: isolate the relevant message bubbles, typing, or sales figures with tight, source-derived crops and timed editorial cuts. Never invent or recreate a conversation. Do not open on a chat page; establish the story with the Thrifty Flippaz opener first.
- Exclude only information irrelevant to the viewer or genuinely sensitive (phone numbers, home addresses, account/card numbers, passwords, credentials and similar identifiers). Crop, obscure, or omit the affected region/seconds; retain the useful footage. A restricted display window is not a classification of the original video.
- A shelf item never proves a purchase. A screen never proves a sale.

## 6. Paid AI and work

- **Caps:** OpenAI $2/day, shared by labelling and Studio (`scripts/openai_budget.py`). DeepSeek $1.50/day (`scripts/deepseek_budget.py`). When the cap is hit, work waits for the next day. It never fails into a retry loop. Exception (Jay 2026-12-16, "no cap"): Director calls for an owner-confirmed bundle are not deferred by the cap. They are still reserved, settled and counted, with at most two plan calls per bundle, with one advisory comparison of the actual output to the visual benchmarks; no automatic paid rewrite.
- **Who does what:** DeepSeek researches and gathers evidence ([#298](https://github.com/organicjason/thrifty-flippaz-site/issues/298)). Claude and Codex build, review and verify. One owner per task.
- **No waste:** a task that fails the same way twice stops and gets diagnosed, never re-run blind. A weekly report compares spend against verified output.

## 7. What Jay supplies (the engine cannot invent it)

- **Footage:** enough coverage per outing. The hook shot, the find, tag and detail close-ups, the purchase, the reaction.
- **Chapter notes:** what's happening, and **"bought …" for purchases with the price**. Without them, a find is never shown as bought.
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
| Studio at 24 fps | 30 fps everywhere (Jay, 2026-12-25). Benchmark cues are converted by time, never copied as frame numbers. |
| AI labelling removed from the video workflow (#288) | Restored under the $2/day cap (#296) |
| Feed posts without approval | Every output goes through the one approval queue |

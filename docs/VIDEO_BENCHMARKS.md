# Video benchmarks: the studio rulebook

> Part of [the Thrifty Flippaz Way](THRIFTY_FLIPPAZ_WAY.md), the one standard for everything we create. Where this file disagrees with it, the Way wins.


Jay, 2026-12-13. The video system is an AI-directed, programmatic video studio:
AI reads the day's material, picks a creative treatment, chooses pieces from a
reusable capability library, directs the scripted renderer, reviews the render
and asks for revisions. The look and quality stay constant; the subject, story,
tone, humor, scene order, pacing and payoff change with each video.

**Patina** and **Major Score** are the quality benchmarks. Each is ONE example
type, not a template for every video. Anything the pipeline renders must be judged
side by side against these two.

Source files in the shared [Thrifty Flippaz - Video Style References](https://drive.google.com/drive/folders/1duhfzbkIRHGlj9vjx33H8sU2EskF_hzO) folder

- `00-Claude-Video-Reference-Logic.txt` contains the production decisions and archived V4 visual source. Both editors use the same reference.
- `Patina-and-Major-Score.pdf` and `Patina-and-Major-Score-Cues.csv` give visual examples and 24 fps timing. Patina motion estimates come from the final export. The archived V4 code documents that particular edit. The active renderer is `scripts/studio/render.py`.
- `01-Patina-Visual.mp4`: 30.0 s, 1080x1920, 24 fps, no audio track
- `02-Major-Score-V4-Visual.mp4`: 20.0 s, 1080x1920, 24 fps (the V4 upload had AAC audio)

Frame sheets: `docs/video-benchmarks/patina-frames-1s.jpg` (1 frame per second),
`docs/video-benchmarks/major-score-frames-2s.jpg` (1 frame per 2 s).

## One Studio renderer

Both automatic intake and requested Studio edits use the director in `scripts/studio/direct.py`, the eligible pieces in `templates/edit_library.json`, the same plan validator and `render_plan`. The automatic adapter supplies hash-verified camera windows and timed owner captions. It spends nothing on an additional director call. The director uses the morning or sourcing recipe and records the benchmark revision with the private plan. A product reveal still needs item evidence. Unverified speech stays silent.

Only Studio renders new production drafts. An unsupported or incomplete sequence waits for evidence. Prior review MP4s and the legacy offline replay code remain intact. An existing published example or a bare capture review cannot satisfy editorial acceptance.

## Constant: the house production language

These hold for every video, whatever the treatment.

- **Format:** 1080x1920 vertical, 30 fps delivery (Jay, 2026-12-25). The two references were measured at 24 fps; Studio converts their cues by time.
- **Reference timing:** the two example edits land on a 1.25 s grid (30 frames at the references' 24 fps, 37 at 30 fps). New Director cuts may land on any executable frame.
  Patina cuts exactly every 2.5 s (12 shots). Major Score cuts at
  1.25, 2.5, 5, 10, 12.5, 16.25 s. Measured with ffmpeg scene detection.
- **Headline:** heavy sans (Plus Jakarta Sans 800), 1-2 short lines, line 1
  white, line 2 gold `#FFC72C`, ending with a period. Over footage it sits on a
  dark bottom gradient, left-aligned, lower third to middle.
- **Kicker:** small gold mono caps (JetBrains Mono) above the headline, format
  `PLACE / DATE` or `SOURCE / PRICE` (e.g. `GOODWILL / NOV 5`,
  `SANTA CRUZ, CA / AUG 01`, `GOODWILL / PAID $29`, `EBAY / I PAID $29`).
- **Logo:** Thrifty Flippaz badge top-left over footage. On card layouts it sits
  on the gold rule between the photo strip and the panel.
- **Card layout:** photo strip on the top ~1/3, gold rule, then a green
  `#0B3D24` or cream `#FFF6E0` panel below with text in the panel.
- **Evidence beats:** close-ups of tags and details with a short label and a gold
  dash underline (Leather Gold, YKK zippers, Side laces, Genuine leather,
  Finland Method).
- **Real numbers only:** every price, date and total comes from real sale or
  purchase records. Never invented.
- **Humor:** dry, specific, conversational and genuinely enthusiastic when warranted. Let evidence carry the joke; no manufactured incompetence or forced comedy.
- **Ending:** an earned payoff — a joke, result, discovery or human connection — not a generic CTA slide.
- **Audio:** visual and music are separate layers (Patina has no audio track).

## Variable: what the director chooses

| | Patina | Major Score |
|---|---|---|
| Treatment | Product documentary / detail tour | Financial reveal |
| Story | $29 leather jacket, already broken in, sold to a buddy for $80 | $29 fox coat, priced down by offers, sold on eBay for $375 in 8 days |
| Length | 30 s, even 2.5 s pace | 20 s, quick open, holds on the numbers |
| Opener | Green title card (logo + `SANTA CRUZ, CA / AUG 01`), then the rack shot with location chip | Cold open on the item: "This $29 coat / is a problem." |
| Middle | Hook question, "That patina", tag close-ups, detail callouts, on-location gag cards | Lining tag, price ladder, sold reveal, month-vs-coat stat bars |
| Payoff | "Sold for $80." | "Eight days later. / $375. Sold." |
| Ending | "Put it on the whole internet..." then cream card "...to sell it to a buddy of mine." + `THAT'S SANTA CRUZ.` | "This did absolutely nothing to discourage my shopping habits." + tilted gold tag `ANYWAY, BACK TO GOODWILL.` |

### Shot lists (measured)

**Patina (30 s)**
| t (s) | Shot | Piece |
|---|---|---|
| 0-1 | Green card: logo, `SANTA CRUZ, CA / AUG 01`, rack strip on top | title card |
| 1-2.5 | Jacket on the rack, location chip | establishing + chip |
| 2.5-5 | "You leaving this / on the rack for $29?" | hook over footage |
| 5-7.5 | Collar zipper close-up, kicker `THAT PATINA.`, "Somebody already broke it in for me." | detail + caption |
| 7.5-10 | Tag: "Genuine leather" | tag close-up |
| 10-12.5 | Tag: "Leather Gold" | tag close-up |
| 12.5-15 | "Side laces" | detail callout |
| 15-17.5 | "YKK zippers" | detail callout |
| 17.5-20 | "My photo studio." / cream panel `ON LOCATION` "Goodwill parking lot." | on-location gag card |
| 20-22.5 | "My sales office. People's Coffee." / black panel `MARKETPLACE / OCT 23`, chat bubbles "Head over now" / "Cool c y there" | chat-bubble mock |
| 22.5-25 | `GOODWILL / PAID $29`, "Sold for $80." | sold reveal |
| 25-27.5 | "Put it on the whole internet..." | setup line |
| 27.5-30 | Cream card "...to sell it to a buddy of mine." `THAT'S SANTA CRUZ.` | sign-off card |

**Major Score (20 s)**
| t (s) | Shot | Piece |
|---|---|---|
| 0-2.5 | Coat on rack, `GOODWILL / NOV 5`, "This $29 coat / is a problem." | hook over footage |
| 2.5-5 | Lining tag, `INSIDE THE LINING`, "Vintage fox. / Finland Method." | tag close-up |
| 5-10 | Green panel, `EBAY / I PAID $29`, "My pricing strategy." Ladder builds row by row: $799 "I know what I've got." -> $420 "I'm flexible." -> $416.25 "Firm on the quarter." (offer expired) -> gold row $375 "Keep the quarter." | price ladder |
| 10-12.5 | `NOV 13 / EBAY`, "Eight days later. / $375. Sold." | sold reveal |
| 12.5-16.25 | Cream panel `NOVEMBER 2026 / SANTA CRUZ`, "All month at Goodwill $349.91" bar, then "One fox coat $375" gold bar, `EBAY SALE / BEFORE FEES` | stat bars |
| 16.25-20 | "This did absolutely nothing / to discourage my shopping habits." + tilted tag | sticker end tag |

## Capability library (from the two benchmarks)

Each piece is a script-rendered module with fixed styling and parameters the
director fills in. The director may only use pieces from this list; new pieces
get built, tested against the benchmarks, then added.

1. **Title card**: green panel, logo, kicker; optional photo strip.
2. **Hook over footage**: two-line headline + kicker on bottom gradient.
3. **Location chip**: green pill with mono `PLACE / DATE`.
4. **Detail callout**: short label + gold dash underline over a close-up.
5. **Tag close-up**: kicker + two-line headline over a label shot.
6. **On-location gag card**: footage strip + cream panel, `ON LOCATION` kicker.
7. **Chat-bubble mock**: black panel, Marketplace-style bubbles revealed in order.
   Text must come from a real conversation.
8. **Price ladder**: green panel, rows build in sequence, old prices struck
   through, final row highlighted gold.
9. **Sold reveal**: kicker with source/date, big gold price line.
10. **Stat bars**: cream panel, labeled totals with proportional bars.
11. **Sticker end tag**: tilted gold label with mono text.
12. **Cream sign-off card**: footage strip, headline, mono sign-off line.

## Director rules

- Pick one treatment that fits the material (e.g. coffee ritual, Goodwill hunt,
  product doc, sale reveal, storage-unit transformation, failed-trip comedy,
  packing BTS, building automation, ID mini-doc).
- Every claim on screen must trace to footage, transcript or records. If a fact
  is missing, cut the beat; don't guess.
- The Director chooses any executable frame range, order and number of cuts. Aim for 15–30 s when appropriate; no prescribed scene layout.
- One open hook and one earned payoff. A punchline is optional; a sincere ending can be the correct voice.


### Typography mask safety (Jay, 2026-12-17)

- No image/video crop, transition mask, animated clipping path, or overflow container may slice through a visible glyph or hide a text line. Text and picture masks must be independent layers.
- Animate complete text using opacity, translation, or whole-word/line entrances on the beat. A wipe may reveal complete words but must never expose a partial letter. Photo motion and mask transitions remain available.
- Center centered-layout sign-off lines, including Santa Cruz, CA, by the actual rendered text width against the logo and canvas center; never position a centered line by an estimated left offset.
- Validate text bounds and platform-safe margins with the actual selected font. Review the actual render at 0%, 25%, 50%, 75%, and 100% of every entrance, including transitions and final holds; a clipped glyph fails review even if the final card is clean.
- For mask-only revisions preserve wording, photo selection/crops, all other graphics and animation, scene timing, cuts, music and mix. Keep the original and verify the revised export before replacing an approved review file. Use the established Remotion renderer, not a Pillow fallback.

## Review rules

The reviewer compares contact sheets of the render with these benchmarks and
checks: purposeful rhythm and connected evidence, type hierarchy (kicker / white line / gold line), logo
placement, safe margins, text legible over footage, every number backed by a
record, a clear hook in the first 2.5 s, a payoff, and an ending beat. Inspect actual wording, motion, timing and audio; reference sheets alone cannot verify audio or delivery. Editorial warnings stop the owner-authored plan before rendering. The private preview receipt records the exact voice brief and rendered hash with independent review pending; no invented pass, automatic paid review, or rerender.

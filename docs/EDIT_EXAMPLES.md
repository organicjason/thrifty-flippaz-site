# From a hand edit to a reusable cut

> Part of [the Thrifty Flippaz Way](THRIFTY_FLIPPAZ_WAY.md), the one standard for everything we create. Where this file disagrees with it, the Way wins.


[Joint review #263](https://github.com/organicjason/thrifty-flippaz-site/issues/263) · [Studio](NOW.md#studio) · [Examples](../templates/edit_examples/)

An editor picks a specific cut, records the choices that improved it and tests those choices on different material. The catalog leaves unrepresented Story Bible categories empty. Nothing selects a template by default or promotes a private decision into a shared rule.

| Reference | Editorial job | What to carry forward | What changes each time |
| --- | --- | --- | --- |
| [Goodwill haul](../templates/edit_examples/goodwill_haul_v1.json) | Give several finds room to read | Delay the question, separate evidence from the joke, add up the costs | Number of cards, actual reveal, whether another trip happened, ending |
| [Patina](../templates/edit_examples/patina_v6.json) | Show why one item mattered | Let the viewer inspect it before telling the local sale story | Marks, wear, location, confirmed sale, personal payoff |
| [Major Score](../templates/edit_examples/major_score_v4.json) | Show how a price became a sale | Separate the price history, sale and gross comparison | Documented offers, dates, result, reaction |

## What changed in Goodwill

The 24 fps cut grew from 840 to 980 frames. Each of three ordinary cards gained 28 frames. The joke gained 56 frames. The rest of the sequence kept its length. The gold question became legible about 37 frames into the rack shot, previously about 12. Visible text thresholds are estimates. The joke reserves 28 frames for the setup and 70 for the payoff. Retail changes to comparable sales 39 frames into a 90-frame card. The closing invitation replaced a callback without lengthening the ending.

Use the multi-find version only when the evidence fits. A different item needs its own observation. For one trip, remove the entire return and rebuild the total and ending. A short hunt and a weekly recap need separate examples. [#262](https://github.com/organicjason/thrifty-flippaz-site/issues/262) owns the specialized haul assembly.

## Work on a new episode

Run from the repository root with a private working directory outside the checkout. An editor supplies the picture, evidence and decisions. Keep the resulting sheets, review notes and video private.

```sh
editor=scripts/studio/edit_examples.py
python3 "$editor" list
python3 "$editor" reference goodwill_haul_v1 --before
python3 "$editor" reference goodwill_haul_v1
python3 "$editor" sheet goodwill_haul_v1 --omit return_trip --omit joke \
  --omit comparison_pair --repeat comparison 2 > "$PRIVATE/episode.json"
```

1. Review the new material. Prepare 9:16 constant 24 fps picture clips next to the sheet. Enter each basename in `src`, the first source frame in `start` and the exclusive end of the safe range in `reviewed_end`. All frame numbers start at zero. For a still, prepare a clip with the intended motion first.
2. Enter a private record reference for each evidence field and explain the choice in `decision`. Check the evidence yourself. The tool checks presence, time ranges and cue order. It cannot authenticate a sale, read the picture or verify redaction. For a message use only an anonymized original recording or omit the exchange.
3. Keep cue offsets relative to each clip. On steps marked `retime`, set the length and cue offsets to the actual action. A change to a fixed duration or cue needs a distinct example.
4. Assemble a silent 450 × 800 timing preview. Review the new cut, including each price, text entrance, total and the final line.

```sh
python3 "$editor" plan "$PRIVATE/episode.json" --preview "$PRIVATE/review.mp4" > "$PRIVATE/timeline.json"
```

The preview trims and joins prepared picture with FFmpeg. It does not generate overlays, motion, captions or audio. The timeline carries editorial cues separately, in absolute frames. Reopening an original full Studio plan still uses [the existing workspace](HANDOFF.md#resume-a-studio-edit). The live renderer rounds durations to a 30-frame grid. Sending these 70- and 98-frame cuts through that grid would lose the hand timing.

## Feed back the next correction

Keep private facts in the episode. Write a small, sanitized correction by hand only when an edit should be tried again. For example, a timing experiment could use this input.

```json
{
  "id": "haul_readability_trial",
  "source": "Timing experiment for longer labels",
  "changes": {
    "comparison": {
      "frames": 72,
      "direction": "Hold the label two frames longer and check it at phone size."
    }
  }
}
```

```sh
python3 "$editor" revise goodwill_haul_v1 "$PRIVATE/correction.json" > "$PRIVATE/candidate.json"
```

Review the candidate for privacy and intent. Put only the reviewed example in `templates/edit_examples/<id>.json` on a review branch. Compare `reference <id> --before` with `reference <id>`. For a different sequence or category, author a separate JSON file with its own source, applicability, ordered steps and evidence. Each step has a stable ID, duration, technique, instruction and evidence keys. Optional groups drop together. Repeated slots have independent evidence. Use the technique names from [#258](https://github.com/organicjason/thrifty-flippaz-site/issues/258). Tests run with `python3 -m unittest discover -s scripts/studio`.

Patina motion is estimated from the export. Its flash starts at 420 and clears at 425. Major Score uses authored cue offsets from the V4 sheet. [#248](https://github.com/organicjason/thrifty-flippaz-site/issues/248) measures visible pixels, which can appear a frame or two after an animation begins.

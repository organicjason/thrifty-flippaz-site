# Cutting a multi-find haul

> Part of [the Thrifty Flippaz Way](THRIFTY_FLIPPAZ_WAY.md), the one standard for everything we create. Where this file disagrees with it, the Way wins.


Use this treatment for one outing with two to six first-trip finds. Choose it by hand. Short hunts, single finds and weekly recaps keep their own formats. The [saved Goodwill edit](../templates/edit_examples/goodwill_haul_v1.json) supplies the timing. The [general edit tool](EDIT_EXAMPLES.md) handles other references.

## Prepare a private edit

The editor works outside Git. Use cropped product pictures and reviewed, ready-to-trim portrait clips. Keep screenshots, customer information, account details and unrelated people out of frame. Only pass a shot after visual review. A digest proves that the reviewed bytes stayed the same. It cannot establish what the picture shows.

Start with a private input pack or see the synthetic [fixture](../scripts/studio/test_haul.py) for field names. Use Python 3.11 or newer, FFmpeg with ffprobe and the Studio requirements. Run from the checkout.

```sh
python3 scripts/studio/haul.py "$PRIVATE/edit.json" > "$PRIVATE/timing.json"
python3 scripts/studio/haul.py "$PRIVATE/edit.json" --preview "$PRIVATE/new.mp4" > "$PRIVATE/rendered.json"
```

1. Set `format` to `goodwill_haul_v1`, `category` to `the_hunt` and `scope` to `single_outing`. Write the opening, delayed aside, setup, question, optional observation and both closing lines for this outing.
2. Enter distinct first-trip items in screen order. Give each a unit ID, photo basename, name, decision and evidence reference. Match the receipt to exactly those units. Enter actual cents and a source for the total. If using per-item costs, enter all of them so the sum can be checked.
3. Start with one or more 70-frame `detail` or `sold` cards. Use a visible detail if no verified comparison exists. Optionally add a 98-frame `joke` with a 28-frame pause, then a 90-frame `retail_sold` or `retail_question` card. The second line changes after 39 frames. A question makes no claim of a sale. Every price needs its basis, source, date and cents. For sold comparisons record shipping cents or null if unknown. The editor must check the record.
4. Enter `arrival`, `question`, `subtotal` and `close` under `shots`. Each needs evidence and a decision. Subtotal assembles its own grid. Other shots take a local basename. Use JPG or PNG for stills or 9:16 constant 24 fps MP4 trimmed to the exact duration shown in the plan.
5. Only add `return_trip` when a documented second visit yielded two additional items at the same unit price. Add `return`, `discovery`, `confirmation` and `second_cost` shots together. Mark both discovery cues relative to its true first frame. Discovery and label confirmation need video. The total includes both units. The optional `{extra}` marker in the final line inserts the second cost. Remove the trip, its shots and its callback together when absent.
6. For each approved file, set `approved_media[basename]` with its role (exact shot ID from the plan), SHA-256 and `private` set to false after checking the image. Replaced media needs a new review. Render to a fresh filename. Inspect phone readability and timing before using any cut.

## Acceptance

The full reference uses 980 frames at 24 fps. A two-card single visit uses 467 frames. The sheet stays in those reference frames; the export and any prepared clip are 30 fps (1225 and 584 frames). Check the exported frame count, each reveal and the total. The output is a silent 1080 × 1920 private review with no publishing step. A timed preview is insufficient evidence of automatic delivery.

Run `python3 -m unittest discover -s scripts/studio -p test_haul.py` to check receipt changes, missing evidence, timing, visual onsets and actual encoding.

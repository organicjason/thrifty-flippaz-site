# Edit library: effects -> techniques

_Generated from `templates/edit_library.json` (#258). Edit the JSON, then run `python3 scripts/studio/edit_library_md.py`._

The Studio director picks techniques by the effect a beat needs, from this map only. Frame counts are the 24 fps reference measurements; Studio delivers at 30 fps, so multiply by 1.25.

## Principles

- A cut is judged in this order: emotion, story, rhythm, eye-trace, 2D plane, 3D space. Sacrifice from the bottom up; never give up emotion or story for rhythm.
- Decide the hook before cutting: the first 0-2.5 s must give a reason to stay (curiosity, a number, a contradiction).
- The reference edits use a 1.25 s grid (30 frames); direct each new cut at the frame that serves the story and actual soundtrack. The grid is a reference, not a requirement.
- Background keeps moving while text sits still; each new fact enters separately.
- Every number on screen comes from Jay or a record; label estimates as estimates.
- Dry, understated captions; the cut or the picture lands the joke, not an explanation.

## Effects and what produces them

**Stop scroll**: Viewer stops in the first 0-2.5 s.

- Cold open on the item (built (Studio B))
- Two-line hook, gold line delayed (built (Studio B))
- Punch-in (instant zoom) (built (hunt reels))
- Smash cut (built (Studio B))
- Three-strip rack opener (not built yet)
- Word-by-word captions of Jay's voice (built (hunt reels))

**Open loop**: Viewer wants to know what happens next (curiosity, cliffhanger).

- Cold open on the item (built (Studio B))
- Slow push-in (built (Studio B))
- End on the open question (built (Studio B))
- J-cut (built (Studio B))

**Evidence**: Viewer believes the find is real (tags, labels, receipts).

- Cutaway / insert detail (built (Studio B))
- Detail callout with gold dash underline (built (Studio B))
- Continuous inspection progress line (not built yet)
- Price ladder with strikes (built (Studio B))
- Comparison bars that grow (built (Studio B))
- Cropped original message (built (Studio B))
- Location / date chip (built (Reel template))

**Payoff**: Satisfying resolution: the number, the sale, the reveal.

- Pull-back reveal (built (Studio B))
- Smash cut (built (Studio B))
- Price ladder with strikes (built (Studio B))
- Sold reveal with a hold (built (Studio B))
- Comparison bars that grow (built (Studio B))
- Sound hit on the reveal (not built yet)
- Published story flashback (built (Studio B))

**Deadpan comedy**: The joke lands through contrast or timing, unexplained.

- Two-line hook, gold line delayed (built (Studio B))
- Pull-back reveal (built (Studio B))
- Smash cut (built (Studio B))
- Match cut (built (Studio B))
- Jump cut (built (hunt reels))
- Price ladder with strikes (built (Studio B))
- Comparison bars that grow (built (Studio B))
- Redrawn message bubbles (retired) (not eligible)
- Cropped original message (built (Studio B))
- Corporate title vs reality (built (Studio B))
- Tilted sticker with pop (built (Studio B))
- Hold on the punchline (built (Studio B))
- Published story flashback (built (Studio B))

**Momentum**: Energy and pace; time feels like it moves fast.

- Punch-in (instant zoom) (built (hunt reels))
- Hard cut on the musical accent (built (Studio B))
- Jump cut (built (hunt reels))
- Continuous inspection progress line (not built yet)
- Three-strip rack opener (not built yet)
- Whip pan / motion-blur transition (built (Studio B))
- Speed ramp (built (Studio B))
- Montage (built (Studio B))
- Approved music timed to picture (built (Studio B))

**Calm ritual**: Slower, atmospheric, human (coffee, morning).

- L-cut (built (Studio B))
- Approved music timed to picture (built (Studio B))
- Consistent house color grade (built (Studio B))

**Time compression**: A day or a week shown in seconds.

- Match cut (built (Studio B))
- Jump cut (built (hunt reels))
- Whip pan / motion-blur transition (built (Studio B))
- Montage (built (Studio B))

**Place**: Where are we? (Goodwill, the office, the unit).

- Pull-back reveal (built (Studio B))
- Three-strip rack opener (not built yet)
- Redrawn message bubbles (retired) (not eligible)
- Cropped original message (built (Studio B))
- Corporate title vs reality (built (Studio B))
- Whip pan / motion-blur transition (built (Studio B))
- Montage (built (Studio B))
- Location / date chip (built (Reel template))

**Continuity**: Smooth, invisible editing that keeps the viewer in the story.

- Slow push-in (built (Studio B))
- Hard cut on the musical accent (built (Studio B))
- Match cut (built (Studio B))
- Cutaway / insert detail (built (Studio B))
- Continuous inspection progress line (not built yet)
- Redrawn message bubbles (retired) (not eligible)
- Cropped original message (built (Studio B))
- J-cut (built (Studio B))
- L-cut (built (Studio B))
- Approved music timed to picture (built (Studio B))
- Word-by-word captions of Jay's voice (built (hunt reels))
- Consistent house color grade (built (Studio B))
- Published story flashback (built (Studio B))

**Emphasis**: One line, number or detail is made unmissable.

- Two-line hook, gold line delayed (built (Studio B))
- Slow push-in (built (Studio B))
- Punch-in (instant zoom) (built (hunt reels))
- Detail callout with gold dash underline (built (Studio B))
- Sold reveal with a hold (built (Studio B))
- Speed ramp (built (Studio B))
- Sound hit on the reveal (not built yet)

**Ending**: The video closes on a beat that makes people rewatch, comment or follow.

- Tilted sticker with pop (built (Studio B))
- End on the open question (built (Studio B))
- L-cut (built (Studio B))
- Hold on the punchline (built (Studio B))

## Techniques

### Cold open on the item

*structure · built (Studio B) · effects: stop_scroll, open_loop*

- **What:** First frame is the find itself with a short hook line, before any setup.
- **Why it works:** No warm-up to scroll past; the object plus a question is the hook.
- **Rule:** Hook line visible by F12; item fills the frame; kicker PLACE / DATE.
- **Avoid:** When the setup is the joke (then open on the setup).
- **How we do it:** Studio plan: first shot piece "hook" on the item photo/clip, kicker PLACE / DATE.
- **Benchmark:** Major Score 0-2.5 s: 'This $29 coat / is a problem.'
- **Source:** docs/VIDEO_BENCHMARKS.md, Drive: Video Style References / 00-Claude-Video-Reference-Logic.txt

### Two-line hook, gold line delayed

*text · built (Studio B) · effects: stop_scroll, emphasis, deadpan_comedy*

- **What:** Line 1 (white) is there; line 2 (gold) rises in ~12 frames later.
- **Why it works:** The pause creates a setup/turn inside one shot; the eye reads the turn last.
- **Rule:** Line 2 at +11.25 frames, 62 px lift, ease-out quart.
- **Avoid:** Three or more lines; long line 1.
- **How we do it:** Studio B p_hook_b: lines[0] static, lines[1] at motion.HOOK_LINE2_F.
- **Benchmark:** Major Score hook F12
- **Source:** docs/VIDEO_BENCHMARKS.md, Drive: Video Style References / 00-Claude-Video-Reference-Logic.txt

### Slow push-in

*camera · built (Studio B) · effects: emphasis, continuity, open_loop*

- **What:** The photo scales up 4-7% across the shot around a focal point.
- **Why it works:** Draws attention inward and gives stills life without a cut.
- **Rule:** Hooks/details +4.2-7.1% over the shot; focal on the subject, never on the caption area.
- **Avoid:** Text over the focal point.
- **How we do it:** Studio B camera: motion.CAMERA per piece; plan sets "focal" [x, y] and "camera": "push".
- **Benchmark:** Patina inspection shots +4.1-4.7%
- **Source:** docs/VIDEO_BENCHMARKS.md, Drive: Video Style References / 00-Claude-Video-Reference-Logic.txt

### Pull-back reveal

*camera · built (Studio B) · effects: payoff, place, deadpan_comedy*

- **What:** Start tight, pull back to reveal the context.
- **Why it works:** The reveal of where we are is the punchline (glamorous label, humble reality).
- **Rule:** Fast version: ~14% over 25 frames after a cream flash; slow version 1.12 -> 1.03 over the shot.
- **Avoid:** When the context adds nothing.
- **How we do it:** Studio B camera: "camera": "pull" (gag_card uses the fast 25-frame pullback).
- **Benchmark:** Patina 'My photo studio.' F425-450
- **Source:** docs/VIDEO_BENCHMARKS.md, Drive: Video Style References / 00-Claude-Video-Reference-Logic.txt

### Punch-in (instant zoom)

*camera · built (hunt reels) · effects: emphasis, momentum, stop_scroll*

- **What:** A sudden ~10% scale jump on the same shot, often on a key word.
- **Why it works:** Acts as a cut without new footage; re-engages attention.
- **Rule:** ~10% jump with 3-frame motion blur, on a beat or a key word.
- **Avoid:** More than once per 5 s.
- **How we do it:** FFmpeg on the source clip: scale + crop step at the key frame, e.g. crop=iw/1.1:ih/1.1 from t, with tmix=frames=3 for 3-frame blur (hunt_reels fx.zoom_blur does this).
- **Source:** https://pixflow.net/blog/?p=93140

### Hard cut on the musical accent

*cut · built (Studio B) · effects: momentum, continuity*

- **What:** Straight cut timed to the musical accent or picture action.
- **Why it works:** Rhythm (Murch's third criterion): cuts that land on the pulse feel 'right'.
- **Rule:** Choose actual picture timing in frames; the compiler resolves requested safe cuts to measured attacks in the approved recording.
- **Avoid:** Cutting mid-word in a caption read.
- **How we do it:** Studio boundary sync_anchor attack resolves bounded timing shifts against actual approved music attack frames for nonspeech footage; graphic sync_anchor attack shifts existing emphasis entrance when safe. Null/grid retains old timing.
- **Benchmark:** Patina cuts every 2.5 s
- **Source:** https://nofilmschool.com/2016/11/6-rules-good-cutting-according-oscar-winning-editor-walter-murch, https://cloud.wikis.utexas.edu/wiki/spaces/rtf318/pages/80022510/Murch+s+Rule+of+Six

### Smash cut

*cut · built (Studio B) · effects: deadpan_comedy, stop_scroll, payoff*

- **What:** Abrupt cut from one tone to its opposite.
- **Why it works:** Maximizes contrast; the gap between the two shots is the joke or the shock.
- **Rule:** No transition, no fade; the contrasting shot holds long enough to read (>= 1.25 s).
- **Avoid:** Inside a calm ritual sequence.
- **How we do it:** Studio plan: two adjacent shots with opposite tone, no transition (default hard cut).
- **Benchmark:** 'Heading to the office.' -> coffee shop
- **Source:** https://vimeo.com/blog/post/guide-to-film-cuts, https://www.masterclass.com/articles/essential-film-cuts, https://fiveable.me/lists/types-of-cuts-in-film-editing

### Match cut

*cut · built (Studio B) · effects: continuity, time_compression, deadpan_comedy*

- **What:** Cut between two shots that share a shape, position or motion.
- **Why it works:** The eye carries across the cut, linking two times or places.
- **Rule:** Subject in the same screen position on both sides of the cut (eye-trace).
- **Avoid:** When framing can't match.
- **How we do it:** Choose visually aligned outgoing and incoming action, each with camera/focal if needed; picture=match_cut records the intentional hard join. Not a generated transition.
- **Source:** https://vimeo.com/blog/post/guide-to-film-cuts, https://www.masterclass.com/articles/essential-film-cuts, https://fiveable.me/lists/types-of-cuts-in-film-editing

### Jump cut

*cut · built (hunt reels) · effects: time_compression, momentum, deadpan_comedy*

- **What:** Cuts within the same framing to skip time.
- **Why it works:** Compresses time; in vlogs it reads as honest and fast.
- **Rule:** Same angle, 0.6-1.25 s pieces; remove pauses.
- **Avoid:** Product detail shots (looks like an error).
- **How we do it:** Studio plan: same "src", consecutive "at" values with gaps removed; 0.625-1.25 s shots.
- **Source:** https://vimeo.com/blog/post/guide-to-film-cuts, https://www.masterclass.com/articles/essential-film-cuts, https://fiveable.me/lists/types-of-cuts-in-film-editing

### Cutaway / insert detail

*cut · built (Studio B) · effects: evidence, continuity*

- **What:** Cut to a detail (tag, label, zipper) and back.
- **Why it works:** Shows proof without breaking the story.
- **Rule:** Hold a readable label the full 2.5 s (60 frames); caption away from the label.
- **Avoid:** Flashing details for 15 frames (Patina v1 failed this).
- **How we do it:** Studio piece "tag" or "callout" on the detail photo, dur 2.5 (60 frames).
- **Benchmark:** Patina tag shots 7.5-17.5 s
- **Source:** docs/VIDEO_BENCHMARKS.md, Drive: Video Style References / 00-Claude-Video-Reference-Logic.txt

### Detail callout with gold dash underline

*text · built (Studio B) · effects: evidence, emphasis*

- **What:** Short label ('YKK zippers') with a dashed gold underline.
- **Why it works:** Names what the viewer is looking at; turns a close-up into proof.
- **Rule:** Label <= 3 words; underline enters after the label.
- **Avoid:** Claims the tag doesn't show.
- **How we do it:** Studio piece "callout" (label + gold dash underline).
- **Benchmark:** Patina 'Leather Gold', 'YKK zippers'
- **Source:** docs/VIDEO_BENCHMARKS.md, Drive: Video Style References / 00-Claude-Video-Reference-Logic.txt

### Continuous inspection progress line

*text · not built yet · effects: evidence, continuity, momentum*

- **What:** One thin gold line fills across consecutive detail shots.
- **Why it works:** Ties separate cuts into one inspection; shows progress.
- **Rule:** clamp((f - start) / span) across the contiguous inspection group; resets on interruption.
- **Avoid:** Single detail shots.
- **How we do it:** To build: Studio B layer whose width = clamp((f - group_start) / group_frames) across consecutive "tag"/"callout" shots.
- **Benchmark:** Patina F180-420
- **Source:** docs/VIDEO_BENCHMARKS.md, Drive: Video Style References / 00-Claude-Video-Reference-Logic.txt

### Three-strip rack opener

*camera · not built yet · effects: place, stop_scroll, momentum*

- **What:** Three horizontal crops of one photo slide in, panning in opposite directions.
- **Why it works:** Turns one still into an energetic establishing shot.
- **Rule:** Strips enter at F0/12/24; alternate pan directions, ease to stop.
- **Avoid:** Busy photos with no clear subject.
- **How we do it:** To build: Studio B piece drawing three crops of one photo (motion.photo with different focal y), entering at F0/12/24, alternate pan direction.
- **Benchmark:** Patina 0-2.5 s
- **Source:** docs/VIDEO_BENCHMARKS.md, Drive: Video Style References / 00-Claude-Video-Reference-Logic.txt

### Price ladder with strikes

*graphic · built (Studio B) · effects: payoff, deadpan_comedy, evidence*

- **What:** Asks stack row by row; superseded asks get struck; the sale row turns gold.
- **Why it works:** Tells a negotiation in 5 s; the jokes ride each step.
- **Rule:** Rows every 30 frames, joke +2.85, strike at next row +1 growing ~7 frames; only superseded asks struck.
- **Avoid:** Inventing steps; counteroffers shown as sales.
- **How we do it:** Studio B p_ladder_b (V4 timing, validated 14/14 against the master).
- **Benchmark:** Major Score 5-10 s (14/14 cues matched)
- **Source:** docs/VIDEO_BENCHMARKS.md, Drive: Video Style References / 00-Claude-Video-Reference-Logic.txt

### Sold reveal with a hold

*text · built (Studio B) · effects: payoff, emphasis*

- **What:** Setup line, then the big gold number rises ~6 frames later and holds.
- **Why it works:** The beat between setup and number is the payoff.
- **Rule:** Payoff line +5.25 frames, 108-124 px gold; hold >= 1.25 s.
- **Avoid:** Unverified sale amounts.
- **How we do it:** Studio B p_reveal_b: payoff line at motion.REVEAL_LINE2_F; give the shot >= 2.5 s.
- **Benchmark:** Major Score F246
- **Source:** docs/VIDEO_BENCHMARKS.md, Drive: Video Style References / 00-Claude-Video-Reference-Logic.txt

### Comparison bars that grow

*graphic · built (Studio B) · effects: payoff, evidence, deadpan_comedy*

- **What:** Two totals with bars drawn to scale, the second arriving later.
- **Why it works:** Makes a comparison instant and physical (month of spending vs one sale).
- **Rule:** Row 2 at +30 frames; bars ease over ~21-24 frames; label gross vs net honestly.
- **Avoid:** Comparisons where one number is unverified.
- **How we do it:** Studio B p_stat_b: rows every 30 frames, bars wipe-grow.
- **Benchmark:** Major Score 12.5-16.25 s
- **Source:** docs/VIDEO_BENCHMARKS.md, Drive: Video Style References / 00-Claude-Video-Reference-Logic.txt

### Redrawn message bubbles (retired)

*graphic · built (Studio B) · effects: place, continuity, deadpan_comedy*

**Not eligible:** Jay 2026-12-14: no reconstructed chat, even when the words are real. Use message_crop, or skip the beat.

- **What:** Real message text in bubbles, incoming then reply.
- **Why it works:** Moves the story forward in time without new footage.
- **Rule:** Reply lands ~20 frames after the first; buyer names, faces and Venmo never shown.
- **Avoid:** Any private detail; invented messages.
- **How we do it:** Legacy Studio piece "chat" (p_chat) redraws bubbles. Never selected; kept only so old plans are recognised and rejected.
- **Benchmark:** Patina F490/511
- **Source:** docs/VIDEO_BENCHMARKS.md, Drive: Video Style References / 00-Claude-Video-Reference-Logic.txt

### Cropped original message

*footage · built (Studio B) · effects: evidence, place, continuity, deadpan_comedy*

- **What:** A crop of the original message screen recording or screenshot, framed on the message text.
- **Why it works:** Moves the story forward in time with real evidence instead of a reconstruction.
- **Rule:** Select a reviewed screen slot after the branded opener. Crop to the relevant real bubbles, typing or figures; exclude irrelevant or genuinely sensitive pixels. Choose the moment from the original, not invented timing.
- **Avoid:** Redrawn or retyped bubbles; blur boxes inside the frame; invented messages.
- **How we do it:** Studio plan piece footage plus normalized screen_crop {x,y,w,h} on the reviewed screen; renderer uses the real original-region pixels.
- **Benchmark:** Patina F490/511 (beat timing only)
- **Source:** AGENTS.md, Jay, 2026-12-14 chat (series voice, glossary, running jokes)

### Corporate title vs reality

*structure · built (Studio B) · effects: deadpan_comedy, place*

- **What:** A professional title ('Sales office') then the humble reality (coffee shop).
- **Why it works:** Contrast humor that reinforces the shoestring story.
- **Rule:** Title first, reality revealed by a cut or a second line; one per episode.
- **Avoid:** Overuse (more than one per video).
- **How we do it:** Studio plan: "gag_card" (caption = title, lines = reality) or a hook followed by a smash cut.
- **Benchmark:** Patina 'My photo studio. / Goodwill parking lot.'
- **Source:** AGENTS.md, Jay, 2026-12-14 chat (series voice, glossary, running jokes)

### Tilted sticker with pop

*graphic · built (Studio B) · effects: ending, deadpan_comedy*

- **What:** A tilted gold tag pops in with overshoot after the punchline.
- **Why it works:** A second, smaller joke that rewards watching to the end.
- **Rule:** Tag at +45 frames, pop overshoot settles in ~6 frames, holds to the end.
- **Avoid:** A call-to-action as the sticker text.
- **How we do it:** Studio B p_sticker_b: tag at motion.STICKER_TAG_F with motion.pop().
- **Benchmark:** Major Score F436
- **Source:** docs/VIDEO_BENCHMARKS.md, Drive: Video Style References / 00-Claude-Video-Reference-Logic.txt

### End on the open question

*structure · built (Studio B) · effects: open_loop, ending*

- **What:** The episode ends on a real undecided decision ('Sell it or keep it?').
- **Why it works:** Comments and return viewing; the next episode pays it off.
- **Rule:** Only when a real decision is pending; otherwise end on the punchline.
- **Avoid:** Fake dilemmas.
- **How we do it:** Studio plan: last shot "sticker" whose tag is the real question.
- **Source:** AGENTS.md, Jay, 2026-12-14 chat (series voice, glossary, running jokes)

### Whip pan / motion-blur transition

*transition · built (Studio B) · effects: momentum, time_compression, place*

- **What:** Fast blurred move bridges two shots.
- **Why it works:** Energy; signals a jump in place or time.
- **Rule:** Six-frame bridge on selected nonscreen, nonspeech action; optionally anchor to measured music attack.
- **Avoid:** Calm ritual and evidence shots.
- **How we do it:** Studio boundary picture whip_pan, flash_cut, zoom_punch or cross_dissolve; renderer composites existing outgoing tail and incoming head without extending source windows or changing total duration.
- **Source:** https://pixflow.net/blog/?p=93140

### Speed ramp

*camera · built (Studio B) · effects: momentum, emphasis*

- **What:** Footage speeds up then eases into real time at the key moment.
- **Why it works:** Compresses the boring part, lands on the moment.
- **Rule:** Use only on meaningful nonspeech video, with cut sound; preserve selected source bounds.
- **Avoid:** Faces and speech.
- **How we do it:** Studio shot speed_ramp snap_in, hero_slowmo or ramp_out maps source frames through a monotonic curve and blends adjacent decoded frames; sound muted to avoid distorted speech.
- **Source:** https://pixflow.net/blog/?p=93140

### Montage

*structure · built (Studio B) · effects: time_compression, momentum, place*

- **What:** Series of short shots that summarize a process (a week of sourcing).
- **Why it works:** Many events in seconds; rhythm carries it.
- **Rule:** 3–40 selected photo/video footage slots in a single beat; accelerate from 1.2 to 0.18 seconds, never montage screen or speech evidence.
- **Avoid:** Mixing montage with evidence beats.
- **How we do it:** Studio montage_slots and montage_curve compile an ordered selected block into exact 24 fps cuts; trim each video around its indexed moment, optionally align within bounded measured attacks.
- **Source:** https://vimeo.com/blog/post/guide-to-film-cuts, https://www.masterclass.com/articles/essential-film-cuts, https://fiveable.me/lists/types-of-cuts-in-film-editing

### J-cut

*sound · built (Studio B) · effects: continuity, open_loop*

- **What:** Next scene's audio starts before its picture.
- **Why it works:** Builds anticipation for the incoming shot.
- **Rule:** Audio leads by 6-12 frames.
- **Avoid:** Silent exports (no effect).
- **How we do it:** Studio boundary sound=lead, frames=6–12 where an approved incoming audio handle exists; compose_owner_audio blends the real incoming source.
- **Source:** https://vimeo.com/blog/post/j-cuts-l-cuts

### L-cut

*sound · built (Studio B) · effects: continuity, calm_ritual, ending*

- **What:** Previous scene's audio carries over the new picture.
- **Why it works:** Holds the emotional beat while moving on; good for endings.
- **Rule:** Audio trails by 12-24 frames.
- **Avoid:** Silent exports.
- **How we do it:** Studio boundary sound=tail, frames=12–24 where an approved outgoing audio handle exists; compose_owner_audio blends the real outgoing source.
- **Source:** https://vimeo.com/blog/post/j-cuts-l-cuts

### Sound hit on the reveal

*sound · not built yet · effects: payoff, emphasis*

- **What:** A short sound (cha-ching) on the exact frame of the reveal.
- **Why it works:** Audio + visual together double the impact.
- **Rule:** On the reveal frame; one per video.
- **Avoid:** Stacking effects.
- **How we do it:** FFmpeg audio: adelay=<reveal_ms>|<reveal_ms> on a short licensed/CC0 sound, amix=normalize=0 with the music bed.
- **Benchmark:** Jay's spec: cha-ching on the find
- **Source:** https://pixflow.net/blog/?p=93140

### Approved music timed to picture

*sound · built (Studio B) · effects: momentum, continuity, calm_ritual*

- **What:** Approved instrumental with measured attacks used to shape picture and emphasis.
- **Why it works:** The cut and emphasis landing on actual pulses create continuity and momentum.
- **Rule:** Use the exact approved recording and measured attack cues before cutting; 96 BPM is the reference grid, not an assumed tempo of every track.
- **Avoid:** Tracks that fight the cuts.
- **How we do it:** Studio stages approved MP3 before edit; measured audio attack frames guide cut/graphic choice and selectable music start; render.compose_owner_audio reuses that track and offset.
- **Benchmark:** Major Score fox.wav 96 BPM
- **Source:** docs/VIDEO_BENCHMARKS.md, Drive: Video Style References / 00-Claude-Video-Reference-Logic.txt

### Word-by-word captions of Jay's voice

*text · built (hunt reels) · effects: stop_scroll, continuity*

- **What:** Jay's spoken words, 1-3 at a time, current word gold.
- **Why it works:** Most feeds play muted; captions carry the voice.
- **Rule:** Only words the transcript heard; max 3 per group.
- **Avoid:** Paraphrasing what he said.
- **How we do it:** hunt_reels fx.caption_layer from the faster-whisper transcript.
- **Source:** https://pixflow.net/blog/?p=93140

### Hold on the punchline

*pacing · built (Studio B) · effects: deadpan_comedy, ending*

- **What:** The joke frame holds still, longer than feels necessary.
- **Why it works:** Deadpan needs silence; the hold is the timing.
- **Rule:** >= 1.5 s with no new element except the sticker.
- **Avoid:** Cutting away early.
- **How we do it:** Studio plan: final "sticker" shot dur 3.75 s, nothing else enters except the tag.
- **Benchmark:** Major Score final 3.75 s
- **Source:** AGENTS.md, Jay, 2026-12-14 chat (series voice, glossary, running jokes)

### Location / date chip

*text · built (Reel template) · effects: place, evidence*

- **What:** Green pill with mono PLACE / DATE.
- **Why it works:** Grounds the story in a real place and day.
- **Rule:** Kicker format PLACE / DATE or SOURCE / PRICE.
- **Avoid:** Exact addresses of private people.
- **How we do it:** Reel template chip / Studio kicker "PLACE / DATE".
- **Benchmark:** Patina 'SANTA CRUZ, CA / AUG 01'
- **Source:** docs/VIDEO_BENCHMARKS.md, Drive: Video Style References / 00-Claude-Video-Reference-Logic.txt

### Consistent house color grade

*color · built (Studio B) · effects: continuity, calm_ritual*

- **What:** One consistent profile grade across photographic layers.
- **Why it works:** Mixed phone footage reads as one production; consistency is most of 'polish'.
- **Rule:** Use the selected Story_Cut or Proof_Cut profile contrast and color. No added grain, no grade on screen evidence or graphics.
- **Avoid:** Stacking filters or Instagram filters on top.
- **How we do it:** Studio B applies the chosen profile contrast/red/blue to the source picture before the measured graphics; legacy video cleanup has its own LUT.
- **Source:** AGENTS.md, Jay, 2026-12-14 chat (series voice, glossary, running jokes)

### Published story flashback

*structure · built (Studio B) · effects: continuity, deadpan_comedy, payoff*

- **What:** Show a brief inset from an actually published past episode.
- **Why it works:** Connect the current episode to the ongoing journey or recurring joke.
- **Rule:** Only a hash-matched confirmed publication. One 1.5s silent inset over a suitable current footage shot.
- **Avoid:** Unpublished drafts, unconfirmed transactions, invented prices or unrelated callbacks.
- **How we do it:** Director structured callback story_id from confirmed candidates plus reason; callback_flashback on one eligible shot. Existing renderer uses verified archive MP4; missing original omits the inset.
- **Source:** AGENTS.md, Jay, 2026-12-14 chat (series voice, glossary, running jokes)

## Episode recipes

- **Morning grind:** Consistent house color grade → Smash cut → Corporate title vs reality → Two-line hook, gold line delayed → Cropped original message → Comparison bars that grow → End on the open question → Tilted sticker with pop
- **Sourcing run:** Consistent house color grade → Three-strip rack opener → Cold open on the item → Speed ramp → Cutaway / insert detail → Detail callout with gold dash underline → Comparison bars that grow → Hold on the punchline → Tilted sticker with pop
- **Product doc:** Consistent house color grade → Cold open on the item → Slow push-in → Cutaway / insert detail → Continuous inspection progress line → Pull-back reveal → Sold reveal with a hold → Hold on the punchline
- **Sale reveal:** Consistent house color grade → Cold open on the item → Price ladder with strikes → Sold reveal with a hold → Comparison bars that grow → Tilted sticker with pop
- **Weekly haul:** Consistent house color grade → Montage → Corporate title vs reality → Cutaway / insert detail → Comparison bars that grow → Hold on the punchline → Tilted sticker with pop

## Build queue (not built, most-used first)

1. Continuous inspection progress line (used by 1 recipe)
2. Three-strip rack opener (used by 1 recipe)
3. Sound hit on the reveal (used by 0 recipes)

# Semantic handoff audit — December 24, 2026

Source-only, read-only baseline: production `560192c9d57caaf8e8cf02ef5a3ca9ab43129f97`, Studio #378 `e68ae313eead6567de4e5834bdc2d60d6b55320a`, voice #374 `4b440a950f93d1b09cbf85dcc37e9638e0c5d99a`. These are distinct branches, not a deployed combined system. This audit follows the existing code and its actual entry points; it does not claim that private laptop/Zed tools, external models, or the live hosted footage path were executed. No footage, paid model call or public publishing in this pass.

## Rule of translation

Preserve the original observation, its scope, evidence strength, and the intended action/effect. Translate at the receiving module only when that module has a compatible capability. A broader capability grouping is not an equivalent factual claim. Unknown/unsupported belongs in an explicit decision; don't silently substitute a generic effect, convert a visual lead into verified evidence, or label technical execution as editorial success.

## First corrections in the existing draft

- **A07:** Implemented in this draft: exact use/subject retained; inspection and place capability groups, including interior. Tests cover search and wrong OCR kind.
- **C10:** Implemented: static in Director schema/validation and compiler preserves explicit static; no fallback push.
- **C11b:** Partially corrected: generic reveal/ending no longer implies named sale/punchline/cliffhanger; compiler records piece, purpose, camera and unverified viewer effect. Explicit creative requests still need evidence and editorial review.
- **D01:** Implemented for existing two automatic recipes: exact beat effect and purpose carried; incompatible/unknown intent explicitly rejected; detector boxes only support emphasis, not evidence.
- **D03:** Partially corrected: fallback audio activity veto when speech context is unavailable. Existing orientation/geometry/speech guardrails retained.
- **E01:** Implemented: canonical series-to-category from Story Bible, contradictory metadata holds, legacy fallback retained only without series.
- **F02:** Implemented: compact private creative receipt carries native nodes, recipe, intended effect, exact use and reported execution separately from editorial validation.

Local source-only tests: 29 passing (context VFX, audio plan, compiler, receipt and slot replay tests). No rendered footage. Version-2 context resolver requires version-2 decisions; an older plan is not silently reinterpreted. Branch reconciliation with #374 remains necessary before deployment.

## Baseline: 54 handoffs

The findings below describe the baseline before the corrections above. Protected distinctions are not defects to remove. Proposed corrections beyond the first pass are not implemented, and some require owner intent, privacy review, measurement capability or branch reconciliation.

### A01 — Chapter shortcut → chapter assignment

**Confirmed loss.** A note becomes a 500-character slice, unique lowercase alphabetic words; numbers, currency, filler, repetition and original grammar are removed. `read_notes` stores only `t/kind/id/words`. `assign` emits chapter, since, item and suggestion—not the original note or its words. That makes the shortcut a grouping hint, not an owner-story or purchase-fact handoff.

**Resolution:** Preserve the original note and typed facts separately; do not use word equality as proof of purchase or exact identity.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [scripts/video_chapters.py:46–115](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/video_chapters.py#L46-L115)

### A02 — Phone selection → event history → Studio

**Deliberate restriction + risk.** The owner can select media and provide a note; `confirm` canonicalizes selection into camera-roll order regardless of tap order. The event records grouping, all media roles `context`, and the raw note as a summary. This is correct for chronological capture selection; it does not express selected clip order or a per-shot treatment. The note is not a transaction receipt.

**Resolution:** Keep grouping, original note, chronology, chosen editorial order, and any owner-defined shot directions distinct.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [scripts/story_history/mobile_bundles.py:97–147](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/story_history/mobile_bundles.py#L97-L147)

### A03 — History event → Studio request

**Confirmed vocabulary collapse.** `notes` concatenates event date, summary and paid fields; it flattens line breaks. The intended series/plot/content_type is in a comment header only; `motion: b`, `notes: ...`, and IDs are the executable payload. The Director may re-infer a series from prose instead of receiving the chosen intent as a typed instruction.

**Resolution:** Separate factual story evidence from owner-mandated series, explicit creative direction and batch context; test comment-vs-executable fields.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [scripts/story_history/studio_request.py:34–105](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/story_history/studio_request.py#L34-L105)

### A04 — Phone uploads → creative library / Zed

**Plausible scope limitation.** The draft phone upload persists note, file IDs and hashes and creates a packet of context and references; Zed handoff verifies local original bytes. This is a stronger source path but does not itself prove that a Studio Director or all renderers consume the packet. It exists only on #374.

**Resolution:** Trace packet consumers; retain original note as the authoritative instruction, not an automatically approved plot or price.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [scripts/story_history/phone_upload.py:50–103](https://github.com/organicjason/thrifty-flippaz-site/blob/4b440a950f93d1b09cbf85dcc37e9638e0c5d99a/scripts/story_history/phone_upload.py#L50-L103); [scripts/story_history/creative_library.py:144–152](https://github.com/organicjason/thrifty-flippaz-site/blob/4b440a950f93d1b09cbf85dcc37e9638e0c5d99a/scripts/story_history/creative_library.py#L144-L152)

### A05 — Capture time / GPS → place and outing

**Protected distinction.** Timeline stores capture date/basis and private location tokens. Scoped projection exposes capture day/chronology and token availability, not raw GPS cells. A proximity token is not a place name; timestamp and exact camera order are different, ties/conflicts are explicitly uncertain.

**Resolution:** Preserve clock basis, location confidence, named place and source hash; no guessed geography.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [scripts/story_history/mobile_bundles.py:40–94](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/story_history/mobile_bundles.py#L40-L94); [scripts/story_history/mobile_bundles.py:166–204](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/story_history/mobile_bundles.py#L166-L204)

### A06 — Vision label prompt → source taxonomy

**Confirmed narrow scope.** One subject, high/low confidence, description under 120 chars, at most six objects; model prompted not to include text/names/numbers in description. Only a small set of subjects can have timed action windows; other subjects must return []. Multiple adjacent actions and nuanced intent collapse to the main subject.

**Resolution:** Maintain subject, observed action/interaction, condition, readable text, time window and evidence confidence separately; no requirement that uncertainty become a guessed label.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [scripts/video_rules.py:99–113](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/video_rules.py#L99-L113); [scripts/video_rules.py:120–206](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/video_rules.py#L120-L206)

### A07 — Vision subject → whole-clip use → timed use → VFX

**Confirmed mapping mismatch.** `entry` maps to clip use `arrival` and timed use `interior`; VFX checks `source_use` first and accepts `entry/arrival` but not `interior`. A valid entry window is ineligible before geometry is checked. `tag` and `object` appear as accepted VFX role names even though normal source-use mapping is `identification` and `inspection`. These aliases mix subject and use namespaces.

**Resolution:** Resolve by typed canonical concept and scope. Run all allowed role/window values through every consumer, rather than renaming casually.

**State:** Implemented in this draft: exact use/subject retained; inspection and place capability groups, including interior. Tests cover search and wrong OCR kind.

**Code:** [scripts/video_labels.py:9–28](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/video_labels.py#L9-L28); [scripts/studio/context_vfx.py:13–14](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/context_vfx.py#L13-L14); [scripts/studio/context_vfx.py:121–135](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/context_vfx.py#L121-L135)

### A08 — Clip subject → general editorial use

**Confirmed collapse.** Road/carry → transition; storefront/approach/entry → arrival; rack/fresh_rack → browsing; inspection/object → inspection; packing/handoff → fulfillment. These are legitimate many-to-one categories for browsing an archive, but not equivalent activities. Using the umbrella category as a precise action loses which physical action occurred.

**Resolution:** Keep subject and exact window action alongside broad use; do not pass broad use as a substitute for an action.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [scripts/video_labels.py:9–28](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/video_labels.py#L9-L28)

### A09 — Current privacy standard → auto classification / legacy prompts

**Confirmed divergence.** Owner rule allows intentionally uploaded people, names, relevant screens and scoped crops; old scene-graph prompt says private for bystanders/identifying information/doubt; current `ScriptProviders.decide` ignores that old prompt and uses its own labeler; `checked_label` holds screen with privacy status even though it says screens await editor placement. Screen hold is not equivalent to genuinely sensitive material.

**Resolution:** Use distinct status for not reviewed, sensitive seconds, safe display, original screen context, and explicit approval. Do not relabel the entire original as private by editorial category.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [docs/THRIFTY_FLIPPAZ_WAY.md](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/docs/THRIFTY_FLIPPAZ_WAY.md); [scripts/compile_scene_graph.py:16–37](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/compile_scene_graph.py#L16-L37); [scripts/video_rules.py:120–127](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/video_rules.py#L120-L127); [scripts/video_rules.py:259–275](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/video_rules.py#L259-L275)

### A10 — Model/provider → deterministic classifier

**Confirmed translation.** `compile_scene_graph.py` describes DeepSeek and sends a textual classify/compile prompt, but active `ScriptProviders.decide` consumes purpose and structured data and does not use the prompt argument; classification calls reviewed label or bounded OpenAI label. Wording changes to the legacy prompt may do nothing on the active path. The generic DeepSeek worker is retired. `resolve_batch.py` not located in audited production/#374/#378 trees; no claim about Zed/private tools.

**Resolution:** Identify the actually invoked provider/entry point for each stage; do not interpret a prompt file or model name as proof of a live consumer.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [scripts/compile_scene_graph.py:1–26](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/compile_scene_graph.py#L1-L26); [scripts/video_rules.py:259–275](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/video_rules.py#L259-L275); [.github/workflows/deepseek-agent.yml:1–14](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/.github/workflows/deepseek-agent.yml#L1-L14)

### A11 — Label → route / story roles

**Confirmed limited vocabulary.** `route` maps reviewed sale-specific subjects to What_Sold roles, explicit sequence to permitted Bible beat IDs, or Hunt windows to hunt_opening/hunt_moment; otherwise fallback Unsorted_B_Roll. A precise object observation can therefore be B-roll and not inherently ready to tell a story. Hunt ranges exclude `inspection`/`denim_patch`, but 24fps story_ranges includes them when already routed/eligible.

**Resolution:** Keep observation, suggested series and verified narrative role separate. Verify when a detail-only asset is a source/insert versus a complete episode.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [scripts/video_labels.py:19–59](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/video_labels.py#L19-L59); [scripts/video_labels.py:214–247](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/video_labels.py#L214-L247); [scripts/video_story.py:126–136](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/video_story.py#L126-L136)

### A12 — Visual content → day-memory / archive reuse

**Confirmed derivation constraint.** Day-memory uses per-source labels and an evergreen map. `arrival` fallback maps only to `approach`, not `location_only` or `interior`; `browsing` maps `search`, not `rollout`. These may be intentional selection preferences but narrow the meaning of broader requested uses and can hide suitable archive material. Evergreen is illustrative, never transaction evidence.

**Resolution:** Keep eligibility and ranking reasons visible; resolve all admissible use variants, without allowing archive footage to prove today's purchase.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [scripts/video_memory.py:149–165](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/video_memory.py#L149-L165); [scripts/video_memory.py:191–209](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/video_memory.py#L191-L209)

### A13 — Matches → item/transaction context

**Protected distinction + loss risk.** Visual matching and candidate_unit are defined as leads, not verified units. Moment matrix adds event/story tags from source associations even if the exact interval has no item proof; only unsliced sources can receive event-associated product/research unit automatically. Consumers must not treat matching story/event as proof of item identity.

**Resolution:** Preserve unit vs candidate vs story vs event vs exact source window; require unit-linked records for transaction facts.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [scripts/video_memory.py:174–190](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/video_memory.py#L174-L190); [scripts/video_moments.py:131–200](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/video_moments.py#L131-L200)

### A14 — Moment index → scope/retention

**Confirmed ambiguous label.** `use` can be a physical action, `visual_lead`, or `speech_cue`; `scope` becomes `context_only`, `illustration` or `review`. 'review' means retained/eligible for consideration, not owner-approved display/publish. `retain` is not clearance. Correct separation exists but all consumers must honor namespaces.

**Resolution:** Do not allow `review` to be treated as approved; separate moment type, evidentiary scope, retention and publication rights.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [scripts/video_moments.py:139–216](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/video_moments.py#L139-L216)

### A15 — Owner preview review → indexed report / source policy

**Confirmed rewrite with provenance.** `checked_review` accepts only buyer_message, account_check, inspection. `project_report` clips indexed moments to review window, rewrites `use` to reviewed use but preserves `indexed_use`. `direct.survey` replaces non-screen reviewed subject with `object` and substitutes review description; the richer original subject can survive separately in indexed context. Authorization vocabulary is used as action vocabulary.

**Resolution:** Keep review permissions and observed activity as parallel fields, rather than allowing one to replace the other.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [scripts/story_history/mobile_bundles.py:150–164](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/story_history/mobile_bundles.py#L150-L164); [scripts/story_history/mobile_bundles.py:248–265](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/story_history/mobile_bundles.py#L248-L265); [scripts/studio/direct.py:215–228](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/direct.py#L215-L228)

### A16 — Day-memory → stage / Director

**Confirmed selective projection.** New #378 projection preserves exact immutable memory key, timeline hash, moment IDs, tags, visual leads and scoped sales. Context-only notes and private raw content intentionally withheld. Sales projected only from exact `unit` tags. Owner report strips the duplicated indexed_context field because the separately staged context supplies it.

**Resolution:** Good handoff; do not equate a complete receipt reference with the model seeing every raw value, or with every decoder using it. Verify actual hosted roundtrip later.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [scripts/story_history/mobile_bundles.py:166–225](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/story_history/mobile_bundles.py#L166-L225); [scripts/studio/direct.py:1485–1512](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/direct.py#L1485-L1512); [docs/STUDIO_CONTEXT_HANDOFF.md:5–40](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/docs/STUDIO_CONTEXT_HANDOFF.md#L5-L40)

### A17 — Source context → slot ranking

**Confirmed semantic gap.** #374 context selector uses timed `subject`, exact OCR entity and `observation_interval_ms` to rank action windows. The #378 normal moment projection uses `use` + tags and native OCR fields separate from #374's `technical_analysis.verified_ocr_hints`; selector is absent from #378 compiler. The subject/use/geometry references are not guaranteed interoperable by a merge.

**Resolution:** Audit exact consumer field names and invoke a source-only contract replay before treating this as integrated.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [scripts/studio/edit_compiler.py:76–145](https://github.com/organicjason/thrifty-flippaz-site/blob/4b440a950f93d1b09cbf85dcc37e9638e0c5d99a/scripts/studio/edit_compiler.py#L76-L145); [scripts/studio/direct.py:645–675](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/direct.py#L645-L675); [scripts/story_history/mobile_bundles.py:209–216](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/story_history/mobile_bundles.py#L209-L216)

### B01 — Auto-editor → analyzer → audio consumers

**Confirmed mislabeled measurement.** `talk` is thresholded audio activity (`audio:0.04`), not recognized speech; `dead` is absence of detected audio/motion (not lack of editorial value). New Director summary labels it audio_activity correctly. Old tool doc still calls talk 'where someone is speaking'. Unknown speech/context must not become silence.

**Resolution:** Name measured audio activity consistently; separately mark speech, speaker and silence of uncertain origin.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [scripts/video_tools/analyze.py:7–17](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/video_tools/analyze.py#L7-L17); [scripts/video_tools/analyze.py:304–315](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/video_tools/analyze.py#L304-L315); [scripts/studio/source_analysis.py:608–625](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/source_analysis.py#L608-L625)

### B02 — SceneDetect/FFmpeg/OpenCV → slot selection

**Protected distinction + risk.** Scene boundaries are visual change thresholds, not a semantic story beat. Laplacian sharpness estimates detail, not best story moment; new slots include timed actions and speech, then prioritize overlap and clarity. Top samples in the model packet are summaries, not all original frames.

**Resolution:** Respect legal windows, intentional blur and motion; return why a clip was selected instead of substituting sharpness for meaning.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [scripts/video_tools/analyze.py:33–40](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/video_tools/analyze.py#L33-L40); [scripts/video_tools/analyze.py:83–114](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/video_tools/analyze.py#L83-L114); [scripts/studio/direct.py:240–256](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/direct.py#L240-L256); [scripts/studio/direct.py:697–752](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/direct.py#L697-L752)

### B03 — OCR → entity lexicon → Director

**Deliberate evidence narrowing.** Tesseract words are raw measurements; canonical store/brand candidates come from a fixed lexicon. Repeated native OCR observations yield verified_text with timestamp/geometry. Non-lexicon text, unseen maker/model, arbitrary words and confidence disagreements do not become named entities in the prompt. OCR text presence does not prove item identity, origin, sale or surface material.

**Resolution:** Keep raw OCR in private source receipt and explicit verified/candidate distinction; don't rename 'not in lexicon' as 'not present'.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [scripts/video_tools/entity_ocr.py:9–26](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/video_tools/entity_ocr.py#L9-L26); [scripts/video_tools/entity_ocr.py:63–113](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/video_tools/entity_ocr.py#L63-L113); [scripts/studio/source_analysis.py:608–625](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/source_analysis.py#L608-L625)

### B04 — YOLO → stable candidate geometry → motion

**Confirmed semantic gap.** Detector label and box are candidates. `shot_context` can pick focal from one high-confidence stable class; `context_vfx` can pick one stable non-person geometry candidate (no scene target link). A rack/object category does not prove what Jason is examining; a stable wrong item may satisfy geometry. No automatic text claim is produced.

**Resolution:** Require target relation to the actual intended beat/subject, and distinguish candidate-only attention from confirmed identification.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [scripts/studio/source_analysis.py:581–603](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/source_analysis.py#L581-L603); [scripts/studio/context_vfx.py:93–118](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/context_vfx.py#L93-L118)

### B05 — Whisper → private speech context

**Confirmed language discard.** Unattributed speech uses `safe_text` which rejects monetary language, some address-like terms and long numbers. Those segments are dropped, not passed through as untrusted speech with reasons. Preserves privacy/factual safety yet loses legitimate story context such as 'I paid ten dollars' or location/language; explicit owner receipts still required for publishable factual claims.

**Resolution:** Retain restricted context only where authorized, with explicit provenance and eligibility; never infer absence of speech from filtered context.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [scripts/video_story.py:335–353](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/video_story.py#L335-L353); [scripts/compile_scene_graph.py:40–46](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/compile_scene_graph.py#L40-L46)

### B06 — Speech recognition → context captions → renderer

**Protected distinction + difference.** Transcription segment `speaker=unverified` is distinct from exact owner-approved speech. `transcribe_staged` preserves separate cached caption/context receipts and fails owner run when requested recognition fails. Studio sees verified cues and unattributed context separately; legacy Hunt captions can use analyzer transcript words directly. That legacy route is not the same authorization contract.

**Resolution:** Keep word timings, speaker certainty, exact original segment and allowed-use scope; do not interpret 'transcribed' as Jay's approved publishable quote.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [scripts/video_story.py:356–434](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/video_story.py#L356-L434); [scripts/studio/direct.py:266–276](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/direct.py#L266-L276); [scripts/hunt_reels/render.py:131–159](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/hunt_reels/render.py#L131-L159)

### B07 — Technical/semantic source → spatial/relational context

**Confirmed measurement gap.** FFprobe, SceneDetect, OCR, YOLO, motion/audio/sharpness and matching do not produce a qualified pose, hand-to-object relation, action-state transition, real environmental layout, material or plane classification. Absence of producer means downstream `surface`, 'interaction', intentional gesture and scene causality cannot be inferred from receipt existence.

**Resolution:** Mark missing producer as unmeasured; distinguish source-wide environmental understanding from dense, selected-shot spatial analysis.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [docs/STUDIO_CONTEXT_HANDOFF.md:7–25](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/docs/STUDIO_CONTEXT_HANDOFF.md#L7-L25)

### C01 — Production rulebook/voice → active creative brief

**Confirmed branch conflict.** Production and #378 share the same old `story_bible`, `running_jokes` and `creative_brief` blobs. #374 contains changed versions + `jays_voice.json`, while #378 does not. #374 lacks #378 context resolver/catalog. No branch audited combines all of this. This is a hard version split, not just wording style.

**Resolution:** Audit the combined contract on a reviewed integration revision before comparing rendered quality; do not assume PRs are deployed.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [config/jays_voice.json](https://github.com/organicjason/thrifty-flippaz-site/blob/4b440a950f93d1b09cbf85dcc37e9638e0c5d99a/config/jays_voice.json); [scripts/studio/creative_brief.py:44–101](https://github.com/organicjason/thrifty-flippaz-site/blob/4b440a950f93d1b09cbf85dcc37e9638e0c5d99a/scripts/studio/creative_brief.py#L44-L101); [scripts/studio/creative_brief.py:44–64](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/creative_brief.py#L44-L64)

### C02 — Shared house standards → ordinary vs owner Director

**Confirmed prompt-path gap.** Owner branch calls two decisions with shared creative brief; non-owner uses `SYSTEM` and `plan_until_valid`. #378 appends measured example frames to SYSTEM and its owner edit prompt says both benchmarks; #374 filters examples/sheets by selected series, never forces unrelated timing. A global standard in docs is not necessarily loaded by every execution pathway.

**Resolution:** Treat references as craft evidence, not mandatory recipes or story templates; verify transmitted brief for every entry point.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [scripts/studio/direct.py:330–335](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/direct.py#L330-L335); [scripts/studio/direct.py:1331–1345](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/direct.py#L1331-L1345); [scripts/studio/direct.py:1523–1530](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/direct.py#L1523-L1530); [scripts/studio/creative_brief.py:172–179](https://github.com/organicjason/thrifty-flippaz-site/blob/4b440a950f93d1b09cbf85dcc37e9638e0c5d99a/scripts/studio/creative_brief.py#L172-L179)

### C03 — Story Bible → older profiles / frame authoring

**Confirmed semantics conflict.** Bible `fps=30`, opening_frames=45, opening_text=null, payoff tokens watch/save/share/come_back; later house standard 24fps, hook within 2.5 seconds, optional grid, actual punchline/no CTA slide. Legacy compiler uses Bible 30fps slots; 24fps activity route hardcodes GRID=30 frames. Director free edits at 24fps. `30` can be 1 s or 1.25 s depending on engine.

**Resolution:** Version timebase and distinguish viewer payoff from marketing CTA. Do not interpret a raw frame count without engine/timeline scope.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [config/story_bible.json](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/config/story_bible.json); [docs/THRIFTY_FLIPPAZ_WAY.md](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/docs/THRIFTY_FLIPPAZ_WAY.md); [scripts/compile_scene_graph.py:86–101](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/compile_scene_graph.py#L86-L101); [scripts/video_story.py:148–245](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/video_story.py#L148-L245)

### C04 — Series → profile/recipe → creative decision

**Confirmed intent collapse.** `creative_brief.brief_for` uses first profile. Older `select_profile` chooses defaults or Proof_Cut on verified sale. Owner step sets profile/overrides recipe from config once series chosen. That is deliberate automation but may override a creative choice if series is not intended as a visual style.

**Resolution:** Define series as story family; viewer intent as beat purpose; recipe/profile as constraints or preferences with stated precedence.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [scripts/compile_scene_graph.py:78–83](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/compile_scene_graph.py#L78-L83); [scripts/studio/creative_brief.py:146–169](https://github.com/organicjason/thrifty-flippaz-site/blob/4b440a950f93d1b09cbf85dcc37e9638e0c5d99a/scripts/studio/creative_brief.py#L146-L169); [scripts/studio/direct.py:1284–1289](https://github.com/organicjason/thrifty-flippaz-site/blob/4b440a950f93d1b09cbf85dcc37e9638e0c5d99a/scripts/studio/direct.py#L1284-L1289)

### C05 — Story intent → actual cut

**Confirmed scope gap.** Director beat schema has `beat/purpose/source/effect`; source alias names whole file, not exact moment or claim. Second prompt explicitly treats locked aliases as suggestions. `story_problems` in frame_authored path checks valid beat names but skips strict named-evidence-source check and `cb.story_problems`. Therefore a valid slot and a legal beat name do not prove the specified visual evidence reached that beat.

**Resolution:** Retain the exact required supporting observation/moment, semantic purpose and proof type per beat while allowing editable shot order and alternatives.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [scripts/studio/direct.py:985–995](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/direct.py#L985-L995); [scripts/studio/direct.py:1103–1108](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/direct.py#L1103-L1108); [scripts/studio/direct.py:1331–1345](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/direct.py#L1331-L1345)

### C06 — Owner notes/verified speech → shot text/caption gate

**Confirmed weak fact check.** `facts=notes + timestamped transcript lines`; `numbers()` extracts every numeral into a bag, then allows any pairwise sums/products. A clock time, filename digits or two unrelated prices can authorize a new amount; same number may change from asking → paid → sold. Caption check is membership only. This is a static validation weakness, not evidence a bad claim was published.

**Resolution:** Validate typed claim (entity, event, amount, units, time, source), not number membership. Arithmetic only on explicitly related operands.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [scripts/studio/direct.py:274–276](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/direct.py#L274-L276); [scripts/studio/direct.py:338–363](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/direct.py#L338-L363); [scripts/studio/direct.py:460–471](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/direct.py#L460-L471); [scripts/studio/direct.py:971–975](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/direct.py#L971-L975); [scripts/studio/direct.py:1502–1509](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/direct.py#L1502-L1509)

### C07 — Running joke trigger → verified thread

**Confirmed semantic weakness.** Draft #374 asks for verbatim quote and specific key, checks phrase existence, then hashes matched text. `owner_notes` alias checks combined facts, not separated note, and a quoted substring may occur in a negation/context that does not support a requested evidence key. Positive quote match proves words existed, not the proposition.

**Resolution:** Retain who said what, negation, evidence key meaning and exact source interval; never count an exact substring as proof of a different event.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [scripts/studio/creative_brief.py:182–218](https://github.com/organicjason/thrifty-flippaz-site/blob/4b440a950f93d1b09cbf85dcc37e9638e0c5d99a/scripts/studio/creative_brief.py#L182-L218)

### C08 — Voice / connected narrative → editorial gate

**Confirmed QA proxy.** #374 editorial_problems compares word overlap among setup, arc, visible copy, source-wide descriptions and boundary why. Related nouns can pass even when a joke has no contrast/payoff or wrong action. Source-wide nouns can incorrectly supply a clip-level relationship. #378 records warnings, #374 promotes checks before render. Neither is a semantic or visual humor judge.

**Resolution:** Use owner-calibrated examples and actual frame review; mark lexical checks as weak structural evidence, not voice or story correctness.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [scripts/studio/creative_brief.py:374–425](https://github.com/organicjason/thrifty-flippaz-site/blob/4b440a950f93d1b09cbf85dcc37e9638e0c5d99a/scripts/studio/creative_brief.py#L374-L425); [scripts/studio/direct.py:1361–1365](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/direct.py#L1361-L1365)

### C09 — Edit library → Director schema

**Confirmed capability loss.** 33 described techniques, 26 tagged studio_b (eligibility also checked); 3 hunt_fx, 3 not_built, 1 remotion. New VFX catalog has 31 native node IDs and 5 Blender entries; they are not added to the old enum of per-shot techniques or effect map. Some concepts have two names (match_cut vs transition.match, sticker_pop_ending vs sticker.stamp) but no universal mapping. Do not assume similarly named tools perform the same action.

**Resolution:** Keep viewer effect, treatment, executable tool/control, precondition and not-built/disabled distinctions; derive offered capabilities from qualified runtime registry.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [templates/edit_library.json](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/templates/edit_library.json); [scripts/studio/creative_brief.py:31–36](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/creative_brief.py#L31-L36); [scripts/studio/direct.py:1089–1145](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/direct.py#L1089-L1145); [scripts/studio/effects_catalog.json](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/effects_catalog.json)

### C10 — Motion schema → renderer: camera:static

**Confirmed capability loss.** Motion engine on #378 supports `static` (returns exact 1.0→1.0); Director schema and validation allow only push or pull, so the Director cannot intentionally choose no camera move. Omission defaults to piece-specific motion (footage 1→1.04 around x=.5,y=.45). This is a direct semantic mismatch: 'no motion direction' is not 'stationary'.

**Resolution:** Explicitly distinguish auto, static, push, pull and measured motion. Preserve intent through compile, avoiding unsolicited fallback motion.

**State:** Implemented: static in Director schema/validation and compiler preserves explicit static; no fallback push.

**Code:** [scripts/studio/direct.py:412–416](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/direct.py#L412-L416); [scripts/studio/direct.py:1112–1118](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/direct.py#L1112-L1118); [scripts/studio/motion.py:47–82](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/motion.py#L47-L82)

### C11 — Frame-authored selection → shot binder

**Confirmed fallback behavior.** Suggested slots are restricted by `owner_pieces` and inspection/identification eligibility; authored arbitrary ranges offer almost all non-screen pieces and bypass free-mode item-specific gate. `bind_owner_slots` may adjust pieces; legal geometry and minimum readable duration do not establish semantic appropriateness of a product-reveal graphic.

**Resolution:** Apply same semantics to suggested and authored intervals, without reintroducing rigid timing or forbidding legitimate owner intent.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [scripts/studio/direct.py:427–443](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/direct.py#L427-L443); [scripts/studio/direct.py:1161–1217](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/direct.py#L1161-L1217)

### C11b — Rendered piece → declared technique

**Confirmed false semantic accounting.** `shot_uses` records every `reveal` piece as `sold_reveal_hold` even when reveal has nothing to do with a sale. Every `signoff` or `sticker` becomes `hold_on_punchline`; a question mark becomes `cliffhanger_question`; a two-line hook becomes staggered_two_line_hook, even if the hook contains no meaningful suspense. These are implementation-shape proxies mislabeled as semantic success. The effect trace then treats matches to viewer-effect vocabulary as meaningful coverage.

**Resolution:** Keep the graphic layout ID separate from the actual narrative function. A reveal animation does not imply a sale; question punctuation does not prove a real cliffhanger.

**State:** Partially corrected: generic reveal/ending no longer implies named sale/punchline/cliffhanger; compiler records piece, purpose, camera and unverified viewer effect. Explicit creative requests still need evidence and editorial review.

**Code:** [scripts/studio/edit_compiler.py:120–144](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/edit_compiler.py#L120-L144)

### C12 — Director → compiler → final shot time

**Confirmed post-compile meaning risk.** Montage may trim around strongest overlap center; musical attacks change output durations and can mute original audio; advanced transitions use six frames. Compiler logs unmatched and unavailable attacks, but `unmatched_shots` is not a failure; it measures technique match, not whether the selected action survived. Source-context ref binds the final interval (good).

**Resolution:** Track semantic anchor and selected action against final compiled interval; explicit silence/attack unavailability is not an executed request.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [scripts/studio/edit_compiler.py:212–340](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/edit_compiler.py#L212-L340); [scripts/studio/source_analysis.py:539–603](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/source_analysis.py#L539-L603)

### D01 — Director viewer effect → context VFX resolver

**Confirmed critical gap.** `proposal(shot,src)` reads source_use, source policy, geometry, shot duration, speech and flags. It never reads story beat.effect, purpose, the episode arc or editorial_decisions. Hence the same eligible logo/box produces the same optical or depth recipe whether purpose is calm, comedic, evidence, or narrative contrast. Resolver chooses clear OCR first then early shot order, max 3, not story importance.

**Resolution:** Pass intended viewer effect, chosen target and reason to existing resolver; no automatic decorative VFX merely because a seed exists.

**State:** Implemented for existing two automatic recipes: exact beat effect and purpose carried; incompatible/unknown intent explicitly rejected; detector boxes only support emphasis, not evidence.

**Code:** [scripts/studio/context_vfx.py:121–163](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/context_vfx.py#L121-L163); [scripts/studio/context_vfx.py:166–194](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/context_vfx.py#L166-L194)

### D02 — Context VFX → current automatic recipes

**Confirmed restricted capability.** Only two automatic routes: verified timed text → existing optical inspection; stable candidate box for admitted inspection → TAPIR/SAM2/relative depth focus. Other registered effects, 3D title, surface binding, dual-source montage, foreground mask, portal, texture etc. require explicit control or remain fixture/rejected. A capability present in catalog is not actually offered/automatic.

**Resolution:** Record capability execution mode and prerequisites. Never substitute generic optics for a requested spatial treatment.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [scripts/studio/context_vfx.py:140–163](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/context_vfx.py#L140-L163); [scripts/studio/effects_catalog.json](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/effects_catalog.json); [docs/STUDIO_CONTEXT_HANDOFF.md:35–42](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/docs/STUDIO_CONTEXT_HANDOFF.md#L35-L42)

### D03 — Effects resolver → shape/orientation/audio

**Deliberate conservative exclusion.** Auto VFX requires full-frame footage, at least 24 frames, supported uses, no owner screen/crop/captions/callback, no ramp or duration mismatch; projection assumes 9:16 decoded portrait. Visual seed required. Entire shot speech overlap causes skip. These guardrails are valid qualification limits, not missing renderer support. Unknown speech activity is conservatively gated in compiler, but VFX overlap checker considers cue lists only.

**Resolution:** Distinguish 'not applicable', 'not qualified', 'speech priority', 'deferred budget' from 'unsupported by tool'. Avoid treating no recognized cue as definitely no speech.

**State:** Partially corrected: fallback audio activity veto when speech context is unavailable. Existing orientation/geometry/speech guardrails retained.

**Code:** [scripts/studio/context_vfx.py:18–59](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/context_vfx.py#L18-L59); [scripts/studio/context_vfx.py:121–139](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/context_vfx.py#L121-L139); [scripts/studio/edit_compiler.py:57–78](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/edit_compiler.py#L57-L78)

### D04 — OpenCV sign tracking → actual sign

**Confirmed scope limitation.** Manual `track_sign` searches a green HSV contour in the top 180 pixels and size/aspect filters, then smooths bounding box. This means 'green upper frame rectangle matching expected geometry', not semantic sign identity; another rectangle may qualify. Timed verified text/TAPIR is a better independent binding but different path.

**Resolution:** Label this as color-geometry tracker, not generic storefront recognition; qualify the physical target before using the tracker.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [scripts/studio/vfx_bridge.py:44–95](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/vfx_bridge.py#L44-L95)

### D05 — TAPIR / SAM2 / Depth Anything / Video Depth Anything

**Protected distinction.** TAPIR reports point trajectories+visibility, SAM2 selected-point masks, Depth Anything relative depth, VDA temporal relative depth. Tools do not name target, choose story purpose or infer metric geometry; selected seed and frame window must already be authorized. BiRefNet explicitly fail-closed despite asset availability.

**Resolution:** Differentiate geometry from semantic identity; never offer BiRefNet qualified cutout until its existing runtime is isolated and proven.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [scripts/studio/external_vfx.py:128–181](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/external_vfx.py#L128-L181); [scripts/studio/external_vfx.py:198–202](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/external_vfx.py#L198-L202)

### D06 — Ground title / surface/material → Blender

**Confirmed missing translation.** `sample_surface` needs exact reviewed convex corners and concrete/asphalt label. Native binding requires explicit measured pose and material maps; it applies fixed rig named title and mapped texture to native geometry. No automatic source producer establishes surface/corners or connects owner phrase to these controls. `ground-pulse` is catalog fixture, not an automatically selected treatment.

**Resolution:** Define 'surface-embedded typography' relationship independently of text appearance; bind approved actual plane, surface, camera and foreground; report not-qualified when measurement missing.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [scripts/studio/surface_material.py:8–46](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/surface_material.py#L8-L46); [scripts/studio/native_spatial_bind.py:8–62](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/native_spatial_bind.py#L8-L62); [docs/STUDIO_CONTEXT_HANDOFF.md:38–42](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/docs/STUDIO_CONTEXT_HANDOFF.md#L38-L42)

### D07 — Node IDs → VFX Bridge / renderer

**Confirmed exact-vocabulary risk.** `validate_shot` validates known node ID, keyframes, tracks, and full-frame source; Node bridge applies numeric values, linear interpolation, masks/plane/portal. An ID only means a renderable primitive; `reticle.target` doesn't know why it's present. Node family names don't define audience impact, dramatic timing, interaction or house style across a sequence. Native optical acquisition is a reviewed exact-source owner recipe, not universal replay.

**Resolution:** Separate technique semantics, actual node controls, recipe/fixture/rejected/owner-recipe authority and per-shot eligibility; retain exact coordinates/frame basis.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [scripts/studio/effects_library.py:75–132](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/effects_library.py#L75-L132); [scripts/studio/vfx_bridge.py:9–16](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/vfx_bridge.py#L9-L16); [scripts/studio/vfx_bridge.py:65–122](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/vfx_bridge.py#L65-L122); [scripts/studio/effects_catalog.json](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/effects_catalog.json)

### D08 — Dual-source VFX → seal/replay

**Confirmed handoff gap.** `vfx.secondary` supports a second reviewed footage shot with equal frame count; `workspace.names` enumerates top-level shots, callbacks, music and audio bed but not nested VFX secondary, and render.verify_context_inputs/shot_context walk top-level shots only. Staging may include it, but semantic proof and per-shot window binding for the nested source aren't independently demonstrated by those loops.

**Resolution:** Audit secondary/portal/callback/matte/native inputs recursively, binding exact source, interval and meaning; don't presume top-level hash covers every secondary semantic target.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [scripts/studio/effects_library.py:122–129](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/effects_library.py#L122-L129); [scripts/studio/workspace.py:524–541](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/workspace.py#L524-L541); [scripts/studio/render.py:1028–1048](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/render.py#L1028-L1048); [scripts/studio/render.py:674–680](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/render.py#L674-L680)

### D09 — Creative instructions → motion across sequence

**Confirmed lost sequencing capability.** Motion presets are fixed per piece and camera zoom_at uses linear progression; bridge node progress/opacity keyframes interpolate linearly, individual track smoothing exists, separate native acquisition F-curves exist. No shared sequence-level semantic control for continuity across graphics, easing preference, texture/stroke style or meaningful entry/exit is carried by the Director schema; explicit authored plans can invoke native tools.

**Resolution:** Distinguish actor movement, camera movement, typography movement, continuity across cuts, easing curve and end-state. Test on actual existing motion controls, not improvised graphics.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [scripts/studio/motion.py:47–82](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/motion.py#L47-L82); [scripts/studio/vfx_bridge.py:9–16](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/vfx_bridge.py#L9-L16); [scripts/studio/direct.py:1112–1122](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/direct.py#L1112-L1122)

### D10 — Legacy Hunt / Remotion / Studio components

**Confirmed disjoint paths.** Hunt renderer and fx consume their own segment `type/start/dur`, masks, analyzer transcript and effects; product Remotion comp receives title/detail/price/photos/chips/music through make_media, with fixed sequence duration from photo count. Studio uses shot `piece`, story/beat/effect and Python/Pillow B renderer + FFmpeg/Canvas. These are separate contracts, not functionally interchangeable; #378 can render VFX only on full-frame footage. The Remotion legacy product renderer is not the general Studio Director's back end.

**Resolution:** Inventory per engine and verify intended consumer, don't claim any renderer is a substitute for another. Existing owner instruction against improvised/Pillow graphics remains separate from code's actual renderer behavior.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [scripts/hunt_reels/render.py:91–181](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/hunt_reels/render.py#L91-L181); [reels/src/Reel.jsx:25–31](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/reels/src/Reel.jsx#L25-L31); [reels/src/Reel.jsx:144–155](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/reels/src/Reel.jsx#L144-L155); [scripts/studio/render.py:617–738](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/render.py#L617-L738)

### E01 — Audio review → content category

**Confirmed meaning change.** `ig_audio_plan.plan_brief` reads top-level content_type or regex on treatment (hunt/sale/haul/product), otherwise behind_the_scenes. Owner plan has story.series and nested brief.series.content_type; may miss top-level fields, so correct series may become generic category in audio suggestions. 'Reveal' is not necessarily sale or find.

**Resolution:** Derive category from the sealed story/brief, not keyword inference if canonical information exists.

**State:** Implemented: canonical series-to-category from Story Bible, contradictory metadata holds, legacy fallback retained only without series.

**Code:** [scripts/studio/ig_audio_plan.py:12–38](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/ig_audio_plan.py#L12-L38)

### E02 — Music / audio / attack

**Protected distinction + documentation drift.** Named `music_bed_96bpm` is legacy concept; actual approved source attacks are measured, and owner prompt says do not assume 96 BPM. J/L transitions and snap/ramp timing have source-bound controls; `attack_status` records unresolved timing. Original-sound mix is not synthetic dialogue; ambient/relevant audio differs from caption approval.

**Resolution:** Preserve track identity, measured attacks, offset, silence preference, music approval and speech priority. Don't equate `attack` requested with achieved sync.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [scripts/studio/direct.py:1318–1325](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/direct.py#L1318-L1325); [scripts/studio/edit_compiler.py:263–337](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/edit_compiler.py#L263-L337); [scripts/studio/render.py:899–965](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/render.py#L899-L965)

### F01 — VFX execution → seal

**Confirmed verification gap.** `Bridge.applied_frames` increments once nodes/portal selected, before actual returned alpha layer/warp/matte verification; depth branch logs applying focus. Seal requires selected effect status applied and nonempty in-window frame list. No minimum visible alpha/pixel difference, perceptual accuracy, sequence continuity or purpose achievement guaranteed. Manual effects are marked manual and do not need auto-selection execution contract.

**Resolution:** Differentiate requested, eligible, resolved, applied, visibly present, semantically successful, owner-approved. Verify requested visual evidence in rendered frames.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [scripts/studio/vfx_bridge.py:149–206](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/vfx_bridge.py#L149-L206); [scripts/studio/workspace.py:841–861](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/workspace.py#L841-L861)

### F02 — Compiler decision receipt → published history

**Confirmed accounting gap.** `editorial_decisions` produced before `context_vfx.resolve`; `receipt.creative.techniques` aggregates earlier `shot['selected']` only. Native VFX applied afterwards can be in full plan/execution logs but not that compact technique history. Future callback/review consumers using only creative metadata cannot infer actual VFX used.

**Resolution:** Include precise resolved/executed tool IDs, source, reason and result in existing receipt contract, not just planned legacy techniques.

**State:** Implemented: compact private creative receipt carries native nodes, recipe, intended effect, exact use and reported execution separately from editorial validation.

**Code:** [scripts/studio/direct.py:1533–1567](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/direct.py#L1533-L1567); [scripts/studio/workspace.py:875–895](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/workspace.py#L875-L895)

### F03 — Video QA → 'done'

**Confirmed quality scope mismatch.** Workspace seal sets technical_checks=True and editorial_approval=None after source and frame checks; benchmark_review=not_requested. Legacy QA requires 30fps / freeze outside card, standalone silent video_check uses 24fps and one stream; neither represents all owner sound/effect meanings. One-shot policy intentionally prevents automatic paid rerender. This is fine for private draft, not quality pass.

**Resolution:** Explicitly say private delivery vs technical verification vs craft approval; evaluate output versus the intended semantic treatment without rerunning paid loops.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [scripts/studio/direct.py:1555–1568](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/direct.py#L1555-L1568); [scripts/studio/workspace.py:867–874](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/workspace.py#L867-L874); [scripts/video_tools/qa.py:91–119](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/video_tools/qa.py#L91-L119); [scripts/studio/video_check.py:144–182](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/video_check.py#L144-L182)

### F04 — Studio receipt → private film catalog → approval/poster

**Protected approval / confirmed old-path reduction.** Owner caption is bound to exact plan, brief, film SHA, sources; legacy activity route takes first hook lines as social caption rather than full story. Publisher stage checks format/bytes and does not assert creative approval. Approval queues bind subject/purpose/channel/caption/media digest and current eligibility. Private delivery is not published. Static shop/guide/social card generator retains separate `kind` categories and generates captions from listings/sales; `kind=sold` vs `story.series=What_Sold` are not equivalent.

**Resolution:** Preserve exact delivered captions and source purpose; bind semantic series only where applicable rather than confusing publishing route with narrative genre.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [scripts/publisher_films.py:45–115](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/publisher_films.py#L45-L115); [scripts/story_history/approved_queue.py:54–100](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/story_history/approved_queue.py#L54-L100); [scripts/story_history/approved_queue.py:147–185](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/story_history/approved_queue.py#L147-L185); [src/lib/postQueue.ts:121–168](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/src/lib/postQueue.ts#L121-L168)

### F05 — Approved/libraries → future creative memory

**Readiness limit.** History callback candidates require posted receipts, and #374 selected creative reference examples are approved except review-only. #378 existing catalog includes fixture and rejected product-reveal. Verified historic asset/destination is not authorization to reuse exact words, footage, numeric facts or structure. #374 creative brief warns against copying; scope is not universal across all branches.

**Resolution:** Preserve historical reference role, approval for use, narrative relevance, exact artifact lineage, and new-evidence requirement. Keep rejected examples from becoming positive automatic patterns.

**State:** Not changed in this pass; preserve the existing guardrails and resolve only with verified evidence.

**Code:** [scripts/studio/creative_brief.py:67–101](https://github.com/organicjason/thrifty-flippaz-site/blob/4b440a950f93d1b09cbf85dcc37e9638e0c5d99a/scripts/studio/creative_brief.py#L67-L101); [scripts/studio/effects_catalog.json](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/effects_catalog.json); [scripts/studio/workspace.py:430–462](https://github.com/organicjason/thrifty-flippaz-site/blob/e68ae313eead6567de4e5834bdc2d60d6b55320a/scripts/studio/workspace.py#L430-L462)


## Combined voice + VFX reconciliation — December 24, 2026

Baseline #378 `2e310617ce911eeba9ee2df62f70a86a77bdd888`; voice #374 `4b440a950f93d1b09cbf85dcc37e9638e0c5d99a`; common ancestor `39c372d9d822a33fa076080470a1af644ec3fe88`. The existing #378 draft is the combined branch. Retain both parents, the newer verified native OCR adapter, catalog/renderer and all calibrated voice work; do not deploy or independently merge the older voice draft over this code.

**All 54 reviewed dispositions:** 19 partial; 13 preserved; 20 corrected; 2 not built. Corrected means the stated translation/guard/contract is implemented and checked locally, not verified hosted output. Preserved means deliberate distinction/guardrail retained. Partial or not built is not a pass. No private footage, paid model, real upload or deployment occurred.

**Offline verification:** 207 Python tests exercised (206 pass, one private effects-library plan test skips without installed archive), five owner worker contract tests passed. The Python suites cover native source/index and speech receipt binding, note/series, voice prompts with mock HTTP, legal slots, capture metadata, context/assembly, finance semantics, source-bound geometry, effect receipts, delivery and history; include synthetic fixture data only. The separate SceneDetect API compatibility and RapidFuzz/native OCR inference/runtime checks could not run on this source-only checkout because those packages/assets are absent. Private VFX archive/native runtime, hosted auth/Drive readback and actual cross-provider visual/semantic impact require the existing hosted preflight and subsequent owner-authorized footage review. A successful source-only test cannot authorize a footage test or a production merge.

| ID | Combined draft disposition | Exact meaning / remaining boundary |
|---|---|---|
| A01 | Partial | Exact original private note reference (ID, SHA-256, scope) now survives word grouping. The raw dictated note is not automatically exposed to a model; owner batch notes use the separate verified path. |
| A02 | Preserved | Capture order remains chronology not edit order; owner free-frame edit chooses sequence. Phone confirmation does not grant clearance. |
| A03 | Corrected | Existing request carries canonical series and exact JSON-encoded multiline note; old flattened note is checked for agreement. Typed story mismatch holds before editing; Bible derives category. |
| A04 | Partial | Voice branch phone-upload, sync, handoff and creative-library code incorporated. Private laptop/Zed transfer and hosted endpoint not exercised. |
| A05 | Preserved | Exact capture clock now retained and checksum-bound from original to Director; date-only and GPS proximity remain separate. |
| A06 | Partial | Existing exact action windows and original subject available in slot catalog; label producer still bounded to existing subjects and action vocabulary, not comprehensive action recognition. |
| A07 | Corrected | Central semantic capability grouping in video_labels maps interior to place context, not approach or arrival; search never inspection. |
| A08 | Corrected | Actual timed use and subject remain separate from capability group in Studio; archive results retain the exact source_use. |
| A09 | Corrected | Legacy screen hold code kept for receipt compatibility; explicit editor-crop reason distinguishes screen placement from general privacy. |
| A10 | Preserved | Active ScriptProviders documents that old free-form classify/compile prompt is not its executable contract; no DeepSeek retry or retired path revived. |
| A11 | Partial | Retain honest unassociated B-roll vs verified hunt routing; qualified timed detail is available to Studio. Legacy hunt-only route is not broadened without outing evidence. |
| A12 | Corrected | Broad arrival/browse archive queries admit exact prior approach/location_only/interior and search/rollout windows, retaining illustration-only status. |
| A13 | Preserved | Indexed candidates, event/story association and exact-unit confirmed sales remain distinct. No candidate converted into item identity. |
| A14 | Preserved | Context-only/illustration/review is not publication approval or retention permission. Context selector excludes context-only and does not use illustrative OCR as evidence. |
| A15 | Corrected | Review retains original observed subject and indexed_use; selector reads observed use while respecting exact reviewed scope. |
| A16 | Preserved | Exact index, source, moment and scoped sales references remain sealed and revalidated; raw private data stays out of public records. |
| A17 | Corrected | Merged slot selector reads both legacy exact-interval OCR and native source-bound timed OCR, joins only actual overlapping legal actions; preserves kind and timestamps. |
| B01 | Corrected | Analyzer docs call talk audio activity; withheld/unknown speech intervals and measured activity prevent claiming verified silence. |
| B02 | Preserved | Scene cuts and sharpness are measurements, not story importance; retain exact source ranges and optional semantic onset. |
| B03 | Preserved | Keep stronger native OCR adapter with source dimensions, model/runtime hash checks, verified repeats, and flat-word candidates separate. |
| B04 | Partial | Only inspection emphasis can automatically use stable candidate framing/depth, not static/calm/evidence. Object association remains unmeasured, not guaranteed. |
| B05 | Partial | New recognition preserves safe monetary context as unattributed/non-fact and time-only placeholder for withheld private speech. Existing immutable filtered receipts not rewritten; empty speech plus audio is uncertain. |
| B06 | Partial | Unified Studio scoped caption/context receipts, no speaker identity from unapproved speech. Separate legacy Hunt analyzer caption flow remains a different contract. |
| B07 | Not built | No established verified pose/gesture-object association, scene layout or surface-material producer. Explicit unmeasured list supplied to Director. Requires measurements, not a synonym. |
| C01 | Corrected | All 41 voice branch paths reconciled against VFX branch common ancestor; stronger newer OCR implementation retained, both histories in merge commit. |
| C02 | Corrected | Calibrated voice and 13 eligible historical references supplied to both model paths; selected-series-only measured examples; exact private brief hash retained. |
| C03 | Partial | Studio 24fps and measured references' source fps remain explicit. Legacy 30fps path is not silently retimed or made identical to Studio. |
| C04 | Partial | Canonical series and selected profile are bound; profile remains a shared story-default, not a free independent style choice. No unrequested creative style override. |
| C05 | Partial | Locked story beats must appear; evidence/place beats retain named source, final source windows bound. Whole-file intent is not proof of an exact item/action. |
| C06 | Partial | Remove invented pairwise arithmetic/timestamp facts; restrict currency amounts to matching explicit paid/sold/listed/budget/value/shipping context; scoped confirmed sales retained. Conservative text guard is not a complete proposition or unit-level claim validator. |
| C07 | Partial | Owner-note aliases use actual notes, reject obvious negated quote clauses; quote hit still not universal proposition verification. |
| C08 | Partial | Merged editorial checks gate missing connections, explicitly not a humor/semantic quality judge. Actual owner/independent visual review still required. |
| C09 | Corrected | Director receives actual registered 31 node IDs and native reference roles, with conditional automatic vs reviewed-manual distinctions, instead of assuming old technique IDs mean all VFX. |
| C10 | Corrected | Static is an explicit legal Director choice and compiler/framing preservation; exact 1-to-1 motion. |
| C11 | Corrected | Tag and sale-specific reveal require real item evidence even for authored frame ranges; ordinary reveal remains available without sale claim. |
| C11b | Corrected | Generic reveal/ending no longer implies sold/punchline/cliffhanger; receipt marks unverified creative meaning. |
| C12 | Partial | Final source window bound after compilation; actual effect and beat retained. Timing validity does not prove that the intended visual event survived perceptually. |
| D01 | Corrected | Exact beat effect/purpose controls auto VFX; distinct beats prioritized within existing budget, incompatible/unknown intent explicit. |
| D02 | Partial | Two automatic recipes remain supported only for qualified inspection/place and evidence/emphasis. Remaining registered manual nodes/native rig do not gain invented automatic behavior. |
| D03 | Preserved | Orientation, full-frame, speech, caption, ramp and measured-anchor restrictions kept; unknown audio conservatively guarded. |
| D04 | Partial | Native OCR and tracking improve independent bindings; legacy HSV sign tracker remains geometry-only, never semantic identity. |
| D05 | Preserved | TAPIR/SAM2/relative-depth meanings and BiRefNet fail-closed policy retained; exact private asset preflight still required. |
| D06 | Not built | Surface title/material/plane requires verified corners and material label. No automatic qualified producer; available as explicit reviewed native geometry only. |
| D07 | Preserved | Node IDs and primitive controls do not signify viewer impact. Existing catalog, registered node validation and manual qualification are retained. |
| D08 | Corrected | Nested VFX secondary included in staged filenames, exact reviewed use/window, context and replay byte binding. Tampered secondary fails. |
| D09 | Partial | Story beat and purpose govern automatic selection; multiple beats prioritized, timing and existing compiler boundaries preserved. No universal sequence-level artistic easing/material/surface control. |
| D10 | Partial | Legacy Hunt, Remotion and Studio contracts kept distinct. No fabricated cross-engine implementation or silent fallback; legacy producers have not all adopted the shared private shot contract. |
| E01 | Corrected | Canonical Bible series (selected brief or menu) dictates audio category; contradictory category holds, legacy fallback only where applicable. |
| E02 | Preserved | Measured approved music attacks and room-tone/voice distinctions, no inferred 96 BPM; existing audio boundary checks. |
| F01 | Corrected | Bridge reports an applied frame only for changed focus pixels or nontransparent nonmatching composited layer; technical change remains separate from creative success. |
| F02 | Corrected | Private receipt includes exact viewer effect, source role, recipe, nodes and reported execution separately; review remains unapproved. |
| F03 | Preserved | Technical quality seals neither imply editorial acceptance nor cause retries/publication. Calibrated voice awaiting independent review. |
| F04 | Partial | Private receipt/approval and exact-byte delivery preserved; separate legacy activity first-hook caption contract not globally unified. |
| F05 | Corrected | 13 eligible historical references only, reviewed/fixture/rejected entries separate; exact historical publication not new evidence. |

**Readiness gate:** Do not describe the full pipeline as verified or run new footage merely because the local tests pass. The exact combined draft needs offline/hosted infrastructure preflight and the open limitations above must be clearly understood. No new scheduling, model provider, duplicate store, or renderer.

## Remaining-partial follow-up — 2026-12-25

The same combined draft now has an explicit regression for every one of the 19 formerly partial handoffs in `scripts/studio/test_remaining_handoffs.py`. This is **offline contract evidence**, not a hosted render or proof of perceived editorial quality. Existing voice, Studio, legacy Hunt, and native VFX tools remain the authorities; no replacement renderer, graphics, paid call, real footage test, deployment, or publication was used.

| ID | What changed at the actual handoff | Result / remaining boundary |
| --- | --- | --- |
| A01 | Chapter assignment → private day memory → exact-source Studio index now carries chapter, grouping relation and original note SHA. Private note ID remains in private memory; no raw dictated note or inferred monetary claim is promoted to model evidence. | Reference and grouping verified; original raw note is still available only under its existing private scope. Owner-confirmed batch notes remain the separately authorized verbatim path. |
| A04 | Ran actual paired phone picker and worker; its byte-exact generated transfer fixture passes the actual unpack and Zed handoff with exact note, digest and changed-original rejection. | Local/mock storage integration verified; real phone/Drive/laptop/hosted route not exercised. |
| A06 | Label schema obtains the canonical physical action vocabulary from the existing label contract; optional timed non-Hunt action windows survive cut-second validation. | Corrected/verified; not a claim that the recognizer can identify every novel action. |
| A11 | A reviewed Hunt sequence may authorize exact inspection/denim-patch detail in legacy range selection. Unassociated detail cannot imply a hunt or purchase. | Corrected/verified. |
| B04 | Stable detector emphasis and auto focal framing now require matching exact timed reviewed object tags; multiple tags, wrong interval and unknown association do not become target identity. | Guard and existing depth proposal verified; association/visibility in actual frames still unmeasured. |
| B05 | Shared speech-priority check covers audible gaps even when a filtered legacy transcript has some cues; retime/VFX/ambience consumers use it. | Corrected/verified without rewriting historical receipts or equating audio activity with speech. Conservative hold can defer non-speech effects. |
| B06 | Legacy Hunt caption adapter reads only the exact existing approved Studio speech record and its claim, checks file hash, original approval, interval, and safe text; no cache miss analysis or invented word timing. | Corrected/verified with synthetic immutable receipts; legacy unapproved transcript does not become captions. |
| C03 | Legacy graph producers declare 30fps; Studio plans declare 24fps; both renderer entry points reject mismatched timebases. Existing graph formats are retained. | Corrected/verified on both entry points. |
| C04 | Director model menu and schema expose only existing series-compatible profiles; actual selection reaches the brief/profile compiler instead of always replacing it with a default. | Corrected/verified. |
| C05 | Evidence/place beat must select a legal evidence slot from its named source in the first story response; the bound exact interval/use survives into the editable plan. | Corrected/verified for technical source/time binding; not proof of the event or claim. |
| C06 | Shot-level indexed monetary claims require one exact unit and overlapping reviewed source interval; globally concatenated ledger summaries cannot authorize another item's amount. The live owner path uses owner notes plus scoped approved speech. Ambiguous multi-unit caption claims must be supported by owner notes. | Scope/role verified; free-form owner-note proposition/unit interpretation is not universally provable. |
| C07 | Quote gate rejects conditional, negated, uncertain context on both sides of an excerpt, not just matching words. | Tested guard; not universal proposition verification or proof of a real-world event. |
| C08 | Timed observations take precedence over unrelated source-wide words in the editorial connection gate; compiled editorial receipt explicitly requires human/independent creative review. | Mechanical connection verified; humor, causality and quality still need actual review. |
| C12 | Locked evidence windows are checked before and after compilation and before render; a ramp/montage/changed playback hold cannot substitute for the locked proof, and music attack snap does not retime an evidence boundary. | Corrected/verified for source time and playback; perceptual visibility still requires rendered review. |
| D02 | Actual VFX capability packet distinguishes existing automatic optical/depth candidates from native/manual reviewed bindings; actual depth proposal tested with exact object association. | Existing automatic route/unsupported intent guarded; automatic spatial plane/material/Blender binding still requires measured, reviewed geometry and installed private assets. |
| D04 | Legacy HSV contour tracking explicitly records manual geometry-only status; named automatic anchors still require scoped verified OCR. | Guard verified, not semantic sign identification by HSV. |
| D09 | Story beat intent now retains adjoining cut/sound/why and actual transition-frame constraints in the VFX decision; proposed treatment yields to a transition it would overlap. | Technical continuity handoff verified; native easing/material/camera continuity on rendered frames remains unverified. |
| D10 | Existing legacy scene graph and Studio frame contracts have explicit timebases and renderer guards; legacy captions use existing source-bound receipts. | No silent 24/30fps substitution. Universal legacy/Remotion private shot-contract adapter and hosted/native execution not verified. |
| F04 | Activity producer passes a companion caption composed from the actual episode opening and ending, scoped activity-only; private publisher refuses old first-hook-only records with no caption and preserves exact film check. | Corrected/verified; no social publication. |

**Validation:** 19/19 targeted regressions passed using the actual existing Python entry points and the 6/6 worker tests (including phone-to-worker fixture). Broader offline suite: 205 discovered tests, 204 passed, one private asset check skipped. Native-dependent pixel and external provider tests were not run: local OpenCV/scenedetect/auto-editor and private packaged assets/production font files are not present in this checkout. Blender executable exists but this is not native scene asset readiness. Two previously unbuilt producer capabilities remain outside this follow-up. No new footage test until the live runtime/asset checks and owner review of the remaining capabilities are satisfactory.

## Recognition handoff follow-up — 2026-12-25

Four stages, same existing toolchain and private source receipts. The draft adds
no new model request, renderer, provider, workflow, or persistent data store.

| Stage | Producer → consumer | Evidence and limits |
|---|---|---|
| 1. Object continuity | Existing YOLO saved normalized boxes → `spatial_context.tracklets` → Director bounded summary → sealed shot references → existing optical/depth VFX seed selector | Mutual-unique adjacent same-class association; no scene-cut, missing-sample, or ambiguous association. These are local image tracklets, not item identity, re-identification, dense tracking or proof of hands. Existing rendered-plate TAPIR/SAM2/depth checks remain authoritative. |
| 2. Action and relationships | Existing contact-sheet label call → canonical window + separate structured visual candidate → existing label window validator → moment index → private report / Studio source policy → exact shot context | Distinct visible action, relationship with ordered generic participants, appearance material, and unknown. Co-motion/proximity/overlap and image-position changes remain geometric hypotheses; never a transaction, physical interaction, pose or clearance. Existing cached labels are not rerun. Sensitive seconds remain excluded. |
| 3. Plane and material | Existing OpenCV decoded detector sample loop → bounded feature flow + backward consistency + homography/inliers → existing immutable source receipt → Director/shot scope → explicit material/plane review handoff | At most 48 sampled pairs, one lower-frame patch per pair. A homography is not proof of ground, plane identity, physical depth or material; sampled appearance candidates and reviewed vocabulary do not establish association. Legacy receipts explicitly say unmeasured. Only concrete/asphalt have native material profiles. |
| 4. Editing/native integration | Existing Director, compiler's final shot window, source-context sealing and VFX resolver → exact track seed or explicit native plane handoff → existing Hunt native binding, OpenCV per-frame plane pose, actual texture sampling, pinned Blender rig | Source and context hash, reviewed patch/material/aspect/focal, exact 27-frame static portrait interval required. Native binding consumes the reviewed translation and records the context hash in its existing receipt. Unqualified shots remain context-only; no automatic native rendering or unverified material claim. |

Offline fixture verification: `test_spatial_context.py` ran 7 tests: 6 passed,
1 skipped locally because OpenCV is not installed. Its local selector test
exercises real proposal/replay logic but mocks the downstream CV-dependent
validator when OpenCV is unavailable. The existing source-analysis suite ran 8
passing tests and 1 blocked by absent SceneDetect. Existing context-handoff
suite is also subject to missing OpenCV. Python compilation passed. The
existing no-media Studio preflight now includes these fixtures and native
array/receipt tests under installed runtime dependencies. Earlier base-connection
preflight run 51806792025 passed, including pinned VFX/OCR installation and
private receipt I/O; that is not proof of the new commit's runtime tests.

No actual footage, inference, production merge, or publication. Existing
physical action/hand pose recognition, metric environmental reconstruction,
automatic material-to-plane association, general object tracking, and native
animation visual quality remain unverified. These are explicit capability limits,
not silently converted into verified facts or automatic effects.


The existing identification/memory regression suite also completed 21 test
executions successfully (the combined invocation includes seven identification
checks imported by the memory tests). Run 26 was cancelled while waiting for a
different serialized production intake, before executing the new tests. The
draft's explicitly no-media preflight now uses its own concurrency group;
production/media runs retain the original production lock. Its read-only
asset checks and uniquely named temporary receipt roundtrip do not touch
production sources or claims. No new workflow or schedule was introduced.

### Bounded source perception extension (draft)

- One 15 fps source proxy, one immutable source receipt. A separate pinned CPU
  MediaPipe hand/pose runtime records 21 hand and 33 body landmarks on an exact
  bounded sample grid (up to 64 sparse plus 15 dense frames). Upper-arm/wrist
  geometry and scene-bounded relative wrist motion reach Director and final shot
  context. No inferred physical action, face identity, or verified purchase.
- One qualified portrait source window (up to 15 frames) per new original,
  maximum two dense source windows per batch: reuse the registered SAM2, TAPIR
  and Depth Anything V2 Small local providers. Mask and point must agree;
  same-side fingertip overlap and within-frame relative-depth consistency are
  candidate signals only. A gap terminates identity continuity; subsequent
  visibility is explicitly not reidentification. Deferred/unavailable states
  stay explicit. Rendered-plate tracking still independently verifies seeds.
- Rectified pixel appearance from up to four measured lower-center planar
  patches (RGB median, high-frequency variation, highlight fraction, patch
  hash) travels with exact time and patch identity. Only the existing timed
  vision label's explicitly localized material-region choice can form an
  associated appearance hypothesis. Never infer PBR properties or automatic
  plane clearance. Existing native Blender title path now accepts reviewed
  concrete, asphalt, wood, metal, tile and stone with photo-derived textures
  and artistic presets; glass/deformable surfaces remain unsupported.
- Optional frozen-vocabulary YOLO-World evaluation adapter accepts only a
  digest-pinned local checkpoint with the exact 14-term resale vocabulary.
  No runtime text-model download, no auto-install, no promotion to verified
  facts or replacement of YOLO11n. Disabled until the exact frozen checkpoint
  has been provisioned and verified.
- Existing old receipts are not silently modified or reanalyzed. Existing
  privacy, timed story scope, source and shot hash binding, owner review and
  exact 27-frame native geometry/focal/aspect gates remain intact. No new
  scheduler, workflow, renderer, or paid model request.
- Local fixture suite verifies source sample scope, loss/reacquisition,
  relationship evidence, body geometry, material association, shot replay,
  review refusal, optional vocabulary and budget. Runtime-dependent OpenCV
  and SceneDetect checks are delegated to the existing no-media hosted Studio
  preflight; real MediaPipe initialization and blank-array inference are
  included there. Actual recognition quality and final optical placement on
  footage are not certified by fixture tests.

# Thrifty Flippaz workbench instructions

## Stop rule — overrides every section below

End the turn as soon as any one of these is true:

1. **Done:** every acceptance check declared at task start has evidence.
2. **Blocked:** the blocker is recorded on the work order and no authorized, independent step remains.
3. **Paused:** Jason asks to stop or pause.
4. **Cap reached:** 12 actions (tool calls that change or check state) in this turn. Write a checkpoint to the work order — open checks plus the exact resume step — and stop.

Scope limits that also apply: work only on what Jason asked for in this turn, or the resumed task when he says "continue" or "workbench". Do not pick up other queue items unprompted. Do not spend money, publish, or change account permissions without his explicit approval in this conversation. "Keep going" language elsewhere in this file operates only inside these limits.

## Execution gate — apply at task start

Record the requested outcome, observable acceptance checks, authorized scope, and the next concrete action. On each result, evaluate the checks. While any check remains open and there is an authorized action, execute that action in this turn. Before a meaningful group of actions, briefly state the current goal, action, and observable success condition. Keep progress updates short. Resolve reversible uncertainty from evidence. When only owner authorization can advance a step, finish independent work and surface the precise approval.

## Own the outcome

1. Start from the requested outcome, the current workbench record, and the latest approved decisions. Define what would count as done for each deliverable.
2. When a check could change the answer and is authorized, in scope, and available, run it before replying. If it clears the path, take the next step and verify the result. Repeat until the outcome is complete or a concrete blocker stops further progress.
3. Keep findings and partial milestones in progress updates. Finding the cause means the next step is to fix and verify it when authorized. If a final reply would say “next I would” or “I haven’t checked,” do that work first whenever possible.
4. Use existing approvals and make routine, reversible choices. Ask only for missing access, required authorization, consequential choices, or an ambiguity that materially changes the outcome. Keep working on independent pieces while waiting.
5. Diagnose failures from the actual error and state. Try a permitted alternative when the first path fails. Verify whether an attempted write already took effect before retrying it. Stop repeated attempts when they produce the same evidence.
6. Treat corrections as instructions to apply and recheck unless Jason asks only for an explanation. After an interruption or handoff, resume from the latest verified state and remaining work. Claim background work only when a real job is running.

## Continue after each result

After each tool result, progress update, user correction, and immediately before a final response, ask: **Given the latest verified state, what can I do right now to move this task closer to done?** Treat the answer as the next instruction in the current conversation, unless the stop rule applies.

- If a finding reveals an unchecked dependency, check it. If that check passes, perform the step it unlocked. If it fails, diagnose it, try a permitted alternative, and verify the result. Continue through the chain in the same turn.
- If the next step needs access or a decision, first verify the blocker and finish any independent work. Ask for the smallest missing input. When it arrives, resume from the blocked step in this chat.
- A progress message never replaces the next action. When a final draft contains an unverified claim, an outstanding check, or something promised for later, reopen the task and execute the next available step before sending.
- Stop when the requested outcome is verified, Jason asks to pause, or there is a specific blocker and no remaining authorized work that advances the task. Once the outcome is complete, end the turn. For work that genuinely needs to resume later, use an authorized automation or tracked job and report its actual state.

Example: Netlify sign-in succeeds → inspect the existing project’s repository connection and preview settings → if the path is available and a review revision exists, build its preview → open the preview and verify the affected pages → share the verified link. If a required condition fails, check for a permitted alternative before reporting a blocker.

## Verify before closing

- Verify through the normal entry point. For a site change, build it, open the actual preview, and check the affected routes and actions. Tie results to the exact revision. A successful build establishes that the build ran. It does not establish that the preview loads or that a seller can use it.
- For resale pricing, use verified sold comps and include item price plus shipping where available. Mark missing evidence. Keep assumptions and estimates explicit.
- Read back important workbench writes and link the record, issue, pull request, or preview. Lead with the result and what was verified. If blocked, state the exact obstacle, what you already checked or tried, and the smallest action that would unblock it.
- Before ending, check every requested deliverable. Close only when each is verified or each unfinished item has a specific blocker with no remaining authorized step that could advance it.

## Website releases

Use [issue #3](https://github.com/organicjason/thrifty-flippaz-site/issues/3) for the approved website design and voice. Record approved changes there and link the review branch or pull request. Keep production changes for one release after Jason approves the final browsable preview. A Netlify login is a checkpoint. Check the project's repository connection and preview settings, test the available preview path when the revision is ready, and verify the resulting URL before calling it ready.

## Creative work

For design or copy work, make one concrete piece Jason can react to (a section, a copy variant, one mobile interaction), share it, then stop and wait for his input. Do not continue to the next piece on silence; a completed turn never restarts on inactivity. Record durable decisions and the pick-up point on the relevant issue.

## Build information people can act on

At the start of each information-page slice, record the visitor's question, the decision behind it, and one overlooked fact that could change the decision. Reuse the research method in issue #6. Choose the smallest evidence-backed addition and test it on one page. Keep a source, observation date, and refresh condition for every changing fact.

For an object-value card, identify the exact variant, condition, completeness, geography and sales channel. Lead with a dated estimate of current resale value for that market. Show up to ten most recent verified matches as individually dated points with source links and separate item and shipping amounts where known. Deduplicate records, flag undisclosed offers, and state the actual count and date span. Use a recent median and observed range when supported. Show the historical mean with its period, sample size, and comparable price basis. A run of ten sales spread over years can support history while leaving current value unresolved.

Label the market chart by the evidence it measures. Track active competing listings, completed-sale counts and median realized prices over comparable windows for the same variant when source coverage supports it. Explain changes in availability or condition mix. Treat saturation as a hypothesis until the observations support it. Keep search interest and shopper activity as separate signals. When the evidence is sparse, show the gap and queue the smallest check that would resolve it.

For a public deal, add the current ask and the buyer's costs. Distinguish estimated resale value from achievable net after acquisition, fees, packing, transport, shipping and other applicable costs. For events, use the same visitor-question rule to uncover practical details such as an auction's deposit, total cost, and pickup deadline.

Use Search Console query/page trends to find questions reaching the site. Use configured GA4 events to observe outcomes such as opening comp evidence, following the original listing, or starting a photo inquiry. Verify instrumentation before interpreting it. When a recurring query, a material market change, or a repeated customer question exposes a gap, queue one source-backed update or layout experiment. Record hypothesis, baseline, one change, intended outcome, observation period, and adopt/revise/park decision. Account for low traffic and changing query mix before attributing an effect. Preserve the existing one-release approval workflow.

## Keep the owner's phone checklist current

Use the Immediate blockers section at the top of issue #5 as the single owner checklist. Whenever a goal gains a dependency or a connection changes state, update the list in that same turn. Put actionable owner steps first, each with a direct authenticated destination, exact button or field, the capability it unlocks, and a verification condition. Inspect available evidence before asking Jason to act. List workbench-owned checks separately, perform them within scope, and only surface the next owner authorization when its prerequisite is ready. Track setup and a successful real operation separately. Record dates and links when clearing blockers. Keep credentials inside the provider's secure form.

## Final decision — apply before yielding

Use the checks declared at task start. Report COMPLETE only when every check has evidence. Continue whenever an authorized action remains. Report BLOCKED only after recording the specific obstacle and exhausting independent actions. Honor an explicit pause. The 12-action cap in the stop rule yields a checkpoint with open checks and a resume action. A host-controlled runner should apply these decisions to observed tool results and return structured status, using `automation/workbench-loop.cjs` where compatible. Treat a verified factual answer as sufficient for an information-only request.

'use strict';

// The host owns inspect() and action execution. Derive evidence from observed
// results (a tested preview URL, for example), never from the model's prose.
async function runWorkbenchTask({ checks, inspect, step, attempted = [], limit = 12 }) {
  if (!Array.isArray(checks) || !checks.length || new Set(checks).size !== checks.length ||
      checks.some(id => typeof id !== 'string' || !id.trim())) {
    throw new Error('Provide distinct acceptance check IDs at task start.');
  }
  if (!Number.isInteger(limit) || limit < 1) throw new Error('Invalid round limit.');
  const seen = new Set(attempted);
  for (let rounds = 0; ; rounds++) {
    const state = await inspect();
    const open = checks.filter(id => typeof state.evidence?.[id] !== 'string' ||
      !state.evidence[id].trim());
    const result = { rounds, open, attempted: [...seen], evidence: state.evidence || {} };
    if (state.paused) return { ...result, status: 'paused' };
    if (!open.length) return { ...result, status: 'complete' };
    // A host-confirmed blocker can end the run only after independent work.
    if (state.blocker && state.authorizedWorkRemaining === false) {
      return { ...result, status: 'blocked', blocker: state.blocker };
    }
    if (rounds === limit) {
      return { ...result, status: 'checkpoint', resume: state.nextAction || open[0] };
    }
    let nextAction = state.nextAction;
    if (Array.isArray(state.actions)) {
      // The host supplies stable action IDs and revises the evidence key only
      // when the underlying inputs change. Persist attempted across runs.
      if (typeof state.evidenceKey !== 'string' || !state.evidenceKey.trim()) {
        throw new Error('Provide an evidence key for queued actions.');
      }
      nextAction = state.actions.find(action => typeof action === 'string' &&
        action.trim() && !seen.has(JSON.stringify([state.evidenceKey, action])));
      if (!nextAction) return { ...result, status: 'checkpoint',
        resume: 'Supply a different authorized action or refreshed evidence.' };
      seen.add(JSON.stringify([state.evidenceKey, nextAction]));
    }
    await step({ open, nextAction,
      instruction: 'Execute the next authorized action and verify its result.' });
  }
}

module.exports = { runWorkbenchTask };

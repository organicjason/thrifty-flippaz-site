'use strict';

// The host owns inspect() and action execution. Derive evidence from observed
// results (a tested preview URL, for example), never from the model's prose.
async function runWorkbenchTask({ checks, inspect, step, limit = 12 }) {
  if (!Array.isArray(checks) || !checks.length || new Set(checks).size !== checks.length ||
      checks.some(id => typeof id !== 'string' || !id.trim())) {
    throw new Error('Provide distinct acceptance check IDs at task start.');
  }
  if (!Number.isInteger(limit) || limit < 1) throw new Error('Invalid round limit.');
  for (let rounds = 0; ; rounds++) {
    const state = await inspect();
    const open = checks.filter(id => typeof state.evidence?.[id] !== 'string' ||
      !state.evidence[id].trim());
    const result = { rounds, open, evidence: state.evidence || {} };
    if (state.paused) return { ...result, status: 'paused' };
    if (!open.length) return { ...result, status: 'complete' };
    // A host-confirmed blocker can end the run only after independent work.
    if (state.blocker && state.authorizedWorkRemaining === false) {
      return { ...result, status: 'blocked', blocker: state.blocker };
    }
    if (rounds === limit) {
      return { ...result, status: 'checkpoint', resume: state.nextAction || open[0] };
    }
    await step({ open, nextAction: state.nextAction,
      instruction: 'Execute the next authorized action and verify its result.' });
  }
}

module.exports = { runWorkbenchTask };

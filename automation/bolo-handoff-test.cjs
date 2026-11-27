'use strict';
const fs = require('node:fs');
const assert = require('node:assert/strict');
const { runWorkbenchTask } = require('./workbench-loop.cjs');

// Reviewed source observations. This exercises the evidence consumer, not a crawler.
const ad = 'https://www.craigslist.org/view/d/san-francisco-singer-221-featherweight/nw6QZjuGNzcLLXSKitPz4X';
const auction = 'https://hibid.com/www.heretn.com/lot/325640459/singer-featherweight-221-sewing-machine';
const observations = {
  listing: { url: ad, ask: 439, model: 'Singer 221 with case', posted: '2026-10-31' },
  sold: { url: auction, realized: 225, date: '2026-10-24', shipping: null, condition: 'scratches, operating status unconfirmed' },
  availability: { url: ad, http: 410, checked: '2026-11-27' }
};

async function main() {
  const phase = process.argv[2];
  const phases = ['first', 'resume', 'recovery'];
  const index = phases.indexOf(phase);
  assert.ok(index >= 0);
  const path = 'handoff.json';
  const saved = fs.existsSync(path) ? JSON.parse(fs.readFileSync(path)) : { attempts: [], log: [] };
  assert.equal(saved.log.length, index);
  const actions = index === 2 ? Object.keys(observations) : ['listing', 'sold'];
  if (phase === 'recovery' && process.env.CHECK_LIVE === '1') {
    // A crawler denial or timeout gives no basis for claiming that a sale ended.
    const fresh = await fetch(ad, { signal: AbortSignal.timeout(20000) })
      .then(response => ({ http: response.status }))
      .catch(error => ({ error: error.name }));
    observations.availability = { url: ad, ...fresh, checked: new Date().toISOString() };
  }
  let selected;
  const result = await runWorkbenchTask({
    attempted: saved.attempts, checks: ['disposition'], limit: 1,
    inspect: async () => ({ evidenceKey: 'craigslist:7993252512', actions,
      evidence: saved.decision ? { disposition: saved.decision } : {} }),
    step: async ({ nextAction }) => {
      selected = nextAction;
      const data = observations[selected];
      if (selected === 'availability') {
        saved.decision = [404, 410].includes(data.http)
          ? 'Exclude from public feed. Listing is gone.'
          : 'Hold from public feed. Current offer and positive net are unverified.';
      }
      saved.log.push({ time: new Date().toISOString(), pid: process.pid, action: selected, data });
    }
  });
  assert.equal(selected, ['listing', 'sold', 'availability'][index]);
  assert.equal(result.attempted.length, index + 1);
  assert.equal(result.status, index === 2 ? 'complete' : 'checkpoint');
  saved.attempts = result.attempted;
  fs.writeFileSync(path + '.tmp', JSON.stringify(saved, null, 2));
  fs.renameSync(path + '.tmp', path);
  console.log(JSON.stringify(saved));
}
main().catch(error => { console.error(error); process.exitCode = 1; });

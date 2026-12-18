// Coin and sticker posts share a budget: three other new subjects between them.
// Generic guide cards have their own budget: five diverse delivered subjects.
// Never drain the guide backlog just because the inventory queue is exhausted.
// This is an upstream admission limit, not a cadence change. The publisher
// still owns receipt checks, availability, retries, and actual delivery.
export const OTHER_SUBJECTS_BETWEEN = 3;
export const DIVERSE_SUBJECTS_BETWEEN_GUIDES = 5;
const isSmall = category => category === 'coins' || category === 'stickers';
// Website guide cards have the guide- prefix. Finished editorial carousels
// deliberately use their stable editorial IDs, even if their kind is guide.
const isGenericGuide = id => id.startsWith('guide-');
const delivered = rec => Boolean(rec?.media_id || rec?.fb_id);
const stamp = value => {
  if (typeof value === 'number') return value > 1e12 ? value / 1000 : value;
  if (typeof value !== 'string' || !value) return 0;
  if (/^\d+$/.test(value)) return stamp(Number(value));
  return Date.parse(value) / 1000 || 0;
};

export function routineMix(queue, posted = {}) {
  const categories = new Map(queue.map(q => [q.id, q.category]));
  const categoryFor = (id, rec) => rec?.category || categories.get(id);
  const history = [];
  let unorderedSmallDelivery = false;
  let unorderedGuideDelivery = false;
  for (const [id, rec] of Object.entries(posted)) {
    if (!delivered(rec)) continue;
    const category = categoryFor(id, rec);
    const at = Math.max(stamp(rec.media_id && rec.at), stamp(rec.fb_id && (rec.fb_published_at || rec.at)));
    if (at) history.push({ id, category, at });
    // A Facebook-only recovery can initially arrive without an orderable
    // timestamp. Keep its companion ID in the queue, but fail closed for any
    // later small subject until the receipt can be placed in delivery history.
    if (!at && (!category || isSmall(category))) unorderedSmallDelivery = true;
    // The same unordered low-tier receipt must also hold generic guides. If it
    // only held the small-item lane, the worker could keep the companion and
    // immediately replace a coin/sticker flood with a guide-card flood.
    if (!at && (!category || isSmall(category) || isGenericGuide(id))) unorderedGuideDelivery = true;
    for (const repost of rec.reposts || []) {
      if (delivered(repost) && stamp(repost.at)) history.push({ id, category, at: stamp(repost.at) });
    }
  }
  // Do not grant credit for unknown categories, attempts, duplicate subjects,
  // or a missing ledger. Credit is bounded, never accumulated indefinitely.
  let gap = 0;
  const distinct = new Set();
  for (const event of history.sort((a, b) => b.at - a.at)) {
    if (!event.category || isSmall(event.category)) break;
    if (!distinct.has(event.id)) {
      distinct.add(event.id);
      if (++gap >= OTHER_SUBJECTS_BETWEEN) break;
    }
  }

  // Count only delivered, distinct, known diverse subjects since the latest
  // generic guide or small-item post. A skipped candidate, missing receipt,
  // duplicate, or already admitted item cannot earn guide credit. In a stale
  // or exhausted snapshot at most one new guide can be visible to the worker.
  let guideGap = 0;
  const diverse = new Set();
  for (const event of history) {
    if (!event.category || isGenericGuide(event.id) || isSmall(event.category)) break;
    if (!diverse.has(event.id)) {
      diverse.add(event.id);
      if (++guideGap >= DIVERSE_SUBJECTS_BETWEEN_GUIDES) break;
    }
  }

  const output = [];
  const seen = new Set();
  // Only actual completed posts earn a slot. A static queue cannot promise
  // that a scheduled subject will publish: a runtime skip must not unlock
  // a second low-value subject. Admit at most one new small item or generic
  // guide per snapshot; otherwise the worker can drain both without a new
  // delivered-history check between them.
  let canAdmitSmall = !unorderedSmallDelivery && gap >= OTHER_SUBJECTS_BETWEEN;
  let canAdmitGuide = !unorderedGuideDelivery && guideGap >= DIVERSE_SUBJECTS_BETWEEN_GUIDES;
  for (const q of queue) {
    if (seen.has(q.id)) continue;
    seen.add(q.id);
    // Keep already-delivered IDs, including one-destination receipts, for the
    // existing publisher's reconciliation/dedupe. They do not earn new credit.
    if (delivered(posted[q.id])) {
      output.push(q);
    } else if (isGenericGuide(q.id)) {
      if (canAdmitGuide) {
        output.push(q);
        canAdmitGuide = false;
        canAdmitSmall = false;
      }
    } else if (isSmall(q.category)) {
      if (canAdmitSmall) {
        output.push(q);
        canAdmitSmall = false;
        canAdmitGuide = false;
      }
    } else {
      output.push(q);
    }
  }
  return output;
}

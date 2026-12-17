// Coin and sticker posts share a budget: three other new subjects between them.
// This is an upstream admission limit, not a cadence change. The publisher
// still owns receipt checks, availability, retries, and actual delivery.
export const OTHER_SUBJECTS_BETWEEN = 3;
const isSmall = category => category === 'coins' || category === 'stickers';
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
  for (const [id, rec] of Object.entries(posted)) {
    if (!delivered(rec)) continue;
    const category = categoryFor(id, rec);
    const at = Math.max(stamp(rec.media_id && rec.at), stamp(rec.fb_id && (rec.fb_published_at || rec.at)));
    if (at) history.push({ id, category, at });
    // A Facebook-only recovery can initially arrive without an orderable
    // timestamp. Keep its companion ID in the queue, but fail closed for any
    // later small subject until the receipt can be placed in delivery history.
    if (!at && (!category || isSmall(category))) unorderedSmallDelivery = true;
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

  const output = [];
  const seen = new Set();
  // Only actual completed posts earn a slot. A static queue cannot promise
  // that a scheduled subject will publish: a runtime skip must not unlock
  // a second coin or sticker. Admit at most one small subject per snapshot.
  let canAdmitSmall = !unorderedSmallDelivery && gap >= OTHER_SUBJECTS_BETWEEN;
  for (const q of queue) {
    if (seen.has(q.id)) continue;
    seen.add(q.id);
    // Keep already-delivered IDs, including one-destination receipts, for the
    // existing publisher's reconciliation/dedupe. They do not earn new credit.
    if (delivered(posted[q.id])) {
      output.push(q);
    } else if (isSmall(q.category)) {
      if (canAdmitSmall) {
        output.push(q);
        canAdmitSmall = false;
      }
    } else {
      output.push(q);
    }
  }
  return output;
}

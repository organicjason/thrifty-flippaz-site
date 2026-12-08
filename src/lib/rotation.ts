// Daily rotation (Jay, Dec 8: the same photos every day made the site look stale).
// Everything that rotates uses today's date in Santa Cruz as its seed, so every page agrees
// for the whole day and changes overnight. The daily 4 AM rebuild in cloudflare-pages.yml
// is what puts a new day's order live.

/** Today's date in Santa Cruz, "YYYY-MM-DD". */
export function todayKey(now = new Date()): string {
  return now.toLocaleDateString('en-CA', { timeZone: 'America/Los_Angeles' });
}

function seedFrom(text: string): number {
  let h = 2166136261;
  for (let i = 0; i < text.length; i++) h = Math.imul(h ^ text.charCodeAt(i), 16777619);
  return h >>> 0;
}

/** Same input and same day → same order; a new day → a new order. */
export function dailyShuffle<T>(items: T[], salt = '', day = todayKey()): T[] {
  let s = seedFrom(`${day}:${salt}`);
  const rand = () => {
    s = (s + 0x6d2b79f5) >>> 0;
    let t = s;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  const out = items.slice();
  for (let i = out.length - 1; i > 0; i--) {
    const j = Math.floor(rand() * (i + 1));
    [out[i], out[j]] = [out[j], out[i]];
  }
  return out;
}

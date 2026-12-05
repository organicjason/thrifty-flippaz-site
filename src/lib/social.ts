import type { Product } from './shop';
import { money, CATEGORY_LABELS } from './shop';

export const SITE = 'https://thriftyflippaz.com';

/** First real paragraph of the item write-up, plain text. */
export function lede(p: Product, max = 650): string {
  const para = (p.body ?? '')
    .split(/\n\s*\n/)
    .map((s) => s.trim())
    .find((s) => s && !s.startsWith('#') && !s.startsWith('-') && !s.startsWith('|')) ?? '';
  const plain = para.replace(/\[([^\]]+)\]\([^)]+\)/g, '$1').replace(/[*_`>]/g, '').replace(/\s+/g, ' ').trim();
  if (plain.length <= max) return plain;
  // end on a full sentence, never mid-phrase
  // split only where a sentence really ends (not inside A.B.S. or 'No. 3')
  const sentences = plain.split(/(?<=[a-z0-9)"'”][.!?])\s+(?=[A-Z"“])/).map((x) => x + ' ');
  let out = '';
  for (const s of sentences) {
    if (out && (out + s).length > max) break;
    out += s;
  }
  return out.trim();
}

const tag = (s: string) => '#' + s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/&/g, 'and').replace(/[^a-z0-9]/g, '');
const SHORT_OK = new Set(['#nfl', '#rei', '#mgm', '#ibew']);
/** A maker tag is only worth a slot if a shopper could search it. */
const goodMakerTag = (raw: string, t: string) =>
  !/assorted|unknown|unbranded|unmarked|various|mixed/i.test(raw) &&
  (raw.match(/[./]/g) || []).length < 3 &&
  (t.length >= 5 || SHORT_OK.has(t));
const ERA_TAG: [RegExp, string][] = [[/19?20s/, '1920s'], [/19?30s/, '1930s'], [/19?40s/, '1940s'], [/19?50s/, '1950s'], [/19?60s/, '1960s'], [/19?70s/, '1970s'], [/19?80s/, '80svintage'], [/19?90s/, '90svintage'], [/18\d\d/, 'antique']];
const CAT_TAG: Record<string, string[]> = {
  clothes: ['vintageclothing', 'vintagefashion'],
  antiques: ['antiques', 'vintagefinds'],
  coins: ['coincollecting', 'numismatics'],
  stickers: ['vintagestickers', 'stickercollection'],
};
// #santacruz alone is 4.8M posts, mostly mountain biking and Bolivia: too broad to help.
const PLACE_TAGS = ['#santacruzvintage', '#bayareavintage'];

/**
 * Instagram caps posts at 5 hashtags (Dec 2025) and says a few specific tags beat
 * generic ones. So: 2 specific (maker, era, else category), 2 place, 1 brand.
 * The caption's first line carries the searchable words ("for sale in Santa Cruz, CA").
 */
export function hashtags(p: Product): string[] {
  const d = p.data;
  const item: string[] = [];
  const maker = (d.maker || '').split(/[,;(/]/)[0].replace(/\b(Inc|Ltd|Co|Corp|LLC)\.?\b/gi, '').trim();
  if (maker && maker.length <= 24 && goodMakerTag(maker, tag(maker))) item.push(tag(maker));
  const era = ERA_TAG.find(([re]) => re.test(d.era || ''));
  if (era) item.push('#' + era[1]);
  const cat = (CAT_TAG[d.category] ?? []).map((t) => '#' + t);
  const specific = [...new Set([...item, ...cat])].slice(0, 2);
  return [...specific, ...PLACE_TAGS, '#thriftyflippaz'].slice(0, 5);
}

/** Instagram caption. The first line is the search headline: what someone would type into Google. */
/** "Measurements, laid flat:" bullets from the write-up, as one line. */
export function measurements(p: Product): string {
  const m = (p.body ?? '').match(/Measurements[^\n]*:\s*\n((?:\s*- [^\n]+\n?)+)/i);
  if (!m) return '';
  const parts = m[1].split('\n').map((l) => l.replace(/^\s*-\s*/, '').replace(/\s*\([^)]*\)\s*$/, '').replace(/:\s*/, ' ').trim()).filter(Boolean);
  return parts.length ? `Measurements (flat): ${parts.join(' · ')}` : '';
}

/** Condition worth saying: drops "Not specified", "Used", "Previously used" and similar non-information. */
export function conditionLine(c?: string): string {
  const t = (c || '').trim();
  if (!t || /not specified|unknown|not stated|^(used|pre-?owned|previously used)\.?$/i.test(t)) return '';
  return t.replace(/\s+[—–-]\s+/g, ', ').replace(/^pre-?owned, /i, '');
}

/**
 * Instagram + Facebook caption (Jay 2026-12-05: the old one read like an eBay listing, with filler
 * lines like "Condition: Not specified" and "Undated · Unbranded"). Shape, after his own Nov posts:
 * hook line (the item's `hook`, written for people, else its short name) / the write-up / the details
 * that matter (size or variant, condition, measurements) / price + where / link / tags.
 * Only facts from the listing; nothing is made up.
 */
export function caption(p: Product): string {
  const d = p.data;
  const [name, ...rest] = d.title.split(' — ');
  const variant = rest.join(' — ');
  const cond = conditionLine(d.condition);
  const condText = !cond ? '' : /condition|\bnew\b|\bnos\b|with tags/i.test(cond) ? cond
    : /^(excellent|very good|good|fair|mint|near mint|like new)\b/i.test(cond) ? `${cond} condition` : `Condition: ${cond}`;
  const details = [variant, variant.toLowerCase().includes(cond.toLowerCase()) ? '' : condText]
    .filter(Boolean).join(' · ');
  const lines = [
    (d as { hook?: string }).hook || name,
    '',
    lede(p),
    '',
    details,
    measurements(p),
    '',
    `${money(d.price)} · 📍 Santa Cruz pickup, or we ship anywhere in the US`,
    `Shop it: thriftyflippaz.com/shop/${d.slug} (link in bio)`,
    '',
    hashtags(p).join(' '),
  ];
  return lines.filter((l, i, a) => !(l === '' && a[i - 1] === '')).join('\n').trim().slice(0, 2200);
}

/** Alt text: plain description with the words people search for. */
export function altText(p: Product): string {
  const d = p.data;
  const s = `${d.title}. ${CATEGORY_LABELS[d.category]} for sale at Thrifty Flippaz, Santa Cruz.${d.condition ? ' ' + d.condition + '.' : ''}`;
  return s.replace(/\.\./g, '.').slice(0, 1000);
}

export function googleCondition(p: Product): 'new' | 'used' {
  return /^new\b/i.test(p.data.condition || '') || /\bNWT\b|new with tags|new in box|NOS\b/i.test(p.data.title) ? 'new' : 'used';
}

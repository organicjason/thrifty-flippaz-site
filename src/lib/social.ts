import type { Product } from './shop';
import { money, CATEGORY_LABELS } from './shop';

export const SITE = 'https://thriftyflippaz.com';

/** First real paragraph of the item write-up, plain text. */
export function lede(p: Product, max = 320): string {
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

const tag = (s: string) => '#' + s.toLowerCase().replace(/&/g, 'and').replace(/[^a-z0-9]/g, '');
const ERA_TAG: [RegExp, string][] = [[/19?20s/, '1920s'], [/19?30s/, '1930s'], [/19?40s/, '1940s'], [/19?50s/, '1950s'], [/19?60s/, '1960s'], [/19?70s/, '1970s'], [/19?80s/, '80svintage'], [/19?90s/, '90svintage'], [/18\d\d/, 'antique']];
const CAT_TAG: Record<string, string[]> = {
  clothes: ['vintageclothing', 'vintagefashion'],
  antiques: ['antiques', 'vintagefinds'],
  coins: ['coincollecting', 'numismatics'],
  stickers: ['vintagestickers', 'stickercollection'],
};
const PLACE_TAGS = ['#santacruz', '#santacruzvintage', '#bayareavintage'];

/**
 * Three layers, 8 tags max: the item (maker, era), the category (2), the place (3), the brand.
 * Specific beats broad; the place tags are what local "near me" searches match.
 */
export function hashtags(p: Product): string[] {
  const d = p.data;
  const item: string[] = [];
  const maker = (d.maker || '').split(/[,;(]/)[0].replace(/\b(Inc|Ltd|Co|Corp|LLC)\.?\b/gi, '').trim();
  if (maker && maker.length <= 24 && !/unknown|unbranded|unmarked|various|mixed/i.test(maker)) item.push(tag(maker));
  const era = ERA_TAG.find(([re]) => re.test(d.era || ''));
  if (era) item.push('#' + era[1]);
  const cat = (CAT_TAG[d.category] ?? []).map((t) => '#' + t);
  return [...new Set([...item, ...cat, ...PLACE_TAGS, '#thriftyflippaz'])].slice(0, 8);
}

/** Instagram caption. The first line is the search headline: what someone would type into Google. */
export function caption(p: Product): string {
  const d = p.data;
  const facts = [d.maker, d.era, d.keyMarks].filter((x) => x && !/unknown|not stated/i.test(x)).join(' · ');
  const lines = [
    `${d.title} — for sale in Santa Cruz, CA — ${money(d.price)}`,
    '',
    lede(p),
    '',
    d.condition ? `Condition: ${d.condition}` : '',
    facts,
    '',
    `Shop it: thriftyflippaz.com/shop/${d.slug} (link in bio)`,
    'Local pickup in Santa Cruz · ships anywhere in the US',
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

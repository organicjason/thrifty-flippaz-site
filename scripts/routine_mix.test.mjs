import { test } from 'node:test';
import assert from 'node:assert/strict';
import { routineMix } from '../src/lib/routineMix.mjs';
const item = (id, category) => ({ id, category });
const ids = (q, posted) => routineMix(q, posted).map(x => x.id);
const c = item('coin','coins'), s = item('sticker','stickers');
const a = item('coat','clothes'), b = item('desk','antiques'), d = item('guide','guide');
const e = item('sale','sold'), f = item('local','sales'), g = item('jacket','clothes');
test('hold all small merchandise when no other subjects remain', () => {
  assert.deepEqual(ids([c,s]), []);
  assert.deepEqual(ids([c,a,s,b]), ['coat','desk']);
});
test('scheduled but undelivered posts cannot unlock small inventory', () => {
  assert.deepEqual(ids([c,s,a,b,d,e,f,g,item('coin2','coins')]), ['coat','desk','guide','sale','local','jacket']);
});
test('credit verified recent distinct non-small receipts, not attempted posts', () => {
  const posted = { x: {category:'guide',media_id:'1',at:1}, y:{category:'clothes',fb_id:'2',fb_published_at:2}, z:{category:'sold',media_id:'3',at:3}, w:{category:'coins',attempt_at:4} };
  assert.deepEqual(ids([c,s,a,b,d,e,f,g],posted), ['coin','coat','desk','guide','sale','local','jacket']);
  posted.w = {category:'coins',media_id:'4',at:4};
  assert.deepEqual(ids([c,s],posted), []);
});
test('retain prior receipts for companion delivery; they do not unlock new subjects', () => {
  const posted = { coin: {category:'coins',media_id:'1',at:1}, coat:{category:'clothes',media_id:'2',at:2} };
  assert.deepEqual(ids([c,a,s,b],posted), ['coin','coat','desk']);
});
test('an unordered Facebook-only small receipt blocks the next small subject', () => {
  const token = item('token','coins');
  const posted = {
    x:{category:'guide',media_id:'1',at:1},
    y:{category:'clothes',fb_id:'2',fb_published_at:2},
    z:{category:'sold',media_id:'3',at:3},
    sticker:{category:'stickers',fb_id:'4'},
  };
  assert.deepEqual(ids([s,token],posted), ['sticker']);
  posted.sticker.fb_published_at = 4;
  assert.deepEqual(ids([s,token],posted), ['sticker']);
  Object.assign(posted, {
    laterGuide:{category:'guide',media_id:'5',at:5},
    laterCoat:{category:'clothes',media_id:'6',at:6},
    laterSale:{category:'sold',media_id:'7',at:7},
  });
  assert.deepEqual(ids([s,token],posted), ['sticker','token']);
});
test('unknown latest category and successful small reposts block credit', () => {
  const posted = { x:{category:'guide',media_id:'1',at:1}, y:{category:'clothes',fb_id:'2',fb_published_at:2}, z:{category:'sold',media_id:'3',at:3}, w:{fb_id:'4',fb_published_at:4} };
  assert.deepEqual(ids([c],posted), []);
  delete posted.w;
  posted.old = { category:'stickers',media_id:'m',at:0.5,reposts:[{at:5,fb_id:'r'}] };
  assert.deepEqual(ids([c],posted), []);
});
test('duplicate queued subjects cannot earn more credit', () => {
  assert.deepEqual(ids([c,a,a,b,b,s]), ['coat','desk']);
});

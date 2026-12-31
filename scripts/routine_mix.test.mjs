import { test } from 'node:test';
import assert from 'node:assert/strict';
import { routineMix, guideGapAvailable } from '../src/lib/routineMix.mjs';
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

const guides = ['guide-ties','guide-levis','guide-autographs','guide-porcelain'].map(id => item(id,'guide'));
const editorial = item('thrift-smarter-vintage-tees','guide');
const diverseReceipts = {
  coat:{category:'clothes',media_id:'coat-ig',at:10},
  desk:{category:'antiques',fb_id:'desk-fb',fb_published_at:20},
  sale:{category:'sold',media_id:'sale-ig',at:30},
  local:{category:'sales',media_id:'local-ig',at:40},
  'thrift-smarter-vintage-tees':{category:'guide',media_id:'tee-ig',at:50},
};
test('exhausted guide backlog idles rather than becoming the entire queue', () => {
  const posted = Object.fromEntries(Array.from({length:9}, (_,i) => ['guide-old-'+i,{category:'guide',media_id:'ig-'+i,at:100+i}]));
  assert.deepEqual(ids(guides,posted), []);
  assert.deepEqual(ids([...guides,f,editorial],posted), ['local','thrift-smarter-vintage-tees']);
});
test('five verified distinct diverse deliveries unlock exactly one generic guide per snapshot', () => {
  assert.deepEqual(ids(guides,diverseReceipts), ['guide-ties']);
  assert.deepEqual(ids(guides,diverseReceipts), ['guide-ties']); // a rebuild does not consume or recreate credit
  const after = {...diverseReceipts, 'guide-ties':{category:'guide',media_id:'ties-ig',at:60}};
  assert.deepEqual(ids(guides,after), ['guide-ties']); // companion only, never a second new guide
  assert.deepEqual(ids(guides.slice(1),after), []); // removed subject still blocks another
});
test('queued, skipped and attempted diverse subjects cannot unlock a guide', () => {
  const posted = {...diverseReceipts};
  delete posted['thrift-smarter-vintage-tees'];
  posted['attempt-only'] = {category:'clothes',attempt_at:55};
  assert.deepEqual(ids([...guides,editorial,g],posted), ['thrift-smarter-vintage-tees','jacket']);
});
test('generic guides, small merchandise and unknown receipts do not count as diverse credits', () => {
  for (const [id,category] of [['guide-old','guide'],['unknown',''],['small','coins'],['small','stickers']]) {
    const posted = {...diverseReceipts,[id]:{category,media_id:'late-ig',at:45}};
    assert.deepEqual(ids(guides,posted), []);
  }
});
test('unordered guide receipt retains companion but holds all new guide cards', () => {
  const posted = {...diverseReceipts,'guide-ties':{category:'guide',fb_id:'ties-fb'}};
  assert.deepEqual(ids(guides,posted), ['guide-ties']);
  posted['guide-ties'].fb_published_at = 1;
  assert.deepEqual(ids(guides,posted), ['guide-ties','guide-levis']);
});
test('unordered Facebook-only small receipt retains companion and holds generic guides', () => {
  for (const low of [item('coin','coins'),item('sticker','stickers')]) {
    const posted = {...diverseReceipts,[low.id]:{category:low.category,fb_id:low.id+'-fb'}};
    assert.deepEqual(ids([low,...guides],posted), [low.id]);
    posted[low.id].fb_published_at = 1;
    assert.deepEqual(ids([low,...guides],posted), [low.id,'guide-ties']);
  }
});
test('duplicate subject and duplicate destination timestamps cannot earn five guide credits', () => {
  const posted = {...diverseReceipts};
  delete posted.desk;
  posted.coat = {...posted.coat,fb_id:'coat-fb',fb_published_at:52,reposts:[{media_id:'repost-ig',at:55}]};
  assert.deepEqual(ids(guides,posted), []);
});
test('complete five more diverse subjects after a guide restores one guide slot', () => {
  const after = {...diverseReceipts,'guide-ties':{category:'guide',media_id:'ties-ig',at:60}};
  for (let i=1;i<=5;i++) after['new-'+i] = {category:'clothes',media_id:'new-ig-'+i,at:60+i};
  assert.deepEqual(ids(guides,after), ['guide-ties','guide-levis']);
});

test('one snapshot cannot spend both the small-item and generic-guide budgets', () => {
  assert.deepEqual(ids([...guides,c,s],diverseReceipts), ['guide-ties']);
  assert.deepEqual(ids([c,s,...guides],diverseReceipts), ['coin']);
});


test('a destination never spends the other destination’s guide credit', () => {
  const posted = Object.fromEntries(Array.from({length:5}, (_,i) => ['different-'+i,{category:'clothes',media_id:'ig-'+i,at:10+i}]));
  assert.equal(guideGapAvailable(posted,'instagram'),true);
  assert.equal(guideGapAvailable(posted,'facebook'),false);
  for (const rec of Object.values(posted)) { rec.fb_id = rec.media_id+'-fb'; rec.fb_published_at=rec.at; }
  assert.equal(guideGapAvailable(posted,'facebook'),true);
  posted['guide-fresh']={category:'guide',media_id:'new-guide',at:30};
  assert.equal(guideGapAvailable(posted,'instagram'),false);
  assert.equal(guideGapAvailable(posted,'facebook'),true);
  posted['guide-fresh'].fb_id='new-guide-fb';posted['guide-fresh'].fb_published_at=30;
  assert.equal(guideGapAvailable(posted,'facebook'),false);
});
test('nine historical cards and an educational carousel do not unlock more text cards', () => {
  const posted = Object.fromEntries(Array.from({length:9}, (_,i) => ['guide-old-'+i,{category:'guide',media_id:'ig-'+i,fb_id:'fb-'+i,at:10+i}]));
  posted['walthour-educational']={category:'guide',media_id:'walthour',at:30};
  assert.equal(guideGapAvailable(posted,'instagram'),false);
  assert.equal(guideGapAvailable(posted,'facebook'),false);
});
test('unordered destination guide and missing ledger never open a slot', () => {
  const posted = Object.fromEntries(Array.from({length:5}, (_,i) => ['different-'+i,{category:'clothes',fb_id:'fb-'+i,fb_published_at:10+i}]));
  posted['guide-old']={fb_id:'receipt-without-time'};
  assert.equal(guideGapAvailable(posted,'facebook'),false);
  assert.equal(guideGapAvailable(null,'instagram'),false);
});
test('known old sale and comps IDs without timestamps earn no credit but cannot poison every future guide slot', () => {
  const posted = {
    'sold-prices-collectible-sewing-thimbles-lot': {fb_id:'old-comp'},
    'sold-collectible-sewing-thimbles-lot': {fb_id:'old-sale'},
  };
  assert.equal(guideGapAvailable(posted,'facebook'),false);
  for(let i=0;i<5;i++) posted['diverse-'+i]={category:'clothes',fb_id:'new-'+i,fb_published_at:100+i};
  assert.equal(guideGapAvailable(posted,'facebook'),true);
  assert.deepEqual(ids(guides,posted),['guide-ties']);
});

test('known historical sold receipt repairs only the guide budget, not the existing small-item gate',()=>{
 const posted={...diverseReceipts,'sold-old':{fb_id:'unordered-before'}};
 assert.deepEqual(ids([c,...guides],posted),['guide-ties']);
});

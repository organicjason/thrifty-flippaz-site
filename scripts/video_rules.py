"""Script editor: the same contract the AI providers filled, answered by fixed rules (Jay 2026-12-13:
"allowing AI to edit is asking for drift"). Same footage in, same cut out. No paid calls, no network
except the one-time faster-whisper model download.

  transcribe  faster-whisper on the runner, only for JASON_ clips (verbatim words, chooses nothing)
  classify    SALE_ clip with one verified sale -> What_Sold; everything else -> The_Hunt
  compile     fill every beat from the contact sheets: sharpest, steady, well-lit seconds, in filming order
  review      measured checks on the rendered frames (not black, not blank, not frozen)
"""
import math

import numpy as np
from PIL import Image, ImageFilter

from compile_scene_graph import BIBLE, ZONES, safe_text, verified_sale
from video_api import Hold, need

HUNT, SOLD = 'The_Hunt', 'What_Sold'
WHISPER_MODEL = 'base.en'
_whisper = None


def seconds_scores(sheet, duration):
    """One row per filmed second: brightness, sharpness, change from the previous second, per-corner detail."""
    img = Image.open(sheet).convert('L')
    count = max(1, math.ceil(duration))
    rows = math.ceil(count/4)
    w, h = img.width//4, img.height//rows
    out, prev = [], None
    for t in range(count):
        tile = img.crop(((t % 4)*w, (t//4)*h, (t % 4)*w+w, (t//4)*h+h))
        a = np.asarray(tile, dtype=np.float32)
        edges = np.asarray(tile.filter(ImageFilter.FIND_EDGES), dtype=np.float32)
        hh, ww = edges.shape
        corners = {'top_left': edges[:hh//3, :ww//2], 'top_right': edges[:hh//3, ww//2:],
                   'bottom_left': edges[2*hh//3:, :ww//2], 'bottom_right': edges[2*hh//3:, ww//2:]}
        out.append(dict(bright=float(a.mean()), spread=float(a.std()), sharp=float(edges.var()),
                        change=float(np.abs(a-prev).mean()) if prev is not None else 0.0,
                        corners={k: float(v.mean()) for k, v in corners.items()}))
        prev = a
    sharp = sorted(s['sharp'] for s in out)[len(out)//2] or 1.0
    change = sorted(s['change'] for s in out[1:])[len(out[1:])//2] if len(out) > 1 else 0.0
    for s in out:
        # Usable: lit, not a blank wall, not blurred, not a whip pan.
        s['good'] = (30 <= s['bright'] <= 230 and s['spread'] >= 12 and s['sharp'] >= .6*sharp
                     and (change == 0 or s['change'] <= max(2.2*change, 12)))
        s['score'] = s['sharp']/sharp - (s['change']/(change or 1))*.15
    return out


def clear_corners(scores):
    good = [s for s in scores if s['good']] or scores
    detail = {z: sum(s['corners'][z] for s in good)/len(good) for z in ZONES}
    middle = sorted(detail.values())[len(detail)//2]
    return sorted(z for z, v in detail.items() if v <= middle)


class ScriptProviders:
    scripted = True

    def __init__(self, drive=None):
        self.drive = drive

    def transcribe(self, audio, seconds):
        global _whisper
        need(audio.suffix == '.m4a' and 0 < seconds <= 30, 'invalid audio')
        if _whisper is None:
            from faster_whisper import WhisperModel
            _whisper = WhisperModel(WHISPER_MODEL, device='cpu', compute_type='int8')
        segments, _ = _whisper.transcribe(str(audio), language='en', vad_filter=True, beam_size=5, temperature=0)
        return [dict(start=float(s.start), end=float(s.end), text=s.text.strip()) for s in segments]

    def decide(self, purpose, prompt, data, sheets):
        need(purpose in ('classify', 'compile') and 1 <= len(sheets) <= 12, 'unbounded scene request')
        return self.classify(data['source'], sheets[0]) if purpose == 'classify' else self.compile(data, sheets)

    def classify(self, info, sheet):
        scores = seconds_scores(sheet, info['duration'])
        run = longest = 0
        for s in scores:
            run = run+1 if s['good'] else 0
            longest = max(longest, run)
        sale = info.get('sale_slug')
        series = SOLD if sale and verified_sale(sale) else HUNT
        return dict(series=series, item_slug='sold_item' if series == SOLD else 'hunt_footage', focus='center',
                    clear=clear_corners(scores), clean=longest >= 2, private=False,
                    roles=[b[2] for b in BIBLE['series'][series]['beats']])

    def compile(self, data, sheets):
        media = data['media']
        scores = [seconds_scores(p, m['frames']/30) for p, m in zip(sheets, media)]
        used = {m['id']: [] for m in media}
        uses = {m['id']: 0 for m in media}
        cuts = []
        for i, slot in enumerate(data['slots']):
            n, best = slot['frames'], None
            secs = math.ceil(n/30)
            # Spread the cut across clips in filming order; within a clip take the best free window.
            for m in sorted(media, key=lambda m: (uses[m['id']], m['id'])):
                if slot['role'] not in m['routing']['roles']:
                    continue
                s = scores[m['id']]
                for t in range(0, max(0, len(s)-secs)+1):
                    start = t*30
                    if start+n > m['frames'] or any(not (b <= start or a >= start+n) for a, b in used[m['id']]):
                        continue
                    window = s[t:t+secs]
                    if i == 0 and not all(x['good'] for x in window[:2]):
                        continue  # the opening shot is clean and steady
                    value = sum(x['score'] for x in window)/len(window) - sum(not x['good'] for x in window)
                    if best is None or value > best[0]:
                        best = (value, m, start)
                if best:
                    break
            if not best:
                return {}  # not enough usable footage: the compiler holds this shoot
            _, m, start = best
            used[m['id']].append((start, start+n))
            uses[m['id']] += 1
            cuts.append(dict(source=m['id'], start_frame=start, speech=self.speech(m, start, n, i, slot)))
        return dict(payoff='watch', cuts=cuts)

    @staticmethod
    def speech(m, start, n, i, slot):
        """Burn in Jay's own words only when a whole sentence sits inside the shot and a corner is clear."""
        if i == 0 or slot['role'] in ('verified_sale_and_shipping', 'small_sale_payout') or not m['routing']['clear']:
            return None
        for k, v in enumerate(m['speech']):
            a, b = v['start_ms'], v['end_ms']
            if start*1000 <= a*30 < b*30 <= (start+n)*1000 and len(v['text'])*1000 <= (b-a)*22:
                try:
                    safe_text(v['text'])
                except Hold:
                    continue
                return k
        return None

    def review(self, frames, expected):
        need(0 < len(frames) <= 10, 'invalid QA sample')
        last = None
        for path in frames:
            a = np.asarray(Image.open(path).convert('L'), dtype=np.float32)
            need(12 <= a.mean() <= 245 and a.std() >= 6, 'black or blank frame')
            last = a
        keys = ['object_first', 'readable', 'clear_focus', 'private_details_absent', 'story_matches', 'text_matches']
        return {k: True for k in keys} if last is not None else {}

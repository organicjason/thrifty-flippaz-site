"""Offline: what Jay says in a clip reaches the saved record, the index, Studio and its decisions."""
from contextlib import chdir
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parents[1]/'story_history')]
from mobile_bundles import project_index
import source_analysis as S
import video_intake as I
import video_story

TALK, QUIET, SCREEN, OLD = ('1'*64, '2'*64, '3'*64, '4'*64)
SAID = "Got some dope vintage stuff here, I'm on the street outside the storage unit, gonna go look at some more."


class Drive:
    def __init__(self, tmp):
        self.temp, self.saved, self.known, self.library, self.library_audio = Path(tmp), {}, {}, {}, {}
        self.records, self.fail = {}, set()

    def add(self, h, library=False, parts=('audio-00.m4a',), **row):
        folder = f'{I.VAULT}/Unsorted_B_Roll/{h}/'
        self.records[folder+'_index.json'] = dict(dict(sha256=h, md5=h[:32], seconds=8.7, parts=list(parts), label=dict(subject='unknown', private=True)), **row)
        (self.library if library else self.known)[folder+'_index.json'] = {}
        for p in parts:
            (self.library_audio if library else self.known)[folder+p] = {}

    def record(self, path):
        assert path in self.known
        return self.records[path]

    def fetch(self, path, dest):
        assert path in self.known
        if path.split('/')[2] in self.fail: raise I.Hold('drive 503')
        dest.write_bytes(path.encode())
        return dest

    def read_json(self, key): return self.saved.get(key)

    def put_json(self, key, row): self.saved[key] = json.loads(json.dumps(row))


class Recognizer:
    calls = 0
    def transcribe(self, audio, seconds):
        self.calls += 1
        return [dict(start=.4, end=6.2, text=SAID)] if QUIET not in audio.read_text() else []


class Transcripts(unittest.TestCase):
    def run_intake(self, d, ai, **k):
        return I.transcripts(d, ai, {TALK: dict(captured=9)}, lambda: False, **k)

    def test_every_clip_is_heard_once_whatever_its_label(self):
        with tempfile.TemporaryDirectory() as tmp:
            d, ai = Drive(tmp), Recognizer()
            d.add(TALK); d.add(QUIET); d.add(OLD, library=True); d.add(SCREEN, label=dict(subject='screen'))
            eligible = set(d.known)
            self.run_intake(d, ai)
            self.assertEqual({h: r['status'] for h, r in d.transcripts.items()}, {TALK: 'speech', QUIET: 'no_speech', OLD: 'speech'})
            self.assertEqual(d.transcripts[TALK]['segments'][0]['text'], SAID)
            self.assertEqual(set(d.known), eligible)  # an older original did not become usable for cuts
            calls = ai.calls
            self.run_intake(d, ai)
            self.assertEqual(ai.calls, calls)

    def test_a_lost_connection_is_not_silence_and_the_batch_is_bounded(self):
        with tempfile.TemporaryDirectory() as tmp:
            d, ai = Drive(tmp), Recognizer()
            d.add(TALK); d.add(OLD); d.fail = {TALK}
            self.assertEqual(self.run_intake(d, ai), 'transcripts')
            self.assertEqual(set(d.transcripts), {OLD})
            d.fail = set()
            self.run_intake(d, ai, limit=0)
            self.assertNotIn(TALK, d.transcripts)
            self.run_intake(d, ai, limit=1)
            self.assertEqual(d.transcripts[TALK]['status'], 'speech')

    def test_long_clips_are_heard_even_though_they_are_never_cut(self):
        with tempfile.TemporaryDirectory() as tmp:
            d, md5 = Drive(tmp), 'c'*32
            d.phone_queue = {'TF Intake/IMG_1.MOV': {}}
            d.known['TF Intake/IMG_1.MOV'] = dict(Hashes=dict(md5=md5))
            key = f'clips/{md5}/duration-hold-180-v1.json'
            d.known[I.WORK+'/'+key] = {}
            d.fetch = lambda path, dest: (dest.write_bytes(b'long'), dest)[1]
            h = I.hashlib.sha256(b'long').hexdigest()
            d.saved[key] = dict(sha256=h, md5=md5, seconds=200.)
            def tool(name, *args):
                if name == 'ffprobe': return b'{"streams": [{"index": 1}]}'
                Path(args[-1]).write_text('audio')
            with patch.object(I, 'cmd', side_effect=tool):
                self.run_intake(d, Recognizer())
            self.assertEqual((d.transcripts[h]['status'], len(d.transcripts[h]['segments'])), ('speech', 7))
            self.assertEqual(d.transcripts[h]['segments'][-1]['start_ms'], 180400)

    def test_an_unnamed_clip_no_longer_blocks_a_chosen_bundle(self):
        from mobile_bundles import project_report
        memory = dict(labels={TALK: dict(kind='video', private=True, use='review'), QUIET: dict(kind='video', private=True, use='review'),
                              SCREEN: dict(kind='screenshot', private=True, use='review')},
                      transcripts={TALK: dict(status='speech', segments=[video_story.context_segment(SAID, 0, 900)])})
        out = project_report(memory, [TALK, QUIET])
        self.assertIn('storage unit', out[TALK]['description'])
        self.assertIn('Not named yet', out[QUIET]['description'])
        for row in (dict(kind='video', private=True, use='review', subject='rack', description='Held for privacy'),):
            with self.assertRaises(ValueError): project_report(dict(labels={OLD: row}), [OLD])
        with self.assertRaises(ValueError): project_report(memory, [SCREEN])

    def test_the_story_check_counts_what_the_director_saw(self):
        import creative_brief as cb
        plan = dict(story=dict(beats=[dict(beat='b', purpose='x')]), sources_seen=dict(s01='A white sweatshirt with a print.', s02='A loaded cart.'),
                    shots=[dict(src='1.mov', piece='footage', beat='b', at=0, dur=2), dict(src='2.mov', piece='footage', beat='b', at=0, dur=2)],
                    boundaries=[dict(why='The sweatshirt gives way to the haul.')])
        sources = [dict(src='1.mov', description=''), dict(src='2.mov', description='')]
        self.assertEqual(cb.editorial_problems(plan, sources), [])
        plan['boundaries'][0]['why'] = 'It flows nicely into another one.'
        self.assertTrue(cb.editorial_problems(plan, sources))

    def test_the_picture_label_hears_the_words(self):
        import video_rules
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, OPENAI_API_KEY='x'):
            sheet = Path(tmp)/'s.jpg'; sheet.write_bytes(b'x')
            sent = []
            def stop(request, **_): sent.append(json.loads(request.data)); raise OSError('offline')
            for said in (SAID, ''):
                with patch('urllib.request.urlopen', side_effect=stop):
                    with self.assertRaises(Exception): video_rules.ai_label(dict(duration=8.7, said=said), sheet, budget=lambda *_: (lambda *a: None))
        prompts = [m['messages'][0]['content'][0]['text'] for m in sent]
        self.assertIn('dope vintage', prompts[0]); self.assertNotIn('Recorded while filming', prompts[-1])

    def test_the_index_carries_it_even_when_the_label_needs_review(self):
        row = dict(status='speech', segments=[video_story.context_segment(SAID, 400, 6200)])
        memory = dict(labels={TALK: dict(private=True, use='review')}, transcripts={TALK: row})
        out = project_index(memory, {}, [TALK, QUIET])
        self.assertEqual((out[TALK]['status'], out[TALK]['transcript']), ('restricted', row))
        self.assertEqual(out[QUIET]['transcript'], dict(status='not_transcribed', segments=[]))

    def test_studio_reuses_the_saved_words_for_an_ordinary_request(self):
        class Cache:
            store = {}
            def __init__(self, *_): pass
            def read(self, name): return self.store.get(name)
            def write(self, name, row): self.store[name] = row
        with tempfile.TemporaryDirectory() as tmp, chdir(tmp), patch.dict(os.environ), patch.object(S, 'Cache', Cache), \
             patch.object(video_story.subprocess, 'run'), patch.object(video_story, 'owner_context_transcript', side_effect=AssertionError('transcribed twice')):
            os.environ.pop('TF_OWNER_BUNDLE', None)
            Path('media').mkdir(); Path('media/a.mov').write_bytes(b'clip')
            h = I.file_hash(Path('media/a.mov'))
            segments = [video_story.context_segment(SAID, 400, 6200)]
            Path('studio-inputs.json').write_text(json.dumps({'a.mov': dict(sha256=h)}))
            Path('studio-labels.json').write_text(json.dumps(dict(labels={h: dict(subject='unknown')})))
            Path('studio-index-context.json').write_text(json.dumps({'a.mov': dict(source_sha256=h, transcript=dict(status='speech', segments=segments))}))
            video_story.transcribe_staged()
            self.assertEqual(json.loads(Path('media/a.context-transcript.json').read_text()), dict(sha256=h, segments=segments))
            self.assertIn('context', json.loads(Path('studio-speech-references.json').read_text())['a.mov'])

    def test_words_are_a_free_voice_layer_not_a_script(self):
        import creative_brief as cb
        clip = dict(src='a.mov', unattributed_speech_context=[dict(start_ms=400, end_ms=900, text='Little unknown honey hole.')],
                    indexed_context=dict(said_nearby=[dict(minutes_away=-12, text='Round two, getting her done.')]))
        said = cb.spoken_context([clip])
        for part in ('Little unknown honey hole.', '12 min earlier: Round two', 'leave it out', 'not a script', 'still needs the usual evidence'):
            self.assertIn(part, said)
        self.assertEqual(cb.spoken_context([dict(src='b.mov', unattributed_speech_context=[])]), '')

    def test_the_same_outing_lends_its_words_and_other_days_do_not(self):
        line = lambda t: dict(status='speech', segments=[video_story.context_segment(t, 0, 900)])
        memory = dict(labels={}, transcripts={QUIET: line('Round two.'), OLD: line('Another day.')})
        timeline = dict(files={h: dict(sha256=h, captured=c) for h, c in ((TALK, 600), (QUIET, 1200), (OLD, 1300))},
                        days={'2026-12-19': [dict(start=600, end=1200, sources=[TALK, QUIET])], '2026-12-20': [dict(start=1300, end=1300, sources=[OLD])]})
        self.assertEqual(project_index(memory, timeline, [TALK])[TALK]['said_nearby'], [dict(minutes_away=10, text='Round two.')])

    def test_words_change_what_studio_does(self):
        import test_evidence_behavior as T
        quiet, spoken = T.slots(T.clip()), T.slots(T.clip(), speech=[(400, 6200)])
        self.assertTrue(any(s['at'] == 0 and s['ambience'] for s in quiet))
        self.assertFalse(any(s['ambience'] for s in spoken if s['at'] < 6.2))
        self.assertTrue(any(s['at'] <= .4 and s['at']+s['dur'] >= 6.2 for s in spoken))


if __name__ == '__main__':
    unittest.main()

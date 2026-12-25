"""Offline checks: the small label model can suggest, but cannot remove footage. No media, model or network."""
import json
from pathlib import Path
import shutil
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import direct
import evidence
import source_access as A
import video_labels as L
import video_rules as R
import workspace
from video_tools import sensitive_text as T

SHA = 'a'*64


def analysis(seconds=8, sharp=100., cut=(), possible=(), subjects=None, hands=None):
    n = seconds*2
    data = dict(seconds=float(seconds), has_audio=True, scenes=[[0., float(seconds)]], talk=[], dead=[], text=[],
                sharp=dict(series=[sharp]*n), sensitive_text=dict(status='measured', seconds=list(cut), possible=list(possible)),
                subjects=subjects or [dict(at=i/2, detections=[]) for i in range(n)])
    if hands is not None:
        data['perception'] = dict(landmarks=dict(status='measured_candidates', samples=hands), dense=dict(status='not_enabled', samples=[]),
                                  surface_status='no_qualified_patch', surface_regions=[], world=dict(status='not_configured', samples=[]))
    return data


def hand(at_ms, x, y, side='right', confidence=.9):
    return dict(frame=round(at_ms*15/1000), at_ms=at_ms, pose=[], hands=[dict(side=side, confidence=confidence, points=[[x, y]]*21)])


def handling(move=.06, n=6):
    """A jacket at a hand from 0.5 s, both moving right by `move` per sample."""
    subjects = [dict(at=i/2, detections=[dict(label='jacket', confidence=.8, x=.3+move*i, y=.5, w=.3, h=.3)] if i else []) for i in range(16)]
    return subjects, [hand(round(round(i*7.5)*1000/15), .3+move*i, .5) for i in range(1, n)]


VISION = dict(kind='video', subject='rack', use='browsing', private=False, origin='vision', description='A rack of shirts', objects=[],
              duration=8., windows=[dict(start=1, end=3, use='search', evergreen=False)])


class SensitiveText(unittest.TestCase):
    def test_private_numbers_and_addresses(self):
        for line, kind in (('Call 831-555-0142', 'phone'), ('(831) 555 0142', 'phone'), ('+1 831.555.0142', 'phone'), ('call 8315550142', 'phone'),
                           ('4111 1111 1111 1111', 'account'), ('Account No. 00123456789', 'account'), ('1200 Ocean Street', 'address'),
                           ('45 N Main St', 'address')):
            self.assertEqual(T.kinds([line])[0], [kind], line)

    def test_resale_numbers_stay_usable(self):
        for line in ('$12.99', 'RN 54023', 'W34 L32', 'STYLE 501-0115', '100% COTTON', '0 12345 67890 5', '885259 123456', '1967', '50 EAST GERMAN MARK', 'EST. 1889 DETROIT'):
            self.assertEqual(T.kinds([line]), ([], []), line)
        self.assertEqual(T.kinds(['8315550142']), ([], ['phone']))

    def test_neighbor_seconds_and_old_receipts(self):
        self.assertEqual(T.covered([0, 4.0], 5), [0, 1, 3, 4])
        old = T.from_saved_words([dict(at=2.0, words=['831-555-0142'])], 6)
        self.assertEqual((old['status'], old['seconds']), ('saved_words_only', [1, 2, 3]))
        with self.assertRaises(ValueError):
            T.validate(dict(seconds=3., sensitive_text=dict(status='measured', seconds=[3], possible=[])))


    @unittest.skipUnless(shutil.which('tesseract'), 'needs the pinned text reader')
    def test_reader_on_actual_pixels(self):
        import cv2
        import numpy as np
        from video_tools import analyze
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp)/'t.avi')
            out = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*'MJPG'), 15, (640, 360))
            for i in range(15*8):
                frame = np.full((360, 640, 3), 255, np.uint8)
                text = 'CALL 831-555-0142' if 60 <= i < 75 else 'WOOL $12.99'
                cv2.putText(frame, text, (40, 190), cv2.FONT_HERSHEY_SIMPLEX, 1.5, (0, 0, 0), 3, cv2.LINE_AA)
                out.write(frame)
            out.release()
            found = dict(seconds=[], possible=[])
            words = analyze.text_frames(path, 1.0, 1, found)
        self.assertEqual(found, dict(seconds=[4.0], possible=[]))
        self.assertEqual(len(words), 8)


class LabelHasNoVeto(unittest.TestCase):
    answer = dict(sensitive=[5], subject='rack', confidence='low', description='A rack', objects=[], windows=[])

    def test_unsure_label_keeps_only_its_cut_seconds(self):
        held = R.checked_label(self.answer, 8)
        self.assertEqual((held['hold_reason'], held['sensitive_seconds']), ('low confidence', [5]))
        row = L.open_to_measurement(held)
        self.assertIsNone(L.audit_row(row))
        policy = A.open_policy(direct.source_policy(row, 'video'), row, analysis())
        self.assertEqual([(w['start'], w['end']) for w in policy['windows']], [(0., 5), (6, 8.)])

    def test_real_holds_stay(self):
        screen = R.checked_label(dict(self.answer, subject='screen'), 8)
        self.assertIsNone(L.open_to_measurement(screen))
        for reason in ('privacy', 'conflicting labels', 'something new'):
            self.assertIsNone(L.open_to_measurement(dict(L.unknown(), hold_reason=reason)), reason)
        self.assertEqual(L.audit_row(dict(L.unknown(), private=False, kind='video')), 'unknown subject')

    def test_confident_label_becomes_a_suggestion(self):
        policy = A.open_policy(direct.source_policy(VISION, 'video'), VISION, analysis(cut=[4]))
        self.assertEqual([(w['start'], w['end'], w['use']) for w in policy['windows']], [(0., 4, 'review'), (5, 8., 'review'), (1, 3, 'search')])
        reviewed = dict(VISION, origin='reviewed')
        self.assertEqual(A.open_policy(direct.source_policy(reviewed, 'video'), reviewed, analysis()), direct.source_policy(reviewed, 'video'))

    def test_only_flat_frames_are_removed_and_no_measurement_means_no_access(self):
        data = analysis()
        data['sharp']['series'][:2] = [0, 0]
        data['sharp']['series'][8] = 5.  # blurry, still usable
        self.assertEqual(A.measured_ranges(data, []), [(1., 8.)])
        row = L.open_to_measurement({})
        self.assertIsNone(A.open_policy(direct.source_policy(row, 'video'), row, None))

    def source(self, data, row=VISION):
        policy = A.open_policy(direct.source_policy(row, 'video'), row, data)
        return dict(src='a.mov', digest=SHA, kind='video', policy=policy, seconds=8., has_audio=False, capture_order=1, moments=[], description='',
                    technical_analysis=dict(evidence_moments=evidence.moments(data)))

    def test_director_can_cut_outside_the_label_but_never_a_private_second(self):
        src = self.source(analysis(cut=[7]))
        def problems(at, piece='hook', use='review'):
            shot = dict(piece=piece, src='a.mov', at=at, dur=1.25, source_use=use, lines=['One.', 'Two.'])
            return [p for p in direct.validate(dict(shots=[shot]), [src], '', {}) if p.startswith('shot 0')]
        self.assertEqual(problems(4), [])
        self.assertIn('shot 0: covers a cut second', problems(6.25))
        self.assertTrue(any('missing item evidence' in p for p in problems(4, 'tag')))
        self.assertIn('shot 0: outside labeled range', problems(4, use='search'))

    def test_measured_moment_reaches_the_slot_catalog(self):
        subjects, hands = handling()
        src = self.source(analysis(subjects=subjects, hands=hands), L.open_to_measurement({}))
        slots, _, view = direct.owner_slot_catalog([src], {'a.mov': [100.]*16})
        moment = next(m for m in view[0]['moments'] if m['use'] == 'handling_candidate')
        self.assertTrue(any(s['at'] < moment['end'] and s['at']+s['dur'] > moment['start'] for s in slots.values()))
        self.assertFalse(any({'tag', 'reveal'} & set(s['allowed_pieces']) for s in slots.values()))

    def test_comparison_counts_what_the_label_hid(self):
        subjects, hands = handling()
        data = analysis(subjects=subjects, hands=hands)
        inputs, saved = {'a.mov': dict(sha256=SHA)}, {'a.mov': dict(analysis=data)}
        held = A.compare({SHA: L.open_to_measurement({})}, saved, inputs)[0]
        self.assertEqual((held['usable_before'], held['usable_now'], held['moments_visible_before'], held['moments_visible_now']), (0, 8, 0, 1))
        self.assertEqual(A.compare({SHA: VISION}, saved, inputs)[0]['usable_before'], 2)


class SurveyChain(unittest.TestCase):
    """Saved receipt to Director evidence to the sealed handoff check, through the real functions."""
    def run_chain(self, rows):
        import base64
        from contextlib import chdir
        import io
        import os
        from PIL import Image
        import source_analysis as S
        raw = io.BytesIO(); Image.new('RGB', (24, 24), 'white').save(raw, 'JPEG'); raw = raw.getvalue()
        with tempfile.TemporaryDirectory() as tmp, chdir(tmp), patch.dict(os.environ, {'TF_VERIFIED_STAGE': '1'}):
            os.environ.pop('TF_OWNER_BUNDLE', None)
            media, staged, records, labels = Path('media'), {}, {}, {}
            media.mkdir()
            for n, (row, cut) in enumerate(rows):
                name = f'clip{n}.mov'
                (media/name).write_bytes(name.encode())
                staged[name] = dict(id='a'*24, sha256=workspace.digest(media/name))
                data = analysis(cut=cut)
                data['sheet'] = dict(sha256=S.checksum(raw), jpeg=base64.b64encode(raw).decode())
                data = json.loads(json.dumps(data))
                records[name] = dict(S.identity(staged[name], name), claim_id='c', state='COMPLETED', analysis=data, analysis_sha256=S.checksum(S.encoded(data)))
                labels[staged[name]['sha256']] = row
            for file, doc in (('studio-inputs.json', staged), ('studio-analysis.json', records), ('studio-labels.json', dict(version=1, labels=labels)),
                              ('studio-index-context.json', {k: dict(source_sha256=v['sha256']) for k, v in staged.items()}),
                              ('studio-entity-ocr.json', {k: dict(source_sha256=v['sha256']) for k, v in staged.items()})):
                Path(file).write_text(json.dumps(doc))
            sources = direct.survey('media', 'work', L.normalize_rows(labels))[0]
            S.validate_handoff(dict(binding=S.handoff_manifest(media, staged), evidence=sources), media, staged)
            return sources

    def test_held_and_labeled_clips_both_arrive_open(self):
        visual = dict(action='browsing', relation='unknown', participants=[], material='unknown')
        labeled = dict(VISION, windows=[dict(VISION['windows'][0], visual_candidate=visual)])
        held = L.open_to_measurement(dict(L.unknown(), hold_reason='low confidence', sensitive_seconds=[2]))
        sources = self.run_chain([(labeled, []), (held, [5])])
        self.assertEqual([[(w['start'], w['end'], w['use']) for w in s['policy']['windows']] for s in sources],
                         [[(0, 8, 'review'), (1, 3, 'search')], [(0, 2, 'review'), (3, 5, 'review'), (6, 8, 'review')]])
        self.assertEqual(sources[1]['policy']['sensitive_seconds'], [2, 5])

    def test_reviewed_ranges_are_untouched(self):
        self.assertEqual(self.run_chain([(dict(VISION, origin='reviewed'), [])])[0]['policy']['windows'], VISION['windows'])


class Intake(unittest.TestCase):
    def ids(self, pending=None, records=None, phone=None):
        files, known = {}, {}
        for path, doc in dict(records or {}, **({'pending/'+'b'*32+'.json': pending} if pending else {})).items():
            known['02_INDEXED_VAULT/_pipeline/'+path] = dict(Size=100)
            files[path] = doc
        entries = []
        if phone:
            entries.append(dict(ID='C'*24, Path='TF-Intake-Labels-20261225.json', Size=100))
            files['TF-Intake-Labels-20261225.json'] = dict(version=1, labels={SHA: phone})
        def reader(_, key, *args):
            return json.dumps(files[next(k for k in files if key.endswith(k))])
        return workspace.intake_ids(inventory=SimpleNamespace(source='test:', entries=entries, known=known, library={}), reader=reader)[1:]

    def pending(self, label, private=True):
        return dict(sha256=SHA, label=label, routing=dict(private=private))

    def test_model_only_holds_open_and_others_block(self):
        for label in ({}, L.unknown(), dict(L.unknown(), hold_reason='low confidence'), dict(L.unknown(), hold_reason='refusal or incomplete')):
            labels, blocked = self.ids(self.pending(label))
            self.assertTrue(L.measured_row(labels[SHA])); self.assertNotIn(SHA, blocked)
        for label in (dict(L.unknown(), hold_reason='privacy'), dict(L.unknown(), hold_reason='conflicting labels'), dict(VISION, private=True)):
            labels, blocked = self.ids(self.pending(label))
            self.assertIn(SHA, blocked)

    def test_confident_label_without_ranges_is_not_lost(self):
        label = {k: v for k, v in VISION.items() if k not in ('windows', 'duration')}
        labels, blocked = self.ids(self.pending(dict(label, subject='storage', use='storage'), private=False))
        self.assertEqual(labels[SHA]['subject'], 'storage'); self.assertNotIn(SHA, blocked)

    def test_interrupted_label_and_wrong_source(self):
        key = 'labels/attempt-v3/'+SHA+'.json'
        labels, blocked = self.ids(records={key: dict(source=SHA)})
        self.assertTrue(L.measured_row(labels[SHA])); self.assertNotIn(SHA, blocked)
        self.assertIn(SHA, self.ids(records={key: dict(source='c'*64)})[1])

    def test_reviewed_label_and_test_exclusion_win(self):
        reviewed = dict(VISION, origin='reviewed')
        labels, blocked = self.ids(self.pending({}), phone=reviewed)
        self.assertEqual(labels[SHA]['origin'], 'reviewed'); self.assertNotIn(SHA, blocked)
        note = {'editorial-notes-20261225-01.json': dict(notes={SHA: dict(purpose='exclude_test')})}
        self.assertIn(SHA, self.ids(self.pending({}), records=note)[1])
        self.assertIn(SHA, self.ids(self.pending({}), phone=dict(VISION, private=True))[1])


class Evidence(unittest.TestCase):
    def data(self, **k):
        subjects, hands = handling(**k)
        return analysis(subjects=subjects, hands=hands)

    def test_two_signals_make_a_candidate_with_proof(self):
        found = evidence.moments(self.data())
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]['signals'], ['fingertips_in_object_box', 'hand_and_object_move_together'])
        self.assertEqual(found[0]['status'], 'combined_measurements_not_verified_action')

    def test_one_signal_is_a_question_not_a_moment(self):
        data = self.data(move=0)
        self.assertEqual(evidence.moments(data), [])
        self.assertEqual([q['reason'] for q in evidence.questions(data, {})], ['one_signal_only'])

    def test_no_bridge_over_a_cut_a_gap_or_a_weak_hand(self):
        cut = self.data(n=4); cut['scenes'] = [[0., .9], [.9, 1.3], [1.3, 8.]]
        gap = self.data(n=6); gap['perception']['landmarks']['samples'] = gap['perception']['landmarks']['samples'][::3]
        weak = self.data()
        for s in weak['perception']['landmarks']['samples']: s['hands'][0]['confidence'] = .4
        for data in (cut, gap, weak, analysis()):
            self.assertEqual(evidence.moments(data), [])

    def test_disagreements_become_narrow_questions(self):
        silent = evidence.questions(self.data(), dict(VISION, windows=[dict(start=6, end=8, use='search', evergreen=False)]))
        self.assertEqual(silent[0]['reason'], 'instruments_see_handling_label_does_not')
        visual = dict(action='holding', relation='unknown', participants=[], material='unknown')
        data = analysis(hands=[dict(frame=15, at_ms=1000, hands=[], pose=[])])
        asked = evidence.questions(data, dict(VISION, windows=[dict(VISION['windows'][0], visual_candidate=visual)]), [6])
        self.assertEqual([q['reason'] for q in asked], ['label_says_handling_no_hand_measured', 'possible_phone_number'])


if __name__ == '__main__':
    unittest.main()

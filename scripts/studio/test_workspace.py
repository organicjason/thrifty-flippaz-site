"""Offline tests. Run with python3 -m unittest discover -s scripts/studio."""
import tempfile
import json
import os
import shutil
from types import SimpleNamespace
from pathlib import Path
import unittest
from unittest.mock import patch

import workspace as w


class TestWorkspace(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.ids = ['a' * 24, 'b' * 24]

    @staticmethod
    def download(key, directory):
        path = directory / 'source.MOV'
        path.write_text(key)
        return path

    def build(self):
        with patch.object(w, 'fetch', self.download):
            mapping = w.stage(self.ids, self.root / 'media')
        plan = {'shots': [{'src': name} for name in mapping]}
        w.attach(plan, mapping, Path(__file__))
        return plan

    def test_same_names_resume_after_rename(self):
        plan = self.build()
        media = self.root / 'next'
        media.mkdir()
        self.assertEqual(w.names(plan), ['002_source.MOV', 'source.MOV'])
        with patch.object(w, 'fetch', self.download):
            w.restore(plan, media)
        self.assertEqual([p.read_text() for p in sorted(media.iterdir())], self.ids[::-1])
        with patch.object(w, 'fetch', side_effect=AssertionError('unnecessary download')):
            w.restore(plan, media)

    def test_changed_file(self):
        plan = self.build()
        (self.root / 'media/source.MOV').write_text('changed')
        with self.assertRaisesRegex(ValueError, 'Local source changed'):
            w.restore(plan, self.root / 'media')

    def test_wrong_revision_and_old_plan(self):
        plan = self.build()
        plan['studio']['renderer'] = {}
        with self.assertRaisesRegex(ValueError, 'Renderer'):
            w.restore(plan, self.root)
        with self.assertRaisesRegex(ValueError, 'Legacy'):
            w.restore({'shots': []}, self.root)

    def test_unknown_file(self):
        with self.assertRaisesRegex(ValueError, 'unstaged'):
            w.attach({'shots': [{'src': 'missing.mov'}]}, {}, self.root)
        with self.assertRaisesRegex(ValueError, 'filename'):
            w.names({'shots': [{'src': '../file'}]})


class TestStillHandoff(unittest.TestCase):
    def test_allowlist_and_valid_reviewed_phone_photo(self):
        sha='a'*64
        label=dict(kind='photo',subject='object',use='inspection',private=False,
                   description='A label on the object',objects=[])
        doc=json.dumps(dict(version=1,labels={sha:label}))
        entries=[dict(ID='A'*24,Path='photo.HEIC',Hashes={'md5':'a'*32}),
                 dict(ID='B'*24,Path='clip.MOV',Hashes={'md5':'b'*32}),
                 dict(ID='C'*24,Path='TF-Intake-Labels-20261219.json',Size=len(doc))]
        inventory=SimpleNamespace(source='test:',entries=entries,known={},library={})
        allowed,labels,blocked=w.intake_ids(inventory=inventory,reader=lambda *_:doc)
        self.assertEqual(set(allowed),{'A'*24,'B'*24})
        self.assertEqual(labels[sha],label)
        self.assertNotIn(sha,blocked)

    def test_conversion_uses_original_identity_and_replays(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);media=root/'media';media.mkdir()
            original=root/'photo.HEIC';original.write_bytes(b'original still')
            shutil.copyfile(original,media/original.name)
            clip=media/'clip.MOV';clip.write_bytes(b'original video')
            sha=w.digest(original)
            records={original.name:dict(id='A'*24,sha256=sha),
                     clip.name:dict(id='B'*24,sha256=w.digest(clip))}
            def convert(src,dst,suffix):
                self.assertEqual(src.read_bytes(),b'original still')
                self.assertEqual(suffix,'.heic')
                dst.write_bytes(b'working jpeg')
            def fetch(_,directory):
                dst=directory/original.name;shutil.copyfile(original,dst);return dst
            with patch.object(w,'convert_still',side_effect=convert),patch.object(w.shutil,'which',return_value='/usr/bin/converter'):
                mapped=w.prepare_working_media(records,media)
                self.assertEqual(list(mapped),['photo.jpg','clip.MOV'])
                self.assertEqual(w.verified_source_digest(media/'photo.jpg',mapped['photo.jpg']),sha)
                self.assertEqual(mapped['clip.MOV'],records['clip.MOV'])
                plan=dict(shots=[dict(src='photo.jpg')],studio=dict(sources=mapped))
                other=root/'replay';other.mkdir()
                with patch.object(w,'fetch',side_effect=fetch):
                    w.restore_sources(plan,other)
                self.assertEqual((other/'photo.jpg').read_bytes(),(media/'photo.jpg').read_bytes())
                (media/'photo.jpg').write_bytes(b'changed')
                with self.assertRaisesRegex(ValueError,'working media changed'):
                    w.verified_source_digest(media/'photo.jpg',mapped['photo.jpg'])
            self.assertEqual(w.digest(original),sha)

    def test_unsupported_or_missing_converter_fails_closed(self):
        with self.assertRaisesRegex(ValueError,'Unsupported'):
            w.check_format('photo.dng')
        with patch.object(w.shutil,'which',return_value=None):
            with self.assertRaisesRegex(ValueError,'converter unavailable'):
                w.check_format('photo.heic')
            w.check_format('clip.mov')


class TestDelivery(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out=Path(tmp.name)
        (self.out/"reel.mp4").write_bytes(b"test mp4")
        (self.out/"plan.json").write_text("{}")
        (self.out/"receipt.json").write_text(json.dumps(dict(version=1,review_only=True,run_id="123",
            qa=dict(technical_checks=True,editorial_approval=None),
            sha256=w.digest(self.out/"reel.mp4"),plan_sha256=w.digest(self.out/"plan.json"))))
        self.name="studio-bundle-"+"a"*64
        self.saved={}
        self.calls=[]
        self.fail_suffix=None
        self.env=patch.dict(os.environ,{"GITHUB_RUN_ID":"123"})
        self.env.start()
        self.addCleanup(self.env.stop)

    def names(self,folder):
        return [key.rsplit("/",1)[1] for key in self.saved if key.rsplit("/",1)[0]==folder]

    def drive(self,*args):
        self.calls.append(args[0])
        if args[0]=="copyto":
            if args[2].endswith(self.fail_suffix or "not-a-suffix"):
                raise OSError("failed upload")
            self.saved[args[2]]=Path(args[1])
        elif args[0]=="deletefile":
            self.saved.pop(args[1])
        else:
            self.fail("unexpected command")

    def digest(self,path):
        return w.digest(self.saved[path])

    def delivery(self):
        with patch.object(w,"remote_names",self.names),patch.object(w,"drive_command",self.drive),patch.object(w,"remote_digest",self.digest):
            w.deliver_preview(self.out,self.name)

    def test_delivery_verified_and_receipt_last(self):
        self.delivery()
        self.assertEqual(len(self.saved),3)
        self.assertTrue(list(self.saved)[-1].endswith("/review/"+self.name+".json"))
        self.assertEqual(self.calls,["copyto"]*3)
        with self.assertRaisesRegex(ValueError,"DESTINATION_EXISTS"):
            self.delivery()
        self.assertEqual(self.calls,["copyto"]*3)

    def test_delivery_discards_only_owned_partial(self):
        other=w.STUDIO_STORE+"/previews/other.mp4"
        self.saved[other]=self.out/"reel.mp4"
        self.fail_suffix=".plan.json"
        with self.assertRaisesRegex(ValueError,"DELIVERY_FAILED_DISCARDED"):
            self.delivery()
        self.assertEqual(set(self.saved),{other})
        self.assertEqual(self.calls,["copyto","copyto","deletefile"])

    def test_delivery_rejects_uncertain_sealed_input_without_transfer(self):
        (self.out/"reel.mp4").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError,"UNVERIFIED_SEALED_ARTIFACT"):
            self.delivery()
        self.assertEqual(self.calls,[])
        self.assertEqual(self.saved,{})


    def test_delivery_does_not_delete_unverified_bytes(self):
        original=self.digest
        with patch.object(self,"digest",side_effect=lambda remote: "0"*64 if remote.endswith(".plan.json") else original(remote)):
            with self.assertRaisesRegex(ValueError,"DELIVERY_FAILED_CLEANUP_UNVERIFIED"):
                self.delivery()
        self.assertEqual(len(self.saved),1)
        self.assertTrue(next(iter(self.saved)).endswith(".plan.json"))
        self.assertNotIn("receipt.json",next(iter(self.saved)))

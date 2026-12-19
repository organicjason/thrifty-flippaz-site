"""No model, Google Drive, public upload, repository write or credential needed."""
import copy
import json
import os
from pathlib import Path
import shutil
import tempfile
import time
import unittest
from unittest.mock import patch

import video_api
import video_intake as ingest
import render_video
from compile_scene_graph import BIBLE, ZONES, compile_graph, profile_for, slots, safe_text, select_profile
from video_api import Hold, file_hash, need


class Fixture:
    def __init__(self):
        self.calls = []
        self.series = 'Empty_Handed'

    def transcribe(self,audio,seconds):
        self.calls.append('speech')
        assert audio.suffix=='.m4a' and audio.stat().st_size<=250000
        return [dict(start=16.4,end=19.7,text='Test caption')] if seconds>=20 else []

    def decide(self,purpose,prompt,data,sheets):
        self.calls.append(purpose)
        assert all(f.suffix=='.jpg' and f.stat().st_size<=300000 for f in sheets)
        if purpose=='classify':
            return dict(series=self.series,item_slug='fixture_only',focus='top_left',clear=['bottom_right'],
                        clean=True,private=False,roles=[b[2] for b in BIBLE['series'][self.series]['beats']])
        return dict(payoff='watch',cuts=[dict(source=0,start_frame=s['at'],speech=0 if s['at']==480 else None)
                                         for s in data['slots']])

    def review(self,frames,expected):
        self.calls.append('qa')
        assert len(frames)==len(expected) and expected[0]['text'] is None
        assert all(f.suffix=='.jpg' for f in frames)
        return {'fixture_only':True}


class Video(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.root = Path(self.scratch.name)
        self.drive = self.root/'drive'
        for d in [ingest.RAW,ingest.GOLD,ingest.READY,ingest.VAULT]:
            (self.drive/d).mkdir(parents=True)
        self.ai = Fixture()

    def scan(self,mode):
        with tempfile.TemporaryDirectory() as tmp:
            return ingest.sweep(ingest.Drive(Path(tmp),self.drive),mode,self.ai,time.time()+200)

    def test_full_offline(self):
        # Synthetic picture and nonmusical test noise. No user footage or API.
        src = self.drive/ingest.RAW/'JASON_test.MOV'
        bed = self.drive/ingest.GOLD/'vintage_soul_instrumental.m4a'
        render_video.ff('-f','lavfi','-i','testsrc2=s=288x512:r=30:d=20.3','-f','lavfi','-i',
                        'anoisesrc=d=20.3:c=pink:r=48000:a=0.2:s=7','-c:v','libx264','-threads','2','-c:a','aac',str(src))
        render_video.ff('-f','lavfi','-i','anoisesrc=d=22:c=brown:r=48000:a=0.1:s=5','-c:a','aac',str(bed))
        self.assertEqual(self.scan('prepare'),{'prepared':1})
        self.assertTrue(src.exists())
        self.assertFalse(self.ai.calls)
        with patch.object(self.ai,'review',side_effect=Hold('vision failed')):
            result = self.scan('process')
        self.assertIn('held: vision failed',result)
        self.assertFalse(list((self.drive/ingest.READY).glob('*.mp4')))
        self.assertFalse(src.exists())
        self.assertEqual(len(list(self.drive.rglob('_index.json'))),1)
        result = self.scan('process')
        self.assertEqual(result.get('ready'),1,result)
        self.assertEqual(self.ai.calls.count('speech'),1)
        self.assertEqual(self.ai.calls.count('classify'),1)
        record = json.loads(next((self.drive/ingest.WORK/'review').glob('*.json')).read_text())
        output = next((self.drive/ingest.READY).glob('*.mp4'))
        self.assertEqual(record['sha256'],file_hash(output))
        self.assertEqual(record['qa']['frames'],600)
        self.assertTrue(all(record['graph']['qa_verification'].values()))
        self.assertEqual(record['graph']['scenes'][-1]['graphic_safe_zone'],'bottom_right')
        self.assertLessEqual(abs(record['qa']['lufs']+14),.6)
        prior = list(self.ai.calls)
        self.assertEqual(self.scan('process'),{'completed':1})
        self.assertEqual(prior,self.ai.calls)
        if os.getenv('TF_TEST_OUTPUT'):
            shutil.copyfile(output,os.environ['TF_TEST_OUTPUT'])

    def test_time_budget_defers_without_cutting(self):
        # #272: past the budget nothing new is ingested or produced; receipts let the next run continue.
        import contextlib, io
        src = self.drive/ingest.RAW/'JASON_budget_SENTINEL.MOV'
        render_video.ff('-f','lavfi','-i','testsrc2=s=288x512:r=30:d=3','-c:v','libx264','-threads','2',str(src))
        err = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stderr(err):
            result = ingest.sweep(ingest.Drive(Path(tmp),self.drive),'process',self.ai,time.time()+200,budget=0)
        self.assertEqual(result,{'deferred: time budget':1})
        self.assertTrue(src.exists())
        self.assertFalse(list(self.drive.rglob('_index.json')))
        self.assertFalse(list((self.drive/ingest.READY).glob('*.mp4')))
        self.assertIn('[intake] stopped at time budget',err.getvalue())
        self.assertNotIn('SENTINEL',err.getvalue())

    def test_budget_checked_before_delivery_and_holds_summed(self):
        # Codex on a0095c8: an indexed clip awaiting delivery must not be produced past the budget,
        # and two distinct holds must count as held=2 in the public heartbeat.
        import contextlib, io
        src = self.drive/ingest.RAW/'JASON_retry.MOV'
        render_video.ff('-f','lavfi','-i','testsrc2=s=288x512:r=30:d=20.3','-f','lavfi','-i',
                        'anoisesrc=d=20.3:c=pink:r=48000:a=0.2:s=7','-c:v','libx264','-threads','2','-c:a','aac',str(src))
        render_video.ff('-f','lavfi','-i','anoisesrc=d=22:c=brown:r=48000:a=0.1:s=5','-c:a','aac',
                        str(self.drive/ingest.GOLD/'vintage_soul_instrumental.m4a'))
        with patch.object(ingest,'deliver',side_effect=Hold('interrupted')):
            self.scan('process')                                   # indexed, delivery interrupted
        self.assertEqual(len(list(self.drive.rglob('_index.json'))),1)
        with patch.object(ingest,'deliver') as spy, tempfile.TemporaryDirectory() as tmp, \
                contextlib.redirect_stderr(io.StringIO()):
            result = ingest.sweep(ingest.Drive(Path(tmp),self.drive),'process',self.ai,time.time()+200,budget=0)
        self.assertEqual(spy.call_count,0)
        self.assertNotIn('ready',result)
        self.assertFalse(list((self.drive/ingest.WORK/'delivered').glob('*.json')) if (self.drive/ingest.WORK/'delivered').exists() else [])
        self.assertEqual(self.scan('process').get('ready'),1)      # a fresh budget finishes it
        for name,d in (('JASON_a_SECRET.MOV',2),('JASON_b_SECRET.MOV',3)):   # distinct bytes
            render_video.ff('-f','lavfi','-i',f'testsrc2=s=288x512:r=30:d={d}','-c:v','libx264','-threads','2',
                            str(self.drive/ingest.RAW/name))
        err = io.StringIO()
        with patch.object(ingest,'ingest',side_effect=[Hold('first reason'),Hold('second reason')]), \
                tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stderr(err):
            ingest.sweep(ingest.Drive(Path(tmp),self.drive),'process',self.ai,time.time()+200,budget=600)
        self.assertIn('"held": 2',err.getvalue())
        self.assertNotIn('reason',err.getvalue())
        self.assertNotIn('SECRET',err.getvalue())

    def test_auth_variants(self):
        for cred in [dict(refresh_token='fixture',provider='rclone'),
                     dict(refresh_token='fixture',client_id='id',client_secret='value')]:
            with patch.dict(os.environ,VIDEO_DRIVE_JSON=json.dumps(cred)), tempfile.TemporaryDirectory() as tmp:
                remote=ingest.Drive(Path(tmp))
                self.assertIn('root_folder_id = '+ingest.ROOT_ID,remote.config.read_text())
                self.assertNotIn('VIDEO_DRIVE_JSON',os.environ)
        with patch.dict(os.environ,VIDEO_DRIVE_JSON=json.dumps(dict(refresh_token='x\n[bad]',provider='rclone'))):
            with self.assertRaises(Hold):
                ingest.Drive(self.root)

    def test_legacy_inputs(self):
        src = self.drive/ingest.VAULT/ingest.BROLL/'day'/'clip'/'phone.MOV'
        src.parent.mkdir(parents=True)
        render_video.ff('-f','lavfi','-i','testsrc2=s=180x320:r=30:d=2','-c:v','libx264',str(src))
        for arch in ingest.ARCHIVES:
            (self.drive/arch).mkdir()
            shutil.copy(src,self.drive/arch/'copy.MOV')
        (self.drive/ingest.ARCHIVES[0]/'photo.jpg').write_bytes(b'ignore')
        self.assertEqual(self.scan('prepare'),{'prepared':1,'duplicate_kept':2})
        self.assertFalse(self.ai.calls)
        # Use an ordinary route to verify the render gate still holds.
        self.ai.series='Empty_Handed'
        self.assertEqual(self.scan('process'),{'indexed':1,'duplicate_kept':2,'candidate':1,'held: short shoot':1})
        self.assertEqual(self.scan('process')['archive_indexed'],1)
        self.assertEqual(self.ai.calls,['classify'])
        self.assertEqual(len(list(self.drive.rglob('*.MOV'))),4)
        self.assertTrue(src.exists())

    def test_phone_original_indexed_in_place(self):
        # #289: an IMG_ name in TF Intake is labelled and indexed where it is. The vault gets the
        # index and contact sheet, never a second copy of the video, and the original stays put.
        src = self.drive/'TF Intake'/'IMG_0001.MOV'
        src.parent.mkdir()
        render_video.ff('-f','lavfi','-i','testsrc2=s=180x320:r=30:d=2','-c:v','libx264',str(src))
        class InPlace(ingest.Drive):
            def inventory(self):
                super().inventory()
                self.in_place = True
                key = 'TF Intake/IMG_0001.MOV'
                self.known[key] = json.loads(self.rc('lsjson',self.remote(key),'--stat','--hash-type','md5'))
                self.phone_queue = {key: self.known[key]}
        def scan():
            with tempfile.TemporaryDirectory() as tmp:
                return ingest.sweep(InPlace(Path(tmp),self.drive),'process',self.ai,time.time()+200)
        first = scan()
        self.assertEqual(first.get('indexed'),1,first)
        self.assertFalse([k for k in first if k.startswith('held')])
        self.assertTrue(src.exists())
        self.assertEqual(list(self.drive.rglob('source.MOV')),[])
        self.assertEqual(len(list((self.drive/ingest.VAULT).rglob('_index.json'))),1)
        self.assertTrue((self.drive/ingest.WORK/'indexed'/(file_hash(src,'md5')+'.json')).exists())
        self.assertEqual(scan().get('duplicate_kept'),1)
        self.assertEqual(self.ai.calls,['classify'])

    def test_long_phone_clip_does_not_block_others_or_repeat_download(self):
        # Real synthetic videos and the local rclone path; no provider or private Drive.
        phone = self.drive/'TF Intake'
        phone.mkdir()
        long = phone/'IMG_0001.MOV'
        short = phone/'IMG_0002.MOV'
        render_video.ff('-f','lavfi','-i','color=c=red:s=64x96:r=1:d=181','-c:v','libx264',str(long))
        render_video.ff('-f','lavfi','-i','testsrc2=s=180x320:r=30:d=2','-c:v','libx264',str(short))
        hashes = {path.name:file_hash(path,'md5') for path in (long,short)}
        fetched = []
        class InPlace(ingest.Drive):
            def inventory(self):
                super().inventory()
                self.in_place=True
                self.phone_queue={}
                for path in (long,short):
                    key = 'TF Intake/'+path.name
                    self.known[key] = json.loads(self.rc('lsjson',self.remote(key),'--stat','--hash-type','md5'))
                    self.phone_queue[key]=self.known[key]
            def fetch(self,key,dest):
                if key.startswith('TF Intake/'):
                    fetched.append(key)
                return super().fetch(key,dest)
        def scan():
            with tempfile.TemporaryDirectory() as tmp:
                return ingest.sweep(InPlace(Path(tmp),self.drive),'process',self.ai,time.time()+200)
        first=scan()
        self.assertEqual(first.get(ingest.LONG_CLIP),1,first)
        self.assertEqual(first.get('indexed'),1,first)
        self.assertFalse([k for k in first if k.startswith('held:')],first)
        cache=self.drive/ingest.WORK/'clips'/hashes[long.name]/'duration-hold-180-v1.json'
        self.assertTrue(cache.exists())
        receipt=json.loads(cache.read_text())
        self.assertEqual(receipt['sha256'],file_hash(long))
        self.assertGreater(receipt['seconds'],180)
        self.assertFalse((self.drive/ingest.WORK/'indexed'/(hashes[long.name]+'.json')).exists())
        self.assertTrue((self.drive/ingest.WORK/'indexed'/(hashes[short.name]+'.json')).exists())
        self.assertTrue(long.exists() and short.exists())
        prior=list(fetched)
        second=scan()
        self.assertEqual(second.get(ingest.LONG_CLIP),1,second)
        self.assertEqual(fetched,prior)  # no second download or extraction
        self.assertEqual(self.ai.calls,['classify'])
        receipt['md5']='0'*32
        cache.write_text(json.dumps(receipt))
        self.assertEqual(scan().get('held: invalid duration deferral receipt'),1)

    def test_first_sweep_screen_is_denied_before_review(self):
        # Codex on ec3b691: a screen indexed in this sweep must be denied before the review
        # selectors run, and a screen-named alias restricts its digest.
        self.scripted_hunt()
        src = self.drive/'TF Intake'/'ScreenRecording_1.MOV'
        src.parent.mkdir()
        render_video.ff('-f','lavfi','-i','testsrc2=s=180x320:r=30:d=2','-c:v','libx264',str(src))
        class InPlace(ingest.Drive):
            def inventory(self):
                super().inventory()
                self.in_place = True
                key = 'TF Intake/ScreenRecording_1.MOV'
                self.known[key] = json.loads(self.rc('lsjson',self.remote(key),'--stat','--hash-type','md5'))
                self.phone_queue = {key: self.known[key]}
        with tempfile.TemporaryDirectory() as tmp:
            d = InPlace(Path(tmp),self.drive)
            ingest.sweep(d,'process',self.ai,time.time()+200)
            self.assertEqual(d.denied, {file_hash(src)})
        from video_timeline import screen_name, camera_name
        self.assertTrue(screen_name('ScreenRecording_12-14-2026 11-11-34_1.mp4'))
        self.assertTrue(screen_name('RPReplay_Final1.MP4'))
        self.assertFalse(camera_name('RPReplay_Final1.MP4'))
        self.assertFalse(screen_name('IMG_0001.MOV'))

    def test_unprocessed_phone_original_is_held_back_from_review(self):
        # Codex on #297: a queued original that is not indexed in this sweep (settling,
        # deferred, failed) stays out of both review selectors by digest.
        self.scripted_hunt()
        src = self.drive/'TF Intake'/'IMG_0009.MOV'
        src.parent.mkdir()
        render_video.ff('-f','lavfi','-i','testsrc2=s=180x320:r=30:d=2','-c:v','libx264',str(src))
        h = file_hash(src)
        class InPlace(ingest.Drive):
            def inventory(self):
                super().inventory()
                self.in_place = True
                key = 'TF Intake/IMG_0009.MOV'
                self.known[key] = dict(json.loads(self.rc('lsjson',self.remote(key),'--stat','--hash-type','md5')),
                                       ID='phone-id')
                self.phone_queue = {key: self.known[key]}
        def timeline(d, work):
            d.phone_labels, d.phone_files = {}, {}
            item = next(iter(d.phone_queue.values()))
            return {h: dict(kind='video', captured=1.0, basis='com.apple.quicktime.creationdate', ids=[item['ID']])}
        with tempfile.TemporaryDirectory() as tmp, patch.object(ingest,'refresh',side_effect=timeline):
            d = InPlace(Path(tmp),self.drive)
            result = ingest.sweep(d,'process',self.ai,time.time())          # uploaded just now: settling
            self.assertEqual(result.get('settling'),1,result)
            self.assertEqual(d.held_back,{h})
        with tempfile.TemporaryDirectory() as tmp, patch.object(ingest,'refresh',side_effect=timeline):
            d = InPlace(Path(tmp),self.drive)
            ingest.sweep(d,'process',self.ai,time.time()+200)
            self.assertEqual(d.held_back,set())                              # indexed: released

    def test_alias_release_follows_the_index_receipt(self):
        # Codex on 575e513: two names with identical bytes. Settled and indexed: both released.
        # Still settling: the seen-only duplicate stays held with its original.
        self.scripted_hunt()
        folder = self.drive/'TF Intake'
        folder.mkdir()
        render_video.ff('-f','lavfi','-i','testsrc2=s=180x320:r=30:d=2','-c:v','libx264',str(folder/'IMG_0010.MOV'))
        shutil.copy(folder/'IMG_0010.MOV', folder/'IMG_0011.MOV')
        h = file_hash(folder/'IMG_0010.MOV')
        class InPlace(ingest.Drive):
            def inventory(self):
                super().inventory()
                self.in_place, self.phone_queue = True, {}
                for n, name in enumerate(('IMG_0010.MOV', 'IMG_0011.MOV')):
                    key = 'TF Intake/'+name
                    self.known[key] = dict(json.loads(self.rc('lsjson',self.remote(key),'--stat','--hash-type','md5')),
                                           ID=f'alias-{n}')
                    self.phone_queue[key] = self.known[key]
        def timeline(d, work):
            d.phone_labels, d.phone_files = {}, {}
            return {h: dict(kind='video', captured=1.0, basis='com.apple.quicktime.creationdate',
                            ids=['alias-0', 'alias-1'])}
        with tempfile.TemporaryDirectory() as tmp, patch.object(ingest,'refresh',side_effect=timeline):
            d = InPlace(Path(tmp),self.drive)
            result = ingest.sweep(d,'process',self.ai,time.time())          # settling
            self.assertEqual(result.get('settling'),1,result)
            self.assertEqual(result.get('duplicate_kept'),1,result)
            self.assertEqual(d.held_back,{h})
        with tempfile.TemporaryDirectory() as tmp, patch.object(ingest,'refresh',side_effect=timeline):
            d = InPlace(Path(tmp),self.drive)
            result = ingest.sweep(d,'process',self.ai,time.time()+200)
            self.assertEqual((result.get('indexed'), result.get('duplicate_kept')), (1, 1), result)
            self.assertEqual(d.held_back,set())

    def test_reviewed_archive(self):
        src = self.drive/ingest.ARCHIVES[0]/'clip.MOV'
        src.parent.mkdir()
        src.write_bytes(b'archived')
        target = self.drive/ingest.READY/'checked.mp4'
        target.write_bytes(b'reviewed')
        h=file_hash(src,'md5')
        receipt=self.drive/ingest.WORK/'archive-delivered'/(h+'.json')
        receipt.parent.mkdir(parents=True)
        receipt.write_text(json.dumps(dict(md5=h,output=ingest.READY+'/checked.mp4',output_md5=file_hash(target,'md5'))))
        self.assertEqual(self.scan('process'),{'archive_delivered':1})
        target.write_bytes(b'changed')
        self.assertEqual(self.scan('process'),{'held: archive delivery changed':1})
        self.assertFalse(self.ai.calls)

    def test_routes(self):
        # The approved Story Bible expanded from nine to seventeen series.
        # Require the existing series without making valid future additions fail.
        required = {
            'Treasure_Acquired','What_Sold','Record_Breaking_Non_Movement',
            'Inside_The_Storage_Unit','Forty_Dollars_Entered_Chat','Empty_Handed',
            'From_The_Same_Box','Morning_Grind','The_Hunt','Still_On_The_Hunt',
            'Unreasonable_Ambition','Lowered_Expectations','Marketing_Genius',
            'Finance_Department','Forgot_I_Bought_That','Procrastination_Dividend',
            'Twenty_Dollar_Come_Up',
        }
        self.assertTrue(required <= BIBLE['series'].keys(), required-BIBLE['series'].keys())
        self.assertEqual([len(BIBLE[k]) for k in ('plots','content_types')],[6,10])
        for route in BIBLE['series'].values():
            for name in route['profiles']:
                timeline=slots(route,profile_for(name))
                self.assertGreaterEqual(timeline[0]['frames'],45)
                self.assertEqual(sum(x['frames'] for x in timeline),round(route['beats'][-1][1]*30))
                self.assertTrue(all(type(x['frames']) is int and type(x['at']) is int for x in timeline))
                self.assertEqual(timeline[0]['at'],0)
                self.assertTrue(all(a['at']+a['frames']==b['at'] for a,b in zip(timeline,timeline[1:])))
        for text in ['123 Main Street','Sold for 75','Contact x@example.com']:
            with self.assertRaises(Hold):
                safe_text(text)

    def test_negative(self):
        sheet=self.root/'test.jpg'
        sheet.write_bytes(b'fixture')
        index=dict(sheet_sha256=file_hash(sheet),owner_audio=True,segments=[dict(start_ms=16400,end_ms=19700,text='Test caption')],
                   sha256='1'*64,media='source.MOV',frames=600,routing=self.ai.decide('classify','',{},[sheet]))
        for k,v in [('owner_audio',False),('frames',30),('sheet_sha256',''),('segments',[]),
                    ('clean',False),('private',True),('clear',['top_left']),('roles',[])]:
            bad=copy.deepcopy(index)
            (bad if k in bad else bad['routing'])[k]=v
            with self.assertRaises(Hold,msg=k):
                compile_graph([bad],[sheet],self.ai)
        with patch.object(self.ai,'decide',return_value={'payoff':'watch','cuts':[],'text':'invention'}):
            with self.assertRaises(Hold):
                compile_graph([index],[sheet],self.ai)

    def test_archetypes(self):
        self.assertEqual(set(BIBLE['profiles']),{'Story_Cut','Proof_Cut'})
        self.assertEqual(set(BIBLE['content_defaults']),set(BIBLE['content_types']))
        for name in ['community','photography_vintage_soul','behind_the_scenes']:
            self.assertEqual(BIBLE['content_defaults'][name],'Story_Cut')
        for name in ['the_find','id_and_value']:
            self.assertEqual(BIBLE['content_defaults'][name],'Proof_Cut')
        route=BIBLE['series']['From_The_Same_Box']
        self.assertEqual(select_profile(route),'Story_Cut')
        self.assertEqual(select_profile(route,'linked-sale'),'Proof_Cut')
        for name,route_id,new_max in [('Proof_Cut','What_Sold',2),('Story_Cut','Empty_Handed',3)]:
            style=profile_for(name)
            route=BIBLE['series'][route_id]
            old=slots(route,style)
            style['cut_rhythm_sec']['max']=new_max
            self.assertNotEqual(old,slots(route,style))
            self.assertNotEqual(style,profile_for(name))

    def test_receipt_and_pin(self):
        sheet=self.root/'sample.jpg'
        sheet.write_bytes(b'sample')
        self.ai.series='What_Sold'
        route=self.ai.decide('classify','',{},[sheet])
        idx=dict(sheet_sha256=file_hash(sheet),owner_audio=False,segments=[],sha256='1'*64,
                 media='source.MOV',frames=750,routing=route)
        with self.assertRaisesRegex(Hold,'missing unique verified sale'):
            compile_graph([idx],[sheet],self.ai)
        idx['sale_slug']='fixture-only'
        style=profile_for('Proof_Cut')
        with patch('compile_scene_graph.verified_sale',return_value='Sold $10 · Shipping unknown'), \
             patch('compile_scene_graph.profile_for',return_value=style):
            first=compile_graph([idx],[sheet],self.ai)
            style['badge_duration_frames']=45
            graph=compile_graph([idx],[sheet],self.ai)
        self.assertNotEqual(first['style_digest'],graph['style_digest'])
        card=next(s for s in graph['scenes'] if s['effect_preset']=='comp_receipt_stack')
        self.assertEqual(card['badge_frames'],45)
        self.assertEqual(graph['style_profile'],'Proof_Cut')
        # Short diagnostic export to verify card entrance, exit and safe area.
        detail=dict(graph['scenes'][1],effect_preset='provenance_pin_drop',callout_pin=[.2,.2])
        graph['scenes']=[graph['scenes'][0],detail,card]
        graph['total_duration_sec']=sum(s['frames'] for s in graph['scenes'])/30
        src,bed,out=[self.root/n for n in ['test.MOV','test.m4a','result.mp4']]
        render_video.ff('-f','lavfi','-i','color=c=navy:s=288x512:r=30:d=6','-c:v','libx264',str(src))
        render_video.ff('-f','lavfi','-i','anoisesrc=d=7:c=brown:r=48000:a=0.1:s=9','-c:a','aac',str(bed))
        with self.assertRaisesRegex(Hold,'template changed'):
            render_video.render(graph,{},bed,out)
        with patch.object(render_video,'profile_for',return_value=style):
            exp=render_video.render(graph,{idx['sha256']:src},bed,out)
        render_video.audit(out,graph,exp,self.ai)
        self.assertGreater(render_video.frame(out,65).getpixel((246,414))[0],110)
        for f in (0,44,90+45,90+65):
            self.assertLess(render_video.frame(out,f).getpixel((900,1410))[0],30)
        self.assertGreater(render_video.frame(out,90+35).getpixel((900,1410))[0],110)
        with self.assertRaisesRegex(Hold,'missing overlay'):
            render_video.audit(out,graph,[],self.ai)
        if os.getenv('TF_TEST_OUTPUT'):
            shutil.copyfile(out,Path(os.environ['TF_TEST_OUTPUT']).with_name('proof-test.mp4'))

    def test_daily_ledger(self):
        state={'openai_daily':{}}
        with patch.object(video_api,'transaction',side_effect=lambda f:f(state)[0]):
            video_api.reserve('a',14_999_999)
            with self.assertRaises(Hold):
                video_api.reserve('b',2)
            video_api.settle('a',100,{'id':1})
            video_api.reserve('b',500)
            with self.assertRaises(Hold):
                video_api.reserve('b',500)
            self.assertEqual(sum(state['openai_daily'].values()),600)

    def test_api_off(self):
        with patch.dict(os.environ,{},clear=True):
            with self.assertRaises(Hold):
                video_api.Providers(None).once(['test'],1,lambda: self.fail('network'))

    def test_grouping(self):
        rows=[dict(captured=t,sha256=str(t),routing=dict(series='Empty_Handed',item_slug=k))
              for t,k in [(1000,'a'),(1001,'b'),(4599,'a'),(8199,'a')]]
        self.assertEqual(sorted(len(x) for x in ingest.groups(rows)),[1,1,2])

    def test_capture_clock(self):
        from video_timeline import still_time, video_time
        from PIL import Image
        exif = Image.Exif()
        exif[306] = '2021:01:01 12:00:00'  # modified later, never a capture clock
        exif[34665] = {36867:'2020:01:01 03:00:00',36881:'-05:00'}
        path = self.root/'screen.png'
        Image.new('RGB',(8,8)).save(path,exif=exif)
        stamp, source = still_time(path)
        self.assertEqual((stamp,source),(1577865600,'exif'))
        self.assertEqual(video_time({'creation_time':'2020-01-01T08:00:01Z',
            'com.apple.quicktime.creationdate':'2020-01-01T00:00:00-0800'})[0],stamp)
        exif[34665] = {36867:'2020:01:01 00:00:00'}
        Image.new('RGB',(8,8)).save(path,exif=exif)
        self.assertEqual(still_time(path),(stamp,'exif_pacific'))
        exif[34665] = {36867:'2020:11:01 01:30:00'}
        Image.new('RGB',(8,8)).save(path,exif=exif)
        self.assertIsNone(still_time(path)[0])
        exif = Image.Exif()
        exif[306] = '2021:01:01 12:00:00'
        Image.new('RGB',(8,8)).save(path,exif=exif)
        self.assertIsNone(still_time(path)[0])
        self.assertIsNone(video_time({})[0])

    def test_activity_grouping(self):
        from video_timeline import blocks, memberships
        start = 1577865600  # Pacific midnight
        labels = {h: dict(captured=start+t) for h,t in
                  [('b',0),('a',0),('evening',-1),('bridge',3500),('next',6900),('split',10500)]}
        labels['bridge'].update(kind='screenshot',private=True)
        labels['none'] = dict(captured=None)
        result=blocks(labels)
        self.assertEqual(result,blocks(dict(reversed(list(labels.items())))))
        self.assertEqual(result['undated'],['none'])
        self.assertEqual(len(result['days']),2)
        self.assertEqual([g['sources'] for g in result['days']['2020-01-01']],
                         [['a','b','bridge','next'],['split']])
        activity={h:(group,labels[h]['captured']) for h,group in memberships(result).items()}
        def clip(h,session=None):
            return dict(sha256=h,captured=labels[h]['captured'],routing=dict(series='The_Hunt'),
                        label=dict(session=session))
        selected=[clip('split'),clip('next'),clip('a'),clip('b','other'),clip('none')]
        batches=list(ingest.groups(selected,activity))
        self.assertIn(['a','next'],[[r['sha256'] for r in g] for g in batches])
        self.assertEqual(sorted(map(len,batches)),[1,1,1,2])
        self.assertEqual(len(list(ingest.groups(selected))),5)

    def test_capture_cache(self):
        from video_timeline import scan_sources, by_digest
        from PIL import Image
        path=self.root/'in.png'
        Image.new('RGB',(2,2)).save(path)
        meta=dict(Path='incoming.png',ID='a',Hashes=dict(md5=file_hash(path,'md5')))
        def fetch(item):
            return Path(shutil.copyfile(path,self.root/'temporary.png'))
        files=scan_sources([meta,dict(meta,ID='b')],{},fetch)
        self.assertEqual(len(files),2)
        self.assertEqual(len(by_digest(files)),1)
        self.assertEqual(scan_sources([meta],files,lambda _:self.fail('refetched')),{'a':files['a']})
        self.assertTrue(path.is_file())
        with self.assertRaises(Hold):
            scan_sources([dict(meta,Hashes=dict(md5='1'*32))],files,fetch)
        self.assertTrue(path.is_file())

    def test_phone_timeline_refresh(self):
        import hashlib
        from types import SimpleNamespace
        from PIL import Image
        import video_timeline as clock
        work=ingest.WORK
        source=self.root/'screen.png'
        img=Image.new('RGB',(8,8))
        exif=Image.Exif()
        exif[34665]={36867:'2020:01:01 09:12:21'}
        img.save(source,exif=exif)
        state={'capture-source.json':{'folder':'fixture'}}
        item=dict(Path='arbitrary.png',ID='phone1',Hashes=dict(md5=file_hash(source,'md5')))
        counts=[]
        def rc(op,src,*args):
            if op=='lsjson':
                self.assertEqual(src,'tf,root_folder_id=fixture:')
                self.assertIn('--drive-skip-shortcuts',args)
                return json.dumps([item])
            self.assertEqual(op,'copyto')
            if src.startswith('tf,'):
                counts.append('read')
                shutil.copyfile(source,args[0])
            else:
                counts.append('write')
                self.assertEqual(args[0],work+'/capture-timeline.json')
                state['capture-timeline.json']=json.loads(Path(src).read_text())
        d=SimpleNamespace(known={},read_json=state.get,rc=rc,temp=self.root,
                          remote=lambda path:path,stat=lambda path:dict(Hashes=dict(
                              md5=file_hash(self.root/'capture-timeline.json','md5'))))
        with self.assertRaises(Hold):
            clock.refresh(d,work)
        with patch.object(clock,'PHONE_ROOT_SHA256',hashlib.sha256(b'fixture').hexdigest()):
            first=clock.refresh(d,work)
            self.assertEqual(first,clock.refresh(d,work))
            self.assertEqual(counts,['read','write'])
            self.assertEqual(first[file_hash(source)]['kind'],'screenshot')
            self.assertIn('2020-01-01',state['capture-timeline.json']['days'])

    def test_review_bounds(self):
        from video_timeline import review_groups
        timeline={k:dict(kind='video',basis='com.apple.quicktime.creationdate',captured=1800000000+i)
                  for i,k in enumerate('abcdef')}
        timeline['c']['kind']='screenshot'
        labels={k:dict(subject='rack',private=False) for k in 'be'}
        def groups():
            return [[h for h,_,_ in batch] for batch in review_groups(
                dict(reversed(list(timeline.items()))),{}, {},labels,{},ingest.WORK)]
        self.assertEqual(groups(),[['b','d','e']])
        for change in [dict(private=True,subject='screen'),dict(subject='road',private=False),
                       dict(session='another',subject='rack',private=False)]:
            labels['d']=change
            self.assertEqual(groups(),[])
        del labels['d']
        timeline['d']['basis']='export'
        self.assertEqual(groups(),[])
        timeline['d']['basis']='com.apple.quicktime.creationdate'
        timeline['e']['captured']+=4000
        self.assertEqual(groups(),[])

    def test_private_context_and_framing(self):
        from PIL import Image,ImageDraw
        from video_rules import sticker_span
        from video_timeline import preceding_context
        timeline={k:dict(captured=1800000000+i) for i,k in enumerate('abcd')}
        phone={k:dict(subject='screen',private=True,use='account_check',description='omit')
               for k in 'ad'}
        self.assertEqual(preceding_context(timeline,phone,{},'c'),
                         [dict(source='a',captured=1800000000,use='account_check',scope='context_only')])
        sheet=Image.new('RGB',(400,360),'gray')
        path=self.root/'sheet.png'
        draw=ImageDraw.Draw(sheet)
        for i in range(2):
            draw.rectangle((i*100+30,225,i*100+67,260),fill='white',outline='red',width=6)
            sheet.save(path)
            self.assertEqual(sticker_span(path,240),None if i==0 else (4,6))

    def test_private_camera_review(self):
        from video_rules import ScriptProviders
        self.ai=ScriptProviders()
        originals={}
        timeline={}
        for i in range(3):
            src=self.root/f'phone-{i}.MOV'
            stamp=f'2020-01-01T12:0{i}:00+0000'
            render_video.ff('-f','lavfi','-i',f'testsrc2=s=288x512:r=30:d={5+i}',
                            '-movflags','use_metadata_tags','-metadata','com.apple.quicktime.creationdate='+stamp,
                            '-c:v','libx264','-threads','2',str(src))
            import video_timeline as clock
            row=clock.metadata(src)
            h=row.pop('sha256')
            originals[h]=str(src)
            timeline[h]=dict(row,ids=[str(i)])
        def refresh(d,work):
            d.phone_files=originals
            d.phone_labels={h:dict(subject='rack',private=False) for h in list(originals)[::2]}
            return timeline
        with patch.object(ingest,'refresh',refresh), patch('video_memory.sample',side_effect=AssertionError):
            report=self.scan('process')
            self.assertEqual(report.get('private draft'),1,report)
            receipt=json.loads(next((self.drive/ingest.WORK/'review').glob('*.json')).read_text())
            clips=receipt['graph']['scenes']
            self.assertEqual([x['sha256'] for x in clips],list(originals))
            self.assertTrue(receipt['graph']['review_only'])
            self.assertEqual(receipt['qa']['frames'],sum(x['frames'] for x in clips))
            self.assertFalse(list((self.drive/ingest.READY).rglob('*')))
            self.assertFalse((self.drive/ingest.WORK/'delivered').exists())
            with patch.object(ingest,'deliver',side_effect=AssertionError):
                self.assertEqual(self.scan('process').get('review verified'),1)
            output,=(self.drive/ingest.WORK/'previews').glob('*.mp4')
            self.assertEqual(file_hash(output),receipt['sha256'])
            output.write_bytes(b'conflict')
            self.assertEqual(self.scan('process').get('held: review changed'),1)

    def test_deadline_inside_matching(self):
        from video_memory import visual_links
        def expired():
            raise TimeoutError()
        with self.assertRaises(TimeoutError):
            visual_links({'a':[], 'b':[]},checkpoint=expired)

    def scripted_hunt(self):
        from video_rules import ScriptProviders
        from video_labels import classify_shot
        self.ai = ScriptProviders()
        def classify(info, sheet):
            return classify_shot(dict(subject='rack',use='browsing',duration=info['duration'],
                description='A clothing rack',private=False,confidence='high',
                windows=[dict(start=0,end=info['duration'],use='search',evergreen=False)]))
        patcher = patch('video_rules.ai_label',side_effect=classify)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_adaptive_hunt(self):
        self.scripted_hunt()
        lengths = [82,90,211,166,44,45]
        for i,n in enumerate(lengths):
            path = self.drive/ingest.RAW/f'part-{i}.MOV'
            render_video.ff('-f','lavfi','-i','testsrc2=s=288x512:r=30',
                            '-frames:v',str(n),'-metadata',f'creation_time=2020-01-01T00:0{i}:00Z',
                            '-c:v','libx264','-threads','2',str(path))
        result = self.scan('process')
        self.assertEqual(result.get('ready'),1,result)
        info = json.loads(next((self.drive/ingest.WORK/'review').glob('*.json')).read_text())
        cuts = info['graph']['scenes']
        self.assertEqual(len(set(c['sha256'] for c in cuts)),6)
        self.assertEqual(info['qa']['frames'],450)
        self.assertGreaterEqual(cuts[0]['frames'],45)
        for n,c in zip(lengths,cuts):
            self.assertLessEqual(c['source_frame']+c['frames'], n)
        self.assertEqual(file_hash(next((self.drive/ingest.WORK/'previews').glob('*.jpg'))),
                         info['preview_sha256'])
        self.assertEqual(self.scan('process'),{'completed':6,'memory':1})
        self.assertEqual(len(list((self.drive/ingest.READY).glob('*.mp4'))),1)

    def test_shorter_hunt_and_wait(self):
        self.scripted_hunt()
        for i,n in enumerate([135,150]):
            path = self.drive/ingest.RAW/f'clip{i}.MOV'
            render_video.ff('-f','lavfi','-i','testsrc2=s=288x512:r=30',
                            '-frames:v',str(n),'-metadata',f'creation_time=2020-01-01T00:0{i}:00Z',
                            '-c:v','libx264','-threads','2',str(path))
            result = self.scan('process')
            if not i:
                self.assertEqual(result.get('waiting: hunt needs footage'),1,result)
                self.assertFalse(list((self.drive/ingest.READY).glob('*.mp4')))
        self.assertEqual(result.get('ready'),1,result)
        info = json.loads(next((self.drive/ingest.WORK/'review').glob('*.json')).read_text())
        self.assertTrue(240 <= info['qa']['frames'] < 300)
        self.assertEqual(len(info['graph']['scenes']),2)

    def test_script_editor(self):
        # Jay 2026-12-13: cuts are made by fixed rules, no AI. Same footage must give the same cut.
        self.scripted_hunt()
        src = self.drive/ingest.RAW/'hunt.MOV'
        render_video.ff('-f','lavfi','-i','testsrc2=s=288x512:r=30:d=18.3','-f','lavfi','-i',
                        'anoisesrc=d=18.3:c=pink:r=48000:a=0.2:s=3','-c:v','libx264','-threads','2','-c:a','aac',str(src))
        track = self.drive/ingest.GOLD/'Story_Cut__01_test_track.m4a'
        render_video.ff('-f','lavfi','-i','anoisesrc=d=22:c=brown:r=48000:a=0.1:s=4','-c:a','aac',str(track))
        self.assertEqual(self.scan('prepare'),{'prepared':1})
        result = self.scan('process')
        self.assertEqual(result.get('waiting: hunt needs footage'),1,result)
        self.assertFalse(list((self.drive/ingest.READY).glob('*.mp4')))
        self.assertFalse(list((self.drive/ingest.WORK/'delivered').glob('*.json')))
        self.assertEqual(self.scan('process'),{k:v for k,v in result.items() if k!='indexed'})

    def test_music_pull(self):
        # ccMixter replies simulated: ranked order kept, NC and non-mp3 skipped, approval and credit lines.
        import music_pull
        tone = self.root/'tone.mp3'
        render_video.ff('-f','lavfi','-i','sine=f=220:d=45','-c:a','libmp3lame',str(tone))
        def fake(url):
            if url.startswith(music_pull.API):
                return json.dumps([
                    dict(upload_id=1,upload_name='Warm Soul/One',user_name='ann',license_url='http://creativecommons.org/licenses/by/3.0/',
                         file_page_url='https://ccmixter.org/files/ann/1',files=[dict(download_url='https://x/a.mp3')]),
                    dict(upload_id=2,upload_name='No Biz',user_name='bo',license_url='http://creativecommons.org/licenses/by-nc/3.0/',
                         files=[dict(download_url='https://x/b.mp3')]),
                    dict(upload_id=3,upload_name='Zip Only',user_name='cy',license_url='http://creativecommons.org/licenses/by/3.0/',
                         files=[dict(download_url='https://x/c.zip')])]).encode()
            return tone.read_bytes()
        with patch.object(music_pull,'get',fake), patch.object(music_pull,'APPROVED',self.root/'approved.json'):
            (self.root/'approved.json').write_text('{}')
            with tempfile.TemporaryDirectory() as tmp:
                d = ingest.Drive(Path(tmp),self.drive); d.inventory(); music_pull.auto(d,Path(tmp))
            data = json.loads((self.drive/music_pull.CANDIDATES/'candidates.json').read_text())
            self.assertEqual(data['source'],'ccmixter-rank')
            self.assertEqual({c['title'] for c in data['tracks']},{'Warm Soul/One'})
            (self.root/'approved.json').write_text(json.dumps({'Story_Cut':['01']}))
            with tempfile.TemporaryDirectory() as tmp:
                d = ingest.Drive(Path(tmp),self.drive); d.inventory(); music_pull.auto(d,Path(tmp))
        gold = sorted(p.name for p in (self.drive/ingest.GOLD).iterdir() if p.is_file())
        self.assertEqual(gold,['Story_Cut__01_Warm SoulOne.m4a','Story_Cut__01_Warm SoulOne.txt'])
        self.assertIn('CC BY',(self.drive/ingest.GOLD/'Story_Cut__01_Warm SoulOne.txt').read_text())
    def test_no_music(self):
        # Jay 2026-12-13: without approved music the video is made silent, for music added in Instagram.
        self.scripted_hunt()
        for i in range(4):
            src = self.drive/ingest.RAW/f'hunt{i}.MOV'
            render_video.ff('-f','lavfi','-i','testsrc2=s=288x512:r=30:d=5',
                            '-metadata',f'creation_time=2020-01-01T00:0{i}:00Z','-c:v','libx264','-threads','2',str(src))
        self.assertEqual(self.scan('prepare'),{'prepared':4})
        result = self.scan('process')
        self.assertEqual(result.get('ready'),1,result)
        record = json.loads(next((self.drive/ingest.WORK/'review').glob('*.json')).read_text())
        self.assertEqual(record['graph']['audio_track']['music_bed'],'none')
        self.assertEqual(record['qa']['frames'],450)


    def test_labels_and_evergreen(self):
        from video_labels import route, classify_shot, unknown
        from video_memory import memory
        label = classify_shot(dict(subject='coffee',use='morning',description='cup',confidence='high',private=False,
            kind='video',duration=5,windows=[dict(use='morning',start=1,end=3,evergreen=True,illustrative_only=True)]),True)
        inferred=classify_shot(dict(label,confidence='high'))
        self.assertFalse(inferred['windows'][0]['evergreen'])
        uncertain = classify_shot(dict(subject='rack',use='browsing',description='shirt',confidence='low',private=False))
        self.assertEqual(uncertain,unknown())
        for shot in [label,uncertain,dict(label,subject='object')]:
            self.assertFalse(route(shot,True)['roles'])
        labels={'a':dict(label,ids=['one','copy'],kind='video',captured=1797196121),
                'b':dict(label,ids=['private'],kind='video',private=True,captured=1797196121)}
        plan=dict(date='2026-12-14',beats=[dict(use='morning'),dict(use='morning',unit='u')])
        result=memory(labels,[],{},[],[plan])
        self.assertEqual(len(result['evergreen']['morning']),1)
        self.assertEqual(result['copies'],{'a':['one','copy']})
        self.assertEqual(len(result['outlines'][0]['illustrative_only']),1)
        self.assertFalse(result['outlines'][1]['illustrative_only'])
        self.assertFalse(result['sales'])

    def test_candidate_never_binds_sale(self):
        from video_memory import memory, visual_links
        shots={k:dict(ids=[k],use='research',private=True) for k in ('x','y')}
        hits={'x/y':['color',.95,6,0]}
        result=memory(shots,[],hits,[dict(slug='shirt',date='2026-12-14')])
        self.assertEqual(result['candidates'][0]['status'],'visual_candidate')
        self.assertFalse(result['sales'])
        with patch('video_memory.compare',side_effect=AssertionError):
            self.assertEqual(visual_links({'x':[], 'y':[]},hits),hits)

    def test_no_drawn_messages_or_alias_filler(self):
        from studio.direct import validate
        aliases=[dict(src=k,digest='same',kind='video',seconds=20) for k in ('a','b')]
        shots=[dict(piece='hook',src=k,at=i*3.75,dur=3.75) for i,k in enumerate('abab')]
        errors=validate(dict(shots=shots),aliases,'',{})
        self.assertTrue(any('distinct' in e for e in errors))
        shots.append(dict(piece='chat',bubbles=[]))
        self.assertTrue(any('message crop' in e for e in validate(dict(shots=shots),aliases,'',{})))

    def test_crop_bound_to_original(self):
        from video_crop import export
        raw=self.root/'source.mov'
        raw.write_bytes(b'changed')
        with self.assertRaisesRegex(Hold,'missing reviewed'):
            export({},raw,self.root/'crop.mp4')



    def test_reject_contradictory_or_tentative_labels(self):
        from video_labels import classify_shot, route, normalize_rows
        shot = dict(kind='video',subject='rack',use='browsing',description='Browsing hangers',
                    duration=10,private=False,confidence='high',
                    windows=[dict(start=0,end=3,use='search',evergreen=False)])
        self.assertEqual(route(classify_shot(shot),True)['series'],'The_Hunt')
        for patch_row in (dict(use='morning'),dict(editorial_role='processing'),
                          dict(windows=[]),dict(private=True),dict(description=''),
                          dict(windows=[dict(start=0,end=11,use='search',evergreen=True)]),
                          dict(display_rule='context_only')):
            bad = dict(shot,**patch_row)
            out = normalize_rows({'a':bad,'b':shot})
            self.assertFalse(route(classify_shot(out['a'],True),True)['roles'])
            self.assertTrue(route(classify_shot(out['b'],True),True)['roles'])
        self.assertFalse(route(classify_shot(dict(shot,confidence='low')),True)['roles'])

    def test_mixed_source_range_and_final_cut_guard(self):
        from video_labels import classify_shot,allowed_frames,route
        from video_rules import ScriptProviders
        ai=ScriptProviders()
        label=classify_shot(dict(kind='video',subject='inspection',description='Browse then tag',
            use='inspection',private=False,duration=6,windows=[
                dict(use='search',start=.35,end=1.75,evergreen=True,illustrative_only=True),
                dict(use='denim_patch',start=3.3,end=5.4,evergreen=False)]),True)
        self.assertEqual(allowed_frames(label,180,30,'The_Hunt'),[(11,52)])
        opener=classify_shot(dict(kind='video',subject='rack',description='Rail',
            use='browsing',private=False,duration=6,windows=[
                dict(use='search',start=0,end=5,evergreen=False)]), True)
        sheet=self.root/'bounds.jpg'
        sheet.write_bytes(b'test')
        rows=[dict(sheet_sha256=file_hash(sheet),sha256=str(i)*64,frames=180,label=a,
                   routing=dict(route(a,True),clear=[]),owner_audio=False,segments=[],media='shot')
              for i,a in enumerate([opener,label])]
        def plan(start):
            return ([dict(role='hunt_opening',at=0,frames=55),dict(role='hunt_moment',at=55,frames=40)],
                dict(payoff='watch',cuts=[dict(source=0,start_frame=0,speech=None),
                                         dict(source=1,start_frame=start,speech=None)]))
        with patch.object(ai,'hunt_plan',return_value=plan(12)):
            graph=compile_graph(rows,[sheet,sheet],ai)
            self.assertEqual(graph['scenes'][0]['beat_role'],'hunt_opening')
        for start in [10,13,100]:
            with patch.object(ai,'hunt_plan',return_value=plan(start)),self.assertRaisesRegex(Hold,'outside shot evidence'):
                compile_graph(rows,[sheet,sheet],ai)

    def test_no_sale_from_class_or_wrong_unit(self):
        from video_labels import classify_shot,route
        obj=dict(kind='video',subject='object',use='inspection',private=False,confidence='high',
                 description='Shelf object',sale_slug='actual')
        self.assertFalse(route(classify_shot(obj),True,'actual')['roles'])
        self.assertFalse(route(classify_shot(obj,True),True,'different')['roles'])
        self.assertFalse(route(classify_shot(dict(obj,candidate_unit='possible'),True),True,'actual')['roles'])
        self.assertEqual(route(classify_shot(obj,True),True,'actual')['roles'],['original_find'])

    def test_screen_context_never_a_whole_shot(self):
        from video_memory import memory
        from video_labels import normalize_rows
        row=dict(kind='video',subject='screen',description='Inquiry',duration=8,use='buyer_message',
                 private=True,captured=1797196121,thread='first')
        crop=dict(x=2,y=6,w=640,h=80,start_ms=500,end_ms=3500,reviewed=True,source_only=True)
        labels=normalize_rows({'a':row,'b':dict(row,crop=crop),'c':dict(row,crop=crop,thread='second'),
                              'd':dict(row,crop=dict(crop,end_ms=9000))})
        result=memory(labels,[],{},[],[dict(date='2026-12-13',beats=[
            dict(use='buyer_message',thread='first')])])
        self.assertEqual([(s['source'],s['selection']) for s in result['outlines'][0]['observations']],
                         [('b','crop_only')])
        self.assertIn('d',result['review'])
        self.assertEqual(len(result['threads']['first']),2)

    def test_studio_uses_same_windows(self):
        from studio.direct import source_policy, validate
        row=dict(kind='video',subject='rack',description='Shirts',use='browsing',
                 private=False,duration=10,windows=[
                 dict(start=1.25,end=2.5,use='search',illustrative_only=True,evergreen=True)])
        self.assertIsNone(source_policy(dict(row,private=True),'video'))
        self.assertIsNone(source_policy(None,'video'))
        src=dict(src='rack.mov',kind='video',seconds=10,policy=source_policy(row,'video'))
        def problems(t,role):
            shot=dict(piece='hook',src='rack.mov',dur=1.25,at=t,source_use=role)
            return any('outside labeled' in s for s in validate(dict(shots=[shot]),[src],'',{}))
        self.assertFalse(problems(1.25,'search'))
        self.assertTrue(problems(1.26,'search'))
        self.assertTrue(problems(1.25,'tag'))


    def test_director_rejects_a_shot_over_a_cut_second(self):
        from studio.direct import source_policy, validate
        older=[dict(start=0,end=4,use='search',illustrative_only=True,evergreen=True)]
        for windows in (older,None):
            row=dict(kind='video',subject='rack',description='Rack',use='browsing',private=False,
                     duration=4,sensitive_seconds=[1])
            if windows:
                row['windows']=windows
            src=dict(src='rack.mov',kind='video',seconds=4,policy=source_policy(row,'video'))
            self.assertEqual(src['policy']['sensitive_seconds'],[1])
            def errs(at,dur):
                shot=dict(piece='hook',src='rack.mov',dur=dur,at=at,source_use='search' if windows else 'browsing')
                return [e for e in validate(dict(shots=[shot]),[src],'',{}) if 'cut second' in e or 'outside' in e]
            self.assertTrue(errs(0,2.5))          # the 0-2.5s hook crosses second 1
            self.assertFalse(errs(2,1.25))        # 2-3.25s is clear
            self.assertTrue(errs(0.5,1))          # shots snap to >=1.25s, so 0.5s+ crosses second 1
            from video_labels import allowed_frames
            self.assertEqual(allowed_frames(row,96,24,'What_Sold' if not windows else 'The_Hunt'),[(0,24),(48,96)])
        self.assertIsNone(source_policy(dict(row,sensitive_seconds='1'),'video'))

    def test_reference_drives_cut(self):
        import cv2
        import numpy as np
        from video_moments import scan,choose,describe
        from video_rules import ScriptProviders
        rng=np.random.default_rng(6)
        mark=rng.integers(0,255,(216,168,3),dtype=np.uint8)
        path=self.root/'late.avi'
        v=cv2.VideoWriter(str(path),cv2.VideoWriter_fourcc(*'MJPG'),10,(240,360))
        # The reveal starts late, between the old integer samples.
        for i in range(90):
            rgb=np.full((360,240,3),80,dtype=np.uint8)
            if 74<=i<80:
                rgb[60:276,36:204]=mark
            v.write(rgb[:,:,::-1])
        v.release()
        hit=scan(path,{'photo':describe(mark),'other':describe(255-mark)},9)
        self.assertFalse(hit['other'])
        self.assertEqual(len(hit['photo']),1)
        match=dict(hit['photo'][0],reference='photo')
        self.assertTrue(match['stable'])
        row=dict(private=False,subject='rack',windows=[dict(use='search',start=0,end=9,evergreen=False)],
                 speech_cues=[dict(start_ms=6300,end_ms=8650)])
        clip=choose(row,[match],270)
        self.assertLessEqual(clip['start'],189)
        self.assertGreaterEqual(clip['end'],260)
        other=dict(row,private=True)
        self.assertIsNone(choose(other,[match],270))
        self.assertIsNone(choose(dict(row,windows=[dict(row['windows'][0],evergreen=True)]),[match],270))
        self.assertIsNone(choose(row,[dict(match,stable=False)],270))
        media=[dict(id=i,frames=270,routing=dict(roles=['hunt_opening','hunt_moment'],clean=True,clear=[]),
                    ranges=[(0,270)],speech=[],target=clip if i==2 else None) for i in range(4)]
        scores=[dict(bright=100,spread=40,score=3 if i<3 else 1,good=True) for i in range(9)]
        with patch('video_rules.seconds_scores',return_value=scores):
            tl,plan=ScriptProviders().hunt_plan(media,[None]*4,450,135)
        self.assertEqual(plan['cuts'][2]['start_frame'],clip['start'])
        self.assertEqual(tl[2]['frames'],clip['end']-clip['start'])

    def test_rollout_separate_and_frame_zero(self):
        from video_moments import choose,runs
        from video_rules import ScriptProviders
        base=dict(private=False,subject='fresh_rack',windows=[
            dict(use='rollout',start=0,end=3,evergreen=False),dict(use='search',start=3,end=9,evergreen=False)])
        hit=dict(next(runs([(0,18),(200,16),(400,25)],9000)),reference='a')
        self.assertIsNone(choose(base,[hit],270))
        first=dict(base,windows=[dict(use='search',start=0,end=9,evergreen=False)])
        self.assertEqual(choose(first,[hit],270)['start'],0)
        clip=choose(base,[dict(hit,start_ms=6500,end_ms=7300,peak_ms=7000)],270)
        media=[dict(id=i,frames=270,routing=dict(roles=['hunt_opening','hunt_moment'],clean=True,clear=[]),
                    ranges=[(0,270)],speech=[]) for i in range(3)]
        media[1].update(target=clip,rollout=(0,90),ranges=[(0,90),(90,270)])
        with patch('video_rules.seconds_scores',return_value=[dict(bright=100,spread=40,score=1,good=True)]*9):
            tl,plan=ScriptProviders().hunt_plan(media,[None]*3,450,135)
        self.assertEqual([i['source'] for i in plan['cuts']],[0,1,1,2])
        self.assertEqual((plan['cuts'][1]['start_frame'],tl[1]['frames']),(0,60))
        self.assertEqual(plan['cuts'][2]['start_frame'],clip['start'])

    def test_moment_matrix(self):
        from video_moments import matrix
        rows={'a':dict(ids=['one','copy'],private=True,subject='screen',use='research',duration=8,
                  moments=[dict(start_ms=0,end_ms=500,use='research',units=['pair-a']),
                           dict(start_ms=1000,end_ms=1700,use='research',units=['pair-b'])]),
              'b':dict(ids=['two'],private=False,subject='haul',use='processing',place='car',
                  moments=[dict(use='together',units=['pair-a','pair-b'],stories=['week','day'])])}
        graph=matrix(rows,[],{})
        a,b=(set(graph['by']['unit'][u]) for u in ('pair-a','pair-b'))
        self.assertEqual(len(a),2)
        self.assertEqual(a&b,set(graph['by']['place']['car']))
        self.assertEqual(len(graph['moments']),3)
        self.assertTrue(all(graph['moments'][i]['scope']=='context_only' for i in a^b))
        rows['a']['moments'][0]['end_ms']=9000
        with self.assertRaises(Hold):
            matrix(rows,[],{})

    def test_private_cues_and_ambiguous_links(self):
        from video_moments import matrix,choose
        from types import SimpleNamespace
        x=dict(parts=['audio-00.m4a'],sha256='e'*64,seconds=2,media='folder/source.MOV',
               label=dict(subject='rack'),owner_audio=False)
        saved={}
        d=SimpleNamespace(temp=self.root,root='tf:',fetch=lambda k,p:p,put_json=saved.__setitem__,read_json=saved.get)
        ai=SimpleNamespace(transcribe=lambda p,n:[dict(start=.1,end=1.7,text='Discard this')])
        self.assertEqual(ingest.speech_cues(d,x,ai),[dict(start_ms=100,end_ms=1700)])
        self.assertNotIn('Discard',str(saved))
        self.assertFalse(x['owner_audio'])
        ai.transcribe=None
        self.assertTrue(ingest.speech_cues(d,x,ai))
        screen=dict(subject='screen',private=True,duration=2,moments=[
            dict(use='reference',start_ms=0,end_ms=800,units=['one']),
            dict(use='reference',start_ms=900,end_ms=1800,units=['two'])])
        row=dict(subject='rack',private=False,kind='video',duration=3,
                 windows=[dict(use='search',start=0,end=2,evergreen=False)])
        hit=dict(start_ms=0,end_ms=500,peak_ms=100,stable=True,inliers=20,
                 reference='screen',reference_ms=1000,steer=False)
        m=matrix(dict(rack=row,screen=screen),[],dict(rack=[hit]))
        self.assertEqual(list(m['by']['candidate']),['two'])
        self.assertEqual(m['retention']['rack']['unclassified_ms'],[[2000,3000]])
        self.assertIsNone(choose(row,[hit],90))

    def test_late_reference_receipt_reuse(self):
        from video_moments import connect
        from types import SimpleNamespace
        original=self.root/'original.mov'
        original.write_bytes(b'fixture')
        key=file_hash(original)
        labels={key:dict(kind='video',subject='rack',private=False,duration=5,captured=1000,ids=['file'])}
        records={}
        def fetch(src,p):
            shutil.copyfile(original,p)
            return p
        def put(name,data):
            records[name]=data
            d.known[ingest.WORK+'/'+name]={}
        d=SimpleNamespace(known={},temp=self.root,fetch=fetch,read_json=records.get,put_json=put)
        sources={'file':'a.mov'}
        features={}
        def run():
            return connect(d,labels,sources,features,[])[0]
        self.assertEqual(run(),{})
        def detect(path,refs,duration):
            return {k:[dict(start_ms=0,end_ms=600,stable=True,inliers=20,peak_ms=200)] for k in refs}
        with patch('video_moments.scan',side_effect=detect) as scan:
            for i in ('a','b'):
                labels[i]=dict(kind='photo',private=False,use='review',captured=None)
                features[i]=[(0,dict(points=[1]))]
                self.assertFalse(run()[key][-1]['steer'])
                self.assertEqual(list(scan.call_args.args[1]),[i+'@0'])
            self.assertEqual(len(run()[key]),2)
            self.assertEqual(scan.call_count,2)
            labels['b'].update(use='inspection',captured=1010)
            self.assertTrue(any(t['steer'] for t in run()[key]))
            self.assertEqual(scan.call_count,2)

class Chapters(unittest.TestCase):
    """#289: one-tap chapter notes are private hints; the library vault joins the source pool."""

    def stamp(self, text):
        from video_timeline import PT
        from datetime import datetime
        return datetime.strptime(text,'%Y%m%d%H%M%S').replace(tzinfo=PT).timestamp()

    def notes(self, *rows):
        import video_chapters as vc
        bodies = {name: body.encode() for name, body in rows}
        entries = [dict(Path=name, Size=len(body) or 0, ID='id-'+name) for name, body in bodies.items()]
        entries.append(dict(Path='IMG_0001.MOV', Size=10, ID='clip'))       # not a note
        entries.append(dict(Path='20261215_090000_HUNT.txt', Size=0, ID='e'))  # empty: ignored
        return vc.read_notes(entries, lambda name: bodies[name])

    def video(self, t):
        return dict(kind='video', captured=t, basis='com.apple.quicktime.creationdate', ids=['x'])

    def test_name_sets_time_and_words_stay_private(self):
        import video_chapters as vc
        notes = self.notes(('20261215_141502_HUNT.txt', 'HUNT | Goodwill on Main, forty bucks $40'))
        self.assertEqual(len(notes), 1)
        self.assertEqual(notes[0]['t'], self.stamp('20261215141502'))
        self.assertEqual(notes[0]['words'], ['goodwill', 'main'])
        self.assertIsNone(vc.note_time('20261315_141502_HUNT.txt'))   # bad month
        self.assertIsNone(vc.note_time('20261215_141502_PARTY.txt'))  # unknown type
        hints = {'a': dict(chapter='HUNT', since=1, item_words=['secret'])}
        self.assertEqual(vc.counts(hints), {'HUNT': 1})

    def test_chapters_items_settle_and_done(self):
        import video_chapters as vc
        t0 = self.stamp('20261215100000')
        notes = self.notes(('20261215_100000_HUNT.txt', 'HUNT | Goodwill'),
                           ('20261215_110000_DONE.txt', 'DONE'),
                           ('20261215_120000_MORNING.txt', 'MORNING'))
        timeline = {'before': self.video(t0-60), 'a': self.video(t0+10), 'b': self.video(t0+100),
                    'c': self.video(t0+100+241), 'off': self.video(t0+3700),
                    'm1': self.video(t0+7210), 'm2': self.video(t0+7220), 'late': self.video(t0+8000)}
        hints = vc.assign(timeline, notes, now=t0+8000+600)   # 'late' is inside the settle window
        self.assertNotIn('before', hints)
        self.assertNotIn('off', hints)                          # after DONE
        self.assertNotIn('late', hints)
        self.assertEqual([hints[h]['item'] for h in 'abc'], [1, 1, 2])   # > 240 s splits the item
        self.assertEqual(hints['a']['suggest'], 'The_Hunt')
        self.assertEqual(hints['m1']['chapter'], 'MORNING')
        self.assertNotIn('suggest', hints['m1'])
        self.assertIn('late', vc.assign(timeline, notes, now=t0+8000+vc.SETTLE))
        six = vc.assign({'z': self.video(t0+6*3600+5)},
                        self.notes(('20261215_100000_STORAGE.txt', 'STORAGE')), now=t0+10*3600)
        self.assertEqual(six, {})                               # chapters end after six hours

    def test_follow_up_links_exact_words_and_marks_overlap_as_lead(self):
        import video_chapters as vc
        t0 = self.stamp('20261210100000')
        notes = self.notes(('20261210_100000_HUNT.txt', 'HUNT | brass lamp'),
                           ('20261212_090000_PREP.txt', 'PREP | cleaning the brass lamp'),
                           ('20261213_090000_LISTING.txt', 'LISTING | brass tray'),
                           ('20261230_090000_SOLD.txt', 'SOLD | brass lamp'))
        timeline = {'p': self.video(self.stamp('20261212090500')),
                    'l': self.video(self.stamp('20261213090500')),
                    's': self.video(self.stamp('20261230090500'))}
        hints = vc.assign(timeline, notes, now=self.stamp('20261231000000'))
        self.assertEqual(hints['p']['hunt'], t0)
        self.assertEqual(hints['l']['lead'], t0)
        self.assertNotIn('hunt', hints['l'])
        self.assertNotIn('hunt', hints['s'])                    # older than 14 days
        self.assertNotIn('lead', hints['s'])

    def test_unknown_clips_in_one_chapter_get_their_own_review(self):
        import video_chapters as vc
        t0 = self.stamp('20261215080000')
        timeline = {h: self.video(t0+i*30) for i, h in enumerate(['u1', 'u2', 'known', 'private', 'done', 'u3'])}
        hints = {h: dict(chapter='HUSTLE', since=t0) for h in timeline}
        indexed = {'known': dict(label=dict(subject='rack'))}
        batches = list(vc.review_batches(timeline, hints, indexed, {}, {'private': dict(private=True)},
                                         {'w/delivered/done.json': {}}, 'w', set(timeline), 5))
        self.assertEqual([[h for h, _, _ in b] for b in batches], [['u1', 'u2', 'u3']])
        self.assertEqual(batches[0][0][2], dict(source='TF Intake', subject=None))
        denied = list(vc.review_batches(timeline, hints, indexed, {}, {}, {}, 'w', set(timeline), 5,
                                        denied={'u2'}))
        self.assertNotIn('u2', [h for b in denied for h, _, _ in b])
        lone = {'u1': hints['u1']}
        self.assertEqual(list(vc.review_batches(timeline, lone, {}, {}, {}, {}, 'w', set(timeline), 5)), [])

    def test_chapter_hint_keeps_the_review_key_and_denial_reaches_both_paths(self):
        # Codex on 50ab317: a HUSTLE hint alone must not change the camera review receipt key,
        # and a digest denied by a private decision must not enter either review path.
        import video_chapters as vc
        from video_timeline import review_groups
        t0 = self.stamp('20261215080000')
        timeline = {h: dict(self.video(t0+i*30), camera_upload=True) for i, h in enumerate(['c1', 'c2'])}
        camera = list(review_groups(timeline, {}, {}, {}, {}, 'w'))
        hints = {h: dict(chapter='HUSTLE', since=t0) for h in timeline}
        chapter = list(vc.review_batches(timeline, hints, {}, {}, {}, {}, 'w', set(timeline), 5))
        self.assertEqual(camera, chapter)
        self.assertEqual(ingest.fingerprint(['camera-review-v2', camera[0]]),
                         ingest.fingerprint(['camera-review-v2', chapter[0]]))
        timeline['bad'] = dict(self.video(t0+60), camera_upload=True)
        self.assertEqual([h for b in review_groups(timeline, {}, {}, {}, {}, 'w', skip={'bad'}) for h, _, _ in b],
                         ['c1', 'c2'])
        hints['bad'] = dict(chapter='HUSTLE', since=t0)
        self.assertNotIn('bad', [h for b in vc.review_batches(timeline, hints, {}, {}, {}, {}, 'w', set(timeline), 5,
                                                               denied={'bad'}) for h, _, _ in b])

    def test_library_original_joins_the_pool_and_reads_from_the_vault(self):
        import video_source
        IntakeDrive = video_source.business_drive()
        d = IntakeDrive.__new__(IntakeDrive)
        import hashlib
        h_tf, h_lib, h_broll = 'a'*64, hashlib.sha256(b'x').hexdigest(), 'c'*64
        vault = ingest.VAULT
        d.entries = [dict(Path='TF_1.mov', ID='tf1', Hashes=dict(md5='1'*32))]
        d.phone_ids, d.phone_files, d.phone_labels = {h_tf: 'tf1'}, {h_tf: 'tf:TF_1.mov'}, {}
        d.library = {f'{vault}/The_Hunt/{h_lib}/source.MOV': dict(ID='v2', Hashes=dict(md5='2'*32)),
                     f'{vault}/The_Hunt/{h_lib}/_index.json': dict(ID='i2'),
                     f'{vault}/The_Hunt/{h_lib}/_contact_sheet.jpg': dict(ID='s2'),
                     f'{vault}/Unsorted_B_Roll/{h_broll}/source.MOV': dict(ID='v3', Hashes=dict(md5='3'*32))}
        d.known = {ingest.WORK+'/indexed/'+m*32+'.json': {} for m in '123'}
        decisions = {'1'*32: dict(sha256=h_tf, md5='1'*32, media=f'{vault}/The_Hunt/{h_tf}/source.MOV',
                                  routing=dict(series='The_Hunt', private=False)),
                     '2'*32: dict(sha256=h_lib, md5='2'*32, media=f'{vault}/The_Hunt/{h_lib}/source.MOV',
                                  routing=dict(series='The_Hunt', private=False)),
                     '3'*32: dict(sha256=h_broll, md5='3'*32, media=f'{vault}/Unsorted_B_Roll/{h_broll}/source.MOV',
                                  routing=dict(series='Unsorted_B_Roll', private=True))}
        d.read_json = lambda key: decisions.get(key.split('/')[-1][:-5])
        d.stat = lambda key: dict(ID='stat')
        timeline = {h: self.video(1) for h in (h_tf, h_lib, h_broll)}
        timeline['d'*64] = self.video(1)                           # in neither place: ignored
        d.bind_sources(timeline)
        self.assertEqual(sorted(d.inputs.values()), sorted([h_tf, h_lib]))
        self.assertEqual(d.denied, {h_broll})                      # private decision: denied everywhere
        # An unclassified camera original (script-only default) is review-only, not denied.
        h_new = 'e'*64
        d.entries.append(dict(Path='IMG_0002.MOV', ID='tf5', Hashes=dict(md5='5'*32)))
        d.phone_ids[h_new], d.phone_files[h_new] = 'tf5', 'tf:IMG_0002.MOV'
        d.known[ingest.WORK+'/indexed/'+'5'*32+'.json'] = {}
        decisions['5'*32] = dict(sha256=h_new, md5='5'*32, media=f'{vault}/Unsorted_B_Roll/{h_new}/source.MOV',
                                 routing=dict(series='Unsorted_B_Roll', private=True), label=dict(subject='unknown'))
        d.bind_sources(dict(timeline, **{h_new: self.video(1)}))
        self.assertEqual(d.denied, {h_broll})
        self.assertNotIn(h_new, d.inputs.values())
        from video_timeline import camera_name
        self.assertEqual([camera_name(n) for n in ('IMG_6592.mov', 'TF_20261215054446_31a4278353c1cd0a.mov',
                          'ScreenRecording_12-14-2026.mp4', 'Studio-df41.mp4', 'copy_55CF.mov', 'IMG_6201.png')],
                         [True, True, False, False, False, False])
        self.assertEqual(d.known[f'{vault}/The_Hunt/{h_lib}/_index.json'], dict(ID='i2'))
        # #291's renderer resolves each scene to the source this collector bound.
        sources = render_video.scene_sources(d, [dict(sha256=h_tf), dict(sha256=h_lib)])
        self.assertEqual(sources['source_origins'], ['TF Intake', 'Thrifty Flippaz library'])
        self.assertEqual(sources['source_ids'], ['tf1', 'v2'])
        self.assertEqual([e['Path'] for e in d.library_entries()],
                         sorted(k for k in d.library if k.endswith('source.MOV')))
        copies = []
        def rc(*args):
            copies.append(args[1])
            Path(args[2]).write_bytes(b'x')
        d.rc, d.root = rc, 'tf:'
        with tempfile.TemporaryDirectory() as tmp:
            d.fetch(f'{vault}/The_Hunt/{h_lib}/source.MOV', Path(tmp)/'x.MOV')
        self.assertEqual(copies, [f'tf:{vault}/The_Hunt/{h_lib}/source.MOV'])   # library-only: vault original
        with self.assertRaises(Hold):
            d.fetch(f'{vault}/Unsorted_B_Roll/{h_broll}/source.MOV', Path('/nonexistent'))

class Budget(unittest.TestCase):
    """Jay 2026-12-15: $2/day OpenAI cap shared by labelling and Studio."""

    def drive(self):
        class D:
            known = {}
            def rc(self,*args):
                return '[]'
            def remote(self,key):
                return key
            def put_json(self, key, data):
                self.known[ingest.WORK+'/'+key] = {}
        return D()

    @patch.dict(os.environ,GITHUB_ACTIONS='true',TF_SERIAL_VIDEO_BUDGET='1')
    def test_cap_reservations_and_deferral(self):
        import datetime, openai_budget as ob
        d = self.drive()
        day = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
        one = ob.upper_charge('gpt-4o-mini', 3000, 600)
        self.assertLess(one, 1000)                              # under a tenth of a cent per label
        ob.reserve(d, ingest.WORK, 'gpt-4o-mini', 3000, 600, 'label')
        self.assertEqual(ob.spent_today(d.known, ingest.WORK, day), one)
        d.known[f'{ingest.WORK}/spend/openai/{day}/{2_000_000 - one}-{"0"*16}.json'] = {}
        with self.assertRaises(Hold) as stop:
            ob.reserve(d, ingest.WORK, 'gpt-4o-mini', 3000, 600, 'label')
        self.assertEqual(str(stop.exception), 'deferred: openai budget')
        with patch.dict(os.environ, OPENAI_DAILY_BUDGET_USD='50'):
            self.assertEqual(ob.cap_microdollars(), 2_000_000)  # never above Jay's $2
        with self.assertRaises(ValueError):
            ob.upper_charge('gpt-unknown', 1, 1)

    @patch.dict(os.environ,GITHUB_ACTIONS='true',TF_SERIAL_VIDEO_BUDGET='1')
    def test_stale_ledger(self):
        import datetime, openai_budget as ob
        a,b=self.drive(),self.drive()
        day=datetime.datetime.now(datetime.timezone.utc).date().isoformat()
        one=ob.upper_charge('gpt-4o-mini',3000,600)
        a.known[f'{ingest.WORK}/spend/openai/{day}/{2000000-one}-{"a"*16}.json']={}
        def list_day(action, directory, *args):
            self.assertEqual(action, 'lsjson')
            self.assertIn(directory, (f'{ingest.WORK}/{ob.PREFIX}{day}',
                                      f'{ingest.WORK}/{ob.SETTLED}{day}'))
            self.assertIn('--files-only', args)
            return json.dumps([dict(Path=k[len(directory)+1:]) for k in a.known
                               if k.startswith(directory+'/')])
        b.rc=list_day
        self.assertFalse(b.known)  # independently started process; must read remote authorizations
        ob.reserve(a,ingest.WORK,'gpt-4o-mini',3000,600,'label')
        with self.assertRaisesRegex(Hold,'deferred: openai budget'):
            ob.reserve(b,ingest.WORK,'gpt-4o-mini',3000,600,'label')

    def test_label_over_cap_makes_no_call(self):
        import video_rules
        def over(*args):
            raise Hold('deferred: openai budget')
        with patch.dict(os.environ, OPENAI_API_KEY='test-key'), \
                patch('urllib.request.urlopen') as call, self.assertRaises(Hold):
            video_rules.ai_label(dict(duration=3), Path(__file__), budget=over)
        call.assert_not_called()


class StructuredLabels(unittest.TestCase):
    def test_single_pass_declines_wrong_cohort_or_repeat(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        d=SimpleNamespace(known={},unclassified={},put_json=Mock())
        ai=SimpleNamespace(story_mode=True,labels={})
        with patch.dict(os.environ,TF_FIRST_CAMERA_296='1',GITHUB_REF='refs/heads/production/cloudflare',
                        GITHUB_EVENT_NAME='push',GITHUB_RUN_ATTEMPT='1',OPENAI_API_KEY='offline'):
            with self.assertRaisesRegex(Hold,'inventory changed'):
                ingest.first_camera_batch(d,ai)
            for key,value in [('GITHUB_EVENT_NAME','schedule'),('GITHUB_RUN_ATTEMPT','2'),
                              ('GITHUB_REF','refs/heads/main'),('TF_FIRST_CAMERA_296','0')]:
                with patch.dict(os.environ,{key:value}):
                    self.assertFalse(ingest.first_camera_batch(d,ai))
            d.known[ingest.WORK+'/'+ingest.FIRST_BATCH]={}
            self.assertFalse(ingest.first_camera_batch(d,ai))
        d.put_json.assert_not_called()


    def test_owner_notes_never_clear_privacy_or_bill_for_tests(self):
        from types import SimpleNamespace
        from video_rules import checked_label
        from video_story import story_ranges
        h='b'*64
        d=SimpleNamespace(intents={h:'exclude_test'},denied=set())
        self.assertEqual(ingest.relabel(d,None,h,{},{}),'excluded: test footage')
        self.assertIn(h,d.denied)
        for subject,use in [('road','travel'),('coffee','morning')]:
            row=dict(sensitive=[],subject=subject,confidence='high',description='Morning.',
                     objects=[],windows=[dict(start=0,end=8,use=use)])
            for subj in ['screen',subject]:
                label=checked_label(dict(row,subject=subj),7.5)
                x=dict(label=label,seconds=7.5,captured=1)
                self.assertFalse(story_ranges(x))
                label['editorial_purpose']='morning_open'
                self.assertEqual(bool(story_ranges(x)),subj==subject)

    def test_checked_windows(self):
        import video_rules as vr
        answer=dict(sensitive=[],subject='rack',confidence='high',description='Rack of jackets',
                    objects=['jacket'],windows=[dict(start=0,end=3,use='search')])
        out=vr.checked_label(answer,2.9)
        self.assertEqual(out['use'],'browsing')
        self.assertEqual(out['windows'],[dict(start=0,end=2.9,use='search',evergreen=False)])
        # Jay 2026-12-15: a readable phone/account number trims that second, never the clip.
        cut=vr.checked_label(dict(answer,sensitive=[1]),2.9)
        self.assertFalse(cut['private'])
        self.assertEqual(cut['windows'],[dict(start=0,end=1,use='search',evergreen=False),
                                         dict(start=2,end=2.9,use='search',evergreen=False)])
        for invalid in [dict(sensitive=None),dict(sensitive=[9]),dict(confidence='low'),
                        dict(subject='screen'),dict(windows=answer['windows']*2),dict(windows=[]),
                        dict(windows=[dict(start=0,end=4,use='search')])]:
            held=vr.checked_label(dict(answer,**invalid),2.9)
            self.assertTrue(held['private'] and held.get('hold_reason'))
        obj=vr.label_format()['json_schema']
        self.assertTrue(obj['strict'])
        self.assertEqual(set(obj['schema']['required']),set(answer))
        self.assertFalse(obj['schema']['additionalProperties'])

    def test_privacy_recheck_runs_once_and_only_for_people_holds(self):
        from unittest.mock import Mock
        from types import SimpleNamespace
        from video_labels import unknown
        from video_rules import label_hold
        held=dict(label_hold('privacy'),privacy_status='private')
        screen=dict(label_hold('privacy'),privacy_status='screen')
        self.assertTrue(ingest.privacy_hold(held))
        self.assertFalse(ingest.privacy_hold(screen) or ingest.privacy_hold(label_hold('low confidence')))
        a,b,c='a'*64,'b'*64,'c'*64
        store={'labels/v2/'+a+'.json':dict(label=held),'labels/v2/'+b+'.json':dict(label=screen)}
        meta=dict(Path='x.MOV')
        d=SimpleNamespace(known={},intents={},denied=set(),phone_labels={},put_json=Mock(),
            read_json=lambda k:store.get(k),
            unclassified={a:(meta,dict(label=unknown())),b:(meta,dict(label=unknown())),c:(meta,dict(label=held))})
        ai=SimpleNamespace(story_mode=True,labels={})
        # The auto-merge starts the job by workflow_dispatch; the workflow sets the flag only on the tagged merge.
        env=dict(TF_PRIVACY_RECHECK_296='1',GITHUB_REF='refs/heads/production/cloudflare',GITHUB_EVENT_NAME='workflow_dispatch',
                 GITHUB_RUN_ATTEMPT='1',OPENAI_API_KEY='k',GITHUB_RUN_ID='9',GITHUB_SHA='f'*40)
        with patch.dict(os.environ,env):
            self.assertEqual(ingest.privacy_recheck_batch(d,ai),{a,c})
            d.put_json.assert_called_once()
            self.assertEqual(d.put_json.call_args[0][1]['commit'],'f'*40)
            with patch.dict(os.environ,GITHUB_EVENT_NAME='schedule'):
                self.assertFalse(ingest.privacy_recheck_batch(SimpleNamespace(**dict(vars(d),known={})),ai))
            big=SimpleNamespace(**dict(vars(d),known={},unclassified={'%064x'%i:(meta,dict(label=held)) for i in range(22)}))
            with self.assertRaises(ingest.Hold):
                ingest.privacy_recheck_batch(big,ai)
            for k,v in [('GITHUB_RUN_ATTEMPT','2'),('TF_PRIVACY_RECHECK_296','0'),('GITHUB_REF','refs/heads/main')]:
                with patch.dict(os.environ,{k:v}):
                    self.assertFalse(ingest.privacy_recheck_batch(d,ai))
            d.known[ingest.WORK+'/'+ingest.PRIVACY_BATCH]={}
            self.assertFalse(ingest.privacy_recheck_batch(d,ai))
        # An interrupted attempt never calls the model again; a receipt is reused without a call.
        x=dict(sheet_sha256='s'*64,seconds=5,label=held)
        d2=SimpleNamespace(known={ingest.WORK+'/labels/attempt-v4/'+a+'.json':{}},read_json=lambda k:None,privacy_recheck={a})
        with patch('video_rules.ai_label',side_effect=AssertionError):
            self.assertEqual(ingest.privacy_recheck(d2,None,a,x,'k',held),'waiting: interrupted privacy re-check')
            clear=dict(subject='rack',private=False)
            receipt=dict(version=4,source=a,sheet=x['sheet_sha256'],parent=ingest.fingerprint(held),label=clear)
            d3=SimpleNamespace(known={},read_json=lambda k:receipt if k=='labels/v4/'+a+'.json' else None)
            self.assertEqual(ingest.privacy_recheck(d3,None,a,x,'k',held),clear)
            d4=SimpleNamespace(known={},read_json=lambda k:None,privacy_recheck=set())
            self.assertEqual(ingest.privacy_recheck(d4,None,a,x,'k',held),held)

    def test_one_recheck_validation_in_intake_studio_and_history(self):
        import json
        from types import SimpleNamespace
        from video_rules import label_hold
        from video_api import fingerprint
        from studio.workspace import resolve_rechecks
        from story_history.history import drive_scan
        h,sheet,md5='a'*64,'c'*64,'b'*32
        held=dict(label_hold('privacy'),privacy_status='private')
        clear=dict(subject='rack',use='browsing',private=False,description='Rack',duration=4,
                   windows=[dict(start=0,end=1,use='search',evergreen=False),dict(start=2,end=4,use='search',evergreen=False)],
                   sensitive_seconds=[1])
        v2=dict(version=2,source=h,label=held)
        pending=dict(sha256=h,md5=md5,sheet_sha256=sheet,label=held,media='vault/source.MOV',
                     routing=dict(series='B_Roll',private=True))
        def receipt(parent): return dict(version=4,source=h,sheet=sheet,parent=parent,label=clear)
        x=dict(sheet_sha256=sheet,seconds=4,label=held)
        for parent,ok in [(fingerprint(held),True),('0'*64,False)]:
            v4=receipt(parent)
            # intake
            d=SimpleNamespace(known={},read_json=lambda k,v4=v4:v4 if k=='labels/v4/'+h+'.json' else None)
            if ok:
                self.assertEqual(ingest.privacy_recheck(d,None,h,x,'k',held),clear)
            else:
                with self.assertRaises(Exception):
                    ingest.privacy_recheck(d,None,h,x,'k',held)
            # Studio
            files={'labels/v2/'+h+'.json':v2,'labels/v4/'+h+'.json':v4,'pending/'+md5+'.json':pending}
            labels,blocked={},set()
            cleared=resolve_rechecks(set(files),files.get,labels,blocked)
            self.assertEqual((h in cleared,h in blocked),(ok,not ok))
            if ok:
                self.assertEqual(labels[h]['windows'],clear['windows'])
            # history
            work='02_INDEXED_VAULT/_pipeline/'
            docs={work+'labels/v2/'+h+'.json':v2,work+'labels/v4/'+h+'.json':v4,'vault/_index.json':pending}
            class Drive:
                root='tf:'
                def inventory(inner):
                    inner.known={k:{'Size':10} for k in docs}
                    inner.known['vault/source.MOV']={'ID':'orig','Hashes':{'md5':md5}}
                def remote(inner,path): return path
                def rc(inner,cmd,*args): return json.dumps(docs[args[0]] if cmd=='cat' else [])
            scan=drive_scan(Drive())
            self.assertEqual(h in scan['denied'],not ok)
            if ok:
                self.assertFalse(scan['indexes'][0]['routing']['private'])
                self.assertEqual(scan['indexes'][0]['label']['sensitive_seconds'],[1])
        # An independent exclusion stays in force after a valid re-check.
        files={'labels/v2/'+h+'.json':v2,'labels/v4/'+h+'.json':receipt(fingerprint(held)),'pending/'+md5+'.json':pending}
        blocked={h}
        resolve_rechecks(set(files),files.get,{},blocked)
        self.assertIn(h,blocked)

    def test_recheck_cut_survives_an_older_full_label_in_studio(self):
        from video_rules import label_hold
        from video_api import fingerprint
        from video_labels import allowed_frames
        from studio.workspace import resolve_rechecks
        h,sheet,md5='a'*64,'c'*64,'b'*32
        held=dict(label_hold('privacy'),privacy_status='private')
        v4=dict(subject='rack',use='browsing',private=False,description='Rack',duration=4,sensitive_seconds=[1],
                windows=[dict(start=0,end=1,use='search',evergreen=False),dict(start=2,end=4,use='search',evergreen=False)])
        files={'labels/v2/'+h+'.json':dict(version=2,source=h,label=held),
               'labels/v4/'+h+'.json':dict(version=4,source=h,sheet=sheet,parent=fingerprint(held),label=v4),
               'pending/'+md5+'.json':dict(sha256=h,md5=md5,sheet_sha256=sheet,label=held)}
        older=dict(subject='rack',use='browsing',private=False,description='Rack',duration=4,kind='video',ids=['x'],
                   windows=[dict(start=0,end=4,use='search',evergreen=False)])
        for start in ({}, {h:older}):
            labels=dict(start)
            resolve_rechecks(set(files),files.get,labels,set())
            frames=allowed_frames(labels[h],96,24,'The_Hunt')
            self.assertFalse(any(a<48 and b>24 for a,b in frames), frames)
            self.assertEqual(sum(b-a for a,b in frames),72)

    def test_recheck_trigger_binds_to_the_309_merge_commit(self):
        import subprocess, tempfile, yaml
        from pathlib import Path
        wf=yaml.safe_load((Path(__file__).parent.parent/'.github/workflows/video-pipeline.yml').read_text())
        step=next(st for job in wf['jobs'].values() for st in job.get('steps',[]) if st.get('id')=='recheck')
        merge='9'*40
        def run(sha,event='workflow_dispatch',attempt='1',merged=True):
            with tempfile.TemporaryDirectory() as t:
                (Path(t)/'git').write_text('#!/bin/sh\necho %s\n'%sha)
                (Path(t)/'gh').write_text('#!/bin/sh\necho %s\n'%(merge if merged else ''))
                for f in ('git','gh'):
                    (Path(t)/f).chmod(0o755)
                out=Path(t)/'out'
                env=dict(os.environ,PATH=t+':'+os.environ['PATH'],GITHUB_RUN_ATTEMPT=attempt,GITHUB_EVENT_NAME=event,
                         GITHUB_REF='refs/heads/production/cloudflare',GITHUB_SHA=sha,GITHUB_OUTPUT=str(out),
                         GITHUB_REPOSITORY='o/r')
                subprocess.run(['bash','-e','-c',step['run']],env=env,check=True)
                return out.read_text().strip()
        self.assertEqual(run(merge),'on=1')
        self.assertEqual(run(merge,event='push'),'on=1')
        self.assertEqual(run('1'*40),'on=0')            # unrelated commit, even one mentioning the tag
        self.assertEqual(run(merge,attempt='2'),'on=0')
        self.assertEqual(run(merge,event='schedule'),'on=0')
        self.assertEqual(run(merge,merged=False),'on=0')

    def test_sensitive_seconds_trim_frames_not_clips(self):
        from video_labels import allowed_frames
        self.assertEqual(allowed_frames(dict(sensitive_seconds=[1]),90,30,'What_Sold'),[(0,30),(60,90)])
        self.assertEqual(allowed_frames({},90,30,'What_Sold'),[(0,90)])

    def test_incomplete_attempt_and_unclassified_alias_never_call_the_model(self):
        from types import SimpleNamespace
        from video_labels import unknown
        h='e'*64
        base=ingest.VAULT+'/'+ingest.BROLL+'/'+h+'/'
        x=dict(sha256=h,md5='a'*32,label=unknown(),media=base+'source.MOV',sheet=base+'_contact_sheet.jpg')
        meta=dict(Path=x['media'],ID='live',Hashes=dict(md5=x['md5']))
        marker='labels/attempt-v3/'+h+'.json'
        d=SimpleNamespace(phone_ids={h:'live'},known={},library={base+'_index.json':{},x['sheet']:{},x['media']:meta},
            intents={},phone_labels={},denied=set(),record=lambda path:x,
            read_json=lambda key:{'sha256':h} if key.startswith('indexed/') or key==marker else None)
        ai=SimpleNamespace(labels={})
        with patch.dict(os.environ,OPENAI_API_KEY='offline'),patch('video_rules.ai_label',side_effect=AssertionError):
            self.assertEqual(ingest.relabel(d,ai,h,meta,x),'waiting: unclassified original')
            d.known[ingest.WORK+'/'+marker]={}
            self.assertEqual(ingest.relabel(d,ai,h,meta,x),'waiting: interrupted correction')
            self.assertIn(h,d.denied)


class StudioEntry(unittest.TestCase):
    def test_automatic_cuts_use_studio_recipes_and_source_checks(self):
        from datetime import datetime
        from studio import direct
        a,b='a'*64,'b'*64
        for morning,uses in [(True,('travel','morning')),(False,('search','inspection'))]:
            sources=[dict(src=h+'.MOV',digest=h,kind='video',seconds=10,policy=dict(item_specific=False,
                windows=[dict(start=0,end=8,use=u,evergreen=False)])) for h,u in zip((a,b),uses)]
            spans=[dict(sha256=h,evidence=u,source_frame=i*60,frames=60,
                         object=None,subject='rack') for h,u in zip((a,b),uses) for i in range(3)]
            with patch.object(direct,'call',side_effect=AssertionError):
                plan=direct.activity_plan(spans,morning,datetime(2026,1,1,7,30),sources,{})
                self.assertEqual(plan['motion'],'b')
                self.assertEqual(plan['benchmark'],direct.BENCHMARK)
                self.assertEqual(plan['shots'][plan['payoff']]['piece'],'gag_card' if morning else 'callout')
                self.assertEqual(plan['shots'][-1]['piece'],'signoff')
                sources[0]['policy']['windows'][0]['start']=1
                with self.assertRaises(Hold):
                    direct.activity_plan(spans,morning,datetime(2026,1,1),sources,{})

    def test_no_legacy_production_fallback(self):
        from types import SimpleNamespace
        ai=SimpleNamespace(story_mode=True)
        with self.assertRaisesRegex(Hold,'requires Studio'):
            render_video.deliver(None,{},ai,'key')
        with self.assertRaisesRegex(Hold,'disabled in production'):
            ingest.review_cut(None,ai,[],{},None)


class ReviewOnly(unittest.TestCase):
    def test_alias_privacy(self):
        from types import SimpleNamespace
        d=SimpleNamespace(screen_digests={'a'},phone_labels={'b':{'private':True},
                          'c':{'subject':'conflict','private':False}})
        for key,h in [('RPReplay_Final1.MP4','d'),('ScreenRecording_12.mov','d'),
                      ('IMG_1.MOV','a'),('IMG_2.MOV','b'),('IMG_3.MOV','c')]:
            self.assertTrue(ingest.restricted(d,h,key))
        self.assertFalse(ingest.restricted(d,'d','IMG_4.MOV'))

    def test_speech_must_be_bound_to_a_whole_approved_interval(self):
        from video_story import verified_ranges, shot_caption
        h='f'*64
        row=dict(start_ms=500,end_ms=1100,only_speaker=True)
        r=dict(version=1,sha256=h,approved_by='Jay',private=False,speaker='Jay',ranges=[row])
        self.assertEqual(verified_ranges(r,h),[(500,1100)])
        for bad in [None,dict(r,private=True),dict(r,speaker='unknown'),dict(r,sha256='a'*64),
                    dict(r,ranges=[dict(row,only_speaker=False)])]:
            self.assertFalse(verified_ranges(bad,h))
        words=[dict(row,sha256=h,text='One more rack.')]
        self.assertEqual(shot_caption(words,h,0,30)[0]['start'],12)
        self.assertFalse(shot_caption(words,h,13,30))
        self.assertFalse(shot_caption(words,h,0,24))
        self.assertFalse(shot_caption(words,'b'*64,0,30))


if __name__=='__main__':
    unittest.main(verbosity=2)



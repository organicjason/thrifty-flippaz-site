"""Offline structural and audio continuity tests. No paid calls or private media."""
import base64
import copy
import io
import os
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

import numpy as np

import direct
import render
import publisher_films


def source(name, *, screen=False, audio=True):
    return dict(src=name,kind='video',seconds=6,capture_order=1,has_audio=audio,
                policy=dict(subject='screen' if screen else 'object',use='inspection',
                    item_specific=False,windows=[dict(start=0,end=6,use='inspection',evergreen=False)],
                    sensitive_seconds=[]),moments=[dict(start=2,end=3,description='meaningful gesture')])


def complete_fixture(schema, preferences=(), caption='Still looking'):
    """Model stand-in for the variable-length frame-authored edit, not creative output."""
    details=schema['properties']['shots']['items']['properties']
    shots=[];joins=[]
    for i,pref in enumerate(preferences):
        piece=pref.get('piece','hook' if i==0 else 'signoff' if i==len(preferences)-1 else 'footage')
        sel=pref.get('selection',dict(source=pref.get('source','s01'),start_frame=pref.get('start',0),
                       duration_frames=pref.get('frames',75),piece=piece))
        data={k:None for k in details}
        data.update(selection=sel,technique=pref.get('technique'),beat=pref.get('beat','hook' if i==0 else 'ending' if i==len(preferences)-1 else 'hunt_opening'))
        if piece in ('hook','tag','reveal','sticker','signoff','gag_card'):data['lines']=['Still on the hunt.','Inspection.']
        if piece=='callout':data['label']='A closer look'
        if piece in ('stat','ladder'):data['rows']=[dict(label='Inspection',price=None,note=None,struck=None,gold=None,value='1',frac=.5)]
        if pref.get('technique')=='message_crop':data['screen_crop']=dict(x=100,y=200,w=800,h=600)
        data.update(pref.get('details',{}))
        shots.append(data)
        if i:joins.append(dict(picture='cut',why='Connect the hunt to the inspection',sound='cut',frames=0,sync_anchor=None,**{}))
        if i:joins[-1].update(pref.get('incoming',{}))
    result=dict(shots=shots,boundaries=joins,ambience_slot=None,caption=caption)
    if 'music_start_frame' in schema['properties']:result['music_start_frame']=schema['properties']['music_start_frame']['enum'][0]
    return result


class StoryContinuityTest(unittest.TestCase):
    def setUp(self):
        self.sources=[source('a.mp4'),source('b.mp4')]
        self.plan=dict(story=dict(series='The_Hunt',recipe='sourcing_run',profile='Story_Cut',
            setup='A find',turn='The inspection',payoff='A decision',journey='Another hunt',
            caption='Still on the hunt.',shot_roles=['Discovery','Decision']),
            shots=[dict(src='a.mp4',at=2,dur=1.25,source_use='inspection'),
                   dict(src='b.mp4',at=2,dur=1.25,source_use='inspection')],
            boundaries=[dict(picture='match_cut',why='Follow the visible action',sound='lead',frames=12)])

    def test_owner_has_one_schema_not_legacy_format(self):
        system=direct.owner_system()
        self.assertNotIn('Return JSON: {"sources_seen"',system)
        self.assertNotIn('pick \'at\' from sharpest_moments',system)
        self.assertIn('story, sources_seen, shots, boundaries, ambience_slot',system)
        slots={'s01w01':{'src':'a.mp4','at':0,'dur':1.25,'source_use':'inspection'}}
        aliases={'s01':'a.mp4'}
        schema=direct.owner_plan_schema(slots,aliases)
        self.assertEqual(schema['required'],['story','sources_seen','shots','boundaries','ambience_slot'])
        self.assertEqual(schema['properties']['shots']['items']['properties']['slot']['enum'],['s01w01'])
        plan,problems=direct.bind_owner_slots({'shots':[{'slot':'s01w01','beat':'hook','piece':'hook','lines':None,'screen_crop':None}]},slots,aliases)
        self.assertEqual(problems,[])
        self.assertNotIn('screen_crop',plan['shots'][0])
        self.assertNotIn('lines',plan['shots'][0])

    def test_story_then_editor_uses_locked_bible_and_legal_handles(self):
        import creative_brief as cb
        sources=[source('a.mp4'),source('b.mp4')]
        sources[1]['capture_order']=2
        slots,aliases,view=direct.owner_slot_catalog(sources,{})
        arc=dict(series='The_Hunt',recipe='sourcing_run',setup='A hunt',turn='Inspection',
                 payoff='Decision',journey='Another hunt',ending='Still looking',caption='On the hunt',
                 beats=[dict(beat='hunt_opening',purpose='Open the hunt',source='s01',effect='open_loop'),
                        dict(beat='hunt_moment',purpose='Inspect it',source='s02',effect='evidence',evidence_slot=next(k for k,v in slots.items() if v['src']=='b.mp4' and v['at']==0 and v['dur']==1.25))],callback=None)
        # Capture the actual JSON at the HTTP boundary. No paid model, Drive or rendering.
        import openai_budget
        requests=[]
        replies=[dict(story=arc,sources_seen={'s01':'Opening','s02':'Inspection'}),None]
        def respond(request, **kwargs):
            requests.append(json.loads(request.data))
            reply=replies.pop(0)
            if len(requests)==2:
                schema=requests[-1]['response_format']['json_schema']['schema']
                allowed=schema['properties']['music_start_frame']['enum']
                self.assertGreater(len(allowed),1)
                reply=complete_fixture(schema,[{},dict(start=75),dict(start=105),dict(source='s02',beat='hunt_moment',piece='gag_card',details=dict(camera='pull',focal=[.2,.8])),dict(source='s02',start=90)])
                reply['music_start_frame']=allowed[1]
            return io.BytesIO(json.dumps(dict(choices=[dict(message=dict(content=json.dumps(reply)))],
                                              usage={})).encode())
        with tempfile.TemporaryDirectory() as tmp:
            from PIL import Image
            fixture=Path(tmp)/'source.jpg'
            Image.new('RGB',(100,100),(32,64,96)).save(fixture)
            source_image=direct.img_part(fixture)
            import wave
            import workspace
            track=Path(tmp)/'fixture.wav'
            samples=np.zeros(34*8000,dtype=np.int16)
            for start in range(4000,len(samples)-800,5000):
                samples[start:start+800]=14000
            with wave.open(str(track),'wb') as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000); w.writeframes(samples.tobytes())
            music=dict(src=track.name,title='Approved test rhythm',artist='Fixture',
                        sha256=hashlib.sha256(track.read_bytes()).hexdigest(),at=0)
            note="Jay's notes: A hunt followed by an inspection."
            catalog=note+'\nSources: '+json.dumps(view)
            with patch.object(direct,'MODEL','gpt-4o'), \
                 patch.dict(os.environ,{'OPENAI_API_KEY':'offline-fixture','TF_OWNER_BUNDLE':'a'*64}), \
                 patch.object(workspace,'stage_owner_music',return_value=music) as stage, \
                 patch.object(openai_budget,'reserve_studio') as reservation, \
                 patch.object(direct.urllib.request,'urlopen',side_effect=respond):
                reservation.return_value.__enter__.return_value=Mock()
                plan=direct.direct_owner_episode([{},dict(content=[dict(type='text',text=catalog),source_image])],
                                                 sources,'',{},(slots,aliases),media=tmp)
            stage.assert_called_once_with(tmp,'Story_Cut','a'*64)
            self.assertEqual(len(requests),2)
            story_schema=requests[0]['response_format']['json_schema']['schema']
            edit_schema=requests[1]['response_format']['json_schema']['schema']
            self.assertNotIn('shots',story_schema['properties'])
            self.assertNotIn('story',edit_schema['properties'])
            self.assertIn('shots',edit_schema['required'])
            self.assertNotIn('timeline',edit_schema['properties'])
            self.assertEqual(edit_schema['properties']['shots']['type'],'array')
            self.assertEqual(len(plan['shots']),5)
            self.assertGreaterEqual(sum(s['dur'] for s in plan['shots']),10)
            messages=[r['messages'][1]['content'] for r in requests]
            texts=['\n'.join(p['text'] for p in msg if p['type']=='text') for msg in messages]
            # The actual outgoing requests contain the original owner evidence and
            # every example's measured timing, graphics mapping, and evidence needs.
            for idx,(msg,text) in enumerate(zip(messages,texts)):
                self.assertIn(catalog,text)
                self.assertIn(source_image,msg)
                self.assertIn(cb.JOKES['voice'],text)
                self.assertIn(cb.JOKES['catch_up'],text)
                self.assertIn(cb.LIBRARY['principles'][0]['rule'],text)
                for example in (cb.brief_for('The_Hunt')['examples'] if idx else []):
                    for step in example['steps']:
                        self.assertIn(step['direction'],text)
                        self.assertIn('Evidence required: '+', '.join(step['requires'])+'.',text)
                        self.assertIn('Cue frames: '+json.dumps(step.get('cues',{}),sort_keys=True)+'.',text)
                self.assertIn(cb.TECHNIQUES['detail_callout_underline']['how'],text)
            self.assertIn(cb.as_prompt(cb.full()),texts[0])
            self.assertIn(cb.as_prompt(cb.brief_for('The_Hunt')),texts[1])
            self.assertIn('LOCKED STORY',texts[1])
            self.assertIn('hunt_moment',texts[1])
            self.assertIn('VIEWER EFFECT -> EXISTING TECHNIQUES',texts[0])
            self.assertIn('evidence: '+cb.LIBRARY['effects']['evidence'],texts[1])
            self.assertIn('ACTUAL APPROVED MUSIC FOR THIS EDIT',texts[1])
            self.assertIn('Approved test rhythm',texts[1])
            self.assertIn(json.dumps(music['timing']['attack_frames']),texts[1])
            self.assertIn('camera',edit_schema['properties']['shots']['items']['properties'])
            self.assertIn('focal',edit_schema['properties']['shots']['items']['properties'])
            self.assertEqual(plan['music']['sha256'],music['sha256'])
            self.assertGreater(plan['music']['at'],0)
            self.assertEqual(plan['music']['at']*30,edit_schema['properties']['music_start_frame']['enum'][1])
            self.assertEqual(plan['shots'][3]['focal'],[0.2,0.8])
            self.assertEqual(plan['shots'][3]['camera'],'pull')
            self.assertEqual(render.MO.camera_params(plan['shots'][3])[2:],(.2,.8))
            # Use the actual audio mixer on the selected source and offset, not another render.
            sound_shots=[dict(x,owner_audio_mute=True) for x in plan['shots']]
            mix=render.compose_owner_audio(sound_shots,plan['boundaries'],tmp,music=plan['music'])
            from_zero=render.compose_owner_audio(sound_shots,plan['boundaries'],tmp,music=dict(plan['music'],at=0))
            self.assertFalse(np.array_equal(mix,from_zero))
            # Reference JPEGs are the exact repo files, not their names or descriptions.
            for sheet in cb.benchmark_sheets_for(cb.brief_for('The_Hunt')):
                path=Path(direct.ROOT)/'docs'/'video-benchmarks'/sheet
                label='HOUSE VISUAL BENCHMARK (reference only, not source footage): '+Path(path).stem
                self.assertIn(label,texts[1])
                expected=Path(path).read_bytes()
                ref=next(p for p in messages[1] if p['type']=='image_url' and
                         base64.b64decode(p['image_url']['url'].split(',',1)[1])==expected)
                self.assertEqual(ref['image_url']['detail'],'high')
            self.assertEqual(sum(p['type']=='image_url' for p in messages[1]),1+len(cb.benchmark_sheets_for(cb.brief_for('The_Hunt'))))
        self.assertEqual(plan['story']['profile'],cb.brief_for('The_Hunt')['profile']['name'])
        self.assertEqual(plan['story']['shot_roles'],['A hunt','Open the hunt','Open the hunt','Inspect it','Still looking'])
        self.assertEqual(plan['boundaries'][0]['sound'],'cut')

    def test_director_can_author_variable_count_order_repeats_and_short_cuts(self):
        import creative_brief as cb,jsonschema
        sources=[source(f'{i}.mp4',screen=i==0,audio=False) for i in range(10)]
        for i,clip in enumerate(sources):clip['capture_order']=i
        sources[0]['policy']['windows']=[dict(start=0,end=2.5,use='inspection',evergreen=False)]
        slots,aliases,_=direct.owner_slot_catalog(sources,{})
        arc=dict(series='The_Hunt',setup='A hunt',turn='Inspection',payoff='A decision',ending='Still looking',recipe='sourcing_run',profile='Story_Cut',journey='Next hunt',caption='Still looking',
                 beats=[dict(beat='hunt_opening',source='s01',purpose='Hunt',effect='continuity'),dict(beat='hunt_moment',source='s02',purpose='Inspection',effect='payoff')],callback=None)
        schema=direct.free_edit_choices(direct.owner_plan_schema(slots,aliases),slots,aliases)
        for key in ('story','sources_seen'):
            schema['properties'].pop(key);schema['required'].remove(key)
        schema['properties']['caption']={'type':'string'};schema['required'].append('caption')
        preferences=[dict(source='s03',frames=75),dict(source='s01',piece='footage',frames=46,technique='message_crop')]
        preferences += [dict(source='s08' if i%2 else 's03',start=5,frames=5+i%8,beat='hunt_moment') for i in range(20)]
        preferences += [dict(source='s02',frames=75)]
        cut=complete_fixture(schema,preferences)
        jsonschema.Draft202012Validator(schema).validate(cut)
        plan,errors=direct.bind_frame_edit(dict(cut,story=arc,sources_seen={a:'Observed' for a in aliases}),slots,aliases,sources)
        self.assertEqual(errors,[]);self.assertEqual(len(plan['shots']),23)
        self.assertEqual([s['output_frames'] for s in plan['shots'][2:22]],[5+i%8 for i in range(20)])
        self.assertEqual(plan['shots'][2]['src'],plan['shots'][4]['src'])
        plan=direct.EC.editorial_intent(plan,sources,cb.brief_for(arc['series']))
        self.assertEqual(direct.validate(plan,sources,'',{},owner_bundle=True),[])
        self.assertEqual(direct.story_problems(plan,sources,'',aliases),[])
        compiled,errors=direct.EC.compile_plan(plan,sources,None)
        self.assertEqual(errors,[]);self.assertEqual(len(compiled['shots']),23)
        bad=copy.deepcopy(cut);bad['shots'][1]['selection']['duration_frames']=100
        self.assertTrue(direct.bind_frame_edit(bad,slots,aliases,sources)[1])
        bad=copy.deepcopy(cut);bad['shots'][2]['selection']['duration_frames']=2
        self.assertTrue(direct.bind_frame_edit(bad,slots,aliases,sources)[1])

    def test_free_archive_retains_mixed_montage_compiler(self):
        import creative_brief as cb
        sources=[source(f'{i}.mp4',audio=False) for i in range(5)]
        for i,clip in enumerate(sources):
            clip['capture_order']=i
            if i%2:clip['kind']='still'
        slots,aliases,_=direct.owner_slot_catalog(sources,{})
        schema=direct.free_edit_choices(direct.owner_plan_schema(slots,aliases),slots,aliases)
        ids=[next(k for k,v in slots.items() if v['src']==src['src'] and v['dur']==1.25) for src in sources[1:4]]
        cut=complete_fixture(schema,[dict(frames=75),dict(piece='footage',selection=dict(slot=ids[0],piece='footage'),technique='montage',beat='accelerating_distinct_photo_or_find_montage',details=dict(montage_slots=ids,montage_curve='exponential')),dict(source='s05',frames=75)])
        plan,errors=direct.bind_frame_edit(cut,slots,aliases,sources)
        self.assertEqual(errors,[])
        compiled,errors=direct.EC.compile_plan(plan,sources)
        self.assertEqual(errors,[])
        self.assertEqual([direct.EC.frames(x) for x in compiled['shots'] if x.get('montage_curve')],direct.EC.montage_lengths(3,'exponential'))

    def test_semantic_moment_preserved_and_full_graphics_available(self):
        clip=source('semantic.mp4')
        clip.update(seconds=30, moments=[dict(start=18,end=19,description='decisive detail')])
        clip['policy']['windows']=[dict(start=0,end=30,use='inspection',evergreen=False)]
        clip['policy']['owner_review']=True
        slots,_,view=direct.owner_slot_catalog([clip],{'semantic.mp4':[100]*22+[10]*38})
        self.assertTrue(any(x['at']<=18 and x['at']+x['dur']>=19 for x in slots.values()))
        evidence=next(x for x in slots.values() if x['at']<=18 and x['at']+x['dur']>=19 and x['dur']==2.5)
        self.assertIn('tag',evidence['allowed_pieces'])
        self.assertIn('reveal',evidence['allowed_pieces'])
        self.assertTrue(any(x['dur']==5 and 'ladder' in x['allowed_pieces'] for x in slots.values()))
        self.assertTrue(any(x['dur']==6.25 and 'ladder' in x['allowed_pieces'] for x in slots.values()))
        self.assertTrue(any('tag' in x['allowed_pieces'] for x in view[0]['slots']))
        # A real visual tag/reveal is distinct from proving a sale; screen policy remains fixed.
        screen=source('screen.mp4',screen=True)
        _,_,screen_view=direct.owner_slot_catalog([screen],{})
        self.assertEqual(screen_view[0]['allowed_pieces'],['footage'])
        # Album/source history analysis may use millisecond timecodes.
        clip['moments']=[]
        clip['analyzed_report']={'moments':[dict(start_ms=22000,end_ms=23000,use='inspection')]}
        options,_,_=direct.owner_slot_catalog([clip],{'semantic.mp4':[100]*22+[10]*38})
        self.assertTrue(any(x['at']<=22 and x['at']+x['dur']>=23 for x in options.values()))

    def test_camera_focal_reaches_actual_original_video_crop(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            picture=Path(tmp)/'field.png'
            arr=np.zeros((120,480,3),np.uint8)
            arr[:,:240]=(255,0,0);arr[:,240:]=(0,0,255)
            Image.fromarray(arr).save(picture)
            subprocess.run(['ffmpeg','-v','error','-loop','1','-i',str(picture),'-t','0.15',
                            '-pix_fmt','yuv420p','-c:v','libx264',str(Path(tmp)/'field.mp4')],check=True)
            left=list(render._source_frames(dict(src='field.mp4',at=0,focal=[0,0.5]),tmp,render.H,1))[0]
            right=list(render._source_frames(dict(src='field.mp4',at=0,focal=[1,0.5]),tmp,render.H,1))[0]
            self.assertGreater(left[:,:,0].mean(),left[:,:,2].mean()+100)
            self.assertGreater(right[:,:,2].mean(),right[:,:,0].mean()+100)

    def test_existing_reviewed_moments_survive_display_review(self):
        import sys
        sys.path.insert(0,str(Path(direct.ROOT)/'scripts/story_history'))
        from mobile_bundles import project_report
        h='a'*64
        memory={'moment_index':{'by':{'source':{h:['a','b']}},'moments':{
            'a':dict(source=h,start_ms=1500,end_ms=3000,use='inspection',scope='visual',evidence='detail'),
            'b':dict(source=h,start_ms=6000,end_ms=8000,use='inspection',scope='visual',evidence='outside')}},
            'labels':{h:{'private':False,'description':'object','objects':['plate']}}}
        review=dict(reviewed=True,scope='owner-private-preview',use='inspection',description='plate',
                    windows=[dict(start=2,end=4,use='inspection',evergreen=False)])
        report=project_report(memory,[h],{h:review})[h]
        self.assertEqual(report['objects'],['plate'])
        self.assertEqual(len(report['moments']),1)
        self.assertEqual((report['moments'][0]['start_ms'],report['moments'][0]['end_ms']),(2000,3000))

    def test_music_candidates_reads_originals_without_moving_or_copying_drive_files(self):
        import os
        import workspace
        from contextlib import chdir
        audio=b'fixture approved audio'
        sha=hashlib.sha256(audio).hexdigest()
        md5=hashlib.md5(audio).hexdigest()
        with tempfile.TemporaryDirectory() as tmp, chdir(tmp):
            root=Path(tmp)
            (root/'config').mkdir(); (root/'media').mkdir()
            (root/'config/music_uploads.json').write_text(json.dumps(dict(tracks=[
                dict(styles=['Story_Cut'],title='Approved',artist='Fixture',sha256=sha,md5=md5)])))
            def ls(args, **kwargs):
                rows=[] if args[2].endswith('03_GOLDEN_SNAPSHOTS') else [
                    {'Name':'approved.mp3','ID':'approved-source','Hashes':{'md5':md5}},
                    {'Name':'approved 2.mp3','ID':'duplicate-source','Hashes':{'md5':md5}},
                    {'Name':'other.mp3','ID':'unapproved-source','Hashes':{'md5':'0'*32}}]
                return json.dumps(rows)
            def fetch(ident,folder):
                self.assertIn(ident,('approved-source','duplicate-source'))
                p=folder/'original.mp3';p.write_bytes(audio);return p
            with patch.object(workspace,'ROOT',root),patch.dict(os.environ,{'RCLONE_CONFIG':'fixture'}), \
                    patch.object(workspace.subprocess,'check_output',side_effect=ls),patch.object(workspace,'fetch',side_effect=fetch) as copy:
                bed=workspace.stage_owner_music(root/'media','Story_Cut','a'*64)
            self.assertEqual(copy.call_count,1)
            self.assertEqual(bed['sha256'],sha)
            self.assertEqual((root/'media'/bed['src']).read_bytes(),audio)
            self.assertEqual(len(json.loads(Path('studio-music.json').read_text())),1)

    def test_approved_music_is_mixed_and_tampered_track_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            music=Path(tmp)/'test.wav'
            subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i',
                'sine=frequency=440:sample_rate=48000','-t','4',str(music)],check=True)
            bed=dict(src=music.name,sha256=hashlib.sha256(music.read_bytes()).hexdigest())
            shots=copy.deepcopy(self.plan['shots'])
            for shot in shots: shot['owner_audio_mute']=True
            cuts=[dict(sound='cut',frames=0)]
            mixed=render.compose_owner_audio(shots,cuts,tmp,music=bed)
            self.assertEqual(mixed.shape,(118400,2))
            self.assertGreater(float(np.max(np.abs(mixed[30000:90000]))),.01)
            bed['sha256']='0'*64
            with self.assertRaisesRegex(ValueError,'checksum|bytes changed'):
                render.compose_owner_audio(shots,cuts,tmp,music=bed)

    def test_real_message_crop_is_visible_evidence_without_forcing_graphic(self):
        screen=source('screen.mp4',screen=True)
        sources=[source('a.mp4'),screen,source('b.mp4')]
        shots=[dict(src='a.mp4',piece='hook',at=0,dur=2.5,source_use='inspection'),
               dict(src='screen.mp4',piece='footage',at=0,dur=2.5,source_use='inspection',
                    screen_crop=dict(x=100,y=200,w=800,h=600)),
               dict(src='b.mp4',piece='footage',at=0,dur=2.5,source_use='inspection'),
               dict(src='b.mp4',piece='sticker',at=2.5,dur=2.5,source_use='inspection')]
        plan=dict(shots=shots,sources_seen={s['src']:'evidence' for s in sources})
        self.assertNotIn('Need a visible evidence beat',direct.validate(plan,sources,'',{},owner_bundle=True))
        del shots[1]['screen_crop']
        self.assertIn('Need a visible evidence beat',direct.validate(plan,sources,'',{},owner_bundle=True))

    def test_caption_punctuation_is_mechanical_not_a_new_story(self):
        story=dict(caption='Another $20! Still hunting!',series='Twenty_Dollar_Come_Up')
        adjustments=[]
        direct.normalize_owner_caption(story,adjustments)
        self.assertEqual(story['caption'],'Another $20. Still hunting.')
        self.assertEqual(story['series'],'Twenty_Dollar_Come_Up')
        self.assertEqual(len(adjustments),1)

    def test_story_and_valid_handle(self):
        self.assertEqual(direct.story_problems(self.plan,self.sources),[])

    def test_boundary_required_and_caption_has_evidence(self):
        bad=copy.deepcopy(self.plan);bad['boundaries']=[]
        self.assertTrue(direct.story_problems(bad,self.sources))
        bad=copy.deepcopy(self.plan);bad['story']['caption']='Sold for $140'
        self.assertTrue(direct.story_problems(bad,self.sources,'Bought for $20'))
        self.assertFalse(direct.story_problems(bad,self.sources,'Sold for $140'))

    def test_reject_screen_or_sensitive_or_out_of_range_audio(self):
        bad=copy.deepcopy(self.sources);bad[1]['policy']['subject']='screen'
        self.assertTrue(direct.story_problems(self.plan,bad))
        bad=copy.deepcopy(self.sources);bad[1]['policy']['sensitive_seconds']=[1]
        self.assertTrue(direct.story_problems(self.plan,bad))
        bad=copy.deepcopy(self.plan);bad['shots'][1]['at']=0
        self.assertTrue(direct.story_problems(bad,self.sources))
        bad=copy.deepcopy(self.sources);bad[1]['has_audio']=False
        self.assertTrue(direct.story_problems(self.plan,bad))

    def test_slots_include_evidence_and_legal_audio_handles(self):
        slots,aliases,view=direct.owner_slot_catalog(self.sources,{'a.mp4':[10]*12,'b.mp4':[10]*12})
        self.assertTrue(slots)
        self.assertEqual(set(aliases.values()),{'a.mp4','b.mp4'})
        self.assertTrue(any(x['moments'] for x in view[0]['slots']))
        self.assertTrue(any(x['audio_before_frames']>0 for x in view[1]['slots']))
        for row in view:
            for slot in row['slots']:
                self.assertGreaterEqual(slot['at']-slot['audio_before_frames']/30,-1e-6)
                self.assertLessEqual(slot['at']+slot['dur']+slot['audio_after_frames']/30,6+1e-6)
        bad=copy.deepcopy(self.sources);bad[1]['policy']['subject']='screen'
        _,_,view=direct.owner_slot_catalog(bad,{})
        self.assertTrue(all(x['audio_before_frames']==x['audio_after_frames']==0 for x in view[1]['slots']))

    def test_audio_lead_and_tail_keep_picture_duration(self):
        # Real decoded PCM from generated, non-user audiovisual fixture files.
        with tempfile.TemporaryDirectory() as tmp:
            for name,freq in [('a.mp4',330),('b.mp4',660)]:
                subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','color=black:s=64x64:r=24',
                    '-f','lavfi','-i',f'sine=frequency={freq}:sample_rate=48000','-t','6',
                    '-c:v','libx264','-c:a','aac',str(Path(tmp)/name)],check=True)
            shots=copy.deepcopy(self.plan['shots'])
            shots[0]['owner_audio_mute']=True
            lead=render.compose_owner_audio(shots,self.plan['boundaries'],tmp)
            self.assertEqual(lead.shape,(118400,2))
            self.assertEqual(float(np.max(np.abs(lead[:35000]))),0)
            self.assertGreater(float(np.max(np.abs(lead[40000:60000]))),0.01)
            shots[0]['owner_audio_mute']=False
            shots[1]['owner_audio_mute']=True
            tail=render.compose_owner_audio(shots,[dict(sound='tail',frames=12)],tmp)
            self.assertEqual(tail.shape,(118400,2))
            self.assertGreater(float(np.max(np.abs(tail[60000:80000]))),0.01)
            self.assertEqual(float(np.max(np.abs(tail[90000:]))),0)
            cut=render.compose_owner_audio(shots,[dict(sound='cut',frames=0)],tmp)
            self.assertEqual(float(np.max(np.abs(cut[60000:]))),0)

    def test_owner_caption_and_audio_preview_require_matching_private_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            video=Path(tmp)/'owner.mp4'
            subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','color=black:s=1080x1920:r=24',
                '-f','lavfi','-i','sine=frequency=330:sample_rate=48000','-t','0.5',
                '-c:v','libx264','-threads','2','-preset','ultrafast','-c:a','aac',str(video)],check=True)
            sha=hashlib.sha256(video.read_bytes()).hexdigest()
            brief=dict(voice='dry',source='existing Bible')
            brief_sha=hashlib.sha256(json.dumps(brief,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
            plan=copy.deepcopy(self.plan)
            plan.update(creative_brief=brief,creative_brief_sha256=brief_sha,
                        studio=dict(reel=sha,sources={'a.mp4':{'sha256':'a'*64}}))
            plan_path=Path(tmp)/'owner.plan.json'
            plan_path.write_text(json.dumps(plan))
            receipt=dict(review_only=True,qa=dict(technical_checks=True,editorial_approval=None),sha256=sha,
                plan_sha256=hashlib.sha256(plan_path.read_bytes()).hexdigest(),sources=plan['studio']['sources'],
                creative=dict(bundle='b'*64,series=plan['story']['series'],caption=plan['story']['caption'],
                              brief_sha256=brief_sha))
            writes={}
            def write(key,value): writes[key]=value
            result=publisher_films.stage(receipt,video,0,write,plan_path)
            self.assertEqual(result['caption'],plan['story']['caption'])
            self.assertEqual(result['sha'],sha)
            self.assertTrue(writes)
            bad=copy.deepcopy(receipt);bad['creative']['caption']='Different caption'
            writes.clear()
            self.assertIsNone(publisher_films.stage(bad,video,0,write,plan_path))
            self.assertFalse(writes)
            self.assertIsNone(publisher_films.stage(receipt,video,0,write,None))
            bad=copy.deepcopy(receipt);bad['plan_sha256']='0'*64
            self.assertIsNone(publisher_films.stage(bad,video,0,write,plan_path))
            self.assertFalse(writes)

    def test_explicit_review_preserves_prior_immutable_delivery(self):
        import sys
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'story_history'))
        from sync_mobile_bundles import review_path_set
        bundle='a'*64
        name='studio-bundle-'+bundle
        paths={f'previews/{name}.mp4',f'previews/{name}.plan.json',f'review/{name}.json','unrelated'}
        copy_paths=paths.copy()
        self.assertIsNone(review_path_set(paths,'bundle-'+bundle))
        self.assertEqual(review_path_set(paths,'bundle-'+bundle,bundle),{'unrelated'})
        self.assertEqual(paths,copy_paths)
        self.assertIsNone(review_path_set(paths-{f'review/{name}.json'},'bundle-'+bundle,bundle))
        self.assertIsNone(review_path_set(paths,'bundle-'+'b'*64,bundle))

    def test_original_room_tone_only_from_catalogued_nonspeech(self):
        src=source('a.mp4')
        src['policy']['subject']='road'
        src['unattributed_speech_context']=[dict(start_ms=0,end_ms=2500,text='speech')]
        slots,aliases,view=direct.owner_slot_catalog([src],{})
        eligible=[(k,v) for k,v in slots.items() if v.get('ambience')]
        self.assertTrue(eligible)
        self.assertTrue(all(v['at']>=2.5 for _,v in eligible))
        bed,selected=eligible[0]
        bound,problems=direct.bind_owner_slots(dict(shots=[],ambience_slot=bed),slots,aliases)
        self.assertFalse(problems)
        self.assertEqual(bound['audio_bed']['src'],'a.mp4')
        src['unattributed_speech_context']=[dict(start_ms=0,end_ms=6000,text='speech')]
        slots,aliases,view=direct.owner_slot_catalog([src],{})
        self.assertFalse(any(v.get('ambience') for v in slots.values()))
        _,errors=direct.bind_owner_slots(dict(shots=[],ambience_slot=bed),slots,aliases)
        self.assertTrue(errors)

    def test_bounded_loudness_matching_and_bed_under_muted_picture(self):
        quiet=np.full((48000,2),0.04,dtype=np.float32)
        loud=np.full((48000,2),0.16,dtype=np.float32)
        self.assertAlmostEqual(float(np.mean(quiet*render.audio_gain(quiet))),
                               float(np.mean(loud*render.audio_gain(loud))),places=2)
        self.assertEqual(render.audio_gain(np.zeros((48000,2),dtype=np.float32)),1.0)
        shots=copy.deepcopy(self.plan['shots'])
        shots[1]['owner_audio_mute']=True
        ambience=dict(src='b.mp4',at=2,dur=1.25)
        def fake_source(s,media):
            return None if s.get('owner_audio_mute') else s['src']
        def fake_samples(src,at,dur):
            return np.full((round(dur*48000),2),0.12 if src else 0,dtype=np.float32)
        with patch.object(render,'audio_source',fake_source),patch.object(render,'get_samples',fake_samples):
            audio=render.compose_owner_audio(shots,[dict(sound='cut',frames=0)],'',ambience)
        self.assertEqual(audio.shape,(118400,2))
        self.assertGreater(float(np.mean(np.abs(audio[75000:105000]))),0.01)
        self.assertLess(float(np.max(np.abs(audio))),0.95)

if __name__=='__main__':
    unittest.main()


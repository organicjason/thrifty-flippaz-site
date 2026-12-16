"""Focused tests of actual request, compilation, source frames, and verified callback receipts."""
import hashlib, io, json, os, tempfile, unittest, subprocess
from pathlib import Path
from unittest.mock import Mock, patch
import numpy as np
import direct, edit_compiler as ec, render, workspace
from test_story_continuity import source

def join(**kw):
    return dict(dict(picture='cut',why='Continue the relevant action',sound='cut',frames=0),**kw)

class CompilerTest(unittest.TestCase):
    def test_short_approved_ending_catalog_schema_and_saved_replay(self):
        # The production run failed after choosing a 1.25s sticker in a
        # two-second reviewed window. Reproduce the exact constraint, no private media.
        clip=source('ending.mp4')
        clip['seconds']=10
        clip['policy']['windows']=[dict(start=8,end=10,use='inspection',evergreen=False)]
        slots,aliases,view=direct.owner_slot_catalog([clip],{})
        key=next(k for k,v in slots.items() if v['at']==8 and v['dur']==1.25)
        self.assertNotIn('sticker',slots[key]['allowed_pieces'])
        self.assertNotIn('sticker_pop_ending',slots[key]['techniques'])
        schema=direct.constrain_edit_choices(direct.owner_plan_schema(slots,aliases),slots)
        groups=schema['properties']['shots']['items']['properties']['selection']['anyOf']
        legal=next(g for g in groups if key in g['properties']['slot']['enum'])
        self.assertNotIn('sticker',legal['properties']['piece']['enum'])
        raw=dict(shots=[dict(slot=key,piece='sticker',beat='ending',lines=['Still looking'],tag='Next stop')],boundaries=[])
        plan,errors=direct.bind_owner_slots(raw,slots,aliases)
        self.assertEqual(errors,[])
        shot=plan['shots'][0]
        self.assertEqual((shot['src'],shot['at'],shot['dur']),('ending.mp4',8,1.25))
        self.assertEqual((shot['piece'],shot['lines'],shot['foot']),('signoff',['Still looking'],'Next stop'))
        # New model submissions use the bound schema rather than independent enums.
        new=dict(shots=[dict(selection=dict(slot=key,piece='signoff'),beat='ending',lines=['Still looking'])],boundaries=[])
        self.assertEqual(direct.bind_owner_slots(new,slots,aliases)[1],[])
        for slot in slots.values():
            for piece,count in slot['graphic_rows'].items():
                self.assertLessEqual(render.piece_min_frames(piece,rows=count),round(slot['dur']*24))

    def test_effect_and_profile_reach_actual_pixels_and_music(self):
        import creative_brief as cb
        clip=source('a.jpg');clip['kind']='still'
        brief=cb.brief_for('The_Hunt')
        plan=dict(story=dict(beats=[dict(beat='detail',effect='emphasis')]),
                  shots=[dict(src='a.jpg',at=0,dur=2.5,piece='callout',beat='detail',
                              label='Detail',technique='detail_callout_underline')],
                  boundaries=[])
        music=dict(src='fixture.wav',at=0,timing=dict(attack_frames=[8],attacks=[]))
        bound=ec.editorial_intent(plan,[clip],brief,music)
        p,err=ec.compile_plan(bound,[clip],music)
        self.assertEqual(err,[])
        self.assertEqual(p['shots'][0]['graphic_attack_frame'],8)
        self.assertIn('detail_callout_underline',p['editorial_decisions']['shots'][0]['matched'])
        self.assertEqual(p['shots'][0]['profile_grade'],brief['profile']['parameters']['grade'])
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            Image.new('RGB',(108,192),(80,120,160)).save(Path(tmp)/'a.jpg')
            active=next(render.shot_frames_b(p['shots'][0],tmp))
            control=dict(p['shots'][0]);control.pop('profile_grade')
            original=next(render.shot_frames_b(control,tmp))
            self.assertFalse(np.array_equal(active[:400],original[:400]))
        # Actual speech elsewhere must not block the selected silent moment.
        clip=source('talk.mp4')
        clip['unattributed_speech_context']=[dict(start_ms=0,end_ms=500)]
        self.assertTrue(ec.eligible(dict(at=2,dur=1.25),clip))
        self.assertFalse(ec.eligible(dict(at=0,dur=1.25),clip))

    def test_all_shot_auto_sync_choices_resolve_before_compilation(self):
        import creative_brief as cb
        clip=source('a.mp4')
        brief=cb.brief_for('The_Hunt')
        music=dict(at=0,timing=dict(attack_frames=[8],attacks=[]))
        for piece,effect in [('footage','continuity'),('callout','emphasis')]:
            for track in (None,music):
                for anchor in (None,'auto','grid'):
                    with self.subTest(piece=piece,music=bool(track),anchor=anchor):
                        plan=dict(story=dict(beats=[dict(beat='detail',effect=effect)]),
                            shots=[dict(src='a.mp4',at=0,dur=2.5,piece=piece,beat='detail',label='Detail',sync_anchor=anchor)],
                            boundaries=[])
                        resolved=ec.editorial_intent(plan,[clip],brief,track)
                        result,errors=ec.compile_plan(resolved,[clip],track)
                        self.assertEqual(errors,[])
                        expected='attack' if piece=='callout' and track and anchor!='grid' else 'grid'
                        self.assertEqual(result['shots'][0].get('sync_anchor') or 'grid',expected)

    def test_music_boundaries_and_graphic_entrance(self):
        src=[source('a.mp4'),source('b.mp4'),source('c.mp4')]
        shots=[dict(src=s['src'],at=0,dur=2.5,piece='footage',beat='a') for s in src]
        shots[2].update(piece='reveal',lines=['Found','A real find'],sync_anchor='attack')
        music=dict(at=.5,timing=dict(attack_frames=[75,132+3],attacks=[dict(frame=75,strength=1.0)]))
        p,errors=ec.compile_plan(dict(shots=shots,boundaries=[join(sync_anchor='attack'),join()]),src,music)
        self.assertEqual(errors,[])
        self.assertEqual([ec.frames(s) for s in p['shots']],[63,57,60])
        self.assertEqual(p['boundaries'][0]['resolved_attack_frame'],63)
        self.assertEqual(p['shots'][2]['graphic_attack_frame'],3)
        # No music means no arbitrary snap or duration change.
        old=dict(shots=shots,boundaries=[join(),join()])
        self.assertEqual(ec.compile_plan(old,src)[0],old)

    def test_real_decoded_speed_curve_and_transition_pixels(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'test.mp4'
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=160x90:rate=24','-t','1.25',
                            '-pix_fmt','yuv420p','-c:v','libx264',str(path)],check=True)
            shot=dict(src=path.name,piece='footage',at=0,dur=1.25,source_dur=1.25,output_frames=30)
            with patch.object(render,'W',160):
                plain=list(render._source_frames(shot,tmp,90,30))
                ramp=list(render._source_frames(dict(shot,speed_ramp='hero_slowmo'),tmp,90,30))
            self.assertEqual(len(plain),len(ramp)); self.assertTrue(np.array_equal(plain[0],ramp[0]))
            self.assertTrue(np.array_equal(plain[-1],ramp[-1]))
            self.assertFalse(np.array_equal(plain[6],ramp[6]))
            old=np.zeros((24,40,3),np.uint8);new=old.copy();new[:,:,0]=240
            for kind in ('cross_dissolve','whip_pan','flash_cut','zoom_punch'):
                # A patterned reveal demonstrates a real change, not metadata.
                pattern=new.copy();pattern[:,20:]=255
                self.assertFalse(np.array_equal(render.transition_frame(old,pattern,kind,1,6,[.2,.7]),pattern))
            p,err=ec.compile_plan(dict(shots=[dict(shot,speed_ramp='snap_in'),dict(shot,src='b.mp4')],
                                      boundaries=[join(picture='cross_dissolve')]),[source(path.name),source('b.mp4')])
            self.assertEqual(err,[]);self.assertEqual(p['boundaries'][0]['picture_frames'],6)
            self.assertTrue(p['shots'][0]['owner_audio_mute'])

    def test_compiled_render_exact_frames_and_graphic_pixel_sync(self):
        with tempfile.TemporaryDirectory() as tmp:
            from PIL import Image
            for name,color in [('a.png','red'),('b.png','blue')]:
                Image.new('RGB',(160,288),color).save(Path(tmp)/name)
            a=dict(src='a.png',piece='footage',at=0,dur=13/24,output_frames=13)
            b=dict(src='b.png',piece='footage',at=0,dur=17/24,output_frames=17)
            out=Path(tmp)/'compiled.mp4'
            p=dict(shots=[a,b],boundaries=[join(picture='cross_dissolve',picture_frames=6)])
            with patch.object(render,'W',160),patch.object(render,'H',288):
                render.render(p,tmp,str(out))
            self.assertEqual(workspace.frames(out),30)
            # Actual rendered price reveal shifts its gold emphasis from the old cue.
            card=dict(piece='reveal',dur=2.5,lines=['A find','The reveal'])
            def frame_at(s):
                gen=render.shot_frames_b(s,tmp)
                try:
                    for _ in range(5):frame=next(gen)
                    return frame
                finally:gen.close()
            self.assertFalse(np.array_equal(frame_at(card),frame_at(dict(card,graphic_attack_frame=2))))

    def test_mixed_montage_block_clips_inside_selected_handles(self):
        src=[source('a.mp4'),source('b.jpg'),source('c.mp4'),source('d.jpg')]
        for i,s in enumerate(src):
            s['capture_order']=i
            if s['src'].endswith('.jpg'):s['kind']='still'
        slots,aliases,_=direct.owner_slot_catalog(src,{})
        ids=[next(k for k,v in slots.items() if v['src']==s['src'] and v['dur']==1.25) for s in src]
        raw=dict(shots=[dict(slot=ids[0],montage_slots=ids,montage_curve='exponential',beat='hunt',piece='footage')],
                 boundaries=[])
        p,err=direct.bind_owner_slots(raw,slots,aliases)
        self.assertEqual(err,[]);self.assertEqual(len(p['boundaries']),3)
        p,err=ec.compile_plan(p,src)
        self.assertEqual(err,[])
        lengths=[s['output_frames'] for s in p['shots']]
        self.assertEqual(lengths,ec.montage_lengths(4,'exponential'))
        self.assertEqual(lengths[0],29);self.assertEqual(lengths[-1],4)
        for s in p['shots']:
            if s['src'].endswith('.mp4'):
                self.assertGreaterEqual(s['at'],s['approved_interval'][0])
                self.assertLessEqual(s['at']+s['source_dur'],s['approved_interval'][1]+1e-7)
        self.assertEqual(len(ec.montage_lengths(40,'exponential')),40)
        src[0]['unattributed_speech_context']=[{'start_ms':0,'end_ms':300}]
        _,err=ec.compile_plan(direct.bind_owner_slots(raw,slots,aliases)[0],src)
        self.assertTrue(err)

    def test_confirmed_callbacks_and_actual_inset_frames(self):
        sha='a'*64;bad='b'*64
        receipt=dict(sha256=sha,creative=dict(series='The_Hunt',caption='Vintage denim inspection'),qa=dict(technical_checks=True))
        other=dict(receipt,sha256=bad)
        posted={'film-'+sha:dict(media_id='verified-id',film_confirmed=dict(sha256=sha,remote='verified-id',at=10)),
                'film-'+bad:dict(media_id='attempted-id')}
        c=workspace.callback_candidates(posted,[receipt,other],'denim inspection')
        self.assertEqual([x['story_id'] for x in c],['film-'+sha])
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'published.mp4'
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=c=red:s=180x320:r=24','-t','1.5',
                            '-pix_fmt','yuv420p','-c:v','libx264',str(path)],check=True)
            shot=dict(piece='footage',dur=2.5,callback_media=dict(src=path.name,sha256=hashlib.sha256(path.read_bytes()).hexdigest(),at=0))
            gen=render.shot_frames_b(shot,tmp)
            try:
                for i in range(7):frame=next(gen)
                self.assertGreater(int(frame[300,700,0]),200);self.assertLess(int(frame[300,700,1]),40)
            finally:gen.close()
            self.assertEqual(workspace.names({'shots':[shot]}),[path.name])

    def test_existing_publisher_ledger_to_verified_drive_file(self):
        data=b"fixture archive bytes";sha=hashlib.sha256(data).hexdigest();md5=hashlib.md5(data).hexdigest()
        name='studio-bundle-'+'c'*64
        raw=json.dumps({'shots':[{'piece':'hook','dur':2.5},{'piece':'reveal','dur':2.5}]}).encode()
        review=dict(sha256=sha,md5=md5,plan_sha256=hashlib.sha256(raw).hexdigest(),
                    creative=dict(series='The_Hunt',caption='Denim inspection',bundle='fixture',thread=dict(beat='shopping/bet')),qa=dict(technical_checks=True))
        posted={'film-'+sha:dict(media_id='remote',film_confirmed=dict(sha256=sha,remote='remote',at=10))}
        def rclone(args,**kw):
            if args[1:3]==['lsjson','tf:02_INDEXED_VAULT/_pipeline/review']:
                return json.dumps([dict(Name=name+'.json',ModTime='2026-12-16')]).encode()
            if args[1]=='cat' and args[2].endswith('/review/'+name+'.json'):return json.dumps(review).encode()
            if args[1]=='cat' and args[2].endswith('.plan.json'):return raw
            if args[1]=='lsjson' and args[2].endswith('.mp4'):
                return json.dumps(dict(ID='fixture-drive-id',Hashes={'md5':md5})).encode()
            raise AssertionError(args)
        def fetch(ident,folder):
            self.assertEqual(ident,'fixture-drive-id')
            p=folder/'prior.mp4';p.write_bytes(data);return p
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{'RCLONE_CONFIG':'fixture'}), \
             patch('urllib.request.urlopen',side_effect=lambda *a,**kw:io.BytesIO(json.dumps(posted).encode())), \
             patch.object(workspace.subprocess,'check_output',side_effect=rclone),patch.object(workspace,'fetch',side_effect=fetch):
            history=[]
            records=workspace.available_callbacks('Denim inspection',history_out=history)
            self.assertEqual(len(records),1)
            self.assertEqual(history[0]['receipt']['creative']['thread']['beat'],'shopping/bet')
            history=[]
            self.assertEqual(workspace.available_callbacks('unrelated-word',history_out=history),[])
            self.assertEqual(history[0]['destination_id'],'remote')
            cwd=os.getcwd()
            try:
                os.chdir(tmp)
                result=workspace.stage_callback(records[0],tmp)
                self.assertEqual(result['at'],2.5)
                self.assertEqual((Path(tmp)/result['src']).read_bytes(),data)
                self.assertEqual(json.loads(Path('studio-callback.json').read_text())[result['src']]['sha256'],sha)
            finally:os.chdir(cwd)

    def test_director_actual_http_schema_to_compiled_plan(self):
        import openai_budget
        src=[source(f'{i}.mp4',audio=False) for i in range(10)]
        for i,s in enumerate(src):
            s['capture_order']=i;s['description']='Denim inspection'
        src[6]['src']='06.jpg';src[6]['kind']='still'
        slots,aliases,view=direct.owner_slot_catalog(src,{})
        def slot(i,d):
            return next(k for k,v in slots.items() if v['src']==src[i]['src'] and v['at']==0 and v['dur']==d)
        key='film-'+'a'*64
        cb=dict(story_id=key,reason='Earlier denim inspection gives context',thread=None,beat=None,evidence=[])
        arc=dict(series='The_Hunt',recipe='sourcing_run',setup='A hunt',turn='Inspection',
                 payoff='A decision',journey='Another hunt',ending='Still looking',caption='On the hunt',
                 beats=[dict(beat='hunt_opening',purpose='Open the hunt',source='s01',effect='open_loop'),
                        dict(beat='hunt_moment',purpose='Inspect it',source='s02',effect='evidence')],callback=cb)
        def shot(i,piece='footage',d=2.5,**kw):
            return dict(dict(slot=slot(i,d),beat='hunt_opening' if i==0 else 'hunt_moment',piece=piece),**kw)
        shots=[shot(0,'hook',lines=['A hunt']),shot(1,callback_flashback=True),
               shot(2,speed_ramp='hero_slowmo'),shot(3),shot(4),
               shot(5,d=1.25,montage_curve='exponential',montage_slots=[slot(i,1.25) for i in (5,6,7)]),
               shot(8,'reveal',lines=['Denim','The details'],sync_anchor='attack'),
               shot(9,'signoff',lines=['Still looking'])]
        boundaries=[join() for _ in range(len(shots)-1)]
        boundaries[1]=join(picture='whip_pan')
        boundaries[3]=join(sync_anchor='attack')
        for shot_data in shots:
            shot_data['selection']={k:shot_data.pop(k) for k in ('slot','piece')}
            shot_data['technique']=None
        cut=dict(shots=shots,boundaries=boundaries,ambience_slot=None,music_start_frame=0)
        replies=[dict(story=arc,sources_seen={a:'Denim' for a in aliases}),cut];calls=[]
        def respond(req,**kwargs):
            calls.append(json.loads(req.data));return io.BytesIO(json.dumps(dict(choices=[dict(message=dict(content=json.dumps(replies.pop(0))))],usage={})).encode())
        offered=dict(story_id=key,series='The_Hunt',summary='Previous denim inspection',published_at=10,sha256='a'*64)
        music=dict(src='fixture.wav',title='Approved fixture',artist='Fixture',sha256='b'*64,at=0)
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{'OPENAI_API_KEY':'offline','TF_OWNER_BUNDLE':'f'*64}), \
             patch.object(direct,'retain_owner_diagnostics',side_effect=lambda x: print('DIAGNOSTICS',x[-1]['errors'])),patch.object(direct,'MODEL','gpt-4o'),patch.object(openai_budget,'reserve_studio') as reserve, \
             patch.object(direct.urllib.request,'urlopen',side_effect=respond), \
             patch.object(workspace,'available_callbacks',return_value=[offered]), \
             patch.object(workspace,'stage_callback',return_value=dict(src='verified.mp4',sha256='a'*64,at=0)), \
             patch.object(workspace,'stage_owner_music',return_value=music), \
             patch.object(workspace,'music_edit_cues',return_value=dict(attack_frames=[243,353],start_frames=[0],attacks=[])):
            reserve.return_value.__enter__.return_value=Mock()
            plan=direct.direct_owner_episode([{},dict(content=[dict(type='text',text=json.dumps(view))])],
                                               src,'Denim inspection',{},(slots,aliases),media=tmp)
        self.assertIsNotNone(plan);self.assertEqual(len(calls),2)
        story=calls[0]['response_format']['json_schema']['schema']['properties']['story']['properties']
        self.assertEqual(story['callback']['anyOf'][0]['properties']['story_id']['enum'],[key])
        edit=calls[1]['response_format']['json_schema']['schema']['properties']
        self.assertIn('hero_slowmo',edit['shots']['items']['properties']['speed_ramp']['anyOf'][0]['enum'])
        self.assertIn('cross_dissolve',edit['boundaries']['items']['properties']['picture']['enum'])
        self.assertIn('montage_slots',edit['shots']['items']['properties'])
        self.assertIn('selection',edit['shots']['items']['properties'])
        self.assertNotIn('slot',edit['shots']['items']['properties'])
        self.assertIn('LOCKED BEAT -> EXACT SOURCE SLOT',json.dumps(calls[1]['messages']))
        self.assertIn('editorial_decisions',plan)
        self.assertIn('attack',edit['boundaries']['items']['properties']['sync_anchor']['anyOf'][0]['enum'])
        self.assertIn(key,json.dumps(calls[0]['messages']));self.assertIn('Previous denim inspection',json.dumps(calls[1]['messages']))
        self.assertEqual(plan['shots'][1]['callback_media']['src'],'verified.mp4')
        self.assertEqual(plan['shots'][2]['speed_ramp'],'hero_slowmo')
        self.assertEqual(plan['boundaries'][1]['picture_frames'],6)
        self.assertEqual([ec.frames(s) for s in plan['shots'] if s.get('montage_curve')],ec.montage_lengths(3,'exponential'))
        self.assertEqual(plan['boundaries'][3]['resolved_attack_frame'],243)
        # All controls actually crossed the serialized API and passed normal plan validation.

"""Verify and reuse the existing private Thrifty Flippaz effect assets.
No model jobs and no new renderer. Native Blender scenes are prepared in a
temporary work copy; Studio always encodes the final review.
"""
import argparse
import functools
import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile

from motion import F, FPS, K, to_frames

HERE = Path(__file__).resolve().parent
CATALOG = json.loads((HERE / 'effects_catalog.json').read_text())
ENV = 'TF_VFX_LIBRARY'


def quality_profile(name=None):
    """Registered execution quality. An absent name means the final profile; an
    unknown one is an error, so nothing silently renders at a lower setting."""
    registry = CATALOG['quality_profiles']
    name = registry['default'] if name is None else name
    if name not in registry['profiles']:
        raise ValueError('Unknown Studio quality profile')
    return dict(registry['profiles'][name], name=name, delivery=registry['delivery'])


BT709 = ['-color_range','tv','-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709']


def lossless_args():
    """Intermediate plates: mathematically lossless 4:4:4, tagged so Blender and
    FFmpeg decode the same colour. Never a delivery encode."""
    return ['-c:v','libx264','-preset','ultrafast','-qp','0','-pix_fmt','yuv444p',*BT709]


def sha(path):
    with open(path, 'rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


@functools.lru_cache(maxsize=4)
def verify(root):
    root = Path(root).resolve()
    manifest = root / 'manifest.json'
    if not manifest.is_file() or sha(manifest) != CATALOG['manifest_sha256']:
        raise ValueError('Effects library missing or manifest does not match registered revision')
    for name, digest in json.loads(manifest.read_text())['files'].items():
        p = root / name
        if not p.is_file() or not p.resolve().is_relative_to(root) or sha(p) != digest:
            raise ValueError('Effects asset bytes do not match registered revision')
    return root


def root_from_env():
    root = os.environ.get(ENV)
    if not root:
        raise ValueError('Explicit VFX needs the verified private TF_VFX_LIBRARY')
    return verify(str(Path(root).resolve()))


def install(archive, target):
    archive, target = Path(archive), Path(target).resolve()
    if sha(archive) not in (CATALOG['archive_sha256'],CATALOG.get('expanded_archive',{}).get('sha256')):
        raise ValueError('Effects library archive revision mismatch')
    if target.exists():
        raise ValueError('Choose a fresh effects installation directory')
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        stage = Path(temp)/'library'
        stage.mkdir()
        with zipfile.ZipFile(archive) as z:
            for item in z.infolist():
                name = PurePosixPath(item.filename)
                if name.is_absolute() or '..' in name.parts or stat.S_ISLNK(item.external_attr >> 16):
                    raise ValueError('Unsafe effects archive member')
            z.extractall(stage)
        verify(str(stage))
        if (stage/'external').exists():
            from external_vfx import verified,lock
            for name,item in lock()['files'].items():
                if item['group'] in ('camera','lighting','materials'):
                    verified(stage/'external',name)
        stage.rename(target)
    return verify(str(target))


def validate_shot(shot, *, allow_manual=True):
    """Existing VFX plan data, not a separate director or render timeline."""
    spec = shot.get('vfx')
    if spec is None:
        return
    if not isinstance(spec, dict) or set(spec)-{'nodes','projection','foreground','secondary','portal','finish_secondary_at','trace','analysis'}:
        raise ValueError('Invalid VFX shot controls')
    if shot.get('owner_screen'):
        raise ValueError('VFX may not alter reviewed screen evidence')
    nodes = spec.get('nodes')
    if not isinstance(nodes, list) or len(nodes)>16 or (not nodes and not spec.get('portal') and not (isinstance(spec.get('analysis'),dict) and spec['analysis'].get('depth_provider'))):
        raise ValueError('VFX needs an explicitly selected registered node')
    if not allow_manual:
        raise ValueError('VFX requires an explicitly authored private review plan; no automatic effect selection')
    if shot.get('piece') != 'footage':
        raise ValueError('VFX is only enabled on full-frame footage shots')
    if not shot.get('src') or Path(shot['src']).name != shot['src']:
        raise ValueError('VFX source must be a staged media basename')
    frames = shot.get('output_frames',to_frames(shot.get('dur',0)))
    if type(frames) is not int or frames<1 or frames>FPS*30:
        raise ValueError('Invalid VFX frame window')
    if 'analysis' in spec:
        from external_vfx import validate
        validate(spec['analysis'],frames)
        if 'depth_provider' in spec['analysis'] and (shot.get('captions') or shot.get('callback_media')):
            raise ValueError('Depth analysis requires a clean photographic shot, not a caption or callback composite')
        if spec.get('foreground') or spec.get('projection') or spec.get('secondary'):
            raise ValueError('External tracked/segmented analysis is incompatible with a separate manual plane, matte or dual source')
    for node in nodes:
        if not isinstance(node,dict) or node.get('id') not in CATALOG['node_ids']:
            raise ValueError('Unknown VFX node')
        for key in ('progress_frames','opacity_frames'):
            if key in node:
                k = node[key]
                if not isinstance(k,list) or not k or any(
                    not isinstance(pair,list) or len(pair)!=2 or type(pair[0]) is not int
                    or not 0<=pair[0]<=FPS*30 or type(pair[1]) not in (float,int)
                    or not math.isfinite(pair[1]) or not 0<=pair[1]<=1 for pair in k
                ) or k[0][0]>=frames or any(a[0]>b[0] or (a[0]==b[0] and a[1]!=b[1]) or (b[0]>=frames and a[1]!=b[1]) for a,b in zip(k,k[1:])):
                    raise ValueError('VFX keyframes must be ordered within the shot; trailing constant holds are allowed')
        if 'track_point' in node:
            index=node['track_point']
            points=spec.get('analysis',{}).get('track_points',[])
            if type(index) is not int or not 0<=index<len(points) or node['id'] not in ('reticle.target','optical.loupe') or node.get('track_sign'):
                raise ValueError('Select an existing TAPIR query for the reticle or loupe')
        if node.get('track_sign') and node['id'] not in ('reticle.target','optical.loupe'):
            raise ValueError('Sign measurement is only for the two existing sign nodes')
    secondary = spec.get('secondary')
    if secondary:
        if not isinstance(secondary,dict) or secondary.get('vfx') or secondary.get('owner_screen') or secondary.get('piece')!='footage' or not secondary.get('src') or Path(secondary['src']).name!=secondary['src']:
            raise ValueError('VFX secondary requires a manually reviewed staged footage shot')
        if secondary.get('output_frames',to_frames(secondary.get('dur',0)))!=frames:
            raise ValueError('VFX secondary must have the same frame window')
    elif spec.get('portal') or 'finish_secondary_at' in spec:
        raise ValueError('VFX portal requires a reviewed secondary shot')
    # Trace output is a local review receipt only; no model-supplied filesystem paths.
    if spec.get('trace') and not isinstance(spec['trace'],str):
        raise ValueError('Invalid VFX trace')


def receipt():
    root=root_from_env()
    return {'manifest_sha256':sha(root/'manifest.json'),
            'canvas_version':CATALOG['canvas_version'],
            'adapter':{name:sha(HERE/name) for name in
                       ('effects_catalog.json','effects_library.py','vfx_bridge.py','vfx_bridge.cjs','external_vfx.py','external_vfx_assets.json')}}


def command(args, cwd, env=None):
    subprocess.run([str(x) for x in args], cwd=cwd, env=env, check=True)


def acquisition_recipe(recipe, digest):
    """Resolve the explicitly selected private owner-shot package, not an example fixture."""
    if recipe is None or not isinstance(digest,str) or len(digest)!=64:
        raise ValueError('Optical acquisition requires an owner-authored recipe and manifest SHA-256')
    source=Path(recipe).resolve()
    manifest=source/'recipe_manifest.json'
    if not manifest.is_file() or sha(manifest)!=digest:
        raise ValueError('Acquisition recipe manifest does not match')
    record=json.loads(manifest.read_text())
    if record.get('asset')!='optical-acquisition':
        raise ValueError('Wrong native asset recipe')
    required={'Optical-Acquisition.blend','choreography.json','media/source.mp4','media/interpolated.mp4','plan.json','track-evidence.json'}
    if not required.issubset(record.get('files',{})):
        raise ValueError('Incomplete acquisition recipe')
    for name,h in record['files'].items():
        rel=PurePosixPath(name);path=source/name
        if rel.is_absolute() or '..' in rel.parts or path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(source) or sha(path)!=h:
            raise ValueError('Invalid acquisition asset bytes')
    return source,record


def native_acquisition(root,output,recipe,recipe_sha256,frame=None,scene_output=None,profile=None):
    quality=quality_profile(profile)
    from acquisition_plate import prepare
    root=verify(str(Path(root).resolve()))
    source,record=acquisition_recipe(recipe,recipe_sha256)
    output=Path(output).resolve()
    if output.exists() or output.suffix.lower()!=('.png' if frame is not None else '.mp4'):
        raise ValueError('Choose a fresh acquisition output with the appropriate extension')
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='tf-native-acquisition-') as temp:
        work=Path(temp)/'optical-acquisition';work.mkdir()
        for name in record['files']:
            dest=work/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source/name,dest)
        m=json.loads((work/'choreography.json').read_text())
        if m['frames']!=120 or not 1<=m['type_start']<=m['active_end']<=120:
            raise ValueError('Invalid native acquisition timeline')
        if frame is not None and not 1<=frame<=120:raise ValueError('Native preview frame outside timeline')
        if frame is not None:frame=F(frame)
        m=retime_choreography(m);(work/'choreography.json').write_text(json.dumps(m,indent=2))
        prepare(work,work/'choreography.json')
        (work/'frames').mkdir()
        base=['blender','--disable-autoexec','-b',work/'Optical-Acquisition.blend','-t','8','--python-exit-code','1','--python',HERE/'native_acquisition.py','--',work/'choreography.json']
        # Optional portable native asset delivery; staged actual plate accompanies the scene.
        if scene_output:
            scene_output=Path(scene_output).resolve()
            if scene_output.exists() or scene_output.suffix!='.blend':raise ValueError('Choose fresh native scene output')
            scene_output.parent.mkdir(parents=True,exist_ok=True)
            (scene_output.parent/'media').mkdir(exist_ok=True)
            dest=scene_output.parent/'media'/'prepared-plate.mp4'
            if dest.exists():raise ValueError('Choose fresh native asset directory')
            shutil.copyfile(work/'media'/'prepared-plate.mp4',dest)
            base+=['--scene-output',scene_output]
        if frame is not None:
            command(base+['--preview',str(frame),'--output',output],work,native_env(quality))
            return output
        command(base+['--output',work/'frames'/'frame-'],work,native_env(quality))
        command(['ffmpeg','-v','error','-y','-framerate',str(FPS),'-i','frames/frame-%04d.png','-vf','tpad=stop_mode=clone:stop_duration=2,scale=out_color_matrix=bt709:out_range=tv,format=yuv444p','-frames:v',str(m['frames']),'-an',*lossless_args(),'media/native-composite.mp4'],work)
        select_profile(work/'plan.json',quality)
        command([sys.executable,HERE/'render.py',work/'plan.json',work/'media',output],work,{**os.environ,ENV:str(root)})
    if not output.is_file() or not output.stat().st_size:raise RuntimeError('Acquisition did not reach Studio output')
    return output


def native_env(quality):
    return {**os.environ,'TF_NATIVE_QUALITY':json.dumps(quality)}


def retime_plan(plan):
    """A saved 24 fps effect plan, moved to the delivery clock: same seconds, same keys."""
    if plan.get('timeline_fps')==FPS:return plan
    keys=lambda rows:[[F(r[0]),*r[1:]] for r in rows]
    def shot(s):
        if 'output_frames' in s:s['output_frames']=F(s['output_frames']);s['dur']=s['output_frames']/FPS
        v=s.get('vfx')
        if not v:return
        for node in v.get('nodes',[]):
            for k in ('progress_frames','opacity_frames'):
                if k in node:node[k]=keys(node[k])
        if v.get('portal'):v['portal']=keys(v['portal'])
        if 'finish_secondary_at' in v:v['finish_secondary_at']=F(v['finish_secondary_at'])
        if v.get('foreground'):v['foreground'].update(keys=keys(v['foreground']['keys']),end_frame=F(v['foreground']['end_frame']))
        if 'expand' in (v.get('projection') or {}):v['projection']['expand']=[F(x) for x in v['projection']['expand']]
        a=v.get('analysis') or {}
        if 'frame_window' in a:a['frame_window']=[F(x) for x in a['frame_window']]
        if 'focus_fade_frames' in a:a['focus_fade_frames']=F(a['focus_fade_frames'])
        if v.get('secondary'):shot(v['secondary'])
    for s in plan['shots']:shot(s)
    plan['timeline_fps']=FPS
    return plan


def retime_choreography(m):
    """Sparse native keys authored from frame 1 at 24 fps, on the delivery clock."""
    at=lambda f:1+(f-1)*K
    m=dict(m)
    for k in ('camera','growth','depth','type_position','type_opacity'):m[k]=[[at(r[0]),*r[1:]] for r in m[k]]
    for k in ('type_start','active_end'):m[k]=math.floor(at(m[k])+.5)
    for k in ('frames','approach_frames'):m[k]=F(m[k])
    return m


def select_profile(plan_path, quality):
    """Carry the selected profile in the staged work copy of a sealed plan."""
    plan=retime_plan(json.loads(Path(plan_path).read_text()));plan['quality_profile']=quality['name']
    Path(plan_path).write_text(json.dumps(plan,indent=2))


def native(asset, root, output, frame=None, *, hdri=None, paper=False, camera_rig=None, scene_output=None, birefnet=False, fixture=False, recipe=None, recipe_sha256=None, profile=None):
    """Replay a registered scene using its existing native rig and launchers.
    No automatic track/matte reuse across different footage."""
    item = CATALOG['blender'][asset]
    role=item.get('reference_role')
    if role=='owner-recipe':
        if fixture or hdri or paper or camera_rig or birefnet:raise ValueError('Owner-shot recipe cannot replay a fixture or substitute scene assets')
        return native_acquisition(root,output,recipe,recipe_sha256,frame,scene_output,profile)
    if recipe or recipe_sha256:raise ValueError('Recipe only applies to registered owner-shot native assets')
    if role == 'rejected':
        raise ValueError('Rejected native scene; archived only, no replay')
    if role != 'fixture' or not fixture:
        raise ValueError('Native scene contains bundled example media; explicit --fixture required')
    quality = quality_profile(profile)
    root = verify(str(Path(root).resolve()))
    output = Path(output).resolve()
    if output.exists():
        raise ValueError('Choose a fresh effects output')
    output.parent.mkdir(parents=True, exist_ok=True)
    if frame is not None and not 1<=frame<=item['frames']:
        raise ValueError('Preview frame outside registered native timeline')
    if frame is not None and output.suffix.lower()!='.png':
        raise ValueError('Native still preview must be PNG')
    if frame is None and output.suffix.lower()!='.mp4':
        raise ValueError('Full native replay must be MP4')
    with tempfile.TemporaryDirectory(prefix='tf-native-vfx-') as temp:
        work=Path(temp)/asset
        shutil.copytree(root/'blender'/asset,work)
        (work/'frames').mkdir(exist_ok=True)
        if birefnet:
            if asset!='product-reveal':raise ValueError('BiRefNet still matte is only wired to product reveal')
            from external_vfx import cutout
            from PIL import Image
            import numpy as np
            chore=json.loads((work/'choreography.json').read_text())
            photo=Image.open(work/chore['assets']['photo']).convert('RGB')
            alpha=cutout(root/'external',np.asarray(photo))
            if alpha.min()==alpha.max():raise RuntimeError('BiRefNet returned a degenerate matte')
            Image.fromarray(alpha).save(work/chore['assets']['matte'])
        # All saved scene external links are relative to their own recipe.
        base=['blender','--disable-autoexec','-b',work/item['scene'],'-t','4','--python-exit-code','1']
        if hdri or paper or camera_rig or scene_output:
            if asset!='product-reveal':
                raise ValueError('External native asset bindings currently verified only for product-reveal')
            from external_vfx import verified,unpack
            ext=root/'external'; spec={}
            if hdri:
                if hdri not in ('studio_small_03','studio_small_09'):raise ValueError('Unknown HDRI')
                spec['hdri']=str(verified(ext,'assets/'+hdri+'_2k.hdr'))
            if paper:
                folder=unpack(ext,'assets/Paper001_1K-JPG.zip')
                spec['paper']={'roughness':str(folder/'Paper001_1K-JPG_Roughness.jpg'),'normal':str(folder/'Paper001_1K-JPG_NormalGL.jpg')}
            if camera_rig:
                if camera_rig not in ('DOLLY','CRANE','2D'):raise ValueError('Unknown official rig')
                spec['camera_rig']={'path':str(unpack(ext,'assets/add-on-add-camera-rigs-v1.9.2.zip')),'mode':camera_rig}
            if scene_output:
                scene_output=Path(scene_output).resolve()
                if scene_output.exists() or scene_output.suffix!='.blend':raise ValueError('Choose a fresh .blend scene output')
                spec['scene_output']=str(scene_output)
            # The existing choreography still owns the matched camera and render.
            os.environ['TF_NATIVE_VFX_ASSETS']=json.dumps(spec)
        os.environ['TF_NATIVE_QUALITY']=json.dumps(quality)
        base+=['--python',HERE/'native_external.py']
        if frame is not None:
            # Existing product and ground launchers own their native controls.
            if asset=='product-reveal':
                command(base+['--python',work/'render_manifest.py','--',work/'choreography.json','--preview',str(frame)],work)
                shutil.copyfile(work/'manifest-preview.png',output)
            elif asset=='ground-pulse':
                command(base+['--python',work/'render_manifest.py','--',work/'choreography.json','--preview',str(frame),'--output',output],work)
            else:
                command(base+['-o',work/'frames/frame-','-F','PNG','-f',str(frame)],work)
                shutil.copyfile(work/'frames'/f'frame-{frame:04}.png',output)
            if not output.is_file() or not output.stat().st_size:raise RuntimeError('Native preview missing')
            return output
        if asset=='product-reveal':
            command(base+['--python',work/'render_manifest.py','--',work/'choreography.json'],work)
            command(['bash','assemble.sh',output],work,{**os.environ,ENV:str(root),'STUDIO_RENDER':str(HERE/'render.py')})
        else:
            if asset=='ground-pulse':
                command(base+['--python',work/'render_manifest.py','--',work/'choreography.json','--output',work/'frames/frame-'],work)
            else:
                # Spatial title's original alpha pass is named renders/frame-####.
                dest='renders' if asset=='spatial-title' else 'frames'
                (work/dest).mkdir(exist_ok=True)
                command(base+['-o',work/dest/'frame-','-F','PNG','-a'],work)
            select_profile(work/'plan.json',quality)
            if asset=='spatial-title':
                command(['bash','compose.sh'],work)
            else:
                plate='projected.mp4' if asset=='ground-pulse' else 'masked-plate.mp4'
                command(['ffmpeg','-v','error','-y','-framerate',str(FPS),'-i','frames/frame-%04d.png','-vf','scale=out_color_matrix=bt709:out_range=tv,format=yuv444p',*lossless_args(),work/'media'/plate],work)
            command([sys.executable,HERE/'render.py',work/'plan.json',work/'media',output],work,{**os.environ,ENV:str(root)})
    if not output.is_file() or not output.stat().st_size:
        raise RuntimeError('Native effect replay did not reach Studio output')
    return output


def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest='cmd',required=True)
    sub.add_parser('list')
    v=sub.add_parser('verify');v.add_argument('root')
    i=sub.add_parser('install');i.add_argument('archive');i.add_argument('target')
    n=sub.add_parser('native');n.add_argument('asset',choices=CATALOG['blender']);n.add_argument('root');n.add_argument('output');n.add_argument('--frame',type=int);n.add_argument('--hdri',choices=['studio_small_03','studio_small_09']);n.add_argument('--paper',action='store_true');n.add_argument('--camera-rig',choices=['DOLLY','CRANE','2D']);n.add_argument('--scene-output');n.add_argument('--birefnet',action='store_true');n.add_argument('--fixture',action='store_true');n.add_argument('--recipe');n.add_argument('--recipe-sha256');n.add_argument('--profile',choices=CATALOG['quality_profiles']['profiles'])
    args=p.parse_args()
    if args.cmd=='list':
        from external_vfx import lock
        print(json.dumps({'nodes':CATALOG['node_ids'],'blender':CATALOG['blender'],'external':lock()['files']},indent=2))
    elif args.cmd=='verify':print('COMPLETED verified effects library',verify(str(Path(args.root).resolve())))
    elif args.cmd=='install':print('COMPLETED installed effects library',install(args.archive,args.target))
    else:print('COMPLETED native effect',native(args.asset,args.root,args.output,args.frame,hdri=args.hdri,paper=args.paper,camera_rig=args.camera_rig,scene_output=args.scene_output,birefnet=args.birefnet,fixture=args.fixture,recipe=args.recipe,recipe_sha256=args.recipe_sha256,profile=args.profile))


if __name__=='__main__':main()

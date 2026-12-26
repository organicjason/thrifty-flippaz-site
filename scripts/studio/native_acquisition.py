"""Bind owner-shot acquisition controls to the existing native Blender optical rig.
Like the ground-pulse launcher, animate a few scene controls with native auto-clamped
Bezier curves. No framewise generated graphics, no independent finishing renderer."""
import argparse, json, sys, os
from pathlib import Path
import bpy
sys.path.insert(0,str(Path(__file__).resolve().parent))
from native_external import apply_quality

p=argparse.ArgumentParser();p.add_argument('manifest');p.add_argument('--output',required=True);p.add_argument('--preview',type=int);p.add_argument('--scene-output')
args=p.parse_args(sys.argv[sys.argv.index('--')+1:])
path=Path(args.manifest).resolve();m=json.loads(path.read_text());root=path.parent
s=bpy.context.scene;cam=s.camera
surface=bpy.data.objects['Actual camera plate • deformable optical field']
mod=surface.modifiers['Native lens-field pull']
ids={x.name:x.identifier for x in mod.node_group.interface.items_tree if x.item_type=='SOCKET' and x.in_out=='INPUT'}
title=bpy.data.objects['Typography in the revealed camera composition']
ink=bpy.data.materials['TF | dimensional dark forest lettering'];tree=ink.node_tree
alpha=next(n for n in tree.nodes if n.type=='MIX_SHADER').inputs[0]
receiver=bpy.data.objects['Local lettering shadow receiver']
def easing(owner):
    a=owner.animation_data
    if a and a.action:
        for fc in a.action.fcurves:
            for k in fc.keyframe_points:
                k.interpolation='BEZIER';k.handle_left_type='AUTO_CLAMPED';k.handle_right_type='AUTO_CLAMPED'
def keys(owner,prop,rows):
    for f,v in rows:
        setattr(owner,prop,v);owner.keyframe_insert(prop,frame=f)
for i in bpy.data.images:
    if i.source=='MOVIE':i.filepath=str(root/'media'/'prepared-plate.mp4');i.reload()
for material in surface.data.materials:
    if material and material.use_nodes:
        for n in material.node_tree.nodes:
            if n.type=='TEX_IMAGE' and n.image and n.image.source=='MOVIE':
                n.image_user.frame_duration=m['frames'];n.image_user.use_auto_refresh=True
# Single sparse, continuous native camera path. No measured-frame jitter is injected.
for obj in (cam,surface,title,receiver):obj.animation_data_clear()
tree.animation_data_clear()
keys(cam,'location',m['camera']);cam.rotation_euler=(0,0,0)
easing(cam)
# Fixed target based on the measured held plate. The grab and release share the
# same native Bezier handles; zero growth means the original image plane.
for name,rows in [('Magnification',m['growth']),('Depth Pull',m['depth'])]:
    ident=ids[name]
    for f,v in rows:
        mod[ident]=v;surface.keyframe_insert(data_path=f'modifiers["{mod.name}"]["{ident}"]',frame=f)
mod[ids['Target Center']]=tuple(m['target_world']);mod[ids['Ray Offset']]=(0,0,0)
easing(surface)
# Existing physical type, shadows and site fonts are retained.
keys(title,'location',m['type_position']);easing(title)
for f,v in m['type_opacity']:
    alpha.default_value=v;alpha.keyframe_insert('default_value',frame=f)
easing(tree)
for f,h in [(1,True),(m['type_start']-1,True),(m['type_start'],False),(m['frames'],False)]:
    receiver.hide_render=h;receiver.keyframe_insert('hide_render',frame=f)
for name,body in zip(('Acquisition cue','Headline first line','Headline second line'),m['text']):
    bpy.data.objects[name].data.body=body
s.render.resolution_x=m['resolution'][0];s.render.resolution_y=m['resolution'][1]
s.frame_start=1;s.frame_end=m['frames']
s.render.filepath=os.path.abspath(args.output)
s.render.use_motion_blur=True;s.render.motion_blur_shutter=.27
plate=s.view_layers['TF V7 Native Plate'];front=s.view_layers['TF V7 Foreground']
# The staged choreography is already on the delivery clock.
s.render.fps=json.loads(os.environ['TF_NATIVE_QUALITY'])['delivery']['fps']
apply_quality(s,plate)
comp=s.node_tree;bg=next(n for n in comp.nodes if n.type=='R_LAYERS' and n.layer==plate.name);over=next(n for n in comp.nodes if n.type=='ALPHAOVER');out=next(n for n in comp.nodes if n.type=='COMPOSITE')
s.frame_set(m['active_end'])
if args.scene_output:
    # Save portable scene with its staged plate, before temporary render optimization.
    for i in bpy.data.images:
        if i.source=='MOVIE':i.filepath='//media/prepared-plate.mp4'
    bpy.ops.wm.save_as_mainfile(filepath=args.scene_output,copy=True,relative_remap=False)
    for i in bpy.data.images:
        if i.source=='MOVIE':i.filepath=str(root/'media'/'prepared-plate.mp4')
if args.preview is not None:
    s.frame_set(args.preview);s.render.filepath=args.output;bpy.ops.render.render(write_still=True)
else:
    # Transparent foreground pass is mathematically empty before the type starts.
    # Existing native compositor is restored for all active foreground frames.
    front.use=False;comp.links.new(bg.outputs['Image'],out.inputs['Image'])
    s.frame_start=1;s.frame_end=m['type_start']-1
    bpy.ops.render.render(animation=True)
    front.use=True;comp.links.new(over.outputs[0],out.inputs['Image'])
    s.frame_start=m['type_start'];s.frame_end=m['active_end']
    bpy.ops.render.render(animation=True)

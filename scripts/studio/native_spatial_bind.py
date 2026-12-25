"""Run within Blender against the verified native spatial-title scene."""
import bpy
import json
import sys
from mathutils import Matrix
from pathlib import Path

binding, output=sys.argv[sys.argv.index('--')+1:]
data=json.loads(Path(binding).read_text())
s=bpy.context.scene
camera=bpy.data.objects['Measured facade camera']
title=bpy.data.objects['THE HUNT brass title']
camera.animation_data_clear()
camera.rotation_mode='QUATERNION'
camera.data.lens=data['focal_px']*camera.data.sensor_width/540
last=None
for i,p in enumerate(data['poses'],1):
    camera.location=p['camera_location']
    q=Matrix(p['camera_rotation']).to_quaternion()
    if last is not None and q.dot(last)<0:q.negate()
    camera.rotation_quaternion=q;last=q.copy()
    camera.keyframe_insert(data_path='location',frame=i)
    camera.keyframe_insert(data_path='rotation_quaternion',frame=i)
for f in camera.animation_data.action.fcurves:
    for k in f.keyframe_points:k.interpolation='LINEAR'
width=max(v[0] for v in title.bound_box)-min(v[0] for v in title.bound_box)
factor=.72*data['aspect']/(width*.33563017845)
for f in title.animation_data.action.fcurves:
    for k in f.keyframe_points:
        if f.data_path=='scale' or (f.data_path=='location' and f.array_index==2):
            for pt in (k.co,k.handle_left,k.handle_right):pt.y*=factor
        elif f.data_path=='location':
            for pt in (k.co,k.handle_left,k.handle_right):pt.y=0
s.frame_start=1;s.frame_end=len(data['poses'])
s.render.filepath=output
s.render.image_settings.file_format='PNG'
s.frame_set(1)
bpy.ops.render.render(animation=True)

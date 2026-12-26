"""Run within Blender against the verified native spatial-title scene."""
import bpy
import json
import os
import sys
from mathutils import Matrix
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from native_external import apply_quality

binding, output=sys.argv[sys.argv.index('--')+1:]
data=json.loads(Path(binding).read_text())
s=bpy.context.scene
camera=bpy.data.objects['Measured facade camera']
title=bpy.data.objects['THE HUNT brass title']
camera.animation_data_clear()
camera.rotation_mode='QUATERNION'
camera.data.lens=data['focal_px']*camera.data.sensor_width/540
last=None
# One measured pose per delivered frame, written on the scene's own remapped clock.
step=s.render.fps/json.loads(os.environ['TF_NATIVE_QUALITY'])['delivery']['fps']
for i,p in enumerate(data['poses'],1):
    camera.location=p['camera_location']
    q=Matrix(p['camera_rotation']).to_quaternion()
    if last is not None and q.dot(last)<0:q.negate()
    camera.rotation_quaternion=q;last=q.copy()
    camera.keyframe_insert(data_path='location',frame=i*step)
    camera.keyframe_insert(data_path='rotation_quaternion',frame=i*step)
for f in camera.animation_data.action.fcurves:
    for k in f.keyframe_points:k.interpolation='LINEAR'
width=max(v[0] for v in title.bound_box)-min(v[0] for v in title.bound_box)
factor=.72*data['aspect']/(width*.33563017845)
surface=data.get('surface')
for f in title.animation_data.action.fcurves:
    for k in f.keyframe_points:
        if f.data_path=='scale' or (f.data_path=='location' and f.array_index==2):
            relief=surface['relief'] if surface and f.array_index==2 else 1.
            for pt in (k.co,k.handle_left,k.handle_right):pt.y*=factor*relief
        elif f.data_path=='location':
            for pt in (k.co,k.handle_left,k.handle_right):pt.y=0
if surface:
    # Preserve the native typography, bevel, animation, lighting and catcher.
    # Position-based planar coordinates keep the sampled grain stationary
    # in world space throughout the native extrusion reveal.
    material=title.data.materials[0].copy()
    material.name='Hunt / '+surface['kind']+' / sampled plate'
    title.data.materials[0]=material
    nodes=material.node_tree.nodes;links=material.node_tree.links
    bsdf=nodes.get('Principled BSDF')
    bsdf.inputs['Metallic'].default_value=0
    bsdf.inputs['Roughness'].default_value=surface['roughness']
    bsdf.inputs['Metallic'].default_value=surface.get('metallic',0.)
    bsdf.inputs['Specular IOR Level'].default_value=.18
    geometry=nodes.new('ShaderNodeNewGeometry')
    mul=nodes.new('ShaderNodeVectorMath');mul.operation='MULTIPLY';mul.inputs[1].default_value=(1/data['aspect'],1,0)
    add=nodes.new('ShaderNodeVectorMath');add.operation='ADD';add.inputs[1].default_value=(.5,.5,0)
    links.new(geometry.outputs['Position'],mul.inputs[0]);links.new(mul.outputs['Vector'],add.inputs[0])
    color=nodes.new('ShaderNodeTexImage');color.image=bpy.data.images.load(surface['color'],check_existing=True);color.extension='EXTEND'
    height=nodes.new('ShaderNodeTexImage');height.image=bpy.data.images.load(surface['height'],check_existing=True);height.image.colorspace_settings.name='Non-Color';height.extension='EXTEND'
    links.new(add.outputs['Vector'],color.inputs['Vector']);links.new(add.outputs['Vector'],height.inputs['Vector'])
    links.new(color.outputs['Color'],bsdf.inputs['Base Color'])
    bump=nodes.new('ShaderNodeBump');bump.inputs['Strength'].default_value=surface['bump_strength'];bump.inputs['Distance'].default_value=surface['bump_distance']
    links.new(height.outputs['Color'],bump.inputs['Height']);links.new(bump.outputs['Normal'],bsdf.inputs['Normal'])
s.frame_start=1;s.frame_end=len(data['poses'])
s.render.filepath=output
s.render.image_settings.file_format='PNG'
# Full delivery frame; the measured focal is resolution independent.
apply_quality(s,resolution=(1080,1920))
s.frame_set(1)
bpy.ops.render.render(animation=True)

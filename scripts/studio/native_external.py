"""Apply registered render quality and use official camera rig and existing texture/HDRI assets inside a registered native scene.
Executed by Blender from effects_library.native; not a renderer.
"""
import bpy
import json
import os
import sys
from pathlib import Path


def apply_quality(s,plate=None,resolution=None):
    """Registered Cycles settings for an existing native scene. Fails if they cannot
    be honoured; the plate layer is never denoised so real footage texture survives."""
    raw=os.environ.get('TF_NATIVE_QUALITY')
    if not raw:raise RuntimeError('Native render needs a registered Studio quality profile')
    profile=json.loads(raw);q=profile['cycles'];c=s.cycles
    if s.render.engine=='CYCLES':
        c.samples=q['samples'];c.use_adaptive_sampling=True
        c.adaptive_threshold=q['noise_threshold'];c.adaptive_min_samples=q['min_samples']
        c.use_animated_seed=True;c.use_denoising=bool(q['denoise'])
        if q['denoise']:
            try:c.denoiser='OPENIMAGEDENOISE'
            except TypeError:raise RuntimeError('This Blender build has no OpenImageDenoise; use the pinned official build') from None
            c.denoising_input_passes='RGB_ALBEDO_NORMAL';c.denoising_prefilter='FAST'
        for layer in s.view_layers:layer.samples=0
        if plate is not None:
            plate.samples=q['plate_samples'];plate.cycles.use_denoising=False
    # Native scenes are keyed at 24 fps; Blender's time remapping keeps their speed at the delivery rate.
    fps=profile['delivery']['fps']
    s.render.frame_map_old=s.render.fps;s.render.frame_map_new=fps;s.render.fps=fps;s.render.fps_base=1
    if resolution:s.render.resolution_x,s.render.resolution_y=resolution
    s.render.resolution_percentage=q['resolution_scale']
    if s.render.image_settings.file_format=='PNG':s.render.image_settings.color_depth='16'
    print('TF_NATIVE_QUALITY_APPLIED',json.dumps(dict(profile=profile['name'],blender=bpy.app.version_string,
        engine=s.render.engine,samples=c.samples,threshold=round(c.adaptive_threshold,5),denoise=c.use_denoising,
        resolution=[s.render.resolution_x,s.render.resolution_y,s.render.resolution_percentage],
        view_transform=s.view_settings.view_transform,look=s.view_settings.look,fps=s.render.fps)))


def bind_assets(spec):
    s=bpy.context.scene
    if spec.get('hdri'):
        world=s.world or bpy.data.worlds.new('Studio World')
        s.world=world;world.use_nodes=True
        nodes=world.node_tree.nodes
        bg=next((n for n in nodes if n.type=='BACKGROUND'),None)
        if bg is None: bg=nodes.new('ShaderNodeBackground')
        tex=nodes.new('ShaderNodeTexEnvironment')
        tex.image=bpy.data.images.load(spec['hdri'],check_existing=True)
        world.node_tree.links.new(tex.outputs['Color'],bg.inputs['Color'])
        bg.inputs['Strength'].default_value=.25
        print('TF_EXTERNAL_HDRI',tex.image.name)
    if spec.get('paper'):
        # Preserve the existing brand cream base color and use real paper roughness/normal.
        mat=bpy.data.materials['Brand / cream paper'];tree=mat.node_tree
        bsdf=next(n for n in tree.nodes if n.type=='BSDF_PRINCIPLED')
        rough=tree.nodes.new('ShaderNodeTexImage');rough.image=bpy.data.images.load(spec['paper']['roughness'],check_existing=True)
        rough.image.colorspace_settings.name='Non-Color'
        tree.links.new(rough.outputs['Color'],bsdf.inputs['Roughness'])
        normal=tree.nodes.new('ShaderNodeTexImage');normal.image=bpy.data.images.load(spec['paper']['normal'],check_existing=True)
        normal.image.colorspace_settings.name='Non-Color'
        n=tree.nodes.new('ShaderNodeNormalMap');n.inputs['Strength'].default_value=.2
        tree.links.new(normal.outputs['Color'],n.inputs['Color']);tree.links.new(n.outputs['Normal'],bsdf.inputs['Normal'])
        print('TF_EXTERNAL_MATERIAL',rough.image.name,normal.image.name)
    if spec.get('camera_rig'):
        # Official rig comes in alongside the matched footage camera. Preserve its
        # calibrated animation until an editor explicitly switches cameras.
        import importlib.util
        folder=Path(spec['camera_rig']['path'])
        name='add_camera_rigs'
        module_spec=importlib.util.spec_from_file_location(name,folder/'__init__.py',submodule_search_locations=[str(folder)])
        module=importlib.util.module_from_spec(module_spec);sys.modules[name]=module;module_spec.loader.exec_module(module)
        if name not in bpy.context.preferences.addons:
            bpy.context.preferences.addons.new().module=name
        module.register()
        original=s.camera
        result=bpy.ops.object.build_camera_rig(mode=spec['camera_rig']['mode'])
        if result!={'FINISHED'}:raise RuntimeError('Official camera rig creation failed')
        created=s.camera
        if created==original or created.parent is None:raise RuntimeError('Rig camera was not generated')
        # Match initial world transform with root movement; editor can adjust rig controls.
        rig=created.parent
        bpy.context.view_layer.update()
        rig.matrix_world=original.matrix_world @ created.matrix_world.inverted() @ rig.matrix_world
        created.data.lens=original.data.lens
        s.camera=original
        print('TF_EXTERNAL_CAMERA_RIG',rig.name,created.name)
    if spec.get('scene_output'):
        bpy.ops.file.pack_all()
        bpy.ops.wm.save_as_mainfile(filepath=spec['scene_output'],copy=True)


if __name__=='__main__':
    if os.environ.get('TF_NATIVE_VFX_ASSETS'):bind_assets(json.loads(os.environ['TF_NATIVE_VFX_ASSETS']))
    apply_quality(bpy.context.scene)

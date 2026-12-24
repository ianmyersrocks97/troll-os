"""Turn the rigged Haunt monsters into small untextured GLBs for the ASCII titans.

  blender -b --factory-startup -P arena/tools/monsters.py -- <fbx dir> <out dir> [ids...]

The titan pass reads only light and shape, so skins, tangents and UVs are left out.
"""
import sys, os, bpy
src, out, *ids = sys.argv[sys.argv.index('--') + 1:]
for name in ids:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=os.path.join(src, name + '.fbx'))
    for o in bpy.data.objects:
        if o.type == 'MESH':
            o.data.materials.clear()
            while o.data.uv_layers: o.data.uv_layers.remove(o.data.uv_layers[0])
    tris = sum(len(p.vertices) - 2 for o in bpy.data.objects if o.type == 'MESH' for p in o.data.polygons)
    bones = [b.name for o in bpy.data.objects if o.type == 'ARMATURE' for b in o.data.bones]
    acts = [(a.name, round(a.frame_range[1])) for a in bpy.data.actions]
    path = os.path.join(out, name + '.glb')
    bpy.ops.export_scene.gltf(filepath=path, export_format='GLB', export_materials='NONE', export_texcoords=False,
                              export_tangents=False, export_animations=bool(acts), export_yup=True, export_apply=False)
    print('MONSTER', name, 'tris', tris, 'bones', bones, 'acts', acts, 'bytes', os.path.getsize(path))

"""Turn a coach GLB or a Haunt monster FBX into a small still body: one mesh, height 1, feet on 0, facing +z,
its painted colours moved onto the vertices. The printed look needs only shape and colour.

  blender -b --factory-startup -P arena/tools/bodies.py -- <out dir> <triangles> <id>=<source file>[|<skin picture>] ...
"""
import os, sys, bpy, numpy as np


out, tris, *jobs = sys.argv[sys.argv.index('--') + 1:]


def painter(mat, skin=None):
    """uv array -> linear rgb array, from the material's base colour."""
    bsdf = next((n for n in (mat.node_tree.nodes if mat and mat.use_nodes else []) if n.type == 'BSDF_PRINCIPLED'), None)
    flat = np.array(bsdf.inputs['Base Color'].default_value[:3] if bsdf else (.6, .6, .6))
    image = next((n.image for n in mat.node_tree.nodes if n.type == 'TEX_IMAGE' and n.image and any(l.to_socket.name == 'Base Color' or l.to_node.type in ('MIX', 'MIX_RGB') for l in n.outputs[0].links)), None) if bsdf else None
    if skin: image = bpy.data.images.load(skin)
    if not image: return lambda uv: np.tile(flat, (len(uv), 1))
    image.scale(192, 192)   # one vertex stands for many texels
    px = np.array(image.pixels[:]).reshape(192, 192, 4)[:, :, :3]
    px = np.where(px <= .04045, px / 12.92, ((px + .055) / 1.055) ** 2.4)
    return lambda uv: px[(np.mod(uv[:, 1], 1) * 191.99).astype(int), (np.mod(uv[:, 0], 1) * 191.99).astype(int)]


for job in jobs:
    name, path = job.split('=', 1); path, _, skin = path.partition('|')
    bpy.ops.wm.read_factory_settings(use_empty=True)
    fbx = path.lower().endswith('.fbx')
    (bpy.ops.import_scene.fbx if fbx else bpy.ops.import_scene.gltf)(filepath=path)
    for o in bpy.data.objects:
        if o.type == 'ARMATURE': o.data.pose_position = 'REST'
    bpy.context.view_layer.update()
    meshes = [o for o in bpy.data.objects if o.type == 'MESH' and not o.hide_render and len(o.data.polygons)]
    total = sum(len(p.vertices) - 2 for o in meshes for p in o.data.polygons)
    points, faces, colours = [], [], []
    for o in meshes:
        bpy.context.view_layer.objects.active = o
        if total > int(tris):
            weld = o.modifiers.new('w', 'WELD'); weld.merge_threshold = 1e-5
            m = o.modifiers.new('d', 'DECIMATE'); m.ratio = int(tris) / total
        me = o.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh(); me.calc_loop_triangles()
        n, colour, count = len(me.vertices), None, None
        vi = np.array([l.vertex_index for l in me.loops]); colour = np.zeros((n, 3)); count = np.zeros(n)
        uv = np.zeros(len(vi) * 2)
        if me.uv_layers.active: me.uv_layers.active.data.foreach_get('uv', uv)
        uv = uv.reshape(-1, 2); mats = [painter(s.material, skin) for s in o.material_slots] or [painter(None, skin)]
        for p in me.polygons:
            idx = list(p.loop_indices); c = mats[min(p.material_index, len(mats) - 1)](uv[idx])
            np.add.at(colour, vi[idx], c); np.add.at(count, vi[idx], 1)
        base = len(points)
        points += [(o.matrix_world @ v.co)[:] for v in me.vertices]; colours += (colour / np.maximum(count, 1)[:, None]).tolist()
        faces += [tuple(base + i for i in (t.vertices if o.matrix_world.determinant() > 0 else reversed(t.vertices))) for t in me.loop_triangles]
    P = np.array(points); lo, hi = P.min(0), P.max(0)
    P = (P - [(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]]) / (hi[2] - lo[2])
    bpy.ops.wm.read_factory_settings(use_empty=True)
    me = bpy.data.meshes.new(name); me.from_pydata(P.tolist(), [], faces); me.validate(); me.shade_smooth()
    if skin or not fbx:
        a = me.color_attributes.new('Color', 'BYTE_COLOR', 'POINT')
        a.data.foreach_set('color', np.hstack([np.array(colours), np.ones((len(P), 1))]).ravel())
    o = bpy.data.objects.new(name, me); bpy.context.collection.objects.link(o); o.select_set(True)
    file = os.path.join(out, name + '.glb')
    bpy.ops.export_scene.gltf(filepath=file, export_format='GLB', export_materials='NONE', export_texcoords=False, export_normals=False, export_animations=False, export_yup=True,
                              export_vertex_color='ACTIVE' if skin or not fbx else 'NONE')
    print('BODY', name, 'from', total, 'to', len(faces), 'size', np.round(P.max(0) - P.min(0), 2).tolist(), 'bytes', os.path.getsize(file))

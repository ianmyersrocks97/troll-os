"""Offline only. Refit finished HAUNT FBX armatures to the exact shipped Box World LODs.
Run with GameRig's bpy/scipy Python, passing Resources/Monsters as the argument.
"""
import hashlib
import json
from pathlib import Path
import struct
import sys

import bpy
import numpy as np
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation

client = Path(__file__).resolve().parents[1]
arena = client.parent / 'scaffold/interface/genesis/arena'
output = client / 'src/world/sandbox'
assets = Path(sys.argv[1])
soma = ('Hips Spine1 Spine2 Chest Neck1 Neck2 Head LeftShoulder LeftArm LeftForeArm LeftHand '
        'RightShoulder RightArm RightForeArm RightHand LeftLeg LeftShin LeftFoot LeftToeBase '
        'RightLeg RightShin RightFoot RightToeBase').split()


def normalize(v, points):
    lo, hi = v.min(0), v.max(0)
    origin = (lo + hi) * .5
    origin[1] = lo[1]
    return (points - origin) / (hi[1] - lo[1])


def lod(path):
    # These two sets are rigid single-node GLBs with tightly packed float positions.
    b = path.read_bytes()
    n = struct.unpack_from('<I', b, 12)[0]
    g = json.loads(b[20:20+n])
    node, = g['nodes']
    prim, = g['meshes'][node['mesh']]['primitives']
    acc = g['accessors'][prim['attributes']['POSITION']]
    view = g['bufferViews'][acc['bufferView']]
    assert acc['componentType'] == 5126 and view.get('byteStride', 12) == 12
    start = 28+n + view.get('byteOffset', 0) + acc.get('byteOffset', 0)
    v = np.frombuffer(b, '<f4', acc['count']*3, start).reshape(-1, 3)
    v = Rotation.from_quat(node.get('rotation', [0, 0, 0, 1])).apply(v * node.get('scale', 1))
    return normalize(v, v), hashlib.sha256(b).hexdigest()


def xyz(p):
    return p.x, p.z, -p.y


def fit(path, mesh, arm):
    target, sha = lod(path)
    bones = arm.data.bones
    names = [b.name for b in bones]
    if set(soma) == set(names):
        names = soma
        style = 'soma'
    elif path.stem == 'foe-m-wolf':
        names = ['bone_' + str(i) for i in range(52)]
        style = 'stalker'
    else:
        style = path.stem.removeprefix('foe-')
    vertices = mesh.data.vertices
    v = np.array([xyz(mesh.matrix_world @ a.co) for a in vertices])
    j = np.array([xyz(arm.matrix_world @ bones[name].head_local) for name in names])
    parents = [names.index(bones[name].parent.name) if bones[name].parent else -1 for name in names]
    w = np.zeros((len(v), len(names)))
    ids = {group.index: names.index(group.name) for group in mesh.vertex_groups if group.name in names}
    for i, a in enumerate(vertices):
        for weight in a.groups:
            if weight.group in ids:
                w[i, ids[weight.group]] = weight.weight
    # Interpolate over four nearest samples. Exact vertex matches retain their original weights.
    dist, indices = cKDTree(normalize(v, v)).query(target, k=4)
    if np.percentile(dist[:, 0], 99) > .035:
        raise ValueError(f'{path}: LOD alignment failed')
    weights = (w[indices] / np.maximum(dist[:, :, None], .00001)**2).sum(1)
    top = weights.argsort(axis=1)[:, :-5:-1]
    weight = np.take_along_axis(weights, top, axis=1)
    assert np.all(weight.sum(1) > 0) and len(names) < 256
    weight = np.rint(weight / weight.sum(1, keepdims=True)*255).astype(int)
    weight[:, 0] += 255 - weight.sum(1)
    assert weight.min() >= 0 and weight.max() <= 255
    print(path.stem, style, len(names), len(target), 'p99 distance', round(np.percentile(dist[:, 0], 99), 5))
    record = dict(style=style, sha256=sha, parents=parents, joints=normalize(v, j).round(6).tolist(), count=len(target))
    if style not in ('soma', 'stalker'):
        record['names'] = names
    return record, top.astype('u1').tobytes() + weight.astype('u1').tobytes()


data = bytearray()
records = {}
for path in sorted((arena/'bodies').glob('foe-*.glb')) + sorted((arena/'monsters').glob('*.glb')):
    file = assets / (path.stem.removeprefix('foe-') + '.fbx')
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=str(file.resolve()), colors_type='LINEAR')
    mesh, = [o for o in bpy.context.scene.objects if o.type == 'MESH']
    arm = mesh.find_armature()
    if not arm:
        continue
    rec, raw = fit(path, mesh, arm)
    key = path.stem if path.stem.startswith('foe-') else 'titan-' + path.stem
    records[key] = dict(offset=len(data), **rec)
    data.extend(raw)
manifest = dict(sha256=hashlib.sha256(data).hexdigest(), rigs=records)
(output/'actor-weights.bin').write_bytes(data)
(output/'actor-rigs.json').write_text(json.dumps(manifest, indent=1)+'\n')
print('Packed', len(records), 'actor rigs', len(data), 'bytes')

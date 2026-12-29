"""python -m pytest test_face_paint.py   (numpy, Pillow, Blender). A flat orange figure: what the generator called metal stays as it is, what is only orange gets the face."""
import io
import json
import struct

import numpy as np
import pytest
from PIL import Image

import finish


def board(path):
    """Two metres of orange, from floor to crown; the right half is metal."""
    size, blob, views = 256, b"", []

    def put(data):
        nonlocal blob
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(data)})
        blob += data + b"\0" * (-len(data) % 4)
        return len(views) - 1
    u, v = (k.ravel() for k in np.meshgrid(np.linspace(0, 1, 11), np.linspace(0, 1, 21)))
    put(np.stack([u - .5, 2 * v, 0 * u], 1).astype("<f4").tobytes())
    put(np.stack([u, 1 - v], 1).astype("<f4").tobytes())
    put(np.array([(k, k + 1, k + 12, k, k + 12, k + 11) for k in range(220) if k % 11 < 10], "<u2").tobytes())
    metal = np.zeros((size, size, 3), "u1")
    metal[..., 1], metal[:, size // 2:, 2] = 128, 255
    for picture in (np.full((size, size, 3), (210, 140, 60), "u1"), metal, np.full((size, size, 3), (128, 128, 255), "u1")):
        kept = io.BytesIO()
        Image.fromarray(picture).save(kept, "PNG")
        put(kept.getvalue())
    doc = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}], "buffers": [{"byteLength": len(blob)}], "bufferViews": views,
           "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "TEXCOORD_0": 1}, "indices": 2, "material": 0}]}],
           "accessors": [{"bufferView": 0, "componentType": 5126, "count": 231, "type": "VEC3", "min": [-.5, 0, 0], "max": [.5, 2, 0]},
                         {"bufferView": 1, "componentType": 5126, "count": 231, "type": "VEC2"}, {"bufferView": 2, "componentType": 5123, "count": 1200, "type": "SCALAR"}],
           "images": [{"bufferView": i, "mimeType": "image/png"} for i in (3, 4, 5)], "textures": [{"source": i} for i in range(3)],
           "materials": [{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}, "metallicRoughnessTexture": {"index": 1}}, "normalTexture": {"index": 2}}]}
    text = json.dumps(doc).encode()
    text += b" " * (-len(text) % 4)
    path.write_bytes(struct.pack("<III", 0x46546C67, 2, 28 + len(text) + len(blob)) + struct.pack("<II", len(text), 0x4E4F534A) + text + struct.pack("<II", len(blob), 0x004E4942) + blob)


@pytest.mark.skipif(not list(finish.Path("C:/Program Files/Blender Foundation").glob("*/blender.exe")), reason="no Blender")
@pytest.mark.parametrize("own", (True, False))
def test_orange_fur_is_not_gold(tmp_path, monkeypatch, own):
    monkeypatch.setattr(finish, "OUT", tmp_path)
    monkeypatch.setenv("PANTHEON_OWN_COLOURS", "1" if own else "")
    board(tmp_path / "board.glb")
    picture = np.full((256, 256, 3), (40, 60, 200), "u1")
    picture[:20, :20] = picture[-20:, :20] = 150              # the background
    Image.fromarray(picture).save(tmp_path / "face.png")
    finish.build(tmp_path / "board.glb", "god_board", 2, tmp_path / "shots", tmp_path / "face.png")
    doc, blob = finish.read_glb(tmp_path / "god_board.glb")
    v = doc["bufferViews"][doc["images"][doc["textures"][doc["materials"][0]["pbrMetallicRoughness"]["baseColorTexture"]["index"]]["source"]]["bufferView"]]
    row = np.asarray(Image.open(io.BytesIO(blob[v.get("byteOffset", 0):][:v["byteLength"]])).convert("RGB")).astype(int)[round(256 * .115)]
    fur, metal = row[105], row[150]
    assert metal[0] > 190 and metal[2] < 80, "gold keeps its colour"
    if own:
        assert fur[2] > 180 and fur[0] < 60, "fur gets the face"
        assert max(abs(np.diff(row[90:166, 0]))) < 60, "and there is no hard edge between them"
    else:
        assert fur[0] > 190, "the finished gods stay as they were"

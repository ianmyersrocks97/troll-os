"""Constrained mesh, texture and CAD jobs. Millimetres unless a specific job declares other units."""
from __future__ import annotations

import io
import json
import math
import re
import struct

from .core import Blocked, confined
from .media_base import checkpoint, digest, items, number, read_json, rights, source, target, text, tools, write_json
from .media_images import color, load, save, size

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

SPECS = {
    261: (("convert a 3d model", "inspect a mesh", "convert obj to stl"),
          "Geometry-only OBJ and binary STL. No material, skin or animation conversion."),
    262: (("model a low poly asset", "make a game prop"), "Budgeted geometric props including crystal clusters, trunks, stones and planters."),
    263: (("sculpt a character", "make an owl sculpture"), "Parametric owl character with feather relief. Artistic review remains manual."),
    264: (("create a parametric cad part", "design a mounting plate"),
          "Constrained plate with a centered circular opening. Editable recipe and triangulated solids, no B-rep."),
    265: (("make an assembly drawing", "dimension an assembly"), "Orthographic drawing and bill of materials for axis-aligned rectangular components."),
    266: (("unwrap a mesh", "create uv coordinates"), "Disjoint triangle islands with uniform density. Small assets up to 512 triangles."),
    267: (("bake a normal map", "bake material textures"), "Object-space face normals and a chosen base color on the generated UV atlas."),
    268: (("make a pbr material", "build a physically based material"), "Parameterized glTF metallic/roughness material with embedded sample geometry."),
    269: (("render a studio still", "ray trace a scene"), "CPU ray tracing with a floor, colored spheres, area lighting and reflection. Visual review required."),
    270: (("visualize a room", "render an interior"), "Dimensioned room with box furniture and a fixed perspective camera."),
    271: (("repair a mesh for printing", "close holes in a mesh"), "Merges duplicate vertices and closes single triangular or quadrilateral holes."),
    272: (("slice a mesh", "preview print layers"), "Planar contour paths and a preview only. No extrusion, heating, device commands or printer control."),
    273: (("operate a 3d printer", "start a print"), "Trollie needs a 3D printer connector, working safety interlocks and your approval for that print. For local preparation, attach a mesh and say 'Repair this mesh for 3D printing'."),
    274: (("make a mesh from a photo", "extrude a silhouette"), "Extrudes a solid, high-contrast silhouette to the specified depth. No hidden geometry inference."),
    275: (("triangulate stereo photographs", "reconstruct a scene from photos"), "Calibrated rectified stereo pair with matching color markers."),
    276: (("reconstruct gaussian splats", "make a splat scene"), "Calibrated marker scenes, CPU splatting and one separately supplied held-out view."),
    277: (("design cad from a brief", "make a plate from dimensions"), "Constrained English plate specification with explicit dimensions in millimetres."),
    278: (("optimize meshes", "export levels of detail"), "Closed, manifold models and a specified geometric tolerance for each requested budget."),
    279: (("simulate assembly tolerances", "check a spring slider"), "Illustrative spring and slider fit under synthetic loads. No engineering approval or physical use."),
    280: (("make a 3d prop collection", "build a game asset kit"), "Coordinated original geometric props with a palette, budget and rights manifest."),
}


def _trimesh(verts, faces):
    import numpy as np
    import trimesh as tm
    if not (3 <= len(verts) <= 300_000 and 1 <= len(faces) <= 100_000):
        raise ValueError("Choose a mesh with 1 to 100,000 triangles.")
    values = np.asarray(verts, dtype=float)
    indices = np.asarray(faces, dtype="int64")
    if (values.shape != (len(verts),3) or indices.shape != (len(faces),3) or
            not np.isfinite(values).all() or np.max(abs(values)) > 100_000 or indices.min() < 0 or indices.max() >= len(values)):
        raise ValueError("Invalid vertices or triangle indices.")
    mesh = tm.Trimesh(vertices=values, faces=indices, process=False)
    mesh.merge_vertices()
    mesh.remove_unreferenced_vertices()
    if not mesh.nondegenerate_faces().all():
        raise ValueError("Mesh contains a degenerate face.")
    return mesh


def _read(root, name):
    """Read only inline geometry, never OBJ material references, scripts, libraries or URLs."""
    import numpy as np
    path = source(root, name, (".obj",".stl"), 10 << 20)
    raw = path.read_bytes()
    if path.suffix.lower() == ".stl":
        if len(raw) < 134 or len(raw) != 84 + struct.unpack_from("<I", raw, 80)[0] * 50:
            raise ValueError("Expected a complete binary STL.")
        dtype = np.dtype([("normal","<f4",3), ("vertices","<f4",(3,3)), ("attribute","<u2")])
        tri = np.frombuffer(raw, offset=84, dtype=dtype)["vertices"]
        return _trimesh(tri.reshape(-1,3), np.arange(tri.size//3).reshape(-1,3))
    vertices, faces = [], []
    for index,line in enumerate(raw.decode("utf-8-sig").splitlines()):
        if index%1024==0:
            checkpoint()
        if len(line) > 1024:
            raise ValueError("OBJ line exceeds the supported length.")
        fields = line.split("#",1)[0].split()
        if not fields or fields[0] in ("o","g","s","vn","vt"):
            continue
        if fields[0] == "v" and len(fields)==4 and len(vertices) < 300_000:
            vertices.append([float(x) for x in fields[1:]])
        elif fields[0] == "f" and 4 <= len(fields) <= 5 and len(faces) < 100_000:
            tri = [int(x.split("/",1)[0])-1 for x in fields[1:]]
            faces.append(tri[:3])
            if len(tri)==4:
                faces.append([tri[0],tri[2],tri[3]])
        else:
            raise ValueError("Only self-contained geometry OBJ vertices and indexed triangles or quads are supported.")
    return _trimesh(vertices, faces)


def _write(root, name, mesh, uv=None):
    path = target(root, name)
    if not 0 < len(mesh.faces) <= 100_000:
        raise ValueError("Export triangle budget exceeded.")
    if path.suffix == ".stl":
        with path.open("xb") as f:
            f.write(mesh.export(file_type="stl"))
    elif path.suffix == ".obj":
        with path.open("x", encoding="ascii", newline="\n") as f:
            for row,(x,y,z) in enumerate(mesh.vertices):
                if row%1024==0:
                    checkpoint()
                f.write(f"v {x:.10g} {y:.10g} {z:.10g}\n")
            if uv is not None:
                for u,v in uv.reshape(-1,2):
                    f.write(f"vt {u:.10g} {v:.10g}\n")
            for j, face in enumerate(mesh.faces):
                if j%1024==0:
                    checkpoint()
                corners = [str(int(vertex)+1) + (f"/{3*j+k+1}" if uv is not None else "") for k,vertex in enumerate(face)]
                f.write("f " + " ".join(corners) + "\n")
    else:
        raise ValueError("Choose OBJ or binary STL.")
    return path.name


def _stats(mesh):
    return {"vertices":len(mesh.vertices), "triangles":len(mesh.faces), "dimensions":mesh.extents.tolist(),
            "bounds":mesh.bounds.tolist(), "volume":float(mesh.volume), "watertight":bool(mesh.is_watertight),
            "oriented":bool(mesh.is_winding_consistent), "area":float(mesh.area)}


def _solid(mesh):
    import manifold3d as m
    import numpy as np
    if not mesh.is_volume:
        raise ValueError("Select a closed, positively oriented mesh.")
    raw = m.Mesh(vert_properties=np.asarray(mesh.vertices,"float32"), tri_verts=np.asarray(mesh.faces,"uint32"))
    solid = m.Manifold(raw)
    if solid.is_empty() or solid.volume() <= 0:
        raise ValueError("A non-intersecting manifold solid is required.")
    return solid


def _from_solid(solid):
    mesh = solid.to_mesh()
    return _trimesh(mesh.vert_properties[:,:3], mesh.tri_verts)


def _prop(kind, height, sides):
    import manifold3d as m
    import numpy as np
    sides = number(sides, 4, 12, integer=True)
    height = number(height, .05, 1000)
    if kind == "crystal":
        solid = m.Manifold.cylinder(.8, .23, .19, sides) + m.Manifold.cylinder(.2,.19,0.,sides).translate((0,0,.8))
        for angle in (0,120,240):
            spike = m.Manifold.cylinder(.76,.16,0.,sides).rotate((0,32,0)).rotate((0,0,angle))
            solid += spike.translate((0,0,.08))
    elif kind == "trunk":
        solid = m.Manifold.cylinder(1,.32,.22,sides)
    elif kind == "planter":
        solid = m.Manifold.cylinder(1,.43,.7,sides) - m.Manifold.cylinder(1,.36,.66,sides).translate((0,0,.12))
    elif kind == "stone":
        solid = m.Manifold.sphere(1,sides).scale((1.46,1.1,.83)).rotate((14,17,22))
    else:
        raise ValueError("Choose crystal, stone, trunk or planter.")
    mesh = _from_solid(solid)
    mesh.apply_scale(height / mesh.extents[2])
    mesh.apply_translation(-np.array([0.,0.,mesh.bounds[0,2]]))
    return mesh


def _props(n, data, root):
    from PIL import ImageColor
    import trimesh as tm
    if n == 280:
        rights(data)
    brief = items(data.get("props"),2,8) if n == 280 else [data]
    palette = [color(c) for c in items(data.get("palette", ["#188779", "gold"]),1,8)]
    outputs, manifest = [], []
    for i, row in enumerate(brief):
        mesh = _prop(row.get("kind"), row.get("height",1.), row.get("sides",6))
        if len(mesh.faces) > number(row.get("budget",512),8,4096,integer=True):
            raise ValueError("Reduce the number of sides or raise the triangle budget.")
        tint = palette[i%len(palette)]
        mesh.visual.face_colors = [*ImageColor.getrgb(tint),255]
        # glTF uses Y-up. Modelling operations here use Z-up.
        mesh.apply_transform(tm.transformations.rotation_matrix(-math.pi/2,[1,0,0]))
        path = target(root,f"prop-{i+1}.glb")
        path.write_bytes(mesh.export(file_type="glb"))
        outputs.append(path.name)
        manifest.append({"file":path.name,"kind":row["kind"],"tint":tint,**_stats(mesh)})
    write_json(target(root,"kit.json"),{"units":"m","up":"Y","rights":data.get("rights","original"),"props":manifest})
    return {"files":[*outputs,"kit.json"]}


def _sculpt(data,root):
    """Dense original owl silhouette with a fluted feather field and integrated sculpted eyes."""
    import numpy as np
    import trimesh as tm
    height = number(data.get("height", 85.),10,500)
    if data.get("subject") != "owl":
        raise ValueError("The current character preset is an owl.")
    ridges = number(data.get("feather_rows", 12), 4, 18, integer=True)
    body = tm.creation.icosphere(subdivisions=5)
    x,y,z = body.vertices.T.copy()
    theta = np.arctan2(y,x)
    detail = .012*np.cos(math.pi*ridges*z+1.8*np.sin(theta*10))*np.maximum(0,1-z*z)**1.5
    relief = np.zeros_like(x)
    for side in (-1,1):
        r2 = (x-side*.34)**2 + (z-.33)**2
        relief += np.exp(-r2/.025)*.13 + .055*np.exp(-((np.sqrt(r2)-.24)**2)/.002)
    relief += .33*np.exp(-((x/.14)**2+((z-.11)/.20)**2))
    relief *= np.clip(-y*2,0,1)
    body.vertices = np.column_stack((x*(.74+.085*np.cos(z*4))*(1+detail), y*.64*(1+detail)-relief,z))
    body.apply_scale(height/body.extents[2])
    body.apply_translation([0,0,-body.bounds[0,2]])
    name = _write(root,"owl.stl",body)
    write_json(target(root,"sculpt.json"),{"preset":"owl","feather_rows":ridges,"height":height,
        "review":["readable eye rings","feather relief","beak profile"], **_stats(body)})
    return {"files":[name,"sculpt.json"]}


def _plate_spec(n,data):
    if n == 277:
        match = re.fullmatch(
            r"(?:make (?:a )?)?plate (\d+(?:\.\d+)?)\s*[x×]\s*(\d+(?:\.\d+)?)\s*[x×]\s*(\d+(?:\.\d+)?)\s*mm "
            r"with (?:a )?(\d+(?:\.\d+)?)\s*mm (?:center|centre|centered|centred) hole[.]?",
            text(data.get("brief")).lower())
        if not match:
            raise ValueError("Use a plate brief such as 'plate 80 x 40 x 6 mm with a 10 mm center hole'.")
        dims = list(map(float,match.groups()[:3]))
        diameter = float(match[4])
    else:
        dims = items(data.get("size"),3,3)
        diameter = data.get("hole")
    w,h,t = [number(v,.5,1000) for v in dims]
    return w,h,t,number(diameter,.4,min(w,h)-.5)


def _plate(n,data,root):
    import manifold3d as m
    w,h,t,d = _plate_spec(n,data)
    panel = m.Manifold.cube([w,h,t],True)
    aperture = m.Manifold.cylinder(t+2,d/2,quality=96,center=True)
    model = _from_solid(panel-aperture)
    recipe = {"type":"plate","version":1,"size":[w,h,t],"hole":d,"units":"mm",
              "center":[0,0,0],"wall":min(w,h)/2-d/2,"volume":float(model.volume),"kernel":"manifold3d"}
    write_json(target(root,"plate.json"),recipe)
    return {"files":[_write(root,"plate.stl",model),"plate.json"]}


def _drawing(data,root):
    import xml.etree.ElementTree as ET
    rows = items(data.get("parts"),hi=20)
    paper = ET.Element("svg",xmlns="http://www.w3.org/2000/svg",width="1000",height=str(540+22*len(rows)))
    plan = []
    for i,part in enumerate(rows):
        x,y,z = [number(v,0,2000) for v in items(part.get("origin"),3,3)]
        w,h,t = [number(v,1,1000) for v in items(part.get("size"),3,3)]
        plan.append({"index":i+1,"part":text(part.get("name"),40),"origin":[x,y,z],"size":[w,h,t]})
    extents = [max(p["size"][k]+p["origin"][k] for p in plan) for k in range(3)]
    scale = min(860/extents[0],170/max(extents[1:]))
    for y0,k,title in ((42,1,"Plan"),(278,2,"Elevation")):
        ET.SubElement(paper,"text",x="35",y=str(y0-18)).text = title + " (mm)"
        for row in plan:
            x = 40+scale*row["origin"][0]
            y = y0+scale*(extents[k]-row["origin"][k]-row["size"][k])
            w,h = scale*row["size"][0],scale*row["size"][k]
            ET.SubElement(paper,"rect",x=str(x),y=str(y),width=str(w),height=str(h),fill="#c7ece8",stroke="#102d39")
            ET.SubElement(paper,"text",x=str(x+w/2),y=str(y+h/2),**{"text-anchor":"middle"}).text = str(row["index"])
        line_y = y0+190
        ET.SubElement(paper,"path",d=f"M40 {line_y-5}v10m0 -5h{scale*extents[0]}v-5v10",stroke="#19263b",fill="none")
        ET.SubElement(paper,"text",x="40",y=str(line_y+17)).text = f"{extents[0]:g} mm x {extents[k]:g} mm"
    for row in plan:
        ET.SubElement(paper,"text",x="40",y=str(490+22*row["index"])).text = (
            f"{row['index']}. {row['part']}   " + " x ".join(f"{v:g}" for v in row["size"]) + " mm")
    with target(root,"assembly.svg").open("xb") as f:
        ET.ElementTree(paper).write(f, encoding="utf-8", xml_declaration=True)
    write_json(target(root,"parts.json"),{"units":"mm","parts":plan,"extents":extents,"pixels_per_mm":scale})
    return {"files":["assembly.svg","parts.json"]}


def _atlas(n,data,root):
    import numpy as np
    from PIL import Image, ImageColor, ImageDraw
    mesh = _read(root,data.get("mesh"))
    count = len(mesh.faces)
    if count > 512:
        raise ValueError("Use a mesh with no more than 512 triangles.")
    resolution = number(data.get("resolution",512),128,2048,integer=True)
    grid = math.ceil(math.sqrt(count))
    padding = number(data.get("padding",2),1,8,integer=True)
    cell = resolution/grid
    if cell < 2*padding+6:
        raise ValueError("Increase texture resolution for this island count.")
    triangles = mesh.triangles
    longest = float(np.max(np.linalg.norm(triangles-np.roll(triangles,-1,axis=1),axis=2)))
    density = (cell-2*padding)/longest
    uvs = []
    normals, albedo = (Image.new("RGB",(resolution,resolution),bg) for bg in ("#8080ff","#000000"))
    ink, pigment = ImageDraw.Draw(normals),ImageDraw.Draw(albedo)
    tint = ImageColor.getrgb(color(data.get("color","blue")))
    for i,(triangle,normal) in enumerate(zip(triangles,mesh.face_normals)):
        checkpoint()
        edges = np.roll(triangle,-1,axis=0)-triangle
        first = int(np.argmax(np.linalg.norm(edges,axis=1)))
        points = np.roll(triangle,-first,axis=0)
        direction = points[1]-points[0]
        unit = direction/np.linalg.norm(direction)
        xy = (points-points[0]) @ np.stack([unit,np.cross(normal,unit)]).T
        xy = xy*density + [padding+(i%grid)*cell,padding+(i//grid)*cell]
        xy = np.roll(xy,first,axis=0)
        if np.linalg.norm(np.cross(triangle[1]-triangle[0],triangle[2]-triangle[0]))*density**2 < 4:
            raise ValueError("An island covers less than two texels. Increase resolution.")
        poly = [tuple(np.rint(p).astype(int).tolist()) for p in xy]
        ink.polygon(poly,fill=tuple(np.rint((normal+1)*127.5).astype(int).tolist()))
        pigment.polygon(poly,fill=tint)
        uv = xy/resolution
        uv[:,1] = 1-uv[:,1]
        uvs.append(uv)
    files = [_write(root,"unwrapped.obj",mesh,np.asarray(uvs))]
    if n == 267:
        files += [save(root,"normal.png",normals),save(root,"albedo.png",albedo)]
    write_json(target(root,"atlas.json"),{"islands":count,"grid":grid,"resolution":resolution,
        "padding":padding,"pixels_per_unit":density,"normal_space":"object","uv_origin":"bottom-left"})
    return {"files":[*files,"atlas.json"]}


def _material(data,root):
    import trimesh as tm
    import numpy as np
    from PIL import Image, ImageColor
    from trimesh.visual.material import PBRMaterial
    rough = number(data.get("roughness"),0,1)
    metal = number(data.get("metallic"),0,1)
    pigment = ImageColor.getrgb(color(data.get("color")))
    pattern = data.get("surface","plain")
    if pattern not in ("plain","grain"):
        raise ValueError("Choose grain or plain.")
    pixels = np.broadcast_to(np.asarray(pigment,dtype=float),(128,128,3)).copy()
    if pattern=="grain":
        pixels *= np.random.default_rng(19).uniform(.82,1.09,(128,128,1))
    base = Image.fromarray(np.clip(pixels,0,255).astype("uint8"))
    packed = Image.new("RGB",base.size,(255,round(255*rough),round(255*metal)))
    material = PBRMaterial(name="Surface", baseColorTexture=base, metallicRoughnessTexture=packed,
                           metallicFactor=1., roughnessFactor=1.)
    mesh = tm.creation.icosphere(subdivisions=2)
    x,y,z = mesh.vertices.T
    uv = np.column_stack([.5+np.arctan2(y,x)/math.tau,.5+np.arcsin(z)/math.pi])
    mesh.visual = tm.visual.TextureVisuals(uv=uv, material=material)
    path = target(root,"material.glb")
    path.write_bytes(mesh.export(file_type="glb"))
    return {"files":[path.name,save(root,"base.png",base),save(root,"metal-rough.png",packed)]}


def _repair(mesh):
    """Close only small, unambiguous boundary loops. Retain the original scale."""
    import numpy as np
    from collections import Counter
    mesh.update_faces(mesh.unique_faces())
    faces = mesh.faces.tolist()
    edges = [tuple(map(int,e)) for e in mesh.edges]
    counts = Counter(tuple(sorted(e)) for e in edges)
    if max(counts.values()) > 2:
        raise ValueError("A shared edge has more than two faces.")
    boundary = [(a,b) for a,b in edges if counts[tuple(sorted((a,b)))] == 1]
    next_vertex = {a:b for a,b in boundary}
    if len(next_vertex) != len(boundary) or len(set(next_vertex.values())) != len(boundary):
        raise ValueError("The mesh has a branching or reversed boundary.")
    while next_vertex:
        a = next(iter(next_vertex))
        ring = [a]
        while (b := next_vertex.pop(ring[-1],None)) != a:
            if b is None or len(ring) >= 4:
                raise ValueError("Only single triangle and quad openings can be closed automatically.")
            ring.append(b)
        for idx in range(1,len(ring)-1):
            faces.append([ring[0],ring[idx+1],ring[idx]])
    clean = _trimesh(np.asarray(mesh.vertices),faces)
    if clean.volume < 0:
        clean.invert()
    _solid(clean)
    return clean


def _slice(data,root):
    import numpy as np
    from PIL import Image,ImageDraw
    mesh = _read(root,data.get("mesh"))
    solid = _solid(mesh)
    w,h,d = [number(v,1,2000) for v in items(data.get("bed"),3,3)]
    layer = number(data.get("layer"),.025,10)
    width,height,depth = mesh.extents
    if (width > w or height > h or depth > d or not 1 <= math.ceil(depth/layer) <= 256
            or math.ceil(depth/layer)*len(mesh.faces)>2_000_000):
        raise ValueError("Model exceeds the bed, layer count or preview complexity limit.")
    center = mesh.bounds.mean(axis=0)
    solid = solid.translate([w/2-center[0],h/2-center[1],-mesh.bounds[0,2]])
    layers = []
    for level in range(math.ceil(depth/layer)):
        checkpoint()
        a,b = level*layer,min((level+1)*layer,float(depth))
        section = solid.slice((a+b)/2)
        rings = [np.round(ring,6).tolist() for ring in section.to_polygons()]
        layers.append({"z":b,"contours":rings,"area":float(section.area())})
    if not any(row["contours"] for row in layers):
        raise ValueError("All sampled layers are empty.")
    preview = Image.new("RGB",(480,480),"#eff6fa")
    draw = ImageDraw.Draw(preview)
    mid = max(layers,key=lambda r:r["area"])
    scale = 440/max(w,h)
    for ring in mid["contours"]:
        points = [(20+scale*x,460-scale*y) for x,y in ring]
        draw.line([*points,points[0]],fill="#196675",width=3)
    write_json(target(root,"contours.json"),{"units":"mm","bed":[w,h,d],"layer":layer,
        "device_commands":False,"layers":layers,"shown_z":mid["z"]})
    return {"files":["contours.json",save(root,"layer.png",preview)]}


def _silhouette(data,root):
    import numpy as np
    import manifold3d as m
    from scipy.ndimage import label
    image = load(root,data.get("image"),pixels=262144)
    rgba = np.asarray(image)
    mask = (rgba[...,3] >= 128) & (np.asarray(image.convert("L")) < number(data.get("threshold",128),1,254,integer=True))
    if mask.mean() < .01 or mask.mean() > .9 or label(mask)[1] != 1:
        raise ValueError("Select one connected dark silhouette on a light or transparent background.")
    depth = number(data.get("depth"),.1,100)
    width = number(data.get("width"),1,1000)
    ys,xs = np.nonzero(mask)
    pitch = width/(int(xs.max())-int(xs.min())+1)
    # A difference of adjacent rows traces each horizontal span exactly; union before extrusion.
    spans = []
    for y,row in enumerate(mask):
        if y%16==0:
            checkpoint()
        for a,b in np.flatnonzero(np.diff(np.pad(row.astype("int8"),1))).reshape(-1,2):
            spans.append(np.array([[a,-y-1],[b,-y-1],[b,-y],[a,-y]],dtype=float))
            if len(spans)>4096:
                raise ValueError("Use a simpler silhouette.")
    section = m.CrossSection.non_zero(spans)
    mesh = _from_solid(section.extrude(depth/pitch))
    mesh.apply_scale(pitch)
    mesh.apply_translation(-mesh.bounds[0])
    return {"files":[_write(root,"silhouette.stl",mesh)],"source_area_pixels":int(mask.sum()),"pitch":pitch,
            "assumption":"Uniform depth extrusion of visible silhouette"}


def _sample_markers(image, palette):
    import numpy as np
    from PIL import ImageColor
    pixels = np.asarray(image.convert("RGB"),dtype="int16")
    points = []
    for pigment in palette:
        yy,xx = np.nonzero(np.abs(pixels-ImageColor.getrgb(pigment)).max(axis=2) <= 8)
        if len(xx) < 3 or max(np.ptp(xx),np.ptp(yy)) > 48:
            raise ValueError("Each marker needs a distinct, compact color region in both views.")
        points.append([float(xx.mean()),float(yy.mean()),float(math.sqrt(len(xx)/math.pi))])
    return np.array(points)


def _project(points, size, f, camera_x):
    import numpy as np
    w,h = size
    x,y,z = points.T
    return np.column_stack((w/2+(x-camera_x)*f/z,h/2-y*f/z))


def _splats(points, colors, radii, dims, f, camera_x):
    import numpy as np
    from PIL import Image, ImageColor
    w,h = dims
    projection = _project(points,dims,f,camera_x)
    pixels = np.zeros((h,w,3),dtype="float32")
    y,x = np.ogrid[:h,:w]
    for i in np.argsort(points[:,2])[::-1]:
        u,v = projection[i]
        sigma = max(.5,radii[i]*f/points[i,2]/1.45)
        opacity = np.exp(-.5*((x-u)**2+(y-v)**2)/sigma**2)[...,None]
        pixels *= 1-opacity
        pixels += opacity*np.asarray(ImageColor.getrgb(colors[i]))
    return Image.fromarray(np.rint(pixels).clip(0,255).astype("uint8"))


def _stereo(n,data,root):
    import numpy as np
    left,right = [load(root,data.get(k),pixels=500_000) for k in ("left","right")]
    if left.size != right.size:
        raise ValueError("The two calibrated views must have matching dimensions.")
    f = number(data.get("focal_px"),1,8000)
    baseline = number(data.get("baseline"),.001,500)
    palette = [color(c) for c in items(data.get("markers"),3,24)]
    if len(set(palette)) != len(palette):
        raise ValueError("Use distinct marker colors.")
    a,b = _sample_markers(left,palette),_sample_markers(right,palette)
    disparity = a[:,0]-b[:,0]
    if np.any(disparity < .5) or np.max(abs(a[:,1]-b[:,1])) > 1:
        raise ValueError("Use rectified views with positive, measured disparity.")
    z = baseline*f/disparity
    xyz = np.column_stack(((a[:,0]-left.width/2)*z/f,(left.height/2-a[:,1])*z/f,z))
    widths = a[:,2]*z/f
    model = {"points":xyz.tolist(),"colors":palette,"radii":widths.tolist(),"focal_px":f,"baseline":baseline,
             "size":list(left.size),"coverage":len(palette),"device":"CPU"}
    name = "splats.json" if n == 276 else "points.json"
    write_json(target(root,name),model)
    files = [name]
    if n == 276:
        holdout = load(root,data.get("holdout"),pixels=500_000)
        if holdout.size != left.size or data["holdout"] in (data["left"],data["right"]):
            raise ValueError("Choose a separate calibrated held-out view.")
        at = number(data.get("camera_x"),-baseline,2*baseline)
        sample = _splats(xyz,palette,widths,left.size,f,at)
        files.append(save(root,"novel-view.png",sample))
    else:
        path = target(root,"points.ply")
        with path.open("x",encoding="ascii") as out:
            out.write(f"ply\nformat ascii 1.0\nelement vertex {len(xyz)}\nproperty float x\nproperty float y\nproperty float z\nend_header\n")
            np.savetxt(out,xyz,fmt="%.9g")
        files.append(path.name)
    return {"files":files}



def _lod(data,root):
    import numpy as np
    models = items(data.get("meshes"),hi=4)
    budgets = [number(v,12,10000,integer=True) for v in items(data.get("budgets"),hi=4)]
    if budgets != sorted(set(budgets),reverse=True):
        raise ValueError("Use strictly decreasing triangle targets.")
    max_loss = number(data.get("max_loss",.15),.001,.35)
    files, rows = [], []
    for i,name in enumerate(models):
        original = _read(root,name)
        if len(original.faces)>16000:
            raise ValueError("Choose input meshes up to 16,000 triangles.")
        solid = _solid(original)
        radius = float(original.extents.max())
        for j,budget in enumerate(budgets):
            best = None
            for error in np.geomspace(.0001,max_loss,17):
                checkpoint()
                candidate = solid.simplify(float(error*radius))
                if 3 < candidate.num_tri() <= budget:
                    best = _from_solid(candidate)
                    break
            if best is None or not best.is_volume:
                raise ValueError("The requested triangle budget would exceed the allowed geometric deviation.")
            loss = float(np.max(abs(best.extents-original.extents)/np.maximum(original.extents,1e-7)))
            if loss > max_loss:
                raise ValueError("The requested simplification changes the bounding silhouette too much.")
            path = _write(root,f"asset-{i+1}-lod-{j+1}.stl",best)
            files.append(path)
            rows.append({"file":path,"source":name,"source_sha256":digest(source(root,name)),"budget":budget,
                         "triangles":len(best.faces),"extent_loss":loss})
    write_json(target(root,"lod.json"),rows)
    return {"files":[*files,"lod.json"]}


def _slider(data,root):
    import manifold3d as m
    import numpy as np
    from scipy.integrate import solve_ivp
    bore = number(data.get("bore"),5,100)
    rod = number(data.get("rod"),1,bore)
    tolerance = number(data.get("tolerance"),0,1)
    clearance = bore-rod-2*tolerance
    if clearance <= 0:
        raise ValueError("The supplied fit can interfere at worst-case tolerances.")
    spring = number(data.get("spring"),.1,200)
    load_n = number(data.get("load"),.001,2)
    stroke = number(data.get("travel"),1,60)
    # One unitless teaching model in mm. No manufacturing or safety conclusions.
    times = np.linspace(0,8/math.sqrt(spring),81)
    def dynamics(t,state):
        x,velocity = state
        return [velocity,load_n-spring*x-2*math.sqrt(spring)*velocity]
    result = solve_ivp(dynamics,(0,times[-1]),(0.,0.),t_eval=times,rtol=1e-7,atol=1e-9)
    displacement = result.y[0]
    if not result.success or np.max(displacement) >= stroke:
        raise ValueError("The demonstration exceeds the supplied model travel.")
    body = m.Manifold.cylinder(12,bore/2+3,quality=48)-m.Manifold.cylinder(14,bore/2,quality=48).translate((0,0,-1))
    pin = m.Manifold.cylinder(20+stroke,rod/2,quality=48).translate((0,0,-float(displacement[-1])))
    report = {"clearance_min":clearance,"equilibrium":load_n/spring,"samples":np.column_stack([times,displacement]).tolist(),
              "mode":"educational, unvalidated model","engineering_review_required":True}
    write_json(target(root,"fit.json"),report)
    return {"files":[_write(root,"guide.stl",_from_solid(body)),_write(root,"slider.stl",_from_solid(pin)),"fit.json"]}


def run(n,data,root):
    if n==261:
        fmt = data.get("format")
        if fmt not in ("stl","obj"):
            raise ValueError("Use OBJ or binary STL.")
        mesh = _read(root,data.get("mesh"))
        return {"files":[_write(root,"model."+fmt,mesh)],"inspection":_stats(mesh)}
    if n in (262,280):
        return _props(n,data,root)
    if n==263:
        return _sculpt(data,root)
    if n in (264,277):
        return _plate(n,data,root)
    if n==265:
        return _drawing(data,root)
    if n in (266,267):
        return _atlas(n,data,root)
    if n==268:
        return _material(data,root)
    if n in (269,270):
        from .geometry_render import render
        return render(n,data,root)
    if n==271:
        mesh = _read(root,data.get("mesh"))
        clean = _repair(mesh)
        return {"files":[_write(root,"repaired.stl",clean)],"before":_stats(mesh),"after":_stats(clean)}
    if n==272:
        return _slice(data,root)
    if n==273:
        raise Blocked("No admitted 3D printer connector, active interlock signal or manual job approval is available.")
    if n==274:
        return _silhouette(data,root)
    if n in (275,276):
        return _stereo(n,data,root)
    if n==278:
        return _lod(data,root)
    if n==279:
        return _slider(data,root)
    raise ValueError("Unknown geometry operation.")


def read_glb_scene(root,name,*,max_bytes=8<<20):
    """Reopen a self-contained GLB with the common desktop and Debian trimesh API."""
    import trimesh as tm
    raw = source(root,name,(".glb",),max_bytes).read_bytes()
    if len(raw)<28:
        raise ValueError("Incomplete GLB container.")
    magic, version, total, length, kind = struct.unpack_from("<4sIII4s",raw)
    if (magic != b"glTF" or version != 2 or total != len(raw) or kind != b"JSON"
            or not 0<length<=total-28 or length%4):
        raise ValueError("Invalid GLB container.")
    model = json.loads(raw[20:20+length])
    if any("uri" in row for key in ("images","buffers") for row in model.get(key,[])):
        raise ValueError("Embedded GLB data required.")
    return tm.load(io.BytesIO(raw),file_type="glb",force="scene"),model


def _import_glb(root,name):
    scene,model = read_glb_scene(root,name)
    if len(scene.geometry) != 1:
        raise ValueError("One imported mesh expected.")
    return next(iter(scene.geometry.values())),model


def _check_atlas(n,data,root):
    import numpy as np
    from PIL import ImageColor
    obj = confined(root,"unwrapped.obj").read_text(encoding="ascii").splitlines()
    uv = np.array([[float(v) for v in line.split()[1:]] for line in obj if line.startswith("vt ")]).reshape(-1,3,2)
    mesh = _read(root,data["mesh"])
    if len(uv)!=len(mesh.faces) or not np.allclose(_read(root,"unwrapped.obj").triangles,mesh.triangles):
        return False
    record = read_json(confined(root,"atlas.json"))
    dim = data.get("resolution",512)
    xy = (uv-[0,1])*[dim,-dim]
    delta1,delta2 = xy[:,1]-xy[:,0],xy[:,2]-xy[:,0]
    density = np.sqrt(abs(delta1[:,0]*delta2[:,1]-delta1[:,1]*delta2[:,0])/(2*mesh.area_faces))
    cells = np.floor(xy*record["grid"]/dim).astype(int)
    if (np.min(xy)<0 or np.max(xy)>=dim or np.any(cells[:,0]!=cells[:,1]) or np.any(cells[:,0]!=cells[:,2]) or
            len(set(map(tuple,cells[:,0])))!=len(uv) or not np.allclose(density,record["pixels_per_unit"],rtol=1e-5)):
        return False
    if n==266:
        return True
    normal,base = [np.asarray(load(root,p).convert("RGB")).astype(float) for p in ("normal.png","albedo.png")]
    col,row = np.rint(xy.mean(axis=1)).astype(int).T
    return (normal.shape==base.shape==(dim,dim,3) and np.max(abs(normal[row,col]/127.5-1-mesh.face_normals))<.006
            and np.all(base[row,col]==ImageColor.getrgb(color(data.get("color","blue")))))


def verify(n,data,result,root):
    import numpy as np
    names = result["files"]
    if n in (262,280):
        manifest = read_json(confined(root,names[-1]))
        brief = data["props"] if n==280 else [data]
        if len(names)!=len(brief)+1 or len(manifest["props"])!=len(brief) or manifest["rights"]!=data.get("rights","original"):
            return False
        for name,row,spec in zip(names,manifest["props"],brief):
            shape,_ = _import_glb(root,name)
            if (row["file"]!=name or row["kind"]!=spec["kind"] or not shape.is_volume
                    or not 4<=len(shape.faces)<=spec.get("budget",512) or not np.isclose(shape.extents[1],spec.get("height",1.))):
                return False
        return True
    if n==265:
        import xml.etree.ElementTree as ET
        paper = ET.parse(confined(root,names[0])).getroot()
        bom = read_json(confined(root,names[1]))
        boxes = paper.findall("{http://www.w3.org/2000/svg}rect")
        if len(boxes)!=2*len(data["parts"]) or len(bom["parts"])!=len(data["parts"]):
            return False
        for i,(request,part) in enumerate(zip(data["parts"],bom["parts"])):
            if part["part"]!=request["name"] or part["size"]!=request["size"] or part["origin"]!=request["origin"]:
                return False
            for offset,k in ((0,1),(len(data["parts"]),2)):
                rect = boxes[offset+i]
                if not np.allclose([float(rect.get(a))/bom["pixels_per_mm"] for a in ("width","height")],
                                   [request["size"][0],request["size"][k]]):
                    return False
        return True
    if n in (266,267):
        return _check_atlas(n,data,root)
    if n==268:
        mesh,model = _import_glb(root,names[0])
        expected = [255,round(data["roughness"]*255),round(data["metallic"]*255)]
        packed = np.asarray(load(root,names[2]).convert("RGB"))
        pbr = model["materials"][0]["pbrMetallicRoughness"]
        return ("baseColorTexture" in pbr and "metallicRoughnessTexture" in pbr and np.all(packed==expected)
                and np.array_equal(np.asarray(mesh.visual.material.metallicRoughnessTexture),packed))
    if n in (269,270):
        from .geometry_render import verify_render
        return verify_render(n,data,result,root)
    if n==272:
        plan = read_json(confined(root,names[0]))
        mesh = _read(root,data["mesh"])
        w,h,z = data["bed"]
        layers = plan["layers"]
        if (plan["device_commands"] or len(layers)!=math.ceil(mesh.extents[2]/data["layer"])
                or load(root,names[1]).size!=(480,480) or layers[-1]["z"]>z):
            return False
        for row in layers:
            for contour in row["contours"]:
                if len(contour)<3 or any(not (0<=x<=w and 0<=y<=h) for x,y in contour):
                    return False
        return max(row["area"] for row in layers)>0
    if n in (275,276):
        model = read_json(confined(root,names[0]))
        points = np.asarray(model["points"])
        for key,offset in (("left",0),("right",data["baseline"])):
            observed = _sample_markers(load(root,data[key]),model["colors"])[:,:2]
            projected = _project(points,model["size"],data["focal_px"],offset)
            if np.max(abs(projected-observed))>1.01:
                return False
        if n==275:
            exported = np.loadtxt(confined(root,names[1]),skiprows=7)
            return np.allclose(points,exported) and len(points)==len(data["markers"])
        rendered = np.asarray(load(root,names[1]).convert("RGB")).astype(float)
        truth = np.asarray(load(root,data["holdout"]).convert("RGB")).astype(float)
        # Evaluate on foreground, so a blank frame cannot win on an empty background.
        roi = truth.max(axis=2)>20
        return model["device"]=="CPU" and roi.any() and float(np.mean(abs(rendered[roi]-truth[roi])))<70
    if n==278:
        records = read_json(confined(root,names[-1]))
        if len(records)!=len(data["meshes"])*len(data["budgets"]) or len(names)!=len(records)+1:
            return False
        for i,(name,record) in enumerate(zip(names,records)):
            mesh = _read(root,name)
            src = _read(root,data["meshes"][i//len(data["budgets"])])
            if (not mesh.is_volume or len(mesh.faces)>data["budgets"][i%len(data["budgets"])]
                    or np.max(abs(mesh.extents/src.extents-1))>data.get("max_loss",.15)
                    or abs(mesh.volume/src.volume-1)>data.get("max_loss",.15)*2):
                return False
        return True
    if n==279:
        tube,pin = [_read(root,name) for name in names[:2]]
        report = read_json(confined(root,names[2]))
        times,x = np.asarray(report["samples"]).T
        tau = np.sqrt(data["spring"])*times
        solution = data["load"]/data["spring"]*(1-(1+tau)*np.exp(-tau))
        return (report["engineering_review_required"] and report["clearance_min"]>0 and np.allclose(solution,x,atol=1e-6)
                and x.max()<data["travel"] and tube.is_volume and pin.is_volume and np.isclose(pin.extents[0],data["rod"]))
    if n==273:
        return False
    mesh = _read(root,names[0])
    if n==261:
        source_mesh = _read(root,data["mesh"])
        return (names[0].endswith("."+data["format"]) and len(mesh.faces)==len(source_mesh.faces)
                and np.allclose(mesh.triangles,source_mesh.triangles,atol=1e-5)
                and np.allclose(mesh.face_normals,source_mesh.face_normals,atol=1e-5))
    if not mesh.is_volume:
        return False
    if n==263:
        return len(mesh.faces)>=20000 and np.isclose(mesh.extents[2],data.get("height",85.)) and len(read_json(confined(root,names[1]))["review"])>=3
    if n in (264,277):
        w,h,t,d = _plate_spec(n,data)
        recipe = read_json(confined(root,names[1]))
        inner = np.linalg.norm(mesh.vertices[:,:2],axis=1)
        return (recipe["size"]==[w,h,t] and recipe["hole"]==d and np.allclose(mesh.extents,[w,h,t])
                and np.isclose(inner.min(),d/2,rtol=1e-5) and np.isclose(mesh.volume,t*(w*h-math.pi*d*d/4),rtol=.004))
    if n==271:
        return mesh.is_watertight and mesh.is_winding_consistent and np.allclose(mesh.bounds,_read(root,data["mesh"]).bounds)
    if n==274:
        mask = load(root,data["image"])
        area = np.count_nonzero((np.asarray(mask.convert("L"))<data.get("threshold",128)) & (np.asarray(mask)[...,3]>=128))
        return np.allclose(mesh.extents[[0,2]],[data["width"],data["depth"]]) and np.isclose(mesh.volume,area*result["pitch"]**2*data["depth"],rtol=1e-4)
    return False



def example(n,root):
    import trimesh as tm
    from PIL import Image,ImageDraw
    if n in (261,266,267,271,272):
        cube = tm.creation.box([30,20,8])
        if n==271:
            cube.update_faces(list(range(len(cube.faces)-1)))
        name = _write(root,"source.obj",cube)
        return {"mesh":name,**{261:{"format":"stl"},266:{"resolution":384},267:{"color":"blue"},
                              271:{},272:{"bed":[100,90,75],"layer":.5}}[n]}
    if n in (275,276):
        palette = ["red","green","blue","gold"]
        points = [(38,20,10),(98,30,20),(52,68,5),(119,72,10)]
        # Each marker is shifted by the known pinhole disparity f * baseline / Z.
        for prefix,fraction in (("left",0),("right",1),("holdout",.5)):
            im = Image.new("RGB",(144,96))
            brush = ImageDraw.Draw(im)
            for (x,y,z),shade in zip(points,palette):
                xx = x-round(200*fraction/z)
                brush.ellipse((xx-4,y-4,xx+4,y+4),fill=color(shade))
            save(root,prefix+".png",im)
        return {"left":"left.png","right":"right.png","markers":palette,"focal_px":100,"baseline":2,
                "holdout":"holdout.png","camera_x":1}
    if n==274:
        im = Image.new("RGB",(90,90),"white")
        ImageDraw.Draw(im).ellipse((18,20,75,72),fill="#104241")
        return {"image":save(root,"input.png",im),"depth":5,"width":30}
    if n==278:
        first = tm.creation.icosphere(subdivisions=3)
        second = first.copy()
        second.apply_scale([1.25,.8,1.3])
        return {"meshes":[_write(root,"one.stl",first),_write(root,"two.obj",second)],
                "budgets":[500,200],"max_loss":.18}
    if n in (269,270):
        from .geometry_render import example_render
        return example_render(n)
    return {
        262:{"kind":"crystal","height":.8,"budget":300},
        263:{"subject":"owl","height":75,"feather_rows":11},
        264:{"size":[80,48,6],"hole":10},
        265:{"parts":[{"name":"Base","origin":[0,0,0],"size":[100,55,5]},
                       {"name":"Block","origin":[28,17,5],"size":[35,20,16]}]},
        268:{"color":"blue","surface":"grain","metallic":.75,"roughness":.32},
        273:{"job":"unapproved","dry_run":True},
        277:{"brief":"Make a plate 66 x 32 x 4 mm with a 7 mm center hole."},
        279:{"bore":13,"rod":12,"tolerance":.1,"spring":3,"load":1.2,"travel":8},
        280:{"rights":"owned","palette":["gold","green"],"props":[{"kind":"planter","height":.5},{"kind":"stone","height":.28}]},
    }[n]


TOOLS = tools(SPECS,run,example,verify)

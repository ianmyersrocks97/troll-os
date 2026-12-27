"""Small CPU renderer for calibrated product and room studies. World axes are X right, Y up, Z toward camera."""
from __future__ import annotations

import math

from .core import confined
from .media_base import checkpoint, items, number, read_json, target, write_json
from .media_images import color, load, save, size

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"


def _scene(n,data):
    import numpy as np
    from PIL import ImageColor
    canvas = size(data.get("size",[320,224]))
    if max(canvas)>768 or min(canvas)<64:
        raise ValueError("Render sizes range from 64 to 768 pixels on the CPU.")
    models = []

    def add(kind,center,extent,paint):
        rgb = (np.asarray(ImageColor.getrgb(color(paint)))/255.)**2.2
        models.append((kind,np.array(center,dtype=float),np.array(extent,dtype=float),rgb))

    if n==269:
        for item in items(data.get("spheres"),hi=6):
            x,z = [number(v,-3,3) for v in items(item.get("at"),2,2)]
            radius = number(item.get("radius"),.1,2)
            add("sphere",[x,radius,z],[radius]*3,item.get("color"))
        add("floor",[0,-.05,0],[15,.05,15],"#e8ded2")
        eye,aim,light = [3.4,2.4,5.1],[0,.68,0],[-2.9,4.9,2.3]
        fov = number(data.get("fov",45),25,95)
    else:
        w,h,d = [number(v,2,12) for v in items(data.get("room"),3,3)]
        for part in items(data.get("furniture"),hi=10):
            center = [number(v,0,12) for v in items(part.get("center"),3,3)]
            dims = [number(v,.025,10) for v in items(part.get("size"),3,3)]
            if any(c-s/2<-.00001 or c+s/2>limit+.00001 for c,s,limit in zip(center,dims,(w,h,d))):
                raise ValueError("A furniture item falls outside the room.")
            add("box",center,np.asarray(dims)/2,part.get("color"))
        add("floor",[w/2,-.04,d/2],[w/2,.04,d/2],"#cfac82")
        add("box",[w/2,h/2,-.04],[w/2,h/2,.04],"#f5e6d2")
        add("box",[-.04,h/2,d/2],[.04,h/2,d/2],"#739697")
        add("box",[w+.04,h/2,d/2],[.04,h/2,d/2],"#cedace")
        eye,aim,light = [w*.55,h*.64,d*1.32],[w*.5,h*.37,d*.36],[w*.32,h*.95,d*.6]
        fov = number(data.get("fov",60),28,100)
    return canvas,models,np.array(eye),np.array(aim),np.array(light),fov


def _unit(vector):
    import numpy as np
    return vector/np.maximum(1e-10,np.linalg.norm(vector,axis=-1,keepdims=True))


def _trace(models,origin,directions):
    import numpy as np
    distance = np.full(len(directions),1e6)
    shape = np.full(len(directions),-1,dtype="int16")
    normals = np.zeros_like(directions)
    pigment = np.zeros_like(directions)
    for index,(kind,center,half,rgb) in enumerate(models):
        delta = origin-center
        if kind=="sphere":
            proj = (delta*directions).sum(axis=1)
            disc = proj**2-(delta*delta).sum(axis=-1)+half[0]**2
            near = -proj-np.sqrt(np.maximum(0,disc))
            hit = (disc>=0) & (near>1e-5) & (near<distance)
        else:
            inv = 1/np.where(abs(directions)>1e-10,directions,1e-10)
            face1,face2 = (-half-delta)*inv,(half-delta)*inv
            near = np.minimum(face1,face2).max(axis=1)
            far = np.maximum(face1,face2).min(axis=1)
            hit = (near<=far) & (near>1e-5) & (near<distance)
        if not hit.any():
            continue
        distance[hit] = near[hit]
        shape[hit] = index
        pigment[hit] = rgb
        relative = (delta[hit] if delta.ndim==2 else delta)+directions[hit]*near[hit,None]
        if kind=="sphere":
            normals[hit] = relative/half[0]
        else:
            axis = np.argmax(abs(relative/half),axis=1)
            normals[hit] = np.eye(3)[axis]*np.sign(relative)
            if kind=="floor":
                grain = .96+.04*np.cos(37*relative[:,0]+np.sin(3*relative[:,2]))
                pigment[hit] *= grain[:,None]
    return distance,shape,normals,pigment


def _shade(models,origin,rays,light,*,reflect=True):
    import numpy as np
    d,idx,normals,paint = _trace(models,origin,rays)
    frame = np.array([.41,.55,.74])*(1+.4*rays[:,1,None])
    visible = idx>=0
    if not visible.any():
        return frame,d,idx
    normal = normals[visible]
    direction = rays[visible]
    pos = (origin[visible] if origin.ndim==2 else origin)+direction*d[visible,None]+normal*.0001
    base = paint[visible]
    lit = base*(.16+.12*normal[:,1,None])
    samples = ((-.44,-.44),(-.44,.44),(.44,-.44),(.44,.44)) if reflect else ((0,0),)
    for dx,dz in samples:
        light_ray = light+[dx,0,dz]-pos
        light_range = np.linalg.norm(light_ray,axis=1)
        to_light = _unit(light_ray)
        occluder = _trace(models,pos,to_light)[0] < light_range
        diffuse = np.clip(np.sum(normal*to_light,axis=1),0,1)
        specular = np.clip(np.sum(normal*_unit(to_light-direction),axis=1),0,1)**58
        illumination = np.minimum(2.,20/(light_range**2+1))*(~occluder)/len(samples)
        lit += illumination[:,None]*(base*diffuse[:,None]+.8*specular[:,None])
    if reflect:
        projection = np.sum(direction*normal,axis=1,keepdims=True)
        bounce = direction-2*projection*normal
        reflected = _shade(models,pos,bounce,light,reflect=False)[0]
        fresnel = .065+.3*np.clip(1+projection,0,1)**5
        lit += (reflected-lit)*fresnel
    frame[visible] = lit
    return frame,d,idx


def render(n,data,root):
    import numpy as np
    from PIL import Image
    (w,h),models,eye,aim,light,fov = _scene(n,data)
    forward = _unit(aim-eye)
    right = _unit(np.cross(forward,[0,1,0]))
    up = np.cross(right,forward)
    focal = h/(2*math.tan(math.radians(fov)/2))
    rgb = np.empty((h,w,3),dtype="uint8")
    depth = np.empty((h,w),dtype="uint8")
    counts = np.zeros(len(models),int)
    for y0 in range(0,h,24):
        checkpoint()
        rows = min(h-y0,24)
        y,x = np.mgrid[y0:y0+rows,0:w]
        rays = _unit(forward+(x.ravel()[:,None]+.5-w/2)*right/focal-(y.ravel()[:,None]+.5-h/2)*up/focal)
        linear,distance,shape = _shade(models,eye,rays,light)
        counts += np.bincount(shape[shape>=0],minlength=len(models))
        mapped = np.maximum(0,linear)
        rgb[y0:y0+rows] = (255*np.minimum(1,mapped**(1/2.2))).reshape(rows,w,3).round().astype("uint8")
        depth[y0:y0+rows] = (255/(1+distance/5)).round().reshape(rows,w).astype("uint8")
    spec = {"device":"CPU","position":eye.tolist(),"aim":aim.tolist(),"focal_px":focal,"fov":fov,
            "pixels":counts.tolist(),"resolution":[w,h],"units":"m","rendered_objects":len(models)}
    write_json(target(root,"camera.json"),spec)
    return {"files":[save(root,"view.png",Image.fromarray(rgb)),save(root,"depth.png",Image.fromarray(depth)),"camera.json"]}


def verify_render(n,data,result,root):
    import numpy as np
    canvas,models,eye,aim,_,fov = _scene(n,data)
    meta = read_json(confined(root,"camera.json"))
    image = load(root,"view.png")
    depth = load(root,"depth.png")
    w,h = canvas
    counts = meta["pixels"]
    if (image.size!=canvas or depth.size!=canvas or meta["position"]!=eye.tolist() or meta["aim"]!=aim.tolist()
            or not math.isclose(2*math.atan(h/2/meta["focal_px"]),math.radians(fov))):
        return False
    pixels = np.asarray(image.convert("RGB"))
    if (np.std(pixels)<8 or np.std(np.asarray(depth.convert("L")))<2 or len(counts)!=len(models) or sum(counts)>w*h
            or not any(counts[:len(data["spheres"] if n==269 else data["furniture"])])):
        return False
    if "reference_rgb" in data:
        # Mean over the central patch allows tiny differences between CPU implementations.
        return np.max(abs(pixels[h//2-5:h//2+5,w//2-5:w//2+5].mean(axis=(0,1))-data["reference_rgb"]))<5
    return True


def example_render(n):
    if n==269:
        return {"size":[192,128],"spheres":[{"at":[0.,0.],"radius":.84,"color":"blue"},
                                           {"at":[-1.36,.7],"radius":.54,"color":"gold"}]}
    return {"size":[192,128],"room":[5.,2.7,5.5],"furniture":[
        {"center":[2.,.42,1.5],"size":[2.3,.84,.9],"color":"#285653"},
        {"center":[3.4,.25,3.2],"size":[1.2,.5,.7],"color":"#925b44"}]}

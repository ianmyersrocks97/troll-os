"""Deterministic animation, camera marker and compositing adapters. No camera or face models are opened."""
from __future__ import annotations

import math
import time

from .core import confined
from .geometry_mesh import _read, _write
from .media_audio import RATE, sound, speak, write_sound
from .media_base import checkpoint, consent, digest, ffmpeg, items, local_input, number, probe_file, read_json, rights, source, target, text, tools, write_json
from .media_images import color, load, save, size
from .media_video import _clip, _encode_frames, _raw

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

SPECS = {
    281: (("make keyframe animation","interpolate keyframes"),"One articulated joint with smooth cubic timing and a sampled animation curve."),
    282: (("rig a 3d character","make a skeleton"),"Vertical two-bone armature and linear skinning with a posed mesh."),
    283: (("retarget captured motion","transfer a motion clip"),"Planar joint chains with matching topology and a fixed foot anchor."),
    284: (("rig a 2d puppet","make a puppet avatar"),"Two transparent parts with pivot rotation and a bounded pose range."),
    285: (("animate facial expressions","create blendshapes"),"Original vector face rig with bounded blink, smile and jaw controls."),
    286: (("track body motion","track body markers"),"Consented short video with assigned colored body markers. No inferred anatomy or live camera."),
    287: (("track face and hand markers","track hand landmarks"),"Consented footage with physical or drawn markers. No face recognition or unmarked landmark inference."),
    288: (("lip sync an avatar","animate a mouth from speech"),"Jaw opening follows measured sound activity in a consented recording. No phoneme recognition."),
    289: (("simulate cloth and particles","make a cloth simulation"),"Small anchored cloth with wind and ballistic particles. No strand hair solver."),
    290: (("composite video layers","add picture layers to video"),"Timed alpha layers over one video with optional source audio."),
    291: (("track an object","track a moving object"),"One compact color target with explicit lost-frame reporting."),
    292: (("remove green screen","key a green background"),"Chroma key with spill suppression over a registered still background."),
    293: (("animate a title","make a motion graphics title"),"A fitted single-line title with timed entrance, hold and exit."),
    294: (("make ascii video","apply a crt effect"),"CPU character cells and scan lines on short clips up to eight seconds."),
    295: (("vary a video motion","make a boomerang video"),"Mirrored-time or reverse variations of an existing clip, with sound omitted."),
    296: (("reconstruct motion from a video","recover planar object motion"),"Calibrated fixed-depth plane, single color target and known focal length."),
    297: (("animate a script","animate a dialogue scene"),"A single original character and owner-supplied timed script with matched speech."),
    298: (("make a reactive avatar","react to speech cues"),"Recorded audio and explicit expression cues. No emotional state is inferred."),
    299: (("animate a storyboard","create a multi shot animation"),"Two to six supplied background plates with a recurring original character."),
    300: (("build an avatar production pipeline","make a reusable character recipe"),"Versioned, replayable 2D character rig with consented speech and locally supplied backgrounds."),
}


def frames(root,name):
    import numpy as np
    path,info = _clip(root,name,max_seconds=8)
    w,h,fps = (info[k] for k in ("width","height","fps"))
    limit = min(192,12_000_000//(w*h))
    if w%2 or h%2 or not 2<=fps<=30 or fps*info["seconds"]>limit+.5:
        raise ValueError("Choose an even-sized 2–30 fps sequence within 12 megapixels and 192 frames.")
    raw = ffmpeg(*local_input(path),"-an","-frames:v",limit+1,"-pix_fmt","rgb24","-threads","1","-f","rawvideo","pipe:1")
    if not raw or len(raw)%(w*h*3) or len(raw)>limit*w*h*3:
        raise ValueError("Wrong frame count or incomplete video.")
    return np.frombuffer(raw,dtype="uint8").reshape(-1,h,w,3),fps,path if info["audio"] else None


def _json(root,name,value):
    write_json(target(root,name),value)
    return name


def _keyframes(data,root):
    from PIL import Image,ImageDraw
    fps = number(data.get("fps",12),5,30,integer=True)
    keys = items(data.get("keys"),2,32)
    previous = -1
    for key in keys:
        at,angle = items(key,2,2)
        previous = number(at,previous+1,240,integer=True)
        number(angle,-175,175)
    if keys[0][0] != 0:
        raise ValueError("The first keyframe must start at frame zero.")
    curve = []
    for (start,a),(end,b) in zip(keys,keys[1:]):
        for frame in range(start,end):
            t = (frame-start)/(end-start)
            curve.append(a+(b-a)*t*t*(3-2*t))
    curve.append(keys[-1][1])
    def poses():
        for degrees in curve:
            image = Image.new("RGB",(192,160),"#162b37")
            draw = ImageDraw.Draw(image)
            angle = math.radians(degrees)
            x,y = 96+55*math.sin(angle),80+55*math.cos(angle)
            draw.line((96,80,x,y),fill="#d3dfcf",width=4)
            draw.ellipse((x-12,y-12,x+12,y+12),fill="#f5b85b")
            yield image
    clip = _encode_frames(root,"joint.mp4",poses(),fps)
    return {"files":[clip,_json(root,"curve.json",{"keys":keys,"degrees":curve,"fps":fps})]}


def _rig3d(data,root):
    import numpy as np
    mesh = _read(root,data.get("mesh"))
    if not mesh.is_volume or len(mesh.vertices)>10000:
        raise ValueError("Rig one closed mesh with at most 10,000 vertices.")
    v = mesh.vertices.copy()
    amount = number(data.get("joint"),.2,.8)
    angle = math.radians(number(data.get("angle"),-75,75))
    pivot = mesh.bounds.mean(axis=0)
    pivot[2] = mesh.bounds[0,2]+amount*mesh.extents[2]
    fraction = (v[:,2]-pivot[2])/mesh.extents[2]
    influence = np.clip(.5+4*fraction,0,1)
    if not (influence.min()<.01 and influence.max()>.99):
        raise ValueError("The joint must divide lower and upper vertex groups.")
    c,s=math.cos(angle),math.sin(angle)
    rot = np.array([[c,0,s],[0,1,0],[-s,0,c]])
    posed = mesh.copy()
    posed.vertices = v + influence[:,None]*((v-pivot)@rot.T+pivot-v)
    if not posed.is_volume:
        raise ValueError("Choose a smaller bend.")
    spec = {"bones":[{"name":"base","parent":-1},{"name":"upper","parent":0,"pivot":pivot.tolist()}],
            "weights":np.column_stack([1-influence,influence]).tolist(),"angle":data["angle"],
            "source":digest(source(root,data["mesh"]))}
    return {"files":[_write(root,"posed.obj",posed),_json(root,"armature.json",spec)]}


def _retarget(data,root):
    import numpy as np
    lengths = [number(v,.01,10) for v in items(data.get("lengths"),2,12)]
    frames_in = items(data.get("motion"),2,240)
    anchor = np.array([number(v,-100,100) for v in items(data.get("anchor"),2,2)])
    transferred = []
    for frame in frames_in:
        chain = np.array([[number(v,-100,100) for v in items(p,2,2)] for p in items(frame,len(lengths)+1,len(lengths)+1)])
        bone = np.diff(chain,axis=0)
        units = np.linalg.norm(bone,axis=1)
        if min(units)<1e-5:
            raise ValueError("A source bone has zero length.")
        posed = np.vstack(([0,0],np.cumsum(bone*(np.array(lengths)/units)[:,None],axis=0)))
        transferred.append((posed+anchor).tolist())
    return {"files":[_json(root,"retargeted.json",{"lengths":lengths,"frames":transferred})]}


def _puppet(data,root):
    from PIL import Image
    body,arm = [load(root,data.get(k),pixels=500_000) for k in ("body","arm")]
    if body.size!=arm.size or any(im.getchannel("A").getextrema()!=(0,255) for im in (body,arm)):
        raise ValueError("Use two aligned parts with transparent backgrounds.")
    pivot = [number(v,0,limit-1,integer=True) for v,limit in zip(items(data.get("pivot"),2,2),body.size)]
    angles = [number(v,-95,95) for v in items(data.get("angles"),2,20)]
    files = []
    for i,angle in enumerate(angles):
        limb = arm.rotate(angle,resample=Image.Resampling.BICUBIC,center=tuple(pivot))
        result = Image.alpha_composite(body,limb)
        files.append(save(root,f"pose-{i+1}.png",result))
    rig = {key:data[key] for key in ("body","arm","pivot","angles")}
    return {"files":[*files,_json(root,"puppet.json",rig)]}


def face(pigment,blink,smile,jaw):
    """Original vector mascot with parametric eyelids and independently deformable mouth contours."""
    from PIL import Image,ImageDraw
    import numpy as np
    blink,smile,jaw=number(blink,0,1),number(smile,-1,1),number(jaw,0,1)
    img = Image.new("RGBA",(240,240))
    d = ImageDraw.Draw(img)
    ink = "#112b3e"
    d.rounded_rectangle((48,178,192,236),radius=27,fill=color(pigment),outline=ink,width=4)
    for x in (50,190):
        d.ellipse((x-16,82,x+16,148),fill="#f0b357",outline=ink,width=4)
    d.rounded_rectangle((38,24,202,199),radius=54,fill="#f7eaca",outline=ink,width=5)
    d.rounded_rectangle((75,16,165,47),radius=15,fill=color(pigment),outline=ink,width=4)
    for x in (83,157):
        radius = 2+13*(1-blink)
        d.ellipse((x-11,98-radius,x+11,98+radius),fill=ink)
        if blink<.65:
            d.ellipse((x-6,91,x,97),fill="white")
    t = np.linspace(-1.,1.,29)
    top = [(120+34*k,146+10*smile*(1-k*k)-4*jaw*(1-k*k)) for k in t]
    bottom = [(x,y+4+22*jaw*(1-k*k)) for (x,y),k in zip(top,t)]
    d.polygon([*top,*reversed(bottom)],fill=ink)
    return img.resize((120,120),Image.Resampling.LANCZOS)


def _blend(data,root):
    poses = items(data.get("poses"),2,20)
    files = []
    for i,pose in enumerate(poses):
        visual = face(data.get("color","blue"),pose.get("blink",0),pose.get("smile",0),pose.get("jaw",0))
        files.append(save(root,f"expression-{i+1}.png",visual))
    return {"files":[*files,_json(root,"blendshapes.json",poses)]}


def _track(n,data,root):
    import numpy as np
    from PIL import ImageColor
    if n in (286,287):
        consent(data)
    palette = data.get("markers")
    labels = []
    if not isinstance(palette,dict) or not 1<=len(palette)<=12:
        raise ValueError("Name one to twelve colored markers.")
    for key,paint in palette.items():
        labels.append((text(key,40),np.array(ImageColor.getrgb(color(paint)))))
    if len({tuple(rgb) for _,rgb in labels})!=len(labels):
        raise ValueError("Choose a unique color per marker.")
    if n==286 and not {"shoulder","elbow","wrist"}<=set(palette):
        raise ValueError("Provide shoulder, elbow and wrist marker colors.")
    if n==287 and not {"nose","fingertip"}<=set(palette):
        raise ValueError("Provide nose and fingertip marker colors.")
    output=[]
    video,fps,_ = frames(root,data.get("video"))
    if n==296:
        focal = number(data.get("focal_px"),1,4000)
        depth = number(data.get("depth"),.01,1000)
    start = time.perf_counter()
    lost = 0
    for index,frame in enumerate(video):
        rgb = frame.astype("int16")
        row = {"time":index/fps,"markers":{}}
        for label,pigment in labels:
            yy,xx = np.nonzero(abs(rgb-pigment).max(axis=2)<42)
            obj = None
            if len(xx)>=4 and max(np.ptp(xx),np.ptp(yy))<max(frame.shape[:2])*.35:
                x,y = float(xx.mean()),float(yy.mean())
                obj = {"xy":[x,y],"box":[int(xx.min()),int(yy.min()),int(xx.max()+1),int(yy.max()+1)]}
                if n==296:
                    obj["xyz"] = [(x-frame.shape[1]/2)*depth/focal,(frame.shape[0]/2-y)*depth/focal,depth]
            else:
                lost += 1
            row["markers"][label]=obj
        output.append(row)
    if lost==len(output)*len(labels):
        raise ValueError("No requested target was found.")
    result = {"frames":output,"fps":fps,"lost":lost,"size":[video.shape[2],video.shape[1]],
              "processing_ms_per_frame":(time.perf_counter()-start)*1000/len(video)}
    return {"files":[_json(root,"tracks.json",result)],"lost":lost}


def _cloth(data,root):
    import numpy as np
    from PIL import Image,ImageDraw
    n = number(data.get("grid",8),4,14,integer=True)
    steps = number(data.get("frames",16),8,96,integer=True)
    wind = number(data.get("wind",1.),-4,4)
    spacing = 1/(n-1)
    y,x = np.mgrid[0:n,0:n]
    p = np.stack([x*spacing,y*spacing,np.zeros_like(x)],axis=2).reshape(-1,3)
    rest = p.copy()
    velocity = np.zeros_like(p)
    pairs = [(i,i+j) for i in range(n*n) for j in (1,n) if i+j<n*n and (j!=1 or (i+1)%n)]
    a,b = np.array(pairs).T
    cache=[]
    rng = np.random.default_rng(number(data.get("seed",17),0,1_000_000,integer=True))
    particles = rng.random((16,3))
    v = rng.uniform(-.8,.8,particles.shape)
    v[:,1] = -1.
    dt = 1/120
    for frame in range(steps):
        checkpoint()
        for sub in range(6):
            delta = p[b]-p[a]
            norm = np.linalg.norm(delta,axis=1)
            force = delta*(1900*(1-spacing/np.maximum(norm,.000001)))[:,None]
            acceleration = np.zeros_like(p)
            np.add.at(acceleration,a,force)
            np.add.at(acceleration,b,-force)
            acceleration[:,1] += 2.
            acceleration[:,2] += wind*(1+.5*np.sin(frame*.26+2*p[:,0]))
            velocity = .98*(velocity+dt*acceleration)
            p[n:] += velocity[n:]*dt
            p[:n] = rest[:n]
            v[:,1] += 3*dt
            particles += v*dt
            bouncing = particles[:,1]>1.2
            particles[bouncing,1] = 1.2
            v[bouncing,1] *= -.65
        if not np.isfinite(p).all() or np.max(np.abs(p))>4:
            raise ValueError("Cloth simulation escaped its physical bounds.")
        cache.append({"cloth":p.round(6).tolist(),"particles":particles.round(6).tolist()})
    image = Image.new("RGB",(240,240),"#16343f")
    d = ImageDraw.Draw(image)
    def project(v):
        return 28+160*v[0]+50*v[2],18+162*v[1]+18*v[2]
    for i,j in pairs:
        d.line([project(p[i]),project(p[j])],fill="#b8f5dd",width=2)
    for q in particles:
        x,y=project(q)
        d.ellipse((x-2,y-2,x+2,y+2),fill="#ffc763")
    return {"files":[_json(root,"effect.json",{"grid":n,"fps":20,"frames":cache}),save(root,"effect.png",image)]}


def _composite(n,data,root):
    import numpy as np
    from PIL import Image,ImageDraw,ImageFont
    video,fps,audio = frames(root,data.get("video"))
    count,h,w,_ = video.shape
    layers=[]
    files=[]
    measure={}
    if n==290:
        for spec in items(data.get("layers"),hi=10):
            overlay = load(root,spec.get("image"),pixels=2_000_000)
            x,y = [number(v,0,limit,integer=True) for v,limit in zip(items(spec.get("xy"),2,2),(w-overlay.width,h-overlay.height))]
            a = number(spec.get("first",0),0,count-1,integer=True)
            b = number(spec.get("end",count),a+1,count,integer=True)
            layers.append((overlay,x,y,a,b))
    if n==292:
        bg = load(root,data.get("background"),pixels=2_000_000)
        if bg.size!=(w,h):
            raise ValueError("Choose a background at the video resolution.")
        background = np.asarray(bg.convert("RGB"),dtype="float32")
    if n==294:
        charset = text(data.get("charset","@%#*+=-:."),24)
        if len(charset)<4 or min(w,h)<48:
            raise ValueError("Use at least four characters and 48 pixels per side.")
        font = ImageFont.load_default(size=10)
    order = list(range(count))
    if n==295:
        mode = data.get("mode")
        if mode=="reverse":
            order.reverse()
        elif mode=="boomerang":
            order += order[-2:0:-1]
            if len(order)>192 or len(order)/fps>8 or len(order)*w*h>12_000_000:
                raise ValueError("Choose a shorter clip so the round trip remains inside the local frame budget.")
        else:
            raise ValueError("Choose reverse or boomerang motion.")
        audio = None
    def compose():
        for index in order:
            checkpoint()
            frame = video[index]
            img = Image.fromarray(frame)
            if n==290:
                img = img.convert("RGBA")
                for overlay,x,y,a,b in layers:
                    if a<=index<b:
                        img.alpha_composite(overlay,(x,y))
            if n==292:
                pixels = frame.astype("float32")
                r,g,b = pixels.transpose(2,0,1)
                key = np.clip((g-np.maximum(r,b)-12)/64,0.,1.)
                pixels[:,:,1] -= .9*np.maximum(0,g-np.maximum(r,b))*key
                img = Image.fromarray(np.rint(pixels*(1-key[:,:,None])+background*key[:,:,None]).astype("uint8"))
                if index==0:
                    files.append(save(root,"matte.png",Image.fromarray(np.rint((1-key)*255).astype("uint8"))))
            if n==294:
                cells = np.asarray(img.convert("L").resize((w//7,h//11)))
                rows = ["".join(charset[int(v)*(len(charset)-1)//255] for v in line) for line in cells]
                if index==0:
                    path=target(root,"cells.txt")
                    path.write_text("\n".join(rows),encoding="utf-8")
                    files.append(path.name)
                img=Image.new("RGB",(w,h),"#061a1a")
                draw=ImageDraw.Draw(img)
                for j,row in enumerate(rows):
                    for i,c in enumerate(row):
                        draw.text((i*7,j*11),c,font=font,fill="#60e6b2")
                pixels = np.array(img)
                pixels[::2]//=2
                img=Image.fromarray(pixels)
            yield img
    start=time.perf_counter()
    name = _encode_frames(root,"composite.mp4",compose(),fps,audio)
    measure["ms_per_frame"] = (time.perf_counter()-start)*1000/len(order)
    return {"files":[name,*files],"frames":len(order),"fps":fps,**measure}


def _title(data,root):
    from PIL import Image,ImageDraw,ImageFont
    title = text(data.get("title"),48)
    width,height = size(data.get("size",[320,180]))
    if width%2 or height%2 or max(width,height)>720 or min(width,height)<96:
        raise ValueError("Choose even dimensions from 96 to 720 pixels.")
    duration = number(data.get("seconds",2),1,6,integer=True)
    hue = color(data.get("color","gold"))
    fps = 15
    for point in range(height//3,9,-1):
        font = ImageFont.load_default(size=point)
        l,t,r,b = font.getbbox(title)
        if r-l<=width*.8:
            break
    else:
        raise ValueError("The title is too long for the canvas.")
    def render():
        for i in range(duration*fps):
            phase = i/(duration*fps-1)
            alpha = min(1.,4*phase,4*(1-phase))
            alpha = alpha*alpha*(3-2*alpha)
            background = Image.new("RGB",(width,height),"#10253a")
            page = background.copy()
            d = ImageDraw.Draw(page)
            offset = round(height*.15*(1-alpha))
            d.text(((width-r-l)/2,(height-b-t)/2+offset),title,font=font,fill="#f9f8e9")
            half = round(alpha*(r-l)/2)
            y = round(height*.77)
            d.rectangle((width//2-half,y,width//2+half,y+3),fill=hue)
            yield Image.blend(background,page,alpha)
    clip = _encode_frames(root,"title.mp4",render(),fps)
    return {"files":[clip],"fps":fps,"frames":fps*duration,"ink":[r-l,b-t],"point":point}


def _speech(data,root,fps):
    import numpy as np
    consent(data)
    audio = source(root,data.get("speech"))
    samples,sr = sound(root,data["speech"])
    if not .25<=len(samples)/sr<=8:
        raise ValueError("Choose between .25 and 8 seconds of speech.")
    n = math.ceil(fps*len(samples)/sr)
    energy = []
    for i in range(n):
        window = samples[round(i*sr/fps):round((i+1)*sr/fps)]
        energy.append(float(np.sqrt(np.mean(window**2))) if len(window) else 0.)
    if max(energy)<.01:
        raise ValueError("No speech activity was detected.")
    jaw = np.clip((np.array(energy)-.006)/(max(energy)*.64),0.,1.)
    return audio,jaw.tolist()


def _avatar(n,data,root):
    from PIL import Image, ImageDraw, ImageFont
    from scaffold.audio_pipeline import render_srt
    fps = number(data.get("fps",12),8,24,integer=True)
    pigment = color(data.get("color","blue"))
    if n in (299,300):
        rights(data)
    if n==299:
        count = number(data.get("frames"),10,120,integer=True)
        audio,jaw = None,[0.]*count
    else:
        audio,jaw = _speech(data,root,fps)
        count = len(jaw)
    backgrounds=[]
    if n in (299,300):
        cursor=0
        for row in items(data.get("shots"),2 if n==299 else 1,6):
            name = row.get("background")
            image=load(root,name,pixels=1_000_000)
            if image.size!=(256,160):
                raise ValueError("Provide 256 by 160 pixel storyboard plates.")
            end = number(row.get("end",count),cursor+1,count,integer=True)
            backgrounds.append((cursor,end,image,name,digest(source(root,name))))
            cursor=end
        if cursor!=count:
            raise ValueError("Storyboard shots must cover the entire clip.")
    else:
        backgrounds.append((0,count,Image.new("RGBA",(256,160),"#d6ece8"),None,None))
    cues = []
    if n in (297,298):
        cursor=0
        for cue in items(data.get("cues"),hi=24):
            a=number(cue.get("start"),cursor,count-1,integer=True)
            b=number(cue.get("end"),a+1,count,integer=True)
            cursor=b
            value=cue.get("expression","neutral")
            if value not in ("happy","neutral","sad"):
                raise ValueError("Choose happy, neutral or sad as the explicit expression cue.")
            words = text(cue.get("line"),38) if n==297 else ""
            cues.append({"first":a,"end":b,"expression":value,"line":words})
        if n==297 and any(v>.05 and not any(c["first"]<=i<c["end"] for c in cues) for i,v in enumerate(jaw)):
            raise ValueError("The supplied script does not cover the audible speech.")
    files=[]
    if n==297:
        subtitles=render_srt([{"start_s":c["first"]/fps,"end_s":c["end"]/fps,"text":c["line"]} for c in cues])
        path=target(root,"dialogue.srt")
        path.write_text(subtitles,encoding="utf-8")
        files.append(path.name)
    poses=[]
    def animate():
        font = ImageFont.load_default(size=11)
        for i,mouth in enumerate(jaw):
            shot = next(k for k,(a,b,*_) in enumerate(backgrounds) if a<=i<b)
            base = backgrounds[shot][2].copy()
            cue = next((row for row in cues if row["first"]<=i<row["end"]),None)
            expression = cue["expression"] if cue else "neutral"
            smile = {"neutral":0.,"happy":.9,"sad":-.8}[expression]
            blink = max(0,1-abs((i%31)-9)/1.7)
            avatar = face(pigment,blink,smile,mouth)
            x = 68+round(8*math.sin(i/fps*2))
            y = 10+round(2*math.sin(i/fps*5))
            base.alpha_composite(avatar,(x,y))
            poses.append({"frame":i,"shot":shot,"blink":blink,"smile":smile,"jaw":mouth,"xy":[x,y]})
            if cue and cue["line"]:
                d = ImageDraw.Draw(base)
                d.rectangle((0,136,256,160),fill="#102b40")
                d.text((128,147),cue["line"],font=font,anchor="mm",fill="#ffffff")
            yield base
    started = time.perf_counter()
    clip = _encode_frames(root,"avatar.mp4",animate(),fps,audio)
    elapsed = time.perf_counter()-started
    spec = {"version":1,"color":pigment,"poses":poses,"fps":fps,"cues":cues,"expression_source":"explicit",
            "shots":[{"first":a,"end":b,"name":name,"sha256":token} for a,b,_,name,token in backgrounds],
            "speech_sha256":digest(audio) if audio else None,"recording_consent":bool(audio and data.get("consent"))}
    if n==300:
        # A reusable recipe never copies a one-run recording permission into another job.
        spec["recipe"]={k:data[k] for k in ("color","fps","shots","speech") if k in data}
    return {"files":[clip,_json(root,"avatar.json",spec),*files],"fps":fps,"frames":count,"render_ms_per_frame":1000*elapsed/count}


def run(n,data,root):
    if n==281:
        return _keyframes(data,root)
    if n==282:
        return _rig3d(data,root)
    if n==283:
        return _retarget(data,root)
    if n==284:
        return _puppet(data,root)
    if n==285:
        return _blend(data,root)
    if n in (286,287,291,296):
        return _track(n,data,root)
    if n==289:
        return _cloth(data,root)
    if n in (290,292,294,295):
        return _composite(n,data,root)
    if n==293:
        return _title(data,root)
    if n in (288,297,298,299,300):
        return _avatar(n,data,root)
    raise ValueError("Unknown motion operation.")



def verify(n,data,result,root):
    import numpy as np
    from PIL import Image
    names = result["files"]
    first = confined(root,names[0])
    if n==282:
        posed,original = _read(root,names[0]),_read(root,data["mesh"])
        recipe = read_json(confined(root,names[1]))
        weights = np.asarray(recipe["weights"])
        if not np.allclose(weights.sum(axis=1),1.) or weights.min()<0 or weights.max()>1:
            return False
        base = weights[:,1]==0
        tip = weights[:,1]==1
        pivot = recipe["bones"][1]["pivot"]
        return (posed.is_volume and recipe["bones"][1]["parent"]==0 and np.allclose(original.vertices[base],posed.vertices[base])
                and np.allclose(np.linalg.norm(posed.vertices[tip]-pivot,axis=1),np.linalg.norm(original.vertices[tip]-pivot,axis=1))
                and np.array_equal(posed.faces,original.faces) and recipe["source"]==digest(confined(root,data["mesh"])))
    if n==283:
        movement = np.asarray(read_json(first)["frames"])
        vectors = np.diff(movement,axis=1)
        raw = np.diff(np.asarray(data["motion"]),axis=1)
        return (np.allclose(movement[:,0],data["anchor"]) and np.allclose(np.linalg.norm(vectors,axis=2),data["lengths"])
                and np.allclose(raw/np.linalg.norm(raw,axis=2,keepdims=True),vectors/np.asarray(data["lengths"])[None,:,None]))
    if n in (284,285):
        expected = data["angles"] if n==284 else data["poses"]
        poses = [load(root,f) for f in names[:-1]]
        manifest = read_json(confined(root,names[-1]))
        if (manifest["angles"] if n==284 else manifest)!=expected or len(poses)!=len(expected):
            return False
        if not all(img.getchannel("A").getextrema()==(0,255) for img in poses):
            return False
        if n==284:
            body = np.array(load(root,data["body"]))[:,:,3]
            return all(np.all(np.asarray(img)[:,:,3]>=body) for img in poses) and len({img.tobytes() for img in poses})>1
        return (all(img.size==(120,120) and img.getchannel("A").getbbox()[2]<120 for img in poses)
                and len({img.tobytes() for img in poses})>1)
    if n in (286,287,291,296):
        trace = read_json(first)
        records = trace["frames"]
        video,fps,_ = frames(root,data["video"])
        if len(video)!=len(records) or trace["fps"]!=fps or trace["processing_ms_per_frame"]<=0:
            return False
        lost = 0
        for i,row in enumerate(records):
            if set(row["markers"])!=set(data["markers"]) or abs(row["time"]-i/fps)>1e-5:
                return False
            for label,point in row["markers"].items():
                if point is None:
                    lost += 1
                else:
                    x,y = point["xy"]
                    l,t,r,b = point["box"]
                    if not (0<=l<=x<r<=video.shape[2] and 0<=t<=y<b<=video.shape[1]):
                        return False
                    if n==296:
                        u,v,z = point["xyz"]
                        if z!=data["depth"] or not np.allclose([u*data["focal_px"]/z+video.shape[2]/2,video.shape[1]/2-v*data["focal_px"]/z],[x,y]):
                            return False
                if "reference" in data:
                    truth = data["reference"][i][label]
                    if (point is None)!=(truth is None) or point is not None and np.linalg.norm(np.array(point["xy"])-truth)>1.2:
                        return False
        return trace["lost"]==lost==result["lost"]
    if n==289:
        cache = read_json(first)
        side = cache["grid"]
        cells = np.asarray([sample["cloth"] for sample in cache["frames"]]).reshape(-1,side,side,3)
        peak = max(np.linalg.norm(np.diff(cells,axis=axis),axis=-1).max() for axis in (1,2))
        return (len(cells)==data.get("frames",16) and np.allclose(cells[:,0],cells[0,0]) and peak*(side-1)<1.22
                and not np.allclose(cells[0,-1],cells[-1,-1]) and load(root,names[1]).size==(240,240))
    duration,video,audio=probe_file(first,count=True)
    count=int(video["nb_read_frames"])
    if n==281:
        curve = read_json(confined(root,names[1]))
        values = np.array(curve["degrees"])
        if count!=len(values) or count!=data["keys"][-1][0]+1 or abs(duration-count/curve["fps"])>.05:
            return False
        for (a,lo),(b,hi) in zip(data["keys"],data["keys"][1:]):
            if values[a]!=lo or values[b]!=hi or np.any(np.diff(values[a:b+1])*(hi-lo)<0):
                return False
        return True
    if abs(duration-result["frames"]/result["fps"])>.05+1/result["fps"] or count!=result["frames"]:
        return False
    if n==293:
        values = _raw(first,96,54,15,duration=6)
        return (np.std(values[len(values)//2])>10 and np.std(values[0])<3 and np.std(values[-1])<3
                and result["ink"][0]<=video["width"]*.8 and result["point"]>=10)
    if n in (288,297,298,299,300):
        spec = read_json(confined(root,names[1]))
        rows = spec["poses"]
        if (len(rows)!=count or any(row["frame"]!=i or not 0<=row["jaw"]<=1 or not 0<=row["blink"]<=1
            for i,row in enumerate(rows)) or spec["color"]!=color(data.get("color","blue")) or spec["expression_source"]!="explicit"):
            return False
        if n!=299:
            samples,sr = sound(root,data["speech"])
            rms = []
            for i in range(count):
                region = samples[round(i*sr/result["fps"]):round((i+1)*sr/result["fps"])]
                rms.append(float(np.sqrt(np.mean(region**2))) if len(region) else .0)
            jaw = [row["jaw"] for row in rows]
            if (not audio or not spec["recording_consent"] or spec["speech_sha256"]!=digest(confined(root,data["speech"]))
                    or abs(len(samples)/sr-duration)>.18 or max(jaw)<.1 or any(x>.01 and e<.005 for x,e in zip(jaw,rms))):
                return False
        if n in (299,300):
            for cue,shot in zip(spec["shots"],data["shots"]):
                if cue["sha256"]!=digest(confined(root,shot["background"])) or not cue["first"]<cue["end"]<=count:
                    return False
            if n==300 and ("consent" in spec["recipe"] or spec["recipe"]["shots"]!=data["shots"]):
                return False
            return len(set(row["shot"] for row in rows))==len(data["shots"])
        if n==297:
            text_file = confined(root,names[2]).read_text(encoding="utf-8")
            return all(c["line"] in text_file for c in data["cues"])
        if n==298:
            return all(rows[c["start"]]["smile"]=={"happy":.9,"sad":-.8,"neutral":0.}[c["expression"]] for c in data["cues"])
        return True
    original,fps,track = frames(root,data["video"])
    rendered,_,_ = frames(root,names[0])
    if n==295:
        reference = original[::-1] if data["mode"]=="reverse" else np.concatenate((original,original[-2:0:-1]))
        return rendered.shape==reference.shape and np.abs(rendered.astype(float)-reference).mean()<9
    if rendered.shape!=original.shape or bool(audio)!=bool(track):
        return False
    if n==290:
        for i,image in enumerate(original):
            reference=Image.fromarray(image).convert("RGBA")
            for row in data["layers"]:
                if row.get("first",0)<=i<row.get("end",len(original)):
                    reference.alpha_composite(load(root,row["image"]),tuple(row["xy"]))
            if np.abs(np.asarray(reference.convert("RGB"),dtype=float)-rendered[i]).mean()>10:
                return False
        return True
    if n==292:
        mask = np.asarray(load(root,names[1]).convert("L"))>127
        if "reference_mask" in data:
            gold = np.asarray(load(root,data["reference_mask"]).convert("L"))>127
            if np.mean(mask!=gold)>.015:
                return False
        bg = np.asarray(load(root,data["background"]).convert("RGB"),dtype=float)
        return bool(mask.any() and (~mask).any() and np.mean(abs(bg[~mask]-rendered[0][~mask]))<15)
    if n==294:
        grid=confined(root,names[1]).read_text(encoding="utf-8").splitlines()
        return (len(grid)==rendered.shape[1]//11 and all(len(row)==rendered.shape[2]//7 for row in grid)
                and len(set("".join(grid)))>=2 and np.std(rendered)>8 and result["ms_per_frame"]>0)
    return False


def marker_sample(n,root):
    from PIL import Image, ImageDraw
    palette = {286:{"shoulder":"red","elbow":"blue","wrist":"gold"},287:{"nose":"blue","fingertip":"gold"}}.get(n,{"target":"red"})
    reference=[]
    def generate():
        for i in range(12):
            image=Image.new("RGB",(160,96),"#142235")
            draw=ImageDraw.Draw(image)
            expected={}
            for j,(key,pigment) in enumerate(palette.items()):
                x,y=26+16*j+i*4,18+28*j+round(4*math.sin(i/2))
                expected[key]=None
                if n==291 and i==7:
                    continue
                expected[key]=[x,y]
                draw.ellipse((x-7,y-7,x+7,y+7),fill=color(pigment))
            reference.append(expected)
            yield image
    name=_encode_frames(root,"marked.mp4",generate(),12)
    return {"video":name,"markers":palette,"consent":True,"reference":reference,"depth":2,"focal_px":150}


def effect_sample(n,root):
    from PIL import Image, ImageDraw
    def generate():
        for i in range(12):
            image=Image.new("RGB",(160,96),"#00d000" if n==292 else "#284554")
            d=ImageDraw.Draw(image)
            x=22+i*7
            d.rectangle((x,20,x+35,70),fill="#f4a649")
            if n==292 and i==0:
                mask=Image.new("L",image.size)
                ImageDraw.Draw(mask).rectangle((x,20,x+35,70),fill=255)
                save(root,"truth.png",mask)
            yield image
    name=_encode_frames(root,"source.mp4",generate(),12)
    if n==290:
        for i,pigment in enumerate(("#1e3ab1ba","#c93b5694")):
            save(root,f"layer-{i}.png",Image.new("RGBA",(40,36),pigment))
        return {"video":name,"layers":[{"image":"layer-0.png","xy":[10,10],"end":8},
                                        {"image":"layer-1.png","xy":[22,22],"first":4}]}
    if n==292:
        bg=save(root,"back.png",Image.new("RGB",(160,96),"#785e99"))
        return {"video":name,"background":bg,"reference_mask":"truth.png"}
    return {"video":name,**({"mode":"boomerang"} if n==295 else {"charset":"#%*+=-."})}


def example(n,root):
    from PIL import Image,ImageDraw
    if n==281:
        return {"keys":[[0,-52],[8,60],[16,-25]],"fps":12}
    if n==282:
        import trimesh as tm
        model=tm.creation.icosphere(subdivisions=2)
        model.apply_scale([.42,.55,1.7])
        return {"mesh":_write(root,"body.obj",model),"joint":.56,"angle":27}
    if n==283:
        return {"anchor":[1,0],"lengths":[1.5,1.2],"motion":[[[0,0],[0,1],[.3,2]],[[.1,0],[.4,.9],[.25,1.85]]]}
    if n==284:
        base=Image.new("RGBA",(180,180))
        arm=base.copy()
        ImageDraw.Draw(base).rounded_rectangle((40,38,118,144),radius=20,fill="#1e7c87")
        ImageDraw.Draw(arm).rounded_rectangle((85,75,158,96),radius=10,fill="#edab51")
        return {"body":save(root,"body.png",base),"arm":save(root,"arm.png",arm),"pivot":[94,85],"angles":[-40,0,45]}
    if n==285:
        return {"color":"green","poses":[{"blink":1},{"smile":1},{"smile":-.7,"jaw":.6}]}
    if n in (286,287,291,296):
        return marker_sample(n,root)
    if n==289:
        return {"wind":1.7,"frames":20,"seed":42}
    if n in (290,292,294,295):
        return effect_sample(n,root)
    if n==293:
        return {"title":"The Orchard","color":"gold","seconds":1}
    data={"fps":12,"color":"green"}
    if n!=299:
        speech,_=speak("The sun is rising.")
        count=math.ceil(len(speech)*12/RATE)
        data.update(speech=write_sound(root,"speech.wav",speech,RATE),consent=True)
        if n==297:
            data.update(cues=[{"start":0,"end":count,"line":"The sun is rising."}])
        if n==298:
            data.update(cues=[{"start":0,"end":count//2,"expression":"neutral"},{"start":count//2,"end":count,"expression":"happy"}])
    else:
        count=18
        data["frames"]=count
    if n in (299,300):
        for index,pigment in enumerate(("#6d879f","#e8b36a")):
            save(root,f"plate-{index}.png",Image.new("RGB",(256,160),pigment))
        data.update(rights="owned",shots=[{"background":"plate-0.png","end":count//2},{"background":"plate-1.png","end":count}])
    return data


TOOLS = tools(SPECS,run,example,verify)

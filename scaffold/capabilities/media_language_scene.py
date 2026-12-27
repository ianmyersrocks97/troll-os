"""Owner-defined stills, geometric props, calibrated motion and character timelines."""
from __future__ import annotations

import re

from .media_language import (
    AUDIO, CLIP, COLOR, IMAGES, MAKE, NUMBER, PHOTO, SIZE, SOUND, VIDEOS,
    ActionError, _consent, _ext, _int, _num, _one, _pair, _rights, _size,
)

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

N = NUMBER
COORD = rf"\(\s*([+-]?{N})\s*,\s*([+-]?{N})\s*\)"
DIMS = rf"({N})\s*(?:by|x|×)\s*({N})\s*(?:by|x|×)\s*({N})"
POINT = rf"\(\s*({N})\s*,\s*({N})\s*,\s*({N})\s*\)"
BREAK = r"(?:,?\s+and\s+|,\s*|;\s*)"


def _pieces(raw, length=12):
    values = re.split(BREAK, raw)
    if not 1 <= len(values) <= length or not all(values):
        raise ActionError(f"Provide one to {length} entries separated by commas or ‘and’.")
    return values


def _rows(raw, limit):
    rows = re.split(r"\s*;\s*|,? and ", raw, flags=re.I)
    if not 1 <= len(rows) <= limit or not all(rows):
        raise ActionError(f"Provide one to {limit} entries separated by semicolons.")
    return rows


def _values(tokens, low, high, about="a dimension"):
    return [_num(t, low, high, about) for t in tokens]


def _colors(raw, least=1, most=8):
    colors = _pieces(raw, most)
    if len(colors) < least or len(colors) != len(set(colors)) or not all(re.fullmatch(COLOR, s) for s in colors):
        raise ActionError(f"Specify {least} to {most} distinct named colors or six-digit hex values.")
    return colors


def _drawing(q):
    m = re.fullmatch(rf"{MAKE}(?:(parametric|cad|mechanical) )?(?:mounting )?plate (?:measuring )?{DIMS}\s*mm "
                     rf"with (?:an? )?({N})\s*mm (?:diameter )?(?:center|centre|centered|centred|central) hole", q)
    if m:
        dims = _values(m.group(2,3,4), .5, 1000)
        diameter = _num(m[5], .4, min(dims[:2])-.5, "a hole diameter in millimetres")
        if m[1]:
            return 264, {"size":dims, "hole":diameter}
        # The brief tool accepts a normalized English sentence, including explicit units.
        numbers = [f"{x:.5f}".rstrip("0").rstrip(".") for x in [*dims, diameter]]
        return 277, {"brief":"plate {} x {} x {} mm with {} mm center hole".format(*numbers)}
    if m := re.fullmatch(rf"{MAKE}(?:dimensioned )?assembly drawing (?:of|for|with) (.+)", q, re.I):
        parts = []
        for row in _rows(m[1], 20):
            item = re.fullmatch(rf"(?:an? )?([\w -]{{1,40}}?) {DIMS}\s*mm at {POINT}", row, re.I)
            if not item:
                raise ActionError("Give each part a name, three dimensions in mm and an origin such as (0,0,0).")
            parts.append({"name":item[1], "size":_values(item.group(2,3,4),1,1000),
                          "origin":_values(item.group(5,6,7),0,2000,"a component origin")})
        return 265, {"parts":parts}


def _stills(q):
    if m := re.fullmatch(rf"(?:ray[- ]?trace|render|{MAKE}ray[- ]?traced (?:image|still) of) "
                         rf"((?:a )?{COLOR} (?:sphere|ball)\b.+?) (?:at|in) {SIZE}", q):
        spheres = []
        for part in _rows(m[1], 6):
            item = re.fullmatch(rf"(?:a )?({COLOR}) (?:sphere|ball)(?: of| with)? (?:a )?radius (?:of )?({N})(?: at {COORD})?", part)
            if not item:
                raise ActionError("Give each sphere a color, radius and optional (x,z) position.")
            spheres.append({"color":item[1], "radius":_num(item[2],.1,2,"a sphere radius"),
                            "at":_values(item.group(3,4),-3,3,"a sphere position") if item[3] else [0.,0.]})
        if len({tuple(s["at"]) for s in spheres}) != len(spheres):
            raise ActionError("Choose a distinct (x,z) position for each sphere.")
        return 269, {"size":[_int(t,64,768,"a render dimension") for t in m.group(2,3)], "spheres":spheres}
    if m := re.fullmatch(rf"{MAKE}{DIMS}\s*(?:m|meters?|metres?) (?:room|interior) with (.+?) (?:at|in) {SIZE}", q):
        room = _values(m.group(1,2,3),2,12,"a room dimension in metres")
        furniture = []
        for row in _rows(m[4],10):
            item = re.fullmatch(rf"(?:a )?({COLOR}) (?:block|box|bench|cabinet|table) {DIMS}\s*m (?:centered |centred )?at {POINT}", row)
            if not item:
                raise ActionError("Describe each furniture block by color, width × height × depth in m and its center (x,y,z).")
            dims = _values(item.group(2,3,4),.025,10)
            position = _values(item.group(5,6,7),0,12,"a position in metres")
            if any(c-s/2 < -1e-5 or c+s/2 > end+1e-5 for c,s,end in zip(position,dims,room)):
                raise ActionError("Place each furniture block entirely inside the room.")
            furniture.append({"color":item[1], "size":dims, "center":position})
        return 270, {"size":[_int(t,64,768,"a render dimension") for t in m.group(5,6)],
                     "room":room, "furniture":furniture}


def _props(q, rights):
    if m := re.fullmatch(rf"{MAKE}(?:3d )?(?:game )?(?:prop kit|prop pack|asset pack|collection of props) (?:of|with|including) (.+)", q):
        palette, props = [], []
        for row in _rows(m[1],8):
            item = re.fullmatch(rf"(?:an? )?({COLOR}) ({N})\s*(m|metres?|meters?|cm|mm)(?: tall)? "
                                r"(crystal|planter|stone|trunk)(?: with (\d+) sides)?", row)
            if not item:
                raise ActionError("For each prop give a color and height, then crystal, planter, stone or trunk.")
            height = round(float(item[2])*{"cm":.01, "mm":.001}.get(item[3],1.),8)
            if not .05 <= height <= 1000:
                raise ActionError("Use prop heights between 5 cm and 1,000 m.")
            palette.append(item[1])
            props.append({"kind":item[4], "height":height, "sides":_int(item[5] or 6,4,12,"a side count")})
        if len(props) < 2:
            raise ActionError("Choose at least two props for the kit.")
        return 280, {"props":props, "palette":palette, "rights":_rights(rights)}
    if m := re.fullmatch(rf"(?:simulate|model|test) (?:a )?(?:spring )?slider with (?:a )?({N})\s*mm bore,? "
                         rf"(?:a )?({N})\s*mm rod,? ({N})\s*mm tolerance,? spring ({N}),? load ({N}),? "
                         rf"(?:and )?({N})\s*mm travel", q):
        bore, rod, tolerance, spring, load, travel = (
            _num(m[i], low, high, label) for i,(low,high,label) in enumerate(
                [(5,100,"a bore"),(1,100,"a rod diameter"),(0,1,"a tolerance"),(.1,200,"a spring setting"),
                 (.001,2,"a load setting"),(1,60,"travel")],1))
        if bore <= rod+2*tolerance or load/spring >= travel:
            raise ActionError("This illustration needs a positive clearance and enough travel for the selected spring.")
        return 279, {"bore":bore, "rod":rod, "tolerance":tolerance, "spring":spring, "load":load, "travel":travel}


def _motion(raw):
    q = raw.casefold()
    if m := re.fullmatch(r"(?:animate|keyframe) (?:a |the )?(?:joint|arm|hinge) at (\d+)\s*fps(?: with keyframes)?[: ]+(.+)", q):
        keys = []
        for row in _pieces(m[2],32):
            key = re.fullmatch(rf"(?:frame )?(\d+)(?: at| to| =|:)? ([+-]?{N})(?: degrees?|°)?", row)
            if not key:
                raise ActionError("Use frame numbers and angles, starting with frame 0.")
            frame = _int(key[1],keys[-1][0]+1 if keys else 0,240 if keys else 0,"an increasing keyframe")
            keys.append([frame,_num(key[2],-175,175,"an angle in degrees")])
        if len(keys)<2:
            raise ActionError("Choose at least two keyframes.")
        return 281, {"keys":keys, "fps":_int(m[1],5,30,"a frame rate")}
    if m := re.fullmatch(rf"retarget (?:this |my )?(?:2d |planar )?(?:motion|joint chain) (?:to|with) "
                         rf"(?:bone )?lengths (.+?) (?:and |with )?(?:an? )?anchor (?:at )?{COORD}:\s*(.+)",q):
        lengths = _values(_pieces(m[1],12),.01,10,"a bone length")
        motion = []
        for row in _rows(m[4],240):
            positions = re.split(r"\s*,?\s+(?=\()",row.strip())
            if len(positions) != len(lengths)+1:
                raise ActionError("List every joint in order for each frame, with frames separated by semicolons.")
            frame = []
            for pos in positions:
                values = re.fullmatch(COORD,pos)
                if not values:
                    raise ActionError("Give each joint a position such as (0.2,1).")
                point = _values(values.groups(),-100,100,"a joint coordinate")
                if frame and frame[-1] == point:
                    raise ActionError("Neighboring joints cannot have the same position.")
                frame.append(point)
            motion.append(frame)
        if len(lengths)<2 or len(motion)<2:
            raise ActionError("Retarget at least two bones over at least two frames.")
        return 283, {"anchor":_values(m.group(2,3),-100,100,"an anchor coordinate"),"lengths":lengths,"motion":motion}


def _pictures(q, names, rights):
    if m := re.fullmatch(rf"{MAKE}(?:reusable )?(?:photo|image) (?:recipe|preset)(?: for {PHOTO})? "
                         rf"(?:at |of )?{SIZE}(?: with)? contrast ({N})(?:x)?(?:,? (?:and )?(?:minimum|min) contrast ({N}))?"
                         rf"(?:,? (?:and )?(?:maximum|max) clipping ({N})(%| percent))?",q):
        return 260, {"image":_one(names,"source image"), "recipe":{
            "version":1, "size":_size(m[1],m[2]), "contrast":_num(m[3],.2,3,"a contrast factor"),
            "min_contrast":_num(m[4] or 0,0,127,"a minimum contrast"),
            "max_clip":_num(m[5] or 100,0,100,"a clipping percentage")/100}}
    if m := re.fullmatch(rf"(?:{MAKE}|rig (?:a )?)(?:2d )?(?:puppet|cutout)(?: from (?:source and source|my layers|these images))?"
                         rf" with (?:an? )?(?:arm )?pivot (?:at )?{COORD} (?:and |with )?(?:arm )?(?:angles|poses) (.+?)(?: degrees?|°)?",q):
        body, arm = _pair(names,"transparent body and arm images")
        angles = _values(_pieces(m[3],20),-95,95,"an arm angle")
        if len(set(angles))<2:
            raise ActionError("Give at least two different arm angles for the puppet.")
        return 284, {"body":body, "arm":arm, "pivot":[_int(x,0,499999,"a pivot coordinate") for x in m.group(1,2)],
                     "angles":angles}
    if m := re.fullmatch(rf"(?:reconstruct (?:a |the )?|{MAKE})(?:calibrated )?(stereo point cloud|gaussian splats?|splat scene)"
                         rf" from (?:my |the |these )?(?:photos|images|views|stereo pair) with (.+?) markers,? "
                         rf"(?:a )?({N})\s*(?:px|pixel) focal length,? (?:and )?(?:a )?baseline (?:of )?({N})"
                         rf"(?:,? (?:and |with )?(?:a )?(?:reference|third) (?:view|camera) at x\s*=?\s*([+-]?{N}))?",q):
        splats = not m[1].startswith("stereo")
        if len(names)!=(3 if splats else 2) or splats!=bool(m[5]):
            raise ActionError("Use two calibrated images for points. Splats also need a third reference view and its x position.")
        baseline = _num(m[4],.001,500,"a baseline")
        data = {"left":names[0],"right":names[1],"markers":_colors(m[2],3,24),
                "focal_px":_num(m[3],1,8000,"the focal length in pixels"),"baseline":baseline}
        if splats:
            data.update(holdout=names[2],camera_x=_num(m[5],-baseline,2*baseline,"the reference camera x position"))
        return (276 if splats else 275),data
    if m := re.fullmatch(rf"(?:animate (?:a |the )?|{MAKE})(?:({COLOR}) )?(?:character|avatar) (?:across|over|on) "
                         r"(?:the |these |my )?(?:plates|backgrounds|images) at (\d+)\s*fps for (\d+) frames (?:each|per shot)",q):
        per = _int(m[3],1,60,"a shot length")
        total = len(names)*per
        if not 2<=len(names)<=6 or not 10<=total<=120:
            raise ActionError("Select two to six background plates with 10 to 120 frames in total.")
        return 299, {"frames":total,"fps":_int(m[2],8,24,"a frame rate"),"rights":_rights(rights),
                     "color":m[1] or "blue","shots":[{"background":n,"end":per*(i+1)} for i,n in enumerate(names)]}


def _tracking(q, names, consent):
    if m := re.fullmatch(rf"track (?:the |my )?(body|arm|face and hand) markers (?:in|on) {CLIP} (?:with|using) (.+)",q):
        points = {}
        for pair in _pieces(m[2],12):
            point = re.fullmatch(rf"({COLOR}) (shoulder|elbow|wrist|nose|fingertip)",pair)
            if not point or point[1] in points.values() or point[2] in points:
                raise ActionError("Give each required marker one distinct color.")
            points[point[2]]=point[1]
        face = m[1]=="face and hand"
        if set(points)!=({"nose","fingertip"} if face else {"shoulder","elbow","wrist"}):
            raise ActionError("Name shoulder, elbow and wrist for the arm, or nose and fingertip for face and hand.")
        return (287 if face else 286), {"video":_one(names,"marker video"),"markers":points,"consent":_consent(consent)}
    if m := re.fullmatch(rf"(?:track|reconstruct) (?:a |the )?({COLOR}) (?:target|marker) (?:from|in|on) {CLIP} "
                         rf"at depth ({N}) (?:and |with )?(?:a )?({N})\s*(?:px|pixel) focal length",q):
        return 296, {"video":_one(names,"marker video"),"markers":{"target":m[1]},
                     "depth":_num(m[2],.01,1000,"a calibrated depth"), "focal_px":_num(m[3],1,4000,"the focal length in pixels")}


def _character(raw, names, consent, rights):
    if m := re.fullmatch(rf"(?:animate (?:a |the )?|{MAKE})(?:({COLOR}) )?(speaking|reactive) (?:avatar|character) "
                         rf"(?:from|with|to) {SOUND} at (\d+)\s*fps(?: with)?(?: (?:captions|expressions|cues))?:\s*(.+)", raw, re.I):
        if len(names)!=1 or _ext(names[0]) not in AUDIO:
            raise ActionError("Select one voice recording for the character.")
        speaking = m[2].casefold()=="speaking"
        fps = _int(m[3],8,24,"a frame rate")
        cues = []
        for row in re.split(r"\s*;\s*",m[4]):
            pair = re.fullmatch(r'(?:frames? )?(\d+)(?:-|–| to )(\d+) (?:"([^"]{1,38})"|“([^”]{1,38})”|(neutral|happy|sad))',row,re.I)
            if not pair or bool(pair[5])==speaking or len(cues)>=24:
                raise ActionError("List up to 24 frame ranges with one quoted caption or one expression per range.")
            start = _int(pair[1],cues[-1]["end"] if cues else 0,8*fps-1,"a starting frame")
            cue = {"start":start,"end":_int(pair[2],start+1,8*fps,"an end frame")}
            if speaking:
                cue["line"] = pair[3] or pair[4]
            else:
                cue["expression"] = pair[5].casefold()
            cues.append(cue)
        return (297 if speaking else 298), {"color":(m[1] or "blue").casefold(),"speech":names[0],"fps":fps,
                                         "consent":_consent(consent),"cues":cues}
    if m := re.fullmatch(rf"{MAKE}reusable (?:({COLOR}) )?(?:avatar|character) (?:rig|animation) from "
                         r"(?:my |the |these )?(?:speech|voice|audio) and (?:my |the |these )?(?:backgrounds?|plates?) "
                         r"at (\d+)\s*fps(?: with (?:a )?cuts? at frames? (.+))?",raw.casefold()):
        speech = _one([name for name in names if _ext(name) in AUDIO],"voice recording")
        plates = [name for name in names if _ext(name) in IMAGES]
        fps = _int(m[2],8,24,"a frame rate")
        cuts = _pieces(m[3],5) if m[3] else []
        if len(cuts)+1!=len(plates):
            raise ActionError("Select one background per shot and specify a cut frame between every two shots.")
        shots = []
        for i,plate in enumerate(plates):
            row = {"background":plate}
            if i<len(cuts):
                row["end"] = _int(cuts[i],shots[-1]["end"]+1 if shots else 1,8*fps-1,"an increasing cut frame")
            shots.append(row)
        return 300, {"color":m[1] or "blue","fps":fps,"speech":speech,"shots":shots,
                     "consent":_consent(consent),"rights":_rights(rights)}


def parse(raw, names, kinds, consent, rights):
    """All parameters come from this request. No decoding, dispatch or example fixtures."""
    q = raw.casefold()
    if not names:
        return _drawing(raw if "assembly drawing" in q else q) or _stills(q) or _props(q,rights) or _motion(raw)
    if kinds<=IMAGES:
        return _pictures(q,names,rights)
    if kinds<=VIDEOS:
        return _tracking(q,names,consent)
    if kinds<=AUDIO|IMAGES and kinds & AUDIO:
        return _character(raw,names,consent,rights)
    return None

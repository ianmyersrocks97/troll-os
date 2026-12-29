"""Closed, on-device natural language for selected media and Game Forge operations.

Parsing never opens an input, launches an engine or infers a permission grant.
A successful result contains only typed settings and names selected in this job.
"""
from __future__ import annotations

from pathlib import PureWindowsPath
import re

from scaffold.creative.design import ActionError

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

IMAGES={"png","jpg","jpeg","webp"}
VIDEOS={"mp4","mov","m4v","webm","mkv","avi"}
AUDIO={"wav","ogg","flac","mp3","m4a","opus"}
MESHES={"obj","stl"}
COLOR=r"(?:blue|purple|green|red|gold|orange|pink|black|white|#[0-9a-f]{6})"
NUMBER=r"(?:\d{1,7}(?:\.\d{1,5})?|\.\d{1,5})"
SECONDS=r"(?:\s*(?:seconds?|secs?|s)\b)?"
SIZE=r"(\d{1,5})\s*(?:x|×|by)\s*(\d{1,5})(?:\s*(?:px|pixels?))?"
MAKE=r"(?:make|create|generate|draw|design|build|render|give me|produce|export)(?: me)? (?:an? |the )?"
PHOTO=r"(?:(?:this |my |the |that |selected |attached )*(?:photo|image|picture|source|it|file))"
CLIP=r"(?:(?:this |my |the |that |selected |attached )*(?:video|recording|footage|clip|source|it|file))"
SOUND=r"(?:(?:this |my |the |that |selected |attached )*(?:audio(?: clip| file)?|recording|voice note|track|clip|sound|source|it|file))"
MODEL=r"(?:(?:this |my |the |that |selected |attached )*(?:mesh|3d model|model|source|it|file|obj|stl))"
MULTI=r"(?:(?:these |my |the |all |two |2 |both |selected |attached |local )*(?:files?|images?|photos?|pictures?|clips?|videos?|tracks?|recordings?|models?|meshes|sources?|them|audio)(?:(?:, | and |, and | then )source)*)"
ALWAYS_OTHER=re.compile(r"\b(?:tripo(?:sr)?|sdxl|stable diffusion|juggernaut|ltx(?:[\s.-]?video)?|voice[\s-]?box|kokoro|"
                        r"sculta|ace[\s-]?step|gemma|tesseract|vision|ocr|blender|comfyui|flux|whisper|piper|"
                        r"ollama|mistral|llama|qwen|flux2|wan2gp|imagegen|photorealistic|diffusion|sora|dall[\s-]?e)\b",re.I)
EXCLUDED=re.compile(r"\b(?:report|presentation|invoice|spreadsheet|formula|slides?|email|calendar|document|"
                    r"workbook|letter|website|pdf|docx?|xlsx?|pptx?|cv|résumé|tesseract|screen reader|copyrighted|"
                    r"patent|medical|public figure|impersonate|clone|deepfake|nude|nudity|nsfw|explicit)\b",re.I)
DENY=re.compile(r"\b(?:do not|don['’]t|never|cancel|stop|undo|disallow|withdraw|revoke|no (?:consent|permission)|"
                r"without (?:my |any )?(?:consent|permission)|decline|refuse|opt out)\b",re.I)
SIDE_EFFECT=re.compile(r"\b(?:post online|upload|send|publish|delete|overwrite|share online|install|"
                       r"execute|run a command|go live|start streaming|remote server|internet|connect to)\b|://",re.I)
LEAD=re.compile(r"^(?:(?:hey )?(?:trollie|troll os|tee|genie|hexgenie|hive(?![- ]*\d))\b[\s,:.!-]*)?"
                r"(?:(?:can|could|would) you |i(?:'d| would) like (?:you to )?|i want (?:you to )?)?(?:please )?",re.I)


def _int(token,lo,hi,about):
    if not isinstance(token,(str,int)) or len(str(token))>10 or not str(token).isdigit() or not lo<=int(token)<=hi:
        raise ActionError(f"Choose {about} from {lo} to {hi}.")
    return int(token)


def _num(token,lo,hi,about):
    if not re.fullmatch(r"[+-]?"+NUMBER,str(token)) or not lo<=float(token)<=hi:
        raise ActionError(f"Choose {about} from {lo} to {hi}.")
    return float(token)


def _size(a,b):
    return [_int(s,16,4096,"an image dimension") for s in (a,b)]


def _one(names,kind):
    if len(names)!=1:
        raise ActionError(f"Select one {kind} for that operation.")
    return names[0]


def _pair(names,kind):
    if len(names)!=2:
        raise ActionError(f"Select two {kind} in the intended order.")
    return names


def _range(a,b):
    start=_num(a,0,3600,"the start time in seconds")
    end=_num(b,0,3600,"the end time in seconds")
    if end<=start:
        raise ActionError("Use an end time later than the start.")
    return {"start":start,"end":end}


def _format(raw):
    return "jpeg" if raw=="jpg" else raw


def _consent(ok):
    if not ok:
        raise ActionError("Confirm permission to process the recording locally by saying “with my consent” in this request.")
    return True


def _rights(value):
    if not value:
        raise ActionError("Confirm the selected assets are yours, licensed to you or public domain.")
    return value


# Keep permission detection and title parsing on exactly the same vocabulary.
# Even an unquoted title can contain a sentence that looks like a grant.
_TITLE_CLAUSE = r"(?:called|named|titled|with\s+(?:the\s+)?title|saying|that\s+says|reading)"
_CONTENT_START = re.compile(rf":|\b{_TITLE_CLAUSE}\b",re.I)


def _prefix(request):
    """Only a separate, explicit clause can supply a consent or rights setting."""
    grants=[
        (r"i consent(?: to (?:local processing|processing (?:this|these) recordings? locally))?|with my consent","consent"),
        (r"i own (?:this|these|the|both) (?:files?|clips?|tracks?|images?|photos?|recordings?|assets?|game|project)|these files are mine","owned"),
        (r"i have a license for (?:this|these) (?:files?|recordings?|assets?|game)","licensed"),
        (r"(?:this file is|these files are) public[- ]domain","public-domain"),
    ]
    granted=False
    rights=None
    for pattern,value in grants:
        before=re.match(rf"^(?:{pattern})\s*[,;:.!-]\s*",request,re.I)
        after=re.search(rf"(?:\s*[,;:.!]\s*|\s+(?=with my consent))(?:{pattern})\s*[.!]?$",request,re.I)
        if after and _CONTENT_START.search(request):
            # A caption or title is content. It cannot authorize its own processing.
            after=None
        if before or after:
            request=(request[before.end():] if before else request[:after.start()]).strip()
            if value=="consent":
                granted=True
            else:
                if rights:
                    raise ActionError("Use one rights statement for the selected assets.")
                rights=value
    return request,granted,rights


def _selection(request,names):
    """Resolve an explicit file order without searching the workspace."""
    selected={}
    for name in names:
        if (not isinstance(name,str) or not re.fullmatch(r"[\w\- ()@+,.'\[\]]{1,114}",name)
                or name.startswith(("."," ")) or name.endswith(("."," ")) or PureWindowsPath(name).is_reserved()
                or name.casefold() in selected):
            raise ActionError("Use distinct, selected file names without paths.")
        selected[name.casefold()]=name
    if not selected:
        return request,[]
    mention=re.compile(r'(?<![\w./\\])["“]?('+"|".join(map(re.escape,sorted(names,key=len,reverse=True)))+r')["”]?(?![\w])',re.I)
    order=[]
    def use(match):
        original=selected.get(match[1].casefold())
        if original is None or original in order:
            raise ActionError("Refer to each selected file once.")
        order.append(original)
        return "source"
    request=mention.sub(use,request)
    if (re.search(r"(?<!\w)[\w.-]+\.(?:png|jpg|jpeg|webp|wav|ogg|mp3|m4a|opus|flac|mp4|mov|avi|mkv|m4v|webm|stl|obj|json)\b",request,re.I)
            or re.search(r"(?:[a-z]:[\\/]|(?:^|\s)\.\.[\\/])",request,re.I)):
        raise ActionError("Use only files selected for this request, without folder names.")
    if order and len(order)!=len(names):
        raise ActionError("Name every selected file once, or remove the files you do not want to use.")
    return request,order or list(names)


def _strip_title(raw):
    """Accept a quoted title, or the remainder of an explicit title clause."""
    m=re.search(r'\s+'+_TITLE_CLAUSE+r'\b\s*:?\s*(?:"([^"]{1,80})"|“([^”]{1,80})”|(.{1,80})$)',raw,re.I)
    if not m:
        return raw,None
    title=next(v for v in m.groups() if v is not None).strip()
    suffix=raw[m.end():]
    if m[3]:
        # A clear trailing setting may follow an unquoted title. Quoted titles stay literal.
        setting=_TITLE_SETTING.search(title)
        if setting:
            suffix=title[setting.start():]+suffix
            title=title[:setting.start()].strip()
    return " ".join((raw[:m.start()]+" "+suffix).split()),title


_UNITS = dict(zip("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(),range(20)))
_TENS = dict(zip("twenty thirty forty fifty sixty seventy eighty ninety".split(),range(20,100,10)))
_WORD = "(?:"+"|".join((*_UNITS,*_TENS,"hundred","thousand","point"))+")"
_COUNT = rf"(?:\d+|{_WORD}(?:[ -](?:and[ -])?{_WORD}){{0,9}})"
_TITLE_SETTING = re.compile(rf" (?:with {_COUNT} levels?|on (?:a )?{_COUNT}\s*(?:x|×|by)\s*{_COUNT} (?:grid|tiles)|"
                            rf"for {_COUNT} seconds?|at {_COUNT}\s*(?:x|×|by)\s*{_COUNT}|(?:with |using )?seed {_COUNT})\b",re.I)
_SPOKEN = re.compile(rf"\b(?:(?:minus|negative)[ -])?{_WORD}(?:[ -](?:and[ -])?{_WORD}){{0,12}}\b",re.I)
_QUANTITY = re.compile(r"^[ -](?:by|pixels?|px|degrees?|seconds?|secs?|frames?|fps|percent|petals?|mm|cm|metres?|meters?|"
                       r"levels?|sides?|triangles?|bpm|wpm|beats per minute|words per minute|ms|db|decibels?|khz|kilohertz|"
                       r"hz|hertz|particles?|sprites?|rows?|variations|variants|versions|times|loops?|grid|repeats?)\b",re.I)
_AFTER_NUMBER = re.compile(r"\b(?:by|at|from|to|for|seed|wind|strength|threshold|point|roughness|metallic|through) $",re.I)


def _cardinal(words):
    """Read ordinary cardinal numbers, leaving ambiguous lists and malformed scales alone."""
    if not words:
        raise ValueError
    for unit,scale in (("thousand",1000),("hundred",100)):
        if unit in words:
            split=words.index(unit)
            high=words[:split]
            low=words[split+1:]
            if len(high)!=1 or not 0<_UNITS.get(high[0],0)<10 or unit in low:
                raise ValueError
            if not low:
                return _UNITS[high[0]]*scale
            rest=_cardinal(low[1:] if low[0]=="and" else low)
            if not 0<rest<scale:
                raise ValueError
            return _UNITS[high[0]]*scale+rest
    if len(words)==1 and words[0] in _UNITS:
        return _UNITS[words[0]]
    if words[0] in _TENS:
        if len(words)==1:
            return _TENS[words[0]]
        if len(words)==2 and 0<_UNITS.get(words[1],0)<10:
            return _TENS[words[0]]+_UNITS[words[1]]
    raise ValueError


def _spoken_quantity(raw: str) -> str:
    """Only convert complete numbers. Words like 'point by point' are ordinary prose."""
    words = raw.lower().replace("-", " ").split()
    sign = ""
    if words[0] in ("minus", "negative"):
        sign = "-"
        words = words[1:]
    try:
        if "point" not in words:
            return sign + str(_cardinal(words))
        index = words.index("point")
        digits = words[index+1:]
        if not 1 <= len(digits) <= 5 or any(_UNITS.get(word, 10) > 9 for word in digits):
            return raw
        start = _cardinal(words[:index]) if index else 0
        return sign + str(start) + "." + "".join(str(_UNITS[word]) for word in digits)
    except ValueError:
        return raw


def spoken_integer(raw: str) -> int:
    """Read a single whole number. Do not pick out the last word of a malformed quantity."""
    if not _SPOKEN.fullmatch(raw):
        raise ValueError("Expected a single number.")
    return _cardinal(raw.lower().replace("-", " ").split())


_CREATOR_UNIT = re.compile(
    r"^[ -]+(?:petal|sec(?:ond)?s?\b|frames?\b|steps?\b|bpm\b|beats per minute\b|tooth|teeth|holes?\b|"
    r"by\b|mm\b|millimet|centimet|cm\b|inches\b)"
)


def creator_settings(raw: str) -> str:
    """Read creator controls after literal document and narration text has been handled."""
    def replace(match):
        if not (_CREATOR_UNIT.match(match.string[match.end():])
                or re.search(r"\btempo (?:to |of )?$", match.string[:match.start()])):
            return match[0]
        return _spoken_quantity(match[0])

    # Do not turn "a hundred steps" in a scene description into an engine control.
    raw = re.sub(rf"\ba (?=(?:hundred|thousand)\b(?:[ -](?:and|{_WORD})){{0,5}} "
                 r"(?:by|bpm|beats per minute|petals?|mm|cm|inches|millimet\w*|centimet\w*)\b)", "one ", raw)
    raw = re.sub(r"\btempo (to |of )?a (hundred|thousand)\b", r"tempo \1one \2", raw)
    raw = re.sub(r"\b(two|three)[ -](?:d|dimensional)\b", lambda m: str(_UNITS[m[1]]) + "d", raw)
    return _SPOKEN.sub(replace, raw)


def _spoken(raw):
    """Normalize quantities only after resolving filenames. Leave titles, scripts and captions intact."""
    head,separator,tail=raw.partition(":")
    body,title=_strip_title(head)
    if title and '"' in title:
        return raw
    def quantity(match):
        if not (_QUANTITY.match(match.string[match.end():]) or _AFTER_NUMBER.search(match.string[:match.start()])):
            return match[0]
        return _spoken_quantity(match[0])
    # A series title, category or quoted question can contain a quantity too.
    # Normalize only the unquoted parts of the request.
    sections=re.split(r'("[^"]*"|“[^”]*”)',body)
    for i in range(0,len(sections),2):
        segment=re.sub(r"\b(two|three)[ -]d\b",lambda m: str(_UNITS[m[1].lower()])+"d",sections[i],flags=re.I)
        segment=_SPOKEN.sub(quantity,segment)
        for phrase,symbol in (("kilohertz","kHz"),("hertz","Hz"),("decibels?","dB"),("beats per minute","bpm"),("times","x")):
            segment=re.sub(rf"(?<=\d) {phrase}\b"," "+symbol,segment,flags=re.I)
        sections[i]=segment
    body="".join(sections)
    if title:
        body+=' called "'+title+'"'
    return body+separator+tail



def _raw_titles(raw):
    body,title=_strip_title(raw)
    if title:
        return body,title
    m=re.search(r'\s*:\s*(.{1,80})$',raw)
    if m:
        return raw[:m.start()].strip(),m[1].strip(' "“”')
    return raw,None


def _seed(request):
    m=re.search(r"(?:,? (?:using |with )?seed(?: of| number)?\s*(\d+))$",request)
    if not m:
        return request,None
    return request[:m.start()].strip(),_int(m[1],0,2**31-12,"a seed")


def _image_transform(q,names):
    """Match crop, rotation, then output dimensions in the same order as HIVE-242."""
    if not re.match(r"^(?:crop|rotate|resize|scale|shrink)\b",q):
        return None
    if re.search(r"\b(?:video|audio|chart|text|table|slide|document|mesh|model)\b",q):
        return None
    data={"image":_one(names,"image")}
    last=-1
    pieces=re.split(r"\s*(?:,? and then |,? then |,? and |,\s+(?=resize|rotate|crop|scale|shrink))\s*",q)
    for piece in pieces:
        if m:=re.fullmatch(rf"crop(?: {PHOTO})? (?:to )?{SIZE} (?:at|starting (?:at|from)|from) \(?(\d+)\s*[, ]\s*(\d+)\)?",piece):
            width,height=(_int(v,1,12000,"a crop dimension") for v in m.group(1,2))
            x,y=(_int(v,0,12000,"a crop origin") for v in m.group(3,4))
            data["crop"]=[x,y,x+width,y+height]
            index=0
        elif m:=re.fullmatch(rf"crop(?: {PHOTO})? from \(?(\d+)\s*,\s*(\d+)\)? to \(?(\d+)\s*,\s*(\d+)\)?",piece):
            x,y,r,b=(_int(v,0,12000,"a crop coordinate") for v in m.groups())
            if x>=r or y>=b:
                raise ActionError("Choose a crop with positive width and height.")
            data["crop"]=[x,y,r,b]
            index=0
        elif m:=re.fullmatch(rf"rotate(?: {PHOTO})?(?: by)? (90|180|270)(?:°| degrees?)?(?: (clockwise|counter[- ]?clockwise|anticlockwise|left|right))?",piece):
            data["rotate"]=int(m[1])*(-1 if m[2] in ("clockwise","right") else 1)
            index=1
        elif m:=re.fullmatch(rf"rotate(?: {PHOTO})? (left|right|clockwise|counter[- ]?clockwise)",piece):
            data["rotate"]=-90 if m[1] in ("right","clockwise") else 90
            index=1
        elif m:=re.fullmatch(rf"(?:resize|scale|shrink)(?: {PHOTO})?(?: down)?(?: to| at)? {SIZE}",piece):
            data["size"]=_size(*m.groups())
            index=2
        elif m:=re.fullmatch(rf"(?:resize|scale|shrink)(?: {PHOTO})?(?: down)?(?: to| at)? (\d+)(?:\s*(?:px|pixels?))?(?: on (?:the |its )?long(?:est)? (?:edge|side))?",piece):
            data["long_edge"]=_int(m[1],16,4096,"a long edge in pixels")
            index=2
        else:
            raise ActionError("Specify a crop size and origin, a quarter-turn rotation, or the final image dimensions. Use a separate request for format conversion.")
        if index<=last:
            raise ActionError("Use each image step once, in crop, rotate and resize order.")
        last=index
    return 242,data


def _adjust(q,video=False):
    fields={}
    for piece in re.split(r"(?:,? and |, )",q):
        m=re.fullmatch(rf"(brighten|darken|increase|decrease|raise|reduce|boost|lower|set)(?: (?:the )?(brightness|contrast|saturation|color))?(?: (?:of )?{CLIP if video else PHOTO})?(?: by| to)? ([+-]?{NUMBER})(%| percent)?",piece)
        if not m:
            return None
        action,control,amount,percent=m.groups()
        if action in ("brighten","darken"):
            control="brightness"
        if not control:
            return None
        if control=="color":
            control="saturation"
        key="color" if control=="saturation" and not video else control
        if key in fields:
            raise ActionError("Choose one adjustment per setting.")
        value=float(amount)
        if action=="set":
            if percent:
                value/=100
        else:
            if not percent or value<0:
                raise ActionError("Give the change as a positive percentage and specify whether to increase or decrease it.")
            base=0 if video and control=="brightness" else 1
            value=base+(-1 if action in ("darken","decrease","reduce","lower") else 1)*value/100
        lo,hi=((-0.4,0.4) if key=="brightness" else (0.2,2) if key=="contrast" else (0,2)) if video else (0,4)
        if not lo<=value<=hi:
            raise ActionError(f"Choose {control} in the supported range of {lo} to {hi}.")
        fields[key]=round(value,6)
    return fields or None


def _images(raw,names,rights):
    q=raw.casefold()
    if result:=_image_transform(q,names):
        return result
    if len(names)>12:
        raise ActionError("Choose no more than twelve images per local batch.")
    if m:=re.fullmatch(rf"(?:convert|export|save|change|turn)(?: {MULTI}| {PHOTO})? (?:as|to|into) (?:an? )?(png|jpe?g|webp)(?: files?)?",q):
        return 243,{"images":names,"format":_format(m[1])}
    if re.fullmatch(rf"(?:{MAKE}(?:photo )?contact sheet(?: (?:of|from|for) {MULTI})?|(?:catalog(?:ue)?|organize) {MULTI})",q):
        return 241,{"images":names}
    if re.fullmatch(rf"(?:stitch|join|merge)(?: {MULTI})?(?: together)? (?:as|into|to make) a? ?(?:horizontal )?panorama",q):
        a,b=_pair(names,"overlapping photos from left to right")
        return 255,{"image":a,"right":b}
    if m:=re.fullmatch(rf"(?:format|style|fit|prepare)(?: these| my| the)? product (?:photos|images)(?: to| at| for)? {SIZE}"
                       rf"(?: with (?:an? )?(\d+)\s*(?:px|pixel)s? margin)?(?: on ({COLOR}))?",q):
        canvas=_size(m[1],m[2])
        limit=min(canvas)//3
        return 257,{"images":names,"size":canvas,"margin":_int(m[3] or min(8,limit),0,limit,"a margin"),"background":m[4] or "white"}
    if re.fullmatch(rf"(?:repair|restore|remove scratches from) {PHOTO} (?:using|with) (?:the |a |my |second )?(?:mask|source)(?: as (?:a |the )?mask)?",q):
        im,mask=_pair(names,"images, original then repair mask")
        return 248,{"image":im,"mask":mask}
    if m:=re.fullmatch(rf"(?:fill (?:the )?(?:masked area|mask)|inpaint(?: {PHOTO})?)(?: using (?:the )?(?:source|mask))? with ({COLOR}) (dots|spots|stripes|speckles)",q):
        im,mask=_pair(names,"images, original then fill mask")
        if m[1].startswith("#"):
            raise ActionError("Choose a named ink color for mask filling.")
        return 254,{"image":im,"mask":mask,"prompt":m[1]+" "+m[2]}
    if m:=re.fullmatch(rf"(?:remove|cut out) (?:the )?(?:({COLOR}) )?background(?: (?:of|from) {PHOTO})?(?: (?:with |at )?threshold (\d+))?",q):
        shade=m[1] or "white"
        return 247,{"image":_one(names,"image"),"background":"#ffffff" if shade=="white" else shade,
                    "threshold":_int(m[2] or 24,1,390,"a background threshold")}
    if m:=re.fullmatch(rf"(?:upscale|enlarge|double the size of)(?: {PHOTO})?(?: (?:by |to )?(\d+)\s*[x×])?",q):
        if m[1] and m[1]!="2":
            raise ActionError("This image enlargement tool supports 2× only.")
        return 249,{"image":_one(names,"image"),"scale":2}
    if m:=re.fullmatch(rf"(?:correct|fix) (?:the )?(?:radial |lens )?distortion(?: (?:in|on) {PHOTO})?(?: by| with| at)? ([+-]?{NUMBER})",q):
        value=_num(m[1],-.6,.6,"a nonzero radial correction")
        if not value:
            raise ActionError("Supply a nonzero lens correction.")
        return 246,{"image":_one(names,"photo"),"radial":value}
    if fields:=_adjust(q):
        return 244,{"image":_one(names,"image"),**fields}
    if m:=re.fullmatch(rf"(?:recolor|recolour|tint) {PHOTO} (?:in|with|to) ({COLOR}(?:(?:, |,? and | ){COLOR}){{1,7}})",q):
        shades=re.findall(COLOR,m[1])
        if len(set(shades))!=len(shades):
            raise ActionError("Use distinct colors for each palette variation.")
        return 258,{"image":_one(names,"image"),"palette":shades}
    if re.fullmatch(rf"(?:write|make|generate|create)(?: basic| simple| descriptive)? alt text(?: for {PHOTO})?",q):
        return 256,{"image":_one(names,"image")}
    body,title=_raw_titles(raw)
    if m:=re.fullmatch(rf"{MAKE}(?:({COLOR}) )?(poster|brand kit)(?: (?:from|with|using) {PHOTO})?(?: (?:at |sized )?{SIZE})?",body.casefold()):
        if not title or len(title)>72:
            raise ActionError("Provide a short poster title after a colon or in quotes after “called”.")
        data={"title":title,"image":_one(names,"photo"),"color":m[1] or "blue",
              "size":_size(m[3],m[4]) if m[3] else [720,960]}
        if m[2]=="brand kit":
            data.update(rights=_rights(rights),icons=["leaf"])
            return 259,data
        return 252,data
    if m:=re.fullmatch(rf"(?:extrude|make a 3d extrusion of) (?:this |my |the )?(?:silhouette|image|shape|source)"
                       rf"(?: to| at)? ({NUMBER})\s*mm wide(?: and|,)? ({NUMBER})\s*mm (?:deep|thick)",q):
        return 274,{"image":_one(names,"silhouette"),"width":_num(m[1],1,1000,"the width in mm"),"depth":_num(m[2],.1,100,"the depth in mm")}
    if re.match(r"^(?:convert|upscale|enlarge|remove (?:the )?(?:white )?background)\b",q):
        raise ActionError("Choose a single image operation with supported settings. Conversion supports PNG, JPEG or WebP.")
    return None


def _models(q,names):
    if m:=re.fullmatch(rf"(?:convert|export|save)(?: {MODEL})? (?:as|to|into) (?:an? )?(stl|obj)(?: file)?",q):
        return 261,{"mesh":_one(names,"OBJ or binary STL mesh"),"format":m[1]}
    if re.fullmatch(rf"(?:repair|fix|close holes in)(?: {MODEL})?(?: for (?:3d )?printing)?",q):
        return 271,{"mesh":_one(names,"mesh")}
    if m:=re.fullmatch(rf"(?:unwrap|uv unwrap|create uv coordinates for)(?: {MODEL})?(?: (?:at|with) (\d+)(?:\s*px| pixels?)?)?",q):
        return 266,{"mesh":_one(names,"mesh"),"resolution":_int(m[1] or 512,128,2048,"an atlas resolution")}
    if m:=re.fullmatch(rf"bake (?:a |the )?(?:({COLOR}) )?(?:normal map|material textures)(?: (?:for|from|on) {MODEL})?",q):
        return 267,{"mesh":_one(names,"mesh"),"color":m[1] or "blue"}
    if m:=re.fullmatch(rf"(?:slice|preview print layers for) {MODEL} (?:at|with) ({NUMBER})\s*mm layers? on (?:an? )?"
                       rf"({NUMBER})\s*[x×]\s*({NUMBER})\s*[x×]\s*({NUMBER})\s*mm (?:print )?bed",q):
        return 272,{"mesh":_one(names,"mesh"),"layer":_num(m[1],.025,10,"a layer height in mm"),
                    "bed":[_num(v,1,2000,"a bed dimension in mm") for v in m.group(2,3,4)]}
    if m:=re.fullmatch(rf"rig {MODEL} with (?:a )?joint at (\d+)% (?:and|with) (?:a )?([+-]?{NUMBER}) degree bend",q):
        return 282,{"mesh":_one(names,"mesh"),"joint":_int(m[1],20,80,"a joint percentage")/100,
                    "angle":_num(m[2],-75,75,"a bend in degrees")}
    if m:=re.fullmatch(rf"(?:optimize|simplify|make lods for)(?: {MULTI}| {MODEL})? (?:at|to|with) (\d+(?:(?:, | and )\d+)*) triangles?",q):
        budgets=[_int(k,12,10000,"a triangle target") for k in re.findall(r"\d+",m[1])]
        if len(names)>4 or len(budgets)>4 or sorted(set(budgets),reverse=True)!=budgets:
            raise ActionError("Choose up to four meshes and up to four strictly decreasing triangle targets.")
        return 278,{"meshes":names,"budgets":budgets}
    if re.match(r"^(?:slice|convert|rotate|resize|upscale)\b",q):
        raise ActionError("Choose OBJ or STL conversion, mesh repair, or a slice preview with a layer height and bed dimensions.")
    return None


def _audio(raw,names,consent,rights):
    q=raw.casefold()
    if m:=re.fullmatch(rf"(?:convert|export|save|encode|resample|turn)(?: {SOUND}| (?:a )?(?:wav|mp3|flac|ogg)(?: file)?)? (?:as|to|into) "
                       rf"(?:an? )?(wav|flac|ogg)(?: file)?(?: at ({NUMBER})\s*(k?hz))?",q):
        options={"audio":_one(names,"audio recording"),"format":m[1]}
        if m[2]:
            hz=float(m[2])*(1000 if m[3]=="khz" else 1)
            if not hz.is_integer():
                raise ActionError("Use a whole-number sample rate in hertz.")
            options["rate"]=_int(int(hz),8000,96000,"a sample rate in hertz")
        return 323,options
    if re.fullmatch(rf"(?:{MAKE}(?:local )?playlist(?: (?:of|from|for) {MULTI})?|organize (?:my |these |the )?(?:audio files|music|tracks))",q):
        return 321,{"tracks":names}
    if m:=re.fullmatch(rf"(?:trim|cut|clip)(?: and normalize)?(?: {SOUND})? (?:from |to )?({NUMBER}){SECONDS} (?:to|through|until|-) ({NUMBER}){SECONDS}"
                       rf"(?: (?:and )?(?:normalize |peak )?(?:to|at) (-{NUMBER})\s*db)?",q):
        return 324,{"audio":_one(names,"audio recording"),**_range(m[1],m[2]),"peak_db":_num(m[3] or -3,-36,-.1,"a peak in dB")}
    if re.fullmatch(rf"(?:remove (?:background )?noise from|denoise|clean up) {SOUND} (?:with|using) (?:the |a |my |second )?(?:noise (?:sample|profile|reference)|source(?: as (?:a |the )?noise sample)?)",q):
        sound,noise=_pair(names,"audio files, original then noise sample")
        return 325,{"audio":sound,"noise":noise}
    if m:=re.fullmatch(rf"(?:add|apply) (?:an? )?(\d+)\s*(?:ms|millisecond) echo(?: to {SOUND})?",q):
        return 326,{"audio":_one(names,"audio recording"),"echo_ms":_int(m[1],1,1000,"an echo delay in milliseconds"),"ratio":1}
    if m:=re.fullmatch(rf"(?:boost|raise|increase|reduce|cut) (?:the )?(bass|treble)(?: (?:on|of|in) {SOUND})? by ({NUMBER})\s*db",q):
        gain=(-1 if q.startswith(("reduce","cut")) else 1)*float(m[2])
        return 326,{"audio":_one(names,"audio recording"),m[1]+"_db":_num(gain,-24,18,"a gain in dB"),"ratio":1}
    if m:=re.fullmatch(rf"mix(?: {MULTI})?(?: together)?(?: (?:at|to) (-{NUMBER})\s*db)?",q):
        if not 2<=len(names)<=12:
            raise ActionError("Select two to twelve local audio tracks to mix.")
        return 327,{"tracks":[{"audio":n} for n in names],"peak_db":_num(m[1] or -2,-24,-.1,"a mix peak in dB")}
    if re.fullmatch(rf"(?:separate|isolate|extract) (?:the )?(?:center (?:channel|vocals)|vocal stems)(?: from {SOUND})?",q):
        return 330,{"audio":_one(names,"stereo track"),"rights":_rights(rights)}
    if re.fullmatch(rf"(?:find|detect|measure|analyze|estimate) (?:the )?(?:tempo|bpm|beat|key)(?: and (?:the )?(?:key|tempo|bpm))?(?: (?:of|in|for) {SOUND})?",q):
        return 331,{"audio":_one(names,"audio recording")}
    if re.fullmatch(rf"(?:transcribe|dictate) (?:a |this |my |the )?desktop command(?: (?:in|from) {SOUND})?",q):
        return 332,{"audio":_one(names,"recording"),"consent":_consent(consent),"desktop_commands":True}
    if re.fullmatch(rf"(?:transcribe|dictate)(?: {SOUND})?(?: locally| offline| to text)?",q):
        return 332,{"audio":_one(names,"recording"),"consent":_consent(consent)}
    if m:=re.fullmatch(rf"(?:split|identify|label) (?:the )?speaker turns(?: in {SOUND})? (?:for|as) ([\w-]{{1,32}}) and ([\w-]{{1,32}})",raw,re.I):
        if m[1].casefold()==m[2].casefold():
            raise ActionError("Give the left and right channels distinct speaker labels.")
        return 333,{"audio":_one(names,"stereo track"),"consent":_consent(consent),"speakers":[m[1],m[2]]}
    if re.fullmatch(r"(?:clean up|edit|trim|normalize) (?:this |my |the )?podcast(?: recording| audio)?",q):
        return 336,{"audio":_one(names,"podcast recording"),"consent":_consent(consent)}
    if re.fullmatch(rf"(?:lip[- ]?sync|animate) (?:an? |the |my )?(?:talking )?avatar (?:to|from|with) {SOUND}",q):
        return 288,{"speech":_one(names,"recording"),"consent":_consent(consent),"fps":12}
    commands = re.fullmatch(rf"caption (?:these |the |my )?desktop commands?(?: (?:in|from) (?:{SOUND}|{MULTI}))?",q)
    if commands or re.fullmatch(rf"(?:caption|transcribe and caption|add captions? to|generate (?:timed )?(?:captions|subtitles) for)(?: {SOUND}| {MULTI})",q):
        if len(names)>8 or any(not n.casefold().endswith(".wav") for n in names):
            raise ActionError("Select up to eight short WAV recordings in order.")
        return 354,{"chunks":names,"consent":_consent(consent),**({"desktop_commands":True} if commands else {})}
    if re.match(r"^(?:trim|cut|convert|normalize|upscale|resize|transcribe|mix|denoise)\b",q):
        raise ActionError("Choose one supported audio job. For a trim give start and end times in seconds. For conversion choose WAV, FLAC or Ogg.")
    return None


WINDOW=rf"(?:from |between |to )?({NUMBER}){SECONDS} (?:to|through|until|and|-) ({NUMBER}){SECONDS}"
FPS=r"(\d{1,3})\s*(?:fps|frames per second)"
STILL=r"(?:frame|still|thumbnail|snapshot|screenshot)s?"
GAP=r"(?:,\s*(?:and )?| and | then )"


def _caption(raw,names,consent):
    m=re.fullmatch(rf"(?:align|sync|time|add|make|create)(?: the | these | my | )(?:subtitles|captions|transcript)"
                   rf"(?: (?:for|to|with|on) (?:{SOUND}|{CLIP}))?\s*:\s*(.+)",raw,re.I)
    if not m:
        return None
    lines=[s.strip() for s in m[1].split("|")]
    if not 1<=len(lines)<=120 or any(not 1<=len(s)<=180 for s in lines):
        raise ActionError("Separate up to 120 spoken lines with | and use 1 to 180 characters per line.")
    return 314,{"recording":_one(names,"recording"),"lines":lines,"consent":_consent(consent)}


def _video(raw,names,consent):
    q=raw.casefold()
    def clip(**settings):
        return {"video":_one(names,"video"),**settings}
    if re.fullmatch(rf"(?:preview|inspect|check playback of|test playback of)(?: {CLIP})?",q):
        return 301,clip()
    if m:=re.fullmatch(rf"(?:convert|export|save|encode|transcode|turn)(?: {CLIP})? (?:as|to|into) (?:an? )?(mp4|webm|mkv)"
                       r"(?: file)?(?: (?:using|with|in) (h\.?264|vp9|ffv1))?",q):
        codec={"mp4":"h264","webm":"vp9","mkv":"ffv1"}[m[1]]
        if m[2] and m[2].replace(".","")!=codec:
            raise ActionError("Choose MP4 with H.264, WebM with VP9 or MKV with FFV1.")
        return 302,clip(container=m[1],codec=codec)
    if m:=re.fullmatch(rf"(?:trim|cut|clip|extract)(?: {CLIP})? {WINDOW}",q):
        return 303,{"clips":[clip(**_range(m[1],m[2]))]}
    if re.fullmatch(rf"(?:join|merge|combine|concatenate|stitch)(?: {MULTI})?(?: together| in order| end to end)?",q):
        if not 2<=len(names)<=8:
            raise ActionError("Choose two to eight clips in the order they should play.")
        return 303,{"clips":[{"video":n} for n in names]}
    if m:=re.fullmatch(rf"(?:extract|save|export|capture|take|grab|make)(?: the | a | ){STILL}(?: from {CLIP})? at "
                       rf"({NUMBER}{SECONDS}(?:{GAP}{NUMBER}{SECONDS})*)",q):
        times=[_num(t,0,180,"a frame time in seconds") for t in re.findall(NUMBER,m[1])]
        if len(times)>12 or len(set(times))!=len(times):
            raise ActionError("Use up to twelve distinct timestamps in seconds.")
        return 304,clip(times=times)
    if m:=re.fullmatch(rf"(?:(?:convert|export|save|turn|make)(?: {CLIP})? (?:as|to|into) (?:an? )?(?:animated )?gif|"
                       rf"{MAKE}(?:animated |looping )?gif(?: (?:of|from|using) {CLIP})?)"
                       rf"(?: {WINDOW})?(?: at {FPS})?(?: (?:at |and |with )?(\d+)\s*(?:px|pixels?)(?: wide)?)?"
                       rf"(?: (?:looping |with )?(\d+) (?:loops|repeats))?",q):
        window=_range(m[1],m[2]) if m[1] else {}
        if window and window["end"]-window["start"]>20:
            raise ActionError("GIFs can use up to twenty seconds of video.")
        return 305,clip(**window,fps=_int(m[3] or 8,2,25,"a GIF frame rate"),
                        width=_int(m[4] or 320,16,720,"a GIF width in pixels"),loop=_int(m[5] or 0,0,250,"a GIF repeat count"))
    if m:=re.fullmatch(rf"(?:retime|set (?:the )?speed of|play|speed up|slow down|slow)(?: {CLIP})? (?:at |to )?({NUMBER})\s*[x×](?: speed)?(?: at {FPS})?",q):
        speed=_num(m[1],.5,2,"a playback speed multiplier")
        if (q.startswith("speed up") and speed<=1) or (q.startswith("slow") and speed>=1):
            raise ActionError("Choose a multiplier above 1× to speed up or below 1× to slow down.")
        return 306,clip(speed=speed,**({"fps":_int(m[2],1,60,"a frame rate")} if m[2] else {}))
    if m:=re.fullmatch(rf"(?:change|set)(?: {CLIP})?(?: frame rate| fps) to {FPS}",q):
        return 306,clip(speed=1,fps=_int(m[1],1,60,"a frame rate"))
    if m:=re.fullmatch(rf"(?:{MAKE}picture[- ]in[- ]picture(?: (?:with|from) {MULTI})?|overlay (?:the second clip|source) (?:on|over) (?:the first clip|source))"
                       rf"(?: (?:from|starting at) ({NUMBER}){SECONDS})?(?: at (\d+)% (?:width|scale))?",q):
        base,inset=_pair(names,"videos, base first and inset second")
        if q.startswith("overlay source"):
            base,inset=inset,base
        return 307,{"video":base,"overlay":inset,"start":_num(m[1] or 0,0,180,"an inset start time"),
                    "scale":_int(m[2] or 35,10,75,"an inset width percentage")/100}
    if fields:=_adjust(q,video=True):
        return 308,clip(**fields)
    if re.fullmatch(rf"(?:stabili[sz]e|steady|remove (?:camera )?shake from|smooth (?:the )?camera motion in)(?: {CLIP})?",q):
        return 309,clip()
    if m:=re.fullmatch(rf"(?:denoise|clean up|reduce noise in|remove noise from)(?: {CLIP})?(?: (?:with |at )?(?:a )?strength(?: of)? ({NUMBER}))?",q):
        return 310,clip(strength=_num(m[1] or 8,.1,20,"the denoise strength"))
    if m:=re.fullmatch(rf"(?:upscale|enlarge|double the size of)(?: {CLIP})?(?: (?:by |to )?(\d+)\s*[x×])?",q):
        scale=_int(m[1] or 2,2,4,"a video scale multiplier")
        if q.startswith("double") and scale!=2:
            raise ActionError("Choose one video scale.")
        return 311,clip(scale=scale)
    if m:=re.fullmatch(rf"(?:interpolate(?: frames in)?|smooth)(?: {CLIP})? (?:at|to) {FPS}",q):
        return 312,clip(fps=_int(m[1],2,60,"the output frame rate"))
    if re.fullmatch(rf"(?:sync|synchroni[sz]e|align)(?: {MULTI}| (?:the |my )?(?:two )?cameras)(?: (?:using|by) (?:the )?audio)?",q):
        first,second=_pair(names,"clips with matching audio")
        return 313,{"video":first,"other":second}
    if m:=re.fullmatch(rf"(?:find|extract|save|make)(?: the| a)? ({NUMBER})[- ](?:s|seconds?) (loudest|loud|scene change|scene|motion) highlight(?: (?:in|from|of) {CLIP})?",q):
        return 316,clip(seconds=_num(m[1],.25,30,"a highlight duration"),criterion="loudness" if m[2].startswith("loud") else "scene")
    body,title=_raw_titles(raw)
    if m:=re.fullmatch(rf"{MAKE}(vertical|portrait|square) (?:short|clip|video)(?: from {CLIP})?(?: {WINDOW})?",body.casefold()):
        if not title:
            raise ActionError("Give your short a title after a colon, or use “called” and a quoted title.")
        window=_range(m[2],m[3]) if m[2] else {}
        if window and window["end"]-window["start"]>60:
            raise ActionError("Choose up to sixty seconds for a short.")
        return 317,clip(title=title,size=[360,360] if m[1]=="square" else [360,640],**window)
    if m:=re.fullmatch(rf"track (?:a |the )?({COLOR}) (?:marker|object|target)(?: (?:in|on) {CLIP})?",q):
        return 291,clip(markers={"target":m[1]})
    if re.fullmatch(rf"(?:(?:convert|turn|change) {CLIP} (?:to|into) (?:an? )?ascii(?: art| video)?|{MAKE}ascii video(?: from {CLIP})?)",q):
        return 294,clip()
    if re.fullmatch(rf"(?:(?:reverse|boomerang)(?: {CLIP})?(?: without (?:audio|sound)| and mute it)?|{MAKE}silent (?:reverse|boomerang)(?: from {CLIP})?)",q):
        return 295,clip(mode="boomerang" if "boomerang" in q else "reverse")
    if m:=re.fullmatch(rf"preview (?:a |the )?(?:virtual camera|webcam)(?: feed)?(?: (?:using|with|from) {CLIP})?(?: at {FPS})?(?: (?:at |and )?{SIZE})?",q):
        return 343,clip(consent=_consent(consent),preview=True,fps=_int(m[1] or 12,3,30,"a camera frame rate"),
                        size=_size(m[2],m[3]) if m[2] else [320,180])
    if m:=re.fullmatch(rf"{MAKE}(split[- ]screen|separate camera tracks|isolated camera tracks)(?: video| recording)?(?: from {MULTI})?(?: (?:for|using) (\d+) frames)?",q):
        take={"stop_frame":_int(m[2],2,192,"a frame count")} if m[2] else {}
        return (344 if m[1].startswith("split") else 347),{"sources":_pair(names,"aligned camera clips"),"consent":_consent(consent),**take}
    if m:=re.fullmatch(rf"(?:replace|change) (?:the )?({COLOR}) (?:camera |webcam )?background(?: (?:in|of) {CLIP})? (?:with|to) ({COLOR})",q):
        if m[1]==m[2]:
            raise ActionError("Choose different source and replacement colors.")
        return 349,clip(source_color=m[1],replace_color=m[2],consent=_consent(consent))
    if m:=re.fullmatch(rf"(?:capture|save|clip) (?:the |my |this )?gameplay(?: (?:recording|clip|video))? {WINDOW} (?:and |with )?(?:a |take a )?(?:screenshot|snapshot) at ({NUMBER}){SECONDS}",q):
        window=_range(m[1],m[2])
        length=window["end"]-window["start"]
        if not .25<=length<=30 or not window["start"]<=float(m[3])<window["end"]:
            raise ActionError("Choose a 0.25 to 30 second excerpt and a screenshot time inside it.")
        return 372,{"recording":_one(names,"gameplay clip"),**window,"at":float(m[3]),"consent":_consent(consent)}
    if m:=re.fullmatch(rf"(?:anchor|place) (?:the |an? )?(?:ar |augmented reality )?(?:object|diamond) (?:on|at) (?:the |a )?({COLOR}) marker(?: (?:in|on) {CLIP})?",q):
        return 392,clip(marker=m[1],consent=_consent(consent))
    if re.match(r"^(?:convert|resize|scale|crop|trim|rotate|upscale|enlarge|denoise|interpolate|transcribe|stabilize)\b",q):
        raise ActionError("Choose one video job. For a trim give the start and end in seconds. For conversion choose MP4, WebM, MKV or GIF.")
    return None


def _mixed(q,names):
    images=[name for name in names if _ext(name) in IMAGES]
    clips=[name for name in names if _ext(name) in VIDEOS]
    if re.fullmatch(rf"(?:replace|remove|key out) (?:the )?green (?:background|screen)(?: (?:in|from) {CLIP})? (?:with|using) {PHOTO}",q):
        return 292,{"video":_one(clips,"green screen video"),"background":_one(images,"background image")}
    if m:=re.fullmatch(rf"(?:overlay|place|put|layer) {PHOTO} (?:on|onto|over) {CLIP} at \(?(\d+)\s*[, ]\s*(\d+)\)?",q):
        layer={"image":_one(images,"image"),"xy":[_int(p,0,4096,"a layer coordinate") for p in m.groups()]}
        return 290,{"video":_one(clips,"video"),"layers":[layer]}
    return None


def _raw(q,names):
    if m:=re.fullmatch(rf"(?:develop|demosaic|convert) (?:this |the |my )?(?:raw |rggb |bayer )*(?:image|photo|file|source)? ?(?:at |with )?{SIZE}(?: to png)?",q):
        w,h=_size(*m.groups())
        if w%2 or h%2 or w*h>6_000_000:
            raise ActionError("Choose even Bayer dimensions up to six megapixels.")
        return 245,{"image":_one(names,"16-bit RGGB file"),"size":[w,h]}
    return None


SUBJECT=r"(?:hills|landscape|mountains?|valley|forest|city(?: skyline)?|cityscape|skyline|town|flower|blossom)"
PIGMENT=r"(?:blue|purple|green|red|gold|orange|pink|black|white)"
SCENE=rf"(?:an? |the )?(?:({PIGMENT}) )?(?:rolling )?({SUBJECT})(?: with (\d+) petals)?"
SYMBOL=r"(?:diamond|leaf|star)"


def _art(raw):
    body,title=_raw_titles(raw)
    q,seed=_seed(body.casefold())
    if m:=re.fullmatch(rf"{MAKE}(?:set of )?(?:({COLOR}) )?(?:(?:vector|svg) )?({SYMBOL}(?:{GAP}{SYMBOL})*) (?:(?:vector|svg) )?icons?",q):
        icons=re.findall(SYMBOL,m[2])
        if seed is not None or len(icons)>12 or (title and len(title)>72):
            raise ActionError("Choose up to twelve SVG leaf, star or diamond icons with an optional short title and color.")
        return 250,{"icons":icons,"color":m[1] or "blue","title":title or "Icons"}
    if m:=re.fullmatch(rf"(?:animate (?:a |the )?|{MAKE}(?:animated |motion )?)(?:({COLOR}) )?title(?: card)?(?: for (\d+)\s*(?:s|seconds?))?",q):
        if not title or len(title)>48 or seed is not None:
            raise ActionError("Use a short title after a colon or a quoted title after “called”.")
        return 293,{"title":title,"color":m[1] or "gold","seconds":_int(m[2] or 2,1,6,"a title duration in seconds")}
    if title is not None:
        return None
    if m:=re.fullmatch(rf"(?:{MAKE}|(?:paint|illustrate|sketch) (?:an? )?)(?:(layered|two[- ]layer|2[- ]layer) )?(?:2d )?"
                       rf"(?:(?:picture|artwork|digital art|scene|illustration|image|painting|drawing) of )?{SCENE}"
                       rf"(?: (?:at |size |sized |in )?{SIZE})?",q):
        subject=m[3].replace("cityscape","city skyline")
        if m[4]:
            if subject not in {"flower","blossom"}:
                raise ActionError("Choose a flower before specifying petals.")
            _int(m[4],5,32,"a petal count")
        prompt=f"{m[2] or 'blue'} {subject}"+(f" with {m[4]} petals" if m[4] else "")
        return (251 if m[1] else 253),{"prompt":prompt,"size":_size(m[5],m[6]) if m[5] else [960,640],"seed":17 if seed is None else seed}
    if m:=re.fullmatch(rf"(?:animate |{MAKE}(?:(?:short|animated|procedural) )?(?:animation|video|movie|film|motion study) of ){SCENE}"
                       rf"(?: for (\d+)\s*(?:s|seconds?))?(?: at {FPS})?(?: (?:at |and )?(\d+)\s*(?:px|pixels?)(?: square)?)?",q):
        if m[3]:
            if m[2] not in {"flower","blossom"}:
                raise ActionError("Choose a flower before specifying petals.")
            _int(m[3],5,32,"a petal count")
        side=_int(m[6] or 320,128,768,"a frame size in pixels")
        if side%2:
            raise ActionError("Choose an even square frame size.")
        prompt=f"{m[1] or 'blue'} {m[2].replace('cityscape','city skyline')}"+(f" with {m[3]} petals" if m[3] else "")
        return 315,{"prompt":prompt,"seconds":_int(m[4] or 2,1,8,"a film duration in seconds"),
                    "fps":_int(m[5] or 12,5,24,"a film frame rate"),"side":side,"seed":17 if seed is None else seed}
    return None


def _objects(q):
    if m:=re.fullmatch(rf"(?:{MAKE}(?:3d (?:low[- ]poly )?|low[- ]poly )|model (?:a )?(?:3d )?(?:low[- ]poly )?)(?:({COLOR}) )?(?:3d )?(crystal|stone|trunk|planter)"
                       rf"(?: (?:prop|model|game asset|cluster))?(?: (?:at |that is )?({NUMBER})\s*(m|meters?|metres?|cm|mm)(?: tall| high)?)?"
                       r"(?: with (\d+) sides)?(?: (?:and |under |with )?(?:a budget of )?(\d+) triangles)?",q):
        unit={"cm":.01,"mm":.001}.get(m[4],1.)
        height=float(m[3] or 1)*unit
        if not .05<=height<=1000:
            raise ActionError("Choose a prop height from 5 cm to 1000 m.")
        return 262,{"kind":m[2],"palette":[m[1] or "blue"],"height":round(height,8),
                    "sides":_int(m[5] or 6,4,12,"a side count"),"budget":_int(m[6] or 512,8,4096,"a triangle budget")}
    if m:=re.fullmatch(rf"(?:{MAKE}(?:3d )?owl (?:statue|sculpture|figurine)|sculpt (?:an? )?(?:3d )?owl)"
                       rf"(?: (?:at )?({NUMBER})\s*mm(?: tall| high)?)?(?: with (\d+) (?:rows of feathers|feather rows))?",q):
        return 263,{"subject":"owl","height":_num(m[1] or 85,10,500,"a height in mm"),"feather_rows":_int(m[2] or 12,4,18,"a feather row count")}
    if m:=re.fullmatch(rf"{MAKE}({COLOR}) (?:(plain|grain|grainy|grained) )?(?:pbr )?material"
                       rf"(?: with)? (?:roughness (?:of )?)({NUMBER})(?:,? and |, | )metallic(?:ity)? (?:of )?({NUMBER})",q):
        return 268,{"color":m[1],"surface":"grain" if (m[2] or "").startswith("grain") else "plain",
                    "roughness":_num(m[3],0,1,"roughness"),"metallic":_num(m[4],0,1,"metallicity")}
    if m:=re.fullmatch(rf"(?:animate (?:a |the )?|{MAKE})(?:({COLOR}) )?(?:face|avatar) (?:that |to )?(?:blinks?|blinking) (?:and |then |and then )(?:smiles?|smiling)",q):
        return 285,{"color":m[1] or "blue","poses":[{},{"blink":1},{"smile":1}]}
    q,seed=_seed(q)
    if m:=re.fullmatch(rf"(?:simulate (?:a )?cloth(?: and particles)?|{MAKE}cloth simulation)"
                       rf"(?: (?:with |at )?wind(?: speed)? (?:of )?([+-]?{NUMBER}))?(?: for (\d+) frames)?",q):
        return 289,{"wind":_num(m[1] or 1,-4,4,"a wind setting"),"frames":_int(m[2] or 16,8,96,"a frame count"),
                    "seed":17 if seed is None else _int(seed,0,1_000_000,"a seed")}
    if m:=re.fullmatch(rf"(?:animate |simulate |{MAKE})(\d+) ({COLOR}) particles(?: for (\d+) frames)?",q):
        return 389,{"particles":_int(m[1],4,120,"a particle count"),"color":m[2],"frames":_int(m[3] or 18,8,48,"a frame count"),
                    "seed":17 if seed is None else seed}
    if m:=re.fullmatch(r"(?:profile|benchmark|test) (?:rendering |the renderer with |drawing )?(\d+) (?:game )?sprites",q):
        return 394,{"sprites":_int(m[1],100,30000,"a sprite count"),"seed":13 if seed is None else seed}
    return None


LANGUAGES={"american english":"en-us","english":"en-us","us english":"en-us","british english":"en-gb","uk english":"en-gb",
           "french":"fr","german":"de","spanish":"es","italian":"it","brazilian portuguese":"pt-br"}


NARRATION = (r"(?:read (?:(?:this|the) )?(?:text )?(?:aloud|out loud)|say|narrate|speak|"
             r"(?:make|create|record|generate) (?:me )?(?:an? )?(?:spoken )?(?:voice[- ]?over|narration))")


def _soundtrack(raw, *, prefer_studio=False):
    if m:=re.fullmatch(NARRATION +
                       r"(?: in ([a-z ]{2,24}?))?(?: at (\d+) (?:wpm|words per minute))?\s*:\s*(.+)",raw,re.I):
        language=LANGUAGES.get((m[1] or "english").casefold())
        if not language or len(m[3])>1200 or any(t in m[3] for t in ("<",">","[[","]]")):
            raise ActionError("Use plain narration text up to 1200 characters in a supported local language.")
        return 334,{"text":m[3],"language":language,"wpm":_int(m[2] or 150,95,235,"a narration rate in words per minute")}
    if m:=re.fullmatch(r"(?:compose|create|make|generate|produce) (?:me )?(?:an? )?(?:original |local |procedural )*"
                       r"(?:(gentle|dark|upbeat|dreamy) )?(instrumental(?: track)?|music(?: track)?|soundtrack|score|game audio pack|game music and sound effects)"
                       r"(?: for (\d+)\s*(?:s|seconds?))?(?: at (\d+)\s*bpm)?",raw,re.I):
        # Hand an ordinary editable music request to the studio *before*
        # validating the narrower catalog adapter's limits.
        if (prefer_studio and not m[2].casefold().startswith("game ")
                and not re.search(r"\b(?:original|local|procedural)\b", raw, re.I)):
            return None
        return (340 if m[2].casefold().startswith("game ") else 335),{"mood":(m[1] or "gentle").casefold(),
                    "seconds":_int(m[3] or 4,2,60,"a track duration in seconds"),"bpm":_int(m[4] or 96,45,180,"a tempo in BPM")}
    return None


def _game_side(w,h):
    side=_int(w or 11,7,21,"a grid side")
    if side%2==0 or h and int(h)!=side:
        raise ActionError("Use an odd square game grid from 7×7 to 21×21.")
    return side


def _native_game(q,title,seed):
    options=r"native|terminal|console|cli|command[- ]line|offline|standalone|windows|linux|garden|ice|dusk|puzzle|maze|top[- ]?down|2d"
    match=re.fullmatch(
        rf"(?:{MAKE}|compile (?:me )?(?:an? )?)((?:(?:{options}) ){{0,8}})"
        r"(game(?: binary| executable| exe)?|maze(?: executable)?)(?: for (windows|linux))?"
        r"(?: (?:with |across )?(\d+) levels?)?"
        r"(?: (?:on |using |with )?(?:a )?(\d+)\s*(?:by|x|×)\s*(\d+)(?: grid| tiles)?)?",q)
    if not match:
        return None
    prefix,item,system,count,w,h=match.groups()
    choices=set(re.findall(options,prefix))
    if (not system and " " not in item and not choices.intersection(
            {"native","terminal","console","cli","command line","command-line","windows","linux"})):
        return None
    platforms=choices&{"windows","linux"}
    if system:
        platforms.add(system)
    if item.endswith("exe"):
        platforms.add("windows")
    themes=choices&{"garden","ice","dusk"}
    topdown=any(s.startswith("top") for s in choices)
    if len(platforms)>1 or len(themes)>1 or topdown and "puzzle" in choices:
        raise ActionError("Choose one target, one theme and one game type for the native game.")
    if title and (len(title)>64 or not re.fullmatch(r"[\w .,'!?:()&+\-–—’]+",title)):
        raise ActionError("Use a printable game title up to 64 characters without markup or command characters.")
    return 395,{"title":title or "Lantern Walk","genre":"topdown" if topdown else "puzzle","side":_game_side(w,h),
                "theme":next(iter(themes),"garden"),"levels":_int(count or 2,1,6,"a level count"),
                "seed":23 if seed is None else seed,"target":next(iter(platforms),"host")}


def _legacy_game(q,names=()):
    """Only the bundled cartridge and a verified game save can enter HIVE-367."""
    chip=r"chip[- ]?(?:8|eight)"
    title=rf"(?:lumen relay|{chip}(?: game| cartridge)(?: lumen relay)?)"
    if not re.search(rf"\b(?:lumen relay|{chip}|legacy game)\b",q):
        return None
    if not re.match(r"^(?:play|resume|restore|restart|load|start|open|emulate|run) ",q):
        return None
    if names:
        m=re.fullmatch(rf"(?:resume|load|restore|open|play) (?:(?:my|the|this|selected|attached) )?{title}"
                       r"(?: (?:game )?save)?(?: (?:from|using|with) (?:the |my |this |selected )?(?:source|save|save file|saved game))?",q)
        if not m or any(_ext(name)!="json" for name in names):
            raise ActionError("Choose one Lumen Relay save in JSON. External cartridges are unavailable.")
        return 367,{"game":"lumen-relay","config":"chip-8","save":_one(names,"Lumen Relay save")}
    if re.fullmatch(rf"(?:play|start|restart|open|emulate|run) (?:(?:a|the) )?(?:original |built-in |offline )?"
                    rf"(?:{title}|legacy game)(?: on (?:the )?{chip})?",q):
        return 367,{"game":"lumen-relay","config":"chip-8"}
    if re.match(r"^(?:resume|restore|load) ",q):
        raise ActionError("Attach the Lumen Relay JSON save to resume your game.")
    raise ActionError("The offline CHIP-8 player supports only the built-in Lumen Relay cartridge.")


def _games(raw):
    q=raw.casefold()
    if legacy:=_legacy_game(q):
        return legacy
    if m:=re.fullmatch(rf"{MAKE}(?:local )?(?:two|2)[- ]player (?:keyboard|key) race(?: game)? to (\d+)(?: points)?(?:,? (?:test|replay)(?: with)? ([al ]{{1,280}}))",q):
        keys=list(m[2].replace(" ",""))
        if not 1<=len(keys)<=150:
            raise ActionError("Use up to 150 A and L keypresses for the race test.")
        return 365,{"target":_int(m[1],3,35,"a target score"),"inputs":keys}
    if m:=re.fullmatch(rf"{MAKE}{SIZE} (?:navigation (?:map|mesh)|navmesh) from \(?(\d+),\s*(\d+)\)? to \(?(\d+),\s*(\d+)\)?"
                       r"(?: avoiding ((?:\(\d+,\s*\d+\)(?:, | and | )?)+))?",q):
        w,h=(_int(v,2,48,"a navigation dimension") for v in m.group(1,2))
        def coord(x,y):
            return [_int(x,0,w-1,"a column"),_int(y,0,h-1,"a row")]
        start,goal=coord(m[3],m[4]),coord(m[5],m[6])
        blocked=[coord(*xy) for xy in re.findall(r"\((\d+),\s*(\d+)\)",m[7] or "")]
        if start==goal or start in blocked or goal in blocked:
            raise ActionError("Choose distinct, unobstructed cells for the start and destination.")
        return 387,{"size":[w,h],"start":start,"goal":goal,"blocked":blocked}
    body,title=_raw_titles(raw)
    q,seed=_seed(body.casefold())
    if native:=_native_game(q,title,seed):
        return native
    m=re.fullmatch(rf"{MAKE}(?:(\d+) (?:versions|variations|variants) of (?:a )?)?(?:(complete|standalone|offline) )?"
                   r"(?:(garden|dusk|ice)(?:[- ]themed)? )?(?:(2d|browser|html5|top[- ]?down) )?"
                   r"(3d maze (?:scene|level)|(?:maze |game |maze game )?(?:hud|map)|(?:maze|puzzle)(?: game)?|game)"
                   r"(?: (?:with |across )?(\d+) levels?)?"
                   r"(?: (?:on |using |with )?(?:a )?(\d+)\s*(?:by|x|×)\s*(\d+)(?: grid| tiles)?)?",q)
    if not m:
        return None
    variants,pack,theme,medium,kind,count,w,h=m.groups()
    if kind=="game" and not (medium or pack):
        return None
    if title and len(title)>64:
        raise ActionError("Choose a game title up to 64 characters.")
    if kind.startswith("3d "):
        number=383
    elif kind.endswith("hud"):
        number=385
    elif kind.endswith("map"):
        number=386
    elif variants:
        number=397
    elif pack in ("complete","standalone"):
        number=400
    elif medium in ("browser","html5","top down","top-down","topdown") or kind=="game":
        number=381
    else:
        number=382
    if variants and (number!=397 or pack or theme):
        raise ActionError("Use game variations with automatic palettes, or choose one theme for one game.")
    if number==383 and (medium or pack or (count and int(count)!=1)):
        raise ActionError("This creates a single 3D maze scene. Request a single scene for GLB export.")
    if number in (385,386) and pack:
        raise ActionError("Choose a map or HUD, or ask for a complete game.")
    if medium and medium.startswith("top") and kind.startswith("puzzle"):
        raise ActionError("Choose a top-down maze or a puzzle game.")
    side=_game_side(w,h)
    levels=_int(count or (1 if number in (383,386) else 2),2 if number in (382,400) else 1,6,"a level count")
    settings={"title":title or "Lantern Walk","theme":theme or "garden","side":side,"levels":levels,
              "genre":"topdown" if medium and medium.startswith("top") else "puzzle","seed":23 if seed is None else seed}
    if number==397:
        settings["variants"]=_int(variants,2,3,"a variant count")
    return number,settings


def _project(raw,names,rights):
    body,title=_raw_titles(raw)
    q,seed=_seed(body.casefold())
    project=r"(?:(?:this |my |the |selected |attached )*(?:game(?: project)?|game forge project|project|source))"
    if m:=re.fullmatch(rf"(?:compile|build|package|export) {project}"
                       r"(?: (?:as|to|into) (?:an? )?(?:(native|windows|linux|terminal|cli|console) )?(?:game(?: binary)?|binary|executable|exe))?"
                       r"(?: for (windows|linux))?",q):
        if not q.startswith("compile ") and not re.search(r"\b(?:native|terminal|windows|linux|cli|console|binary|executable|exe)\b",q):
            return None
        platforms={s for s in m.groups() if s in ("windows","linux")}
        if re.search(r"\bexe\b",q):
            platforms.add("windows")
        if title or seed is not None or len(platforms)>1:
            raise ActionError("Use one native target. Existing projects keep their original title and levels.")
        return 395,{"project":_one(names,"Game Forge project"),"rights":_rights(rights),"target":next(iter(platforms),"host")}
    if m:=re.fullmatch(rf"(?:playtest|test|check game balance (?:in|for)) {project}(?: (?:using|with) seeds? (\d+(?:{GAP}\d+)*))?",q):
        if title or seed is not None and m[1]:
            raise ActionError("Choose only a seed or a list of seeds for this playtest.")
        seeds=([_int(k,0,2**31-1,"a playtest seed") for k in re.findall(r"\d+",m[1])] if m[1]
               else ([seed] if seed is not None else [3,7,21,29]))
        if len(seeds)>12 or len(seeds)!=len(set(seeds)):
            raise ActionError("Choose up to twelve distinct playtest seeds.")
        return 398,{"project":_one(names,"Game Forge project"),"seeds":seeds}
    if re.fullmatch(rf"(?:expand {project}(?: with (?:a )?(?:final level|finale))?|add (?:a )?(?:final level|finale) to {project})",q):
        if not title or len(title)>48:
            raise ActionError("Give the final level a title up to 48 characters long.")
        return 399,{"project":_one(names,"Game Forge project"),"rights":_rights(rights),"finale":title,"seed":432 if seed is None else seed}
    if m:=re.fullmatch(rf"(?:change|set|recolor) (?:the )?(background|player|walls?|goal|collectibles?) (?:in|of|on) {project} to ({COLOR})",q):
        if seed is not None or title:
            raise ActionError("Choose only the game palette slot and a new color.")
        key="bg" if m[1]=="background" else m[1].removesuffix("s")
        return 369,{"project":_one(names,"Game Forge project"),"rights":_rights(rights),
                    "mods":[{"name":"palette","version":1,"palette":{key:m[2]}}]}
    return None


def _ext(name):
    return name.rpartition(".")[2].casefold() if isinstance(name,str) else ""


def _custom(raw,names,kinds,consent,rights):
    from .media_language_scene import parse as scene
    from .media_language_program import parse as program
    from .media_language_play import parse as play
    return (scene(raw,names,kinds,consent,rights) or program(raw,names,kinds,consent,rights)
            or play(raw,names,kinds,consent,rights))


def parse(text: str,names: list[str], *, prefer_studio=False) -> tuple[int,dict] | None:
    """Interpret one supported operation or leave the request to another HIVE engine."""
    if not isinstance(text,str) or not text.strip() or len(text)>4096:
        return None
    words=" ".join(text.split())
    raw=LEAD.sub("",words,count=1)
    if re.match(r"^an? ",raw,re.I) and re.search(r"\bi(?: want| would like|['’]d like) ",words[:len(words)-len(raw)],re.I):
        raw="Make "+raw
    if ALWAYS_OTHER.search(raw) or EXCLUDED.search(raw) or re.search(r"\bhive[- ]*\d+\b",raw,re.I):
        return None
    if DENY.search(raw):
        if names:
            raise ActionError("No local operation was submitted. Choose one action and confirm any recording permissions.")
        return None
    if SIDE_EFFECT.search(raw):
        if names:
            raise ActionError("This media workspace only accepts local edits. Choose one action without remote access or file changes outside this job.")
        return None
    if type(names) is not list or len(names)>16:
        raise ActionError("Select up to sixteen distinct local files.")
    if not names:
        if re.search(r"\broses?\b",raw,re.I):
            return None
        raw=_spoken(raw)
        command,consent,rights=_prefix(raw.rstrip(" !?."))
        if selection:=_custom(command,names,set(),consent,rights):
            return selection
        if selection:=_soundtrack(raw if ":" in raw else raw.rstrip(" !?."), prefer_studio=prefer_studio):
            return selection
        raw=raw.rstrip(" !?.")
        if result:=_art(raw) or _objects(raw.casefold()) or _games(raw):
            return result
        if re.match(r"^(?:rotate|crop|resize|upscale|transcribe|denoise|stabilize|lip[- ]?sync|unwrap) (?:this |my |the |these |selected |attached )?(?:photo|image|mesh|model|video|clip|recording|audio|track|file)s?\b",raw,re.I):
            raise ActionError("Attach the file you want HIVE to use for this operation.")
        return None

    kinds={_ext(name) for name in names}
    if kinds.intersection({"rom","ch8","bios"}) and re.search(r"\b(?:lumen relay|chip[- ]?(?:8|eight)|legacy game|emulate)\b",raw,re.I):
        raise ActionError("The built-in CHIP-8 player cannot open external ROMs or a BIOS.")
    if kinds<={"txt","md"} and not re.search(r"\b(?:podcast|audio digest)\b",raw,re.I):
        return None
    if not kinds.intersection(IMAGES|AUDIO|VIDEOS|MESHES|{"raw","rggb","json","pcm","txt","md"}):
        return None
    if re.search(r"(?:\b[a-z]:[\\/]|(?:^|\s)(?:\.\.[\\/]|\\\\))",raw,re.I):
        raise ActionError("Use selected file names without folders or drive letters.")
    raw,consent,rights=_prefix(raw)
    head,divider,content=raw.partition(":")
    head,names=_selection(head.strip() if divider else head.rstrip(" !?."),names)
    raw=_spoken(head+divider+content)
    if re.search(r"\broses?\b",raw,re.I):
        return None
    q=raw.casefold()
    if legacy:=_legacy_game(q,names):
        return legacy
    if selection:=_custom(raw if divider else raw.rstrip(" !?."),names,kinds,consent,rights):
        return selection
    if kinds<=IMAGES:
        return _images(raw,names,rights)
    if kinds<=VIDEOS or kinds<=AUDIO:
        if selection:=_caption(raw,names,consent):
            return selection
        return _video(raw,names,consent) if kinds<=VIDEOS else _audio(raw,names,consent,rights)
    if kinds<=MESHES:
        return _models(q,names)
    if kinds<={"raw","rggb"}:
        return _raw(q,names)
    if kinds=={"json"}:
        return _project(raw,names,rights)
    if kinds<=VIDEOS|IMAGES:
        if mixed:=_mixed(q,names):
            return mixed
    if re.match(r"^(?:resize|crop|rotate|upscale|enlarge|convert|merge|trim|join|mix|overlay|stitch|combine|transcribe)\b",q):
        raise ActionError("Choose compatible inputs for a single media operation.")
    return None

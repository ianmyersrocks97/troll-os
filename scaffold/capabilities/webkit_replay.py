"""Offline replay in the sealed Troll OS worker. Only regenerate shipped pages.

The original HTML stays in the caller. Mode selects a known page. Layouts and
events are observed in WebKit. All input fields are data, never script source.
"""
from __future__ import annotations

import json
from pathlib import Path
import tempfile

from . import web_replay as web
from .core import Blocked

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

_TEMPLATES = {"touch": web._touch_example, "zones": web._zones_example,
              "locales": web._locales_example, "path": web._path_example, "theme": web._theme_example}


def template(mode, root):
    with tempfile.TemporaryDirectory(dir=root) as work:
        folder = Path(work)
        return web._page(folder, _TEMPLATES[mode](folder)["page"])


def run(root, document, job, keep):
    from . import app_webkit
    mode = job["mode"]
    if document != template(mode, root):
        raise Blocked("Troll OS can replay only the built-in offline templates. Try the numbered example. "
                      "Your HTML has not been executed.")
    try:
        return _probe(root, job, keep, app_webkit)
    except InterruptedError:
        raise
    except OSError as error:
        raise Blocked("The isolated WebKit app check is unavailable.") from error


def _probe(root, job, keep, app_webkit):
    mode = job["mode"]
    app_webkit._admit()
    body = json.dumps({"replay": job}, allow_nan=False).encode()
    if len(body) > 24576:
        raise ValueError("Too much replay data.")
    with tempfile.TemporaryDirectory(dir=root, prefix=".view-") as tmp:
        folder = Path(tmp)
        rows = app_webkit._probe(folder, body)
        expected = {"touch": len(job.get("viewports", ())), "zones": 2, "path": 1,
                    "locales": len(job.get("locales", ())), "theme": 4}[mode]
        if not isinstance(rows, list) or len(rows) != expected:
            raise ValueError("Missing WebKit results.")
        for row in rows:
            if row.get("selector_error"):
                raise ValueError("Check the CSS selectors. Use a field or output on the built-in page.")
            if not isinstance(row.get("observations"), list):
                raise ValueError("Missing WebKit observations.")
        if mode == "theme":
            return themes(folder, rows, keep)
        return [x for row in rows for x in row["observations"]], [], []


def themes(folder, rows, keep):
    # The three controls in the authored theme page are disjoint. Compare
    # each rendered patch with the identical layout with all controls hidden.
    from PIL import Image
    result = []
    for i, scheme in enumerate(("light", "dark")):
        visible, hidden = rows[2*i:2*i+2]
        capture = scheme + ".png"
        (folder / f"layout-{2*i}.png").rename(folder / capture)
        controls = visible["observations"]
        if len(controls) != 3 or hidden["observations"] != controls:
            raise ValueError("Unexpected theme control layout.")
        with Image.open(folder / capture) as a, Image.open(folder / f"layout-{2*i+1}.png") as b:
            for j, c in enumerate(controls):
                x, y, w, h = c["rect"]
                box = (int(x), int(y), int(x+w), int(y+h))
                if not (0 <= x < x+w <= a.width and 0 <= y < y+h <= a.height):
                    raise ValueError("Theme control outside the capture.")
                for key, image in (("with", a), ("without", b)):
                    c[key] = f"{scheme}-{j}-{key}.png"
                    image.crop(box).save(folder / c[key])
        result.append(dict(scheme=scheme, capture=capture, controls=controls))
    return result, [], keep(folder, result)


def reconstruct(job):
    mode = job["mode"]
    page = template(mode, Path.cwd())
    sizes = [[800, 650]]
    if mode == "touch":
        sizes = web._viewports(job["viewports"])
    elif mode == "theme":
        sizes = web._viewports([job["viewport"]]) * 4
    elif mode == "zones":
        sizes *= 2
    elif mode == "locales":
        sizes *= len(web.items(job["locales"], 1, 4))
    elif mode == "path":
        web._points(job["path"])
    return page, job, sizes


def _once(page, token, replacement):
    if page.count(token) != 1:
        raise ValueError("The built-in replay page changed. Check the template.")
    return page.replace(token, replacement)


def prepare(page, job, i):
    """Only called with a locally reconstructed page. Supply a clock, locale or GPS fixture."""
    mode = job["mode"]
    if mode == "zones":
        page = _once(page, "new Date().toLocaleString('en-US')",
                            "(window.shownDate=new Date(window.replayTime)).toLocaleString('en-US',{timeZone:window.replayZone})")
    if mode == "theme":
        # Explicitly apply or exclude the shipped dark rule, without changing desktop preferences.
        page = _once(page, "@media(prefers-color-scheme:dark)", "@media all" if i >= 2 else "@media not all")
    args = json.dumps([job, i], ensure_ascii=True, allow_nan=False)
    return page, _INIT + "(" + args + ")", _CHECK + "(" + args + ")"


_INIT = """(([j,i])=>{
 if(j.mode==='zones'){window.replayTime=j.epoch_ms; window.replayZone=j.zones[i]}
 if(j.mode==='locales')Object.defineProperty(navigator,'language',{value:j.locales[i]});
 if(j.mode==='path')Object.defineProperty(navigator,'geolocation',{value:{
  watchPosition:cb=>{window.replayPoint=cb;return 1}}});
})"""

_CHECK = r"""(([j,i])=>{
 const query=s=>document.querySelector(s), box=e=>{const r=e.getBoundingClientRect();return [r.x,r.y,r.width,r.height]};
 const width=innerWidth,height=innerHeight,observations=[];
 const selectors={zones:j.shown,locales:[j.field,j.shown],path:[j.log],touch:j.taps}[j.mode]||[];
 try{
  for(const s of selectors)if(!query(s)&&j.mode!=='touch')throw Error();
 }catch{return JSON.stringify({width,height,selector_error:true})}
 if(j.mode==='touch'||j.mode==='theme'){
  const els=[...document.querySelectorAll('button,[role=img]')];
  const controls=els.map(e=>({name:'#'+e.id,rect:box(e),shown:e.offsetWidth>0&&e.offsetHeight>0,inside:[]}));
  if(j.mode==='theme'){
   observations.push(...controls);
   if(i%2)els.forEach(e=>e.style.visibility='hidden');
  }else{
   const taps=(j.taps||controls.map(c=>c.name)).map(target=>{
    const el=query(target);
    if(!el)return {target,status:'missing'};
    const rect=box(el),x=rect[0]+rect[2]/2,y=rect[1]+rect[3]/2,point=[x,y];
    const top=document.elementFromPoint(x,y);
    if(!top)return {target,rect,point,status:'off screen'};
    if(!el.contains(top))return {target,rect,point,status:'covered',by:'#'+top.id,by_rect:box(top)};
    let hit=false;el.addEventListener('click',()=>{hit=true},{once:true});top.click();
    return {target,rect,point,status:hit?'ok':'no response'};
   });
   observations.push({width,height,controls,taps});
  }
 }else if(j.mode==='zones'){
  const zone=j.zones[i],shown={};
  for(const s of j.shown)shown[s]=query(s).innerText.slice(0,500);
  const parts=new Intl.DateTimeFormat('en-GB',{timeZone:zone,hourCycle:'h23',year:'numeric',month:'2-digit',
    day:'2-digit',hour:'2-digit',minute:'2-digit'}).formatToParts(new Date(j.epoch_ms));
  const v=Object.fromEntries(parts.map(p=>[p.type,p.value]));
  observations.push({zone,shown,epoch_ms:window.shownDate.getTime(),local_date:v.year+'-'+v.month+'-'+v.day,local_time:v.hour+':'+v.minute});
 }else if(j.mode==='locales'){
  const locale=navigator.language,field=query(j.field),read=()=>({field:field.value,shown:query(j.shown).innerText});
  const edit=()=>{field.dispatchEvent(new Event('input'));field.dispatchEvent(new Event('change'));return read()};
  for(const value of j.values){
   const typed=new Intl.NumberFormat(locale,{maximumFractionDigits:20}).format(value);field.value=typed;
   observations.push({locale,value,typed,first:edit(),after_edit:edit()});
  }
 }else if(j.mode==='path'){
  const log=query(j.log);
  j.path.forEach(([latitude,longitude],step)=>{
   const n=log.children.length;
   window.replayPoint({coords:{latitude,longitude}});
   for(const node of [...log.children].slice(n))observations.push({step,event:node.textContent,line:node.textContent});
  });
 }
 return JSON.stringify({width,height,observations});
})"""

"""HIVE-656..660: replay one supplied local web page in the offline browser.

Same route as app_web: the installed Chrome and Node.js with the pinned
playwright-core copy. The page is untrusted: it runs in Chrome's sandbox, is
served from memory, and every other request is refused and reported.
"""
from __future__ import annotations

from datetime import datetime, timezone
import itertools
import json
import math
from pathlib import Path
import re
import tempfile
import sys
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .app_web import _MODULE_GUARD, _browser_command, _browser_env
from .buildkit import isolated
from .core import Blocked, Tool
from .media_base import checkpoint, items, number, read_json, source, target, write_json
from .platform_base import canonical

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
# locale -> (group separator, decimal separator)
LOCALES = {"en-US": (",", "."), "en-GB": (",", "."), "de-DE": (".", ","), "es-ES": (".", ","),
           "it-IT": (".", ","), "nl-NL": (".", ","), "pt-BR": (".", ","), "fr-FR": (" ", ",")}
_SIZES = [[360, 740], [1280, 800]]

_SCRIPT = r'''"use strict";
const {chromium}=require(process.argv[2]);
const fs=require("node:fs");
const job=JSON.parse(fs.readFileSync("job.json","utf8"));
const html=fs.readFileSync("page.html","utf8");
const BASE="https://replay.invalid/";
const CSP="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; "+
  "font-src data:; media-src data:; base-uri 'none'; form-action 'none'; frame-src 'none'";
const CONTROLS="button,a[href],input:not([type=hidden]),select,textarea,[role=button],[onclick]";
class Owner extends Error {}
const blocked=[];
let browser;
async function open(options,prepare){
  const context=await browser.newContext(Object.assign({serviceWorkers:"block",acceptDownloads:false},options));
  await context.route("**/*",route=>{
    const request=route.request();
    if(request.url()===BASE && request.resourceType()==="document")
      return route.fulfill({status:200,contentType:"text/html; charset=utf-8",
        headers:{"content-security-policy":CSP},body:html});
    if(blocked.length<50)blocked.push(request.url().slice(0,200));
    return route.abort("aborted");
  });
  const page=await context.newPage();
  page.setDefaultTimeout(5000);
  if(prepare)await prepare(context,page);
  await page.goto(BASE,{waitUntil:"load"});
  return {context,page};
}
const one=async(page,selector,what)=>{
  let count;
  try{count=await page.locator(selector).count()}catch{throw new Owner("Not a usable selector: "+selector)}
  if(!count)throw new Owner("The page has no "+what+" matching "+selector+".");
  return page.locator(selector).first();
};

const modes={
async touch(){
  const out=[];
  for(const [width,height] of job.viewports){
    const small=width<600;
    const {context,page}=await open({viewport:{width,height},hasTouch:small,isMobile:small});
    const controls=await page.evaluate(sel=>{
      const all=[...document.querySelectorAll(sel)].slice(0,100);
      return all.map((el,i)=>{
        const r=el.getBoundingClientRect(),s=getComputedStyle(el);
        return {name:el.id?"#"+el.id:el.tagName.toLowerCase()+"["+i+"]",
          shown:r.width>0&&r.height>0&&s.visibility==="visible",
          rect:[r.x,r.y,r.width,r.height],inside:all.map((o,j)=>o!==el&&o.contains(el)?j:-1).filter(j=>j>=0)};
      });
    },CONTROLS);
    const wanted=job.taps||controls.map(c=>c.name);
    const taps=[];
    for(const name of wanted){
      const index=controls.findIndex(c=>c.name===name);
      const found=await page.evaluate(([name,index,sel])=>{
        let el;
        try{el=index>=0?document.querySelectorAll(sel)[index]:document.querySelector(name)}catch{return {bad:true}}
        if(!el)return {status:"missing"};
        el.scrollIntoView({block:"center",inline:"center",behavior:"instant"});
        const r=el.getBoundingClientRect();
        if(!r.width||!r.height||getComputedStyle(el).visibility!=="visible")return {status:"missing"};
        const x=r.x+r.width/2,y=r.y+r.height/2,rect=[r.x,r.y,r.width,r.height];
        if(x<0||y<0||x>=innerWidth||y>=innerHeight)return {status:"off screen",point:[x,y],rect};
        const top=document.elementFromPoint(x,y);
        if(!(el===top||el.contains(top)||[...(el.labels||[])].some(l=>l.contains(top)))){
          const b=top.getBoundingClientRect();
          return {status:"covered",point:[x,y],rect,by:top.id?"#"+top.id:top.tagName.toLowerCase(),
            by_rect:[b.x,b.y,b.width,b.height]};
        }
        window.__hit=false;
        el.addEventListener("click",()=>{window.__hit=true},{capture:true,once:true});
        return {status:"ok",point:[x,y],rect};
      },[name,index,CONTROLS]);
      if(found.bad)throw new Owner("Not a usable selector: "+name);
      if(found.status==="ok"){
        if(small)await page.touchscreen.tap(...found.point);else await page.mouse.click(...found.point);
        await page.waitForTimeout(100);
        if(!(await page.evaluate(()=>window.__hit)))found.status="no response";
      }
      taps.push(Object.assign({target:name},found));
    }
    out.push({width,height,controls,taps});
    await context.close();
  }
  return out;
},
async zones(){
  const out=[];
  for(const zone of job.zones){
    let made;
    try{made=await open({timezoneId:zone},async(c,page)=>{await page.clock.setFixedTime(new Date(job.epoch_ms))})}
    catch(e){if(/timezone/i.test(e.message))throw new Owner("The browser does not know the time zone "+zone+".");throw e}
    const {context,page}=made;
    const shown={};
    for(const sel of job.shown)shown[sel]=(await (await one(page,sel,"element")).innerText()).slice(0,500);
    const now=await page.evaluate(()=>{
      const d=new Date(),p=n=>String(n).padStart(2,"0");
      return {epoch_ms:Date.now(),local_date:d.getFullYear()+"-"+p(d.getMonth()+1)+"-"+p(d.getDate()),
        local_time:p(d.getHours())+":"+p(d.getMinutes())};
    });
    out.push(Object.assign({zone,shown},now));
    await context.close();
  }
  return out;
},
async locales(){
  const out=[];
  for(const locale of job.locales){
    for(const value of job.values){
      const {context,page}=await open({locale});
      const field=await one(page,job.field,"input"),shown=await one(page,job.shown,"output");
      const typed=await page.evaluate(([l,v])=>new Intl.NumberFormat(l,{maximumFractionDigits:20}).format(v),[locale,value]);
      const read=async()=>({field:(await field.inputValue()).slice(0,200),shown:(await shown.innerText()).slice(0,200)});
      await field.fill(typed);
      await field.press("Enter");
      await field.blur();
      const first=await read();
      await field.focus();
      await field.dispatchEvent("input");
      await field.dispatchEvent("change");
      await field.press("Enter");
      await field.blur();
      out.push({locale,value,typed,first,after_edit:await read()});
      await context.close();
    }
  }
  return out;
},
async path(){
  const at=([latitude,longitude])=>({latitude,longitude});
  const {context,page}=await open({geolocation:at(job.path[0])},async(c,p)=>{
    await c.grantPermissions(["geolocation"],{origin:BASE.slice(0,-1)});
    await p.addInitScript(()=>{
      const geo=navigator.geolocation,watch=geo.watchPosition.bind(geo);
      geo.watchPosition=(ok,bad,options)=>watch(position=>{
        ok(position);
        window.__at=[position.coords.latitude,position.coords.longitude];
      },bad,options);
    });
  });
  const log=await one(page,job.log,"event log");
  const trace=[];
  let seen=0;
  for(let i=0;i<job.path.length;i++){
    if(i)await context.setGeolocation(at(job.path[i]));
    try{
      await page.waitForFunction(([a,b])=>window.__at&&Math.abs(window.__at[0]-a)<1e-7&&Math.abs(window.__at[1]-b)<1e-7,
        job.path[i]);
    }catch{throw new Owner("The page did not receive point "+(i+1)+". It must use navigator.geolocation.watchPosition.")}
    const lines=(await log.innerText()).split("\n").filter(l=>l.trim()).slice(0,500);
    for(const line of lines.slice(seen)){
      const kind=/\benter/i.test(line)?"enter":/\b(exit|left|leave)/i.test(line)?"exit":null;
      if(kind)trace.push({step:i,event:kind,line:line.slice(0,200)});
    }
    seen=lines.length;
  }
  await context.close();
  return trace;
},
async theme(){
  const out=[];
  const [width,height]=job.viewport;
  for(const scheme of ["light","dark"]){
    const {context,page}=await open({viewport:{width,height},colorScheme:scheme,reducedMotion:"reduce"});
    await page.addStyleTag({content:"*{transition:none!important;animation:none!important;caret-color:transparent!important}"});
    if(await page.evaluate(()=>document.documentElement.scrollHeight>4000||document.documentElement.scrollWidth>2000))
      throw new Owner("The page is larger than 2000 by 4000 pixels.");
    const sel="button,a[href],input:not([type=hidden]),select,textarea,[role=button],[role=img],img,svg,[data-icon]";
    const controls=await page.evaluate(sel=>[...document.querySelectorAll(sel)].slice(0,100).map((el,i)=>{
      const r=el.getBoundingClientRect(),s=getComputedStyle(el);
      return {name:el.id?"#"+el.id:el.tagName.toLowerCase()+"["+i+"]",
        shown:r.width>=1&&r.height>=1&&s.visibility==="visible"&&s.opacity!=="0",
        rect:[r.x+scrollX,r.y+scrollY,r.width,r.height]};
    }),sel);
    const capture=scheme+".png";
    await page.screenshot({path:capture,fullPage:true,animations:"disabled"});
    for(let i=0;i<controls.length;i++){
      const c=controls[i];
      if(!c.shown)continue;
      const el=page.locator(sel).nth(i);
      const shot=async name=>page.screenshot({path:name,fullPage:true,animations:"disabled",
        clip:{x:Math.max(0,c.rect[0]),y:Math.max(0,c.rect[1]),width:c.rect[2],height:c.rect[3]}});
      try{
        c.with=scheme+"-"+i+"-with.png";await shot(c.with);
        await el.evaluate(n=>[n,...n.querySelectorAll("*")].forEach(x=>x.style.setProperty("visibility","hidden","important")));
        c.without=scheme+"-"+i+"-without.png";await shot(c.without);
        await el.evaluate(n=>[n,...n.querySelectorAll("*")].forEach(x=>x.style.removeProperty("visibility")));
      }catch{c.shown=false;delete c.with;delete c.without}
    }
    out.push({scheme,capture,controls});
    await context.close();
  }
  return out;
},
};

(async()=>{
  try{
    browser=await chromium.launch({executablePath:process.argv[3],headless:true,chromiumSandbox:true,args:[
      "--disable-background-networking","--disable-gpu","--disable-extensions","--disable-sync",
      "--disable-component-update","--disable-default-apps","--host-resolver-rules=MAP * ~NOTFOUND",
      "--proxy-server=127.0.0.1:9","--proxy-bypass-list=<-loopback>",
      "--force-webrtc-ip-handling-policy=disable_non_proxied_udp"]});
  }catch{process.exitCode=2;return}
  try{
    const result=await modes[job.mode]();
    process.stdout.write(JSON.stringify({result,blocked}));
  }catch(e){
    if(e instanceof Owner){process.stdout.write(JSON.stringify({problem:e.message}));process.exitCode=4}
    else{process.stderr.write(String(e.message).slice(0,500));process.exitCode=1}
  }finally{await browser.close()}
})();
'''


def _page(root, name):
    path = source(root, name, (".html", ".htm"), 1 << 20)
    try:
        document = path.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("The page is not readable UTF-8 text.") from None
    if not document.strip() or "\0" in document or "<" not in document:
        raise ValueError("The page is empty or is not HTML.")
    return document


def _replay(root, document, job, keep=()):
    """Run one job in the offline browser. `keep(scratch, result)` copies out any pictures."""
    if sys.platform == "linux":
        from . import webkit_replay
        return webkit_replay.run(root, document, job, keep)
    with tempfile.TemporaryDirectory(dir=root, prefix=".replay-") as tmp:
        scratch = Path(tmp).resolve()
        command = _browser_command(scratch, scratch / "replay.cjs")
        (scratch / "page.html").write_bytes(document.encode("utf-8"))
        (scratch / "job.json").write_bytes(canonical(job))
        (scratch / "replay.cjs").write_bytes((_MODULE_GUARD + _SCRIPT).encode("utf-8"))
        checkpoint()
        process = isolated(command, scratch, _browser_env(scratch), 120)
        if process.returncode == 4:
            raise ValueError(json.loads(process.stdout)["problem"])
        if process.returncode:
            raise Blocked("The offline Chrome replay did not complete. The page may hang or navigate away.")
        out = json.loads(process.stdout)
        extra = keep(scratch, out["result"]) if keep else []
    return out["result"], out["blocked"], extra


def _report(root, name, data, extra=()):
    if sys.platform == "linux":
        data["runtime"] = "Troll OS WebKit / built-in page / simulated browser inputs"
        data["page_modified"] = name in ("time-zones.json", "theme-audit.json")
        data["fixture_method"] = {
            "time-zones.json": "An injected instant and zone format the page date. The browser clock stays live.",
            "theme-audit.json": "The page CSS rule is toggled directly. System preference detection is untested.",
            "geofence-trace.json": "Simulated watchPosition events.",
            "locale-audit.json": "Override navigator.language and dispatch field events.",
            "touch-targets.json": "Hit-test the centre and dispatch a click without a touchscreen."
        }[name]
    write_json(target(root, name), data)
    return {"files": [name, *extra]}


def _selector(value, default):
    value = default if value is None else value
    if type(value) is not str or not 0 < len(value.strip()) <= 120:
        raise ValueError("Give a short CSS selector, such as #total.")
    return value.strip()


def _viewports(value):
    rows = items(_SIZES if value is None else value, 1, 5)
    if any(type(r) is not list or len(r) != 2 for r in rows):
        raise ValueError("Each screen size is [width, height].")
    return [[number(w, 200, 2000, integer=True), number(h, 200, 2000, integer=True)] for w, h in rows]


# --- 656 touch targets ---
def _overlaps(controls):
    found = []
    for (i, a), (j, b) in itertools.combinations(enumerate(controls), 2):
        if not (a["shown"] and b["shown"]) or i in b["inside"] or j in a["inside"]:
            continue
        (ax, ay, aw, ah), (bx, by, bw, bh) = a["rect"], b["rect"]
        width, height = min(ax + aw, bx + bw) - max(ax, bx), min(ay + ah, by + bh) - max(ay, by)
        if width > 1 and height > 1:
            found.append([a["name"], b["name"]])
    return found


def _touch_run(d, root):
    document, sizes, taps = _page(root, d.get("page")), _viewports(d.get("viewports")), d.get("taps")
    if taps is not None:
        taps = [_selector(t, None) for t in items(taps, 1, 40)]
    result, blocked, _ = _replay(root, document, {"mode": "touch", "viewports": sizes, "taps": taps})
    screens = []
    for row in result:
        overlaps = _overlaps(row["controls"])
        screens.append(dict(row, overlapping_controls=overlaps,
                            mismatch=bool(overlaps) or any(t["status"] != "ok" for t in row["taps"])))
    return _report(root, "touch-targets.json", {"screens": screens, "blocked_requests": blocked})


# --- 657 time zones ---
def _instant(value):
    try:
        when = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if when.tzinfo is None or not 1971 <= when.year <= 2100:
            raise ValueError
    except (AttributeError, TypeError, ValueError):
        raise ValueError("Give one instant with its zone, such as 2026-03-01T00:30:00Z.") from None
    return int(when.timestamp() * 1000)


def _zones_run(d, root):
    document, zones = _page(root, d.get("page")), items(d.get("zones"), 2, 2)
    for zone in zones:
        if type(zone) is not str or not re.fullmatch(r"[A-Za-z0-9_+\-/]{1,64}", zone):
            raise ValueError("Name two IANA time zones, such as Europe/Paris.")
    shown = [_selector(s, None) for s in items(d.get("shown") or ["body"], 1, 8)]
    result, blocked, _ = _replay(root, document,
                                 {"mode": "zones", "zones": zones, "shown": shown, "epoch_ms": _instant(d.get("instant"))})
    a, b = result
    return _report(root, "time-zones.json", {
        "instant": d["instant"], "zones": result, "same_instant": a["epoch_ms"] == b["epoch_ms"],
        "local_date_differs": a["local_date"] != b["local_date"],
        "shown_text_differs": [s for s in shown if a["shown"][s] != b["shown"][s]], "blocked_requests": blocked})


# --- 658 locale parsing ---
def _quantity(text, locale):
    """The single number in displayed text, read with that locale's separators; else None."""
    group, decimal = (re.escape(x) for x in LOCALES[locale])
    text = text.replace("\u00a0", " ").replace("\u202f", " ").replace("\u2212", "-")
    found = re.findall(rf"-?(?:\d{{1,3}}(?:{group}\d{{3}})+|\d+)(?:{decimal}\d+)?", text)
    if len(found) != 1:
        return None
    return float(found[0].replace(LOCALES[locale][0], "").replace(LOCALES[locale][1], "."))


def _locales_run(d, root):
    document, locales = _page(root, d.get("page")), items(d.get("locales") or ["en-US", "de-DE"], 1, 4)
    if any(x not in LOCALES for x in locales):
        raise ValueError("Supported locales are " + ", ".join(LOCALES) + ".")
    values = [number(v, -1e12, 1e12) for v in items(d.get("values") or [1234.5], 1, 10)]
    result, blocked, _ = _replay(root, document, {
        "mode": "locales", "locales": locales, "values": values,
        "field": _selector(d.get("field"), "input"), "shown": _selector(d.get("shown"), "output")})
    for row in result:
        read = {stage: _quantity(row[stage]["shown"], row["locale"]) for stage in ("first", "after_edit")}
        row.update(parsed=read, preserved=all(
            x is not None and math.isclose(x, row["value"], abs_tol=1e-9) for x in read.values()))
    return _report(root, "locale-audit.json", {
        "rows": result, "all_preserved": all(r["preserved"] for r in result), "blocked_requests": blocked})


# --- 659 geofence path ---
def _metres(a, b):
    """Haversine distance."""
    (p, q), (r, s) = (map(math.radians, x) for x in (a, b))
    h = math.sin((r - p) / 2) ** 2 + math.cos(p) * math.cos(r) * math.sin((s - q) / 2) ** 2
    return 12_742_000 * math.asin(math.sqrt(h))


def _points(value):
    rows = items(value, 2, 100)
    if any(type(r) is not list or len(r) != 2 for r in rows):
        raise ValueError("Each path point is [latitude, longitude].")
    return [[number(a, -90, 90), number(b, -180, 180)] for a, b in rows]


def _route(d, root):
    """Path and fence from the settings, or from one attached JSON file."""
    path, fence = d.get("path"), d.get("fence")
    if type(path) is str:
        try:
            loaded = read_json(source(root, path, (".json",), 64 << 10))
            path, fence = loaded["path"], loaded.get("fence", fence)
        except (json.JSONDecodeError, UnicodeDecodeError, KeyError, TypeError, AttributeError):
            raise ValueError('The path file needs {"path": [[latitude, longitude], ...]}.') from None
    if fence is not None:
        if type(fence) is not dict or set(fence) != {"lat", "lon", "radius_m"}:
            raise ValueError("A fence is lat, lon and radius_m.")
        fence = {"lat": number(fence["lat"], -90, 90), "lon": number(fence["lon"], -180, 180),
                 "radius_m": number(fence["radius_m"], 1, 1e7)}
    return _points(path), fence


def _path_run(d, root):
    document, (path, fence) = _page(root, d.get("page")), _route(d, root)
    trace, blocked, _ = _replay(root, document, {"mode": "path", "path": path, "log": _selector(d.get("log"), "#events")})
    out = {"points": path, "events": trace, "entries": sum(e["event"] == "enter" for e in trace),
           "exits": sum(e["event"] == "exit" for e in trace), "blocked_requests": blocked,
           "note": "Checks the page's own logic with supplied coordinates. Not GPS accuracy or background delivery."}
    if fence:
        inside = [_metres(p, (fence["lat"], fence["lon"])) <= fence["radius_m"] for p in path]
        expected = [{"step": i, "event": "enter" if inside[i] else "exit"}
                    for i in range(1, len(path)) if inside[i] != inside[i - 1]]
        out.update(fence=fence, expected=expected,
                   matches_fence=expected == [{"step": e["step"], "event": e["event"]} for e in trace])
    return _report(root, "geofence-trace.json", out)


# --- 660 theme fallback ---
def _theme_run(d, root):
    from PIL import Image, ImageChops
    document = _page(root, d.get("page"))
    size = _viewports(None if d.get("viewport") is None else [d["viewport"]])[0] if d.get("viewport") else [390, 844]

    def keep(scratch, result):
        for theme in result:
            for c in theme["controls"]:
                c["invisible"] = False
                if "without" in c:
                    with Image.open(scratch / c.pop("with")) as a, Image.open(scratch / c.pop("without")) as b:
                        spread = ImageChops.difference(a.convert("RGB"), b.convert("RGB")).getextrema()
                    c["invisible"] = max(high for _, high in spread) <= 24
        names = []
        for theme in result:
            name = theme["capture"]
            with target(root, name).open("xb") as stream:
                stream.write(source(scratch, name, (".png",), 8 << 20).read_bytes())
            names.append(name)
        return names

    result, blocked, captures = _replay(root, document, {"mode": "theme", "viewport": size}, keep)
    seen = [{c["name"] for c in t["controls"] if c["shown"] and not c["invisible"]} for t in result]
    missing = {}
    for i, theme in enumerate(result):
        missing[theme["scheme"]] = sorted(c["name"] for c in theme["controls"]
                                          if c["invisible"] or not c["shown"] and c["name"] in seen[1 - i])
    return _report(root, "theme-audit.json", {
        "viewport": size, "themes": result, "missing_controls": missing, "blocked_requests": blocked,
        "note": "Invisible means hiding the control changes no pixel by more than 24 of 255."}, captures)


# --- independent checks: recompute from the reports, inputs and pictures ---
def _touch_check(d, result, root):
    out = read_json(root / "touch-targets.json")
    sizes = d.get("viewports") or _SIZES
    if [[s["width"], s["height"]] for s in out["screens"]] != sizes:
        return False
    for screen in out["screens"]:
        if d.get("taps") and [t["target"] for t in screen["taps"]] != [t.strip() for t in d["taps"]]:
            return False
        for tap in screen["taps"]:
            if tap["status"] == "missing":
                continue
            x, y = tap["point"]
            box = tap["by_rect"] if tap["status"] == "covered" else tap["rect"]
            inside = box[0] <= x <= box[0] + box[2] and box[1] <= y <= box[1] + box[3]
            if not inside or (tap["status"] == "off screen") == (0 <= x < screen["width"] and 0 <= y < screen["height"]):
                return False
        boxes = {c["name"]: c["rect"] for c in screen["controls"]}
        for a, b in screen["overlapping_controls"]:
            p, q = boxes[a], boxes[b]
            if p[0] >= q[0] + q[2] or q[0] >= p[0] + p[2] or p[1] >= q[1] + q[3] or q[1] >= p[1] + p[3]:
                return False
        if screen["mismatch"] != bool(screen["overlapping_controls"] or [t for t in screen["taps"] if t["status"] != "ok"]):
            return False
    return True


def _zones_check(d, result, root):
    out = read_json(root / "time-zones.json")
    moment = datetime.fromisoformat(d["instant"].replace("Z", "+00:00")).astimezone(timezone.utc)
    if [z["zone"] for z in out["zones"]] != d["zones"]:
        return False
    for row in out["zones"]:
        if row["epoch_ms"] != int(moment.timestamp() * 1000):
            return False
        try:
            local = moment.astimezone(ZoneInfo(row["zone"]))
        except ZoneInfoNotFoundError:
            raise Blocked("This computer has no time-zone table to check the browser's dates against.") from None
        if (row["local_date"], row["local_time"]) != (local.strftime("%Y-%m-%d"), local.strftime("%H:%M")):
            return False
    return (out["same_instant"] is True
            and out["local_date_differs"] == (out["zones"][0]["local_date"] != out["zones"][1]["local_date"]))


def _locales_check(d, result, root):
    """Compare digit strings: the shown text must spell the value the locale's way."""
    out = read_json(root / "locale-audit.json")
    locales, values = d.get("locales") or ["en-US", "de-DE"], d.get("values") or [1234.5]
    if [(r["locale"], r["value"]) for r in out["rows"]] != [(x, v) for x in locales for v in values]:
        return False
    for row in out["rows"]:
        group, decimal = LOCALES[row["locale"]]
        ok = True
        for stage in ("first", "after_edit"):
            shown = row[stage]["shown"].replace("\u00a0", " ").replace("\u202f", " ").replace("\u2212", "-")
            plain = "".join(c for c in shown if c.isdigit() or c in (decimal, "-")).replace(decimal, ".").strip(".")
            try:
                ok = ok and math.isclose(float(plain), row["value"], abs_tol=1e-9)
            except ValueError:
                ok = False
        if row["preserved"] and not ok:
            return False
    return out["all_preserved"] == all(r["preserved"] for r in out["rows"])


def _path_check(d, result, root):
    """Re-derive the expected crossings with the spherical law of cosines."""
    out, (path, fence) = read_json(root / "geofence-trace.json"), _route(d, root)
    kinds = [e["event"] for e in out["events"]]
    if out["points"] != path or (out["entries"], out["exits"]) != (kinds.count("enter"), kinds.count("exit")):
        return False
    if not fence:
        return "matches_fence" not in out
    lat, lon = math.radians(fence["lat"]), math.radians(fence["lon"])
    inside = []
    for a, b in path:
        cosine = (math.sin(lat) * math.sin(math.radians(a))
                  + math.cos(lat) * math.cos(math.radians(a)) * math.cos(math.radians(b) - lon))
        inside.append(6_371_000 * math.acos(max(-1.0, min(1.0, cosine))) <= fence["radius_m"])
    crossings = [(i, "enter" if now else "exit") for i, (was, now) in enumerate(zip(inside, inside[1:]), 1) if was != now]
    return out["matches_fence"] == (crossings == [(e["step"], e["event"]) for e in out["events"]])


def _theme_check(d, result, root):
    """A control whose patch of the capture is the same flat color as its surroundings must be flagged."""
    from PIL import Image, ImageStat
    out = read_json(root / "theme-audit.json")
    # Only this fixture runs under Linux. Guard against a successful pair
    # of identical light screenshots when the dark rule was never applied.
    if sys.platform == "linux" and out["missing_controls"] != {"light": [], "dark": ["#bad"]}:
        return False
    for theme in out["themes"]:
        with Image.open(root / theme["capture"]) as picture:
            picture = picture.convert("RGB")
        for c in theme["controls"]:
            if not c["shown"]:
                continue
            x, y, w, h = c["rect"]
            box = (max(0, int(x) + 1), max(0, int(y) + 1), int(x + w) - 1, int(y + h) - 1)
            if box[2] <= box[0] or box[3] <= box[1]:
                continue
            patch = picture.crop(box).getextrema()
            # the colour of a 4-pixel band just outside the control
            outer = (max(0, int(x) - 4), max(0, int(y) - 4),
                     min(picture.width, int(x + w) + 4), min(picture.height, int(y + h) + 4))
            band = Image.new("L", (outer[2] - outer[0], outer[3] - outer[1]), 255)
            band.paste(0, (int(x) - outer[0], int(y) - outer[1], math.ceil(x + w) - outer[0], math.ceil(y + h) - outer[1]))
            ring = ImageStat.Stat(picture.crop(outer), band).median
            flat = all(high - low <= 8 and abs(high - around) <= 8 for (low, high), around in zip(patch, ring))
            if flat and not c["invisible"]:
                return False
        flagged = {c["name"] for c in theme["controls"] if c["invisible"]}
        if not flagged <= set(out["missing_controls"][theme["scheme"]]):
            return False
    return [t["scheme"] for t in out["themes"]] == ["light", "dark"]


# --- examples ---
def _write(root, name, body):
    with (root / name).open("x", encoding="utf-8", newline="\n") as stream:
        stream.write('<!doctype html><html lang="en"><head><meta charset="utf-8">'
                     '<meta name="viewport" content="width=device-width, initial-scale=1">' + body)
    return name


def _touch_example(root):
    return {"page": _write(root, "menu.html",
                           "<style>body{margin:0}button{position:absolute;top:20px;width:160px;height:60px}"
                           "#save{left:20px}#close{left:200px}@media(max-width:500px){#close{left:60px}}</style>"
                           '<button id="save">Save</button><button id="close">Close</button>')}


def _zones_example(root):
    return {"page": _write(root, "event.html",
                           '<p id="when"></p><script>document.getElementById("when").textContent='
                           "new Date().toLocaleString('en-US');</script>"),
            "instant": "2026-03-01T00:30:00Z", "zones": ["America/Los_Angeles", "Asia/Tokyo"], "shown": ["#when"]}


_AMOUNT = """<input id="amount"><output id="total">-</output><script>
const f=new Intl.NumberFormat(navigator.language,{maximumFractionDigits:20}),
 part=t=>f.formatToParts(-12345.6).find(p=>p.type===t).value;
document.getElementById("amount").addEventListener("change",e=>{
 const n=Number(e.target.value.split(part("group")).join("").replace(part("decimal"),"."));
 e.target.value=f.format(n);document.getElementById("total").textContent=f.format(n)});
</script>"""


def _locales_example(root):
    return {"page": _write(root, "price.html", _AMOUNT), "locales": ["en-US", "de-DE"], "values": [1234.5]}


_WATCHER = """<ul id="events"></ul><script>
let inside=false;const rad=x=>x*Math.PI/180;
navigator.geolocation.watchPosition(p=>{
 const a=rad(p.coords.latitude),b=rad(p.coords.longitude),c=rad(51.5),d=rad(-0.12);
 const m=12742000*Math.asin(Math.sqrt(Math.sin((a-c)/2)**2+Math.cos(a)*Math.cos(c)*Math.sin((b-d)/2)**2));
 if((m<=200)!==inside){inside=m<=200;const li=document.createElement("li");
  li.textContent=inside?"enter":"exit";document.getElementById("events").append(li)}});
</script>"""


def _path_example(root):
    return {"page": _write(root, "fence.html", _WATCHER), "fence": {"lat": 51.5, "lon": -0.12, "radius_m": 200},
            "path": [[51.51, -0.12], [51.5, -0.12], [51.5001, -0.12], [51.51, -0.12]]}


def _theme_example(root):
    return {"page": _write(root, "themes.html",
                           "<style>body{background:#fff;color:#111}.icon{display:block;width:32px;height:32px;margin:12px;"
                           "background:#111}button{margin:12px;padding:12px}@media(prefers-color-scheme:dark){"
                           "body{background:#111;color:#eee}#good{background:#eee}}</style>"
                           '<span class="icon" role="img" id="good"></span>'
                           '<span class="icon" role="img" id="bad"></span><button id="go">Go</button>')}


_BOUND = ("Replays one supplied self-contained HTML file (at most 1 MiB) in this PC's Chrome with the network "
          "refused. Needs the installed Chrome, Node.js and pinned Playwright copy. Not a phone or other browser. ")

_DATES = "Freezes the browser clock at one instant in two time zones. "
_THEME = "Compares pixels of controls and icons in light and dark preference. "
if sys.platform == "linux":
    _DATES = "Formats an injected date in two zones on a modified page. The browser clock stays live. "
    _THEME = "Toggles the built-in dark CSS rule directly. System preference detection is untested. "
    _BOUND = ("Troll OS WebKit replays the built-in page only. Inputs are simulated in the page. "
              "Other HTML files cannot run here. ")

TOOLS = [
    Tool(656, _touch_run, _touch_example, _touch_check, scope="bounded",
         limits=_BOUND + "Taps the centre of up to 100 controls at emulated screen sizes. Does not judge "
         "finger size or gestures.", aliases=("replay touch targets",)),
    Tool(657, _zones_run, _zones_example, _zones_check, scope="bounded",
         limits=_BOUND + _DATES + "Times typed into the page "
         "as text are not converted.", aliases=("replay time zones",)),
    Tool(658, _locales_run, _locales_example, _locales_check, scope="bounded",
         limits=_BOUND + "Types numbers into one field and reads one output, for eight listed locales. Dates and "
         "currencies with more than one number are not audited.", aliases=("locale number audit",)),
    Tool(659, _path_run, _path_example, _path_check, scope="bounded",
         limits=_BOUND + "Feeds coordinates to watchPosition and reads enter or exit lines from a log element. "
         "App logic only: no GPS accuracy or background delivery.", aliases=("replay geofence path",)),
    Tool(660, _theme_run, _theme_example, _theme_check, scope="bounded",
         limits=_BOUND + _THEME + "Faint but changed "
         "pixels above the threshold count as visible; hover and focus states are not covered.",
         aliases=("theme fallback audit",)),
]

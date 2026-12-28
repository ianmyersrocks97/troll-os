"""Generate reviewable local mobile views. Only HIVE-authored templates enter the offline browser."""
from __future__ import annotations

import hashlib
import html
import json
import math
import os
from pathlib import Path
import re
import stat
import sys
import tempfile

from .app_base import application_pack, cli_source, config, emit, scale_cases, spec
from .app_native import check_cli
from .buildkit import isolated, offline_env
from .core import Blocked, confined
from .media_base import checkpoint, items, number, source, text
from .media_images import load
from .platform_base import canonical, label, put, read, report

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

SPECS={
    213:(("make a responsive mockup","build a prototype from a wireframe"),"A typed layout mockup for an offline calculator with palette, title and card width. Screenshot and Enter-key check at phone width in desktop Chrome or isolated Debian WebKitGTK (synthetic DOM events). No arbitrary web source."),
    214:(("convert a desktop utility to mobile","create a mobile calculator"),"Generate a responsive offline page from the HIVE desktop scale specification. Check against the Python utility at a small display size."),
    215:(("check mobile layouts","test responsive compatibility"),"Render an approved HIVE scale page on up to five Chrome or Debian WebKitGTK viewport sizes. Check actual controls, pixel color and overflow. No Android, emulator or physical-device coverage."),
    217:(("build a color classifier","add a local color model"),"Offline nearest-centroid RGB classifier from supplied palette samples. Browser and Python results and timings only. No pretrained weights, device battery or native app claims."),
    219:(("create a cross platform utility","build a small app suite"),"A Python CLI and a mobile-friendly offline page using one scale contract. Cross-check output on this host in Python and Chrome or Debian WebKitGTK. No store packaging or remote platform tests."),
}
CORE_DIGEST={
    "package.json":"96d8b553749b238389842ba6c1e534bf7956ed4f492910125eb58fb1304ea239",
    "index.js":"a58fb2cec4293e7dcf73c58a179898a4f3986666451a19da4e731fa3af63265b",
    "lib/bootstrap.js":"39dd64cc9472275d1b25c170fefa2a98353bcca598b741788faac2e6e15fc737",
    "lib/coreBundle.js":"874451b4e7acf90cda4330be42db2259c9e5036c22150f18016f04768434234c",
    "lib/utilsBundle.js":"8138a01be69767695ed72f9745e0dc74db22aeab445e429b80d3bc4bb5c3c25e",
    "browsers.json":"38368519e09a8a988fdfdcc5b352d269bee040d4536c1cbd0ede48ffa8dde4a4",
}
# SHA-256 of the sorted [relative POSIX path, byte length, digest] list for
# all 116 regular files in the city-pin-b42edd3 Playwright-core 1.65.2 tree.
_CORE_TREE = "9d98b3ae92f828e66dbadb1c46e9bebbac7f63f0c04672cb862635251e3d0a97"
_CORE_BYTES = 13_973_206
_UNAVAILABLE = "The approved Playwright 1.65.2 dependency is missing, linked or changed."
ACCENTS={"indigo":"#243fa9","teal":"#00644f","brick":"#982d24","violet":"#6235aa"}
DEFAULT={"heading":"Scale calculator","accent":"indigo","card_width":460}
_CSP="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; font-src data:; img-src data:; base-uri 'none'; form-action 'none'; frame-src 'none'; object-src 'none'"
_PAGE='''<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{csp}">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{heading}</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;background:#eff3f7;color:#142538;font-family:system-ui,sans-serif;padding:24px 16px}}
main{{width:min(100%,{width}px);margin:clamp(0px,6vh,52px) auto 0;background:white;border-radius:20px;padding:24px;box-shadow:0 4px 22px #10254a12}}
small{{color:{accent};font-size:12px;font-weight:750;letter-spacing:2px}}h1{{font-size:clamp(24px,5vw,30px);line-height:1.25;margin:8px 0 12px;overflow-wrap:anywhere}}
p{{margin:0 0 20px;color:#48586c;font-size:15px;line-height:1.45}}label{{display:block;font-size:15px;font-weight:650}}
input,button{{display:block;font:inherit;border-radius:10px;width:100%;min-width:0;min-height:48px;padding:10px 12px}}
input{{border:1px solid #7b8c9f;margin-top:6px;color:#102940;background:#fafbfc;font-size:19px}}button{{border:0;cursor:pointer;font-weight:650}}
.controls{{display:flex;flex-wrap:wrap;gap:8px;margin:14px 0}}.controls>*{{flex:1 1 108px}}
#apply{{background:{accent};color:#fff}}#reset{{background:#e9eef4;color:#19334c}}
:is(button,input):focus-visible{{outline:3px solid #af6012;outline-offset:3px}}
output{{display:block;font-size:20px;line-height:1.3;min-height:30px;font-weight:700;overflow-wrap:anywhere}}
</style></head>
<body><main><small>HIVE STUDIO</small><h1>{heading}</h1><p>{summary}</p>
<label for="value">{label}</label><input id="value" {attrs} autocomplete="off">
<div class="controls"><button id="apply" type="button">{button}</button><button id="reset" type="button">Reset</button></div>
<output id="answer" for="value" aria-live="polite">Ready</output>
</main><script>
"use strict";
const field=document.getElementById("value"), answer=document.getElementById("answer");
function calculate(){{{script}}}
function reset(){{field.value="";answer.textContent="Ready";field.focus()}}
document.getElementById("apply").addEventListener("click",calculate);
document.getElementById("reset").addEventListener("click",reset);
field.addEventListener("keydown",e=>{{if(e.key==="Enter")calculate();if(e.key==="Escape")reset()}});
</script></body></html>
'''


def _style(mockup):
    heading=text(mockup.get("heading"),44)
    tone=mockup.get("accent")
    if tone not in ACCENTS or set(mockup)!={"heading","accent","card_width"}:
        raise ValueError("Choose a heading, an approved accessible accent and a card width.")
    return {"heading":html.escape(heading,quote=True),"accent":ACCENTS[tone],"width":number(mockup["card_width"],280,720,integer=True)}


def utility_page(cfg,mockup=None):
    numeric=config({"template":"scale",**cfg})
    m,b=numeric.values()
    script=(r'''const raw=field.value.trim();
if(!/^[+-]?[0-9]+$/.test(raw)||Math.abs(Number(raw))>100000){answer.textContent="Enter an integer from -100000 to 100000.";return}
answer.textContent=String(Number(raw)*(%d)+(%d));'''%(m,b))
    return _PAGE.format(**_style(DEFAULT if mockup is None else mockup),csp=_CSP,
        summary=f"Multiply a whole number by {m} and add {b}.",label="Whole number",
        attrs='type="text" inputmode="numeric" maxlength="16"',button="Calculate",script=script)


def _rgb(v):
    if not isinstance(v,str) or not re.fullmatch("#[0-9a-fA-F]{6}",v):
        raise ValueError("Provide a six-digit RGB swatch.")
    return tuple(bytes.fromhex(v[1:]))


def _centroids(data):
    groups={}
    for row in items(data.get("samples"),4,120):
        key=label(row["class"])
        groups.setdefault(key,[]).append(_rgb(row["color"]))
    if not 2<=len(groups)<=8 or any(len(samples)<2 for samples in groups.values()):
        raise ValueError("Provide at least two swatches per class and two to eight distinct classes.")
    centroids={k:[sum(c)/len(c) for c in zip(*values)] for k,values in sorted(groups.items())}
    if len({tuple(v) for v in centroids.values()})!=len(centroids):
        raise ValueError("The supplied classes have identical centroids.")
    return centroids


def _classifier(data):
    model=_centroids(data)
    rows=items(data.get("test_swatches"),2,16)
    checks=[]
    for row in rows:
        rgb=_rgb(row["color"])
        predicted=min(model,key=lambda k:math.dist(model[k],rgb))
        if predicted!=label(row["expected"]):
            raise ValueError("The supplied validation examples disagree with the learned color groups.")
        checks.append({"value":row["color"],"expected":predicted})
    script=r'''const value=field.value.trim();
if(!/^#[0-9a-f]{6}$/i.test(value)){answer.textContent="Enter a six-digit hex color.";return}
const rgb=[1,3,5].map(i=>parseInt(value.slice(i,i+2),16)), groups=%s;
let best=Infinity, choice="";
for(const [key,mean] of groups){
 const cost=mean.reduce((s,c,i)=>s+(rgb[i]-c)**2,0);
 if(cost<best){choice=key;best=cost}
}
answer.textContent=choice;'''%json.dumps(list(model.items()),separators=(",",":"))
    page=_PAGE.format(**_style({**DEFAULT,"heading":"Palette labels","accent":"teal"}),csp=_CSP,
        summary="Find the closest color group in your local palette.",label="Hex color",
        attrs='type="text" maxlength="7" placeholder="#c07643"',button="Classify",script=script)
    return page,checks,model


# Reject optional packages from ambient node_modules trees before Node searches
# them. All non-builtins must resolve into the verified, private package copy.
_MODULE_GUARD=r'''"use strict";
{
  const mod=require("node:module"), path=require("node:path"), {fileURLToPath}=require("node:url");
  if(typeof mod.registerHooks!=="function")process.exit(3);
  const root=path.dirname(process.argv[2]);
  const deny=()=>{throw Object.assign(Error("Outside the approved browser package"),{code:"MODULE_NOT_FOUND"})};
  const inside=p=>{
    const rel=path.relative(root,p);
    return rel && rel!==".." && !rel.startsWith(".."+path.sep) && !path.isAbsolute(rel);
  };
  mod.registerHooks({resolve(specifier,context,nextResolve){
    if(mod.isBuiltin(specifier))return nextResolve(specifier,context);
    if(!path.isAbsolute(specifier) && !specifier.startsWith("./") && !specifier.startsWith("../"))deny();
    const base=context.parentURL?path.dirname(fileURLToPath(context.parentURL)):root;
    if(!inside(path.resolve(base,specifier)))deny();
    const resolved=nextResolve(specifier,context);
    if(!resolved.url.startsWith("file:") || !inside(fileURLToPath(resolved.url)))deny();
    return resolved;
  }});
}
'''


# The browser receives only the generated page and inert, validated settings in a private directory.
_CHECK=r'''"use strict";
const {chromium}=require(process.argv[2]);
const fs=require("node:fs");
const config=JSON.parse(fs.readFileSync("checks.json","utf8"));
(async()=>{
  const browser=await chromium.launch({executablePath:process.argv[3],headless:true,chromiumSandbox:true,args:[
      "--disable-background-networking","--disable-gpu","--disable-extensions","--disable-sync",
      "--disable-component-update","--disable-default-apps","--host-resolver-rules=MAP * ~NOTFOUND"]});
  const evidence=[];
  try{
    for(const [width,height] of config.screens){
      const page=await browser.newPage({viewport:{width,height},offline:true,serviceWorkers:"block"});
      const errors=[],requests=[];
      page.on("pageerror",()=>errors.push("script"));
      await page.route("**/*",r=>{requests.push("attempted");return r.abort()});
      page.setDefaultTimeout(5000);
      await page.setContent(fs.readFileSync("view.html","utf8"),{waitUntil:"load"});
      const field=page.getByRole("textbox"), button=page.locator("#apply"), output=page.locator("output");
      if(!(await field.isVisible())||!(await button.isVisible()))throw Error("controls");
      const checks=[];
      for(let i=0;i<config.cases.length;i++){
        const c=config.cases[i];
        await field.fill(String(c.value));
        const started=performance.now();
        if(i%2)await button.click();else await field.press("Enter");
        const result=await output.textContent();
        if(result!==String(c.expected))throw Error("parity");
        checks.push({result,latency_ms:performance.now()-started});
      }
      await field.fill("oops");
      await button.click();
      if(!(await output.textContent()).startsWith("Enter "))throw Error("invalid");
      await page.getByRole("button",{name:"Reset"}).click();
      if(await field.inputValue()!==""||await output.textContent()!=="Ready")throw Error("reset");
      const layout=await page.evaluate(()=>{
        const bounds=id=>{const r=document.querySelector(id).getBoundingClientRect();return [r.x,r.y,r.width,r.height]};
        return {card:bounds("main"),button:bounds("#apply"),field:bounds("input"),
                overflow:document.documentElement.scrollWidth>innerWidth,
                label:!!document.querySelector('label[for="value"]'),live:document.querySelector("output").getAttribute("aria-live")};
      });
      if(errors.length||requests.length||layout.overflow||!layout.label||layout.live!=="polite")throw Error("safety");
      const file="layout-"+evidence.length+".png";
      await page.screenshot({path:file,animations:"disabled"});
      await page.close();
      evidence.push({width,height,file,layout,checks,requests:requests.length,errors:errors.length});
    }
  }finally{await browser.close()}
  process.stdout.write(JSON.stringify(evidence));
})().catch(err=>{process.exitCode=String(err.message).startsWith("browserType.launch")?2:1});
'''


def _entry(path):
    info=path.lstat()
    if (stat.S_ISLNK(info.st_mode) or
            getattr(info,"st_file_attributes",0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise Blocked(_UNAVAILABLE)
    return info


def _plain_ancestors(path):
    if not path.is_absolute() or ".." in path.parts:
        raise Blocked(_UNAVAILABLE)
    if os.name=="nt":
        import ctypes
        if (not re.fullmatch(r"[a-zA-Z]:",path.drive)
                or ctypes.windll.kernel32.GetDriveTypeW(path.anchor)!=3):
            raise Blocked(_UNAVAILABLE)
    for parent in reversed(path.parents):
        if not stat.S_ISDIR(_entry(parent).st_mode):
            raise Blocked(_UNAVAILABLE)


def _package_copy(scratch):
    """Read the entire admitted package before executing any of it.

    The worker only sees the small subset needed to run this offline Chromium
    check. A later edit to CITY_ROOT cannot change the bytes Node loads.
    """
    source_root=Path(os.getenv("CITY_ROOT","C:/Repos/hexgenie-city"))/"node_modules/playwright-core"
    rows=[]
    selected={}
    directories=[source_root]
    byte_count=0
    seen=0
    try:
        _plain_ancestors(source_root)
        if not stat.S_ISDIR(_entry(source_root).st_mode):
            raise Blocked(_UNAVAILABLE)
        while directories:
            for path in directories.pop().iterdir():
                checkpoint()
                seen+=1
                if seen>141:
                    raise Blocked(_UNAVAILABLE)
                info=_entry(path)
                if stat.S_ISDIR(info.st_mode):
                    directories.append(path)
                    continue
                if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or info.st_size>_CORE_BYTES-byte_count:
                    raise Blocked(_UNAVAILABLE)
                name=path.relative_to(source_root).as_posix()
                with path.open("rb") as stream:
                    content=stream.read(info.st_size+1)
                if len(content)!=info.st_size:
                    raise Blocked(_UNAVAILABLE)
                byte_count+=len(content)
                checksum=hashlib.sha256(content).hexdigest()
                rows.append([name,len(content),checksum])
                if name in CORE_DIGEST:
                    if checksum!=CORE_DIGEST[name]:
                        raise Blocked(_UNAVAILABLE)
                    selected[name]=content
        if (byte_count!=_CORE_BYTES or len(rows)!=116 or set(selected)!=set(CORE_DIGEST)
                or hashlib.sha256(canonical(sorted(rows))).hexdigest()!=_CORE_TREE):
            raise Blocked(_UNAVAILABLE)
    except InterruptedError:
        raise
    except (ValueError,OSError):
        raise Blocked(_UNAVAILABLE) from None
    checkpoint()
    copy=scratch/"playwright-core"
    copy.mkdir()
    (copy/"lib").mkdir()
    for name,content in selected.items():
        with (copy/name).open("xb") as stream:
            stream.write(content)
    return copy


def _browser_command(scratch,script):
    if os.name!="nt":
        raise Blocked("Offline mobile layout verification requires the approved Windows Chrome and Playwright pack.")
    node=Path("C:/Program Files/nodejs/node.exe")
    chrome=Path("C:/Program Files/Google/Chrome/Application/chrome.exe")
    for program in (node,chrome):
        try:
            _plain_ancestors(program)
            if not stat.S_ISREG(_entry(program).st_mode):
                raise Blocked("A regular installed Chrome and Node.js runtime is required.")
        except OSError:
            raise Blocked("The local Chrome or Node.js runtime is unavailable.") from None
    core=_package_copy(scratch)
    return [node,"--no-global-search-paths","--no-addons",script,core/"index.js",chrome]


def _browser_env(scratch):
    env=offline_env(scratch)
    # Chrome treats a profile below its default data directory as the main user profile.
    # Keep private browser data and its temporary automation profile in separate subtrees.
    for key,folder in (("HOME","home"),("USERPROFILE","home"),("LOCALAPPDATA","home/AppData/Local"),
                       ("APPDATA","home/AppData/Roaming"),("TEMP","scratch"),("TMP","scratch")):
        (scratch/folder).mkdir(parents=True,exist_ok=True)
        env[key]=str(scratch/folder)
    env["PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD"]="1"
    return env


def _browser(root,document,cases,screens):
    with tempfile.TemporaryDirectory(dir=root,prefix=".layout-") as tmp:
        scratch=Path(tmp).resolve()
        command=_browser_command(scratch,scratch/"check.cjs")
        (scratch/"view.html").write_bytes(document.encode("utf-8"))
        (scratch/"checks.json").write_bytes(canonical({"cases":cases,"screens":screens}))
        (scratch/"check.cjs").write_bytes((_MODULE_GUARD+_CHECK).encode())
        env=_browser_env(scratch)
        # Include cold Chrome startup and cleanup. The lease still checks STOP every 100 ms.
        process=isolated(command,scratch,env,120)
        if process.returncode==3:
            raise Blocked("The installed Node.js runtime lacks the module hooks required for browser isolation.")
        if process.returncode==2:
            raise Blocked("The isolated offline Chrome interaction check did not complete.")
        if process.returncode:
            raise ValueError("The generated page failed its offline interaction or safety checks.")
        results=json.loads(process.stdout)
        outputs=[]
        for i,row in enumerate(results):
            name=f"layout-{i}.png"
            if row["file"]!=name:
                raise ValueError("Unexpected browser output.")
            outputs.append(emit(root,name,source(scratch,name,(".png",),4<<20).read_bytes()))
    return results,outputs


def _view(n,data,root):
    mockup=DEFAULT
    screens=[[360,720]]
    model=None
    cfg=None
    if n==217:
        document,cases,model=_classifier(data)
        mockup={**DEFAULT,"heading":"Palette labels","accent":"teal"}
    else:
        if n==214:
            desktop=read(root,data.get("desktop"))
            if set(desktop)!={"template","multiplier","offset"}:
                raise ValueError("Use the structured HIVE desktop utility specification.")
            cfg=config(desktop)
        else:
            cfg=config(data)
        if n==213:
            mockup=read(root,data.get("mockup"))
        document=utility_page(cfg,mockup)
        cases=scale_cases(cfg)
        if n==215:
            if source(root,data.get("page"),(".html",),1<<20).read_bytes()!=document.encode("utf-8"):
                raise ValueError("Only a matching HIVE-generated mobile page can enter the local layout test.")
            screens=[]
            for pair in items(data.get("viewports"),2,5):
                w,h=items(pair,2,2)
                view=[number(w,320,1440,integer=True),number(h,610,1440,integer=True)]
                if view in screens:
                    raise ValueError("Each requested viewport must be different.")
                screens.append(view)
        if n==219:
            screens=[[360,720],[960,720]]
    return document,cases,screens,_style(mockup),model,cfg


def _runtime():
    return "WebKitGTK" if sys.platform=="linux" else "Chrome"


def run(n,data,root):
    document,cases,screens,style,model,cfg=_view(n,data,root)
    checks=[]
    parts=[]
    if n in (214,219):
        checks=check_cli(cfg,root)
    if n!=215:
        parts.append(emit(root,"app.html",document))
    if n==219:
        parts.extend([emit(root,"scale.py",cli_source(cfg)),put(root,"scale.json",{"template":"scale",**cfg})])
    if n==217:
        parts.append(put(root,"centroids.json",model))
    if _runtime()=="WebKitGTK":
        from .app_webkit import check_layout
        layout,outputs=check_layout(root,document,screens,style,cfg,data)
    else:
        layout,outputs=_browser(root,document,cases,screens)
    body={"browser":_runtime(),"views":layout,"theme":style["accent"],"cli":checks,"template":"palette" if n==217 else "scale",
          "hardware_tested":False,"battery_read":False,"external_requests":0}
    return report(root,body,*parts,*outputs)


def example(n,root):
    if n==213:
        return {**spec(),"mockup":put(root,"mockup.json",{"heading":"Garden scale","accent":"brick","card_width":316})}
    if n==214:
        return {"desktop":put(root,"desktop.json",spec())}
    if n==215:
        return {**spec(),"page":emit(root,"input.html",utility_page(config(spec()))),"viewports":[[320,640],[720,920],[1200,800]]}
    if n==217:
        return {"samples":[{"color":"#0a73ac","class":"ocean"},{"color":"#276b9a","class":"ocean"},
                           {"color":"#e45332","class":"coral"},{"color":"#eb6730","class":"coral"}],
                "test_swatches":[{"color":"#1363a4","expected":"ocean"},{"color":"#cd7132","expected":"coral"}]}
    if n==219:
        return spec()
    raise ValueError("Unknown mobile view.")


def verify(n,d,b,files,root):
    document,cases,screens,style,model,cfg=_view(n,d,root)
    required=[] if n==215 else ["app.html"]
    if n==219:
        required+=["scale.py","scale.json"]
    if n==217:
        required+=["centroids.json"]
    required+=[f"layout-{i}.png" for i in range(len(screens))]
    if (files!=required or b["browser"]!=_runtime() or len(b["views"])!=len(screens) or b["hardware_tested"]
            or b["battery_read"] or b["external_requests"] or b["theme"]!=style["accent"]
            or b["template"]!=("palette" if n==217 else "scale")):
        return False
    if n!=215 and confined(root,files[0]).read_bytes()!=document.encode("utf-8"):
        return False
    if n==219 and (confined(root,"scale.py").read_bytes()!=cli_source(cfg).encode("utf-8")
                    or read(root,"scale.json")!={"template":"scale",**cfg}):
        return False
    if n in (214,219) and b["cli"]!=[{"value":c["value"],"result":c["expected"]} for c in cases]:
        return False
    if n==217 and read(root,"centroids.json")!=model:
        return False
    for i,(view,(width,height)) in enumerate(zip(b["views"],screens)):
        layout=view["layout"]
        if (view["file"]!=f"layout-{i}.png" or view["requests"] or view["errors"] or layout["overflow"]
                or not layout["label"] or layout["live"]!="polite" or [view["width"],view["height"]]!=[width,height]):
            return False
        screenshot=load(root,view["file"]).convert("RGB")
        if screenshot.size!=(width,height):
            return False
        x,y,w,h=layout["card"]
        if abs(w-min(style["width"],width-32))>1 or abs(x*2+w-width)>1 or y<0 or h<=0:
            return False
        for key in ("field","button"):
            left,top,cw,ch=layout[key]
            if cw<44 or ch<44 or min(left,top)<0 or left+cw>width or top+ch>height:
                return False
        # Sample a solid area of the rendered submit button, away from text and rounded edges.
        expected=_rgb(style["accent"])
        actual=screenshot.getpixel((round(left+7),round(top+ch/2)))
        if math.dist(expected,actual)>3:
            return False
        if ([r["result"] for r in view["checks"]]!=[str(c["expected"]) for c in cases]
                or any(r["latency_ms"]<0 for r in view["checks"])):
            return False
    return True


TOOLS=application_pack(SPECS,run,example,verify)

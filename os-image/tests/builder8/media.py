"""Build the exact read-only medium consumed in one disposable KVM builder."""
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import tarfile
import textwrap

from payload import HX_ARCHIVE, HX_MAX, hx_json, hx_path, hx_payload, hx_require as need, hx_segments

HERE = Path(__file__).resolve().parent
CHECKS = HERE.parents[3]/"genesis-checks-1217"
PINNED = {
    "boot13/boot13-fix3.tar": (92160,"82eee57952f0c9eaf5eaee9a549ca8b6f2bb145402658ba4601a44de79093317",12),
    "runtime13/runtime-a.tar": (42250240,"586c37d7e753d20b660f9dc5250c411e07100340472ccbe3a4a511f98cfa97e2",758),
    "linux-notes13/notes13.tar": (40960,"f86b643e1e23661446b0c476a6c7a2955c5144936f3757737894f18ae29c65f9",6),
    "policy13/policy-a.tar": (1679360,"4601a16bb8e4fc997bfca8af18274df442993572846002f88e680822ec2cbf5b",2),
}
DESK = ("b8-inputs/desktop-f61e3a39.html",768004,"f61e3a39e3531c8949eeb10b747647964b3ceeb43dc64e8105175fefdcd39e02")
PLAN = "7e43425b58ba965bbd331977b623d4350977b28cb40b0836646f7a1a7946ed22"
PARENT = "ec00ca48522a8d205744acd6ec4865c137e8b02cb1557242ad19d4981e9c7cfc"
B7_PROOF = "2a9eb00a7aa1615dc30060027d1223da07280f870a49bdbe6461e233ee82d02e"
SOURCES = ("media.py","build.py","validate.py","payload.py","packages.py","package-plan.json",
           "archive.py","install.py","hexgenie-policy.service","hexgenie-emitter.profile")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def source(path, maximum=1<<20, pin=None):
    st = path.lstat()
    need(path.is_absolute() and path.resolve(strict=True) == path and stat.S_ISREG(st.st_mode)
         and st.st_nlink == 1 and 0 < st.st_size <= maximum and
         not getattr(st,"st_file_attributes",0) & 1024, "unsafe media input")
    data = path.read_bytes()
    need(len(data) == st.st_size and (pin is None or sha(data)==pin), "changed "+path.name)
    return data


def take(name,mode,data,images):
    hx_path(name,mode)
    need(name not in images and len(data) <= 8<<20, "duplicate or large file")
    images[name] = (mode,data)


def read_tar(data,images,n,*,runtime=False):
    count = 0
    with tarfile.open(fileobj=io.BytesIO(data),mode="r:") as tar:
        for entry in tar:
            need(entry.isreg() and not entry.pax_headers and entry.uid==entry.gid==0 and
                 0 <= entry.size <= 12<<20 and entry.type==tarfile.REGTYPE, "invalid supplement")
            if not entry.name.startswith("image/"):
                need(runtime and entry.name.startswith(("proof/","wheels/")),"unexpected archive prefix")
                continue
            with tar.extractfile(entry) as f:
                b = f.read(entry.size+1)
                need(len(b)==entry.size,"short archive entry")
            take(entry.name[6:],entry.mode,b,images)
            count += 1
    need(count==n, "supplement count")


def pack_blobs(blobs):
    return b"".join(len(blob).to_bytes(4,"big")+blob for blob in blobs)


def overlay(images):
    rows = [[name,mode,len(data),sha(data)] for name,(mode,data) in sorted(images.items())]
    raw = pack_blobs([hx_json(rows)]) + b"".join(images[name][1] for name in sorted(images))
    restored, index = hx_payload(raw)
    need(index==sha(hx_json(rows)) and set(restored)==set(images), "overlay round trip")
    return raw,dict(files=len(images),bytes=len(raw),index_sha256=index)


def assemble():
    inputs = {n:source(HERE/n) for n in SOURCES}
    need(sha(inputs["package-plan.json"])==PLAN, "package plan pin")
    images = {}
    for name,(size,pin,count) in PINNED.items():
        data = source(CHECKS/name,size,pin)
        need(len(data)==size,"supplement size")
        read_tar(data,images,count,runtime=name.startswith("runtime13/"))
    name,size,pin = DESK
    take("usr/share/hexgenie-offline/HexGenieOS.html",0o444,source(CHECKS/name,size,pin),images)
    take("etc/systemd/system/hexgenie-policy.service",0o444,inputs["hexgenie-policy.service"],images)
    take("etc/apparmor.d/hexgenie-emitter",0o444,inputs["hexgenie-emitter.profile"],images)
    for name in ("etc/systemd/system/hexgenie-check.service", "usr/libexec/hexgenie-product-probe/guest_emit.py",
                 "usr/libexec/hexgenie-product-probe/image-id","usr/lib/hexgenie-boot13/stamp.py"):
        need(name in images, "boot service not staged")
    raw_overlay, inventory = overlay(images)
    for name in ("payload.py","install.py","archive.py"):
        compile(inputs[name],name,"exec")
    medium = pack_blobs([inputs[name] for name in ("payload.py","package-plan.json","install.py","archive.py")]
                        +[raw_overlay])
    medium += b"\0"*(-len(medium)%512)
    plan,install,writer,raw = hx_segments(medium)
    need(0 < len(medium) <= HX_MAX and install == inputs["install.py"] and writer == inputs["archive.py"] and
         raw == raw_overlay and plan == json.loads(inputs["package-plan.json"]),"medium self-check")
    bindings = dict(parent=PARENT,bootstrap=B7_PROOF,sources={name:sha(data) for name,data in inputs.items()},
                    readonly_sha256=sha(medium),readonly_bytes=len(medium),supplements=PINNED,
                    inventory=inventory,desk_sha256=pin)
    return medium, bindings, plan


LOADER = """
def hx_load(challenge,boot):
    b6_layout()
    with open('/dev/vde','rb') as src:
        block = src.read(HX_SIZE+1)
    b6_require(len(block)==HX_SIZE and hashlib.sha256(block).hexdigest()==HX_HASH,'builder medium')
    n = int.from_bytes(block[:4],'big')
    b6_require(0 < n <= 128000,'program size')
    exec(compile(block[4:4+n],'<locked payload>','exec'),globals())
    hx_run(challenge,boot,block)
"""


def attach(seed,medium):
    """Only the reviewed resolver layout and final guest call site are amended."""
    need(len(medium)%512==0 and 0<len(medium)<=HX_MAX,"source size")
    text = seed["user-data"]
    edits = [
        ('"vdd": (1, B6_BYTES)}','"vdd": (1, B6_BYTES), "vde": (1, '+str(len(medium))+'), "vdf": (0, '+str(HX_ARCHIVE)+')}'),
        ('if name in ("vdc", "vdd"):', 'if name in ("vdc", "vdd", "vde", "vdf"):'),
        ("     b7_run(msg['challenge'],msg['boot_id'])\n", "     hx_load(msg['challenge'],msg['boot_id'])\n"),
        ("\n    b6_checkpoint('layout')\n    b6_layout()\n    guest()\n    HX_UNPACK\n",
         "\n"+textwrap.indent(LOADER.replace("HX_SIZE",str(len(medium))).replace("HX_HASH",repr(sha(medium))),"    ")
         +"\n    b6_checkpoint('layout')\n    b6_layout()\n    guest()\n    HX_UNPACK\n")]
    for old,new in edits:
        need(text.count(old)==1,"unknown seed structure")
        text=text.replace(old,new)
    need(text.isascii() and len(text)<128000,"large seed")
    script=textwrap.dedent(text.split("<<'HX_UNPACK'\n")[1].split("\n    HX_UNPACK\n")[0])
    compile(script,"<NoCloud:builder8>","exec")
    return dict(seed,**{"user-data":text})

"""Host-side readback. No system commands or image extraction."""
import base64
import hashlib
import io
import json
import re
import zlib

from payload import HX_ARCHIVE, hx_json, hx_require as need

MIB = 1<<20
STAGES = ["plan","mirror","preflight","install","audit","done"]


def digest(value):
    return type(value) is str and re.fullmatch("[a-f0-9]{64}",value) and value!="0"*64


def bounded(value,low,high):
    return type(value) is int and low<=value<=high


def stage(raw,name):
    need(type(raw) is bytes and len(raw)<=4194304,"serial length")
    key = b"HX_BUILD_"+name.encode("ascii")+b":"
    m = re.search(rb"(?m)^"+key+rb"([A-Za-z0-9+/=]{4,3200})\r?\n",raw)
    need(raw.count(key)==1 and m,"stage missing or duplicate "+name)
    data = base64.b64decode(m[1],validate=True)
    doc = json.loads(data)
    need(type(doc) is dict and hx_json(doc)==data and base64.b64encode(data)==m[1],"noncanonical stage")
    return doc


def check_bootstrap(raw,proof,witness,boot):
    # Unlike B7 standalone, retain the checked root only until HX_BUILD_RESULT.
    row = proof.decode(raw)
    need(row["challenge"]==witness["challenge"] and row["boot_id"]==boot
         and row["ok"] is True and row["status"]=="base-installed-verified"
         and row["target_removed"] is False and row["cleaned"] is True
         and row["installed_sha256"]==row["expected_sha256"]==witness["package_sha256"]
         and row["archives_sha256"]==witness["archives_sha256"]
         and row["count"]==78 and row["md5"]["pkgs"]==78 and row["md5"]["nomd5"]==0
         and row["md5"]["files"]==3900 and row["md5"]["bytes"]==119540552
         and row["keyring_sha256"]=="506b815cbb32d9b6066b4a2aa524071e071761e7e7f68c3ac74f3061ba852017"
         and proof.stage_names(raw)==proof.STAGES and all(digest(row[k]) for k in
             ("usr_tree_sha256","log_sha256","archives_sha256")),"unverified minbase")
    limits,install = row["limits"], row["debootstrap"]
    need(limits["namespaces"]==["mnt","pid","ipc","uts","net"] and limits["caps_dropped"]>=25
         and limits["mem_kb"]>=5200000 and limits["free_before"]>=1200000000
         and bounded(install["rc"],0,0) and 0<install["wall"]<=425 and digest(install["stdout_sha256"])
         and install["stdout_bytes"]>0 and row["log_bytes"]>0,"bootstrap limits")
    return row


def check_packages(raw,plan):
    doc = stage(raw,"PACKAGES")
    stages = re.findall(rb"(?m)^HX_B8_STAGE:([a-z]+)\r?\n",raw)
    need(stages==[s.encode() for s in STAGES] and raw.count(b"HX_B8_STAGE:")==len(STAGES)
         and doc["stages"]==STAGES[:-1] and b"HX_B7_DIAG:" not in raw,"package stages")
    delta = b"".join((r["name"]+"\0"+r["version"]+"\0"+r["sha256"]+"\n").encode("ascii")
                    for r in sorted(plan["install"],key=lambda r:r["name"]))
    need(doc["ok"] is True and doc["status"]=="target-installed-verified"
         and doc["target_sha256"]==doc["installed_sha256"]==plan["target_sha256"]
         and doc["delta_sha256"]==hashlib.sha256(delta).hexdigest()
         and doc["counts"]==dict(base=78,install=40,target=111,upgraded=7)
         and doc["payload_files"]==len(plan["payload"])==29
         and digest(doc["usr_tree_sha256"]) and digest(doc["archives_sha256"]),"package identity")
    kernel = plan["payload"]["/boot/vmlinuz-"+plan["kernel"]]
    initrd = doc["initrd"]
    need(doc["kernel"]==plan["kernel"] and doc["vmlinuz"]==dict(size=kernel["size"],sha256=kernel["sha256"])
         and initrd["modules"]==["virtio_blk","ext4"] and initrd["compress"]=="gzip"
         and digest(initrd["sha256"]) and bounded(initrd["size"],MIB,160*MIB) and initrd["entries"]>0,
         "kernel or initramfs")
    checks,apt=doc["md5"],doc["apt"]
    need(bounded(apt["rc"],0,0) and apt["out_bytes"]>0 and digest(apt["out_sha256"])
         and 0<apt["wall"]<=doc["elapsed"]<=720 and not {"lowdisk","timeout"}.intersection(apt["flags"])
         and checks["pkgs"]+checks["nomd5"]==111 and checks["pkgs"]>=95 and
         checks["files"]>3900 and checks["bytes"]>119540552,"package integrity")
    if "smoke" in doc:
        need(doc["smoke"]["python"]=="py 3.13 sqlite 3.46.1","wrong SQL runtime")
    return doc


def check_result(raw,witness,boot):
    result = stage(raw,"RESULT")
    need(result["challenge"]==witness["challenge"] and result["boot_id"]==boot
         and result["source"]==witness["inputs"]["readonly_sha256"]
         and result["ok"] is True and result["stage"]=="complete" and result["cleaned"] is True
         and "error" not in result, "build incomplete")
    projected = result["payload"].copy()
    need(type(projected.pop("assigned_on_boot")) is bool
         and hx_json(projected)==hx_json(witness["inputs"]["inventory"]),"wrong overlay")
    return result


def dimensions(row, kernel):
    need(set(row)=={"kernel_bytes","kernel_sha256","initrd_bytes","initrd_sha256",
                    "newc_bytes","newc_sha256","entries"}
         and bounded(row["kernel_bytes"],1024,32*MIB-1) and bounded(row["initrd_bytes"],1024,480*MIB-1)
         and bounded(row["newc_bytes"],1024,1024*MIB-1) and bounded(row["entries"],100,200000)
         and row["kernel_sha256"]==kernel["sha256"] and row["kernel_bytes"]==kernel["size"]
         and digest(row["initrd_sha256"]) and digest(row["newc_sha256"]), "output layout")


def compare_stream(stream,row,kernel):
    """Hash the complete transfer disk, both segments and bounded gzip contents. No unpacking."""
    dimensions(row,kernel)
    need(stream.seek(0,2)==HX_ARCHIVE,"sink extent")
    stream.seek(0)
    h = hashlib.sha256()
    payload = hashlib.sha256()
    def part(length):
        while length:
            data = stream.read(min(length,MIB))
            need(data and len(data)<=length,"truncated transfer")
            h.update(data)
            length -= len(data)
            yield data
    kernel_data = b"".join(part(row["kernel_bytes"]))
    need(hashlib.sha256(kernel_data).hexdigest()==kernel["sha256"],"kernel readback")
    payload.update(kernel_data)
    size, packed, unpacked = 0,hashlib.sha256(),hashlib.sha256()
    archive = zlib.decompressobj(16+zlib.MAX_WBITS)
    for chunk in part(row["initrd_bytes"]):
        payload.update(chunk)
        packed.update(chunk)
        while chunk:
            need(not archive.eof,"extra gzip member")
            data = archive.decompress(chunk,MIB)
            need(len(data)>0 or archive.unconsumed_tail!=chunk,"stalled gzip")
            size += len(data)
            need(size<=row["newc_bytes"] and not archive.unused_data,"declared size")
            unpacked.update(data)
            chunk = archive.unconsumed_tail
    need(archive.eof and not archive.unused_data and size==row["newc_bytes"]
         and unpacked.hexdigest()==row["newc_sha256"]
         and packed.hexdigest()==row["initrd_sha256"],"archive readback")
    for chunk in part(HX_ARCHIVE-stream.tell()):
        need(chunk.count(0)==len(chunk),"unaccounted output")
    return dict(disk_sha256=h.hexdigest(),media_sha256=payload.hexdigest(),verified_bytes=size)


def export(stream,destination,row):
    """Write only the two verified artifacts. The destination must be a fresh directory."""
    destination.mkdir(mode=0o700)
    need(destination.resolve(strict=True)==destination,"changed output directory")
    stream.seek(0)
    for key,name in (("kernel","vmlinuz"),("initrd","root.cpio.gz")):
        path = destination/name
        left = row[key+"_bytes"]
        with path.open("xb") as f:
            while left:
                data = stream.read(min(MIB,left))
                need(data and f.write(data)==len(data), "short export")
                left -= len(data)
        with path.open("rb") as f:
            need(hashlib.file_digest(f,"sha256").hexdigest()==row[key+"_sha256"],"export readback")

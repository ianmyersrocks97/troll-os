"""Run the pinned Debian FFmpeg binaries in a disposable WSL2 directory against the Windows driver.
This tests a bridge on the build host. It provides no evidence of bare-metal Linux driver support.
"""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile

HERE=Path(__file__).resolve().parent
IMAGES=HERE.parents[1]/"os-image"
BASE="9dd0a1e9154ecd0e943992a86ca0931289581fdc25a62b5101def028c3c66bce"
LOCK="c5aa9fde19e7a7c56285d78127b932620c6ef70196e3fcf1b614d402dbd0721a"


def need(test,reason):
    if not test:
        raise RuntimeError(reason)


def emit(action,**detail):
    print(json.dumps(dict(action=action,**detail)),flush=True)


def checked(path,digest):
    need(path.is_file() and path.resolve()==path,"Require a plain, pinned archive")
    value=path.read_bytes()
    need(hashlib.sha256(value).hexdigest()==digest, "Archive changed "+path.name)
    return value


def library(member):
    p=Path(member)
    if p.parent.as_posix() not in {"usr/lib/x86_64-linux-gnu","lib/x86_64-linux-gnu",
                                   "usr/lib/x86_64-linux-gnu/blas","usr/lib/x86_64-linux-gnu/lapack",
                                   "usr/lib/x86_64-linux-gnu/pulseaudio"}:
        return False
    return bool(re.fullmatch(r"[\w+.-]+\.so[0-9.]*",p.name))


def prepare(folder):
    import common
    import trixie_pins as pins
    from test_archive import parse as parse_cpio
    doc=json.loads(common.LOCK.read_bytes())
    pins.check_lock(doc)
    need(doc["lock_sha256"]==LOCK and doc["base_plan_sha256"]==common.sha256_file(common.BASE_PLAN),"Wrong inputs")
    signers,digest,_,_,blob=pins.verify_release()
    need(digest==doc["components"]["main"]["sha256"],"Unrecognized index")
    rows=pins.parse_index(blob)
    pkgs={p["name"]:p for p in doc["packages"]}
    base=pins.base_versions()
    names,_=pins.resolve({k:v for k,v in rows.items() if k in pkgs or k in base},base,["ffmpeg"])
    need(set(names)<=set(pkgs) and "ffmpeg" in names,"Unpinned dependency")
    for name in names:
        need(rows[name]["SHA256"]==pkgs[name]["sha256"],"Lock differs from signed metadata")
    del rows,blob
    emit("verified_inputs",stock_lock=LOCK,initrd=BASE,signature_count=len(signers),
         count=len(names),deb_bytes=sum(pkgs[n]["size"] for n in names),ffmpeg_deb=pkgs["ffmpeg"]["sha256"])
    libs=folder/"lib"
    libs.mkdir()
    def save(name,content,target=None):
        path=libs/Path(name).name
        if target is not None:
            # No absolute or directory targets from the archive are followed.
            link=Path(target).name
            need(library("usr/lib/x86_64-linux-gnu/"+link),"Unexpected library target")
            if link!=path.name:
                path.symlink_to(link)
        else:
            with path.open("xb") as f:
                f.write(content)
            path.chmod(0o500)
    members=parse_cpio(gzip.decompress(checked(common.BUILDER8/"root.cpio.gz",BASE)))
    for x in members:
        if library(x["name"]):
            if stat.S_ISREG(x["mode"]) and x["size"]:
                save(x["name"],x["data"])
            if stat.S_ISLNK(x["mode"]):
                save(x["name"],None,x["data"].decode())
    del members
    loader=libs/"ld-linux-x86-64.so.2"
    need(loader.is_file(),"Missing Debian loader")
    for n,name in enumerate(names,1):
        if n%50==0:
            emit("unpacked",archives=n-1)
        p=pkgs[name]
        # Only copy the exact binary/library members. No post-installation code is run.
        blob=checked(common.DEBS/pins.deb_name(p),p["sha256"])
        unpack=subprocess.run(["/usr/bin/dpkg-deb","--fsys-tarfile","-"],input=blob,
                              stdout=subprocess.PIPE,check=True,timeout=90)
        import io
        with tarfile.open(mode="r:",fileobj=io.BytesIO(unpack.stdout)) as tf:
            for m in tf:
                path=Path(m.name)
                if path.as_posix() in ("usr/bin/ffmpeg","usr/bin/ffprobe") and name=="ffmpeg" and m.isfile():
                    exe=folder/(path.name+".elf")
                    with exe.open("xb") as f:
                        f.write(tf.extractfile(m).read())
                    exe.chmod(0o500)
                if library(m.name):
                    if m.isfile():
                        save(m.name,tf.extractfile(m).read())
                    if m.issym():
                        save(m.name,None,m.linkname)
    hashes={}
    for name in ("ffmpeg","ffprobe"):
        exe=folder/(name+".elf")
        hashes[name]=hashlib.sha256(exe.read_bytes()).hexdigest()
        args=[str(loader),"--inhibit-cache","--library-path",str(libs)+":/usr/lib/wsl/lib"]
        proc=subprocess.run([*args,"--list",str(exe)],capture_output=True,text=True)
        if proc.returncode or "not found" in proc.stdout:
            diag=subprocess.run([*args[:-1],str(exe)],env={**os.environ,"LD_TRACE_LOADED_OBJECTS":"1"},
                                capture_output=True,text=True,timeout=12)
            missing=[x.split()[0] for x in diag.stdout.splitlines() if "not found" in x]
            emit("linkage_failed",missing=missing,stderr=proc.stderr[:320].replace(str(folder),"<temp>"))
            raise RuntimeError("Unresolved Debian dependencies")
        external=[s.split()[0] for s in proc.stdout.splitlines() if " => /" in s and str(libs) not in s]
        need(not external,"Unstaged dependencies "+str(external))
        script=folder/name
        script.write_text("#!/bin/sh\nexec "+" ".join(args+[str(exe)])+' "$@"\n')
        script.chmod(0o500)
    emit("linkage",elf_sha256=hashes,debian_lib_files=len(list(libs.iterdir())))
    return folder


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--nvenc",action="store_true")
    p.add_argument("--profiles",action="store_true",help="Also exercise four 10-bit camera profiles with the same binary")
    p.add_argument("--ingest",type=Path,help="Instead test import of a directory created with profile_probe.py --keep")
    p.add_argument("--manifest-sha256")
    p.add_argument("--avc-mov",action="store_true",help="Check MOV tags. Use with --ingest or generate a CPU source.")
    opt=p.parse_args()
    if bool(opt.ingest)!=bool(opt.manifest_sha256) or (opt.ingest and opt.profiles):
        p.error("Use --ingest with --manifest-sha256 and without --profiles")
    if opt.avc_mov and (opt.profiles or opt.nvenc):
        p.error("--avc-mov is CPU only")
    if opt.profiles and not opt.nvenc:
        p.error("Camera profiles require --nvenc")
    need(sys.platform=="linux" and os.getuid()!=0 and "microsoft" in os.uname().release.lower()
         and Path.home()==Path("/home/hexgenie") and os.environ.get("WSL_DISTRO_NAME")=="hexgenie"
         and sys.flags.isolated and sys.dont_write_bytecode and __debug__,"Use the dedicated WSL2 account with -IB")
    os.nice(12)
    mem=int(re.search(r"MemAvailable:\s*(\d+)",Path("/proc/meminfo").read_text())[1])
    need(mem>8_000_000 and shutil.disk_usage("/dev/shm").free>3_000_000_000,"Insufficient lab RAM")
    sys.path[:0]=map(str,(HERE,IMAGES/"debian13_desktop",IMAGES/"tests/builder8"))
    import media_probe,profile_probe
    with tempfile.TemporaryDirectory(prefix="hx-av-",dir="/dev/shm") as td:
        os.environ.clear()
        tempfile.tempdir=td
        os.environ.update(HOME=td,LANG="C",TMPDIR=td,PATH="/usr/bin:/bin:/usr/lib/wsl/lib",
                          CUDA_CACHE_PATH=td+"/cuda",XDG_CACHE_HOME=td+"/cache")
        emit("wsl_bridge",kernel=os.uname().release,dxg=Path("/dev/dxg").exists(),
             linux_nvidia_device=Path("/dev/nvidia0").exists())
        folder=prepare(Path(td))
        os.environ["PATH"]=td+":"+os.environ["PATH"]
        if opt.nvenc:
            device=profile_probe.free()
            emit("wsl_gpu",gpu=device,driver=media_probe.run("nvidia-smi","--query-gpu=driver_version",
                                                            "--format=csv,noheader").strip())
        if opt.avc_mov:
            import mov_probe
            result=mov_probe.exercise(opt.ingest.absolute() if opt.ingest else None,opt.manifest_sha256)
            emit("avc_mov",**result)
            ok=result["usable_local_remux"]
        elif opt.ingest:
            import ingest_probe
            result=ingest_probe.exercise(opt.ingest.absolute(),opt.manifest_sha256,opt.nvenc)
            emit("ingest",**result)
            ok=result["cpu_pass"] and result["cuda_pass"] is not False
        else:
            result=media_probe.exercise(folder,gpu=opt.nvenc,seconds=2)
            emit("ffmpeg",**result)
            ok=all(r["result"]=="PASS" for r in result["results"].values())
        if opt.profiles:
            import contextlib,io,time
            for codec in ("h264_nvenc","hevc_nvenc"):
                helptext=media_probe.run("ffmpeg","-hide_banner","-h","encoder="+codec)
                emit("supported_formats",encoder=codec,
                     formats=[line.strip()[:360] for line in helptext.splitlines() if "Supported pixel formats:" in line])
            time.sleep(4)
            buf=io.StringIO()
            try:
                with contextlib.redirect_stdout(buf):
                    rc=profile_probe.main()
                emit("profiles",rc=rc,result=json.loads(buf.getvalue()))
                ok=ok and not rc
            except SystemExit:
                emit("profiles",status="Skipped due to resource limits")
                ok=False
    emit("temp_removed",removed=not Path(td).exists())
    return 0 if ok else 1


if __name__=="__main__":
    raise SystemExit(main())

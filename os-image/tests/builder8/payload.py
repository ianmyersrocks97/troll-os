"""Verified, bounded image overlay. Runs only inside the disposable builder, or in synthetic tests."""
from hashlib import sha256
from pathlib import Path
import json
import os
import re
import stat

HX_ROOTS = (
    "usr/lib/hexgenie/", "usr/lib/hexgenie-runtime13/", "usr/lib/hexgenie-linux-notes13/",
    "usr/lib/hexgenie-boot13/", "usr/libexec/hexgenie-product-probe/",
    "usr/share/hexgenie-offline/",
)
HX_FIXED = frozenset((
    "usr/sbin/apparmor_parser", "usr/share/doc/apparmor/copyright",
    "etc/systemd/system/hexgenie-check.service", "etc/systemd/system/hexgenie-emitter.service",
    "etc/systemd/system/hexgenie-policy.service", "etc/apparmor.d/hexgenie-emitter",
))
HX_MAX = 64 << 20
HX_ARCHIVE = 512 << 20


def hx_require(condition, why):
    if not condition:
        raise ValueError(why)


def hx_json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def hx_path(name, mode):
    hx_require(type(name) is str and re.fullmatch("[a-zA-Z0-9.+_/-]{1,250}", name)
               and all(x not in ("",".","..") for x in name.split("/")), "overlay path")
    permitted = (name in HX_FIXED or name.startswith(HX_ROOTS)
                 or re.fullmatch("usr/share/applications/hexgenie-[A-Za-z0-9_-]+[.]desktop",name)
                 or re.fullmatch("usr/lib/systemd/user/hexgenie-[A-Za-z0-9_-]+[.]service",name))
    hx_require(permitted and type(mode) is int and
               mode == (0o555 if name == "usr/sbin/apparmor_parser" else 0o444), "overlay target")


def hx_payload(raw):
    """One length-prefixed index in file order. It accounts for every unpadded byte."""
    hx_require(4 < len(raw) <= HX_MAX, "overlay size")
    n = int.from_bytes(raw[:4],"big")
    hx_require(1 <= n <= 256000 and n+4 <= len(raw), "overlay index")
    rows = json.loads(raw[4:4+n])
    hx_require(type(rows) is list and 0 < len(rows) <= 1024 and hx_json(rows) == raw[4:4+n],
               "overlay index bytes")
    cursor = 4 + n
    previous = ""
    images = {}
    for row in rows:
        hx_require(type(row) is list and len(row) == 4,"overlay fields")
        name, mode, length, digest = row
        hx_path(name, mode)
        hx_require(name > previous and type(length) is int and 0 <= length <= 8 << 20
                   and cursor+length <= len(raw), "overlay order or size")
        previous = name
        data = memoryview(raw)[cursor:cursor+length]
        hx_require(sha256(data).hexdigest() == digest, "overlay bytes")
        images[name] = (mode,data,digest)
        cursor += length
    hx_require(cursor == len(raw), "overlay padding")
    return images, sha256(hx_json(rows)).hexdigest()


def hx_dir(root, relative, create=False):
    location = root
    for part in relative.split("/"):
        location /= part
        if create and not os.path.lexists(location):
            location.mkdir(mode=0o755)
        info = location.lstat()
        hx_require(stat.S_ISDIR(info.st_mode) and not info.st_mode & 0o022 and
                   info.st_uid == os.getuid() and info.st_dev == root.stat().st_dev, "overlay directory")
    return location


def hx_provision(root):
    """Remove only Debian systemd's empty root provisioning directory inside the disposable target."""
    if not os.path.lexists(root/"root"):
        return
    parent = hx_dir(root,"root")
    flags = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_RDONLY
    fd = os.open(parent,flags)
    try:
        top = os.fstat(fd)
        hx_require(os.path.samestat(top,parent.lstat()) and top.st_dev == root.stat().st_dev
                   and top.st_uid == os.getuid(),"provisioning parent")
        try:
            slot = os.stat(".ssh",dir_fd=fd,follow_symlinks=False)
        except FileNotFoundError:
            return
        hx_require(stat.S_ISDIR(slot.st_mode) and stat.S_IMODE(slot.st_mode) == 0o700
                   and slot.st_uid == os.getuid() and slot.st_gid == os.getgid()
                   and slot.st_dev == top.st_dev,"provisioning type")
        # rmdir is atomic and cannot follow symlinks or remove any entries, even hidden ones.
        try:
            os.rmdir(".ssh",dir_fd=fd)
        except OSError:
            raise ValueError("provisioning directory not empty or unavailable") from None
    finally:
        os.close(fd)


def hx_pristine(root):
    hx_provision(root)
    # Debian can create a transient builder machine-id during systemd postinst.
    # Ship an empty file so systemd assigns a fresh identity to each RAM root.
    path = hx_dir(root,"etc")/"machine-id"
    if not os.path.lexists(path):
        return False
    info = path.lstat()
    hx_require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= 64
               and info.st_uid == os.getuid(), "machine identity type")
    hx_require(re.fullmatch(rb"(?:(?:[0-9a-f]{32}|uninitialized)\n?)?",path.read_bytes()), "machine identity")
    path.unlink()
    with path.open("xb") as out:
        os.fchmod(out.fileno(),0o444)
    return True


def hx_project(root, raw):
    hx_require(root.is_absolute() and root.resolve(strict=True) == root
               and root.is_dir() and root.stat().st_uid == os.getuid(), "projection root")
    images,index = hx_payload(raw)
    hx_require(HX_FIXED <= images.keys(), "missing policy or boot unit")
    for name in HX_ROOTS:
        hx_require(any(p.startswith(name) for p in images) and not os.path.lexists(root/name.rstrip("/")),
                   "absent or occupied application root")
    reset = hx_pristine(root)
    private = set()
    for name,(mode,data,_) in images.items():
        parent,filename = name.rsplit("/",1)
        directory = hx_dir(root,parent,create=True)
        with (directory/filename).open("xb") as out:
            hx_require(out.write(data) == len(data),"projection write")
            os.fchmod(out.fileno(),mode)
        if name.startswith(HX_ROOTS):
            while (parent+"/").startswith(HX_ROOTS):
                private.add(parent)
                parent = parent.rsplit("/",1)[0]
    for path in sorted(private,reverse=True):
        hx_dir(root,path).chmod(0o555)
    for name,(mode,data,digest) in images.items():
        parent, filename = name.rsplit("/",1)
        path = hx_dir(root,parent)/filename
        st = path.lstat()
        hx_require(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and st.st_size == len(data) and
                   stat.S_IMODE(st.st_mode) == mode and st.st_uid == os.getuid()
                   and sha256(path.read_bytes()).hexdigest() == digest,"projection readback")
    return dict(files=len(images),index_sha256=index,bytes=len(raw),assigned_on_boot=reset)


def hx_output(plan, root, export):
    """Only the new fixed-size last virtio disk. No paths come from the package plan."""
    b6_layout()
    dest = Path("/dev/vdf")
    flags = os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC
    with os.fdopen(os.open(dest,flags),"r+b",buffering=0) as disk:
        st = os.fstat(disk.fileno())
        hx_require(stat.S_ISBLK(st.st_mode) and os.path.samestat(st,dest.lstat())
                   and disk.seek(0,os.SEEK_END) == HX_ARCHIVE,"output device")
        disk.seek(0)
        for _ in range(HX_ARCHIVE >> 20):
            block = disk.read(1<<20)
            hx_require(len(block) == 1<<20 and block.count(0) == len(block),"output occupied")
        record = export(root,plan,disk)
        os.fsync(disk.fileno())
        disk.seek(0)
        for key in ("kernel","initrd"):
            h = sha256()
            left = record[key+"_bytes"]
            while left:
                chunk = disk.read(min(left,1<<20))
                hx_require(0 < len(chunk) <= left,"short output read")
                h.update(chunk)
                left -= len(chunk)
            hx_require(h.hexdigest()==record[key+"_sha256"],"output readback")
    b6_layout()
    return record


def hx_finish(note, result):
    """Serialise each small record separately. The outer receipt requires all of them."""
    import base64
    raw = hx_json(result)
    hx_require(0 < len(raw) <= 2350, "oversize stage evidence")
    b7_serial(b"\nHX_BUILD_"+note.encode()+b":" + base64.b64encode(raw)+b"\n")


def hx_run(challenge,boot,source):
    """Invoked once after resolver proof. The previous guest supplies b6_* and b7_*."""
    status = dict(challenge=challenge, boot_id=boot, source=sha256(source).hexdigest(),
                  ok=False, stage="base", cleaned=False)
    try:
        installed = b7_run(challenge,boot,keep=True)
        hx_require(installed["ok"] and not installed["target_removed"],"base")
        status["stage"] = "install"
        plan, code, writer, overlay = hx_segments(source)
        # Use the installer's globals for inherited rlimits. The newc exporter is independent.
        exec(compile(code,"<locked installer>","exec"),globals())
        archive = {}
        exec(compile(writer,"<locked exporter>","exec"),archive)
        outcome = b8_install(plan)
        hx_require(outcome["ok"] is True, "install")
        hx_finish("PACKAGES",outcome)
        status["stage"] = "overlay"
        root = Path(B7_STATE["target"])
        hx_require(root == B6_ROOT/B7_DIR/"target", "wrong directory")
        b7_layout(final=True)
        status["payload"] = hx_project(root,overlay)
        status["stage"] = "archive"
        status["image"] = hx_output(plan,root,archive["b8_archive"])
        status.update(ok=True,stage="complete")
    except Exception as error:
        status["error"] = re.sub(r"[^a-zA-Z0-9 _.-]","?",str(error))[:70]
        status["detail"] = re.sub(r"[^\x20-\x7e]","?",str(getattr(error,"detail","") or ""))[:240]
        status["kind"] = type(error).__name__[:40]
        import traceback
        status["lines"] = [(t.name[:36],t.lineno) for t in traceback.extract_tb(error.__traceback__)[-5:]]
    finally:
        try:
            b7_layout(final=True)
            status["cleaned"] = b7_finish(B6_ROOT,False)
            b7_layout(final=True)
        except Exception:
            status.update(ok=False,stage="cleanup")
    hx_finish("RESULT",status)


def hx_segments(raw):
    # The full medium was authenticated in the tiny loader, before any statement on it ran.
    data = []
    pos = 0
    for n in (128000,1048576,128000,128000,HX_MAX):
        length = int.from_bytes(raw[pos:pos+4],"big")
        pos += 4
        hx_require(0 < length <= n and pos+length <= len(raw), "medium segment")
        data.append(raw[pos:pos+length])
        pos += length
    hx_require(len(raw)-pos < 512 and not any(raw[pos:]), "medium tail")
    return json.loads(data[1]),data[2],data[3],data[4]

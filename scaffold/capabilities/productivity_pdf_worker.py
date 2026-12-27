"""One-shot, resource-limited PDF parser. No arguments, paths or commands from the client.

The host sends bytes only after the restricted child signals readiness. Windows
uses a restricted low-integrity process and a narrower parser thread in a Job. Debian
uses a Landlock scratch directory plus read-only runtime dependencies, no new
privileges, seccomp and pinned Poppler / qpdf commands. A missing guard fails closed.
"""
from __future__ import annotations

from base64 import b64decode, b64encode
import ctypes
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
_LIMIT = 8 << 20
_WIRE = 24 << 20
_TOOLS = {name: "/usr/bin/" + name for name in ("qpdf", "pdftotext", "pdfimages")}
_RUNTIME = ("/usr/lib/x86_64-linux-gnu", "/usr/share/poppler", "/usr/share/fonts",
            "/etc/fonts", "/etc/ld.so.cache", "/dev/null")
_REJECT = re.compile(
    rb"/(?:JavaScript|JS|OpenAction|AA|Launch|EmbeddedFiles?|XFA|RichMedia|SubmitForm|GoToR|URI|ObjStm|"
    rb"Encrypt|Filespec|ImportData|Sound|Movie|Rendition|Collection|EF|FDecodeParms|FFilter|XRefStm|Prev|Perms|Sig)\b"
    rb"|/[^\x00-\x20()<>\[\]{}/%]*#[0-9a-fA-F]{2}")


def need(condition):
    if not condition:
        raise ValueError("PDF outside the admitted static subset")


def packed(raw):
    need(0 < len(raw) <= _LIMIT)
    return b64encode(raw).decode("ascii")


def decode_pdf(value):
    raw = b64decode(value, validate=True)
    need(0 < len(raw) <= _LIMIT and raw.startswith(b"%PDF-") and raw.rstrip().endswith(b"%%EOF")
         and not _REJECT.search(raw))
    return raw


def _verify_denial(path=__file__):
    # A real read check, before any document enters the interpreter.
    try:
        handle = os.open(path, os.O_RDONLY)
    except PermissionError:
        return
    os.close(handle)
    raise RuntimeError("External file reads are available")


def _windows_process():
    """Check the primary process token itself before loading the PDF packages."""
    from ctypes import wintypes as wt

    class Sid(ctypes.Structure):
        _fields_ = [("sid", ctypes.c_void_p), ("flags", wt.DWORD)]

    class Limited(ctypes.Structure):
        _fields_ = [("count", wt.DWORD), ("groups", Sid * 5)]

    api = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = wt.HANDLE
    kernel.CloseHandle.argtypes = [wt.HANDLE]
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.IsProcessInJob.argtypes = [wt.HANDLE, wt.HANDLE, ctypes.POINTER(wt.BOOL)]
    kernel.GetProcessMitigationPolicy.argtypes = [wt.HANDLE, wt.DWORD, ctypes.c_void_p, ctypes.c_size_t]
    api.IsTokenRestricted.argtypes = [wt.HANDLE]
    api.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(wt.LPWSTR)]
    api.GetTokenInformation.argtypes = [wt.HANDLE, wt.DWORD, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD)]
    process, job, policy = kernel.GetCurrentProcess(), wt.BOOL(), wt.DWORD()
    need(kernel.IsProcessInJob(process, None, ctypes.byref(job)) and job.value)
    need(kernel.GetProcessMitigationPolicy(process, 13, ctypes.byref(policy), ctypes.sizeof(policy))
         and policy.value & 1)  # No child processes
    original = wt.HANDLE(int(os.environ.pop("HIVE_PDF_LIMIT")))
    actual = wt.HANDLE(-4)  # GetCurrentProcessToken query-only pseudo-handle, Windows 8+.

    def info(kind, token=actual):
        data, length = ctypes.create_string_buffer(4096), wt.DWORD()
        need(api.GetTokenInformation(token, kind, data, len(data), ctypes.byref(length)))
        need(4 <= length.value <= len(data))
        return data

    def label(sid):
        name = wt.LPWSTR()
        need(api.ConvertSidToStringSidW(sid, ctypes.byref(name)))
        try:
            return name.value
        finally:
            kernel.LocalFree(name)

    try:
        # CreateProcessAsUserW can clone its primary token. Validate the actual
        # process independently and require the same logon and limiting SIDs.
        need(info(10).raw[8:16] == info(10, original).raw[8:16])
        need(api.IsTokenRestricted(actual) and api.IsTokenRestricted(original))
        need(wt.DWORD.from_buffer(info(8)).value == 1)  # TokenPrimary
        integrity = info(25)
        need(label(Sid.from_buffer(integrity).sid) == "S-1-16-4096")
        groups = Limited.from_buffer(info(11))
        need(groups.count == 5)
        names = {label(entry.sid) for entry in groups.groups}
        expected = {"S-1-0-0", "S-1-1-0", "S-1-5-12", "S-1-5-32-545"}
        need(expected <= names and len(names) == 5 and next(iter(names - expected)).startswith("S-1-5-21-"))
        # DISABLE_MAX_PRIVILEGE may preserve SeChangeNotifyPrivilege for directory traversal.
        supplied = Limited.from_buffer(info(11, original))
        need(supplied.count == 5 and names == {label(entry.sid) for entry in supplied.groups})
        privileges = info(3)
        count = wt.DWORD.from_buffer(privileges).value
        need(count <= 1)
        if count:
            need(ctypes.c_int64.from_buffer_copy(privileges, 4).value == 23)  # SE_CHANGE_NOTIFY_PRIVILEGE
        _verify_denial(Path(__file__).parent.parent / "owner-only")
        return original
    except BaseException:
        kernel.CloseHandle(original)
        raise


def _windows():
    original = _windows_process()
    from ctypes import wintypes as wt
    from PIL import Image, JpegImagePlugin, PngImagePlugin
    from pypdf import PdfReader, PdfWriter
    import pypdf.generic
    import pypdf.filters
    import codecs

    # Warm known codecs before removing filesystem access. No dynamic plugins
    # are loaded from a document. Unknown formats or missing imports are refused.
    for encoding in ("utf-8", "utf-16", "utf-16-be", "utf-16-le", "latin1", "cp1252", "charmap", "ascii"):
        codecs.lookup(encoding)
    Image.MAX_IMAGE_PIXELS = 12_000_000
    temp = BytesIO()
    Image.new("RGB", (4, 4)).save(temp, "JPEG")
    temp.seek(0)
    Image.open(temp).save(BytesIO(), "PNG")
    # pypdf loads its image adapter lazily. Resolve it against a generated
    # fixture before lockdown so the parser never needs to reopen its package.
    sample = BytesIO()
    Image.new("RGB", (4, 4)).save(sample, "PDF")
    need(PdfReader(BytesIO(sample.getvalue()), strict=True).pages[0].images[0].image.size == (4, 4))
    page = PdfWriter()
    page.add_blank_page(612, 792)
    temp = BytesIO()
    page.write(temp)
    PdfReader(BytesIO(temp.getvalue()), strict=True).pages[0].extract_text()


    class SidAndAttributes(ctypes.Structure):
        _fields_ = [("sid", ctypes.c_void_p), ("attributes", wt.DWORD)]

    api = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = wt.HANDLE
    kernel.CloseHandle.argtypes = [wt.HANDLE]
    api.CreateWellKnownSid.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(wt.DWORD)]
    api.CreateRestrictedToken.argtypes = [wt.HANDLE, wt.DWORD, wt.DWORD, ctypes.c_void_p, wt.DWORD,
                                         ctypes.c_void_p, wt.DWORD, ctypes.POINTER(SidAndAttributes),
                                         ctypes.POINTER(wt.HANDLE)]
    api.ImpersonateLoggedOnUser.argtypes = [wt.HANDLE]
    sid, size = ctypes.create_string_buffer(68), wt.DWORD(68)
    # The restricted SID set contains only WinNullSid. Ordinary ACL access is
    # insufficient. The additional restricted-SID access check must also pass.
    need(api.CreateWellKnownSid(0, None, sid, ctypes.byref(size)))
    restriction = SidAndAttributes(ctypes.addressof(sid), 0)
    stripped = wt.HANDLE()
    try:
        need(api.CreateRestrictedToken(original, 1, 0, None, 0, None, 1,
                                       ctypes.byref(restriction), ctypes.byref(stripped)))
        need(api.ImpersonateLoggedOnUser(stripped))
    finally:
        if stripped:
            kernel.CloseHandle(stripped)
        kernel.CloseHandle(original)
    _verify_denial()

    def deny_external(event, args):
        if event == "open" or event.startswith(("socket.", "subprocess.", "os.", "winreg.", "ctypes.",
                                                "_thread.", "multiprocessing.", "shutil.")):
            raise PermissionError("PDF worker is offline")

    sys.addaudithook(deny_external)


def _linux():
    import errno
    import resource
    import stat
    need(sys.platform == "linux" and os.uname().machine == "x86_64" and os.geteuid() != 0)
    scratch = Path.cwd()
    need(not list(scratch.iterdir()) and scratch.stat().st_uid == os.geteuid()
         and stat.S_IMODE(scratch.stat().st_mode) & 0o077 == 0)
    for limit, value in ((resource.RLIMIT_CORE, 0), (resource.RLIMIT_FSIZE, _LIMIT),
                         (resource.RLIMIT_CPU, 8), (resource.RLIMIT_AS, 384 << 20), (resource.RLIMIT_NOFILE, 48)):
        resource.setrlimit(limit, (value, value))
    # Landlock v3+ on the packaged x86-64 kernel. There are no grants for
    # home directories, sibling jobs, system configuration or arbitrary commands.
    api = ctypes.CDLL(None, use_errno=True)
    api.syscall.restype = ctypes.c_long
    sec = ctypes.CDLL("libseccomp.so.2", use_errno=True)
    abi = api.syscall(444, None, ctypes.c_size_t(0), 1)
    need(abi >= 3 and api.prctl(38, 1, 0, 0, 0) == 0 and api.prctl(39, 0, 0, 0, 0) == 1)
    rights = ctypes.c_uint64(0xffff if abi >= 5 else 0x7fff)
    rules = api.syscall(444, ctypes.byref(rights), ctypes.c_size_t(8), 0)
    need(rules >= 3)

    class PathBeneath(ctypes.Structure):
        _pack_ = 1
        _fields_ = [("access", ctypes.c_uint64), ("parent", ctypes.c_int32)]

    def allow(path, access):
        fd = os.open(path, os.O_PATH | os.O_CLOEXEC)
        try:
            rule = PathBeneath(access, fd)
            need(api.syscall(445, rules, 1, ctypes.byref(rule), 0) == 0)
        finally:
            os.close(fd)

    try:
        # EXECUTE=1, WRITE_FILE=2, READ_FILE=4, READ_DIR=8, MAKE_REG=256, TRUNCATE=16384
        allow(".", 2 | 4 | 8 | 256 | 16384)
        for filename in _TOOLS.values():
            allow(filename, 1 | 4)
        for directory in _RUNTIME:
            if os.path.exists(directory):
                # CPython opens DEVNULL read/write for the CLI's stdin and stderr.
                allow(directory, 2 | 4 if directory == "/dev/null" else (4 | 8 if os.path.isdir(directory) else 4))
        allow("/lib64/ld-linux-x86-64.so.2", 1 | 4)
        need(api.syscall(446, rules, 0) == 0)
    finally:
        os.close(rules)

    sec.seccomp_init.argtypes, sec.seccomp_init.restype = [ctypes.c_uint32], ctypes.c_void_p
    sec.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
    sec.seccomp_rule_add.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_uint]
    sec.seccomp_load.argtypes = sec.seccomp_release.argtypes = [ctypes.c_void_p]
    sec.seccomp_release.restype = None
    policy = sec.seccomp_init(0x7fff0000)  # SCMP_ACT_ALLOW
    need(policy)
    try:
        for name in ("socket", "socketpair", "connect", "bind", "listen", "accept", "accept4", "sendmsg",
                     "sendto", "recvmsg", "mount", "unshare", "setns", "ptrace", "process_vm_readv",
                     "process_vm_writev", "bpf", "io_uring_setup", "open_by_handle_at", "pidfd_getfd"):
            syscall = sec.seccomp_syscall_resolve_name(name.encode("ascii"))
            need(syscall >= 0 and sec.seccomp_rule_add(policy, 0x00050000 | errno.EPERM, syscall, 0) == 0)
        need(sec.seccomp_load(policy) == 0)
    finally:
        sec.seccomp_release(policy)
    _verify_denial()


def _pick(count, selection):
    need(1 <= count <= 40)
    selected = list(range(1, count + 1)) if selection == "all" else selection
    need(type(selected) is list and 0 < len(selected) <= 40 and all(type(i) is int and 1 <= i <= count for i in selected))
    return selected


def _texts(values):
    need(type(values) is list and 0 < len(values) <= 40 and sum(len(w) for w in values) <= 300000)
    return [w.strip() for w in values]


def _scans(images):
    need(0 < len(images) <= 5 and sum(map(len, images)) <= _LIMIT)
    return {"images": [packed(image) for image in images]}


def _win_handle(op, files, settings):
    from pypdf import PdfReader, PdfWriter

    def read(raw):
        doc = PdfReader(BytesIO(raw), strict=True)
        need(not doc.is_encrypted and 0 < len(doc.pages) <= 40)
        return doc

    def result(writer):
        buf = BytesIO()
        writer.write(buf)
        return {"pdf": packed(buf.getvalue())}

    def texts(doc):
        return _texts([p.extract_text() for p in doc.pages])

    def images(doc):
        need(0 < len(doc.pages) <= 5)
        raw = []
        for page in doc.pages:
            need(not page.get("/Annots") and len(page.images) == 1)
            scan = page.images[0].image
            need(0 < scan.width * scan.height <= 12_000_000)
            dst = BytesIO()
            scan.save(dst, "PNG")
            raw.append(dst.getvalue())
        return raw

    if op in ("merge", "checkmerge"):
        selections = settings["pages"]
        need(type(selections) is list and 1 <= len(selections) <= 12)
        need(len(files) == len(selections) + int(op == "checkmerge"))
        pages = []
        for raw, selection in zip(files, selections):
            doc = read(raw)
            for page_id in _pick(len(doc.pages), selection):
                page = doc.pages[page_id - 1]
                need(not page.get("/Annots") and len(pages) < 40)
                pages.append(page)
        if op == "merge":
            writer = PdfWriter()
            for page in pages:
                writer.add_page(page)
            return result(writer)
        actual = read(files[-1]).pages
        need(len(pages) == len(actual))
        for a, b in zip(pages, actual):
            need(a.get_contents().get_data() == b.get_contents().get_data() and a.mediabox == b.mediabox)
        return {"valid": True}

    doc = read(files[0])
    if op == "inspect":
        return {"pages": texts(doc)}
    if op in ("fill", "checkfill"):
        fields, values = doc.get_fields() or {}, settings["fields"]
        need(fields and type(values) is dict and values and set(values) <= set(fields))
        need(all(f.get("/FT") == "/Tx" and not f.get("/AA") and not f.get("/A") for f in fields.values()))
        for label, value in values.items():
            need(type(value) is str and value.isascii() and 1 <= len(value) <= min(120, int(fields[label].get("/MaxLen", 120)))
                 and not fields[label].get("/Ff", 0) & 1)
        if op == "checkfill":
            need(read(files[1]).get_form_text_fields() == {**(doc.get_form_text_fields() or {}), **values})
            return {"valid": True}
        writer = PdfWriter(clone_from=doc)
        for page in writer.pages:
            if page.get("/Annots"):
                writer.update_page_form_field_values(page, values, auto_regenerate=False)
        return result(writer)
    if op == "images":
        need(not any(texts(doc)))
        return _scans(images(doc))
    if op == "overlay":
        layers = read(files[1]).pages
        need(0 < len(layers) == len(doc.pages) <= 5)
        writer = PdfWriter()
        for page, layer in zip(doc.pages, layers):
            need(b"3 Tr" in layer.get_contents().get_data())
            writer.add_page(page).merge_page(layer)
        return result(writer)
    if op == "checkocr":
        other = read(files[1])
        need(images(doc) == images(other) and all(a.mediabox == b.mediabox
             and b"3 Tr" in b.get_contents().get_data() for a, b in zip(doc.pages, other.pages)))
        return {"pages": texts(other)}
    raise ValueError("Unsupported PDF operation")


def _linux_handle(op, files, settings):
    # All names here are fixed inside the new private job. subprocess never
    # sees a document name, an environment variable or an option from the client.
    count = 0
    paths = []
    for i, raw in enumerate(files):
        name = f"input{i}.pdf"
        with open(name, "xb") as dest:
            need(dest.write(raw) == len(raw))
        paths.append(name)

    def run(tool, *args):
        nonlocal count
        count += 1
        need(count <= 55)
        with open(f"log{count}", "x+b") as out:
            result = subprocess.run([_TOOLS[tool], *args], shell=False, stdin=subprocess.DEVNULL, stdout=out,
                                    stderr=subprocess.DEVNULL, timeout=6, close_fds=True, env={"LC_ALL": "C.UTF-8"})
            need(result.returncode == 0 and out.tell() <= _LIMIT)
            out.seek(0)
            return out.read(_LIMIT)

    def size(name):
        page_count = int(run("qpdf", "--show-npages", name))
        need(0 < page_count <= 40)
        return page_count

    def texts(name):
        pages = run("pdftotext", "-enc", "UTF-8", "-layout", name, "-").decode("utf-8").split("\f")
        if not pages[-1].strip():
            pages.pop()
        need(len(pages) == size(name))
        return _texts(pages)

    def images(name, prefix):
        n = size(name)
        need(n <= 5)
        rows = run("pdfimages", "-list", name).decode("ascii").splitlines()[2:]
        need(len(rows) == n)
        for i, row in enumerate(rows):
            fields = row.split()
            need(int(fields[0]) == i + 1 and fields[2] == "image" and 0 < int(fields[3])*int(fields[4]) <= 12_000_000)
        run("pdfimages", "-png", name, prefix)
        result = []
        for i in range(n):
            raw = Path(f"{prefix}-{i:03}.png").read_bytes()
            need(raw.startswith(b"\x89PNG\r\n\x1a\n") and len(raw) <= _LIMIT)
            result.append(raw)
        return result

    if op == "inspect":
        return {"pages": texts(paths[0])}
    if op in ("merge", "checkmerge"):
        selected = settings["pages"]
        need(type(selected) is list and 1 <= len(selected) <= 12 and len(files) == len(selected) + int(op == "checkmerge"))
        total, requests = 0, []
        for i, requested in enumerate(selected):
            need(b"/Annots" not in files[i] and b"/AcroForm" not in files[i])
            pages = _pick(size(paths[i]), requested)
            total += len(pages)
            need(total <= 40)
            requests.extend([paths[i], ",".join(map(str, pages))])
        run("qpdf", "--empty", "--object-streams=disable", "--deterministic-id", "--pages", *requests, "--", "out.pdf")
        result = Path("out.pdf").read_bytes()
        need(size("out.pdf") == total)
        if op == "checkmerge":
            need(result == files[-1])
            return {"valid": True}
        return {"pdf": packed(result)}
    if op == "images":
        need(not any(texts(paths[0])))
        return _scans(images(paths[0], "scan"))
    if op == "overlay":
        need(size(paths[0]) == size(paths[1]) <= 5 and b"3 Tr" in files[1])
        run("qpdf", paths[0], "--object-streams=disable", "--overlay", paths[1], "--", "out.pdf")
        return {"pdf": packed(Path("out.pdf").read_bytes())}
    if op == "checkocr":
        need(images(paths[0], "scan") == images(paths[1], "proof"))
        return {"pages": texts(paths[1])}
    raise ValueError("This form requires a compatible restricted parser")


def main():
    need(sys.flags.isolated and sys.dont_write_bytecode and len(sys.argv) == 1)
    if os.name == "nt":
        _windows()
        handler = _win_handle
    else:
        _linux()
        handler = _linux_handle
    sys.stdout.buffer.write(b"READY\n")
    sys.stdout.buffer.flush()
    raw = sys.stdin.buffer.read(_WIRE + 1)
    need(0 < len(raw) <= _WIRE)
    data = json.loads(raw)
    op, items, settings = data["op"], data["files"], data["settings"]
    need(type(op) is str and type(items) is list and type(settings) is dict and 1 <= len(items) <= 13)
    files = [decode_pdf(v) for v in items]
    need(sum(map(len, files)) <= 2*_LIMIT)
    result = handler(op, files, settings)
    output = json.dumps(result, ensure_ascii=False, allow_nan=False).encode("utf-8")
    need(0 < len(output) <= _WIRE)
    sys.stdout.buffer.write(output)
    sys.stdout.buffer.flush()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        # No parser exceptions, file names, document bytes or worker paths on the wire.
        raise SystemExit(1)

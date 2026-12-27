"""One-shot Windows broker for the HIVE PDF worker.

This trusted launcher never reads its stdin. An unregistered, random SID
gives the restricted primary token access to a read-only scratch runtime. The
worker inherits the parent-owned Job and exactly three standard handles.
No account, profile, package registration or original ACL is created or changed.
"""
from __future__ import annotations

import ctypes as c
from ctypes import wintypes as w
import os
from pathlib import Path
import subprocess
import sys
import zipfile

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"


class _Trustee(c.Structure):
    _fields_ = [("multiple", c.c_void_p), ("operation", w.DWORD), ("form", w.DWORD),
                ("kind", w.DWORD), ("name", c.c_void_p)]


class _Access(c.Structure):
    _fields_ = [("rights", w.DWORD), ("mode", w.DWORD), ("inheritance", w.DWORD), ("trustee", _Trustee)]


class _Sid(c.Structure):
    _fields_ = [("sid", c.c_void_p), ("attributes", w.DWORD)]


class _Startup(c.Structure):
    _fields_ = [("cb", w.DWORD), ("reserved", w.LPWSTR), ("desktop", w.LPWSTR), ("title", w.LPWSTR),
                ("x", w.DWORD), ("y", w.DWORD), ("width", w.DWORD), ("height", w.DWORD),
                ("columns", w.DWORD), ("rows", w.DWORD), ("fill", w.DWORD), ("flags", w.DWORD),
                ("show", w.WORD), ("reserved_size", w.WORD), ("reserved_bytes", c.c_void_p),
                ("stdin", w.HANDLE), ("stdout", w.HANDLE), ("stderr", w.HANDLE), ("attributes", c.c_void_p)]


class _Process(c.Structure):
    _fields_ = [("process", w.HANDLE), ("thread", w.HANDLE), ("pid", w.DWORD), ("tid", w.DWORD)]


def _function(library, name, result, *arguments):
    fn = getattr(library, name)
    fn.argtypes = arguments
    fn.restype = result
    return fn


def _must(ok):
    if not ok:
        raise c.WinError(c.get_last_error())


def _grant_runtime(kernel, directory, sid):
    """Apply one read + execute ACE to this new empty directory before populating it."""
    security = c.WinDLL("advapi32", use_last_error=True)
    ptr, out = c.c_void_p, c.POINTER(c.c_void_p)
    get_security = _function(security, "GetNamedSecurityInfoW", w.DWORD,
                             w.LPWSTR, w.DWORD, w.DWORD, ptr, ptr, out, ptr, out)
    merge = _function(security, "SetEntriesInAclW", w.DWORD, w.DWORD, c.POINTER(_Access), ptr, out)
    set_security = _function(security, "SetNamedSecurityInfoW", w.DWORD,
                             w.LPWSTR, w.DWORD, w.DWORD, ptr, ptr, ptr, ptr)
    free = _function(kernel, "LocalFree", ptr, ptr)
    current, acl, descriptor = ptr(), ptr(), ptr()
    path = str(directory)
    entry = _Access(0x1200A9, 1, 3, _Trustee(None, 0, 0, 0, sid))
    try:
        _must(get_security(path, 1, 4, None, None, c.byref(current), None, c.byref(descriptor)) == 0 and current)
        _must(merge(1, c.byref(entry), current, c.byref(acl)) == 0 and acl)
        _must(set_security(path, 1, 4, None, None, acl, None) == 0)
    finally:
        if acl:
            free(acl)
        if descriptor:
            free(descriptor)


def _copy(src, dest):
    if not src.is_file() or src.is_symlink() or not 0 < src.stat().st_size < 32 << 20:
        raise OSError("Missing private PDF runtime component")
    with dest.open("xb") as output:
        output.write(src.read_bytes())


def _runtime(folder):
    """The installation's own CPython, standard library and two admitted packages."""
    base = Path(sys.base_prefix)
    installed = Path(sys.prefix) / "Lib" / "site-packages"
    dll = f"python{sys.version_info.major}{sys.version_info.minor}"
    if Path(sys._base_executable).resolve(strict=True) != (base / "python.exe").resolve(strict=True):
        raise OSError("Unexpected interpreter")
    for name in ("python.exe", dll + ".dll", "python3.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
        _copy(base / name, folder / name)
    for name in ("_ctypes.pyd", "libffi-8.dll", "_decimal.pyd", "_elementtree.pyd", "_hashlib.pyd",
                 "libcrypto-3.dll", "_lzma.pyd", "_bz2.pyd", "_queue.pyd", "_socket.pyd", "_ssl.pyd",
                 "libssl-3.dll", "_uuid.pyd", "pyexpat.pyd", "select.pyd", "unicodedata.pyd"):
        if (base / "DLLs" / name).is_file():
            _copy(base / "DLLs" / name, folder / name)
    # No user site, .pth hooks, system PATH, profile or registry import roots.
    (folder / (dll + "._pth")).write_text(".\nstdlib.zip\n", encoding="ascii")
    lib = base / "Lib"
    packages = ("asyncio", "collections", "concurrent", "ctypes", "email", "encodings", "html", "http",
                "importlib", "json", "logging", "re", "urllib", "xml")
    with zipfile.ZipFile(folder / "stdlib.zip", "x", compression=zipfile.ZIP_STORED) as book:
        for path in lib.glob("*.py"):
            book.writestr(path.name, path.read_bytes())
        for package in packages:
            for path in (lib / package).rglob("*.py"):
                book.writestr(path.relative_to(lib).as_posix(), path.read_bytes())
    for package in ("pypdf", "PIL"):
        for path in (installed / package).rglob("*.py"):
            target = folder / path.relative_to(installed)
            target.parent.mkdir(exist_ok=True, parents=True)
            _copy(path, target)
    for special in (installed / "PIL").glob("_imaging.*.pyd"):
        _copy(special, folder / "PIL" / special.name)
    if (installed / "typing_extensions.py").is_file():
        _copy(installed / "typing_extensions.py", folder / "typing_extensions.py")
    _copy(Path(__file__).with_name("productivity_pdf_worker.py"), folder / "reader.py")


def _restrict(kernel, security, sid):
    """Return a low-integrity primary token. No impersonation or privileged logon."""
    ptr = c.c_void_p
    current = _function(kernel, "GetCurrentProcess", w.HANDLE)()
    close = _function(kernel, "CloseHandle", w.BOOL, w.HANDLE)
    access = _function(security, "OpenProcessToken", w.BOOL, w.HANDLE, w.DWORD, c.POINTER(w.HANDLE))
    restrict = _function(security, "CreateRestrictedToken", w.BOOL, w.HANDLE, w.DWORD, w.DWORD, ptr,
                         w.DWORD, ptr, w.DWORD, c.POINTER(_Sid), c.POINTER(w.HANDLE))
    set_info = _function(security, "SetTokenInformation", w.BOOL, w.HANDLE, w.DWORD, ptr, w.DWORD)
    low = _function(security, "ConvertStringSidToSidW", w.BOOL, w.LPCWSTR, c.POINTER(ptr))
    size = _function(security, "GetLengthSid", w.DWORD, ptr)
    free = _function(kernel, "LocalFree", ptr, ptr)
    original, stripped, label = w.HANDLE(), w.HANDLE(), ptr()
    restricted, users, public, null = ptr(), ptr(), ptr(), ptr()
    try:
        _must(access(current, 0x8b, c.byref(original)))
        _must(low("S-1-5-12", c.byref(restricted)))
        _must(low("S-1-5-32-545", c.byref(users)))
        _must(low("S-1-1-0", c.byref(public)))
        _must(low("S-1-0-0", c.byref(null)))
        # These SIDs only restrict access. None are added to the primary group
        # list. Windows startup needs public runtime libraries and named objects.
        # The actual parser narrows this set to the Null SID after warming up.
        limit = (_Sid * 5)(_Sid(sid, 0), _Sid(restricted, 0), _Sid(users, 0), _Sid(public, 0), _Sid(null, 0))
        _must(restrict(original, 1, 0, None, 0, None, len(limit), limit, c.byref(stripped)))
        _must(low("S-1-16-4096", c.byref(label)))
        integrity = _Sid(label, 0x20)
        _must(set_info(stripped, 25, c.byref(integrity), c.sizeof(integrity) + size(label)))
        query = _function(security, "GetTokenInformation", w.BOOL, w.HANDLE, w.DWORD, ptr, w.DWORD,
                          c.POINTER(w.DWORD))
        elevated, returned = w.DWORD(), w.DWORD()
        _must(query(stripped, 20, c.byref(elevated), c.sizeof(elevated), c.byref(returned)))
        _must(not elevated.value and returned.value == c.sizeof(elevated))
        return stripped
    except BaseException:
        if stripped:
            close(stripped)
        raise
    finally:
        if public:
            free(public)
        if users:
            free(users)
        if restricted:
            free(restricted)
        if null:
            free(null)
        if label:
            free(label)
        if original:
            close(original)


def _launch(kernel, folder, sid):
    """Require a restricted primary token, no child process, and an exact handle allowlist."""
    ptr, size = c.c_void_p, c.c_size_t
    initialize = _function(kernel, "InitializeProcThreadAttributeList", w.BOOL,
                           ptr, w.DWORD, w.DWORD, c.POINTER(size))
    update = _function(kernel, "UpdateProcThreadAttribute", w.BOOL,
                       ptr, w.DWORD, size, ptr, size, ptr, ptr)
    delete = _function(kernel, "DeleteProcThreadAttributeList", None, ptr)
    security = c.WinDLL("advapi32", use_last_error=True)
    create = _function(security, "CreateProcessAsUserW", w.BOOL, w.HANDLE, w.LPCWSTR, w.LPWSTR, ptr, ptr, w.BOOL, w.DWORD,
                       ptr, w.LPCWSTR, c.POINTER(_Startup), c.POINTER(_Process))
    current = _function(kernel, "GetCurrentProcess", w.HANDLE)()
    std = _function(kernel, "GetStdHandle", w.HANDLE, w.DWORD)
    duplicate = _function(kernel, "DuplicateHandle", w.BOOL, w.HANDLE, w.HANDLE, w.HANDLE, c.POINTER(w.HANDLE),
                          w.DWORD, w.BOOL, w.DWORD)
    close = _function(kernel, "CloseHandle", w.BOOL, w.HANDLE)
    wait = _function(kernel, "WaitForSingleObject", w.DWORD, w.HANDLE, w.DWORD)
    status = _function(kernel, "GetExitCodeProcess", w.BOOL, w.HANDLE, c.POINTER(w.DWORD))
    needed = size()
    initialize(None, 2, 0, c.byref(needed))
    _must(0 < needed.value < 1 << 20)
    attributes = c.create_string_buffer(needed.value)
    _must(initialize(attributes, 2, 0, c.byref(needed)))
    pipes, process, token = [], _Process(), None
    try:
        for number in (-10, -11, -12):
            output = w.HANDLE()
            _must(duplicate(current, std(number), current, c.byref(output), 0, True, 2))
            pipes.append(output.value)
        token = _restrict(kernel, security, sid)
        # The worker cannot reopen its own token under the restrictive ACL.
        # Pass a query + duplicate handle for the second, stricter thread token.
        # This is a duplicate of the restricted token, never the broker token.
        restricted = w.HANDLE()
        _must(duplicate(current, token, current, c.byref(restricted), 0x0A, True, 0))
        pipes.append(restricted.value)
        handles = (w.HANDLE * len(pipes))(*pipes)
        deny_children = w.DWORD(1)
        for tag, value in ((0x2000E, deny_children), (0x20002, handles)):
            _must(update(attributes, 0, tag, c.byref(value), c.sizeof(value), None, None))
        startup = _Startup(cb=c.sizeof(_Startup), flags=0x100, stdin=pipes[0], stdout=pipes[1],
                           stderr=pipes[2], attributes=c.addressof(attributes))
        exe = str(folder / "python.exe")
        command = c.create_unicode_buffer(subprocess.list2cmdline(
            [exe, "-I", "-S", "-B", "-u", str(folder / "reader.py")]))
        # The broker itself receives a narrow environment from the parent. No
        # path or data from the request enters this command or the environment.
        env = c.create_unicode_buffer(f"HIVE_PDF_LIMIT={restricted.value}\0SYSTEMROOT={os.environ['SYSTEMROOT']}\0\0")
        # DETACHED_PROCESS avoids creating a console host. The Job still owns this child.
        _must(create(token, exe, command, None, None, True, 0x00000008 | 0x00080000 | 0x400,
                     env, str(folder), c.byref(startup), c.byref(process)))
        _must(wait(process.process, 0xffffffff) == 0)
        result = w.DWORD()
        _must(status(process.process, c.byref(result)))
        return result.value
    finally:
        delete(attributes)
        for handle in (*pipes, process.thread, process.process, token):
            if handle:
                close(handle)


def main():
    if os.name != "nt" or not sys.flags.isolated or not sys.flags.dont_write_bytecode or len(sys.argv) != 1:
        raise OSError("Unsupported broker")
    kernel = c.WinDLL("kernel32", use_last_error=True)
    security = c.WinDLL("advapi32", use_last_error=True)
    derive = _function(security, "ConvertStringSidToSidW", w.BOOL,
                       w.LPCWSTR, c.POINTER(c.c_void_p))
    free_sid = _function(kernel, "LocalFree", c.c_void_p, c.c_void_p)
    root = Path.cwd()
    if root != Path(os.environ["TEMP"]) or not root.name.startswith("hive-pdf-") or any(root.iterdir()):
        raise OSError("A fresh private directory is required")
    (root / "owner-only").write_bytes(b"permission check")
    folder = root / "runtime"
    folder.mkdir()
    sid = c.c_void_p()
    namespace = "-".join(str(int.from_bytes(os.urandom(4), "little")) for _ in range(4))
    _must(derive("S-1-5-21-" + namespace, c.byref(sid)) and sid)
    try:
        _grant_runtime(kernel, folder, sid)
        _runtime(folder)
        return _launch(kernel, folder, sid)
    finally:
        free_sid(sid)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        # No host paths, identifiers or exception details leave the launcher.
        raise SystemExit(1)

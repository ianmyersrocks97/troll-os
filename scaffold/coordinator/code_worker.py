"""Linux amd64 supervisor for the two fixed code-memory operations.

Launched with -ISB only. A new Landlock domain surrounds the parser and its
auto-started local helper. The supervisor is their subreaper, even on setsid.
"""
import ctypes as c
import os
from pathlib import Path
import signal
import sys
import time

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
CLI = "/usr/libexec/hexgenie/codebase-memory-mcp"
LIBC = c.CDLL(None, use_errno=True)
LIBC.syscall.restype = c.c_long


def require(ok):
    if not ok:
        raise RuntimeError("Code reader confinement failed.")


def restrict():
    import resource
    import errno
    require(os.uname().machine == "x86_64" and os.geteuid() != 0)
    for limit, value in ((resource.RLIMIT_CORE, 0), (resource.RLIMIT_FSIZE, 128 << 20),
                         (resource.RLIMIT_CPU, 75), (resource.RLIMIT_AS, 3072 << 20),
                         (resource.RLIMIT_NOFILE, 512)):
        resource.setrlimit(limit, (value, value))
    abi = LIBC.syscall(444, None, c.c_size_t(0), 1)
    require(abi >= 3 and LIBC.prctl(38, 1, 0, 0, 0) == 0)
    sec = c.CDLL("libseccomp.so.2")
    rights = c.c_uint64(0xffff if abi >= 5 else 0x7fff)
    rules = LIBC.syscall(444, c.byref(rights), c.c_size_t(8), 0)
    require(rules >= 3)

    class Rule(c.Structure):
        _pack_ = 1
        _fields_ = [("access", c.c_uint64), ("parent", c.c_int32)]

    def grant(path, access):
        fd = os.open(path, os.O_PATH | os.O_CLOEXEC)
        try:
            require(LIBC.syscall(445, rules, 1, c.byref(Rule(access, fd)), 0) == 0)
        finally:
            os.close(fd)
    try:
        # No execution or device creation in scratch. Grant no access to
        # coordinator storage, sibling projects, environment files or agent configs.
        grant(".", 2 | 4 | 8 | 16 | 32 | 128 | 256 | 512 | 8192 | 16384)
        # Upstream checks every ancestor with openat(O_DIRECTORY). The child
        # AppArmor policy separately limits which directories can be listed.
        grant("/", 8)
        grant(CLI, 1 | 4)
        grant("/dev/null", 2 | 4)
        for filename in ("/dev/urandom", "/proc/meminfo", "/proc/cpuinfo", "/etc/localtime"):
            if os.path.exists(filename):
                grant(filename, 4)
        require(LIBC.syscall(446, rules, 0) == 0)
    finally:
        os.close(rules)
    try:
        os.close(os.open(__file__, os.O_RDONLY))
    except PermissionError:
        pass
    else:
        raise RuntimeError("The code reader could open an outside file.")
    sec.seccomp_init.argtypes, sec.seccomp_init.restype = [c.c_uint32], c.c_void_p
    sec.seccomp_syscall_resolve_name.argtypes = [c.c_char_p]
    sec.seccomp_rule_add.argtypes = [c.c_void_p, c.c_uint32, c.c_int, c.c_uint]
    sec.seccomp_load.argtypes = sec.seccomp_release.argtypes = [c.c_void_p]
    policy = sec.seccomp_init(0x7fff0000)
    require(policy)
    try:
        for name in ("ptrace", "process_vm_readv", "process_vm_writev", "pidfd_getfd", "mount",
                     "unshare", "setns", "bpf", "io_uring_setup", "open_by_handle_at"):
            nr = sec.seccomp_syscall_resolve_name(name.encode("ascii"))
            require(nr >= 0 and sec.seccomp_rule_add(policy, 0x00050000 | errno.EPERM, nr, 0) == 0)
        require(sec.seccomp_load(policy) == 0)
    finally:
        sec.seccomp_release(policy)


def supervise(args):
    from select import select
    require(LIBC.prctl(36, 1, 0, 0, 0) == 0)  # PR_SET_CHILD_SUBREAPER
    me = os.getpid()
    children = Path(f"/proc/{me}/task/{me}/children")
    require(children.read_text().strip() == "")
    child = os.fork()
    if not child:
        try:
            os.umask(0o077)
            os.dup2(os.open("/dev/null", os.O_RDONLY), 0)
            restrict()
            os.execv(CLI, [CLI, *args])
        finally:
            os._exit(125)
    deadline, result = time.monotonic() + 105, None
    while True:
        try:
            pid, status = os.waitpid(-1, os.WNOHANG)
        except ChildProcessError:
            return result if result is not None else 126
        if pid == child:
            result = 0 if status == 0 else 1
            deadline = min(deadline, time.monotonic() + 3)
        if pid:
            continue
        # EOF also covers a coordinator crash. Kill only our unreaped direct
        # children. Orphaned descendants become children on the next pass.
        if time.monotonic() >= deadline or select([0], [], [], .04)[0]:
            result = 126
            for number in children.read_text().split():
                try:
                    os.kill(int(number), signal.SIGKILL)
                except ProcessLookupError:
                    pass
            time.sleep(.01)


if __name__ == "__main__":
    require(sys.flags.isolated and sys.flags.no_site and Path.cwd() == Path.home())
    actions = {"configure": ["config", "set", "ui_enabled", "false"],
               "index": ["cli", "--json", "index_repository", "--repo_path", str(Path.cwd() / "code")]}
    sys.exit(supervise(actions[sys.argv[1]]))

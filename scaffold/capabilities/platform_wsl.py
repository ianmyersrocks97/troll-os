"""A single read-only Windows-to-Linux check under the D22 dedicated distro grant.

Only repository-owned constants cross the process boundary. Do not add commands,
paths, environment, credentials, home-directory reads, tokens or user programs.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import stat
import subprocess

from .core import Blocked
from .media_base import checkpoint, digest
from .platform_base import report
from .process_lease import captured

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
LIMITS = ("Windows only. Opens one read-only WSL2 session as hexgenie in the dedicated hexgenie distro, "
          "which can start that distro. Reports Ubuntu release, UID and root vs /mnt/d filesystem boundary "
          "as JSON. No shell, installations, user files or arbitrary commands.")
REQUEST = {"distro":"hexgenie", "user":"hexgenie", "check":"filesystem-boundary"}
_HOST = Path("C:/Windows/System32/wsl.exe")
# Same catalog-signed Microsoft launcher admitted in workspace/contained_preview.py.
# An OS update with different bytes needs a new signature review and admission.
_PIN = "51d92e6e565162f4a84f2c9b34cc320ae24f3d5a2c6141fac4b8d122b05146fc"
_ENV = {"SystemRoot":r"C:\Windows", "WINDIR":r"C:\Windows", "PATH":r"C:\Windows\System32"}
_GUEST = """import json,os,platform,stat,sys
def require(ok):
    if not ok:
        sys.exit(65)
require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
require(os.getcwd()=='/' and os.getresuid()==(1000,1000,1000))
release=platform.freedesktop_os_release()
require(release['ID']=='ubuntu' and release['VERSION_ID'] in ('22.04','24.04'))
require(os.uname().sysname=='Linux' and os.uname().release.lower().endswith('microsoft-standard-wsl2'))
mounts={}
with open('/proc/self/mountinfo','rt',encoding='ascii',errors='replace') as stream:
    for line in stream:
        parts=line.split()
        if parts[4] in ('/','/mnt/d'):
            mounts[parts[4]]={'mount_id':int(parts[0]),'type':parts[parts.index('-')+1]}
root,host=os.stat('/'),os.lstat('/mnt/d')
require(stat.S_ISDIR(host.st_mode) and root.st_dev!=host.st_dev)
require(mounts['/']['type']=='ext4' and mounts['/mnt/d']['type'] in ('9p','drvfs'))
print(json.dumps({'os':release['ID'],'version':release['VERSION_ID'],'uid':os.geteuid(),
                  'kernel':'WSL2','mounts':mounts,'separate_devices':root.st_dev!=host.st_dev},separators=(',',':')))
"""
_COMMAND = (str(_HOST), "--distribution", "hexgenie", "--user", "hexgenie", "--cd", "/",
            "--exec", "/usr/bin/env", "-i", "LC_ALL=C.UTF-8", "/usr/bin/python3", "-ISB", "-c", _GUEST)


def blocked_reason():
    if os.name != "nt":
        return "WSL2 needs an approved Windows host. Troll OS already runs Linux. To check the local runtime without starting Windows, say 'Check Linux isolation'."
    try:
        meta = _HOST.lstat()
        if (_HOST.resolve(strict=True) == _HOST and stat.S_ISREG(meta.st_mode)
                and not getattr(meta, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
                and meta.st_size == 274432 and digest(_HOST) == _PIN):
            return None
    except InterruptedError:
        raise
    except OSError:
        pass
    return "The admitted catalog-signed Windows WSL launcher is missing or changed."


def _valid(snapshot):
    if (type(snapshot) is not dict or set(snapshot) != {"os","version","uid","kernel","mounts","separate_devices"}
            or snapshot["os"] != "ubuntu" or snapshot["version"] not in ("22.04","24.04")
            or snapshot["kernel"] != "WSL2" or type(snapshot["uid"]) is not int or snapshot["uid"] != 1000
            or snapshot["separate_devices"] is not True):
        return False
    mounts = snapshot["mounts"]
    if type(mounts) is not dict or set(mounts) != {"/","/mnt/d"}:
        return False
    for name, types in (("/",("ext4",)), ("/mnt/d",("9p","drvfs"))):
        row = mounts[name]
        if (type(row) is not dict or set(row) != {"type","mount_id"} or row["type"] not in types
                or type(row["mount_id"]) is not int or not 0 < row["mount_id"] < 2**32):
            return False
    return mounts["/"]["mount_id"] != mounts["/mnt/d"]["mount_id"]


def run(data, root):
    if data != REQUEST:
        raise ValueError("Choose only the preconfigured hexgenie user and distro filesystem-boundary check.")
    if reason := blocked_reason():
        raise Blocked(reason)
    checkpoint()
    try:
        process = captured(_COMMAND, _HOST.parent, dict(_ENV), 150, max_mib=256, max_processes=8)
    except InterruptedError:
        raise
    except subprocess.TimeoutExpired:
        raise Blocked("The dedicated hexgenie WSL2 session exceeded 150 seconds.") from None
    except OSError:
        raise Blocked("The installed Windows WSL launcher could not open the dedicated session.") from None
    checkpoint()
    if process.returncode or not 0 < len(process.stdout) <= 512:
        raise Blocked("The dedicated Ubuntu WSL2 session could not confirm its non-root user and /mnt/d boundary.")
    try:
        snapshot = json.loads(process.stdout)
    except (ValueError, RecursionError):
        snapshot = None
    if not _valid(snapshot) or process.stdout != (json.dumps(snapshot, separators=(",",":"))+"\n").encode("ascii"):
        raise Blocked("The dedicated WSL2 check returned unexpected filesystem or user evidence.")
    return report(root, {"session":dict(REQUEST), "launcher_sha256":_PIN, "observed":snapshot})


def verify(data, body, files):
    return (not files and data == REQUEST and type(body) is dict and set(body) == {"session","launcher_sha256","observed"}
            and body["session"] == REQUEST and body["launcher_sha256"] == _PIN and _valid(body["observed"]))

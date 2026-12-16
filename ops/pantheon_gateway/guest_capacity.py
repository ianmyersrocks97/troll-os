"""Read only guest storage and rootless engine capability. No API call, image or workload."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

if (sys.platform != "linux" or os.getuid() != 1000 or Path.cwd() != Path("/opt/hx")
        or [p.name for p in Path("/sys/class/net").iterdir()] != ["lo"]
        or not any(m.split()[1:3] == ["/opt/hx", "tmpfs"] for m in Path("/proc/mounts").read_text().splitlines())):
    raise SystemExit(2)
report = {}
for key, path in (("root", "/"), ("home", "/home/fedora"), ("tmp", "/tmp"), ("ram", "/opt/hx")):
    space = shutil.disk_usage(path)
    report[key + "_free"] = space.free
    report[key + "_total"] = space.total
    report[key + "_device"] = Path(path).stat().st_dev
for name in ("subuid", "subgid"):
    report[name] = any(l.startswith(("fedora:", "1000:")) for l in Path("/etc",name).read_text().splitlines())
report["private_userns"] = int(Path("/proc/sys/user/max_user_namespaces").read_text()) > 0
report["memory_available_kib"] = int(next(l.split()[1] for l in Path("/proc/meminfo").read_text().splitlines()
                                           if l.startswith("MemAvailable:")))
report["podman"] = Path("/usr/bin/podman").is_file()
report["overlay"] = "overlay" in Path("/proc/filesystems").read_text()
report["crun"] = Path("/usr/bin/crun").is_file()
report["fuse"] = Path("/usr/bin/fuse-overlayfs").is_file()
report["newuidmap"] = Path("/usr/bin/newuidmap").is_file()
if report["podman"]:
    with tempfile.TemporaryDirectory(dir="/opt/hx") as scratch:
        env = dict(os.environ, XDG_RUNTIME_DIR=scratch)
        result = subprocess.run(["/usr/bin/podman","--cgroup-manager=cgroupfs","--events-backend=file",
                                 "info","--format=json"], env=env, capture_output=True, timeout=15)
        report["info_exit"] = result.returncode
        if not result.returncode:
            data = json.loads(result.stdout)
            report["rootless"] = data["host"]["security"]["rootless"]
            report["driver_overlay"] = data["store"]["graphDriverName"] == "overlay"
            report["graph_free"] = shutil.disk_usage(data["store"]["graphRoot"]).free
        else:
            for word in ("permission", "storage", "namespace", "mount", "cannot clone", "mapping"):
                report["error_" + word.replace(" ", "_")] = word.encode() in result.stderr.lower()
print(json.dumps(report))

"""Offline KVM trial only. This file deliberately refuses the real desktop and ordinary VMs."""
import datetime
import glob
import json
import os
from pathlib import Path
import runpy
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time

CRED = Path("/run/credentials/hx-creator-audit.service")
LIB = Path("/usr/libexec/hexgenie")
COORD = "hexgenie-coordinator.service"
SWAY = "hexgenie-sway.service"
HEALTH = "hexgenie-healthcheck.service"
KIOSK = str(LIB/"hexgenie-kiosk.py")
RUNTIME = "/run/hexgenie/xdg"


def safe_trial():
    return (sys.platform == "linux" and os.geteuid() == 0
            and os.environ.get("CREDENTIALS_DIRECTORY") == str(CRED)
            and Path("/sys/class/dmi/id/product_name").read_text().strip() == "HX-Creator-Proof"
            and (CRED/"hx.guest").is_file() and (
                all((CRED/("hx."+part)).is_file() for part in ("media","editor","mov")) or
                (CRED/"hx.recovery").is_file() or (CRED/"hx.session").is_file())
            and Path("/etc/systemd/system/hexgenie-focus6-proof.service").is_file()
            and (LIB/"test/focus6_proof.py").is_file()
            and set(os.listdir("/sys/class/net")) == {"lo"}
            and "rauc.slot=A" in Path("/proc/cmdline").read_text().split()
            and os.statvfs("/").f_flag & os.ST_RDONLY)


def emit(event, **data):
    data.update(event=event, utc=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="milliseconds"),
                uptime=round(time.monotonic(), 3))
    # ttyS0 carries the normal journal and kernel messages. Use the lab-only
    # second UART so printk cannot interrupt JSON records mid-write.
    with open("/dev/ttyS1", "w") as out:
        out.write("HX_CREATOR:" + json.dumps(data, separators=(",", ":")) + "\n")


def command(*args, timeout=15, **kw):
    p = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                       errors="replace", timeout=timeout, **kw)
    return p.returncode, p.stdout.strip()


def service(unit, field="ActiveState"):
    return command("systemctl", "show", "-p", field, "--value", unit)[1]


def processes():
    names = {}
    for d in Path("/proc").glob("[0-9]*"):
        try:
            name = Path(os.readlink(d/"exe")).name
            if name.startswith("python") and os.fsencode(KIOSK) in (d/"cmdline").read_bytes().split(b"\x00"):
                name = "hexgenie-kiosk.py"
            names.setdefault(name, []).append(int(d.name))
        except (OSError, ValueError):
            pass
    return names


def kiosk_pids():
    return processes().get("hexgenie-kiosk.py", [])


def wait_for(pred, timeout=45):
    limit = time.monotonic()+timeout
    while time.monotonic() < limit:
        try:
            if pred():
                return True
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
        time.sleep(.5)
    return False


def health():
    # Never print the credential. A broken probe is unknown, not evidence of an outage.
    try:
        method=runpy.run_path(str(LIB/"healthcheck.py"))["coordinator_health"]
    except Exception:
        return None
    try:
        return bool(method())
    except ConnectionRefusedError:
        return False
    except FileNotFoundError as exc:
        if exc.filename=="/run/hexgenie/coordinator.json" or (
            exc.filename is None and not Path("/run/hexgenie/coordinator.sock").exists()):
            return False
        return None
    except Exception:
        return None


def windows():
    try:
        rc, raw = command("swaymsg", "-s", "/run/hexgenie/sway-ipc.sock", "-r", "-t", "get_tree", timeout=4)
        def count(node):
            return int(bool(node.get("app_id") or node.get("window"))) + sum(
                count(child) for k in ("nodes","floating_nodes") for child in node.get(k, []))
        return count(json.loads(raw)) if rc == 0 else -1
    except (OSError, ValueError, subprocess.SubprocessError):
        return -1


def kiosk_state():
    # The status file may outlive the app. A stale "live" flag is never sufficient.
    path=Path("/run/hexgenie/kiosk-state.json")
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size>65536:
            return {}
        row=json.loads(path.read_bytes())
        return dict(live=row["live"] is True,loaded=row["loaded"] is True,generation=int(row["generation"]),
                    crashes=int(row["crashes"]),failure=bool(row["failure"]),fallback=bool(row["fallback_reason"]))
    except (ValueError,TypeError,OSError,KeyError):
        return {}


def exit_app(pid,renderer):
    # Linux pidfds keep the selected test process stable through identity checks.
    if not safe_trial() or pid<2:
        return False
    try:
        fd=os.pidfd_open(pid)
        try:
            proc=Path("/proc")/str(pid)
            group=(proc/"cgroup").read_text().splitlines()
            if not any(g.endswith("/"+SWAY) for g in group):
                return False
            exe=Path(os.readlink(proc/"exe"))
            if renderer:
                if not (exe.name=="WebKitWebProcess" and exe.is_relative_to("/usr/lib") and
                        processes().get("WebKitWebProcess")==[pid]):
                    return False
            elif kiosk_pids()!=[pid] or not exe.name.startswith("python"):
                return False
            signal.pidfd_send_signal(fd,signal.SIGKILL)
            return True
        finally:
            os.close(fd)
    except (AttributeError,OSError):
        return False


def renderer_trial(initial):
    before=initial["status"]
    pids=processes().get("WebKitWebProcess",[])
    if not (len(initial["kiosk"])==1 and initial["windows"]>0 and len(pids)==1
            and before.get("loaded") and before.get("live") and exit_app(pids[0],True)):
        emit("renderer_not_run",candidates=len(pids))
        return
    start=time.monotonic()
    def returned():
        status=kiosk_state()
        new=processes().get("WebKitWebProcess",[])
        return (new and pids[0] not in new and status.get("live") and status.get("loaded")
                and status.get("generation",0)>before["generation"] and ready())
    ok=wait_for(returned,45)
    emit("renderer_exit",old_pid=pids[0],replacement=processes().get("WebKitWebProcess",[]),
         ready=bool(ok),observed_s=round(time.monotonic()-start,2),**snapshot())


def snapshot():
    names = processes()
    return dict(kiosk=names.get("hexgenie-kiosk.py", []), status=kiosk_state(),
                desktop={k:len(names.get(k, [])) for k in
                         ("sway","pipewire","wireplumber","pipewire-pulse","xdg-desktop-portal",
                          "xdg-desktop-portal-wlr","Xwayland","WebKitWebProcess")},
                windows=windows(), health=service(HEALTH), uds=health(),
                sway=service(SWAY), sway_pid=service(SWAY, "MainPID"),
                coordinator=service(COORD), coordinator_pid=service(COORD,"MainPID"))


def ready():
    return health() and kiosk_pids() and windows() > 0


def driver_matches():
    # Reconstruct only public hardware/class IDs, never a machine identifier.
    # An alias hit does not test initialization, firmware, hotplug, or throughput.
    aliases = {
        "RTX_5070_Ti":"pci:v000010DEd00002C05sv0000196Esd0000143Cbc03sc00i00",
        "Realtek_8125":"pci:v000010ECd00008125sv00001028sd00000AE7bc02sc00i00",
        "MediaTek_7961":"pci:v000014C3d00007961sv0000105Bsd0000E0B7bc02sc80i00",
        "NVMe":"pci:v0000144Dd0000A80Asv0000144Dsd0000A801bc01sc08i02",
        "AHCI":"pci:v00001022d000043EBsv00001028sd00000AE7bc01sc06i01"}
    drivers = {}
    if shutil.which("modprobe"):
        for name, alias in aliases.items():
            rc, matches = command("modprobe", "--resolve-alias", alias)
            drivers[name] = {"rc":rc, "candidates":matches.splitlines()}
    firmware={}
    for mod in ("r8169","mt7921e","mt7921_common","mt792x_lib","btmtk"):
        if not shutil.which("modinfo"):
            break
        rc, requested = command("modinfo","-F","firmware",mod)
        paths = [n for n in requested.splitlines() if any(key in n.lower() for key in ("7921","7961","8125"))]
        firmware[mod] = {"rc":rc,"matched_names":{n:any(glob.glob("/lib/firmware/"+n+ext)
                        for ext in ("",".xz",".zst",".gz")) for n in paths}}
    emit("driver_matches", pci=drivers,firmware=firmware,
         mediatek_firmware=len(glob.glob("/lib/firmware/mediatek/*")),
         rtl8125_firmware=len(glob.glob("/lib/firmware/rtl_nic/rtl8125*")))


def inspect_system():
    import pwd
    count = runpy.run_path(str(LIB/"healthcheck.py"))["tcp_listeners"]
    before = count()
    with socket.socket(socket.AF_INET) as local:
        local.bind(("127.0.0.1",0))
        local.listen(1)
        during = count()
    emit("listener_gate",before=before,with_loopback=during,after=count())
    targets = ("t3 t3code tailscale tailscaled obsidian obs resolve kdenlive ffmpeg ffprobe "
               "docker dockerd podman flatpak blender unityhub Unity ollama lms llmster "
               "faster-whisper postiz nvidia-smi nvidia-ctk nvcc vulkaninfo glxinfo "
               "pipewire wireplumber wpctl pw-dump pw-record pw-play pactl alsamixer "
               "ssh sshd sudo su login getty agetty nmcli bluetoothctl rfkill lp "
               "udisksctl rauc bootc Xwayland Xorg swaymsg v4l2-ctl git curl apt").split()
    emit("executables", commands={k:shutil.which(k) for k in targets},
         resolve_opt=Path("/opt/resolve/bin/resolve").is_file(), opt=sorted(p.name for p in Path("/opt").glob("*")))
    fields = " ".join("$"+"{"+f+"}" for f in ("db:Status-Abbrev", "Package", "Version"))
    _, lines = command("dpkg-query", "-W", "-f=" + fields + r"\n")
    pkgs = dict(line.split()[1:3] for line in lines.splitlines() if line.startswith("ii "))
    interested = ("systemd apparmor sway xwayland pipewire pipewire-pulse wireplumber "
        "xdg-desktop-portal xdg-desktop-portal-wlr xdg-desktop-portal-gtk ffmpeg libavcodec61 "
        "bluez network-manager cups-daemon cups-client nftables rauc flatpak podman "
        "libnvidia-encode1 libcuda1 libnvcuvid1 nvidia-driver nvidia-open-kernel-dkms "
        "v4l2loopback-dkms openssh-server tailscale obs-studio obsidian kdenlive blender "
        "docker.io docker-ce unityhub t3-code python3-faster-whisper firmware-sof-signed "
        "firmware-iwlwifi firmware-realtek firmware-mediatek firmware-amd-graphics firmware-misc-nonfree "
        "grub-efi-amd64-signed shim-signed libpam-systemd gdm3 gnome-shell "
        "cryptsetup cryptsetup-initramfs ufw firewalld policykit-1 polkitd udisks2 "
        "upower exfatprogs ntfs-3g gvfs gvfs-backends xdg-utils code firefox-esr "
        "chromium thunar libreoffice git sudo curl openssh-client").split()
    emit("packages", count=len(pkgs), selection={k:pkgs.get(k) for k in interested})
    apps = (command("flatpak","list","--system","--app","--columns=application")
            if shutil.which("flatpak") else (127,"unavailable"))
    units = {}
    for unit in [COORD, SWAY, HEALTH, "tailscaled.service", "ssh.service", "docker.service",
                 "podman.service", "podman.socket", "NetworkManager.service", "bluetooth.service",
                 "cups.service", "cups.socket", "avahi-daemon.service", "nftables.service",
                 "display-manager.service", "getty@tty2.service", "serial-getty@ttyS0.service",
                 "systemd-journald.service", "t3code.service"]:
        units[unit] = [service(unit),service(unit,"UnitFileState") or service(unit,"LoadState")]
    emit("services", units=units, system_flatpaks=apps, ip_links=sorted(os.listdir("/sys/class/net")),
         local_users=sum(1000 <= p.pw_uid < 60000 and p.pw_shell not in ("/usr/sbin/nologin","/bin/false")
                         for p in pwd.getpwall()), hive_shell=pwd.getpwnam("hexgenie").pw_shell,
         root_login_state=(command("passwd","-S","root")[1].split()[1:2] if shutil.which("passwd") else []))
    mounts = {}
    for line in Path("/proc/self/mountinfo").read_text().splitlines():
        left, right = line.split(" - ",1)
        fields = left.split()
        if fields[4] in ("/","/boot","/tmp","/var/log","/var/lib/hexgenie","/home","/run"):
            mounts[fields[4]] = {"type":right.split()[0],"options":fields[5].split(",")}
    emit("boundaries", mounts=mounts,
         persistent_journal_dir=Path("/var/log/journal").is_dir(),
         root_readonly=bool(os.statvfs("/").f_flag & os.ST_RDONLY),
         efi=Path("/sys/firmware/efi").is_dir(),
         apparmor=Path("/sys/module/apparmor/parameters/enabled").is_file() and
                  Path("/sys/module/apparmor/parameters/enabled").read_text().strip()=="Y",
         sway_private_net=service(SWAY,"PrivateNetwork"), coord_private_net=service(COORD,"PrivateNetwork"),
         sway_restarts=service(SWAY,"Restart"),coord_restarts=service(COORD,"Restart"),
         tcp_after_inventory=count())
    drv = {}
    for m in ("nvidia","nvidia_drm","nvidia_uvm","uvcvideo","v4l2loopback","snd_usb_audio",
              "btusb","btmtk","iwlwifi","mt7921e","r8169","nouveau","exfat","ntfs3","tun","nvme","ahci"):
        drv[m] = command("modinfo","-F","filename",m)[0] == 0 if shutil.which("modinfo") else None
    emit("hardware", kernel=os.uname().release, modules=drv,
         devices={p:len(glob.glob(p)) for p in ("/dev/video*", "/dev/nvidia*", "/dev/dri/*", "/dev/snd/*")},
         cuda_libs=[k for k in ("libcuda.so.1","libnvidia-encode.so.1","libnvcuvid.so.1")
                    if glob.glob("/usr/lib/*/"+k)], free_mib={m:os.statvfs(m).f_bavail*os.statvfs(m).f_frsize//1048576
                    for m in ("/","/var/lib/hexgenie","/tmp")})
    env = dict(os.environ, XDG_RUNTIME_DIR=RUNTIME, HOME="/var/lib/hexgenie")
    audio = {"pipewire_nodes":None}
    if shutil.which("pw-dump"):
        try:
            rc, raw = command("pw-dump",timeout=6,user="hexgenie",group="hexgenie",extra_groups=[],env=env)
            audio = {"rc":rc, "media_classes":[x.get("info",{}).get("props",{}).get("media.class")
                    for x in json.loads(raw or "[]") if x.get("type","").endswith(":Node")]}
        except (OSError,ValueError,subprocess.SubprocessError):
            audio = {"query":"unavailable"}
    names = processes()
    _, enc = command("ffmpeg","-hide_banner","-encoders")
    emit("desktop", audio=audio, processes={k:len(names.get(k, [])) for k in
        ("sway","pipewire","wireplumber","pipewire-pulse","xdg-desktop-portal","xdg-desktop-portal-wlr",
         "Xwayland","hexgenie-kiosk.py","WebKitWebProcess")}, wayland=len(glob.glob(RUNTIME+"/wayland-[0-9]")),
         encoders=[k for k in ("libx264","libx265","dnxhd","h264_nvenc","hevc_nvenc","av1_nvenc","aac")
                   if k in enc.split()], rauc=command("rauc","status","--detailed")[0],
         journal_boot_count=len(command("journalctl","--list-boots","--no-pager","-q")[1].splitlines()))


def rtmp_file_test(folder):
    """Replay two seconds of generated media between non-root processes inside the NIC-less VM."""
    source=folder/"libx264.mp4"
    if not safe_trial() or not source.is_file() or source.is_symlink():
        return {"tested":False}
    with socket.socket(socket.AF_INET) as pick:
        pick.bind(("127.0.0.1",0))
        port=pick.getsockname()[1]
    endpoint=f"rtmp://127.0.0.1:{port}/live/rehearsal"
    output=folder/"private-received.mkv"
    common=["ffmpeg","-v","error","-nostdin","-n"]
    options=dict(user="nobody",group="nogroup",extra_groups=[],cwd="/tmp",
                 env=dict(PATH="/usr/bin:/bin",HOME="/nonexistent",LANG="C"))
    with subprocess.Popen([*common,"-rtmp_listen","1","-timeout","20","-i",endpoint,
                           "-map","0:v:0","-map","0:a:0","-c","copy",output],
                          stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL,**options) as rx:
        try:
            def bound():
                return any(line.split()[1]==f"0100007F:{port:04X}" and line.split()[3]=="0A"
                           for line in Path("/proc/net/tcp").read_text().splitlines()[1:])
            if not wait_for(lambda:rx.poll() is not None or bound(),12) or rx.poll() is not None or not bound():
                return {"tested":False,"loopback_listener":False}
            rc,_=command(*common,"-re","-i",source,"-map","0:v:0","-map","0:a:0",
                         "-c","copy","-f","flv",endpoint,timeout=35,**options)
            received=rx.wait(timeout=20)
        finally:
            if rx.poll() is None:
                rx.kill()
                rx.wait(timeout=10)
    _,info=command("ffprobe","-v","error","-count_frames","-show_entries",
                   "stream=codec_name,nb_read_frames,sample_rate","-of","json",output,**options)
    streams=json.loads(info)["streams"]
    def picture_digest(p):
        status,value=command(*common,"-xerror","-threads","2","-i",p,"-map","0:v:0",
                             "-c:v","rawvideo","-threads","2","-f","hash","-hash","sha256","-",
                             timeout=45,**options)
        if status or not value.startswith("SHA256=") or len(value)!=71:
            raise ValueError("picture check failed")
        return value
    decoded,_=command(*common,"-xerror","-threads","2","-i",output,
                      "-map","0:v:0","-map","0:a:0","-f","null","-",timeout=45,**options)
    same=picture_digest(source)==picture_digest(output)
    ok=([s["codec_name"] for s in streams]==["h264","aac"] and
        int(streams[0]["nb_read_frames"])==60 and int(streams[1]["nb_read_frames"])>=90 and
        streams[1]["sample_rate"]=="48000" and rc==received==decoded==0 and same)
    return dict(tested=True,loopback_listener=True,tx_rc=rc,rx_rc=received,decode_rc=decoded,
                same_decoded_video=same,streams=streams,passed=ok)


def controlled_faults():
    initial = snapshot()
    emit("initial", **initial)
    if not (initial["uds"] is True and initial["sway"]==initial["coordinator"]=="active"
            and len(initial["kiosk"])==1 and initial["windows"]>0):
        raise RuntimeError("unhealthy starting desktop")
    renderer_trial(initial)
    current=snapshot()
    if len(current["kiosk"]) == 1 and current["windows"] > 0 and exit_app(current["kiosk"][0],False):
        time.sleep(15)
        emit("kiosk_process_exit_15s", old_pid=current["kiosk"][0], **snapshot())
    else:
        emit("kiosk_process_not_run",**current)
    for unit, tag in ((SWAY, "sway"), (COORD, "coordinator")):
        pid = int(service(unit, "MainPID"))
        if not safe_trial() or pid < 2 or str(pid) != service(unit, "MainPID"):
            raise RuntimeError("unit identity")
        begin = time.monotonic()
        # Target just this named service inside the expendable proof VM.
        rc, _ = command("systemctl", "kill", "--signal=KILL", "--kill-whom=main", unit)
        if rc:
            raise RuntimeError("unit fault request failed")
        ok = wait_for(lambda: service(unit,"MainPID") not in ("0","",str(pid)) and ready(), 90)
        emit(tag+"_exit", ready=ok, old_pid=pid, observed_s=round(time.monotonic()-begin,2), **snapshot())
    if not safe_trial() or command("systemctl","stop",SWAY,COORD,timeout=120)[0]:
        raise RuntimeError("could not isolate the service-down interval")
    emit("down", **snapshot())
    begin = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="creator-") as temp:
        script = Path(temp)/"media_probe.py"
        shutil.copyfile(CRED/"hx.media",script)
        script.chmod(0o644)
        Path(temp).chmod(0o755)
        edit = Path(temp)/"editor_probe.py"
        shutil.copyfile(CRED/"hx.editor",edit)
        edit.chmod(0o644)
        try:
            code, output = command("/usr/bin/python3","-IB",str(edit),timeout=185,user="nobody",group="nogroup",
                                   extra_groups=[],cwd="/tmp",env=dict(PATH="/usr/bin:/bin",HOME="/nonexistent",LANG="C"))
            emit("edit_failure_drill",rc=code,report=json.loads(output))
        except (ValueError, OSError, subprocess.SubprocessError) as error:
            emit("edit_failure_drill",error=type(error).__name__)
        import pwd
        owner=pwd.getpwnam("nobody")
        private=Path(temp)/"work"
        private.mkdir(mode=0o700)
        os.chown(private,owner.pw_uid,owner.pw_gid)
        clips=private/"synthetic"
        rc, output = command("/usr/bin/python3","-IB",str(script),"--nvenc","--seconds","2","--keep",clips,
                             timeout=300,user="nobody",group="nogroup",extra_groups=[],cwd="/tmp",
                             env=dict(PATH="/usr/bin:/bin",HOME="/nonexistent",LANG="C"))
        result = json.loads(output)
        for key, row in result.pop("results").items():
            emit("media_"+key, **row)
        emit("media", requested_gpu_exit=rc, uid="nobody", **result)
        try:
            replay=rtmp_file_test(clips)
            listeners=runpy.run_path(str(LIB/"healthcheck.py"))["tcp_listeners"]()
            emit("file_replay",listeners_after=listeners,**replay)
        except (ValueError,IndexError,KeyError,OSError,subprocess.SubprocessError) as error:
            emit("file_replay",error=type(error).__name__)
        mov=Path(temp)/"mov_probe.py"
        shutil.copyfile(CRED/"hx.mov",mov)
        mov.chmod(0o644)
        try:
            code, output=command("/usr/bin/python3","-IB",str(mov),"--from-pattern",
                                 timeout=180,user="nobody",group="nogroup",extra_groups=[],cwd="/tmp",
                                 env=dict(PATH="/usr/bin:/bin",HOME="/nonexistent",LANG="C"))
            result=json.loads(output)
            for name,row in result.pop("variants").items():
                emit("mov_"+name,**row)
            emit("mov",rc=code,uid="nobody",**result)
        except (ValueError,OSError,subprocess.SubprocessError) as error:
            emit("mov",error=type(error).__name__)
    # Keep the service outage long enough to take concurrent external samples.
    time.sleep(max(0,25-(time.monotonic()-begin)))
    emit("during", **snapshot())
    time.sleep(max(15,60-(time.monotonic()-begin)))
    emit("still_down", **snapshot())
    if not safe_trial() or command("systemctl","start",COORD,SWAY,timeout=120)[0]:
        raise RuntimeError("could not start guest services")
    restored = wait_for(ready,90)
    emit("restored", ready=restored, **snapshot())


if __name__ == "__main__":
    if not safe_trial() or (CRED/"hx.recovery").exists() or (CRED/"hx.session").exists():
        raise SystemExit("Refusing to run outside the isolated offline proof.")
    try:
        emit("start")
        wait_for(ready,60)
        inspect_system()
        driver_matches()
        emit("arm_recording")
        # Give the independent host time to start media before the first process failure.
        # Actual overlap is verified from timestamps even if startup takes longer.
        time.sleep(30)
        controlled_faults()
        emit("finished")
    except Exception as ex:
        import traceback
        emit("lab_error",error=type(ex).__name__,line=traceback.extract_tb(ex.__traceback__)[-1].lineno)
    finally:
        if safe_trial():
            command("systemctl","--no-block","poweroff")

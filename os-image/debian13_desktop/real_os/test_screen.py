"""The basic and the safe screen, really drawn: the image's own X server, GNOME Shell, Sway, Mesa and NVIDIA libraries, on a pretend
/dev/fb0 that is a plain file. No root, no virtual PC. What starts them and what they may see is read from the shipped files.

  python3 -B test_screen.py tools ~/hx-screen                         unpacks what it needs (about 2.5 GB; tcc, 0.3 MB, is downloaded)
  HX_SCREEN_TOOLS=~/hx-screen python3 -B -m unittest test_screen      about 4 minutes

It cannot show: GDM, logind, udev, AppArmor, a real /dev/fb0. That is for the virtual PC."""
import gzip
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import unittest
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
OVERLAY = HERE / "overlay"
UNITS = OVERLAY / "etc/systemd/system"
TOOLS = os.environ.get("HX_SCREEN_TOOLS")
WANT = """gnome-shell gnome-session-xsession sway swaybg xserver-xorg-core xserver-xorg-video-fbdev xserver-xorg-input-libinput gir1.2-gtk-3.0 gir1.2-webkit2-4.1
python3-gi libgl1-mesa-dri mesa-vulkan-drivers fonts-noto-core dbus-user-session adwaita-icon-theme nvidia-driver-libs""".split()

FB = r"""
/* Test only: a pretend efifb. /dev/fb0 is the plain file /out/fb.raw, /dev/tty* says yes to everything. */
typedef unsigned int u32; typedef unsigned short u16; typedef unsigned long ul;
#define W 1280
#define H 800
extern void *dlsym(void*,const char*); extern int strcmp(const char*,const char*); extern int strncmp(const char*,const char*,ul);
extern void *memset(void*,int,ul); extern char *strcpy(char*,const char*); extern int *__errno_location(void); extern int dprintf(int,const char*,...);
extern char *getenv(const char*);
struct bf{u32 off,len,msb;};
struct var{u32 xres,yres,xv,yv,xo,yo,bpp,gray;struct bf r,g,b,a;u32 nonstd,act,hh,ww,acc,pix,l,ri,u,lo,hs,vs,sync,vmode,rot,cs,res[4];};
struct fix{char id[16];ul start;u32 len,type,aux,visual;u16 xp,yp,yw;u32 ll;ul mm;u32 mml,acc;u16 cap,res[2];};
static int kind[1024];
static int op(const char*name,const char*p,int f,int m){
 int(*o)(const char*,int,...)=dlsym((void*)-1l,name);int k=0;
 if(!strcmp(p,"/dev/fb0")){p="/out/fb.raw";k=1;f=2;} else if(!strncmp(p,"/dev/tty",8)){p="/dev/null";k=2;f=2;}
 int fd=o(p,f,m); if(k&&fd>=0&&fd<1024){kind[fd]=k; dprintf(2,"fake: opened kind %d\n",k);} return fd;}
int open(const char*p,int f,int m){return op("open",p,f,m);}
int open64(const char*p,int f,int m){return op("open64",p,f,m);}
int close(int fd){int(*c)(int)=dlsym((void*)-1l,"close");if(fd>=0&&fd<1024)kind[fd]=0;return c(fd);}
int ioctl(int fd,ul r,void*a){int k=fd>=0&&fd<1024?kind[fd]:0;
 if(k==1){ if(r==0x4600||r==0x4601){struct var*x=a;if(r==0x4600){memset(x,0,sizeof *x);x->xres=x->xv=W;x->yres=x->yv=H;x->bpp=32;x->r.off=16;x->g.off=8;x->a.off=24;x->r.len=x->g.len=x->b.len=x->a.len=8;}return 0;}
  if(r==0x4602){struct fix*x=a;memset(x,0,sizeof *x);strcpy(x->id,"EFI VGA");x->len=W*H*4;x->visual=2;x->ll=W*4;return 0;}
  if(r==0x4604||r==0x4605||r==0x4606||r==0x4611){ if(r==0x4606||r==0x4611){*__errno_location()=22;return -1;} return 0;} *__errno_location()=25;return -1;}
 if(k==2){ if(r==0x5603){u16*s=a;s[0]=7;s[1]=0;s[2]=255;} if(r==0x5600)*(int*)a=7; if(r==0x4b3b||r==0x4b44)*(int*)a=0; return 0;}
 int(*i)(int,ul,...)=dlsym((void*)-1l,"ioctl");return i(fd,r,a);}
long readlink(const char*p,char*b,ul n){ if(!strcmp(p,"/sys/class/graphics/fb0/device/subsystem")){strcpy(b,"../../../bus/platform");return 21;} long(*r)(const char*,char*,ul)=dlsym((void*)-1l,"readlink");return r(p,b,n);}
"""

# Every program below runs in here: own users, mounts, processes and network.
INSIDE = r"""
cd "$TOOLS"
mount -t tmpfs -o mode=755 tmpfs root/dev; for d in null zero full random urandom tty; do touch root/dev/$d; mount --bind /dev/$d root/dev/$d; done
touch root/dev/fb0; mount --bind /dev/null root/dev/fb0; mkdir root/dev/shm root/dev/pts; mount -t tmpfs tmpfs root/dev/shm; mount --rbind /dev/pts root/dev/pts
ln -s pts/ptmx root/dev/ptmx; ln -s /proc/self/fd root/dev/fd
mount -t proc proc root/proc; mount -t tmpfs -o mode=755 tmpfs root/run; mount -t tmpfs tmpfs root/tmp; mount --bind out root/out; mount --rbind "$SRC" root/src
mount -t sysfs sysfs root/sys; mount -t tmpfs tmpfs root/sys/class/graphics; mkdir root/sys/class/graphics/fb0
for x in virtual_size=1280,800 bits_per_pixel=32 stride=5120; do echo ${x#*=} > root/sys/class/graphics/fb0/${x%=*}; done
# The shipped files over the packages', only in here.
for d in usr/libexec usr/share/X11/xorg.conf.d etc/hexgenie usr/share/hexgenie; do
  mkdir -p root/$d root/tmp/lay/$d root/tmp/work/$d; low=
  for s in "$SRC/real_os/overlay/$d" "$SRC/rootfs_overlay/$d"; do [ ! -d "$s" ] || { mkdir -p root/tmp/lay/$d; cp -r "$s/." root/tmp/lay/$d/; }; done
  cp -rn root/$d/. root/tmp/lay/$d/ 2>/dev/null; mount --bind root/tmp/lay/$d root/$d
done
chmod -R a+rx root/usr/libexec/hexgenie
exec chroot root /usr/bin/env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin HOME=/tmp LANG=C.UTF-8 bash /out/run.sh
"""

START = r"""
cd /out; tcc -nostdlib -shared -o fb.so fb.c || exit 9
truncate -s 0 fb.raw; truncate -s $((1280*800*4)) fb.raw
printf '#!/bin/sh\nexport LD_PRELOAD=/out/fb.so\nexec /usr/lib/xorg/Xorg "$@"\n' > /tmp/wrap; chmod 755 /tmp/wrap
rm -f x.log; touch /tmp/empty; chmod 0 /tmp/empty; mkdir -p /tmp/.X11-unix /run/dbus; chmod 1777 /tmp/.X11-unix
ask() { python3 /out/health.py "$@"; }
till() { for i in $(seq 30); do s=$(ask "$@"); case "$s" in *True*one*) break ;; esac; sleep 2; done; echo "$s"; }
"""

HEALTH = r"""
import builtins, importlib.util, sys
sys.path.insert(0, "/usr/libexec/hexgenie")
spec = importlib.util.spec_from_file_location("health", "/usr/libexec/hexgenie/troll-health.py")
h = importlib.util.module_from_spec(spec); spec.loader.exec_module(h)
link, one, name, front = h.os.readlink, h.one_colour, sys.argv[1], sys.argv[2]
h.os.readlink = lambda p: "/dev/fb0" if link(p).endswith("/fb.raw") else link(p)      # the pretend picture
h.one_colour = lambda: one("/out/fb.raw")
h.open = lambda p, *a, **k: __import__("io").StringIO(front) if p == "/sys/class/tty/tty0/active" else builtins.open(p, *a, **k)
h.safe.seat = lambda: {"Type": "x11", "Active": "yes", "User": "0"}
if name == "bars":                                                                      # rows of the picture that are the words' orange, or STOP's red
    from collections import Counter
    b = open("/out/fb.raw", "rb").read(); first = [b[y * 5120 + 4 * 900:y * 5120 + 4 * 900 + 3] for y in range(200)]
    print("BARS", sum(p[2] > 240 and 140 < p[1] < 190 and p[0] < 40 for p in first) // 30, sum(120 < p[2] < 200 and p[1] < 40 and p[0] < 40 for p in first) // 30); sys.exit()
print("SEEN", name, front, getattr(h, name)(), "one_colour", h.one_colour())
"""


def cut(unit, key):
    """All values of this key in a shipped unit, with its drop-ins."""
    files = [p for p in (UNITS / unit, *sorted((UNITS / (unit + ".d")).glob("*.conf"))) if p.exists()]
    return [v for p in files for v in re.findall(rf"(?m)^{key}=(.+)$", p.read_text("utf8"))]


def hidden():
    """The shipped mounts of the basic screen, as mount commands. /run/systemd/inaccessible/reg is an empty file nobody may read."""
    rows = []
    for p in sorted(UNITS.glob("*.mount")):
        what, where = cut(p.name, "What")[0], cut(p.name, "Where")[0]
        assert what == "/run/systemd/inaccessible/reg" and "ConditionKernelCommandLine=troll.graphics=basic" in p.read_text("utf8"), p
        rows.append(f"mount --bind /tmp/empty {where} || echo NOTHIDDEN {where}")
    return "\n".join(rows) + "\n"


def run(script, seconds=110):
    out = Path(TOOLS, "out"); out.mkdir(exist_ok=True)
    for name, text in (("fb.c", FB), ("health.py", HEALTH), ("run.sh", START + script)):
        (out / name).write_text(text)
    p = subprocess.run(["unshare", "-r", "-m", "-p", "-n", "-i", "--fork", "--kill-child", "bash", "-c", INSIDE], capture_output=True, text=True, timeout=seconds,
                       env={"PATH": os.environ["PATH"], "TOOLS": TOOLS, "SRC": str(HERE.parent)}, errors="replace")
    return p.stdout + p.stderr


@unittest.skipUnless(TOOLS, "needs HX_SCREEN_TOOLS")
class Drawn(unittest.TestCase):
    maxDiff = None
    X = "/tmp/wrap :0 vt2 -background none -noreset -nolisten tcp -keeptty -auth /tmp/key -logfile /out/x.log > /out/x.out 2>&1 &\nfor i in $(seq 80); do grep -qE 'GLX: Initialized|Server terminated' /out/x.log && break; sleep .5; done; sleep 1\n"
    KEY = "{ printf '\\377\\377\\000\\000\\000\\000\\000\\022MIT-MAGIC-COOKIE-1\\000\\020'; head -c 16 /dev/urandom; } > /tmp/key\n"

    def test_the_nvidia_libraries_crash_x_and_the_shipped_mounts_prevent_it(self):
        """29 Dec 2026, virtual PC: black. The X server died in libnvidia-egl-gbm at every start, because the driver was off."""
        self.assertTrue(list(Path(TOOLS, "root/usr/lib/x86_64-linux-gnu").glob("libEGL_nvidia.so.*")), "the libraries must be here")
        for hide, alive in (("", False), (hidden(), True)):
            said = run(hide + self.KEY + self.X + "pgrep -x Xorg >/dev/null && echo ALIVE; grep -oE 'libEGL_nvidia|GLX: Initialized DRISWRAST' x.log | sort -u")
            self.assertEqual(("ALIVE" in said, "libEGL_nvidia" in said, "Initialized DRISWRAST" in said), (alive, not alive, alive), said[-2000:])

    def test_gnome_shell_can_be_seen(self):
        said = run(hidden() + self.KEY + self.X + r"""
ask shell_shown tty2
export DISPLAY=:0 XAUTHORITY=/tmp/key XDG_RUNTIME_DIR=/run/user/1000 XDG_SESSION_TYPE=x11 XDG_CURRENT_DESKTOP=GNOME XDG_SESSION_CLASS=user; mkdir -p -m700 $XDG_RUNTIME_DIR
dbus-daemon --session --fork --nopidfile --address=unix:path=/run/dbus/system_bus_socket
cat > /tmp/in.sh <<'I'
gnome-shell > /out/shell.log 2>&1 &
echo; for i in $(seq 30); do s=$(python3 /out/health.py shell_shown tty2); case $s in *True*one*) break ;; esac; sleep 2; done; echo $s; python3 /out/health.py shell_shown tty3
grep -hoE "lib(EGL|GLX)_(mesa|nvidia)" /proc/$(pgrep -x gnome-shell)/maps | sort -u
I
timeout 90 dbus-run-session -- bash /tmp/in.sh 2>/dev/null""", 150)
        self.assertEqual(re.findall("SEEN .*", said), ["SEEN shell_shown tty2 False one_colour True", "SEEN shell_shown tty2 True one_colour False",
                                                       "SEEN shell_shown tty3 False one_colour False"], said[-2000:])
        self.assertEqual((said.count("libEGL_mesa"), said.count("_nvidia")), (1, 0), said[-2000:])

    def test_the_safe_screen_can_be_seen(self):
        """Started as the two shipped units do it: same programs, folders, sockets. Then the same without Sway, and without X."""
        x, sway = "troll-safe-x.service", "hexgenie-sway.service"
        self.assertEqual(cut(x, "BindPaths"), ["/run/troll-screen/x:/tmp/.X11-unix"])
        self.assertEqual(cut(sway, "BindPaths"), ["/run/troll-screen:/run/hexgenie/xdg"])
        env = " ".join(e for e in cut(sway, "Environment") if "=" in e)
        folders = re.findall(r"(?m)^d (\S+) (\d+) hexgenie", (OVERLAY / "etc/tmpfiles.d/troll-screen.conf").read_text())
        said = run(hidden() + "cp /tmp/wrap /tmp/lay/Xorg.wrap; touch /usr/lib/xorg/Xorg.wrap; mount --bind /tmp/wrap /usr/lib/xorg/Xorg.wrap\n"
                   + "".join(f"mkdir -p -m {mode[-3:]} {at}\n" for at, mode in folders) + f"""
mkdir -p -m 700 /run/hexgenie/xdg /run/hexgenie/tmp /tmp/h
unshare -m --propagation unchanged sh -c 'mount --bind /run/troll-screen/x /tmp/.X11-unix; exec sh {cut(x, "ExecStart")[-1]}' > /out/x.out 2>&1 &
sleep 5; ask safe_shown tty7
unshare -m --propagation unchanged sh -c 'mount --bind /run/troll-screen /run/hexgenie/xdg
export XDG_RUNTIME_DIR=/run/hexgenie/xdg HOME=/tmp/h TMPDIR=/run/hexgenie/tmp WLR_LIBINPUT_NO_DEVICES=1 {env}; export SWAYSOCK={dict(e.split("=", 1) for e in env.split() if "=" in e)["SWAYSOCK"]}
exec sh {cut(sway, "ExecStart")[-1]}' > /out/sway.out 2>&1 &
till safe_shown tty7; ask safe_shown tty1
echo OUTSIDE $(ls -A /run/hexgenie/xdg | wc -l) $(ls -A /tmp/.X11-unix | wc -l) $(stat -c %a /run/troll-screen /run/troll-screen/key)
SWAYSOCK=/run/troll-screen/sway-ipc.sock swaymsg -t get_outputs -r | grep -oE '"name": "[A-Z0-9-]*"'
grep -a "@/tmp/.X11-unix" /proc/net/unix && echo ABSTRACT
XDG_RUNTIME_DIR=/run/troll-screen python3 -IB {cut("troll-safe-words.service", "ExecStart")[0]} > /out/words.out 2>&1 &
sleep 12; ask bars x; mkdir -p /run/troll-stop-keys; touch /run/troll-stop-keys/STOP; sleep 6; ask bars x; cp fb.raw stop.raw; rm /run/troll-stop-keys/STOP; sleep 6; ask bars x
pkill -x sway; sleep 1; ask safe_shown tty7""")
        self.assertEqual(re.findall("SEEN safe_shown (.*) one", said), ["tty7 False", "tty7 True", "tty1 False", "tty7 False"], said[-3000:])
        self.assertIn("OUTSIDE 0 0 700 600", said)                                             # the core sees only the empty folders
        self.assertEqual(re.findall("BARS .*", said), ["BARS 2 0", "BARS 2 1", "BARS 2 0"], "two lines, and a third for as long as STOP is on\n" + said[-1500:])
        self.assertIn('"name": "X11-1"', said)
        self.assertNotIn("HEADLESS", said)
        self.assertNotIn("ABSTRACT", said)


def tools(to):
    sys.path[:0] = [str(HERE), str(HERE.parent)]
    import pins
    from common import BUILDER8
    root = to / "root"; root.mkdir(parents=True)
    data = gzip.open(BUILDER8 / "root.cpio.gz").read()
    i = 0
    while True:                                                                                # the base system, without its kernel modules
        h = [int(data[i + 6 + 8 * k:i + 14 + 8 * k], 16) for k in range(13)]
        name = data[i + 110:i + 110 + h[11] - 1].decode()
        at = i + 110 + h[11] + 3 & ~3
        i = at + h[6] + 3 & ~3
        if name == "TRAILER!!!":
            break
        p = root / name.lstrip("./")
        if "lib/modules/" in name:
            continue
        if stat.S_ISDIR(h[1]):
            p.mkdir(parents=True, exist_ok=True)
        elif stat.S_ISLNK(h[1]):
            p.parent.mkdir(parents=True, exist_ok=True); p.is_symlink() or p.symlink_to(data[at:at + h[6]].decode())
        elif stat.S_ISREG(h[1]):
            p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(data[at:at + h[6]]); p.chmod(h[1] & 0o777 | 0o600)
    rows, base, _, _ = pins.sources()
    lock = {p["name"]: p for p in json.loads(pins.LOCK.read_text())["packages"]}
    for name in pins.apt.resolve(rows, base, sorted(WANT))[0]:
        if name in lock and not name.startswith(("firmware", "linux-image")):
            subprocess.run(["dpkg-deb", "-x", str(pins.path_of(lock[name])), str(root)], check=True)
    tcc = urllib.request.urlopen(rows["tcc"]["_base"] + rows["tcc"]["Filename"]).read()
    assert hashlib.sha256(tcc).hexdigest() == rows["tcc"]["SHA256"]
    (to / "tcc.deb").write_bytes(tcc)
    subprocess.run(["dpkg-deb", "-x", str(to / "tcc.deb"), str(root)], check=True)
    for d in ("out", "src"):
        (root / d).mkdir(exist_ok=True)
    (to / "out").mkdir()
    subprocess.run(["unshare", "-r", "chroot", str(root), "/usr/bin/env", "-i", "PATH=/usr/sbin:/usr/bin", "sh", "-c", "ldconfig; glib-compile-schemas /usr/share/glib-2.0/schemas; "
                    "/usr/lib/x86_64-linux-gnu/gdk-pixbuf-2.0/gdk-pixbuf-query-loaders --update-cache; gio-querymodules /usr/lib/x86_64-linux-gnu/gio/modules; "
                    "update-mime-database /usr/share/mime; dbus-uuidgen > /etc/machine-id"], check=False)


if __name__ == "__main__":
    if sys.argv[1:2] == ["tools"]:
        tools(Path(sys.argv[2]).expanduser().absolute())
    else:
        unittest.main()

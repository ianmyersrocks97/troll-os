#!/usr/bin/python3 -IB
"""Virtual-machine test only. Never in a real image. Reports facts on the serial line; build.py decides."""
import json, os, socket, subprocess, time
def sh(c, t=60):
    try:
        p = subprocess.run(["/bin/sh", "-c", c], capture_output=True, text=True, timeout=t)
        return [p.returncode, (p.stdout + p.stderr).strip()[-700:]]
    except subprocess.TimeoutExpired:
        return ["timeout", ""]
time.sleep(12)
mark = "/home/trolltest/kept.txt"
r = {"kept_from_last_start": os.path.exists(mark), "boot_id": open("/proc/sys/kernel/random/boot_id").read().strip()}
sh(f"runuser -u trolltest -- sh -c 'date >> {mark}'; sync")
r["net"] = sh("nmcli -t -f DEVICE,TYPE,STATE device; cat /etc/resolv.conf")
r["web"] = sh("runuser -u trolltest -- curl -sS -o /dev/null -w '%{http_code}' https://deb.debian.org/debian/dists/trixie/InRelease")
pid = sh("systemctl show -p MainPID --value hexgenie-coordinator.service")[1]
r["core_web"] = sh(f"nsenter -t {pid} -n curl -sS -m 5 -o /dev/null https://deb.debian.org/")
r["listeners"] = sh("ss -lntuH")
r["root_write"] = sh("touch /usr/x")
r["shell"] = sh("pgrep -a -x gnome-shell; loginctl list-sessions --no-legend; busctl --user -M trolltest@ list 2>/dev/null | grep -c org.gnome.Shell")
r["disk"] = sh("lsblk -nro NAME,TRAN,PARTLABEL,MOUNTPOINTS; df -h / /state | cat")
r["nvidia_files"] = sh("modinfo -F version nvidia; ls /lib/firmware/nvidia")
r["nvidia_load"] = sh("modprobe nvidia; dmesg | grep -i nvidia | tail -4")
r["failed"] = sh("systemctl --failed --no-legend --plain")
r["firmware"] = sh("ls /lib/firmware/rtl_nic | grep 8125; ls /lib/firmware/mediatek | grep -i 7961")
r["firefox"] = sh("firefox-esr --version")
with open("/dev/ttyS0", "w") as t:
    t.write("\nHX_TROLL_PROOF:" + json.dumps(r) + "\n")
sh("rm -f /etc/hexgenie/never"); time.sleep(100)  # the host photographs the screen in this time
sh("systemctl poweroff")

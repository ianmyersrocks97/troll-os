#!/bin/bash
# Builds the real-PC Troll OS disk. Runs as PID 1 in the disposable, network-less builder VM (see build.py).
#   vda target disk   vdb payload (read-only)
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LANG=C LC_ALL=C SOURCE_DATE_EPOCH=1797292800
KVER=6.12.121+deb13-amd64
step() { CUR=$1; echo "HX_BUILD_STEP:$1" > /dev/console; }
fail() { echo "HX_BUILD_FAIL:{\"step\":\"${CUR:-?}\",\"line\":$1}" > /dev/console; tail -25 /tmp/log > /dev/console 2>/dev/null || true
  sync; echo o > /proc/sysrq-trigger; sleep 30; }
trap 'fail $LINENO' ERR

# A real image has no account, no password and no automatic login. The person makes their own.
# Every search must have read everything: a file it could not read stops the build like a find does.
nobody_yet() {
  awk -F: '/^root:/ { seen = 1 } $3 >= 1000 && $3 < 60000 { bad = 1 } END { exit bad || !seen }' "$1/etc/passwd" || { echo "a person's account is in the image, or the list could not be read"; return 1; }
  awk -F: '/^root:/ { seen = 1 } $2 !~ /^[!*]/ { bad = 1 } END { exit bad || !seen }' "$1/etc/shadow" || { echo "an account in the image has a password, or needs none, or the list could not be read"; return 1; }
  nothing "someone is logged in automatically" -rqiE '^[[:space:]]*(Automatic|Timed)Login(Enable)?[[:space:]]*=[[:space:]]*[^f[:space:]]' "$1/etc/gdm3" || return 1
  [ -d "$1/usr/libexec/hexgenie" ] && [ ! -e "$1/usr/libexec/hexgenie/test" ] || { echo "test tools are in the image"; return 1; }
}
# nothing <what it means> <grep arguments>: only "read it all, found nothing" (1) is good. 0 is a find, 2 a read error.
nothing() {
  local rc=0; grep "${@:2}" || rc=$?
  [ "$rc" = 1 ] || { echo "$1 (search ended with $rc)"; return 1; }
}
no_update_key() {
  nothing "the image trusts an update certificate, but no release key is approved" -rlE -e '-----BEGIN ([A-Z]+ )*CERTIFICATE-----' -e '^[[:space:]]*(path|directory)[[:space:]]*=' "$1/etc/rauc"
}
# Every service that a package wants on is on, switched off on purpose (masked), or named here. The first start switches nothing
# on by itself (00-troll.preset), so a service nobody named would be off without a word. That is how printing was lost once.
#   Started by the first program that asks for it (D-Bus):  accounts-daemon power-profiles-daemon udisks2 upower wpa_supplicant
#   cups.service:       cups.socket starts it when something wants to print, cups.path when saved work is waiting
#   e2scrub_all:        checks ext4 on LVM only, and Troll OS has no LVM
#   grub-common:        clears a GRUB setting that our own menu does not use
#   netavark-*, podman-*: container network helper, automatic updates and restarts. Containers start only when asked
#   seatd:              for the kiosk image; GNOME gets the screen from logind
#   time-wait-sync:     would hold the start until the clock is set, which never happens offline
LEFT_OFF="accounts-daemon.service power-profiles-daemon.service udisks2.service upower.service wpa_supplicant.service cups.service
 e2scrub_all.timer grub-common.service netavark-dhcp-proxy.service netavark-dhcp-proxy.socket netavark-firewalld-reload.service
 podman-auto-update.service podman-auto-update.timer podman-clean-transient.service podman-restart.service seatd.service
 systemd-time-wait-sync.service"
MUST_BE_ON="NetworkManager.service NetworkManager-dispatcher.service bluetooth.service nftables.service systemd-timesyncd.service
 fstrim.timer apparmor.service cups.socket cups.path nvidia-persistenced.service hexgenie-apparmor-load.service
 hexgenie-coordinator.service hexgenie-host-policy.service troll-health.service troll-door.service troll-door.path
 troll-accounts.service troll-spare.service troll-scout.socket troll-resolvers.path troll-models.socket troll-models-keep.socket
 troll-stop.socket troll-stop.service troll-stop-fallback.path troll-stop-fallback.service troll-stop-keys.service troll-watch.service troll-graphics.service troll-graphics-due.service usr-share-glvnd-egl_vendor.d-10_nvidia.json.mount usr-share-vulkan-icd.d-nvidia_icd.json.mount troll-ai.target
 troll-backup.timer troll-modules.service troll-update-result.service troll-evidence.service troll-sleep.service
 troll-safety.socket troll-eco-door.socket systemd-pstore.service"
services_decided() {
  local at="$1/etc/systemd/system" wants="$1/var/lib/systemd/deb-systemd-helper-enabled" f u n=0
  for f in "$wants"/*.dsh-also; do
    [ -f "$f" ] || { echo "the list of what packages want on could not be read"; return 1; }
    n=$((n + 1)); u=$(basename "$f" .dsh-also)
    case " $(echo $LEFT_OFF) " in *" $u "*) continue;; esac
    [ -n "$(find "$at" -type l \( -name "$u" -o -lname "*/$u" \))" ] || { echo "$u: its package wants it on, it is off, and nobody decided that"; return 1; }
  done
  for u in $MUST_BE_ON; do
    [ -n "$(find "$at" -mindepth 1 -type l -lname "*/$u" ! -lname /dev/null)" ] && [ ! "$at/$u" -ef /dev/null ] || { echo "$u is not switched on"; return 1; }
  done
}
no_private_key() {
  nothing "a private key is in the image" -ralE -e '-----BEGIN ([A-Z]+ )*PRIVATE KEY-----[[:space:]]*$' "$1/etc" "$1/usr/lib/hexgenie" "$1/usr/libexec" "$1/var/lib" "$1/root"
}

mount -t proc proc /proc; mount -t sysfs sysfs /sys; mount -t devtmpfs devtmpfs /dev || true
mkdir -p /dev/pts /run /tmp /payload /t; mount -t tmpfs tmpfs /run; mount -t tmpfs tmpfs /tmp
for m in virtio_pci virtio_blk ext4 vfat nls_cp437 nls_ascii; do modprobe $m || true; done
for i in $(seq 1 50); do [ -b /dev/vdb ] && break; sleep 0.2; done
mount -o ro /dev/vdb /payload

step tools
mkdir -p /opt/hx; for p in gdisk e2fsprogs libext2fs2t64 libcom-err2 libpopt0 libss2 dosfstools; do
  dpkg-deb -x /payload/debs/${p}_*.deb /opt/hx; done
export LD_LIBRARY_PATH=/opt/hx/usr/lib/x86_64-linux-gnu PATH=/opt/hx/usr/sbin:/opt/hx/usr/bin:$PATH

step partition
read -r ROOT_MIB STATE_MIB < /payload/sizes
FIRST=HEXGENIE_BIOS; [ ! -f /payload/proof ] || FIRST=TROLL_TEST_ONLY  # the installer refuses an image with this name
sgdisk --zap-all /dev/vda >/dev/null
sgdisk -a 2048 -n1:2048:+2M -t1:ef02 -c1:$FIRST -n2:0:+512M -t2:8300 -c2:HEXGENIE_BOOT \
  -n3:0:+${ROOT_MIB}M -t3:8300 -c3:HEXGENIE_ROOT_A -n4:0:+${ROOT_MIB}M -t4:8300 -c4:HEXGENIE_ROOT_B \
  -n6:0:+512M -t6:ef00 -c6:HEXGENIE_ESP -n5:0:+${STATE_MIB}M -t5:8300 -c5:HEXGENIE_STATE /dev/vda >/dev/null
blockdev --rereadpt /dev/vda; sleep 1
mkfs.ext4 -q -F -m 0 -L HEXGENIE_BOOT /dev/vda2; mkfs.ext4 -q -F -m 0 -L HEXGENIE_ROOT_A /dev/vda3
mkfs.ext4 -q -F -m 0 -L HEXGENIE_STATE /dev/vda5; mkfs.vfat -F 32 -n HX_EFI /dev/vda6 >/dev/null

step base
mount /dev/vda3 /t
(cd /t && zcat /payload/root.cpio.gz | cpio -idm --quiet --no-absolute-filenames)
tar -xpf /payload/payload.tar -C /t --no-same-owner --numeric-owner
printf '#!/bin/sh\nexit 101\n' > /t/usr/sbin/policy-rc.d; chmod 755 /t/usr/sbin/policy-rc.d
mkdir -p /t/{proc,sys,dev,run,tmp,state,home,media,mnt/debs,var/tmp}
mount --bind /dev /t/dev; mount -t devpts devpts /t/dev/pts || true
mount -t proc proc /t/proc; mount -t sysfs sysfs /t/sys; mount -t tmpfs tmpfs /t/run; mount -t tmpfs tmpfs /t/tmp
for b in py3compile py3clean; do chroot /t dpkg-divert --local --rename --add /usr/bin/$b >/dev/null
  printf '#!/bin/sh\nexit 0\n' > /t/usr/bin/$b; chmod 755 /t/usr/bin/$b; done
chroot /t dpkg-divert --local --rename --add /usr/sbin/make-ssl-cert >/dev/null
printf '#!/bin/sh\nexit 0\n' > /t/usr/sbin/make-ssl-cert; chmod 755 /t/usr/sbin/make-ssl-cert
mount --bind /payload /t/mnt/debs
rm -f /t/etc/apt/sources.list.d/* || true
echo 'deb [trusted=yes] file:/mnt/debs ./' > /t/etc/apt/sources.list

step packages
APT="-o APT::Sandbox::User=root -o Acquire::Languages=none -o Dpkg::Use-Pty=0"
chroot /t apt-get $APT update > /tmp/log 2>&1
chroot /t /usr/bin/env DEBIAN_FRONTEND=noninteractive DEBCONF_NONINTERACTIVE_SEEN=true \
  apt-get install -y --no-install-recommends $APT -o Dpkg::Options::=--force-confold -o Dpkg::Options::=--force-unsafe-io \
  $(cat /payload/names.txt) > /tmp/log 2>&1

PRIVATE_MARK=/usr/share/troll-os/PRIVATE-IMAGE
[ -f /payload/owner ] || test ! -e /t/usr/share/troll-os/games
if [ -f /payload/owner ]; then
  step owner
  test ! -e /payload/proof
  test -d /payload/private-reranker
  test -d /payload/dictation
  test -d /payload/kokoro
  test -s /t/usr/share/hexgenie/local-tools.lock
  test -s /t/usr/share/troll-os/gesture-lab.html
  test -s /t/usr/share/applications/troll-gesture-lab.desktop
  test -x /t/usr/bin/firefox-esr
  test -s /t/usr/share/applications/troll-sandbox.desktop
  test -s /t/usr/share/applications/troll-haunt.desktop
  (cd /t/usr/share/troll-os/games && sha256sum -c SHA256SUMS)
  test ! -e /t/etc/systemd/system/troll-proof.service
  # This stays in the image, whatever the file around it is called. release/make_release.py looks for it.
  echo 'A private image for its owner. It has parts that may not be given to anybody else.' > /t$PRIVATE_MARK
else
  test ! -e /t$PRIVATE_MARK
fi
if [ -e /t/usr/share/hexgenie/local-tools.lock ]; then
  step speech
  test -f /payload/proof || test -f /payload/owner
  test -s /t/usr/share/doc/pocketsphinx-en-us/copyright
  test -s /t/usr/share/doc/pocketsphinx-en-us/changelog.Debian.gz
  PACK_DIFF=$(chroot /t dpkg --verify pocketsphinx-en-us)
  test -z "$PACK_DIFF"
  chroot /t espeak-ng --version > /tmp/log
fi

# No pack can enter via the general payload, including on a product build.
RERANK=/usr/share/hexgenie/models/Qwen3-Reranker-0.6B
test ! -e "/t$RERANK"
test ! -L "/t$RERANK"
if [ -e /payload/private-reranker ]; then
  step private-reranker
  test -f /payload/proof || test -f /payload/owner
  test -f /t/usr/share/hexgenie/local-tools.lock
  chroot /t /usr/bin/python3 -IB /mnt/debs/install_reranker.py
fi

# Whisper, the better offline listener. Same rule: only from its own checked folder.
WHISPER=/usr/share/hexgenie/models/whisper-base.en
test ! -e "/t$WHISPER"
test ! -L "/t$WHISPER"
if [ -e /payload/private-whisper ]; then
  step private-whisper
  test -f /payload/proof || test -f /payload/owner
  test -f /t/usr/share/hexgenie/local-tools.lock
  chroot /t /usr/bin/python3 -IB /mnt/debs/install_whisper.py
fi

if [ -e /payload/kokoro ]; then
  test -f /payload/owner
  test -d /payload/dictation
fi
for path in /usr/share/hexgenie/models/kokoro-en /usr/share/hexgenie/models/faster-whisper-small.en /usr/lib/hexgenie/private-dictation; do
  test ! -e "/t$path"
  test ! -L "/t$path"
done
if [ -e /payload/dictation ]; then
  step private-dictation
  test -f /payload/owner
  test ! -e /payload/proof
  chroot /t /usr/bin/python3 -IB /mnt/debs/install_dictation.py
fi

chat=Nanbeige4.3-3B-Q4_K_M.gguf
chat_folder=/t/usr/share/troll-os/private-chat
test ! -e "$chat_folder" && test ! -L "$chat_folder" || exit 1
if [ -e /payload/owner ]; then
  step private-chat
  test ! -e /payload/proof
  test -f "/payload/$chat"
  test ! -L "/payload/$chat"
  install -d -m 0755 "$chat_folder"
  install -m 0444 "/payload/$chat" "$chat_folder/$chat"
  echo "13e6af49c47760a4f05cb438ca6d0828ff351f937e9f3fd78ae87a54b23c67d8  $chat_folder/$chat" | sha256sum -c -
else
  test ! -e "/payload/$chat"
fi

step nvidia
# Compiled earlier in a separate offline VM for exactly this kernel. Unsigned: they load only once the owner enrols a key,
# or with Secure Boot off.
mkdir -p /t/lib/modules/$KVER/updates/nvidia
cp /payload/nvidia/*.ko /t/lib/modules/$KVER/updates/nvidia/
install -Dm644 /payload/nvidia/copyright /t/usr/share/doc/troll-nvidia/copyright
chroot /t depmod $KVER
[ "$(chroot /t modinfo -k $KVER -F version nvidia)" = "$(cat /payload/nvidia/VERSION)" ]
[ -d "/t/lib/firmware/nvidia/$(cat /payload/nvidia/VERSION)" ]

step configure
rm /t/usr/sbin/make-ssl-cert; chroot /t dpkg-divert --local --rename --remove /usr/sbin/make-ssl-cert >/dev/null
chroot /t systemd-sysusers
no_update_key /t > /tmp/log
echo uninitialized > /t/etc/machine-id; rm -f /t/var/lib/dbus/machine-id
echo troll > /t/etc/hostname
grep -q '127.0.1.1' /t/etc/hosts 2>/dev/null || printf '127.0.0.1 localhost\n127.0.1.1 troll\n::1 localhost\n' > /t/etc/hosts
echo 'en_US.UTF-8 UTF-8' > /t/etc/locale.gen
chroot /t locale-gen > /tmp/log 2>&1
chroot /t locale -a | grep -qx en_US.utf8 || { echo "en_US.UTF-8 was not made" > /tmp/log; false; }
rm -f /t/etc/default/locale /t/etc/locale.conf
echo LANG=en_US.UTF-8 > /t/etc/locale.conf; ln -s ../locale.conf /t/etc/default/locale
for w in 'zK8qwVn3Xr7tBm: OK' 'password: it is'; do
  echo "${w%%:*}" | chroot /t cracklib-check | grep -qF "$w" || { echo "the password check does not work: $w" > /tmp/log; false; }; done
ln -sf /run/NetworkManager/resolv.conf /t/etc/resolv.conf
chmod 755 /t/etc/initramfs-tools/scripts/local-bottom/hexgenie-state /t/etc/initramfs-tools/hooks/troll-first /t/usr/sbin/troll-sign /t/usr/sbin/troll-help
chroot /t systemctl set-default graphical.target
chroot /t systemctl mask cups-browsed.service avahi-daemon.service avahi-daemon.socket NetworkManager-wait-online.service \
  podman.socket podman.service ssl-cert.service systemd-firstboot.service apt-daily.timer apt-daily-upgrade.timer \
  e2scrub_reap.service
# The kiosk health check is a real file in /etc, which `systemctl mask` refuses to replace; troll-health takes its place.
ln -sf /dev/null /t/etc/systemd/system/hexgenie-healthcheck.service
# The desktop session starts its own speech helper; the system-wide copy only fails.
ln -sf /dev/null /t/etc/systemd/system/speech-dispatcherd.service
# NetworkManager owns every connection; the kiosk's networkd would only wait for one it does not manage.
chroot /t systemctl disable systemd-networkd.service systemd-networkd.socket systemd-networkd-wait-online.service
chroot /t systemctl disable hexgenie-sway.service 2>/dev/null || true
chroot /t systemctl enable NetworkManager.service bluetooth.service nftables.service systemd-timesyncd.service gdm3.service \
  hexgenie-apparmor-load.service hexgenie-coordinator.service hexgenie-host-policy.service troll-health.service \
  troll-door.service troll-door.path troll-accounts.service troll-spare.service troll-scout.socket \
  troll-resolvers.path cups.socket cups.path apparmor.service nvidia-persistenced.service \
  troll-models.socket troll-models-keep.socket
# Safety: STOP, the running watchdog, the basic screen, backups, updates, what went wrong, sleep (lane S).
chroot /t systemctl enable troll-stop.socket troll-stop.service troll-stop-fallback.path troll-stop-fallback.service troll-stop-keys.service troll-watch.service troll-graphics.service troll-graphics-due.service \
  usr-share-glvnd-egl_vendor.d-10_nvidia.json.mount usr-share-vulkan-icd.d-nvidia_icd.json.mount \
  troll-ai.target troll-backup.timer troll-modules.service troll-update-result.service troll-evidence.service troll-sleep.service \
  troll-safety.socket troll-eco-door.socket systemd-pstore.service
services_decided /t > /tmp/log
# Trollie opens after login, for every person. GNOME runs underneath.
chroot /t systemctl --global enable troll-home.service troll-open.socket
chroot /t dconf update
# Name and look. ID stays debian, so Debian security updates and driver packages still recognise the system.
sed -i -e 's/^PRETTY_NAME=.*/PRETTY_NAME="Troll OS"/' -e 's/^NAME=.*/NAME="Troll OS"/' -e '/^LOGO=/d' -e '$a LOGO=troll-os' \
  -e '/^IMAGE_VERSION=/d' -e "\$a IMAGE_VERSION=$(cat /payload/version)" /t/usr/lib/os-release
grep -q '^PRETTY_NAME="Troll OS"$' /t/etc/os-release; grep -q '^NAME="Troll OS"$' /t/etc/os-release; grep -q '^ID=debian$' /t/etc/os-release
grep -qE '^IMAGE_VERSION=20[0-9]{10}$' /t/usr/lib/os-release
# The welcome screens pick this icon by ID. Debian's copyright files stay.
find /t/usr/share/icons /t/usr/share/pixmaps -name 'emblem-debian*' -delete
mkdir -p /t/usr/share/icons/hicolor/256x256/emblems
for e in emblem-debian emblem-debian-white emblem-debian-symbolic; do
  ln -s ../apps/troll-os.png /t/usr/share/icons/hicolor/256x256/emblems/$e.png; done
chroot /t gtk-update-icon-cache -qf /usr/share/icons/hicolor
printf 'Troll OS \\n \\l\n\n' > /t/etc/issue; echo 'Troll OS' > /t/etc/issue.net
GREETER=/t/etc/gdm3/greeter.dconf-defaults
sed -i -e "s|^logo=.*|logo='/usr/share/troll-os/login-logo.png'|" -e "s|^# sleep-inactive-ac-type=.*|sleep-inactive-ac-type='nothing'|" $GREETER
[ "$(grep -cE "^(logo='/usr/share/troll-os/|sleep-inactive-ac-type='nothing')" $GREETER)" = 2 ]
if [ -f /payload/proof ]; then
  # The password is written on the wall: this account exists in the test image only. The second person is made by the test.
  # Like a real person it is not in the group video: the screen and the cameras come with the seat (uaccess).
  chroot /t useradd -p '$6$trollproof$k96FwS1.OlvDm2LO8NZyDcStsmay6pEcTLAeVcanVyoQIW9THk2K/F516Ym2FcGt9ZyHjGfgP8yXPsMMk3rHo/' -M -d /home/trolltest -s /bin/bash -G audio trolltest
  chroot /t systemctl enable troll-proof.service troll-proof-home.service
else
  nobody_yet /t > /tmp/log
fi
# The kiosk's profile stays as it is. Only this image's copy also reads what the safe screen needs (local/hexgenie-sway).
sed -i '0,/^  include <abstractions\/base>$/s//&\n  include if exists <local\/hexgenie-sway>/' /t/etc/apparmor.d/hexgenie-sway
[ "$(grep -c '^  include if exists <local/hexgenie-sway>$' /t/etc/apparmor.d/hexgenie-sway)" = 1 ]
chroot /t apparmor_parser -Q -K /etc/apparmor.d/hexgenie-coordinator /etc/apparmor.d/hexgenie-sway /etc/apparmor.d/hexgenie-hosted /etc/apparmor.d/troll-safe-x /etc/apparmor.d/troll-safe-words

step initramfs
mount -t tmpfs tmpfs /t/var/tmp
chroot /t update-initramfs -c -k $KVER > /tmp/log 2>&1 || chroot /t update-initramfs -u -k $KVER > /tmp/log 2>&1
umount /t/var/tmp
chroot /t lsinitramfs /boot/initrd.img-$KVER > /tmp/initrd
for m in nvme ahci uas usb-storage xhci-pci overlay; do grep -q "/$m\.ko" /tmp/initrd || { echo "missing $m" > /tmp/log; false; }; done
grep -q local-bottom/hexgenie-state /tmp/initrd
for f in sbin/cryptsetup lib/troll/mkfs.ext4 lib/troll/grub-editenv; do grep -q "/$f$" /tmp/initrd || { echo "missing $f" > /tmp/log; false; }; done
grep -q '/dm-crypt\.ko' /tmp/initrd
rm -f /t/usr/sbin/policy-rc.d
for b in py3compile py3clean; do rm -f /t/usr/bin/$b; chroot /t dpkg-divert --local --rename --remove /usr/bin/$b >/dev/null; done
chroot /t apt-get clean; rm -rf /t/var/lib/apt/lists/* /t/var/cache/apt/*.bin; : > /t/etc/apt/sources.list
no_private_key /t > /tmp/log 2>&1
step codebase-memory
# Check the installed bytes and mode after all package and desktop overlays.
# Never execute the engine or the upstream installer while building.
chroot /t /usr/bin/python3 -IB - <<'PY'
import hashlib, json, stat
from pathlib import Path
files = json.loads(Path("/mnt/debs/payload.manifest.json").read_bytes())["files"]
for name, mode in (("usr/libexec/hexgenie/codebase-memory-mcp", 0o755),
                   ("usr/share/doc/codebase-memory-mcp/copyright", 0o644),
                   ("usr/share/doc/codebase-memory-mcp/THIRD_PARTY_NOTICES.md", 0o644)):
    path = Path("/") / name
    info = path.lstat()
    if (path.resolve() != path or not stat.S_ISREG(info.st_mode) or info.st_uid or info.st_gid
            or stat.S_IMODE(info.st_mode) != mode):
        raise SystemExit("Codebase Memory file permissions changed: " + name)
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != files[name]:
            raise SystemExit("Codebase Memory digest changed: " + name)
PY
step licences
chroot /t /usr/bin/python3 -IB /mnt/debs/licences.py > /tmp/log
BAD=$(chroot /t dpkg-query -W -f '${db:Status-Abbrev} ${Package}\n' | grep -v '^ii' | tr '\n' ' ' || true)
USED=$(df -m /t | awk 'NR==2{print $3}')

step boot
mount /dev/vda2 /mnt; mkdir -p /mnt/grub; cp /t/boot/grub/grub.cfg /mnt/grub/grub.cfg
chroot /t grub-editenv - create >/dev/null 2>&1 || true
cp /t/usr/bin/grub-editenv /tmp/; chroot /t sh -c 'grub-editenv /tmp/env create; grub-editenv /tmp/env set ORDER="A B" A_OK=1 B_OK=0 A_TRY=0 B_TRY=0'
cp /t/tmp/env /mnt/grub/grubenv; touch /mnt/first-start; umount /mnt
mount -t vfat /dev/vda6 /mnt
# The start-up menu is the one on this same drive (partition 2), also when a second Troll OS drive is attached.
for d in /mnt/EFI/BOOT /mnt/EFI/debian; do
  mkdir -p $d; cp /t/usr/lib/grub/x86_64-efi-signed/grubx64.efi.signed $d/grubx64.efi
  cp /t/usr/lib/shim/mmx64.efi.signed $d/mmx64.efi
  printf 'regexp --set=1:hxdisk "^(hd[0-9]+)" "$root"\nset root=$hxdisk,gpt2\nset prefix=($root)/grub\nconfigfile $prefix/grub.cfg\n' > $d/grub.cfg
done
cp /t/usr/lib/shim/shimx64.efi.signed /mnt/EFI/BOOT/BOOTX64.EFI; umount /mnt

step finish
umount /t/mnt/debs /t/tmp /t/run /t/sys /t/proc; umount /t/dev/pts || true; umount /t/dev; umount /t
e2fsck -fy /dev/vda3 >/dev/null || [ $? -le 1 ]
sync
echo "HX_BUILD:{\"pass\":true,\"root_used_mib\":$USED,\"not_installed\":\"$BAD\"}" > /dev/console
sleep 3 # let the line above reach the serial port before the kernel writes its own
echo o > /proc/sysrq-trigger; sleep 30

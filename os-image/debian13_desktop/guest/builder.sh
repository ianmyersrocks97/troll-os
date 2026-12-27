#!/bin/bash
# Focus 6 offline builder. Runs as PID 1 (rdinit) inside the disposable KVM builder VM booted from
# builder8 vmlinuz + root.cpio.gz in RAM. No network device exists (-nic none).
#   /dev/vda  target raw disk (rw)      /dev/vdb  payload ext4 (ro: debs, payload.tar, root.cpio.gz, certs)
#   /dev/vdc  artifacts ext4 (rw: RAUC bundles)
# Prints HX_BUILD_STEP:<name> progress and one final HX_BUILD:<json> line on the serial console.
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LANG=C LC_ALL=C SOURCE_DATE_EPOCH=1797292800
KVER=6.12.121+deb13-amd64
step() { echo "HX_BUILD_STEP:$1" > /dev/console; }
fail() { echo "HX_BUILD_FAIL:{\"step\":\"${CUR:-?}\",\"line\":$1}" > /dev/console; sync; echo o > /proc/sysrq-trigger; sleep 30; }
trap 'fail $LINENO' ERR

CUR=mounts; step $CUR
mount -t proc proc /proc; mount -t sysfs sysfs /sys; mount -t devtmpfs devtmpfs /dev || true
mkdir -p /dev/pts /run /tmp; mount -t tmpfs tmpfs /run; mount -t tmpfs tmpfs /tmp
for m in virtio_pci virtio_blk ext4 loop squashfs dm_verity vfat nls_cp437 nls_ascii; do modprobe $m || true; done
for i in $(seq 1 50); do [ -b /dev/vdc ] && break; sleep 0.2; done
mkdir -p /payload /art /t; mount -o ro /dev/vdb /payload; mount /dev/vdc /art

CUR=tools; step $CUR
mkdir -p /opt/hx; for p in gdisk e2fsprogs libext2fs2t64 libcom-err2 libpopt0 libss2 dosfstools; do
  dpkg-deb -x /payload/debs/${p}_*.deb /opt/hx; done
export LD_LIBRARY_PATH=/opt/hx/usr/lib/x86_64-linux-gnu PATH=/opt/hx/usr/sbin:/opt/hx/usr/bin:$PATH

CUR=partition; step $CUR
STATE_MIB=2048
if [ -f /payload/state_mib.txt ]; then
  STATE_MIB="$(tr -d '[:space:]' < /payload/state_mib.txt)"
fi
case "$STATE_MIB" in ''|*[!0-9]*) echo "HX_STATE_MIB_INVALID:$STATE_MIB" > /dev/console; false ;; esac
if [ "$STATE_MIB" -lt 2048 ] || [ "$STATE_MIB" -gt 65536 ]; then
  echo "HX_STATE_MIB_OUT_OF_RANGE:$STATE_MIB" > /dev/console; false
fi
sgdisk --zap-all /dev/vda >/dev/null
# Keep GPT partition numbers/labels stable, but place ESP (p6) physically BEFORE STATE (p5)
# so virtual-disk STATE expansion is unambiguous and never blocked by p6.
sgdisk -a 2048 -n1:2048:+2M -t1:ef02 -c1:HEXGENIE_BIOS -n2:0:+256M -t2:8300 -c2:HEXGENIE_BOOT \
  -n3:0:+6G -t3:8300 -c3:HEXGENIE_ROOT_A -n4:0:+6G -t4:8300 -c4:HEXGENIE_ROOT_B \
  -n6:0:+256M -t6:ef00 -c6:HEXGENIE_ESP -n5:0:+${STATE_MIB}M -t5:8300 -c5:HEXGENIE_STATE /dev/vda >/dev/null
blockdev --rereadpt /dev/vda; sleep 1
for n in 2 3 4 5 6; do [ -b /dev/vda$n ]; done
mkfs.ext4 -q -F -m 0 -L HEXGENIE_BOOT /dev/vda2
mkfs.ext4 -q -F -m 0 -L HEXGENIE_ROOT_A /dev/vda3
mkfs.ext4 -q -F -m 0 -L HEXGENIE_STATE /dev/vda5
mkfs.vfat -F 32 -n HX_EFI /dev/vda6

CUR=base; step $CUR
mount /dev/vda3 /t
(cd /t && zcat /payload/root.cpio.gz | cpio -idm --quiet --no-absolute-filenames)
tar -xpf /payload/payload.tar -C /t --no-same-owner --numeric-owner
printf '#!/bin/sh\nexit 101\n' > /t/usr/sbin/policy-rc.d; chmod 755 /t/usr/sbin/policy-rc.d
mkdir -p /t/proc /t/sys /t/dev /t/run /t/tmp /t/mnt/debs /t/mnt/bootpart
mount --bind /dev /t/dev; mount -t devpts devpts /t/dev/pts || true
mount -t proc proc /t/proc; mount -t sysfs sysfs /t/sys; mount -t tmpfs tmpfs /t/run; mount -t tmpfs tmpfs /t/tmp
mkdir -p /t/var/tmp; mount -t tmpfs tmpfs /t/var/tmp
# No bytecode on a read-only slot; py3compile diverted to a no-op during install
for b in py3compile py3clean; do chroot /t dpkg-divert --local --rename --add /usr/bin/$b >/dev/null; printf '#!/bin/sh\nexit 0\n' > /t/usr/bin/$b; chmod 755 /t/usr/bin/$b; done
# ssl-cert would generate a shared private key in the flash image, including free blocks.
# Suppress only that maintainer-script action. Restore the real tool before inspection.
chroot /t dpkg-divert --local --rename --add /usr/sbin/make-ssl-cert >/dev/null
printf '#!/bin/sh\n[ "$#" = 1 ] && [ "$1" = generate-default-snakeoil ]\n' > /t/usr/sbin/make-ssl-cert
chmod 755 /t/usr/sbin/make-ssl-cert
mount --bind /payload /t/mnt/debs
rm -f /t/etc/apt/sources.list.d/* || true
echo 'deb [trusted=yes] file:/mnt/debs ./' > /t/etc/apt/sources.list

CUR=apt-install; step $CUR
APT="-o APT::Sandbox::User=root -o Acquire::Languages=none -o Dpkg::Use-Pty=0"
chroot /t apt-get $APT update > /art/apt.log 2>&1 || { tail -20 /art/apt.log > /dev/console; false; }
chroot /t /usr/bin/env DEBIAN_FRONTEND=noninteractive DEBCONF_NONINTERACTIVE_SEEN=true \
  apt-get install -y --no-install-recommends $APT -o Dpkg::Options::=--force-confold -o Dpkg::Options::=--force-unsafe-io \
  $(cat /payload/names.txt) >> /art/apt.log 2>&1 || { tail -40 /art/apt.log > /dev/console; false; }
tail -3 /art/apt.log > /dev/console

CUR=configure; step $CUR
rm /t/usr/sbin/make-ssl-cert
chroot /t dpkg-divert --local --rename --remove /usr/sbin/make-ssl-cert >/dev/null
[ -x /t/usr/sbin/make-ssl-cert ] && [ ! -e /t/etc/ssl/private/ssl-cert-snakeoil.key ] || false
chroot /t systemd-sysusers
chroot /t systemd-tmpfiles --create --prefix=/var/lib/hexgenie 2>/dev/null || true
cp /payload/certs/dev.cert.pem /t/etc/rauc/keyring.pem; chmod 644 /t/etc/rauc/keyring.pem
printf '%s\n' "$(sha256sum /payload/payload.tar | cut -c1-32)" > /t/etc/machine-id
chroot /t systemctl set-default multi-user.target
# Check the driverless stack without starting a listener or contacting a printer.
for p in /usr/sbin/cupsd /usr/bin/lp /usr/bin/lpstat /usr/bin/ipptool /usr/bin/driverless /usr/lib/cups/backend/ipp; do
  test -x "/t$p"
done
chroot /t /usr/sbin/cupsd -t >/art/cups-config.log 2>&1 || { tail -12 /art/cups-config.log >/dev/console; false; }
step cups-driverless-checked
# No auto-listening printer and no automatic hardware discovery jobs on first boot.
chroot /t systemctl mask cups.service cups.socket cups.path cups-browsed.service avahi-daemon.service \
  avahi-daemon.socket NetworkManager-wait-online.service podman.socket podman.service ssl-cert.service
chroot /t systemctl disable NetworkManager.service bluetooth.service 2>/dev/null || true
chroot /t systemctl enable hexgenie-apparmor-load.service hexgenie-coordinator.service \
  hexgenie-sway.service hexgenie-healthcheck.service hexgenie-host-policy.service
if [ -f /t/etc/systemd/system/hexgenie-focus6-proof.service ]; then
  # Synthetic in-guest fixture files are built in tmpfs. Product images have no launch permit.
  mkdir -p /t/usr/lib/hexgenie-hosted /t/var/lib/flatpak
  chroot /t systemctl enable hexgenie-focus6-proof.service
fi
chroot /t systemctl mask systemd-firstboot.service apt-daily.timer apt-daily-upgrade.timer e2scrub_reap.service 2>/dev/null || true
chroot /t apparmor_parser -Q -K /etc/apparmor.d/hexgenie-coordinator /etc/apparmor.d/hexgenie-sway /etc/apparmor.d/hexgenie-hosted
chroot /t update-initramfs -c -k $KVER >/dev/null 2>&1 || chroot /t update-initramfs -u -k $KVER >/dev/null
[ -s /t/boot/initrd.img-$KVER ] && [ -s /t/boot/vmlinuz-$KVER ]
lsinitramfs() { chroot /t lsinitramfs /boot/initrd.img-$KVER; }
INITRD_MODS=$(lsinitramfs | grep -cE '/(virtio_blk|ext4|overlay|squashfs)\.ko' || true)
rm -f /t/usr/sbin/policy-rc.d
for b in py3compile py3clean; do rm -f /t/usr/bin/$b; chroot /t dpkg-divert --local --rename --remove /usr/bin/$b >/dev/null; done
find /t/usr -name __pycache__ -type d -prune -exec rm -rf {} + 2>/dev/null || true
echo "HX_ROOT_DF:$(df -m /t | awk 'NR==2{print $3"/"$2}')" > /dev/console
chroot /t apt-get clean; rm -rf /t/var/lib/apt/lists/* /t/var/cache/apt/*.bin; : > /t/etc/apt/sources.list
# Treat bytes as text even in ELF files. With binary-mode grep each isolated NUL-terminated
# PEM marker in nm-initrd-generator looked like a complete line. An actual key header must
# end at a newline or EOF. Accept a binary prefix; fail on scanner errors as well as hits.
if grep -ralE -e '-----BEGIN ([A-Z]+ )*PRIVATE KEY-----[[:space:]]*$' \
    /t/etc /t/usr/lib/hexgenie /t/usr/libexec /t/var/lib /t/root > /tmp/key-paths; then
  cat /tmp/key-paths > /dev/console
  false
else
  [ "$?" = 1 ]
fi
PRIVKEY_HITS=$(wc -l < /tmp/key-paths)
[ "$PRIVKEY_HITS" = 0 ]
if [ -f /t/usr/share/hexgenie/local-tools.lock ]; then
  # dpkg can exit successfully even when it reports missing files on stdout.
  PACK_DIFF=$(chroot /t dpkg --verify pocketsphinx-en-us)
  test -z "$PACK_DIFF"
  step speech-package-verified
fi
DPKG_II=$(chroot /t dpkg-query -W -f '${db:Status-Abbrev}\n' | grep -c '^ii' || true)
DPKG_BAD=$(chroot /t dpkg-query -W -f '${db:Status-Abbrev} ${Package}\n' | grep -vc '^ii' || true)
OSREL=$(. /t/etc/os-release; echo "$VERSION_CODENAME")

CUR=grub; step $CUR
mount /dev/vda2 /t/mnt/bootpart
chroot /t grub-install --target=i386-pc --boot-directory=/mnt/bootpart --modules="part_gpt ext2" /dev/vda > /art/grub-install.log 2>&1
cp /t/boot/grub/grub.cfg /t/mnt/bootpart/grub/grub.cfg
# RAUC ORDER warning ("Failed getting primary slot ... No bootable slot found in ORDER") is inherent to a TRY boot:
# grub.cfg saves <slot>_TRY=1 before boot and RAUC's primary lookup needs OK=1 && TRY=0. Boot 1 = ORDER "A B",
# A_TRY=1, B_OK=0; boot 3 = ORDER "B A", A_TRY=1, B_OK=1 B_TRY=1. Seeds below stay unchanged (TRY must not be
# pre-cleared); healthcheck.py marks via D-Bus Mark(good, booted) with `rauc status mark-good` as fallback.
chroot /t grub-editenv /mnt/bootpart/grub/grubenv create
chroot /t grub-editenv /mnt/bootpart/grub/grubenv set ORDER="A B" A_OK=1 B_OK=0 A_TRY=0 B_TRY=0
GRUBENV=$(chroot /t grub-editenv /mnt/bootpart/grub/grubenv list | tr '\n' ' ')
umount /t/mnt/bootpart
# F19. Removable-media UEFI path without NVRAM writes. Both paths use one RAUC grubenv.
CUR=esp; step $CUR
mkdir -p /mnt/esp
mount -t vfat /dev/vda6 /mnt/esp
BOOT_UUID=$(blkid -s UUID -o value /dev/vda2)
[[ "$BOOT_UUID" =~ ^[0-9a-f-]{36}$ ]]
for dir in /mnt/esp/EFI/BOOT /mnt/esp/EFI/debian; do
  mkdir -p "$dir"
  cp /t/usr/lib/grub/x86_64-efi-signed/grubx64.efi.signed "$dir/grubx64.efi"
  cp /t/usr/lib/shim/mmx64.efi.signed "$dir/mmx64.efi"
  cat > "$dir/grub.cfg" <<EOF
search --no-floppy --fs-uuid --set=hxboot $BOOT_UUID
set root=\$hxboot
set prefix=(\$hxboot)/grub
configfile \$prefix/grub.cfg
EOF
done
cp /t/usr/lib/shim/shimx64.efi.signed /mnt/esp/EFI/BOOT/BOOTX64.EFI
cp /t/usr/lib/shim/shimx64.efi.signed /mnt/esp/EFI/debian/shimx64.efi
test -s /mnt/esp/EFI/BOOT/BOOTX64.EFI
umount /mnt/esp
ROOT_USED_K=$(df -k /t | awk 'NR==2{print $3}'); ROOT_SIZE_K=$(df -k /t | awk 'NR==2{print $2}')

CUR=unmount; step $CUR
umount /t/mnt/debs /t/var/tmp /t/tmp /t/run /t/sys /t/proc; umount /t/dev/pts || true; umount /t/dev
umount /t; e2fsck -fy /dev/vda3 >/dev/null || [ $? -le 1 ]

CUR=clone-b; step $CUR
# The target is a new sparse, zeroed image. Keep zero extents sparse during slot cloning.
dd if=/dev/vda3 of=/dev/vda4 bs=4M conv=fsync,sparse status=none
cmp -n $((6144 * 1024 * 1024)) /dev/vda3 /dev/vda4
tune2fs -U random -L HEXGENIE_ROOT_B /dev/vda4 >/dev/null

CUR=bundles; step $CUR
dd if=/dev/vda3 of=/art/rootfs-faulty.ext4 bs=4M conv=sparse status=none
tune2fs -U random /art/rootfs-faulty.ext4 >/dev/null
mkdir -p /m; mount -o loop /art/rootfs-faulty.ext4 /m
echo "focus6 fault injection: healthcheck must refuse mark-good" > /m/etc/hexgenie/inject-healthcheck-fail
umount /m; e2fsck -fy /art/rootfs-faulty.ext4 >/dev/null || [ $? -le 1 ]
resize2fs -M /art/rootfs-faulty.ext4 >/dev/null 2>&1
mkdir -p /art/wrong-d; head -c 4M /dev/urandom > /art/wrong-d/noise  # incompressible: rauc needs squashfs > 4096 B
truncate -s 16M /art/wrong.ext4; mkfs.ext4 -q -F -d /art/wrong-d /art/wrong.ext4; rm -rf /art/wrong-d
mkdir -p /art/b-faulty /art/b-wrong
mv /art/rootfs-faulty.ext4 /art/b-faulty/rootfs.ext4; mv /art/wrong.ext4 /art/b-wrong/rootfs.ext4
for b in faulty wrong; do cat > /art/b-$b/manifest.raucm <<EOF
[update]
compatible=hexgenie-debian13-x86_64
version=focus6-$b-1

[bundle]
format=verity

[image.rootfs]
filename=rootfs.ext4
EOF
done
mount -o ro /dev/vda3 /t
mount --bind /dev /t/dev; mount -t proc proc /t/proc; mount -t sysfs sysfs /t/sys; mount -t tmpfs tmpfs /t/tmp; mount -t tmpfs tmpfs /t/run
mkdir -p /t/run/art /t/run/certs; mount --bind /art /t/run/art; mount --bind /payload/certs /t/run/certs
chroot /t rauc bundle --cert=/run/certs/dev.cert.pem --key=/run/certs/dev.key.pem /run/art/b-faulty /run/art/hexgenie-faulty-b.raucb > /art/bundle.log 2>&1
chroot /t rauc bundle --cert=/run/certs/wrong.cert.pem --key=/run/certs/wrong.key.pem /run/art/b-wrong /run/art/hexgenie-wrong-key.raucb >> /art/bundle.log 2>&1
chroot /t rauc info --keyring=/etc/rauc/keyring.pem /run/art/hexgenie-faulty-b.raucb > /art/info-faulty.log 2>&1
WRONG_INFO_RC=0; chroot /t rauc info --keyring=/etc/rauc/keyring.pem /run/art/hexgenie-wrong-key.raucb > /art/info-wrong.log 2>&1 || WRONG_INFO_RC=$?
umount /t/run/certs /t/run/art /t/run /t/tmp /t/sys /t/proc /t/dev; umount /t
rm -rf /art/b-faulty /art/b-wrong
FAULTY_SHA=$(sha256sum /art/hexgenie-faulty-b.raucb | cut -d' ' -f1); WRONG_SHA=$(sha256sum /art/hexgenie-wrong-key.raucb | cut -d' ' -f1)
FAULTY_BYTES=$(stat -c %s /art/hexgenie-faulty-b.raucb)

CUR=done; step $CUR
PT=$(sgdisk -p /dev/vda | awk '/^ +[0-9]/{printf "%s:%s:%s:%s;", $1,$2,$3,$7}')
sync
echo "HX_BUILD:{\"pass\":true,\"os\":\"$OSREL\",\"dpkg_ii\":$DPKG_II,\"dpkg_not_ii\":$DPKG_BAD,\"root_used_kib\":$ROOT_USED_K,\"root_size_kib\":$ROOT_SIZE_K,\"initrd_modules\":$INITRD_MODS,\"private_key_hits\":$PRIVKEY_HITS,\"grubenv\":\"$GRUBENV\",\"partitions\":\"$PT\",\"faulty_bundle_sha256\":\"$FAULTY_SHA\",\"faulty_bundle_bytes\":$FAULTY_BYTES,\"wrong_bundle_sha256\":\"$WRONG_SHA\",\"wrong_info_rc\":$WRONG_INFO_RC}" > /dev/console
umount /art; umount /payload; sync
echo o > /proc/sysrq-trigger
sleep 30

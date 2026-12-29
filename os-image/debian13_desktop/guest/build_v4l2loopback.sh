#!/bin/bash
# PID 1 in the disposable, offline builder8 initramfs only. Never load a module.
# Builds v4l2loopback (the OBS virtual camera) for exactly this kernel, the way build_open_modules.sh builds NVIDIA's.
#   vda inputs (read-only): the toolchain repository, KERNEL, loopback.deb   vdb work and result
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LANG=C LC_ALL=C SOURCE_DATE_EPOCH=1797292800
[[ $$ == 1 && $(uname -r) == 6.12.121+deb13-amd64 ]] || exit 1
exec >/dev/console 2>&1
fail() {
    echo "HX_V4L_ERROR:$1"
    for log in /build/apt.log /build/make.log; do
        if test -f "$log"; then tail -30 "$log"; fi
    done
    sync
    echo o >/proc/sysrq-trigger
    sleep 30
}
trap 'fail $LINENO' ERR
mount -t proc proc /proc
mount -t sysfs sysfs /sys
mount -t devtmpfs devtmpfs /dev || true
mkdir -p /dev/pts /run /tmp /in /build
mount -t devpts devpts /dev/pts
mount -t tmpfs tmpfs /run
mount -t tmpfs tmpfs /tmp
for m in virtio_pci virtio_blk ext4; do modprobe "$m" || true; done
for i in $(seq 1 50); do [ -b /dev/vdb ] && break; sleep 0.2; done
mount -o ro,nosuid,nodev,noexec /dev/vda /in
mount -o nosuid,nodev /dev/vdb /build
KVER=$(uname -r)
[ "$(cat /in/KERNEL)" = "$KVER" ]
printf '#!/bin/sh\nexit 101\n' >/usr/sbin/policy-rc.d
chmod 755 /usr/sbin/policy-rc.d
mkdir -p /etc/apt/empty
echo 'deb [trusted=yes] file:/in ./' >/tmp/local.list
APT=(-o Dir::Etc::SourceList=/tmp/local.list -o Dir::Etc::SourceParts=/etc/apt/empty
     -o APT::Sandbox::User=root -o Acquire::Languages=none -o Dpkg::Use-Pty=0)
export DEBIAN_FRONTEND=noninteractive DEBCONF_NONINTERACTIVE_SEEN=true
apt-get "${APT[@]}" update >/build/apt.log 2>&1
mapfile -t names </in/names.txt
apt-get "${APT[@]}" install -y --no-install-recommends --no-remove "${names[@]}" >>/build/apt.log 2>&1
[ ! -e /usr/sbin/dkms ]
# Only read the source tree. The .deb's DKMS scripts are never run.
dpkg-deb -x /in/loopback.deb /build/src
cd /build/src/usr/src/v4l2loopback-*
export KBUILD_BUILD_USER=hexgenie KBUILD_BUILD_HOST=offline
export KBUILD_BUILD_TIMESTAMP="@${SOURCE_DATE_EPOCH}"
make -C "/lib/modules/$KVER/build" M="$PWD" CC=gcc-14 modules >/build/make.log 2>&1
vm=$(modinfo -F vermagic v4l2loopback.ko)
test "${vm%% *}" = "$KVER"
test -z "$(modinfo -F signer v4l2loopback.ko)"
mkdir /build/out
cp v4l2loopback.ko /build/out/
cp /build/src/usr/share/doc/v4l2loopback-*/copyright /build/out/copyright
if grep -q '^v4l2loopback ' /proc/modules; then fail "$LINENO"; fi
cd /build/out
sha256sum v4l2loopback.ko copyright
cd /
sync
umount /build
umount /in
echo 'HX_V4L_OK:unsigned-not-loaded'
sleep 1
echo o >/proc/sysrq-trigger
sleep 30

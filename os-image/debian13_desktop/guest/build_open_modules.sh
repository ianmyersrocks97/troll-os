#!/bin/bash
# PID 1 in the disposable, offline builder8 initramfs only. Never load a module.
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LANG=C LC_ALL=C SOURCE_DATE_EPOCH=1797292800
[[ $$ == 1 && $(uname -r) == 6.12.121+deb13-amd64 ]] || exit 1
exec >/dev/console 2>&1
fail() {
    echo "HX_GPU_ERROR:$1"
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
[ "$(cat /in/KERNEL)" = "$(uname -r)" ]
echo 'HX_GPU_STEP:toolchain'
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
KVER=$(uname -r)
test -f "/lib/modules/$KVER/build/Makefile"
echo 'HX_GPU_STEP:source'
# Only read the open source tree. Do not invoke the .deb's DKMS scripts.
dpkg-deb -x /in/open-source.deb /build/src
cd "/build/src/usr/src/nvidia-$(cat /in/VERSION)"
export KBUILD_BUILD_USER=hexgenie KBUILD_BUILD_HOST=offline SOURCE_DATE_EPOCH
export KBUILD_BUILD_TIMESTAMP="@${SOURCE_DATE_EPOCH}" CC=gcc-14 CXX=g++-14
echo 'HX_GPU_STEP:compile'
# Apply the pinned Debian kernel's return-thunk setting to the open, OS-independent objects too.
grep -qx 'CONFIG_MITIGATION_RETHUNK=y' "/boot/config-$KVER" || grep -qx 'CONFIG_MITIGATION_RETHUNK=y' "/lib/modules/$KVER/build/.config"
make -j4 EXTRA_CFLAGS=-mfunction-return=thunk-extern KERNEL_UNAME="$KVER" modules >/build/make.log 2>&1
echo "HX_GPU_WARNINGS:$(grep -c 'warning:' /build/make.log || true)"
echo "HX_GPU_RETHUNK:$(grep -c 'MITIGATION_RETHUNK' /build/make.log || true)"
echo 'HX_GPU_STEP:verify'
mkdir /build/out
cp /build/src/usr/share/doc/nvidia-kernel-open-dkms/copyright /build/out/copyright
for name in nvidia nvidia-modeset nvidia-drm nvidia-uvm nvidia-peermem; do
    f="kernel-open/$name.ko"
    test -s "$f"
    vm=$(modinfo -F vermagic "$f")
    test "${vm%% *}" = "$KVER"
    test "$(modinfo -F version "$f")" = "$(cat /in/VERSION)"
    test -z "$(modinfo -F signer "$f")"
    expected='Dual MIT/GPL'
    if [ "$name" = nvidia-peermem ]; then expected='Dual BSD/GPL'; fi
    test "$(modinfo -F license "$f")" = "$expected"
    cp "$f" /build/out/
    echo "HX_GPU_MODULE:$name $(modinfo -F license "$f") $vm"
done
if grep -q '^nvidia' /proc/modules; then fail "$LINENO"; fi
cd /build/out
sha256sum *.ko copyright > SHA256SUMS
cat SHA256SUMS
cd /
sync
umount /build
umount /in
echo 'HX_GPU_OK:five-unsigned-not-loaded'
sleep 1
echo o >/proc/sysrq-trigger
sleep 30

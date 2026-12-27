#!/usr/bin/env bash
# Try the observe tools in a fresh Debian 13 machine (Phase 3 design §11).
#
#   scripts/vm-check.sh
#
# It starts a virtual machine that can reach neither this machine nor the internet. In it, it runs
# `linux-ai observe` and `linux-ai check` (scripts/vm-check-inside.py), shows the result, and then
# deletes everything the machine wrote. Debian's image is never changed. Takes under a minute.
# Needs QEMU with KVM, genisoimage, and the image, which is downloaded once (about 420 MB); the
# script says how. Not part of CI.
set -euo pipefail
cd "$(dirname "$0")/.."

cache="${XDG_CACHE_HOME:-$HOME/.cache}/linux-ai/vm-check" # not the lab's file, which its images are built on
image="debian-13-generic-amd64.qcow2" # `generic` has the standard kernel, which Phase 4 needs
source="https://cloud.debian.org/images/cloud/trixie/latest"
limit=600 # seconds for the whole run

stop() {
    echo "vm-check: $*" >&2
    exit 2
}

for tool in qemu-system-x86_64 qemu-img genisoimage; do
    command -v "$tool" >/dev/null || stop "$tool is not installed (Debian/Ubuntu: qemu-system-x86 qemu-utils genisoimage)"
done
[ -w /dev/kvm ] || stop "/dev/kvm can't be used: turn on virtualization, or join the group kvm"
if [ ! -f "$cache/$image" ] || [ ! -f "$cache/SHA512SUMS" ]; then
    cat >&2 <<EOF
vm-check: the Debian 13 image is missing. Download it once (about 420 MB; -C - continues a broken download):

  mkdir -p "$cache" && cd "$cache"
  curl -fL -C - -O $source/$image
  curl -fL -O $source/SHA512SUMS
EOF
    exit 2
fi

work=$(mktemp -d "${TMPDIR:-/tmp}/vm-check.XXXXXX")
trap 'rm -rf "$work"' EXIT
[ "$(df --output=avail -B1M "$work" | tail -1)" -ge 5000 ] || stop "less than 5 GB free for $work"
(cd "$cache" && grep " $image\$" SHA512SUMS | sha512sum --quiet -c -) || stop "the image doesn't match Debian's checksum: delete it and download it again"

# Our code goes in on a read-only CD, and cloud-init reads its orders from a second one.
mkdir "$work/code" "$work/seed"
cp -r v2/src/linux_ai shared/src/zkzk_shared scripts/vm-check-inside.py "$work/code/"
find "$work/code" -name __pycache__ -prune -exec rm -rf {} +
printf 'instance-id: vm-check\nlocal-hostname: vm-check\n' >"$work/seed/meta-data"
cat >"$work/seed/user-data" <<'EOF'
#cloud-config
runcmd:
  - mount -o ro /dev/disk/by-label/CODE /mnt
  - sh -c 'python3 -B /mnt/vm-check-inside.py >/dev/ttyS1 2>&1'
  - systemctl poweroff --no-block
EOF
genisoimage -quiet -r -J -V CODE -o "$work/code.iso" "$work/code"
genisoimage -quiet -r -J -V cidata -o "$work/seed.iso" "$work/seed"

# Everything the machine writes goes into this small file on top of the image.
qemu-img create -q -f qcow2 -b "$cache/$image" -F qcow2 "$work/disk.qcow2"

echo "vm-check: starting Debian 13, at most $((limit / 60)) minutes ..."
started=$SECONDS
# The first serial port is the machine's console, the second one carries only our result.
# restrict=on: a network card with an address, but no way out. Without one, Debian waits 2 minutes for it.
timeout "$limit" qemu-system-x86_64 -enable-kvm -cpu host -m 2048 -smp 2 -no-reboot \
    -nic user,model=virtio-net-pci,restrict=on \
    -display none -monitor none -serial "file:$work/console.log" -serial "file:$work/result.log" \
    -drive "file=$work/disk.qcow2,if=virtio,format=qcow2" \
    -drive "file=$work/code.iso,if=virtio,format=raw,readonly=on" \
    -drive "file=$work/seed.iso,if=virtio,format=raw,readonly=on" || true
tr -d '\r' <"$work/result.log"
if [ "$(tail -n 1 "$work/result.log" | tr -d '\r')" = "VM check passed" ]; then
    echo "vm-check: took $((SECONDS - started)) seconds; the machine is deleted"
else
    echo "vm-check: FAILED. The end of the machine's console:" >&2
    tail -n 30 "$work/console.log" | tr -d '\r' >&2
    exit 1
fi

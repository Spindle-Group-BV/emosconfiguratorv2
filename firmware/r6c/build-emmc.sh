#!/bin/bash
# Build inside a new disposable copy of a trusted FriendlyElec workspace.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
vendor=$(realpath -e "${1:?sd-fuse_rk3588 directory}")
base=$(realpath -e "${2:?prepared offline Ubuntu ARM64 root directory}")
work=$(realpath -m "${3:?new output directory}")
mode=${4:-check}
os=ubuntu-noble-minimal-arm64
[[ "$mode" == check || "$mode" == build || "$mode" == auto-flash ]] || exit 2
[[ "$work" != *[[:space:]]* && "$work" != *[^a-zA-Z0-9_./-]* ]] || exit 2
for src in "$vendor" "$base"; do
    [[ -d "$src" && "$src" != / && "$work/" != "$src/"* ]] || exit 2
done
for file in build-rootfs-img.sh mk-emmc-image.sh "$os/parameter.txt" eflasher/parameter.txt; do
    [[ -s "$vendor/$file" ]] || { echo "Missing vendor input: $file"; exit 1; }
done
for file in usr/bin/python3 usr/bin/ffmpeg usr/sbin/netplan usr/bin/openssl usr/bin/ssh-keygen usr/bin/ffprobe usr/bin/gst-launch-1.0 usr/bin/gst-inspect-1.0; do
    [[ -x "$base/$file" ]] || { echo "Missing target binary: $file"; exit 1; }
done
for module in fastapi uvicorn; do
    [[ -d "$base/usr/lib/python3/dist-packages/$module" ]] || { echo "Missing Ubuntu python3-$module"; exit 1; }
done
grep -Eq '^VERSION_ID="?24\.04"?$' "$base/usr/lib/os-release"
file -L "$base/usr/bin/python3" | grep -qi aarch64
[[ -x "$base/usr/local/bin/mediamtx" ]] || { echo 'Missing /usr/local/bin/mediamtx'; exit 1; }
file -L "$base/usr/local/bin/mediamtx" | grep -qi aarch64
for plugin in libgstrtspclientsink.so libgstrtp.so libgstudp.so; do
    [[ -s "$base/usr/lib/aarch64-linux-gnu/gstreamer-1.0/$plugin" ]] || { echo "Missing $plugin"; exit 1; }
done
for path in etc/systemd/system/mediamtx.service etc/systemd/system/multi-user.target.wants/mediamtx.service etc/emos var/lib/emos-control var/lib/emos-r6c var/lib/spindle opt/emos; do
    [[ ! -e "$base/$path" && ! -L "$base/$path" ]] || { echo "Use a clean base without $path"; exit 1; }
done
if [[ -n "${EMOS_RELEASE_PEM:-}" ]]; then openssl pkey -pubin -in "$EMOS_RELEASE_PEM" -noout; fi
if [[ "$mode" == check ]]; then echo "Base inputs present. No image built."; exit 0; fi
[[ $EUID == 0 ]] || { echo 'Build as root on an isolated Linux builder'; exit 1; }
mkdir -m 700 "$work"
cp -a "$vendor/." "$work/"
cd "$work"
[[ ! -e rootfs && ! -e out && ! -L rootfs && ! -L out ]] || { echo 'Use a fresh vendor checkout'; exit 1; }
cp -a "$base" rootfs
bash "$here/stage-control.sh" "$work/rootfs"
if [[ -n "${EMOS_RELEASE_PEM:-}" ]]; then openssl pkey -pubin -in "$EMOS_RELEASE_PEM" -pubout -out rootfs/etc/emos/release.pem; fi
if [[ -n "${EMOS_NICS:-}" ]]; then
    read -r -a nics <<< "$EMOS_NICS"
    python3 -B "$here/base-network.py" "$work/rootfs" "${nics[@]}"
fi
# Only sanitize the private build copy. Do not follow a copied machine-id symlink.
rm -f rootfs/etc/machine-id rootfs/var/lib/dbus/machine-id rootfs/etc/ssh/ssh_host_* rootfs/var/lib/systemd/random-seed
install -m 444 /dev/null rootfs/etc/machine-id
unset TARGET_OS
export SOC=rk3588
./build-rootfs-img.sh rootfs "$os"
[[ -s "$os/rootfs.img" ]]
options=()
if [[ "$mode" == auto-flash ]]; then options+=(autostart=yes); fi
./mk-emmc-image.sh "$os" "${options[@]}"
shopt -s nullglob
images=(out/*.img out/*.img.gz)
[[ ${#images[@]} == 1 && -s "${images[0]}" ]] || { echo 'Expected exactly one installer image in out/'; exit 1; }
cd out
artifact=$(basename "${images[0]}")
if [[ "$artifact" == *.img ]]; then gzip -n "$artifact"; artifact+=.gz; fi
gzip -t "$artifact"
sha256sum "$artifact" > "$artifact.sha256"
echo "Installer ($mode): $work/out/$artifact"

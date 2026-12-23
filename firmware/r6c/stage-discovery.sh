#!/bin/bash
# Add the scanner to an offline Ubuntu image tree. Never access a block device.
set -eu
root=$(realpath -e "${1:?Supply an offline root directory}")
[[ "$root" != / && -d "$root" ]] || exit 2
cd "$(dirname "$0")/../.."
install -Dm644 app/r6c_discovery.py "$root/opt/emos/app/r6c_discovery.py"
units="$root/etc/systemd/system"
install -d "$units/timers.target.wants" "$root/usr/lib/sysusers.d"
install -m644 firmware/r6c/emos-discovery.{service,timer} "$units/"
echo 'u emos-discovery - "EMOS discovery" /nonexistent' > "$root/usr/lib/sysusers.d/emos-discovery.conf"
ln -sfn ../emos-discovery.timer "$units/timers.target.wants/emos-discovery.timer"
